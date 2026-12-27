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

"""La ficha técnica de una máquina: el editor de filas «Campo · Valor» del diálogo «Editar máquina» y el bloque de
solo lectura que sale debajo de la foto."""

from PyQt6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton, QMessageBox,
                             QInputDialog, QCompleter, QTableWidget, QTableWidgetItem, QHeaderView,
                             QStyledItemDelegate, QAbstractItemView, QTextBrowser, QFrame)
from PyQt6.QtCore import Qt, QModelIndex

from ...idiomas import t
from ...nucleo import maquinas, sedes, usuarios


class _DelegadoFicha(QStyledItemDelegate):
    """Celdas de texto con el largo máximo de la ficha; en «Campo», además, las sugerencias al escribir."""
    def __init__(self, parent, sugerencias):
        super().__init__(parent)
        self.sugerencias = sugerencias

    def createEditor(self, parent, option, index):
        editor = QLineEdit(parent)
        editor.setMaxLength(maquinas.FICHA_MAX_NOMBRE if index.column() == 0 else maquinas.FICHA_MAX_VALOR)
        if index.column() == 0:
            completar = QCompleter(self.sugerencias, editor)
            completar.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
            completar.setFilterMode(Qt.MatchFlag.MatchContains)
            editor.setCompleter(completar)
        return editor


class EditorFicha(QWidget):
    """Tabla editable de la ficha técnica de la máquina [maquina_id] (None: máquina nueva)."""
    def __init__(self, parent, maquina_id=None):
        super().__init__(parent)
        self.maquina_id = maquina_id
        l = QVBoxLayout(self)
        l.setContentsMargins(0, 0, 0, 0)
        l.addWidget(QLabel(t("ficha_titulo")))
        self.tabla = QTableWidget(0, 2)
        self.tabla.setHorizontalHeaderLabels([t("ficha_col_campo"), t("ficha_col_valor")])
        self.tabla.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.tabla.verticalHeader().setVisible(False)
        self.tabla.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.tabla.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.tabla.setMinimumHeight(220)
        self.tabla.setItemDelegate(_DelegadoFicha(self.tabla, maquinas.nombres_sugeridos_ficha()))
        l.addWidget(self.tabla, 1)

        botones = QHBoxLayout()
        self.btn_anadir = QPushButton("➕ " + t("ficha_btn_anadir"))
        self.btn_quitar = QPushButton("➖ " + t("ficha_btn_quitar"))
        self.btn_subir, self.btn_bajar = QPushButton("▲"), QPushButton("▼")
        for boton, ayuda in ((self.btn_subir, "ficha_btn_subir"), (self.btn_bajar, "ficha_btn_bajar")):
            boton.setToolTip(t(ayuda))
            boton.setFixedWidth(32)
            boton.setStyleSheet("padding: 0;")
        for boton in (self.btn_anadir, self.btn_quitar, self.btn_subir, self.btn_bajar):
            boton.setAutoDefault(False)
            botones.addWidget(boton)
        botones.addStretch()
        l.addLayout(botones)
        self.btn_copiar = QPushButton(t("ficha_btn_copiar"))
        self.btn_copiar.setAutoDefault(False)
        l.addWidget(self.btn_copiar)

        self.btn_anadir.clicked.connect(self.anadir_fila)
        self.btn_quitar.clicked.connect(self.quitar_fila)
        self.btn_subir.clicked.connect(lambda: self.mover(-1))
        self.btn_bajar.clicked.connect(lambda: self.mover(1))
        self.btn_copiar.clicked.connect(self.copiar_de_otra)
        self._poner(maquinas.ficha_tecnica(maquina_id) if maquina_id is not None else [])

    def _confirmar(self):
        """Cierra la celda que se esté escribiendo (guardando lo escrito) y devuelve la fila elegida (-1: ninguna)."""
        fila = self.tabla.currentRow()
        self.tabla.setCurrentIndex(QModelIndex())
        return fila

    def _leer(self):
        texto = lambda i, j: self.tabla.item(i, j).text() if self.tabla.item(i, j) else ""
        return [{"nombre": texto(i, 0), "valor": texto(i, 1)} for i in range(self.tabla.rowCount())]

    def _poner(self, filas, elegida=-1):
        self.tabla.setRowCount(len(filas))
        for i, fila in enumerate(filas):
            self.tabla.setItem(i, 0, QTableWidgetItem(fila["nombre"]))
            self.tabla.setItem(i, 1, QTableWidgetItem(fila["valor"]))
        if 0 <= elegida < len(filas):
            self.tabla.setCurrentCell(elegida, 0)
        self.btn_anadir.setEnabled(len(filas) < maquinas.FICHA_MAX_FILAS)

    def filas(self):
        """Las filas tal como están en la tabla, en su orden."""
        self._confirmar()
        return self._leer()

    def anadir_fila(self):
        self._confirmar()
        filas = self._leer()
        if len(filas) >= maquinas.FICHA_MAX_FILAS:
            return
        self._poner(filas + [{"nombre": "", "valor": ""}], len(filas))
        self.tabla.editItem(self.tabla.item(len(filas), 0))

    def quitar_fila(self):
        i = self._confirmar()
        filas = self._leer()
        if 0 <= i < len(filas):
            del filas[i]
            self._poner(filas, min(i, len(filas) - 1))

    def mover(self, paso):
        i = self._confirmar()
        filas = self._leer()
        j = i + paso
        if 0 <= i < len(filas) and 0 <= j < len(filas):
            filas[i], filas[j] = filas[j], filas[i]
            i = j
        self._poner(filas, i)

    def copiar_de_otra(self):
        """Trae los nombres y los valores de la ficha de otra máquina (para retocarlos después)."""
        self._confirmar()
        fichas = maquinas.todas_las_fichas()
        con_ficha = [i for i, _nivel, _nombre in maquinas.para_elegir(sedes.permitidas(usuarios.SESION_ACTUAL))
                     if i != self.maquina_id and i in fichas]
        if not con_ficha:
            QMessageBox.information(self, t("aviso"), t("ficha_copiar_ninguna"))
            return
        rutas = maquinas.mapa_rutas_completas()
        textos = []
        for id_maquina in con_ficha:       # dos con la misma ruta: que el combo las distinga
            ruta = rutas.get(id_maquina, "")
            textos.append(ruta if ruta not in textos else f"{ruta} (#{id_maquina})")
        elegida, ok = QInputDialog.getItem(self, t("ficha_btn_copiar"), t("ficha_copiar_elegir"), textos, 0, False)
        if not ok or elegida not in textos:
            return
        nuevas = fichas[con_ficha[textos.index(elegida)]]
        actuales = [f for f in self._leer() if f["nombre"].strip() or f["valor"].strip()]
        if actuales:
            caja = QMessageBox(QMessageBox.Icon.Question, t("ficha_btn_copiar"), t("ficha_copiar_pregunta"),
                               QMessageBox.StandardButton.NoButton, self)
            sustituir = caja.addButton(t("ficha_copiar_sustituir"), QMessageBox.ButtonRole.AcceptRole)
            anadir = caja.addButton(t("ficha_copiar_anadir"), QMessageBox.ButtonRole.ActionRole)
            caja.addButton(t("btn_cancelar"), QMessageBox.ButtonRole.RejectRole)
            caja.exec()
            if caja.clickedButton() is anadir:
                nuevas = actuales + nuevas
            elif caja.clickedButton() is not sustituir:
                return
        self._poner(nuevas[:maquinas.FICHA_MAX_FILAS])


class BloqueFicha(QTextBrowser):
    """Texto de solo lectura (se puede seleccionar y copiar), que ajusta líneas al ancho del panel, ocupa lo que
    necesita hasta un tope (después, barra de desplazamiento) y se oculta si no hay nada."""
    ALTO_MAXIMO = 240

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setStyleSheet("background: transparent; font-size: 12px;")
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setMinimumWidth(1)
        self.hide()

    def poner(self, html):
        self.setHtml(html)
        self.setVisible(bool(html))
        self._ajustar()

    def resizeEvent(self, evento):
        super().resizeEvent(evento)
        self._ajustar()

    def _ajustar(self):
        alto = min(int(self.document().size().height()) + 4, self.ALTO_MAXIMO)
        if self.height() != alto or self.maximumHeight() != alto:
            self.setFixedHeight(alto)
