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


"""Grupo «📎 Adjuntos» (ofertas, confirmaciones de pedido, facturas…) de un trabajo, un pendiente o un pedido.

SOLO para administradores: a los demás no se les enseña ni se les carga nada (y el núcleo, nucleo/adjuntos.py, lo
comprueba igualmente). Los cambios quedan pendientes hasta que se guarda lo que los lleva (`aplicar`), porque al
registrar o completar el id no existe hasta entonces y al cancelar no debe quedar nada hecho. Con `inmediato` (los
pedidos, donde no hay «Aceptar») cada cambio se hace en el momento."""

import os

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (QAbstractItemView, QFileDialog, QGroupBox, QHBoxLayout, QInputDialog, QListWidget, QSizePolicy,
                             QListWidgetItem, QMessageBox, QPushButton, QVBoxLayout, QWidget)

from ...idiomas import t
from ..comun import abrir_fichero_local
from ...nucleo import adjuntos, documentos, seguridad, usuarios
from .contrata import _padre, avisar_errores


class _ListaSoltar(QListWidget):
    """Una lista que además admite ficheros arrastrados desde el explorador."""
    soltados = pyqtSignal(list)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAcceptDrops(True)

    @staticmethod
    def _rutas(mime):
        return [u.toLocalFile() for u in mime.urls() if u.isLocalFile()]

    def dragEnterEvent(self, evento):
        if self._rutas(evento.mimeData()):
            evento.acceptProposedAction()
        else:
            evento.ignore()

    def dragMoveEvent(self, evento):
        self.dragEnterEvent(evento)

    def dropEvent(self, evento):
        rutas = self._rutas(evento.mimeData())
        if rutas:
            evento.acceptProposedAction()
            self.soltados.emit(rutas)
        else:
            evento.ignore()


class CampoAdjuntos(QWidget):
    """[destino]: «trabajo», «pendiente» o «pedido»; [id_destino]: el que se edita (None en uno nuevo)."""
    cambiado = pyqtSignal()            # solo con `inmediato`: han cambiado los adjuntos guardados

    def __init__(self, parent=None, destino=None, id_destino=None, inmediato=False):
        super().__init__(parent)
        self.inmediato = inmediato
        self.destino, self.id_destino = destino, id_destino
        self._existentes, self._altas, self._bajas = [], [], set()
        self._titulos = {}             # título nuevo pendiente: {uuid o ruta: título}

        v = QVBoxLayout(self); v.setContentsMargins(0, 0, 0, 0)
        self.grupo = QGroupBox(t("adj_grupo"))
        g = QVBoxLayout(self.grupo); g.setContentsMargins(6, 4, 6, 6)
        self.lista = _ListaSoltar()
        self.lista.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.lista.setFixedHeight(3 * (self.lista.fontMetrics().height() + 4) + 2 * self.lista.frameWidth())
        self.lista.itemDoubleClicked.connect(lambda _i: self.abrir())
        self.lista.soltados.connect(self.anadir_rutas)
        g.addWidget(self.lista)
        fila = QHBoxLayout()
        self.botones = []
        for clave, accion in (("adj_btn_anadir", self.anadir), ("doc_btn_abrir", self.abrir),
                              ("doc_btn_titulo", self.cambiar_titulo), ("doc_btn_quitar", self.quitar)):
            b = QPushButton(t(clave)); b.setAutoDefault(False); b.clicked.connect(lambda _=False, a=accion: a())
            fila.addWidget(b); self.botones.append(b)
        fila.addStretch()
        g.addLayout(fila)
        v.addWidget(self.grupo)
        # Altura fija: en columnas estrechas (p. ej. «Nuevo trabajo» de Pendientes) el diseño no la aplasta;
        # cede espacio lo que sí puede encogerse (los detalles, la galería)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        self.recargar()

    # ------------------------------------------------------------------ lo que se ve

    def fijar_destino(self, destino, id_destino):
        """Pasa a enseñar los de otro destino (olvida lo pendiente)."""
        self.destino, self.id_destino = destino, id_destino
        self._olvidar()
        self.recargar()

    def _olvidar(self):
        self._altas.clear(); self._bajas.clear(); self._titulos.clear()

    def recargar(self):
        """Vuelve a leer lo guardado y repinta."""
        self._existentes = []
        if usuarios.es_admin() and self.id_destino is not None:
            leer = {"trabajo": adjuntos.de_trabajo, "pendiente": adjuntos.de_pendiente,
                    "pedido": adjuntos.de_pedido}[self.destino]
            self._existentes = leer(usuarios.SESION_ACTUAL, self.id_destino)
        self._pintar()

    def showEvent(self, evento):
        super().showEvent(evento)
        self._pintar()                 # por si ha cambiado la sesión

    def _pintar(self):
        admin = usuarios.es_admin()
        self.grupo.setVisible(admin)
        if not admin:
            self._olvidar(); self._existentes = []
        for b in self.botones:
            b.setEnabled(not self.inmediato or self.id_destino is not None)
        self.lista.clear()
        for a in self._existentes:
            if a["uuid"] not in self._bajas:
                self._poner(("existente", a["uuid"]), self._titulos.get(a["uuid"], a["titulo"]), a["tipo"], a["tamano"])
        for ruta in self._altas:
            try:
                tamano = os.path.getsize(ruta)
            except OSError:
                tamano = 0
            self._poner(("nuevo", ruta), self._titulos.get(ruta) or documentos.titulo_de_fichero(ruta),
                        seguridad.tipo_documento(ruta), tamano, " " + t("contrata_adj_nuevo"))

    def _poner(self, datos, titulo, tipo, tamano, cola=""):
        nombre_tipo = t("doc_tipo_pdf") if tipo == "pdf" else t("doc_tipo_imagen")
        item = QListWidgetItem(f"{titulo} · {nombre_tipo} · {documentos.tamano_legible(tamano)}{cola}")
        item.setData(Qt.ItemDataRole.UserRole, datos)
        self.lista.addItem(item)

    def _seleccion(self):
        return [i.data(Qt.ItemDataRole.UserRole) for i in self.lista.selectedItems()]

    def _titulo_de(self, tipo, valor):
        if valor in self._titulos:
            return self._titulos[valor]
        if tipo == "nuevo":
            return documentos.titulo_de_fichero(valor)
        return next((a["titulo"] for a in self._existentes if a["uuid"] == valor), str(valor))

    def hay_cambios(self):
        return bool(self._altas or self._bajas or self._titulos)

    def _guardado(self):
        self.recargar()
        self.cambiado.emit()

    # ------------------------------------------------------------------ acciones

    def anadir(self):
        if not usuarios.es_admin():
            return
        extensiones = " ".join("*" + e for e in sorted(seguridad.EXTENSIONES_DOCUMENTO))
        dialogo = QFileDialog(_padre(self), t("doc_dlg_anadir"))
        dialogo.setWindowModality(Qt.WindowModality.ApplicationModal)
        dialogo.setFileMode(QFileDialog.FileMode.ExistingFiles)
        dialogo.setNameFilter(t("doc_filtro").format(extensiones=extensiones))
        dialogo.setOption(QFileDialog.Option.DontUseNativeDialog, True)
        if dialogo.exec():
            self.anadir_rutas(dialogo.selectedFiles())

    def anadir_rutas(self, rutas):
        """Añade los ficheros [rutas]; los que no valen se avisan con su nombre y los demás siguen."""
        if not usuarios.es_admin() or (self.inmediato and self.id_destino is None):
            return
        errores, anadidos = [], 0
        for ruta in rutas:
            try:
                if self.inmediato:
                    adjuntos.anadir(usuarios.SESION_ACTUAL, self.destino, self.id_destino, ruta)
                    anadidos += 1
                    continue
                if ruta in self._altas:
                    continue
                error = seguridad.comprobar_documento(ruta)
                if not error and self.lista.count() >= adjuntos.MAX_ADJUNTOS:
                    error = "demasiados_adjuntos"
                if error:
                    raise ValueError(error)
                self._altas.append(ruta)
                self._pintar()
            except ValueError as e:
                errores.append(f"{os.path.basename(ruta)}: {adjuntos.texto_error(str(e))}")
            except OSError as e:
                errores.append(f"{os.path.basename(ruta)}: {e.strerror or e}")
        if anadidos:
            self._guardado()
        avisar_errores(self, errores)

    def abrir(self):
        for tipo, valor in self._seleccion()[:1]:
            if tipo == "nuevo":
                abrir_fichero_local(valor)
                continue
            doc = next((a for a in self._existentes if a["uuid"] == valor), None)
            almacen = documentos.ALMACEN
            if doc is None or almacen is None or not almacen.existe(doc["fichero"]):
                QMessageBox.information(_padre(self), t("aviso"), t("doc_msg_sin_fichero"))
                continue
            abrir_fichero_local(almacen.ruta(doc["fichero"]))

    def cambiar_titulo(self):
        seleccion = self._seleccion()
        if not seleccion or not usuarios.es_admin():
            return
        tipo, valor = seleccion[0]
        antes = self._titulo_de(tipo, valor)
        dialogo = QInputDialog(_padre(self))
        dialogo.setWindowTitle(t("doc_dlg_titulo"))
        dialogo.setLabelText(t("doc_lbl_titulo"))
        dialogo.setTextValue(antes)
        dialogo.setWindowModality(Qt.WindowModality.ApplicationModal)
        if not dialogo.exec() or dialogo.textValue().strip() == antes:
            return
        titulo = dialogo.textValue().strip()
        if not titulo:
            QMessageBox.warning(_padre(self), t("aviso"), adjuntos.texto_error("titulo_vacio"))
            return
        if not self.inmediato:
            self._titulos[valor] = titulo
            self._pintar()
            return
        try:
            adjuntos.cambiar_titulo(usuarios.SESION_ACTUAL, valor, titulo)
        except ValueError as e:
            avisar_errores(self, [f"{antes}: {adjuntos.texto_error(str(e))}"], t("adj_msg_no_cambiados"))
        self._guardado()

    def quitar(self):
        seleccion = self._seleccion()
        if not seleccion or not usuarios.es_admin():
            return
        titulos = [self._titulo_de(tipo, valor) for tipo, valor in seleccion]
        if len(titulos) == 1:
            pregunta = t("adj_msg_confirmar_quitar").format(titulo=titulos[0])
        else:
            pregunta = t("adj_msg_confirmar_quitar_varios").format(n=len(titulos), lista="\n".join(titulos))
        caja = QMessageBox(QMessageBox.Icon.Question, t("aviso"), pregunta,
                           QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, _padre(self))
        caja.setTextFormat(Qt.TextFormat.PlainText)
        caja.setWindowModality(Qt.WindowModality.ApplicationModal)
        if caja.exec() != QMessageBox.StandardButton.Yes:
            return
        if self.inmediato:
            try:
                adjuntos.quitar(usuarios.SESION_ACTUAL, [valor for _, valor in seleccion])
            except (ValueError, OSError) as e:
                avisar_errores(self, [adjuntos.texto_error(str(e))], t("contrata_msg_adj_no_quitados"))
            self._guardado()
            return
        for tipo, valor in seleccion:
            self._titulos.pop(valor, None)
            if tipo == "nuevo":
                self._altas.remove(valor)
            else:
                self._bajas.add(valor)
        self._pintar()

    # ------------------------------------------------------------------ guardar

    def aplicar(self, destino, id_destino):
        """Hace lo pendiente sobre [destino] [id_destino] (ya guardado) y avisa de lo que no se haya podido. Devuelve
        los errores en texto."""
        if not usuarios.es_admin() or id_destino is None:
            return []
        usuario = usuarios.SESION_ACTUAL
        no_quitados, no_cambiados, no_anadidos = [], [], []

        def hacer(errores, nombre, funcion):
            try:
                funcion()
            except ValueError as e:
                errores.append(f"{nombre}: {adjuntos.texto_error(str(e))}")
            except OSError as e:
                errores.append(f"{nombre}: {e.strerror or e}")

        for uuid_adj in sorted(self._bajas):           # primero las bajas: dejan sitio
            hacer(no_quitados, self._titulo_de("existente", uuid_adj), lambda: adjuntos.quitar(usuario, [uuid_adj]))
        for a in self._existentes:
            if a["uuid"] in self._titulos:
                hacer(no_cambiados, a["titulo"],
                      lambda: adjuntos.cambiar_titulo(usuario, a["uuid"], self._titulos[a["uuid"]]))
        for ruta in self._altas:
            hacer(no_anadidos, os.path.basename(ruta),
                  lambda: adjuntos.anadir(usuario, destino, id_destino, ruta, self._titulos.get(ruta)))
        self.destino, self.id_destino = destino, id_destino
        self._olvidar()
        self.recargar()
        avisar_errores(self, no_quitados, t("contrata_msg_adj_no_quitados"))
        avisar_errores(self, no_cambiados, t("adj_msg_no_cambiados"))
        avisar_errores(self, no_anadidos)
        return no_quitados + no_cambiados + no_anadidos

    def vaciar(self):
        """Tras guardar un trabajo nuevo: como al abrir."""
        self.fijar_destino(self.destino, None)
