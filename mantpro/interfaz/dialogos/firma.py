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

from PyQt6.QtWidgets import (QDialog, QDialogButtonBox, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QMessageBox,
                             QPushButton, QVBoxLayout)

from ...idiomas import t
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
