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

"""Máquinas → 🔠 Clasificación ABC: la clase de cada máquina principal, con la sugerida y en qué se basa. Solo
administradores. Los cálculos son de nucleo/criticidad.py."""

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QBrush, QColor
from PyQt6.QtWidgets import (QAbstractItemView, QComboBox, QDialog, QHBoxLayout, QHeaderView, QLabel, QMessageBox,
                             QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout)

from ...idiomas import t
from ...nucleo import consumos, criticidad, informes, usuarios


class DialogoClases(QDialog):
    def __init__(self, parent=None, sede=None):
        super().__init__(parent)
        self.setWindowTitle(t("clase_titulo"))
        self.resize(900, 600)
        l = QVBoxLayout(self)
        info = QLabel(t("clase_info"))
        info.setWordWrap(True)
        l.addWidget(info)
        self.filas = criticidad.tabla(usuarios.SESION_ACTUAL, sede)
        self.tabla = QTableWidget(len(self.filas), 6)
        self.tabla.setHorizontalHeaderLabels([t(c) for c in ("hdr_maquina", "hdr_averias", "hdr_horas_paro", "inf_coste_total",
                                                             "clase_sugerida", "clase_hdr")])
        self.tabla.verticalHeader().setVisible(False)
        self.tabla.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.tabla.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.combos = []
        moneda = consumos.moneda()
        for n, f in enumerate(self.filas):
            celdas = [f["nombre"], str(f["averias"]), informes.texto(f["horas_paro"], "decimal"),
                      informes.texto(f["total"], "dinero", moneda), f["sugerida"]]
            for c, texto in enumerate(celdas):
                celda = QTableWidgetItem(texto)
                if c:
                    celda.setTextAlignment(Qt.AlignmentFlag.AlignCenter if c == 4 else
                                           Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                if c == 4 and texto:
                    celda.setForeground(QBrush(QColor(criticidad.COLORES[texto])))
                self.tabla.setItem(n, c, celda)
            combo = QComboBox()
            combo.addItem(t("clase_sin"), None)
            for letra, clave in criticidad.CLASES.items():
                combo.addItem(t(clave), letra)
            combo.setCurrentIndex(max(0, combo.findData(f["clase"])))
            combo.setFocusPolicy(Qt.FocusPolicy.StrongFocus)      # la rueda desplaza la tabla, no cambia clases sin querer
            combo.wheelEvent = lambda e: e.ignore()
            self.tabla.setCellWidget(n, 5, combo)
            self.combos.append(combo)
        cab = self.tabla.horizontalHeader()
        cab.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        cab.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        l.addWidget(self.tabla, 1)
        b = QHBoxLayout()
        self.b_usar = QPushButton(t("clase_usar"))
        self.b_usar.clicked.connect(self._usar_sugeridas)
        b.addWidget(self.b_usar)
        b.addStretch()
        aceptar, cancelar = QPushButton(t("btn_aceptar")), QPushButton(t("btn_cancelar"))
        aceptar.clicked.connect(self._guardar)
        cancelar.clicked.connect(self.reject)
        b.addWidget(aceptar)
        b.addWidget(cancelar)
        l.addLayout(b)

    def _usar_sugeridas(self):
        """Solo rellena los desplegables: no se guarda nada hasta Aceptar."""
        for f, combo in zip(self.filas, self.combos):
            if combo.currentData() is None and f["sugerida"]:
                combo.setCurrentIndex(combo.findData(f["sugerida"]))

    def _guardar(self):
        try:
            criticidad.fijar(usuarios.SESION_ACTUAL, {f["id"]: c.currentData() for f, c in zip(self.filas, self.combos)})
        except ValueError:                    # p. ej. otro PC ha borrado una máquina mientras tanto
            QMessageBox.warning(self, t("aviso"), t("pres_err_destino"))
            return
        self.accept()
