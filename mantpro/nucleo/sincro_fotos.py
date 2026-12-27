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

"""Sincronizar las fotos de este PC con la carpeta de su empresa en MantPro Cloud.

El mismo mecanismo sincroniza también los DOCUMENTOS de las máquinas (manuales, planos: nucleo/documentos.py): todo
trabaja con un «tipo» de fichero (FOTOS o DOCUMENTOS) que define su carpeta local, su fichero de estado, su ruta en
la API de la nube, qué nombres viajan y qué usa este PC. Sin indicar tipo, todo funciona con las fotos, como siempre.

Los trabajos solo guardan el NOMBRE de sus fotos (`[FOTO: x.jpg]`), y ese texto ya viaja con los datos
(`sincro_nube.py`). Aquí viajan los FICHEROS, que nunca se editan: se crean o se borran.

Cada pasada (`sincronizar`) hace, por este orden:
  1. Avisa a la nube de las fotos que este PC ha borrado (las anota `anotar_borradas`, desde la limpieza de
     fotos sin uso). La nube las borra salvo las que algún registro suyo siga usando.
  2. Pide la lista de la nube (nombre y tamaño).
  3. SUBE las que hay aquí y la nube no tiene. Un nombre que la nube ya tiene con otro tamaño es un conflicto:
     gana la de la nube y no se toca ninguna.
  4. BAJA las que usa algún trabajo, pendiente, máquina o artículo de este PC y le faltan aquí. Nunca baja las
     que nadie usa aquí (la limpieza de fotos sin uso las borraría y volverían a bajar).

Es reanudable: no guarda un «hasta dónde llegué», compara cada vez la lista de la nube con la carpeta, así que si
se corta (sin internet, MantPro se cierra) la siguiente pasada sigue donde se quedó, y subir dos veces no duplica
nada. Va en un hilo propio y nunca bloquea la sincronización de datos. Sin Qt, para poder probarla a fondo.

El estado (qué borrados faltan por avisar, qué ficheros se rechazaron) va en `sync_fotos.json` (`sync_documentos.json`
para los documentos) FUERA de las bases de datos, como el de la sincronización de datos."""

import json
import os
import re
import threading
from datetime import datetime, timezone
from urllib.parse import quote

import requests

from . import cifrado_ficheros, conexion_bd, nube
from .seguridad import (EXTENSIONES_FOTO, TAMANO_MAXIMO_DOCUMENTO, documento_valido, escribir_atomico, foto_valida,
                        tamano_maximo)

ARCHIVO_ESTADO = "sync_fotos.json"
CARPETA_FOTOS = "fotos_recibidas"
LOCALES_PROPIOS = {"Logo.jpg", "icono.png"}          # imágenes de MantPro, no son de ningún trabajo
PAGINA = 1000
LOTE_BORRADOS = 200
TIMEOUT_FICHERO = 120
SEGUNDOS_ENTRE_PASADAS = 600                         # sin cambios de datos, se revisa como mucho cada 10 minutos
SEGUNDOS_SIN_SUBIR = 1800                            # con la nube llena o la licencia caducada, no se insiste en subir antes de esto

_NOMBRE = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_.-]{0,150}$")
_NOMBRES_EN_TEXTO = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,150}\.(?:%s)" % "|".join(e[1:] for e in sorted(EXTENSIONES_FOTO)), re.I)
_NOMBRES_DOCUMENTO = re.compile(r"doc_[0-9a-f]{32}\.(?:pdf|jpg|jpeg|png|webp)", re.I)
_DOCUMENTO = re.compile(r"^doc_[0-9a-f]{32}\.(?:pdf|jpg|jpeg|png|webp)$")


class TipoFichero:
    """Qué se sincroniza: carpeta local, fichero de estado, ruta de la API de la nube, qué nombres viajan, qué usa
    este PC y los códigos de error propios. Cada tipo tiene su cerrojo (una sola pasada a la vez de cada uno)."""

    def __init__(self, nombre, carpeta, archivo_estado, ruta_api, clave_lista, sincronizable, en_uso, tamano_maximo,
                 valido, no_existe, descartan, limpia_sin_uso=False):
        self.nombre, self.carpeta, self.archivo_estado = nombre, carpeta, archivo_estado
        self.ruta_api, self.clave_lista = ruta_api, clave_lista
        self.sincronizable, self.en_uso, self.tamano_maximo, self.valido = sincronizable, en_uso, tamano_maximo, valido
        self.no_existe, self.descartan, self.limpia_sin_uso = no_existe, descartan, limpia_sin_uso
        self.cerrojo = threading.Lock()
        # Alguien pidió una pasada mientras otra estaba en marcha; la siguiente sincronización de datos la lanza
        # (hace_falta) en vez de esperar 10 minutos
        self.otra_pasada = threading.Event()
        self.en_curso = None                         # progreso de la pasada en marcha (solo en memoria)


def _es_foto(nombre):
    """True si [nombre] es una foto de trabajo que puede viajar: nombre sencillo, extensión de imagen y no una de
    las imágenes propias de MantPro (logo, icono, etiquetas QR)."""
    return (isinstance(nombre, str) and bool(_NOMBRE.match(nombre)) and ".." not in nombre
            and os.path.splitext(nombre)[1].lower() in EXTENSIONES_FOTO
            and nombre not in LOCALES_PROPIOS and not nombre.startswith("QR_") and not _DOCUMENTO.match(nombre))


def _es_documento(nombre):
    """True si [nombre] es un documento de máquina (`doc_<hex>.<ext>`): nunca una foto ni otro nombre."""
    return isinstance(nombre, str) and bool(_DOCUMENTO.match(nombre))


FOTOS = TipoFichero("fotos", CARPETA_FOTOS, ARCHIVO_ESTADO, "/sync/fotos", "fotos", _es_foto,
                    lambda carpeta: fotos_en_uso(carpeta), tamano_maximo,
                    lambda ruta: foto_valida(ruta, cabecera_amplia=True), "foto_no_existe",
                    {"foto_no_valida", "foto_demasiado_grande", "tipo_no_permitido", "nombre_invalido", "foto_vacia"})
DOCUMENTOS = TipoFichero("documentos", "documentos_maquinas", "sync_documentos.json", "/sync/documentos", "documentos",
                         _es_documento, lambda carpeta: documentos_en_uso(carpeta), lambda nombre: TAMANO_MAXIMO_DOCUMENTO,
                         documento_valido, "documento_no_existe",
                         {"documento_no_valido", "documento_demasiado_grande", "tipo_no_permitido", "nombre_invalido",
                          "documento_vacio"}, limpia_sin_uso=True)
_cerrojo = FOTOS.cerrojo                             # una sola pasada de fotos a la vez (nombre de siempre)
SEGUNDOS_RECHAZO_BAJADA = 7 * 24 * 3600              # una bajada rechazada se reintenta pasado este tiempo
SEGUNDOS_LIMPIEZA = 3600                             # un documento sin uso no se borra hasta que lleva así una hora


def __getattr__(nombre):
    # Compatibilidad: `_en_curso` era una variable del módulo (el progreso de la pasada de fotos)
    if nombre == "_en_curso":
        return FOTOS.en_curso
    raise AttributeError(nombre)


def _marcar(fase, hecho, total, tipo=FOTOS):
    tipo.en_curso = {"fase": fase, "hecho": int(hecho), "total": int(total)}

# Códigos que paran la pasada (se reintenta más tarde) frente a los que solo descartan ESA foto
# Con estos dos NO se puede subir, pero sí BAJAR: se deja de subir y se sigue con las bajadas
_SOLO_BAJAR = {"almacenamiento_lleno", "licencia_caducada"}
_DESCARTAN = FOTOS.descartan


# ---------------------------------------------------------------- estado en disco

def carpeta_fotos(carpeta=None, tipo=FOTOS):
    """La carpeta local del tipo (por defecto la de las fotos)."""
    return os.path.join(nube._carpeta(carpeta), tipo.carpeta)


def _ruta_estado(carpeta=None, tipo=FOTOS):
    return os.path.join(nube._carpeta(carpeta), tipo.archivo_estado)


def estado(carpeta=None, tipo=FOTOS):
    try:
        with open(_ruta_estado(carpeta, tipo), encoding="utf-8") as f:
            e = json.load(f)
        if not isinstance(e, dict):
            raise ValueError
    except (OSError, ValueError):
        e = {}
    e.setdefault("borrar", [])
    e.setdefault("rechazadas", {})
    e.setdefault("ultima", None)
    e.setdefault("resultado", None)
    e.setdefault("sin_subir", None)          # {"motivo": código, "desde": ISO}: la nube no deja subir (llena o caducada)
    return e


def _guardar(e, carpeta=None, tipo=FOTOS):
    ruta = _ruta_estado(carpeta, tipo)
    escribir_atomico(ruta, json.dumps(e, ensure_ascii=False, indent=1))
    try:
        os.chmod(ruta, 0o600)
    except OSError:
        pass


def resumen_estado(carpeta=None, tipo=FOTOS):
    """Para el diálogo: {"pendientes": fotos que quedaron sin subir en la última pasada (None si aún no hay ninguna),
    "motivo": por qué no se puede subir (almacenamiento_lleno, licencia_caducada) o None, "ultima": cuándo}."""
    e = estado(carpeta, tipo)
    resultado = e.get("resultado") or {}
    motivo = (e.get("sin_subir") or {}).get("motivo")
    return {"pendientes": resultado.get("pendientes") if e.get("ultima") else None, "motivo": motivo, "ultima": e.get("ultima"),
            "en_curso": dict(tipo.en_curso) if (tipo.en_curso and tipo.cerrojo.locked()) else None}


def es_sincronizable(nombre, tipo=FOTOS):
    """True si [nombre] es un fichero del [tipo] que puede viajar (por defecto, una foto de trabajo)."""
    return tipo.sincronizable(nombre)


def anotar_borradas(nombres, carpeta=None, tipo=FOTOS):
    """Apunta ficheros que este PC acaba de borrar, para avisar a la nube en la próxima pasada. Solo hace algo si
    este PC sincroniza con MantPro Cloud. Nunca lanza (no debe impedir limpiar)."""
    try:
        from . import sincro_nube
        if sincro_nube.estado(carpeta) is None:
            return 0
        validos = [n for n in nombres if es_sincronizable(n, tipo)]
        if not validos:
            return 0
        e = estado(carpeta, tipo)
        e["borrar"] = sorted(set(e["borrar"]) | set(validos))
        _guardar(e, carpeta, tipo)
        return len(validos)
    except Exception as ex:      # noqa: BLE001
        print(f"Nube ({tipo.nombre}): no se pudieron anotar los borrados ({ex})")
        return 0


# ---------------------------------------------------------------- qué usa este PC

def fotos_en_uso(carpeta=None):
    """Nombres de foto que usan los datos de este PC (la misma regla que la limpieza de fotos sin uso): las
    marcas [FOTO:], [FOTO_DESPUES:] y [FOTOS:] de trabajos y pendientes, la foto de cada máquina y de cada artículo."""
    c = nube._carpeta(carpeta)
    usadas = set()

    def leer(base, sentencia):
        try:
            con = conexion_bd.conectar(os.path.join(c, base), timeout=10)
        except Exception:      # noqa: BLE001
            return
        try:
            for (texto,) in con.execute(sentencia):
                if texto:
                    usadas.update(_NOMBRES_EN_TEXTO.findall(texto))
        except conexion_bd.sqlite3.Error:
            pass
        finally:
            con.close()

    leer("mantenimiento.db", "SELECT descripcion FROM tareas")
    leer("mantenimiento.db", "SELECT firma FROM tareas WHERE firma IS NOT NULL")      # firmas del cliente
    leer("mantenimiento.db", "SELECT detalles FROM pendientes")
    leer("mantenimiento.db", "SELECT datos FROM papelera")                # lo que está en la papelera se puede restaurar
    leer("mantenimiento.db", "SELECT foto FROM maquinas WHERE foto IS NOT NULL")
    leer("almacen.db", "SELECT foto FROM materiales WHERE foto IS NOT NULL")
    return {n for n in usadas if es_sincronizable(n)}


def documentos_en_uso(carpeta=None):
    """Nombres de fichero que usan los documentos de máquina de este PC (tabla `maquina_documentos`), solo de
    máquinas que existen, más los de contratas (`contrata_documentos` de proveedores que existen y
    `trabajo_adjuntos_contrata` de trabajos que existen) y los adjuntos de trabajos, pendientes y pedidos (`trabajo_adjuntos`
    y `pedido_adjuntos`; misma carpeta). None si no se ha podido leer la base de datos (clave no disponible, base bloqueada, falta la
    tabla…): quien lo use no debe borrar ni bajar nada en ese caso, un «nadie usa nada» falso borraría documentos."""
    for base in ("mantenimiento.db", "almacen.db"):         # conectar() crearía una base que falta: no se toca nada
        if not os.path.isfile(os.path.join(nube._carpeta(carpeta), base)):
            return None
    try:
        con = conexion_bd.conectar(os.path.join(nube._carpeta(carpeta), "mantenimiento.db"), timeout=10)
    except Exception:      # noqa: BLE001
        return None
    try:
        usados = {n for (n,) in con.execute(
            "SELECT d.fichero FROM maquina_documentos d JOIN maquinas m ON m.id = d.maquina_id") if _es_documento(n)}
    except Exception:      # noqa: BLE001
        return None
    finally:
        con.close()
    try:
        from . import adjuntos, contratas
        usados |= {n for n in contratas.ficheros_vivos_en(nube._carpeta(carpeta)) if _es_documento(n)}
        usados |= {n for n in adjuntos.ficheros_vivos_en(nube._carpeta(carpeta)) if _es_documento(n)}
    except Exception:      # noqa: BLE001  (sin poder leer las contratas, no se sabe qué hay vivo: ni borrar ni bajar)
        return None
    return usados


def _locales(carpeta=None, tipo=FOTOS):
    ruta = carpeta_fotos(carpeta, tipo)
    try:
        # Tamaño del contenido EN CLARO (lo que se compara con la nube), aunque en disco esté cifrado
        locales = {}
        for e in os.scandir(ruta):
            if e.is_file() and es_sincronizable(e.name, tipo):
                try:
                    locales[e.name] = cifrado_ficheros.tamano_claro(e.path)
                except (OSError, cifrado_ficheros.ErrorCifrado):
                    continue                   # ilegible o dañado: no se sincroniza
        return locales
    except OSError:
        return {}


def _limpiar_sin_uso(carpeta, tipo, locales, usadas, en_nube):
    """Quita de la carpeta local los ficheros que ningún dato de este PC usa (p. ej. el documento que quitó otro PC),
    salvo los de la última hora (puede que su fila aún se esté guardando) y los que la nube no tiene con el mismo
    tamaño (si no, este sería el único sitio donde existen). Los saca también de [locales]."""
    limite = datetime.now().timestamp() - SEGUNDOS_LIMPIEZA
    for n in [n for n in locales if n not in usadas and en_nube.get(n) == locales[n]]:
        ruta = os.path.join(carpeta_fotos(carpeta, tipo), n)
        try:
            if os.path.getmtime(ruta) < limite:
                os.remove(ruta)
                del locales[n]
        except OSError:
            pass


# ---------------------------------------------------------------- la nube (red)

# Errores internos de NubeFotos.bajar que afectan a UN fichero (la pasada sigue con los demás)
ERROR_DE_FICHERO = "error_de_fichero"
ERROR_DE_DISCO = "error_de_disco"


class NubeFotos:
    """Habla con `/sync/fotos` de la nube. Cada método devuelve (resultado, None) o (None, código de error).
    Las pruebas lo sustituyen por uno falso con los mismos cuatro métodos."""

    def __init__(self, token, tipo=FOTOS):
        self.token = token
        self.tipo = tipo

    def _cab(self, extra=None):
        return dict({"Authorization": "Bearer " + self.token}, **(extra or {}))

    def _error(self, r):
        try:
            cuerpo = r.json()
            codigo = cuerpo.get("error") if isinstance(cuerpo, dict) else None
        except ValueError:
            return nube.RESPUESTA_NO_VALIDA
        return codigo if isinstance(codigo, str) and codigo else nube.RESPUESTA_NO_VALIDA

    def listar(self, despues="", limite=PAGINA):
        return nube._peticion("GET", f"{self.tipo.ruta_api}?limite={int(limite)}&despues={quote(despues)}", None, self.token, timeout=60)

    def borrar(self, nombres):
        return nube._peticion("POST", f"{self.tipo.ruta_api}/borrar", {"nombres": list(nombres)}, self.token, timeout=60)

    def subir(self, nombre, contenido, sha256):
        base = nube.url_base()
        if not nube._url_valida(base):
            return None, nube.URL_NO_VALIDA
        try:
            # [contenido] puede ser un LectorEnClaro (sin tell/seek, se envía por trozos): el Content-Length va explícito
            r = requests.put(f"{base}{self.tipo.ruta_api}/{quote(nombre)}", data=contenido, timeout=TIMEOUT_FICHERO,
                             headers=self._cab({"X-Sha256": sha256, "Content-Type": "application/octet-stream",
                                                "Content-Length": str(len(contenido))}))
        except (requests.RequestException, OSError):
            return None, nube.SIN_CONEXION
        if r.status_code >= 400:
            return None, self._error(r)
        try:
            return r.json(), None
        except ValueError:
            return None, nube.RESPUESTA_NO_VALIDA

    def bajar(self, nombre, destino, maximo=None):
        """Baja [nombre] escribiéndolo por trozos en el fichero abierto [destino] (nunca entero en memoria).
        Devuelve (bytes_escritos, error). Si llega más de [maximo] bytes, corta y da RESPUESTA_NO_VALIDA."""
        base = nube.url_base()
        if not nube._url_valida(base):
            return None, nube.URL_NO_VALIDA
        r = None
        try:
            try:
                r = requests.get(f"{base}{self.tipo.ruta_api}/{quote(nombre)}", headers=self._cab(), timeout=TIMEOUT_FICHERO,
                                 stream=True)
            except (requests.RequestException, OSError):
                return None, nube.SIN_CONEXION            # no se llega a la nube: se para la pasada
            if r.status_code == 500 and r.headers.get("X-Error"):
                return None, ERROR_DE_FICHERO             # la nube no puede descifrar ESE fichero: se salta
            if r.status_code != 200:
                return None, self._error(r)
            total = 0
            try:
                for trozo in r.iter_content(1024 * 1024):
                    total += len(trozo)
                    if maximo is not None and total > maximo:
                        return None, ERROR_DE_FICHERO     # de más: ese fichero no cuadra, se salta
                    try:
                        destino.write(trozo)
                    except OSError:
                        return None, ERROR_DE_DISCO       # disco lleno o similar: es de aquí, no de la red
            except (requests.RequestException, OSError):
                return None, ERROR_DE_FICHERO             # corte a mitad del cuerpo: ese fichero se reintenta luego
            return total, None
        finally:
            if r is not None:
                r.close()


# ---------------------------------------------------------------- una pasada

def _lista_de_la_nube(nube_fotos, tipo=FOTOS):
    """Todos los ficheros del tipo que hay en la nube: ({nombre: tamaño}, código de error)."""
    todas, despues = {}, ""
    while True:
        res, err = nube_fotos.listar(despues, PAGINA)
        if err:
            return None, err
        fotos = res.get(tipo.clave_lista) if isinstance(res, dict) else None
        if not isinstance(fotos, list):
            return None, nube.RESPUESTA_NO_VALIDA
        for f in fotos:
            if isinstance(f, dict) and isinstance(f.get("nombre"), str) and isinstance(f.get("bytes"), int):
                todas[f["nombre"]] = f["bytes"]
        if not res.get("hay_mas") or not fotos:
            return todas, None
        despues = fotos[-1]["nombre"]


def _avisar_borrados(nube_fotos, e, carpeta, resumen, tipo=FOTOS):
    pendientes = [n for n in e["borrar"] if not os.path.exists(os.path.join(carpeta_fotos(carpeta, tipo), n))]
    e["borrar"] = pendientes                  # si la foto ha vuelto a existir aquí, ya no hay que borrarla
    for i in range(0, len(pendientes), LOTE_BORRADOS):
        lote = pendientes[i:i + LOTE_BORRADOS]
        res, err = nube_fotos.borrar(lote)
        if err:
            return err
        resumen["borradas_en_nube"] += len(res.get("borradas") or [])
        e["borrar"] = [n for n in e["borrar"] if n not in lote]      # borradas, no existían o las sigue usando alguien
        _guardar(e, carpeta, tipo)
    return None


def sincronizar(carpeta=None, nube_fotos=None, progreso=None, parar=None, tipo=FOTOS):
    """Una pasada completa. Devuelve (resumen, None) o (resumen_parcial, código de error). [parar]: función que
    devuelve True si hay que dejarlo (MantPro se cierra). [progreso](texto, hecho, total): para el diálogo."""
    if not tipo.cerrojo.acquire(blocking=False):
        tipo.otra_pasada.set()
        return None, "ocupado"
    try:
        # Antes de leer nada: lo que se pida a partir de aquí vuelve a poner la marca y no se pierde
        tipo.otra_pasada.clear()
        if nube_fotos is None:
            tk = nube.token(carpeta)
            if not nube.sesion(carpeta) or not tk:
                return None, nube.SIN_SESION
            nube_fotos = NubeFotos(tk, tipo)
        resumen = {"subidas": 0, "bajadas": 0, "borradas_en_nube": 0, "rechazadas": 0, "conflictos": 0, "pendientes": 0}
        e = estado(carpeta, tipo)
        avisar = progreso or (lambda *a: None)
        parado = parar or (lambda: False)

        err = _avisar_borrados(nube_fotos, e, carpeta, resumen, tipo)
        if err:
            return resumen, err
        en_nube, err = _lista_de_la_nube(nube_fotos, tipo)
        if err:
            return resumen, err
        locales = _locales(carpeta, tipo)
        usadas = tipo.en_uso(carpeta)
        if usadas is None:
            # No se ha podido saber qué usa este PC: ni se limpia ni se baja (solo se sube y se avisa de borrados)
            usadas_conocidas = False
            usadas = set()
        else:
            usadas_conocidas = True
        if tipo.limpia_sin_uso and usadas_conocidas:
            _limpiar_sin_uso(carpeta, tipo, locales, usadas, en_nube)

        # --- subir lo que la nube no tiene (salvo que la nube haya dicho hace poco que no deja subir)
        error_subida = None
        if e["sin_subir"]:
            try:
                desde = datetime.fromisoformat(e["sin_subir"]["desde"])
                if (datetime.now(timezone.utc).replace(tzinfo=None) - desde).total_seconds() < SEGUNDOS_SIN_SUBIR:
                    error_subida = e["sin_subir"]["motivo"]
            except (KeyError, ValueError, TypeError):
                pass
        por_subir = []
        for n in sorted(locales):
            if n in en_nube:
                if en_nube[n] != locales[n]:
                    resumen["conflictos"] += 1
                continue
            rechazo = e["rechazadas"].get(n)
            if rechazo and rechazo.get("bytes") == locales[n]:
                resumen["rechazadas"] += 1
                continue
            por_subir.append(n)
        resumen["pendientes"] = len(por_subir)
        for i, n in enumerate(por_subir if error_subida is None else []):
            if parado():
                return resumen, "parado"
            avisar(n, i, len(por_subir))
            _marcar("subiendo", len(locales) - len(por_subir) + i, len(locales), tipo)     # «231 de 341»: contando las que ya estaban
            ruta = os.path.join(carpeta_fotos(carpeta, tipo), n)
            try:
                if locales[n] > tipo.tamano_maximo(n) or locales[n] == 0:
                    raise ValueError(("foto_" if tipo is FOTOS else "documento_") + ("demasiado_grande" if locales[n] else ("vacia" if tipo is FOTOS else "vacio")))
                sha = cifrado_ficheros.huella_claro(ruta)     # en streaming y del claro: por la red viaja siempre sin cifrar
            except (OSError, ValueError, cifrado_ficheros.ErrorCifrado) as ex:
                if isinstance(ex, ValueError):
                    e["rechazadas"][n] = {"bytes": locales[n], "motivo": str(ex)}
                    resumen["rechazadas"] += 1
                continue                       # desapareció o no se puede leer ahora: se mira otra vez más tarde
            try:
                with cifrado_ficheros.LectorEnClaro(ruta) as lector:
                    _, err = nube_fotos.subir(n, lector, sha)
            except (OSError, ValueError, cifrado_ficheros.ErrorCifrado):
                continue                       # fallo leyendo a mitad (nunca es un rechazo): se mira otra vez más tarde
            if err in tipo.descartan:
                e["rechazadas"][n] = {"bytes": locales[n], "motivo": err}
                resumen["rechazadas"] += 1
                continue
            if err == "nombre_en_uso":
                resumen["conflictos"] += 1
                continue
            if err in _SOLO_BAJAR:
                error_subida = err
                e["sin_subir"] = {"motivo": err, "desde": nube._ahora_iso()}
                break                          # no se puede subir más, pero las bajadas siguen
            if err:
                _guardar(e, carpeta, tipo)
                return resumen, err
            resumen["subidas"] += 1
            resumen["pendientes"] -= 1
        if error_subida is None:
            e["sin_subir"] = None              # volvió a poder subir (o no había nada que subir)

        # --- bajar lo que usan los datos de este PC y falta aquí
        necesarias = []
        for n in sorted(usadas) if usadas_conocidas else []:
            if n in locales or n not in en_nube:
                continue
            if _rechazo_vigente(e["rechazadas"].get(n), en_nube[n]):          # ya se bajó y no valía
                resumen["rechazadas"] += 1
                continue
            necesarias.append(n)
        for i, n in enumerate(necesarias):
            if parado():
                return resumen, "parado"
            avisar(n, i, len(necesarias))
            _marcar("bajando", i, len(necesarias), tipo)
            resultado, err = _bajar_foto(carpeta, n, nube_fotos, en_nube.get(n), tipo)
            if err == tipo.no_existe:
                continue
            if err:
                _guardar(e, carpeta, tipo)
                return resumen, err
            if resultado == "cortada":
                continue
            if resultado == "guardada":
                resumen["bajadas"] += 1
                e["rechazadas"].pop(n, None)
            else:
                if resultado == "no_valida":
                    e["rechazadas"][n] = {"bytes": en_nube[n], "fecha": nube._ahora_iso(),
                                          "motivo": "foto_no_valida" if tipo is FOTOS else "documento_no_valido"}
                resumen["rechazadas"] += 1

        e["ultima"] = nube._ahora_iso()
        e["resultado"] = dict(resumen)
        _guardar(e, carpeta, tipo)
        return resumen, error_subida
    finally:
        tipo.en_curso = None
        tipo.cerrojo.release()


def _rechazo_vigente(rechazo, tamano):
    """True si [rechazo] (un apunte de `rechazadas`) sigue valiendo para no volver a bajar ese fichero: mismo tamaño y
    de hace menos de SEGUNDOS_RECHAZO_BAJADA (un fallo pasajero no lo deja sin bajar para siempre). Sin fecha, caducado."""
    if not rechazo or rechazo.get("bytes") != tamano:
        return False
    try:
        desde = datetime.fromisoformat(rechazo["fecha"])
        pasado = (datetime.now(timezone.utc).replace(tzinfo=None) - desde).total_seconds()
    except (KeyError, ValueError, TypeError):
        return False
    return 0 <= pasado < SEGUNDOS_RECHAZO_BAJADA


def _bajar_foto(carpeta, nombre, nube_fotos, esperado, tipo=FOTOS):
    """Baja un fichero de la nube directamente a un temporal (por trozos, nunca entero en memoria), comprobando que
    de verdad es lo que dice su extensión (lo que llega de fuera no es de fiar), y lo publica de golpe.
    Devuelve (estado, error): estado "guardada", "rechazada", "no_valida" (no es lo que dice su extensión) o "cortada" (el tamaño no es el que dice la nube:
    no se guarda y se reintenta en la próxima pasada); con error de la nube, (None, error)."""
    if not es_sincronizable(nombre, tipo):
        return "rechazada", None
    destino_dir = carpeta_fotos(carpeta, tipo)
    cifrado_ficheros.carpeta_privada(destino_dir)
    destino = os.path.join(destino_dir, nombre)
    if os.path.exists(destino):
        return "guardada", None
    temporal = os.path.join(destino_dir, f".bajando-{os.getpid()}-{threading.get_ident()}{os.path.splitext(nombre)[1].lower()}")
    try:
        with open(temporal, "wb") as f:
            escritos, err = nube_fotos.bajar(nombre, f, min(esperado, tipo.tamano_maximo(nombre)))
        if err == ERROR_DE_DISCO:
            return "rechazada", None
        if err == ERROR_DE_FICHERO:
            print(f"Sincro: {nombre} no se ha podido bajar entero: se reintenta en la próxima pasada")
            return "cortada", None
        if err:
            return None, err
        if escritos != esperado:
            # llegó cortada (o la nube falló a mitad de un fichero cifrado): no se guarda
            print(f"Sincro: {nombre} ha llegado con {escritos} bytes y la nube dice {esperado}: no se guarda")
            return "cortada", None
        if not escritos or not tipo.valido(temporal):          # la validación se hace sobre el claro, antes de cifrar
            return "no_valida", None
        cifrado_ficheros.publicar(temporal, destino)      # cifra si toca, permisos configurados y os.replace
        return "guardada", None
    except (OSError, cifrado_ficheros.ErrorCifrado):
        return "rechazada", None
    finally:
        try:
            os.remove(temporal)
        except OSError:
            pass


# ---------------------------------------------------------------- en segundo plano

def hace_falta(resumen, carpeta=None, tipo=FOTOS):
    """True si conviene una pasada de fotos tras una sincronización de datos: cuando ha subido o bajado algo
    (puede haber fotos nuevas en un lado o en otro), se pidió una pasada mientras otra estaba en marcha, nunca se ha
    hecho una pasada o hace más de 10 minutos."""
    if tipo.otra_pasada.is_set():
        return True
    if resumen and (resumen.get("enviados") or resumen.get("aplicados")):
        return True
    ultima = estado(carpeta, tipo).get("ultima")
    if not ultima:
        return True
    try:
        antes = datetime.fromisoformat(ultima.replace("Z", "+00:00"))
        if antes.tzinfo is None:
            antes = antes.replace(tzinfo=timezone.utc)
        return (datetime.now(timezone.utc) - antes).total_seconds() > SEGUNDOS_ENTRE_PASADAS
    except ValueError:
        return True


def lanzar_en_segundo_plano(carpeta=None, al_terminar=None, tipo=FOTOS):
    """Una pasada en un hilo propio «demonio». Devuelve el hilo, o None si ya hay una en marcha."""
    if tipo.cerrojo.locked():
        tipo.otra_pasada.set()
        return None

    def tarea():
        try:
            resumen, error = sincronizar(carpeta, tipo=tipo)
        except Exception as ex:      # noqa: BLE001  (un fallo aquí nunca debe tumbar nada más)
            resumen, error = None, f"fallo_inesperado: {ex!r}"
            print(f"Nube ({tipo.nombre}): {error}")
        if al_terminar:
            al_terminar(resumen, error)
    hilo = threading.Thread(target=tarea, name=f"sincronizacion-{tipo.nombre}", daemon=True)
    hilo.start()
    return hilo
