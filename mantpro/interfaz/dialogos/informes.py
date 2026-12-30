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

"""Dashboard → 📋 Informes: los informes configurables guardados, su resultado y su exportación a PDF y Excel. Solo
administradores. Todo lo calcula nucleo/informes.py; aquí solo se pinta."""

import os

from PyQt6.QtCore import QDate, Qt
from PyQt6.QtGui import QBrush, QColor
from PyQt6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QDateEdit, QDialog, QFileDialog, QGridLayout, QGroupBox,
                             QHBoxLayout, QHeaderView, QLabel, QLineEdit, QListWidget, QMessageBox, QPushButton, QSplitter,
                             QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from ...idiomas import t
from ...nucleo import consumos, informes, maquinas
from ...nucleo.rutas import DATA_DIR
from ..comun import solo_admin
from .contratas import formato_qdate

FILAS_PANTALLA = 2000
ERRORES = {"nombre": "inf_err_nombre", "repetido": "inf_err_repetido", "columnas": "inf_err_columnas", "fechas": "inf_err_fechas",
           "maquina": "pres_err_destino", "no_existe": "inf_err_no_existe", "solo_admin": "msg_solo_admin_accion"}


class DialogoInforme(QDialog):
    """Alta (sin [informe]) o cambio de un informe."""
    def __init__(self, parent, db, informe=None):
        super().__init__(parent)
        self.informe, self.guardado = informe, None
        d = informe["definicion"] if informe else informes.nueva()
        self.setWindowTitle(t("inf_title_editar") if informe else t("inf_title_nuevo"))
        self.setMinimumWidth(620)
        l = QVBoxLayout(self)
        g = QGridLayout()
        g.setColumnStretch(1, 1)
        self.nombre = QLineEdit(informe["nombre"] if informe else "")
        self.nombre.setMaxLength(informes.NOMBRE_MAX)
        self.datos = self._combo([(k, t(v)) for k, v in informes.DATOS.items()], d["datos"])
        self.periodo = self._combo([(k, t(v)) for k, v in informes.PERIODOS.items()], d["periodo"])
        self.desde, self.hasta = QDateEdit(), QDateEdit()
        hoy = QDate.currentDate()
        for campo, valor, partida in ((self.desde, d["desde"], QDate(hoy.year(), 1, 1)), (self.hasta, d["hasta"], hoy)):
            campo.setCalendarPopup(True)
            campo.setDisplayFormat(formato_qdate())
            campo.setDate(QDate.fromString(valor, "yyyy-MM-dd") if valor else partida)
        rutas = sorted(maquinas.mapa_rutas_completas().items(), key=lambda x: x[1].casefold())
        self.maquina = self._combo([(None, t("filtro_todas"))] + rutas, informe["maquina_id"] if informe else None)
        nombres = informes.personas(db, d["tecnico"])
        self.tecnico = self._combo([("", t("filtro_todos"))] + [(n, n) for n in nombres], d["tecnico"])
        self.tipo = QComboBox()
        self.texto = QLineEdit(d["texto"])
        self.texto.setMaxLength(informes.TEXTO_MAX)
        self.agrupar, self.orden = QComboBox(), QComboBox()
        self.fechas = QWidget()
        hf = QHBoxLayout(self.fechas)
        hf.setContentsMargins(0, 0, 0, 0)
        for rotulo, campo in ((t("inf_desde"), self.desde), (t("inf_hasta"), self.hasta)):
            hf.addWidget(QLabel(rotulo + ":"))
            hf.addWidget(campo)
        hf.addStretch()
        self.rotulos = {}
        for i, (rotulo, w) in enumerate(((t("aud_f_nombre"), self.nombre), (t("inf_datos"), self.datos), (t("aud_periodo"), self.periodo),
                                         ("", self.fechas), (t("hdr_maquina"), self.maquina), (t("hdr_tecnico"), self.tecnico),
                                         (t("inf_tipo"), self.tipo), (t("inf_texto"), self.texto), (t("inf_agrupar"), self.agrupar),
                                         (t("inf_orden"), self.orden))):
            if rotulo:
                self.rotulos[w] = QLabel(rotulo + ":")
                g.addWidget(self.rotulos[w], i, 0)
            g.addWidget(w, i, 1)
        l.addLayout(g)
        self.solo_totales = QCheckBox(t("inf_solo_totales"))
        self.solo_totales.setChecked(d["solo_totales"])
        self.descendente = QCheckBox(t("inf_descendente"))
        self.descendente.setChecked(d["descendente"])
        self.principales = QCheckBox(t("inf_principales"))
        self.principales.setChecked(d["principales"])
        for w in (self.solo_totales, self.descendente, self.principales):
            l.addWidget(w)
        caja = QGroupBox(t("inf_columnas"))
        self.rejilla = QGridLayout(caja)
        self.checks = {}
        l.addWidget(caja)
        b = QHBoxLayout()
        b.addStretch()
        aceptar, cancelar = QPushButton(t("btn_aceptar")), QPushButton(t("btn_cancelar"))
        aceptar.setDefault(True)
        aceptar.clicked.connect(self._guardar)
        cancelar.clicked.connect(self.reject)
        b.addWidget(aceptar)
        b.addWidget(cancelar)
        l.addLayout(b)
        self._poner_datos(d)
        self.datos.currentIndexChanged.connect(lambda *_: self._poner_datos(informes.nueva(self.datos.currentData())))
        self.periodo.currentIndexChanged.connect(lambda *_: self._ver())
        self.agrupar.currentIndexChanged.connect(lambda *_: self._ver())

    @staticmethod
    def _combo(opciones, elegido):
        c = QComboBox()
        for valor, rotulo in opciones:
            c.addItem(rotulo, valor)
        c.setCurrentIndex(max(0, next((i for i, (v, _) in enumerate(opciones) if v == elegido), 0)))
        return c

    def _poner_datos(self, d):
        """Las columnas, los tipos, los grupos y el orden dependen de los datos."""
        datos = d["datos"]
        for c in self.checks.values():
            self.rejilla.removeWidget(c)
            c.deleteLater()
        self.checks = {}
        for i, (clave, (rotulo, _)) in enumerate(informes.COLUMNAS[datos].items()):
            c = QCheckBox(t(rotulo))
            c.setChecked(clave in d["columnas"])
            self.rejilla.addWidget(c, i // 3, i % 3)
            self.checks[clave] = c
        for combo, opciones, elegido in (
                (self.tipo, [(k, t(v)) for k, v in informes.TIPOS[datos].items()], d["tipo"]),
                (self.agrupar, [(k, t(v)) for k, v in informes.AGRUPAR[datos].items()], d["agrupar"]),
                (self.orden, [(k, t(v[0])) for k, v in informes.COLUMNAS[datos].items()], d["orden"])):
            combo.blockSignals(True)
            combo.clear()
            for valor, rotulo in opciones:
                combo.addItem(rotulo, valor)
            combo.setCurrentIndex(max(0, combo.findData(elegido)))
            combo.blockSignals(False)
        self.descendente.setChecked(d["descendente"])
        self._ver()

    def _ver(self):
        self.fechas.setVisible(self.periodo.currentData() == "fechas")
        self.solo_totales.setVisible(bool(self.agrupar.currentData()))
        datos = self.datos.currentData()
        self.principales.setVisible(datos == informes.MAQUINAS)
        for campo, vale in ((self.maquina, informes.CON_MAQUINA), (self.tecnico, informes.CON_PERSONA)):
            campo.setVisible(datos in vale)
            self.rotulos[campo].setVisible(datos in vale)

    def definicion(self):
        return {"datos": self.datos.currentData(), "columnas": [k for k, c in self.checks.items() if c.isChecked()],
                "periodo": self.periodo.currentData(), "desde": self.desde.date().toString("yyyy-MM-dd"),
                "hasta": self.hasta.date().toString("yyyy-MM-dd"), "agrupar": self.agrupar.currentData(),
                "solo_totales": self.solo_totales.isChecked(), "orden": self.orden.currentData(),
                "descendente": self.descendente.isChecked(), "tipo": self.tipo.currentData(), "tecnico": self.tecnico.currentData(),
                "texto": self.texto.text(), "principales": self.principales.isChecked()}

    def _guardar(self):
        try:
            self.guardado = informes.guardar(self.nombre.text(), self.definicion(), self.maquina.currentData(),
                                             self.informe["id"] if self.informe else None)
        except ValueError as e:
            QMessageBox.warning(self, self.windowTitle(), t(ERRORES.get(str(e), "inf_err_no_existe")))
            return
        self.accept()


class DialogoInformes(QDialog):
    def __init__(self, parent, db, sede=None):
        super().__init__(parent)
        self.db, self.sede = db, sede
        self.resultado = None
        self.setWindowTitle(t("title_informes"))
        self.resize(1200, 700)
        l = QVBoxLayout(self)
        partes = QSplitter(Qt.Orientation.Horizontal)
        self.lista = QListWidget()
        self.lista.currentRowChanged.connect(lambda *_: self._mostrar())
        self.lista.itemDoubleClicked.connect(lambda *_: self._editar())
        partes.addWidget(self.lista)
        derecha = QWidget()
        d = QVBoxLayout(derecha)
        d.setContentsMargins(0, 0, 0, 0)
        self.lbl_periodo, self.lbl_nota = QLabel(), QLabel()
        for w in (self.lbl_periodo, self.lbl_nota):
            w.setTextFormat(Qt.TextFormat.PlainText)
            w.setWordWrap(True)
        self.lbl_nota.setStyleSheet("color: gray;")
        self.tabla = QTableWidget(0, 0)
        self.tabla.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.tabla.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.tabla.verticalHeader().setVisible(False)
        d.addWidget(self.lbl_periodo)
        d.addWidget(self.tabla, 1)
        d.addWidget(self.lbl_nota)
        partes.addWidget(derecha)
        partes.setSizes([260, 940])
        l.addWidget(partes, 1)
        b = QHBoxLayout()
        self.botones_informe = []
        for texto, accion, con_informe in ((t("inf_btn_nuevo"), self._nuevo, False), (t("btn_editar"), self._editar, True),
                                           (t("btn_eliminar"), self._borrar, True), (None, None, False),
                                           (t("btn_exportar_pdf_corto"), lambda: self._exportar("pdf"), True),
                                           (t("btn_exportar_excel_corto"), lambda: self._exportar("xlsx"), True),
                                           (t("cerrar"), self.accept, False)):
            if texto is None:
                b.addStretch()
                continue
            boton = QPushButton(texto)
            boton.setAutoDefault(False)
            boton.clicked.connect(lambda _=False, hacer=accion: hacer())
            b.addWidget(boton)
            if con_informe:
                self.botones_informe.append(boton)
        l.addLayout(b)
        self.recargar()

    def recargar(self, elegido=None):
        self.guardados = informes.listar()
        self.lista.blockSignals(True)
        self.lista.clear()
        self.lista.addItems([f["nombre"] for f in self.guardados])
        if self.guardados:
            self.lista.setCurrentRow(next((i for i, f in enumerate(self.guardados) if f["id"] == elegido), 0))
        self.lista.blockSignals(False)
        for boton in self.botones_informe:
            boton.setEnabled(bool(self.guardados))
        self._mostrar()

    def _elegido(self):
        i = self.lista.currentRow()
        return self.guardados[i] if 0 <= i < len(self.guardados) else None

    def _mostrar(self):
        f = self._elegido()
        self.tabla.setRowCount(0)
        self.tabla.setColumnCount(0)
        self.resultado, notas = None, []
        if f is None:
            self.lbl_periodo.setText(t("inf_vacio"))
            self.lbl_nota.setText("")
            return
        r = self.resultado = informes.calcular(f["definicion"], f["maquina_id"], self.sede)
        self.lbl_periodo.setText(" · ".join(x for x in (f"{t('aud_periodo')}: {r['periodo']}", r["filtros"]) if x))
        if r["aviso"]:
            notas.append(t(r["aviso"]))
        elif not r["n"]:
            notas.append(t("inf_sin_filas"))
        if r["sin_precio"]:
            notas.append(t(r["sin_precio"]))
        cols, moneda = r["columnas"], consumos.moneda()
        # (valores, clase de fila): «grupo», «total» o None
        lineas, vistas = [], 0
        for bloque in r["bloques"]:
            if vistas >= FILAS_PANTALLA:
                break
            if bloque["titulo"] is not None:
                lineas.append((bloque["titulo"], "grupo"))
            trozo = bloque["filas"][:FILAS_PANTALLA - vistas]
            vistas += len(trozo)
            lineas += [(x, None) for x in trozo]
            if bloque["total"] is not None:
                lineas.append((bloque["total"], "total"))
        if r["total"]:
            lineas.append((r["total"], "general"))
        if vistas < r["n"]:
            notas.append(t("inf_cortado").format(n=vistas))
        self.lbl_nota.setText(" ".join(notas))
        self.tabla.setUpdatesEnabled(False)
        self.tabla.setColumnCount(len(cols))
        self.tabla.setHorizontalHeaderLabels([c["texto"] for c in cols])
        self.tabla.setRowCount(len(lineas))
        fuente = self.tabla.font()
        fuente.setBold(True)
        self.tabla.clearSpans()
        for i, (valores, clase) in enumerate(lineas):
            if clase == "grupo":
                item = QTableWidgetItem(valores)
                item.setFont(fuente)
                item.setForeground(QBrush(QColor("#3daee9")))
                self.tabla.setItem(i, 0, item)
                if len(cols) > 1:
                    self.tabla.setSpan(i, 0, 1, len(cols))
                continue
            for j, (v, c) in enumerate(zip(valores, cols)):
                texto = informes.texto(v, c["clase"], moneda)
                rotulo = clase and j == 0 and v is None
                item = QTableWidgetItem(t("lbl_total" if clase == "total" else "inf_total_general") if rotulo else texto)
                if c["clase"] not in ("texto", "fecha") and not rotulo:
                    item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                if clase:
                    item.setFont(fuente)
                if len(texto) > 60:
                    item.setToolTip(texto)
                self.tabla.setItem(i, j, item)
        self.tabla.resizeColumnsToContents()
        for j in range(len(cols)):
            self.tabla.setColumnWidth(j, min(self.tabla.columnWidth(j), 380))
        self.tabla.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        self.tabla.setUpdatesEnabled(True)

    def _con_elegido(self):
        if not solo_admin(self):
            return None
        f = self._elegido()
        if f is None:
            QMessageBox.information(self, self.windowTitle(), t("inf_msg_elige"))
        return f

    def _nuevo(self):
        if not solo_admin(self):
            return
        d = DialogoInforme(self, self.db)
        if d.exec():
            self.recargar(d.guardado)

    def _editar(self):
        f = self._con_elegido()
        if f and DialogoInforme(self, self.db, f).exec():
            self.recargar(f["id"])

    def _borrar(self):
        f = self._con_elegido()
        if f and QMessageBox.question(self, self.windowTitle(), t("inf_msg_borrar").format(nombre=f["nombre"])) == QMessageBox.StandardButton.Yes:
            informes.borrar(f["id"])
            self.recargar()

    def _exportar(self, formato):
        f = self._con_elegido()
        if not f:
            return
        if not self.resultado or not self.resultado["n"]:
            QMessageBox.information(self, self.windowTitle(), t("inf_sin_filas"))
            return
        filtro = "PDF (*.pdf)" if formato == "pdf" else "Excel (*.xlsx)"
        ruta, _ = QFileDialog.getSaveFileName(self, self.windowTitle(), informes.nombre_fichero(f["nombre"], formato), filtro)
        if not ruta:
            return
        if not ruta.lower().endswith("." + formato):
            ruta += "." + formato
        try:
            informes.generar(ruta, formato, f["nombre"], self.resultado, ruta_logo=os.path.join(DATA_DIR, "Logo.jpg"))
        except (OSError, ImportError) as e:
            QMessageBox.warning(self, t("title_error"), str(e))
            return
        QMessageBox.information(self, t("title_exportado"), t("msg_coste_exportado").format(ruta=ruta))
