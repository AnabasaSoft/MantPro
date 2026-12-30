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

"""Máquinas → 💶 Costes → 🎯 Presupuestos: el presupuesto anual de mantenimiento de cada sede o máquina frente a lo
gastado, con el detalle mes a mes. Solo administradores. Los cálculos son de nucleo/presupuestos.py."""

from datetime import date

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QBrush, QColor
from PyQt6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QDialog, QFileDialog, QGridLayout, QHBoxLayout,
                             QHeaderView, QLabel, QLineEdit, QMessageBox, QPushButton, QSplitter, QTableWidget,
                             QTableWidgetItem, QVBoxLayout, QWidget)

from ...idiomas import t
from ...nucleo import consumos, presupuestos
from ..comun import solo_admin

COLORES = {presupuestos.CERCA: "#e67e22", presupuestos.PASADO: "#e74c3c"}
ERRORES = {"importe": "pres_err_importe", "existe": "pres_err_existe", "destino": "pres_err_destino", "anio": "pres_err_destino"}


def texto_importe(valor):
    """El importe para escribirlo en un campo: «1500» o «1500,50»."""
    return (f"{valor:.0f}" if valor == int(valor) else f"{valor:.2f}").replace(".", ",")


class _Celda(QTableWidgetItem):
    """Celda de número: a la derecha, y se ordena por su valor."""
    def __init__(self, texto, valor, color=None):
        super().__init__(texto)
        self.valor = valor
        self.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        if color:
            self.setForeground(QBrush(QColor(color)))
            fuente = self.font()
            fuente.setBold(True)
            self.setFont(fuente)

    def __lt__(self, otro):
        return self.valor < getattr(otro, "valor", 0)


class DialogoPresupuesto(QDialog):
    """Alta (sin [presupuesto]) o cambio de un presupuesto."""
    def __init__(self, parent, anio, destinos=(), presupuesto=None):
        super().__init__(parent)
        self.anio, self.presupuesto = anio, presupuesto
        self.setWindowTitle(t("pres_title_editar").format(anio=anio, nombre=presupuesto["nombre"]) if presupuesto
                            else t("pres_title_nuevo").format(anio=anio))
        self.setMinimumWidth(480)
        l = QVBoxLayout(self)
        moneda = consumos.moneda()
        rejilla = QGridLayout()
        self.combo = None
        if not presupuesto:
            self.combo = QComboBox()
            for ambito, ident, nombre in destinos:
                self.combo.addItem(("🏢 " if ambito == presupuestos.SEDE else "🛠️ ") + nombre, (ambito, ident))
            rejilla.addWidget(QLabel(t("pres_para") + ":"), 0, 0)
            rejilla.addWidget(self.combo, 0, 1)
        self.campo = QLineEdit(texto_importe(presupuesto["importe"]) if presupuesto else "")
        rejilla.addWidget(QLabel(f"{t('pres_importe_anio')} ({moneda}):"), 1, 0)
        rejilla.addWidget(self.campo, 1, 1)
        rejilla.setColumnStretch(1, 1)
        l.addLayout(rejilla)
        self.check = QCheckBox(t("pres_a_mano"))
        l.addWidget(self.check)
        self.caja_meses = QWidget()
        g = QGridLayout(self.caja_meses)
        g.setContentsMargins(0, 0, 0, 0)
        self.campos_mes = []
        for m in range(12):                  # tres columnas de cuatro meses, de arriba abajo
            c = QLineEdit()
            c.textEdited.connect(self._sumar)
            g.addWidget(QLabel(t(f"mes_{m + 1:02d}") + ":"), m % 4, (m // 4) * 2)
            g.addWidget(c, m % 4, (m // 4) * 2 + 1)
            self.campos_mes.append(c)
        l.addWidget(self.caja_meses)
        nota = QLabel(t("pres_ayuda_importe"))
        nota.setWordWrap(True)
        nota.setStyleSheet("color: gray;")
        l.addWidget(nota)
        b = QHBoxLayout()
        b.addStretch()
        aceptar, cancelar = QPushButton(t("btn_aceptar")), QPushButton(t("btn_cancelar"))
        aceptar.setDefault(True)
        aceptar.clicked.connect(self._guardar)
        cancelar.clicked.connect(self.reject)
        b.addWidget(aceptar)
        b.addWidget(cancelar)
        l.addLayout(b)
        self.caja_meses.setVisible(False)
        if presupuesto and presupuesto["a_mano"]:
            self._poner_meses(presupuesto["meses"])
            self.check.setChecked(True)
            self._ver_meses(True)
        self.check.toggled.connect(self._al_marcar)

    def _poner_meses(self, importes):
        for c, v in zip(self.campos_mes, importes):
            c.setText(texto_importe(v))

    def _ver_meses(self, ver):
        self.caja_meses.setVisible(ver)
        self.campo.setReadOnly(ver)          # con los meses a mano, el del año es su suma
        self.campo.setEnabled(not ver)
        self.adjustSize()

    def _al_marcar(self, marcado):
        if marcado:                          # se empieza por las 12 partes iguales de lo escrito
            n = consumos.numero(self.campo.text())
            self._poner_meses(presupuestos.repartir(n if n and 0 < n <= presupuestos.IMPORTE_MAX else 0))
        self._ver_meses(marcado)

    def _sumar(self):
        valores = [consumos.numero(c.text()) for c in self.campos_mes]
        self.campo.setText(texto_importe(round(sum(v for v in valores if v), 2)))

    def _guardar(self):
        meses = [c.text() for c in self.campos_mes] if self.check.isChecked() else None
        try:
            if self.presupuesto:
                presupuestos.editar(self.presupuesto["id"], self.campo.text(), meses)
            else:
                ambito, ident = self.combo.currentData() or (None, None)
                presupuestos.crear(self.anio, ambito, ident, self.campo.text(), meses)
        except ValueError as e:
            QMessageBox.warning(self, self.windowTitle(), t(ERRORES.get(str(e), "pres_err_destino")))
            return
        self.accept()


class DialogoPresupuestos(QDialog):
    def __init__(self, parent, sede=None):
        super().__init__(parent)
        self.sede = sede
        self.moneda = consumos.moneda()
        self.filas = []
        self.setWindowTitle(t("title_presupuestos"))
        self.resize(1000, 640)
        l = QVBoxLayout(self)
        f = QHBoxLayout()
        f.addWidget(QLabel(t("lbl_anio") + ":"))
        self.combo_anio = QComboBox()
        for anio in presupuestos.anios(sede):
            self.combo_anio.addItem(str(anio), anio)
        self.combo_anio.setCurrentIndex(self.combo_anio.findData(date.today().year))
        self.combo_anio.currentIndexChanged.connect(lambda *_: self.recargar())
        f.addWidget(self.combo_anio)
        f.addStretch()
        l.addLayout(f)
        self.lbl_vacio = QLabel()
        l.addWidget(self.lbl_vacio)
        partes = QSplitter(Qt.Orientation.Vertical)
        self.tabla = self._tabla([t("pres_para"), t("pres_presupuesto"), t("pres_gastado"), "%", t("pres_quedan"), t("pres_previsto")])
        self.tabla.currentCellChanged.connect(lambda *_: self._mostrar_meses())
        self.tabla.cellDoubleClicked.connect(lambda *_: self._editar())
        partes.addWidget(self.tabla)
        self.tabla_mes = self._tabla([t("pres_mes"), t("pres_presupuesto"), t("pres_gastado"), t("pres_diferencia")])
        partes.addWidget(self.tabla_mes)
        partes.setSizes([230, 330])
        l.addWidget(partes, 1)
        self.lbl_nota = QLabel()
        self.lbl_nota.setWordWrap(True)
        self.lbl_nota.setStyleSheet("color: gray;")
        l.addWidget(self.lbl_nota)
        b = QHBoxLayout()
        for texto, accion in ((t("pres_btn_nuevo"), self._nuevo), (t("btn_editar"), self._editar), (t("btn_eliminar"), self._borrar)):
            boton = QPushButton(texto)
            boton.setAutoDefault(False)
            boton.clicked.connect(lambda _=False, hacer=accion: hacer())
            b.addWidget(boton)
        b.addStretch()
        for texto, accion in ((t("btn_exportar_excel_coste"), self._exportar), (t("cerrar"), self.accept)):
            boton = QPushButton(texto)
            boton.setAutoDefault(False)
            boton.clicked.connect(lambda _=False, hacer=accion: hacer())
            b.addWidget(boton)
        l.addLayout(b)
        self.recargar()

    @staticmethod
    def _tabla(cabeceras):
        tabla = QTableWidget(0, len(cabeceras))
        tabla.setHorizontalHeaderLabels(cabeceras)
        tabla.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        tabla.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        tabla.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        tabla.verticalHeader().setVisible(False)
        cab = tabla.horizontalHeader()
        for c in range(len(cabeceras)):
            cab.setSectionResizeMode(c, QHeaderView.ResizeMode.Stretch if c == 0 else QHeaderView.ResizeMode.ResizeToContents)
        return tabla

    def _dinero(self, valor):
        return consumos.formato_importe(valor, self.moneda)

    def anio(self):
        return self.combo_anio.currentData()

    def recargar(self, elegido=None):
        """Vuelve a leer los presupuestos del año. [elegido]: id del que se deja seleccionado."""
        actual = self._elegido()
        elegido = elegido or (actual["id"] if actual else None)
        self.filas = presupuestos.listar(self.anio(), self.sede)
        self.tabla.blockSignals(True)
        self.tabla.setRowCount(len(self.filas))
        for i, p in enumerate(self.filas):
            color = COLORES.get(p["nivel"])
            self.tabla.setItem(i, 0, QTableWidgetItem(("🏢 " if p["ambito"] == presupuestos.SEDE else "🛠️ ") + p["nombre"]))
            self.tabla.setItem(i, 1, _Celda(self._dinero(p["importe"]), p["importe"]))
            self.tabla.setItem(i, 2, _Celda(("≥ " if p["sin_precio"] else "") + self._dinero(p["gastado"]), p["gastado"]))
            self.tabla.setItem(i, 3, _Celda(f"{p['porcentaje']} %", p["porcentaje"], color))
            self.tabla.setItem(i, 4, _Celda(self._dinero(p["quedan"]), p["quedan"], COLORES[presupuestos.PASADO] if p["quedan"] < 0 else None))
            self.tabla.setItem(i, 5, _Celda(self._dinero(p["previsto"]), p["previsto"]))
        self.tabla.blockSignals(False)
        self.lbl_vacio.setText(t("pres_vacio").format(anio=self.anio()))
        self.lbl_vacio.setVisible(not self.filas)
        self.lbl_nota.setText(t("pres_nota") + (" " + t("pres_nota_sin_precio") if any(p["sin_precio"] for p in self.filas) else ""))
        if self.filas:
            self.tabla.selectRow(next((i for i, p in enumerate(self.filas) if p["id"] == elegido), 0))
        self._mostrar_meses()

    def _elegido(self):
        i = self.tabla.currentRow()
        return self.filas[i] if 0 <= i < len(self.filas) else None

    def _mostrar_meses(self):
        p = self._elegido()
        self.tabla_mes.setRowCount(12 if p else 0)
        for m in range(12 if p else 0):
            previsto, gastado = p["meses"][m], p["gastado_mes"][m]
            resto = round(previsto - gastado, 2)
            self.tabla_mes.setItem(m, 0, QTableWidgetItem(t(f"mes_{m + 1:02d}")))
            self.tabla_mes.setItem(m, 1, _Celda(self._dinero(previsto), previsto))
            self.tabla_mes.setItem(m, 2, _Celda(self._dinero(gastado) if gastado else "", gastado))
            self.tabla_mes.setItem(m, 3, _Celda(self._dinero(resto), resto, COLORES[presupuestos.PASADO] if resto < 0 else None))

    def _nuevo(self):
        if not solo_admin(self):
            return
        libres = presupuestos.destinos(self.anio(), self.sede)
        if not libres:
            QMessageBox.information(self, self.windowTitle(), t("pres_sin_destinos").format(anio=self.anio()))
            return
        if DialogoPresupuesto(self, self.anio(), libres).exec():
            self.recargar(max(p["id"] for p in presupuestos.listar(self.anio(), self.sede)))

    def _con_elegido(self):
        if not solo_admin(self):
            return None
        p = self._elegido()
        if p is None:
            QMessageBox.information(self, self.windowTitle(), t("pres_msg_elige"))
        return p

    def _editar(self):
        p = self._con_elegido()
        if p and DialogoPresupuesto(self, p["anio"], presupuesto=p).exec():
            self.recargar(p["id"])

    def _borrar(self):
        p = self._con_elegido()
        if p and QMessageBox.question(self, self.windowTitle(), t("pres_msg_borrar").format(anio=p["anio"], nombre=p["nombre"])) \
                == QMessageBox.StandardButton.Yes:
            presupuestos.borrar(p["id"])
            self.recargar()

    def _exportar(self):
        if not solo_admin(self):
            return
        try:
            import xlsxwriter  # noqa: F401
        except ImportError:
            QMessageBox.warning(self, t("title_falta_libreria"), t("msg_instalar_xlsxwriter"))
            return
        ruta, _ = QFileDialog.getSaveFileName(self, self.windowTitle(), presupuestos.nombre_fichero(self.anio()), "Excel (*.xlsx)")
        if not ruta:
            return
        if not ruta.lower().endswith(".xlsx"):
            ruta += ".xlsx"
        presupuestos.excel(ruta, self.anio(), self.filas)
        QMessageBox.information(self, t("title_exportado"), t("msg_coste_exportado").format(ruta=ruta))
