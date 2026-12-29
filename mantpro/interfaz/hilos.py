# -*- coding: utf-8 -*-
# SPDX-License-Identifier: AGPL-3.0-or-later
#
# MantPro - Sistema de Mantenimiento Preventivo
# Copyright (C) 2026 Daniel Serrano Armenta (AnabasaSoft) <anabasasoft@gmail.com>
# https://github.com/AnabasaSoft/MantPro
#
# Este programa es software libre: puedes redistribuirlo y/o modificarlo bajo
# los términos de la Licencia Pública General Affero de GNU publicada por la
# Free Software Foundation, ya sea la versión 3 de la Licencia o (a tu
# elección) cualquier versión posterior.
#
# Este programa se distribuye con la esperanza de que sea útil, pero SIN
# NINGUNA GARANTÍA; ni siquiera la garantía implícita de COMERCIABILIDAD o
# IDONEIDAD PARA UN PROPÓSITO PARTICULAR. Consulta la Licencia Pública
# General Affero de GNU para más detalles.
#
# Deberías haber recibido una copia de la Licencia Pública General Affero de
# GNU junto con este programa. Si no, consulta <https://www.gnu.org/licenses/>.

"""Tareas en segundo plano: actualizaciones, PDF, copias y restauración."""

import errno
import requests
import os
import shutil
import re
import zipfile
from PyQt6.QtCore import pyqtSignal, QThread

from .comun import tt
from ..idiomas import t
from ..nucleo import conexion_bd, copias, documentos, usuarios
from ..nucleo.rutas import DATA_DIR
from ..nucleo.seguridad import anadir_bd_a_zip
from ..nucleo import cifrado_copias, cifrado_ficheros, identidad_datos, informe_historial
from ..version import APP_VERSION, REPO_NAME, REPO_OWNER

# ==========================================
# 1. UTILIDADES Y SERVIDORES
# ==========================================
class ChequeadorActualizaciones(QThread):
    resultado = pyqtSignal(bool, str, str, str)

    # Orden de las etiquetas de versión de pruebas; cualquier otra cuenta como "dev".
    _ORDEN_PRUEBAS = {"dev": 0, "alpha": 1, "a": 1, "beta": 2, "b": 2, "rc": 3}

    @classmethod
    def clave_version(cls, v):
        """Clave ordenable de una versión: parte numérica, luego si es final
        (va por delante de sus versiones de pruebas) y, entre versiones de
        pruebas del mismo número, su etiqueta y su número: 3.10.2-dev <
        3.10.2-dev.1 < 3.10.2-dev.3 < 3.10.2-beta < 3.10.2-rc.1 < 3.10.2."""
        numeros, _, sufijo = v.strip().lstrip("vV").partition("-")
        partes = [int(x) if x.isdigit() else 0 for x in numeros.split(".")][:3]
        partes += [0] * (3 - len(partes))
        if not sufijo:
            return partes + [1, 0, 0]
        etiqueta = re.sub(r"[^a-z]", "", sufijo.lower())
        numero = re.findall(r"\d+", sufijo)
        return partes + [0, cls._ORDEN_PRUEBAS.get(etiqueta, 0), int(numero[0]) if numero else 0]

    @classmethod
    def es_version_pruebas(cls, v):
        return "-" in v.strip()

    def comparar_versiones(self, v1, v2):
        """True si v1 es más nueva que v2 (admite el prefijo "v")."""
        return self.clave_version(v1) > self.clave_version(v2)

    def run(self):
        """Busca la release más nueva en GitHub. A quien tiene una versión
        estable solo se le ofrecen estables; a quien ya tiene instalada una
        versión de pruebas (-dev, -beta, -rc…), también las de pruebas.
        («releases/latest» de GitHub nunca devuelve pre-releases, por eso se
        pide la lista.)"""
        try:
            url = f"https://api.github.com/repos/{REPO_OWNER}/{REPO_NAME}/releases?per_page=30"
            res = requests.get(url, timeout=5)
            if res.status_code == 200:
                acepta_pruebas = self.es_version_pruebas(APP_VERSION)
                candidatas = [r for r in res.json()
                              if r.get("tag_name") and not r.get("draft")
                              and (acepta_pruebas or not r.get("prerelease"))]
                data = max(candidatas, key=lambda r: self.clave_version(r["tag_name"]), default={})
                tag = data.get("tag_name", "")
                html_url = data.get("html_url", "")
                body = data.get("body", "")
                if tag and self.comparar_versiones(tag, APP_VERSION):
                    self.resultado.emit(True, tag, html_url, body)
                else:
                    self.resultado.emit(False, tag, "", "")
            else:
                self.resultado.emit(False, "error", "", "")
        except:
            self.resultado.emit(False, "error", "", "")


class GeneradorPDFThread(QThread):
    resultado = pyqtSignal(bool, str)

    def __init__(self, lista_trabajos, carpeta_fotos, mapa_maquinas=None):
        super().__init__()
        # Recibe una lista de diccionarios: [{"archivo": ruta, "titulo": tit,
        # "datos": [...], "rango": (ini, fin) o None, "graficos": {...} o None}].
        # "graficos" (rutas de los PNG ya renderizados en el hilo principal,
        # porque QWidget.grab() no se puede usar fuera de él, más los
        # indicadores) es específico de cada trabajo, ya que cada uno puede
        # cubrir un periodo distinto (rango de fechas o mes).
        self.lista_trabajos = lista_trabajos
        self.carpeta_fotos = carpeta_fotos
        self.mapa_maquinas = mapa_maquinas or {}
        self.usuario = usuarios.SESION_ACTUAL          # el de quien lo lanza, no el que haya al acabar

    def run(self):
        try:
            # Lo genera el núcleo (también lo usa MantPro Web); aquí solo va en segundo plano
            informe_historial.generar_pdf(self.lista_trabajos, self.carpeta_fotos, self.mapa_maquinas,
                                          ruta_logo=os.path.join(DATA_DIR, "Logo.jpg"), usuario=self.usuario)
            self.resultado.emit(True, tt("msg_pdfs_generados", "PDF(s) generado(s) correctamente."))
        except Exception as e:
            self.resultado.emit(False, str(e))
        finally:
            for trabajo in self.lista_trabajos:
                graficos = trabajo.get("graficos")
                if graficos and graficos.get("tmp_dir"):
                    shutil.rmtree(graficos["tmp_dir"], ignore_errors=True)


class BackupThread(QThread):
    """Copia de seguridad automática en segundo plano (al cerrar, cada cierto
    tiempo, tras recibir datos de un móvil, al arrancar o a mano desde
    Archivo > Copias automáticas). Todo lo hace nucleo/copias.py; aquí solo
    se lanza en un hilo y se avisa del progreso y del resultado.

    Con [accion] = "probar" no hace copia: prueba la última (ver
    copias.probar_ultima)."""
    progreso = pyqtSignal(int, int)  # (fotos copiadas, total a copiar)
    resultado = pyqtSignal(bool, str)
    terminado = pyqtSignal(dict)     # resultado completo de copias.hacer_copia

    def __init__(self, carpeta_fotos, carpeta_backups_auto, db_name, db_almacen_name,
                 motivo="cierre", solo_si_hay_cambios=False, config=None, accion="copia"):
        super().__init__()
        self.carpeta_fotos = carpeta_fotos
        self.carpeta_backups_auto = carpeta_backups_auto
        self.rutas_bd = [db_name, db_almacen_name]
        self.motivo = motivo
        self.solo_si_hay_cambios = solo_si_hay_cambios
        self.config = config
        self.accion = accion

    def run(self):
        try:
            if self.accion == "probar":
                prueba = copias.probar_ultima(self.carpeta_backups_auto, self.rutas_bd, self.carpeta_fotos, self.config)
                r = {"hecha": False, "ok": prueba["ok"], "error": "", "integridad": [],
                     "destino_error": "", "prueba": prueba}
            else:
                r = copias.hacer_copia(self.carpeta_fotos, self.carpeta_backups_auto, self.rutas_bd,
                                       self.motivo, self.progreso.emit, self.solo_si_hay_cambios, self.config)
        except Exception as ex:   # no debería pasar: hacer_copia ya recoge los errores
            r = {"hecha": True, "ok": False, "error": str(ex), "integridad": [], "destino_error": "", "prueba": None}
        if r["integridad"]:
            print(f"Aviso: bases de datos que no pasan la comprobación de integridad: {r['integridad']}")
        self.terminado.emit(r)
        self.resultado.emit(r["ok"], r["error"] or r["destino_error"])


class ErrorFicheroCopia(Exception):
    """No se ha podido leer [ruta] al hacer la copia completa ([motivo]: el del sistema)."""

    def __init__(self, ruta, motivo):
        super().__init__(f"{ruta}: {motivo}")
        self.ruta = ruta
        self.motivo = motivo


def escribir_copia_completa(ruta_zip, carpeta_fotos, db_name, db_almacen_name, progreso=None):
    """Un único ZIP (el que restaura Archivo > Restaurar) con las dos bases de datos, las fotos, los documentos y el
    logo. La usan la copia manual y la previa a «Importar todo». Devuelve las bases que no pasan la comprobación de
    integridad (la copia se guarda igualmente)."""
    archivos_fotos = []
    if os.path.exists(carpeta_fotos):
        for root, dirs, files in os.walk(carpeta_fotos):
            for file in files:
                if not cifrado_ficheros.es_temporal(file):
                    archivos_fotos.append(os.path.join(root, file))
    # También los manuales y planos de las máquinas (documentos_maquinas, hermana de la de fotos)
    carpeta_docs = documentos.carpeta_hermana(carpeta_fotos)
    if os.path.isdir(carpeta_docs):
        for root, dirs, files in os.walk(carpeta_docs):
            for file in files:
                # Todo menos los .tmp-* de un guardado a medias: lo mismo que sustituye «Importar todo»
                if not cifrado_ficheros.es_temporal(file):
                    archivos_fotos.append(os.path.join(root, file))
    entradas = [(ruta, os.path.relpath(ruta, os.path.dirname(carpeta_fotos)).replace(os.sep, "/"))
                for ruta in archivos_fotos]
    logo = os.path.join(os.path.dirname(os.path.abspath(db_name)), "Logo.jpg")     # junto a las bases
    if os.path.isfile(logo):
        entradas.append((logo, "Logo.jpg"))

    total = len(entradas) + 2
    hechos = 0
    if progreso:
        progreso(0, total)
    # ZIP temporal que solo se renombra al final (ver BackupThread),
    # con una copia consistente de cada base de datos.
    temporal = ruta_zip + ".tmp"
    dañadas = []
    clave = cifrado_copias.clave_actual()
    try:
        with zipfile.ZipFile(temporal, 'w', zipfile.ZIP_DEFLATED, allowZip64=True) as zipf:
            for ruta_bd in (db_name, db_almacen_name):
                integridad = anadir_bd_a_zip(zipf, ruta_bd, clave)
                if integridad not in (None, "ok"):
                    dañadas.append(f"{os.path.basename(ruta_bd)}: {integridad}")
                hechos += 1
                if progreso:
                    progreso(hechos, total)
            for ruta_archivo, nombre in entradas:
                try:
                    cifrado_copias.escribir_entrada(zipf, ruta_archivo, nombre, clave)
                except OSError as ex:
                    if ex.errno in (errno.ENOSPC, errno.EDQUOT):     # no es culpa de este fichero
                        raise
                    raise ErrorFicheroCopia(ruta_archivo, ex.strerror or str(ex)) from ex
                hechos += 1
                if progreso:
                    progreso(hechos, total)
        os.replace(temporal, ruta_zip)
    except BaseException:
        try:
            os.remove(temporal)
        except OSError:
            pass
        raise
    return dañadas


class BackupManualThread(QThread):
    """Backup manual (Archivo > Backup): un único ZIP con las dos bases de
    datos, todas las fotos y documentos y el logo. Va en un hilo
    aparte solo para poder mostrar una barra de progreso con foco mientras
    se genera, sin congelar la ventana."""
    progreso = pyqtSignal(int, int)
    resultado = pyqtSignal(bool, str, str)  # (éxito, mensaje/error, ruta_zip)

    def __init__(self, ruta_zip, carpeta_fotos, db_name, db_almacen_name):
        super().__init__()
        self.ruta_zip = ruta_zip
        self.carpeta_fotos = carpeta_fotos
        self.db_name = db_name
        self.db_almacen_name = db_almacen_name

    def run(self):
        try:
            # La copia se guarda igualmente, pero se avisa si alguna base de
            # datos no ha pasado la comprobación de integridad.
            dañadas = escribir_copia_completa(self.ruta_zip, self.carpeta_fotos, self.db_name,
                                              self.db_almacen_name, self.progreso.emit)
            self.resultado.emit(True, "\n".join(dañadas), self.ruta_zip)
        except Exception as ex:
            self.resultado.emit(False, str(ex), self.ruta_zip)


class HiloTarea(QThread):
    """Ejecuta trabajo(hilo) fuera del hilo de la ventana; el trabajo puede emitir `progreso` y `fase`.
    `resultado` entrega (valor devuelto, None) o (None, excepción)."""
    progreso = pyqtSignal(int, int)
    fase = pyqtSignal(str)
    resultado = pyqtSignal(object, object)

    def __init__(self, trabajo):
        super().__init__()
        self.trabajo = trabajo

    def run(self):
        try:
            valor = self.trabajo(self)
        except Exception as ex:      # noqa: BLE001  (lo trata la ventana)
            self.resultado.emit(None, ex)
        else:
            self.resultado.emit(valor, None)


class RestoreManualThread(QThread):
    """Restauración manual de un backup (completo o automático). Extrae la BD
    y las fotos necesarias en un hilo aparte para poder mostrar una barra de
    progreso con foco mientras dura la operación."""
    progreso = pyqtSignal(int, int)
    resultado = pyqtSignal(bool, str)

    def __init__(self, archivo_zip, restore_path, carpeta_fotos, es_auto_backup, obtener_fotos_necesarias=None, claves=None):
        super().__init__()
        # Claves para descifrar ({sal: Clave}), ya comprobadas antes de empezar
        self.claves = claves or {}
        self.archivo_zip = archivo_zip
        self.restore_path = restore_path
        self.carpeta_fotos = carpeta_fotos
        # Los auto-backup solo traen la BD en el zip; sus fotos hay que sacarlas
        # de los "fotos_backup_<año>.zip" según lo que diga la BD ya restaurada
        self.es_auto_backup = es_auto_backup
        self.obtener_fotos_necesarias = obtener_fotos_necesarias
        self.usuario = usuarios.SESION_ACTUAL          # el de quien lo lanza, no el que haya al acabar

    def run(self):
        try:
            usuarios.exigir_admin(self.usuario)        # antes de tocar nada: o se restaura todo o nada
        except ValueError:
            self.resultado.emit(False, t("msg_solo_admin_accion"))
            return
        try:
            with zipfile.ZipFile(self.archivo_zip, 'r') as zipf:
                entradas = zipf.namelist()
                total = len(entradas)
                self.progreso.emit(0, total)
                # Primero se descifra y comprueba todo lo que es base de datos
                # antes de tocar nada: si la copia está dañada, no se restaura.
                bases = [n for n in entradas
                         if "/" not in n and cifrado_copias.nombre_real(n).endswith(".db")]
                hechos = 0
                ruta_mant = os.path.join(self.restore_path, "mantenimiento.db")
                identidad = identidad_datos.leer_de(ruta_mant) if os.path.exists(ruta_mant) else None
                for nombre in bases:
                    cifrado_copias.restaurar_bd(
                        zipf, nombre, os.path.join(self.restore_path, cifrado_copias.nombre_real(nombre)), self.claves,
                        usuario=self.usuario)
                    hechos += 1; self.progreso.emit(hechos, total)
                identidad_datos.conservar_al_restaurar(ruta_mant, identidad)
                for nombre in entradas:
                    if nombre in bases:
                        continue
                    cifrado_copias.extraer_entrada(zipf, nombre, self.restore_path, self.claves, usuario=self.usuario)
                    hechos += 1; self.progreso.emit(hechos, total)

            if self.es_auto_backup and self.obtener_fotos_necesarias:
                fotos_necesarias = self.obtener_fotos_necesarias()
                carpeta_backups_auto = os.path.dirname(self.archivo_zip)
                destino_fotos = os.path.join(self.restore_path, os.path.basename(self.carpeta_fotos))
                os.makedirs(destino_fotos, exist_ok=True)
                zips_fotos = [f for f in os.listdir(carpeta_backups_auto)
                              if f.startswith("fotos_backup_") and f.endswith(".zip")]
                total_f = len(zips_fotos)
                self.progreso.emit(0, total_f)
                fallidas = []
                for i, f in enumerate(zips_fotos, start=1):
                    try:
                        with zipfile.ZipFile(os.path.join(carpeta_backups_auto, f), 'r') as zf:
                            for nombre in zf.namelist():
                                if cifrado_copias.nombre_real(nombre) in fotos_necesarias:
                                    try:
                                        cifrado_copias.extraer_entrada(zf, nombre, destino_fotos, self.claves, usuario=self.usuario)
                                    except (cifrado_copias.ErrorCifrado, cifrado_copias.ContrasenaNecesaria):
                                        fallidas.append(cifrado_copias.nombre_real(nombre))
                    except Exception:
                        fallidas.append(f)
                    self.progreso.emit(i, total_f)
                fallidas += self._restaurar_documentos(carpeta_backups_auto)
                if fallidas:
                    # La base de datos ya está restaurada: se avisa de las fotos que faltan
                    self.resultado.emit(True, "\n".join(fallidas[:20]) + ("\n…" if len(fallidas) > 20 else ""))
                    return

            self.resultado.emit(True, "")
        except cifrado_copias.ContrasenaNecesaria:
            self.resultado.emit(False, tt("msg_falta_contrasena_copia", "La copia está cifrada y la contraseña no es la suya."))
        except cifrado_copias.ErrorCifrado as ex:
            self.resultado.emit(False, tt("msg_copia_danada", "La copia está dañada o se ha modificado ({detalle}).").format(detalle=ex))
        except Exception as ex:
            self.resultado.emit(False, str(ex))


    def _restaurar_documentos(self, carpeta_backups_auto):
        """Saca de los ZIP `documentos_backup_*` los documentos de máquina que usa la base de datos restaurada (todos
        si no se puede leer). Devuelve los que no se han podido sacar."""
        zips = [f for f in os.listdir(carpeta_backups_auto)
                if f.startswith(copias.PREFIJO_DOCUMENTOS) and f.endswith(".zip")]
        if not zips:
            return []
        necesarios = _documentos_de_bd(os.path.join(self.restore_path, "mantenimiento.db"))
        destino = documentos.carpeta_documentos(self.restore_path)
        os.makedirs(destino, exist_ok=True)
        fallidas = []
        for f in zips:
            try:
                with zipfile.ZipFile(os.path.join(carpeta_backups_auto, f), 'r') as zf:
                    for nombre in zf.namelist():
                        real = cifrado_copias.nombre_real(nombre)
                        if necesarios is not None and real not in necesarios:
                            continue
                        try:
                            cifrado_copias.extraer_entrada(zf, nombre, destino, self.claves, usuario=self.usuario)
                        except (cifrado_copias.ErrorCifrado, cifrado_copias.ContrasenaNecesaria):
                            fallidas.append(real)
            except Exception:
                fallidas.append(f)
        return fallidas


def _documentos_de_bd(ruta_bd):
    """Ficheros que usan los documentos de máquina, los de contratas (documentos de la contrata y adjuntos de
    trabajos) y los adjuntos de trabajos, pendientes y pedidos (misma carpeta) de las bases de datos restauradas; None si no se puede leer alguna."""
    try:
        con = conexion_bd.conectar(ruta_bd, timeout=10)
        try:
            usados = {f[0] for f in con.execute("SELECT fichero FROM maquina_documentos")}
        finally:
            con.close()
        from ..nucleo import adjuntos, contratas
        carpeta = os.path.dirname(os.path.abspath(ruta_bd))
        return usados | contratas.ficheros_vivos_en(carpeta) | adjuntos.ficheros_vivos_en(carpeta)
    except Exception:
        return None


class RecifrarCopiasThread(QThread):
    """Vuelve a guardar las copias que ya hay en las carpetas de copias con la
    clave nueva (o sin cifrar, si se quita la contraseña)."""
    progreso = pyqtSignal(int, int)
    resultado = pyqtSignal(bool, str)   # (éxito, n.º de copias cambiadas / error)

    def __init__(self, carpetas, conocidas, nueva):
        super().__init__()
        self.carpetas = carpetas
        self.conocidas = conocidas
        self.nueva = nueva

    def run(self):
        try:
            zips = []
            for carpeta in self.carpetas:
                for ruta in cifrado_copias.zips_de_copias(carpeta):
                    if ruta not in zips:
                        zips.append(ruta)
            total = cifrado_copias.entradas_de(zips)
            hechos = [0]
            self.progreso.emit(0, total)

            def _paso():
                hechos[0] += 1
                self.progreso.emit(hechos[0], total)

            cambiadas = 0
            for ruta in zips:
                if cifrado_copias.recifrar_zip(ruta, self.conocidas, self.nueva, _paso):
                    cambiadas += 1
            self.resultado.emit(True, str(cambiadas))
        except Exception as ex:
            self.resultado.emit(False, str(ex))
