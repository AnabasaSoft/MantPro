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

"""Diálogo «Firma del cliente» al terminar un trabajo en una sede que la pide. La lógica (validar, guardar) está
en nucleo/firmas.py; aquí solo se recoge la firma, el nombre y, si no puede firmar nadie, el motivo."""

import os

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QPixmap
from PyQt6.QtWidgets import (QDialog, QDialogButtonBox, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QMessageBox,
                             QPushButton, QVBoxLayout)

from ...idiomas import t
from ..comun import pixmap_de
from ..widgets.firma import LienzoFirma


class DialogoFirma(QDialog):
    """Lienzo + nombre de quien firma + «Terminar sin firma» (pide el motivo). `resultado` queda como
    (png_bytes | None, nombre, motivo) al aceptar; cancelar no deja nada (no se completa el trabajo)."""

    def __init__(self, parent=None, titulo=""):
        super().__init__(parent)
        self.setWindowTitle(t("firma_titulo"))
        self.setModal(True)
        self.resize(520, 380)
        self.resultado = None
        l = QVBoxLayout()
        if titulo:
            l.addWidget(QLabel(t("firma_trabajo").format(titulo=titulo)))
        l.addWidget(QLabel(t("firma_instruccion")))
        self.lienzo = LienzoFirma()
        l.addWidget(self.lienzo, 1)
        fila = QHBoxLayout()
        fila.addWidget(QLabel(t("firma_nombre")))
        self.campo_nombre = QLineEdit()
        self.campo_nombre.setPlaceholderText(t("firma_nombre_ph"))
        fila.addWidget(self.campo_nombre, 1)
        btn_borrar = QPushButton(t("firma_borrar"))
        btn_borrar.clicked.connect(self.lienzo.borrar)
        fila.addWidget(btn_borrar)
        l.addLayout(fila)
        barra = QHBoxLayout()
        btn_sin = QPushButton(t("firma_terminar_sin"))
        btn_sin.setToolTip(t("firma_terminar_sin_tip"))
        btn_sin.clicked.connect(self._sin_firma)
        barra.addWidget(btn_sin)
        barra.addStretch()
        b = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        b.button(QDialogButtonBox.StandardButton.Ok).setText(t("btn_aceptar"))
        b.button(QDialogButtonBox.StandardButton.Cancel).setText(t("btn_cancelar"))
        b.accepted.connect(self._firmar)
        b.rejected.connect(self.reject)
        barra.addWidget(b)
        l.addLayout(barra)
        self.setLayout(l)

    def _firmar(self):
        png = self.lienzo.png_bytes()
        nombre = self.campo_nombre.text().strip()
        if png is None:
            QMessageBox.warning(self, t("title_atencion"), t("firma_err_vacia"))
            return
        if not nombre:
            QMessageBox.warning(self, t("title_atencion"), t("firma_err_sin_nombre"))
            return
        self.resultado = (png, nombre, "")
        self.accept()

    def _sin_firma(self):
        while True:
            motivo, ok = QInputDialog.getText(self, t("firma_titulo"), t("firma_motivo_pregunta"))
            if not ok:
                return                      # vuelve al diálogo: cancelar el motivo no cancela el trabajo
            if motivo.strip():
                break
            QMessageBox.warning(self, t("title_atencion"), t("firma_err_sin_motivo"))
        self.resultado = (None, "", motivo.strip())
        self.accept()


def pedir_firma(parent, titulo=""):
    """Enseña el diálogo (hijo modal de [parent], la ventana activa). Devuelve (png_bytes | None, nombre, motivo)
    o None si se cancela."""
    d = DialogoFirma(parent, titulo)
    return d.resultado if d.exec() else None


def guardar_firma(png, carpeta):
    """Guarda el PNG de la firma en [carpeta] con nombre único y devuelve el nombre (None si [png] es None o no vale)."""
    from ...nucleo import firmas
    return firmas.guardar_png(png, carpeta) if png else None


def firma_para_cierre(parent, sede_id, titulo, carpeta, requerida=None):
    """Lo que hay que pasar al núcleo al terminar un trabajo de la sede [sede_id]: {} si la sede no pide firma;
    None si se cancela (no se completa); si no, {"firma", "firma_nombre", "firma_motivo"} con el PNG ya guardado en
    [carpeta]. [requerida]: ya calculado (el trabajo directo depende de la máquina o la sede elegida)."""
    from ...nucleo import firmas
    if requerida is None:
        requerida = firmas.requerida(sede_id)
    if not requerida:
        return {}
    r = pedir_firma(parent, titulo)
    if r is None:
        return None
    png, nombre, motivo = r
    fichero = guardar_firma(png, carpeta)
    if png and not fichero:
        QMessageBox.warning(parent, t("title_atencion"), t("firma_err_guardar"))
        return None
    return {"firma": fichero, "firma_nombre": nombre, "firma_motivo": motivo}


class DialogoVerFirma(QDialog):
    """«Ver firma»: la imagen de la firma sobre blanco y debajo «Firmado por X» (o «Sin firma: motivo», sin imagen).
    [datos]: {"firma", "nombre", "motivo"} (lo que da firmas.de_trabajos). Si el PNG no está en [carpeta_fotos],
    se enseña el texto y un aviso."""

    def __init__(self, parent=None, datos=None, carpeta_fotos=""):
        super().__init__(parent)
        from ...nucleo import firmas
        datos = datos or {}
        self.setWindowTitle(t("firma_titulo"))
        # Modal para toda la aplicación: mientras está abierto no se puede poner nada de MantPro por delante
        self.setWindowModality(Qt.WindowModality.ApplicationModal)
        l = QVBoxLayout()
        self.imagen_mostrada = False
        self.lbl_aviso = None
        if datos.get("firma"):
            ruta = os.path.join(carpeta_fotos or "", os.path.basename(datos["firma"]))
            pix = pixmap_de(ruta) if os.path.isfile(ruta) else QPixmap()
            if pix.isNull():
                self.lbl_aviso = QLabel(t("firma_no_encontrada"))
                self.lbl_aviso.setWordWrap(True)
                l.addWidget(self.lbl_aviso)
            else:
                if pix.width() > 560 or pix.height() > 320:
                    # Cabe entera en 560 × 320 sin deformarse (antes solo se limitaba el ancho)
                    pix = pix.scaled(560, 320, Qt.AspectRatioMode.KeepAspectRatio,
                                     Qt.TransformationMode.SmoothTransformation)
                self.lbl_imagen = QLabel()
                self.lbl_imagen.setPixmap(pix)
                self.lbl_imagen.setAlignment(Qt.AlignmentFlag.AlignCenter)
                self.lbl_imagen.setStyleSheet("background: white; border: 1px solid #888;")
                l.addWidget(self.lbl_imagen)
                self.imagen_mostrada = True
        self.lbl_texto = QLabel("✍️ " + firmas.texto(datos))
        self.lbl_texto.setWordWrap(True)
        self.lbl_texto.setAlignment(Qt.AlignmentFlag.AlignCenter)
        l.addWidget(self.lbl_texto)
        barra = QHBoxLayout()
        barra.addStretch()
        btn = QPushButton(t("btn_cerrar"))
        btn.clicked.connect(self.accept)
        barra.addWidget(btn)
        l.addLayout(barra)
        self.setLayout(l)
        self.setMinimumWidth(360)


def mostrar_firma(parent, datos, carpeta_fotos):
    """Enseña la firma de un trabajo y quién firmó. Cuelga de la ventana modal activa (p. ej. «Editar registro»)
    y no de [parent]: si colgara de la ventana principal, en Wayland el diálogo de editar quedaba por delante."""
    from PyQt6.QtWidgets import QApplication
    padre = QApplication.activeModalWidget() or QApplication.activeWindow() or parent
    dlg = DialogoVerFirma(padre, datos, carpeta_fotos)
    dlg.exec()
