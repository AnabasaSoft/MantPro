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

"""Archivo > Exportar todo / Importar todo (el motor es nucleo/exportacion_completa.py)."""

import os
from datetime import datetime
from html import escape

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (QDialog, QFileDialog, QInputDialog, QLabel, QLineEdit, QMessageBox, QProgressBar,
                             QVBoxLayout)

from ...idiomas import t, formato_fecha_localizada, get_idioma
from ..comun import tt
from ..dialogos.nube import texto_error
from ..dialogos.sistema import DialogoContrasenaExportacion
from ..hilos import ErrorFicheroCopia, HiloTarea, escribir_copia_completa
from ...nucleo import conexion_bd, documentos, exportacion_completa, nube, sincro_fotos, sincro_nube, usuarios
from ...nucleo.rutas import DATA_DIR

_ERRORES = {
    "no_es_mantpro": "El fichero no es una exportación de MantPro.",
    "contrasena": "La contraseña no es correcta.",
    "version_nueva": "El fichero se ha hecho con una versión de MantPro más nueva. Actualiza MantPro y vuelve a probar.",
    "incompatible": "El fichero es de una versión antigua que no se puede importar en esta.",
    "danado": "El fichero está dañado o se ha modificado.",
    "copia_previa": "No se ha podido hacer la copia de seguridad previa.",
    "sin_espacio": "No queda espacio en el disco.",
    "es_e": "No se ha podido leer o escribir un fichero.",
}

# Esperas máximas (segundos) a lo que esté en marcha antes de importar
_ESPERA_TRABAJO = 120
_ESPERA_CERROJOS = 300


class _Ocupado(Exception):
    """Algo que estaba en marcha no termina: se deja la importación sin haber tocado nada."""

# Lo que se cuenta en los resúmenes: (tabla, clave de texto, texto por defecto)
_PRINCIPALES = (
    ("mant.usuarios", "exp_n_usuarios", "Usuarios"),
    ("mant.maquinas", "exp_n_maquinas", "Máquinas"),
    ("mant.tareas", "exp_n_tareas", "Trabajos"),
    ("mant.pendientes", "exp_n_pendientes", "Pendientes"),
    ("alma.materiales", "exp_n_articulos", "Artículos"),
    ("alma.proveedores", "exp_n_proveedores", "Proveedores"),
)

_TEMPORIZADORES = ("temporizador_copias", "temporizador_copia_movil", "temporizador_nube",
                   "temporizador_cambios_nube", "temporizador_resultado_nube", "temporizador_cuenta_nube")


class _DialogoProgreso(QDialog):
    """Barra de progreso que no se puede cerrar (ni con Escape) mientras el hilo trabaja."""

    def __init__(self, parent, titulo, texto):
        super().__init__(parent)
        self.setWindowTitle(titulo)
        self.setMinimumWidth(460)
        self.setWindowModality(Qt.WindowModality.ApplicationModal)
        self.setWindowFlags(Qt.WindowType.Dialog | Qt.WindowType.CustomizeWindowHint | Qt.WindowType.WindowTitleHint)
        l = QVBoxLayout(self)
        self.texto = QLabel(texto)
        self.texto.setWordWrap(True)
        l.addWidget(self.texto)
        self.barra = QProgressBar()
        self.barra.setRange(0, 0)
        l.addWidget(self.barra)

    def reject(self):
        pass

    def avanzar(self, hechos, total):
        if total:
            self.barra.setRange(0, total)
            self.barra.setValue(hechos)

    def cambiar_fase(self, texto):
        self.texto.setText(texto)
        self.barra.setRange(0, 0)


def _texto_tamano(n):
    mb = n / (1024 * 1024)
    valor = f"{n / 1024:.0f} KB" if mb < 1 else f"{mb:.1f} MB"
    return valor if get_idioma() in ("en", "zh") else valor.replace(".", ",")


def _lineas_recuentos(recuentos, ficheros):
    lineas = [f"{tt(clave, defecto)}: {recuentos.get(tabla, 0)}" for tabla, clave, defecto in _PRINCIPALES]
    return lineas + [f"{tt('exp_n_ficheros', 'Fotos y documentos')}: {ficheros}"]


def _tabla_recuentos(resumen):
    """Tabla «ahora / después» de la confirmación."""
    filas = [(tt(clave, defecto), resumen["actuales"].get(tabla, 0), resumen["recuentos"].get(tabla, 0))
             for tabla, clave, defecto in _PRINCIPALES]
    filas.append((tt("exp_n_ficheros", "Fotos y documentos"), resumen["ficheros_actuales"], resumen["ficheros"]))
    html = (f"<table cellspacing='0' cellpadding='3'><tr><th></th><th>{escape(tt('exp_hdr_ahora', 'Ahora'))}</th>"
            f"<th>{escape(tt('exp_hdr_despues', 'Después'))}</th></tr>")
    for nombre, antes, despues in filas:
        html += f"<tr><td>{escape(nombre)}</td><td align='right'>{antes}</td><td align='right'>{despues}</td></tr>"
    return html + "</table>"


class AccionesExportacionCompleta:
    """Exportar e importar TODOS los datos en un fichero .mantpro (solo administradores).

    Mixin de MaintenanceApp."""

    def _rutas_exportacion(self):
        return {"carpeta_fotos": self.carpeta_fotos,
                "carpeta_documentos": documentos.carpeta_hermana(self.carpeta_fotos),
                "ruta_logo": os.path.join(DATA_DIR, "Logo.jpg")}

    def _tarea_con_progreso(self, titulo, texto, trabajo):
        """Ejecuta trabajo(hilo) con su diálogo de progreso. Devuelve (valor, excepción)."""
        dlg = _DialogoProgreso(self, titulo, texto)
        salida = []

        def _terminado(valor, error):
            salida.append((valor, error))
            dlg.accept()

        hilo = HiloTarea(trabajo)
        hilo.progreso.connect(dlg.avanzar)
        hilo.fase.connect(dlg.cambiar_fase)
        hilo.resultado.connect(_terminado)
        hilo.start()
        dlg.exec()
        hilo.wait()
        return salida[0]

    def _cuadro(self, icono, titulo, texto, detalle=""):
        msg = QMessageBox(self)
        msg.setIcon(icono)
        msg.setWindowTitle(titulo)
        msg.setTextFormat(Qt.TextFormat.PlainText)
        msg.setText(texto)
        if detalle:
            msg.setDetailedText(detalle)
        msg.exec()

    def _mostrar_error_exportacion(self, titulo, error, importando=False, copia=None):
        """[copia]: en la importación, {"empezada": bool, "ruta": str} de la copia previa."""
        copia = copia or {}
        previsto = isinstance(error, exportacion_completa.ErrorExportacion)
        codigo = error.codigo if previsto else "inesperado"
        detalle = error.detalle if previsto else f"{type(error).__name__}: {error}"
        causa = error.__cause__ if previsto else error
        if codigo == "inesperado":
            texto = tt("exp_err_inesperado", "Ha ocurrido un error inesperado.")
        elif isinstance(causa, conexion_bd.sqlite3.Error) and any(x in str(causa) for x in ("locked", "busy")):
            texto = tt("exp_err_bd_ocupada", "La base de datos está ocupada por otro programa o por otra ventana de "
                       "MantPro. Ciérralo y vuelve a probar.")
        else:
            texto = tt(f"exp_err_{codigo}", _ERRORES.get(codigo, _ERRORES["es_e"]))
        if isinstance(causa, ErrorFicheroCopia):
            texto += "\n\n" + tt("exp_msg_fichero_copia", "No se ha podido leer «{fichero}» ({motivo}). No se importa "
                                  "porque la copia de seguridad previa quedaría incompleta: arregla o quita ese "
                                  "fichero y vuelve a probar.").format(fichero=causa.ruta, motivo=causa.motivo)
        # Los temporales con datos que quedan en disco vienen al final del detalle
        rutas = self._rutas_exportacion()
        padres = {DATA_DIR} | {os.path.dirname(os.path.abspath(r)) for r in rutas.values()}
        restos = []
        for padre in padres:
            try:
                nombres = os.listdir(padre)
            except OSError:
                continue
            restos += [os.path.join(padre, n) for n in nombres
                       if n.startswith(".importando-") and os.path.join(padre, n) in detalle]
        if restos:
            texto += "\n\n" + tt("exp_msg_temporales", "Han quedado en el disco carpetas temporales con datos; no las "
                                  "borres sin revisarlas:\n{rutas}").format(rutas="\n".join(restos))
        elif importando:
            # El motor deshace sus cambios; con un error que no es suyo, solo es seguro si no llegó a la copia previa
            if previsto or not copia.get("empezada"):
                texto += "\n\n" + tt("exp_msg_sin_cambios", "No se ha cambiado nada.")
            else:
                texto += "\n\n" + tt("exp_msg_revisar", "No se puede asegurar que no haya cambiado nada: revisa los "
                                      "datos.")
        if copia.get("ruta"):
            texto += "\n\n" + tt("exp_msg_copia_guardada", "Copia de seguridad de lo anterior:\n{ruta}").format(
                ruta=copia["ruta"])
        self._cuadro(QMessageBox.Icon.Critical, titulo, texto, detalle)

    # ---------------------------------------------------------------- exportar

    def exportar_todo(self):
        if not usuarios.es_admin():
            return
        titulo = tt("exp_title_exportar", "Exportar todo")
        dlg = DialogoContrasenaExportacion(self)
        if not dlg.exec():
            return
        contrasena = dlg.contrasena

        selector = QFileDialog(self, titulo, os.path.expanduser("~"))
        selector.setAcceptMode(QFileDialog.AcceptMode.AcceptSave)
        selector.setFileMode(QFileDialog.FileMode.AnyFile)
        selector.setOption(QFileDialog.Option.DontUseNativeDialog, True)
        selector.setNameFilter(tt("exp_filtro", "Exportación de MantPro") + " (*.mantpro)")
        selector.setDefaultSuffix("mantpro")
        selector.selectFile(f"MantPro_{datetime.now():%Y-%m-%d}.mantpro")
        selector.setLabelText(QFileDialog.DialogLabel.Accept, t("btn_guardar_form"))
        selector.setLabelText(QFileDialog.DialogLabel.Reject, t("btn_cancelar"))
        if not selector.exec():
            return
        destino = selector.selectedFiles()[0]

        rutas = self._rutas_exportacion()
        usuario = usuarios.SESION_ACTUAL          # el de quien lo lanza (el hilo no debe mirar la sesión)
        resumen, error = self._tarea_con_progreso(
            titulo, tt("exp_lbl_exportando", "Exportando todos los datos…"),
            lambda hilo: exportacion_completa.exportar(destino, contrasena, progreso=hilo.progreso.emit, usuario=usuario, **rutas))
        if error:
            self._mostrar_error_exportacion(titulo, error)
            return
        texto = tt("exp_msg_exportado", "Exportación guardada en «{archivo}» ({tamano}).").format(
            archivo=os.path.basename(destino), tamano=_texto_tamano(resumen["bytes"]))
        texto += "\n\n" + "\n".join(_lineas_recuentos(resumen["recuentos"], resumen["ficheros"]))
        omitidos = resumen["omitidos"]
        if omitidos:
            texto += "\n\n" + tt("exp_msg_omitidos_exportar", "Ficheros saltados porque no se han podido leer: {n}. "
                                 "NO van en la exportación y, al importarla, no estarán. La lista está en los "
                                 "detalles.").format(n=len(omitidos))
        self._cuadro(QMessageBox.Icon.Warning if omitidos else QMessageBox.Icon.Information, titulo, texto,
                     "\n".join(omitidos))

    # ---------------------------------------------------------------- importar

    def importar_todo(self):
        if not usuarios.es_admin():
            return
        titulo = tt("exp_title_importar", "Importar todo")
        ruta, _ = QFileDialog.getOpenFileName(
            self, titulo, os.path.expanduser("~"),
            tt("exp_filtro", "Exportación de MantPro") + " (*.mantpro)",
            options=QFileDialog.Option.DontUseNativeDialog)
        if not ruta:
            return
        try:
            exportacion_completa.leer_manifiesto(ruta)
        except exportacion_completa.ErrorExportacion as e:
            self._mostrar_error_exportacion(titulo, e)
            return

        rutas = self._rutas_exportacion()
        texto = tt("exp_msg_pedir_contrasena", "Escribe la contraseña del fichero:")
        while True:
            contrasena, ok = QInputDialog.getText(self, titulo, texto, QLineEdit.EchoMode.Password)
            if not ok:
                return
            resumen, error = self._tarea_con_progreso(
                titulo, tt("exp_lbl_comprobando", "Comprobando el fichero…"),
                lambda hilo: exportacion_completa.comprobar(ruta, contrasena, **rutas))
            if getattr(error, "codigo", "") == "contrasena":
                texto = tt("exp_msg_contrasena_mal", "La contraseña no es correcta. Vuelve a escribirla:")
                continue
            if error:
                self._mostrar_error_exportacion(titulo, error, importando=True)
                return
            break

        vinculado = sincro_nube.estado() is not None or nube.sesion() is not None
        if not self._confirmar_importacion(titulo, ruta, resumen, vinculado):
            return

        pausados = self._pausar_trabajo_de_fondo()
        terminado = False
        try:
            if not self._esperar_trabajo_de_fondo(titulo):
                return
            if vinculado and not self._sincronizar_antes_de_importar(titulo):
                return
            copia, usuario = {"empezada": False, "ruta": ""}, usuarios.SESION_ACTUAL
            resultado, error = self._tarea_con_progreso(
                titulo, tt("exp_lbl_preparando", "Preparando los datos…"),
                lambda hilo: self._trabajo_importar(hilo, ruta, contrasena, rutas, copia, usuario))
            if isinstance(error, _Ocupado):
                self._avisar_ocupado(titulo)
                return
            if error:
                self._mostrar_error_exportacion(titulo, error, importando=True, copia=copia)
                return
            terminado = True
        finally:
            if not terminado:
                self._reanudar_trabajo_de_fondo(pausados)
        # Se sube ya, sin el límite de espera del cierre
        error_nube = self._sincronizar_tras_importar(titulo) if vinculado else ""
        self._avisar_importado(titulo, resultado, error_nube)
        # Los usuarios han cambiado (el de la sesión puede no existir): se cierra para volver a entrar. La API de
        # los móviles sigue en pausa hasta que el programa termina.
        self.close()

    def _confirmar_importacion(self, titulo, ruta, resumen, vinculado):
        manifiesto = resumen["manifiesto"]
        partes = [escape(tt("exp_msg_confirmar", "Se va a SUSTITUIR TODO lo que hay en este PC por el contenido de "
                            "«{archivo}» (exportado el {fecha}).").format(
                                archivo=os.path.basename(ruta),
                                fecha=formato_fecha_localizada(str(manifiesto.get("creado", ""))[:10])))]
        if resumen.get("empresa"):
            partes.append(escape(tt("exp_msg_empresa", "Empresa: {empresa}").format(empresa=resumen["empresa"])))
        avisos = [tt("exp_msg_aviso_copia", "Antes se guardará una copia de seguridad completa."),
                  tt("exp_msg_aviso_moviles", "Se cerrarán las sesiones de todos los móviles y navegadores, y habrá que volver a vincular"
                     " los móviles con el QR. Los cambios que tuvieran sin enviar se envían solos al volver a "
                     "vincularlos (si los datos importados son de otra empresa, el móvil pregunta antes qué "
                     "hacer con ellos). Sin MantPro Cloud, lo que llegue al PC antiguo después de exportar no va"
                     " en el fichero: exporta justo antes de importar.")]
        if vinculado:
            avisos.append(tt("exp_msg_aviso_nube", "Este PC está conectado a MantPro Cloud: lo importado sustituirá "
                             "también los datos de la nube."))
        msg = QMessageBox(self)
        msg.setIcon(QMessageBox.Icon.Warning)
        msg.setWindowTitle(titulo)
        msg.setTextFormat(Qt.TextFormat.RichText)
        msg.setText("<br><br>".join(partes) + "<br><br>" + _tabla_recuentos(resumen) + "<br>"
                    + "<br><br>".join(escape(a) for a in avisos))
        btn_si = msg.addButton(tt("exp_btn_sustituir", "Sustituir todo"), QMessageBox.ButtonRole.DestructiveRole)
        btn_no = msg.addButton(t("btn_cancelar"), QMessageBox.ButtonRole.RejectRole)
        msg.setDefaultButton(btn_no)
        msg.setEscapeButton(btn_no)
        msg.exec()
        return msg.clickedButton() == btn_si

    def _pausar_trabajo_de_fondo(self):
        """Para las copias y la sincronización automáticas y deja de atender a los móviles. Devuelve los
        temporizadores que estaban activos, para volver a arrancarlos si no se importa."""
        self._importando = True
        servidor = getattr(self, "server_thread", None)
        if servidor is not None:
            servidor.pausar()
        activos = [x for x in (getattr(self, n, None) for n in _TEMPORIZADORES) if x is not None and x.isActive()]
        for temporizador in activos:
            temporizador.stop()
        return activos

    def _reanudar_trabajo_de_fondo(self, temporizadores):
        self._importando = False
        servidor = getattr(self, "server_thread", None)
        if servidor is not None:
            servidor.reanudar()
        for temporizador in temporizadores:
            temporizador.start()

    def _esperar_trabajo_de_fondo(self, titulo):
        """Espera a la copia, la sincronización y los envíos de los móviles que estén en marcha. False si no
        terminan."""
        copia = getattr(self, "hilo_copia_fondo", None)
        sincro = getattr(self, "_hilo_nube", None)
        servidor = getattr(self, "server_thread", None)

        def trabajo(_hilo):
            if copia is not None and not copia.wait(_ESPERA_TRABAJO * 1000):
                return False
            if sincro is not None:
                sincro.join(_ESPERA_TRABAJO)
                if sincro.is_alive():
                    return False
            return servidor is None or servidor.esperar_libre(_ESPERA_TRABAJO)

        libre, error = self._tarea_con_progreso(titulo, tt("exp_lbl_preparando", "Preparando los datos…"), trabajo)
        if error or not libre:
            self._avisar_ocupado(titulo)
            return False
        return True

    def _avisar_ocupado(self, titulo):
        self._cuadro(QMessageBox.Icon.Warning, titulo, tt("exp_msg_ocupado", "Hay una copia, una sincronización o un "
                     "envío de un móvil que no termina. No se ha cambiado nada: vuelve a probar en unos minutos."))

    def _sincronizar_tras_importar(self, titulo):
        """Sube lo importado a la nube. Devuelve "" o el código de error."""
        valor, error = self._tarea_con_progreso(
            titulo, tt("exp_lbl_sincronizando", "Sincronizando con MantPro Cloud…"),
            lambda _hilo: sincro_nube.sincronizar_ahora())
        return "respuesta_no_valida" if error else (valor[1] or "")

    def _sincronizar_antes_de_importar(self, titulo):
        """Sube y baja lo pendiente antes de sustituir. False si falla y el usuario no quiere seguir."""
        valor, error = self._tarea_con_progreso(
            titulo, tt("exp_lbl_sincronizando", "Sincronizando con MantPro Cloud…"),
            lambda _hilo: sincro_nube.sincronizar_ahora())
        codigo = "respuesta_no_valida" if error else valor[1]
        if not codigo:
            return True
        msg = QMessageBox(self)
        msg.setIcon(QMessageBox.Icon.Warning)
        msg.setWindowTitle(titulo)
        msg.setText(tt("exp_msg_sincro_fallo", "No se ha podido sincronizar con MantPro Cloud antes de importar:\n\n"
                       "{error}\n\nSi sigues, los cambios de la nube que aún no han llegado a este PC se pueden perder "
                       "o mezclarse con lo importado.").format(error=texto_error(codigo)))
        btn_si = msg.addButton(tt("exp_btn_seguir", "Seguir igualmente"), QMessageBox.ButtonRole.DestructiveRole)
        btn_no = msg.addButton(t("btn_cancelar"), QMessageBox.ButtonRole.RejectRole)
        msg.setDefaultButton(btn_no)
        msg.setEscapeButton(btn_no)
        msg.exec()
        return msg.clickedButton() == btn_si

    def _copia_antes_de_importar(self, progreso=None):
        """Copia completa (bases, fotos, documentos y logo) en la carpeta de las copias manuales, que no rota.
        Devuelve su ruta."""
        os.makedirs(self.carpeta_backups, exist_ok=True)
        ruta = os.path.join(self.carpeta_backups, f"antes_importar_todo_{datetime.now():%Y%m%d_%H%M%S}.zip")
        escribir_copia_completa(ruta, self.carpeta_fotos, self.db.db_name, self.db.db_almacen_name, progreso)
        return ruta

    def _trabajo_importar(self, hilo, ruta, contrasena, rutas, estado_copia, usuario):
        """En el hilo de trabajo."""
        def copia_previa():
            estado_copia["empezada"] = True
            hilo.fase.emit(tt("exp_lbl_copia_previa", "Haciendo una copia de seguridad completa antes de sustituir…"))
            estado_copia["ruta"] = self._copia_antes_de_importar(hilo.progreso.emit)
            hilo.fase.emit(tt("exp_lbl_importando", "Sustituyendo los datos… No apagues el ordenador."))
            return estado_copia["ruta"]

        # Que no corra a la vez una sincronización (de datos, fotos o documentos): se espera a la que haya
        cogidos = []
        try:
            for cerrojo in (sincro_nube._cerrojo, sincro_fotos.FOTOS.cerrojo, sincro_fotos.DOCUMENTOS.cerrojo):
                if not cerrojo.acquire(timeout=_ESPERA_CERROJOS):
                    raise _Ocupado()
                cogidos.append(cerrojo)
            return exportacion_completa.importar(ruta, contrasena, copia_previa=copia_previa,
                                                 progreso=hilo.progreso.emit, usuario=usuario, **rutas)
        finally:
            for cerrojo in cogidos:
                cerrojo.release()

    def _avisar_importado(self, titulo, resumen, error_nube):
        texto = tt("exp_msg_importado", "Importación terminada. Los datos de este PC se han sustituido.")
        texto += "\n\n" + "\n".join(_lineas_recuentos(resumen["recuentos"], resumen["ficheros"]))
        if resumen["copia_previa"]:
            texto += "\n\n" + tt("exp_msg_copia_guardada", "Copia de seguridad de lo anterior:\n{ruta}").format(
                ruta=resumen["copia_previa"])
        detalle = list(resumen["omitidos"])
        if resumen["omitidos"]:
            texto += "\n\n" + tt("exp_msg_omitidos_importar", "Ficheros que este sistema no puede crear (nombre no "
                                 "admitido) y que no están: {n}. La lista está en los detalles.").format(
                                     n=len(resumen["omitidos"]))
        if resumen["huerfanos"]:
            texto += "\n\n" + tt("exp_msg_huerfanos", "Registros que apuntan a datos que no existen (venían así en el "
                                 "fichero): {n}. La lista está en los detalles.").format(
                                     n=sum(resumen["huerfanos"].values()))
            detalle += [f"{tabla}: {n}" for tabla, n in sorted(resumen["huerfanos"].items())]
        texto += "\n\n" + tt("exp_msg_cerrar", "MantPro se cerrará ahora. Vuelve a abrirlo y entra con un usuario de "
                             "los datos importados.")
        if error_nube:
            texto += "\n\n" + tt("exp_msg_nube_pendiente", "No se ha podido sincronizar ahora con MantPro Cloud:\n"
                                  "{error}\n\nSe completará al volver a abrirlo.").format(error=texto_error(error_nube))
        self._cuadro(QMessageBox.Icon.Warning if detalle or error_nube else QMessageBox.Icon.Information,
                     titulo, texto, "\n".join(detalle))
