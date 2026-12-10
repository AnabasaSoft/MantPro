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

"""Cuadro de la mini encuesta anónima (la lógica está en nucleo/encuesta.py)."""

from PyQt6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QFormLayout, QLabel, QComboBox, QPlainTextEdit,
                             QPushButton)
from PyQt6.QtCore import Qt

from ...idiomas import t
from ...nucleo import encuesta

ACCION_ENVIAR = "enviar"
ACCION_RECHAZAR = "rechazar"
ACCION_POSPONER = "posponer"


class DialogoEncuesta(QDialog):
    """Tras exec(), [accion] es ACCION_ENVIAR, ACCION_RECHAZAR o ACCION_POSPONER (cerrar con la X o Esc = posponer)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.accion = ACCION_POSPONER
        self.setWindowTitle(t("encuesta_titulo"))
        self.setModal(True)
        self.setMinimumWidth(460)
        lay = QVBoxLayout(self)
        intro = QLabel(t("encuesta_intro"))
        intro.setWordWrap(True)
        lay.addWidget(intro)
        form = QFormLayout()
        self.combos = {}
        for pregunta, codigos in encuesta.OPCIONES.items():
            combo = QComboBox()
            combo.addItem(t("encuesta_sin_responder"), None)
            for codigo in codigos:
                combo.addItem(t(f"encuesta_{pregunta}_{codigo}"), codigo)
            combo.currentIndexChanged.connect(self._actualizar_enviar)
            self.combos[pregunta] = combo
            form.addRow(t(f"encuesta_p_{pregunta}"), combo)
        lay.addLayout(form)
        lay.addWidget(QLabel(t("encuesta_p_texto")))
        self.texto = QPlainTextEdit()
        self.texto.setFixedHeight(70)
        self.texto.textChanged.connect(self._limitar_texto)
        lay.addWidget(self.texto)
        privacidad = QLabel(t("encuesta_privacidad"))
        privacidad.setWordWrap(True)
        privacidad.setStyleSheet("color: gray;")
        lay.addWidget(privacidad)
        botones = QHBoxLayout()
        self.btn_rechazar = QPushButton(t("encuesta_btn_no_volver"))
        self.btn_ahora_no = QPushButton(t("encuesta_btn_ahora_no"))
        self.btn_enviar = QPushButton(t("encuesta_btn_enviar"))
        self.btn_enviar.setDefault(True)
        botones.addWidget(self.btn_rechazar)
        botones.addStretch()
        botones.addWidget(self.btn_ahora_no)
        botones.addWidget(self.btn_enviar)
        lay.addLayout(botones)
        self.btn_enviar.clicked.connect(lambda: self._cerrar(ACCION_ENVIAR))
        self.btn_rechazar.clicked.connect(lambda: self._cerrar(ACCION_RECHAZAR))
        self.btn_ahora_no.clicked.connect(lambda: self._cerrar(ACCION_POSPONER))
        self._actualizar_enviar()

    def _limitar_texto(self):
        texto = self.texto.toPlainText()
        if len(texto) > encuesta.MAX_TEXTO:
            cursor = self.texto.textCursor()
            self.texto.setPlainText(texto[:encuesta.MAX_TEXTO])
            cursor.movePosition(cursor.MoveOperation.End)
            self.texto.setTextCursor(cursor)
        self._actualizar_enviar()

    def _actualizar_enviar(self, *_):
        self.btn_enviar.setEnabled(bool(self.respuestas() or self.texto.toPlainText().strip()))

    def respuestas(self):
        """{pregunta: código} solo de las preguntas contestadas."""
        return {p: c.currentData() for p, c in self.combos.items() if c.currentData() is not None}

    def texto_libre(self):
        return self.texto.toPlainText().strip()[:encuesta.MAX_TEXTO]

    def _cerrar(self, accion):
        self.accion = accion
        self.accept()

    def reject(self):
        self.accion = ACCION_POSPONER
        super().reject()
