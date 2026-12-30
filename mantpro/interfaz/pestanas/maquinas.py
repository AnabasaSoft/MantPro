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

"""Pestaña «Máquinas»: árbol, fotos e indicadores."""

import os
import shutil
from datetime import datetime
from html import escape
from PyQt6.QtWidgets import (QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QMessageBox,
                             QHeaderView, QComboBox, QTreeWidget, QSplitter, QWidget, QTableWidget,
                             QAbstractItemView, QMenu, QTabWidget, QFileDialog, QInputDialog, QTableWidgetItem)
from PyQt6.QtCore import Qt, QSettings, QUrl
from PyQt6.QtGui import QColor, QPixmap, QBrush, QDesktopServices

from ... import idiomas
from ...idiomas import t
from ..comun import _estilo_zona_arrastre, abrir_fichero_local, abrir_url_externa, pixmap_de, solo_admin, tt
from ..dialogos.maquinas import DialogoEditarMaquina, DialogoRepuestoMaquina
from ..widgets.documentos import ZonaSoltarFicheros
from ..widgets.ficha_tecnica import BloqueFicha
from ..widgets.fotos import VisorFoto
from ..widgets.graficos import GraficoCircularTrabajos
from ..widgets.ordenables import _ItemArbolOrdenable, _ItemTablaOrdenable
from ...nucleo import criticidad
from ...nucleo import almacen, cifrado_ficheros, documentos, etiquetas, ficha_maquinas, historial, informe_repuestos, maquinas, seguridad, sedes, usuarios
from ...nucleo.fotos import importar_elegida, FotoNoValida

class PestanaMaquinas:
    """Pestaña «Máquinas»: árbol, fotos e indicadores.

    Mixin de MaintenanceApp: sus métodos usan el estado de la ventana
    principal (self.db, self.tabs...) como si estuvieran en la propia clase."""

    # ==========================================
    # MÁQUINAS
    # ==========================================
    def init_maquinas_tab(self):
        l = QVBoxLayout()
        h_tools = QHBoxLayout()
        b_nueva = QPushButton(tt("btn_nueva_maquina", "➕ Nueva máquina")); b_nueva.clicked.connect(self._maquina_nueva)
        b_nueva_sub = QPushButton(tt("btn_nueva_submaquina", "➕ Nueva submáquina")); b_nueva_sub.clicked.connect(self._maquina_nueva_sub)
        b_editar = QPushButton(tt("btn_editar_maquina", "✏️ Editar")); b_editar.clicked.connect(self._maquina_editar)
        b_eliminar = QPushButton(tt("btn_eliminar_maquina", "🗑️ Eliminar")); b_eliminar.setStyleSheet("background-color:#c0392b; color: white;"); b_eliminar.clicked.connect(self._maquina_eliminar)
        b_expandir = QPushButton(tt("btn_expandir_todo", "⬇️ Expandir todo")); b_expandir.clicked.connect(self._maquinas_expandir_todo)
        b_contraer = QPushButton(tt("btn_contraer_todo", "⬆️ Contraer todo"))
        b_qr = QPushButton(tt("btn_etiquetas_qr", "🏷️ Etiquetas QR")); b_qr.clicked.connect(self._maquinas_etiquetas_qr)
        b_qr.setToolTip(tt("tt_etiquetas_qr", "PDF con etiquetas QR para pegar en las máquinas: al escanearlas con MantPro se abre su ficha."))
        b_contadores = QPushButton(tt("btn_contadores", "📟 Contadores")); b_contadores.clicked.connect(self._maquina_contadores)
        b_contadores.setToolTip(tt("tt_contadores", "Horas de uso, ciclos o km de la máquina seleccionada: sus lecturas y los preventivos por contador."))
        b_lecturas = QPushButton(tt("btn_lecturas_checklist", "📈 Lecturas")); b_lecturas.clicked.connect(self._maquina_lecturas)
        b_lecturas.setToolTip(tt("tt_lecturas_checklist", "Cómo evolucionan las medidas de las listas de comprobación (resistencia de tierra, aislamiento…) de la máquina seleccionada y sus submáquinas."))
        b_coste = QPushButton(tt("btn_costes_maquina", "💶 Costes")); b_coste.clicked.connect(self._maquinas_coste_repuestos)
        b_coste.setToolTip(tt("tt_costes_maquina", "Coste del mantenimiento de cada máquina por año: horas trabajadas, mano de obra y repuestos."))
        b_clases = QPushButton(t("clase_btn")); b_clases.clicked.connect(self._maquinas_clases)
        b_clases.setToolTip(t("clase_tt"))
        for b in [b_nueva, b_nueva_sub, b_editar, b_eliminar, b_expandir, b_contraer, b_contadores, b_lecturas, b_qr, b_coste, b_clases]: h_tools.addWidget(b)
        self.btn_clases_maquina = b_clases  # lleva costes: solo administradores
        self.btn_costes_maquina = b_coste   # solo lo ve un administrador (se actualiza al refrescar)
        self._botones_edicion_maquinas = (b_nueva, b_nueva_sub, b_editar, b_eliminar)   # un técnico solo consulta (al refrescar)
        h_tools.addStretch()
        l.addLayout(h_tools)

        h_cuerpo = QHBoxLayout()
        self.arbol_maquinas = QTreeWidget()
        self.arbol_maquinas.setColumnCount(5)
        self.arbol_maquinas.setHeaderLabels([tt("hdr_maquina", "Máquina"), tt("hdr_trabajos", "Trabajos"), tt("hdr_fecha_maquina", "Fecha"), tt("hdr_zona", "Zona"), t("clase_hdr")])
        self.arbol_maquinas.headerItem().setToolTip(4, t("clase_tt"))
        self.arbol_maquinas.header().setStretchLastSection(False)
        self.arbol_maquinas.header().setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        self.arbol_maquinas.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.arbol_maquinas.header().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.arbol_maquinas.header().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.arbol_maquinas.header().setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        self.arbol_maquinas.setSortingEnabled(True)
        self.arbol_maquinas.itemExpanded.connect(self._maquina_item_expandido)
        self.arbol_maquinas.itemDoubleClicked.connect(self._maquina_item_doble_click)
        self.arbol_maquinas.currentItemChanged.connect(self._maquina_mostrar_foto_seleccionada)
        # Árbol arriba y, debajo, los repuestos de la máquina seleccionada.
        split_izq = QSplitter(Qt.Orientation.Vertical)
        arriba = QWidget(); v_arbol = QVBoxLayout(arriba); v_arbol.setContentsMargins(0, 0, 0, 0)
        h_clase = QHBoxLayout()
        h_clase.addWidget(QLabel(t("clase_hdr") + ":"))
        self.combo_clase_maquinas = QComboBox()
        self.combo_clase_maquinas.addItem(t("filtro_todas"), None)
        for letra, clave in [*criticidad.CLASES.items(), (criticidad.SIN, "clase_sin")]:
            self.combo_clase_maquinas.addItem(t(clave), letra)
        self.combo_clase_maquinas.currentIndexChanged.connect(lambda _: self.refrescar_arbol_maquinas())
        h_clase.addWidget(self.combo_clase_maquinas); h_clase.addStretch()
        v_arbol.addLayout(h_clase); v_arbol.addWidget(self.arbol_maquinas)
        split_izq.addWidget(arriba)
        split_izq.addWidget(self._crear_panel_inferior())
        split_izq.setStretchFactor(0, 3); split_izq.setStretchFactor(1, 1)
        h_cuerpo.addWidget(split_izq, 65)
        b_contraer.clicked.connect(self.arbol_maquinas.collapseAll)

        v_foto = QVBoxLayout()
        v_foto.addWidget(QLabel(tt("lbl_foto_maquina", "Foto de la máquina")))
        self.lbl_foto_maquina = QLabel(tt("lbl_sin_foto", "Sin foto"))
        self.lbl_foto_maquina.setMinimumSize(220, 220)
        self.lbl_foto_maquina.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_foto_maquina.setStyleSheet(_estilo_zona_arrastre())
        self.lbl_foto_maquina.setCursor(Qt.CursorShape.PointingHandCursor)
        self.lbl_foto_maquina.mousePressEvent = self._maquina_ver_foto_grande
        v_foto.addWidget(self.lbl_foto_maquina)

        self.lbl_indicadores_maquina = QLabel("")
        self.lbl_indicadores_maquina.setWordWrap(True)
        self.lbl_indicadores_maquina.setStyleSheet("padding: 6px; font-size: 12px;")
        v_foto.addWidget(self.lbl_indicadores_maquina)

        self.bloque_ficha_maquina = BloqueFicha()     # ficha técnica y contadores; oculto si no hay nada
        v_foto.addWidget(self.bloque_ficha_maquina)

        v_foto.addStretch(1)  # empuja el bloque de la gráfica hacia abajo
        v_foto.addWidget(QLabel(tt("lbl_grafico_trabajos_maquina", "Trabajos por máquina")))

        h_grafico = QHBoxLayout()
        self.grafico_trabajos_maquina = GraficoCircularTrabajos()
        h_grafico.addWidget(self.grafico_trabajos_maquina, 1)
        v_combo_anio = QVBoxLayout()
        v_combo_anio.addWidget(QLabel(tt("lbl_anio_grafico", "Año:")))
        self.combo_anio_grafico = QComboBox()
        self.combo_anio_grafico.currentIndexChanged.connect(self._actualizar_grafico_trabajos)
        v_combo_anio.addWidget(self.combo_anio_grafico)
        v_combo_anio.addWidget(QLabel(tt("lbl_zona_grafico", "Zona:")))
        self.combo_zona_grafico = QComboBox()
        self.combo_zona_grafico.currentIndexChanged.connect(self._actualizar_grafico_trabajos)
        v_combo_anio.addWidget(self.combo_zona_grafico)
        v_combo_anio.addStretch()
        h_grafico.addLayout(v_combo_anio)
        v_foto.addLayout(h_grafico)

        v_foto.addStretch(1)
        h_cuerpo.addLayout(v_foto, 35)

        l.addLayout(h_cuerpo)
        self.tab_maquinas.setLayout(l)
        self.refrescar_arbol_maquinas()
        self.refrescar_repuestos_maquina()
        self.refrescar_documentos_maquina()
        self.refrescar_avisos_maquina()

    # ------------------------------------------------------- panel de debajo del árbol

    def _crear_panel_inferior(self):
        """Bajo el árbol, dos pestañas: «Repuestos» y «📄 Documentación» (manuales, planos y esquemas)."""
        # Los documentos viven en una carpeta propia, hermana de la de fotos (nucleo/documentos.py)
        self.almacen_documentos = documentos.AlmacenLocal(documentos.carpeta_hermana(self.carpeta_fotos))
        documentos.configurar_almacen(self.almacen_documentos)
        self.tabs_inferior_maquinas = QTabWidget()
        self.tabs_inferior_maquinas.addTab(self._crear_panel_repuestos(), tt("lbl_repuestos", "🔩 Repuestos"))
        self.tabs_inferior_maquinas.addTab(self._crear_panel_documentos(), tt("doc_tab", "📄 Documentación"))
        self.tabs_inferior_maquinas.addTab(self._crear_panel_avisos(), tt("tab_avisos_maquina", "🔁 Avisos"))
        return self.tabs_inferior_maquinas

    # ------------------------------------------------------- avisos preventivos de la máquina

    def _crear_panel_avisos(self):
        panel = QWidget(); v = QVBoxLayout(panel); v.setContentsMargins(0, 4, 0, 0)
        cab = QHBoxLayout()
        self.lbl_avisos_maquina = QLabel(tt("lbl_avisos_sin_maquina", "🔁 Avisos (selecciona una máquina)"))
        self.lbl_avisos_maquina.setWordWrap(True); self.lbl_avisos_maquina.setMinimumWidth(40)    # un nombre largo no ensancha el panel
        cab.addWidget(self.lbl_avisos_maquina, 1)
        self.btn_aviso_nuevo_maquina = QPushButton(tt("btn_aviso_nuevo_maquina", "➕ Nuevo aviso para esta máquina"))
        self.btn_aviso_nuevo_maquina.clicked.connect(self._aviso_maquina_nuevo)
        self.btn_aviso_editar_maquina = QPushButton(tt("btn_aviso_editar_maquina", "✏️ Editar"))
        self.btn_aviso_editar_maquina.clicked.connect(self._aviso_maquina_editar)
        self.btn_aviso_ir_maquina = QPushButton(tt("btn_ir_a_avisos", "Ir a Avisos"))
        self.btn_aviso_ir_maquina.clicked.connect(self._aviso_maquina_ir)
        for b in (self.btn_aviso_nuevo_maquina, self.btn_aviso_editar_maquina, self.btn_aviso_ir_maquina):
            cab.addWidget(b)
        v.addLayout(cab)
        self.tabla_avisos_maquina = QTableWidget(0, 5)
        self.tabla_avisos_maquina.setHorizontalHeaderLabels([t("hdr_estado"), t("hdr_titulo"), t("hdr_frecuencia"),
                                                             t("hdr_proxima"), t("hdr_asignado")])
        cab_t = self.tabla_avisos_maquina.horizontalHeader()
        cab_t.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        cab_t.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.tabla_avisos_maquina.verticalHeader().setVisible(False)
        self.tabla_avisos_maquina.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.tabla_avisos_maquina.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.tabla_avisos_maquina.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.tabla_avisos_maquina.setAlternatingRowColors(True)
        self.tabla_avisos_maquina.cellDoubleClicked.connect(lambda _r, _c: self._aviso_maquina_editar())
        v.addWidget(self.tabla_avisos_maquina)
        self.lbl_avisos_maquina_vacio = QLabel(""); self.lbl_avisos_maquina_vacio.setWordWrap(True)
        v.addWidget(self.lbl_avisos_maquina_vacio)
        return panel

    def refrescar_avisos_maquina(self):
        """La pestaña «🔁 Avisos» de la máquina seleccionada (lo calcula el núcleo, nucleo/avisos.py: de_maquina)."""
        if not hasattr(self, "tabla_avisos_maquina"): return
        from ...nucleo import avisos as avisos_nucleo
        id_maquina, nombre = self._maquina_seleccionada()
        puede = usuarios.es_admin()
        self.lbl_avisos_maquina.setText(
            tt("lbl_avisos_de", "🔁 Avisos de {maquina}").format(maquina=nombre) if id_maquina
            else tt("lbl_avisos_sin_maquina", "🔁 Avisos (selecciona una máquina)"))
        self.btn_aviso_nuevo_maquina.setVisible(puede)
        self.btn_aviso_editar_maquina.setVisible(puede)
        self.btn_aviso_nuevo_maquina.setEnabled(id_maquina is not None)
        self.btn_aviso_editar_maquina.setEnabled(id_maquina is not None)
        self.btn_aviso_ir_maquina.setEnabled(id_maquina is not None)
        filas = []
        if id_maquina is not None:
            try:
                filas = avisos_nucleo.de_maquina(self.db, id_maquina, usuarios.SESION_ACTUAL)
            except ValueError:
                filas = []
        self.lbl_avisos_maquina_vacio.setText(
            "" if filas else (tt("msg_sin_avisos_maquina", "Esta máquina no tiene avisos preventivos.") if id_maquina else
                              tt("msg_selecciona_maquina_avisos", "Selecciona una máquina del árbol para ver sus avisos.")))
        self.tabla_avisos_maquina.setRowCount(len(filas))
        for r, f in enumerate(filas):
            clave, color, _ = avisos_nucleo.ESTADOS[f["estado"]]
            reloj = "⏰ " if f["estado"] in ("ATRASADO", "PENDIENTE") else ""
            item_e = QTableWidgetItem(reloj + t(clave)); item_e.setForeground(QColor(color))
            linea_contrata = avisos_nucleo.texto_contrata(f)      # «A cargo de: X» bajo el título
            item_t = QTableWidgetItem("\n".join(x for x in (avisos_nucleo.titulo_en_tabla(f), linea_contrata) if x)); item_t.setData(Qt.ItemDataRole.UserRole, f["id"])
            item_f = QTableWidgetItem(f["texto_frecuencia"])
            # solo por contador: la lectura a la que toca (o «sin lecturas»), como la tabla de Avisos; no una fecha inventada
            item_p = QTableWidgetItem(f["rango"] if (f["contador"] and f["contador"]["solo_contador"])
                                      else idiomas.formato_fecha_localizada(f["proxima"].isoformat()))
            item_a = QTableWidgetItem(f["asignado_nombre"] or tt("lbl_sin_asignar", "Sin asignar"))
            for col, it in enumerate((item_e, item_t, item_f, item_p, item_a)):
                self.tabla_avisos_maquina.setItem(r, col, it)
            if linea_contrata: self.tabla_avisos_maquina.resizeRowToContents(r)

    def _aviso_maquina_seleccionado(self):
        fila = self.tabla_avisos_maquina.currentRow()
        item = self.tabla_avisos_maquina.item(fila, 1) if fila >= 0 else None
        return item.data(Qt.ItemDataRole.UserRole) if item else None

    def _aviso_maquina_nuevo(self):
        id_maquina, _nombre = self._maquina_seleccionada()
        if id_maquina is None or not usuarios.es_admin(): return
        self.nuevo_aviso_de_maquina(id_maquina)        # refresca esta pestaña y la de Avisos al guardar

    def _aviso_maquina_editar(self):
        id_aviso = self._aviso_maquina_seleccionado()
        if id_aviso is None or not usuarios.es_admin(): return
        self.editar_aviso_id(id_aviso)

    def _aviso_maquina_ir(self):
        self.tabs.setCurrentWidget(self.tab_avisos)

    # ------------------------------------------------------- repuestos

    def _crear_panel_repuestos(self):
        panel = QWidget(); v = QVBoxLayout(panel); v.setContentsMargins(0, 4, 0, 0)
        cab = QHBoxLayout()
        self.lbl_repuestos_maquina = QLabel(tt("lbl_repuestos", "🔩 Repuestos"))
        cab.addWidget(self.lbl_repuestos_maquina); cab.addStretch()
        self.btn_repuesto_anadir = QPushButton(tt("btn_anadir_repuesto", "➕ Añadir repuesto")); self.btn_repuesto_anadir.clicked.connect(self._repuesto_anadir)
        self.btn_repuesto_editar = QPushButton(tt("btn_editar_repuesto", "✏️ Cantidad")); self.btn_repuesto_editar.clicked.connect(self._repuesto_editar)
        self.btn_repuesto_quitar = QPushButton(tt("btn_quitar_repuesto", "🗑️ Quitar")); self.btn_repuesto_quitar.clicked.connect(self._repuesto_quitar)
        self.btn_repuesto_exportar = QPushButton(tt("btn_exportar_stock", "📄 Exportar")); self.btn_repuesto_exportar.clicked.connect(self._repuestos_exportar)
        for b in (self.btn_repuesto_anadir, self.btn_repuesto_editar, self.btn_repuesto_quitar, self.btn_repuesto_exportar):
            cab.addWidget(b)
        self._botones_edicion_repuestos = (self.btn_repuesto_anadir, self.btn_repuesto_editar, self.btn_repuesto_quitar)
        v.addLayout(cab)
        self.tabla_repuestos = QTableWidget(0, 6)
        self.tabla_repuestos.setHorizontalHeaderLabels([
            tt("hdr_codigo", "CÓDIGO"), tt("hdr_material", "MATERIAL"), tt("hdr_cantidad_montada", "LLEVA"),
            tt("hdr_stock", "STOCK"), tt("hdr_ubicacion", "UBICACIÓN"), tt("hdr_notas", "NOTAS")])
        cab_t = self.tabla_repuestos.horizontalHeader()
        cab_t.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        cab_t.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        cab_t.setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        self.tabla_repuestos.verticalHeader().setVisible(False)
        self.tabla_repuestos.setSortingEnabled(True)
        self.tabla_repuestos.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.tabla_repuestos.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.tabla_repuestos.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.tabla_repuestos.setAlternatingRowColors(True)
        self.tabla_repuestos.setToolTip(tt("tt_repuestos", "Doble clic: ver el artículo en Stock de almacén"))
        self.tabla_repuestos.itemDoubleClicked.connect(self._repuesto_ir_a_stock)
        v.addWidget(self.tabla_repuestos)
        return panel

    def _maquina_seleccionada(self):
        """(id, nombre) de la máquina seleccionada en el árbol, o (None, None)."""
        item = self.arbol_maquinas.currentItem() if hasattr(self, "arbol_maquinas") else None
        datos = item.data(0, Qt.ItemDataRole.UserRole) if item else None
        if not datos or datos.get("tipo") != "maquina":
            return None, None
        return datos["id"], item.text(0)

    def refrescar_repuestos_maquina(self):
        if not hasattr(self, "tabla_repuestos"): return
        id_maquina, nombre = self._maquina_seleccionada()
        self.lbl_repuestos_maquina.setText(
            tt("lbl_repuestos_de", "🔩 Repuestos de {maquina}").format(maquina=nombre) if id_maquina
            else tt("lbl_repuestos_sin_maquina", "🔩 Repuestos (selecciona una máquina)"))
        for b in (self.btn_repuesto_anadir, self.btn_repuesto_editar, self.btn_repuesto_quitar, self.btn_repuesto_exportar):
            b.setEnabled(id_maquina is not None)
        for b in (*self._botones_edicion_repuestos, self.btn_repuesto_exportar):
            b.setVisible(usuarios.es_admin())
        self._repuestos_actuales = ficha_maquinas.repuestos(id_maquina) if id_maquina else []   # lo mismo que la web
        self.tabla_repuestos.setSortingEnabled(False)
        self.tabla_repuestos.setRowCount(len(self._repuestos_actuales))
        for fila, r in enumerate(self._repuestos_actuales):
            unidad = f" {r['unidad']}" if r.get("unidad") else ""
            valores = [r.get("codigo") or "", r["nombre"], f"{r['cantidad']:g}{unidad}", f"{r['stock_actual']:g}{unidad}",
                       r["ubicacion"], r.get("notas") or ""]
            for col, val in enumerate(valores):
                item = _ItemTablaOrdenable(val)
                if col == 0: item.setData(Qt.ItemDataRole.UserRole, r["material_id"])
                if col in (2, 3):
                    item.setData(Qt.ItemDataRole.UserRole + 1, r["cantidad"] if col == 2 else r["stock_actual"])
                    item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                if col == 3:
                    color = self._color_stock(r["stock_actual"], r["stock_minimo"])
                    if color is not None: item.setForeground(QBrush(color))
                self.tabla_repuestos.setItem(fila, col, item)
        self.tabla_repuestos.setSortingEnabled(True)

    def _repuesto_seleccionado(self):
        fila = self.tabla_repuestos.currentRow()
        if fila < 0: return None
        material_id = self.tabla_repuestos.item(fila, 0).data(Qt.ItemDataRole.UserRole)
        return next((r for r in self._repuestos_actuales if r["material_id"] == material_id), None)

    def _repuesto_anadir(self):
        if not usuarios.es_admin(): return
        id_maquina, nombre = self._maquina_seleccionada()
        if id_maquina is None: return
        if not almacen.listar_materiales():
            QMessageBox.information(self, t("aviso"), tt("msg_almacen_vacio_repuestos", "Todavía no hay artículos en el almacén. Dalos de alta en la pestaña Stock de almacén.")); return
        from ...nucleo import almacenes   # los artículos de los almacenes que se ven desde la sede de la máquina
        dlg = DialogoRepuestoMaquina(self, nombre, ya_vinculados={r["material_id"] for r in self._repuestos_actuales},
                                     almacen_ids=almacenes.ids_de_sede(sedes.sede_de_maquina(id_maquina))
                                     if sedes.hay_varias() else None)
        if dlg.exec():
            self._guardar_repuesto(id_maquina, dlg.get_data(), nuevo=True)

    def _guardar_repuesto(self, id_maquina, datos, nuevo):
        """Lo hace el núcleo, igual que MantPro Web."""
        try:
            ficha_maquinas.guardar_repuesto(usuarios.SESION_ACTUAL, id_maquina, *datos, nuevo=nuevo)
        except ValueError as e:
            print(f"No se ha podido guardar el repuesto: {e}")
        self.refrescar_repuestos_maquina()

    def _repuesto_editar(self):
        if not usuarios.es_admin(): return
        id_maquina, nombre = self._maquina_seleccionada()
        r = self._repuesto_seleccionado()
        if id_maquina is None or r is None:
            QMessageBox.information(self, t("aviso"), tt("msg_selecciona_repuesto", "Selecciona primero un repuesto de la lista.")); return
        dlg = DialogoRepuestoMaquina(self, nombre, repuesto=r)
        if dlg.exec():
            self._guardar_repuesto(id_maquina, dlg.get_data(), nuevo=False)

    def _repuesto_quitar(self):
        if not usuarios.es_admin(): return
        id_maquina, nombre = self._maquina_seleccionada()
        r = self._repuesto_seleccionado()
        if id_maquina is None or r is None:
            QMessageBox.information(self, t("aviso"), tt("msg_selecciona_repuesto", "Selecciona primero un repuesto de la lista.")); return
        if QMessageBox.question(self, t("aviso"), tt("msg_confirmar_quitar_repuesto", "¿Quitar «{articulo}» de los repuestos de {maquina}?\nEl artículo sigue en el almacén.").format(
                articulo=r["nombre"], maquina=nombre)) == QMessageBox.StandardButton.Yes:
            try:
                ficha_maquinas.quitar_repuesto(usuarios.SESION_ACTUAL, id_maquina, r["material_id"])
            except ValueError as e:
                print(f"No se ha podido quitar el repuesto: {e}")
            self.refrescar_repuestos_maquina()

    def _repuesto_ir_a_stock(self, *args):
        r = self._repuesto_seleccionado()
        if r is None: return
        self.tabs.setCurrentWidget(self.tab_stock)
        self._ir_a_material_stock(r["material_id"])

    def _repuestos_exportar(self):
        if not solo_admin(self): return
        id_maquina, nombre = self._maquina_seleccionada()
        if id_maquina is None: return
        if not self._repuestos_actuales:
            QMessageBox.information(self, t("aviso"), tt("msg_sin_repuestos", "Esta máquina no tiene repuestos asignados.")); return
        menu = QMenu(self)
        a_pdf = menu.addAction("📄 PDF"); menu.addAction("📊 Excel")  # i18n: fijo (nombres de formato)
        elegida = menu.exec(self.btn_repuesto_exportar.mapToGlobal(self.btn_repuesto_exportar.rect().bottomLeft()))
        if elegida is None: return
        formato = "pdf" if elegida is a_pdf else "xlsx"
        if formato == "xlsx":
            try: import xlsxwriter  # noqa: F401
            except ImportError: QMessageBox.warning(self, t("title_falta_libreria"), t("msg_instalar_xlsxwriter")); return
        # El informe lo hace el núcleo (nucleo/informe_repuestos.py), igual que MantPro Web
        titulo = informe_repuestos.titulo(id_maquina)
        archivo = self.guardar_archivo_dialogo(titulo, informe_repuestos.nombre_fichero(id_maquina, formato),
                                               "PDF (*.pdf)" if formato == "pdf" else "Excel (*.xlsx)")
        if not archivo: return
        if not archivo.lower().endswith("." + formato): archivo += "." + formato
        try:
            informe_repuestos.generar(archivo, id_maquina, formato)
            QMessageBox.information(self, t("title_exportado"), tt("msg_repuestos_exportados", "Repuestos exportados en:\n{ruta}").format(ruta=archivo))
        except Exception as e:
            QMessageBox.critical(self, t("title_error"), str(e))

    # ------------------------------------------------------- documentación (manuales, planos, esquemas)

    def _crear_panel_documentos(self):
        panel = ZonaSoltarFicheros(); v = QVBoxLayout(panel); v.setContentsMargins(0, 4, 0, 0)
        panel.ficheros_soltados.connect(self._documentos_anadir_rutas)
        self.panel_documentos = panel
        cab = QHBoxLayout()
        self.lbl_documentos_maquina = QLabel(tt("doc_lbl_sin_maquina", "📄 Documentación (selecciona una máquina)"))
        cab.addWidget(self.lbl_documentos_maquina); cab.addStretch()
        self.btn_doc_anadir = QPushButton(tt("doc_btn_anadir", "➕ Añadir")); self.btn_doc_anadir.clicked.connect(self._documento_anadir)
        self.btn_doc_abrir = QPushButton(tt("doc_btn_abrir", "📂 Abrir")); self.btn_doc_abrir.clicked.connect(self._documento_abrir)
        self.btn_doc_titulo = QPushButton(tt("doc_btn_titulo", "✏️ Cambiar título")); self.btn_doc_titulo.clicked.connect(self._documento_cambiar_titulo)
        self.btn_doc_copia = QPushButton(tt("doc_btn_copia", "💾 Guardar copia…")); self.btn_doc_copia.clicked.connect(self._documento_guardar_copia)
        self.btn_doc_quitar = QPushButton(tt("doc_btn_quitar", "🗑️ Quitar")); self.btn_doc_quitar.clicked.connect(self._documento_quitar)
        for b in (self.btn_doc_anadir, self.btn_doc_abrir, self.btn_doc_titulo, self.btn_doc_copia, self.btn_doc_quitar):
            cab.addWidget(b)
        v.addLayout(cab)
        self.tabla_documentos = QTableWidget(0, 4)
        self.tabla_documentos.setHorizontalHeaderLabels([
            tt("doc_hdr_titulo", "TÍTULO"), tt("doc_hdr_tipo", "TIPO"), tt("doc_hdr_tamano", "TAMAÑO"), tt("doc_hdr_fecha", "FECHA")])
        cab_t = self.tabla_documentos.horizontalHeader()
        cab_t.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        cab_t.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.tabla_documentos.verticalHeader().setVisible(False)
        self.tabla_documentos.setSortingEnabled(True)
        self.tabla_documentos.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        # Varias filas a la vez (Ctrl/Mayús) para quitar varios documentos de golpe
        self.tabla_documentos.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.tabla_documentos.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.tabla_documentos.setAlternatingRowColors(True)
        self.tabla_documentos.setToolTip(tt("doc_tt_tabla", "Doble clic: abrir el documento. Arrastra aquí PDF o imágenes para añadirlos."))
        self.tabla_documentos.itemDoubleClicked.connect(lambda *_: self._documento_abrir())
        self.tabla_documentos.itemSelectionChanged.connect(self._documentos_botones)
        v.addWidget(self.tabla_documentos)
        self._documentos_actuales = []
        return panel

    def _documentos_botones(self):
        """Qué botones valen ahora: añadir, cambiar título y quitar solo para administradores; abrir y guardar copia
        con un documento seleccionado."""
        admin = usuarios.es_admin()
        hay_maquina = self._maquina_seleccionada()[0] is not None
        n_docs = len(self._documentos_seleccionados())
        self.panel_documentos.acepta = admin and hay_maquina
        for b, visible in ((self.btn_doc_anadir, admin), (self.btn_doc_titulo, admin), (self.btn_doc_quitar, admin)):
            b.setVisible(visible)
        self.btn_doc_anadir.setEnabled(hay_maquina)
        for b in (self.btn_doc_abrir, self.btn_doc_copia, self.btn_doc_titulo):
            b.setEnabled(n_docs == 1)                   # estos trabajan con un solo documento
        self.btn_doc_quitar.setEnabled(n_docs >= 1)

    def refrescar_documentos_maquina(self):
        if not hasattr(self, "tabla_documentos"): return
        id_maquina, nombre = self._maquina_seleccionada()
        self.lbl_documentos_maquina.setText(
            tt("doc_lbl_de", "📄 Documentación de {maquina}").format(maquina=nombre) if id_maquina
            else tt("doc_lbl_sin_maquina", "📄 Documentación (selecciona una máquina)"))
        self._documentos_actuales = documentos.de_maquina(self.db, id_maquina) if id_maquina else []
        self.tabla_documentos.setSortingEnabled(False)
        self.tabla_documentos.setRowCount(len(self._documentos_actuales))
        for fila, d in enumerate(self._documentos_actuales):
            tipo = tt("doc_tipo_pdf", "PDF") if d["tipo"] == "pdf" else tt("doc_tipo_imagen", "Imagen")
            valores = [d["titulo"], tipo, documentos.tamano_legible(d["tamano"]), idiomas.formato_fecha_localizada(d["creado"][:10])]
            for col, val in enumerate(valores):
                item = _ItemTablaOrdenable(val)
                if col == 0: item.setData(Qt.ItemDataRole.UserRole, d["uuid"])
                if col == 2:
                    item.setData(Qt.ItemDataRole.UserRole + 1, d["tamano"])
                    item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                self.tabla_documentos.setItem(fila, col, item)
        self.tabla_documentos.setSortingEnabled(True)
        self._documentos_botones()

    def _documentos_seleccionados(self):
        """Los documentos de las filas seleccionadas, en el orden en que se ven."""
        por_uuid = {d["uuid"]: d for d in getattr(self, "_documentos_actuales", [])}
        elegidos = []
        for indice in sorted(self.tabla_documentos.selectionModel().selectedRows(), key=lambda i: i.row()):
            item = self.tabla_documentos.item(indice.row(), 0)
            d = por_uuid.get(item.data(Qt.ItemDataRole.UserRole)) if item is not None else None
            if d is not None:
                elegidos.append(d)
        return elegidos

    def _documento_seleccionado(self):
        """El documento elegido si hay exactamente uno (abrir, cambiar título y guardar copia)."""
        elegidos = self._documentos_seleccionados()
        return elegidos[0] if len(elegidos) == 1 else None

    def _documento_anadir(self):
        id_maquina, _ = self._maquina_seleccionada()
        if id_maquina is None: return
        extensiones = " ".join("*" + e for e in sorted(seguridad.EXTENSIONES_DOCUMENTO))
        dialogo = QFileDialog(self, tt("doc_dlg_anadir", "Añadir documentos"))
        dialogo.setFileMode(QFileDialog.FileMode.ExistingFiles)
        dialogo.setNameFilter(tt("doc_filtro", "Documentos ({extensiones})").format(extensiones=extensiones))
        dialogo.setOption(QFileDialog.Option.DontUseNativeDialog, True)
        if dialogo.exec():
            self._documentos_anadir_rutas(dialogo.selectedFiles())

    def _documentos_anadir_rutas(self, rutas):
        """Añade los ficheros a la máquina seleccionada (los elegidos o los arrastrados). Lo hace el núcleo, que es
        quien rechaza lo que no es de un administrador, no es PDF o imagen, pasa de 100 MB o no es lo que dice."""
        id_maquina, _ = self._maquina_seleccionada()
        if id_maquina is None or not usuarios.es_admin(): return
        fallos = []
        for ruta in rutas:
            try:
                documentos.anadir(self.db, self.almacen_documentos, usuarios.SESION_ACTUAL, id_maquina, ruta)
            except ValueError as e:
                fallos.append(f"{os.path.basename(ruta)}: {documentos.texto_error(str(e))}")
            except OSError as e:
                fallos.append(f"{os.path.basename(ruta)}: {e.strerror or e}")
        self.refrescar_documentos_maquina()
        if fallos:
            caja = QMessageBox(QMessageBox.Icon.Warning, t("aviso"),
                               tt("doc_msg_no_anadidos", "No se han podido añadir estos documentos:") + "\n\n" + "\n".join(fallos), parent=self)
            caja.setTextFormat(Qt.TextFormat.PlainText)      # los nombres de fichero no son HTML
            caja.exec()

    def _documento_abrir(self):
        d = self._documento_seleccionado()
        if d is None: return
        if not self.almacen_documentos.existe(d["fichero"]):
            QMessageBox.information(self, t("aviso"), tt("doc_msg_sin_fichero", "El fichero de este documento todavía no está en este equipo (se descarga al sincronizar con MantPro Cloud)."))
            return
        abrir_fichero_local(self.almacen_documentos.ruta(d["fichero"]))

    def _documento_cambiar_titulo(self):
        d = self._documento_seleccionado()
        if d is None: return
        titulo, ok = QInputDialog.getText(self, tt("doc_dlg_titulo", "Cambiar título"), tt("doc_lbl_titulo", "Título del documento:"), text=d["titulo"])
        if not ok: return
        try:
            documentos.cambiar_titulo(self.db, usuarios.SESION_ACTUAL, d["uuid"], titulo)
        except ValueError as e:
            QMessageBox.warning(self, t("aviso"), documentos.texto_error(str(e)))
        self.refrescar_documentos_maquina()

    def _documento_guardar_copia(self):
        d = self._documento_seleccionado()
        if d is None: return
        if not self.almacen_documentos.existe(d["fichero"]):
            QMessageBox.information(self, t("aviso"), tt("doc_msg_sin_fichero", "El fichero de este documento todavía no está en este equipo (se descarga al sincronizar con MantPro Cloud).")); return
        extension = os.path.splitext(d["fichero"])[1]
        nombre = d["titulo"] if d["titulo"].lower().endswith(extension) else d["titulo"] + extension
        nombre = "".join("_" if c in '/\\:*?"<>|' else c for c in nombre)
        destino = self.guardar_archivo_dialogo(tt("doc_btn_copia", "💾 Guardar copia…"), nombre, f"(*{extension})")
        if not destino: return
        try:
            cifrado_ficheros.escribir_desde(destino, self.almacen_documentos.ruta(d["fichero"]), None)   # la copia que se lleva el usuario va en claro
            caja = QMessageBox(QMessageBox.Icon.Information, t("aviso"), tt("doc_msg_copia_guardada", "Copia guardada en:\n{ruta}").format(ruta=destino), parent=self)
            caja.setTextFormat(Qt.TextFormat.PlainText)
            caja.exec()
        except OSError as e:
            QMessageBox.critical(self, t("title_error"), str(e))

    def _documento_quitar(self):
        elegidos = self._documentos_seleccionados()
        _, maquina = self._maquina_seleccionada()
        if not elegidos: return
        if len(elegidos) == 1:
            pregunta = tt("doc_msg_confirmar_quitar", "¿Quitar «{titulo}» de la documentación de {maquina}?").format(
                titulo=elegidos[0]["titulo"], maquina=maquina)
        else:
            pregunta = tt("doc_msg_confirmar_quitar_varios", "¿Quitar {n} documentos de la documentación de {maquina}?\n\n{lista}").format(
                n=len(elegidos), maquina=maquina, lista="\n".join(f"• {d['titulo']}" for d in elegidos[:15])
                + ("\n…" if len(elegidos) > 15 else ""))
        caja = QMessageBox(QMessageBox.Icon.Question, t("aviso"), pregunta,
                           QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, self)
        caja.setTextFormat(Qt.TextFormat.PlainText)          # el título lo escribe el usuario: nada de HTML
        if caja.exec() != QMessageBox.StandardButton.Yes:
            return
        errores = []
        for d in elegidos:                                   # uno a uno: un fallo no impide quitar los demás
            try:
                documentos.quitar(self.db, self.almacen_documentos, usuarios.SESION_ACTUAL, d["uuid"])
            except ValueError as e:
                errores.append(f"{d['titulo']}: {documentos.texto_error(str(e))}")
            except OSError as e:                             # p. ej. el fichero no se deja borrar: seguir con los demás
                errores.append(f"{d['titulo']}: {e.strerror or e}")
        if errores:
            caja = QMessageBox(QMessageBox.Icon.Warning, t("aviso"), "\n".join(errores), QMessageBox.StandardButton.Ok, self)
            caja.setTextFormat(Qt.TextFormat.PlainText)
            caja.exec()
        self.refrescar_documentos_maquina()

    def _maquina_mostrar_foto_seleccionada(self, *args):
        item = self.arbol_maquinas.currentItem()
        datos = item.data(0, Qt.ItemDataRole.UserRole) if item else None
        ruta = None
        if datos and datos.get("tipo") == "maquina":
            maquina = maquinas.obtener_maquina(datos["id"])
            if maquina and maquina.get("foto"):
                ruta = os.path.join(self.carpeta_fotos, maquina["foto"])
        if ruta and os.path.exists(ruta):
            pix = pixmap_de(ruta)
            if not pix.isNull():
                self.lbl_foto_maquina.setPixmap(pix.scaled(self.lbl_foto_maquina.size(), Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
                self.lbl_foto_maquina.setStyleSheet("border: 2px solid #3daee9; background-color: #000;")
            else:
                self.lbl_foto_maquina.setPixmap(QPixmap()); self.lbl_foto_maquina.setText(tt("lbl_sin_foto", "Sin foto"))
                self.lbl_foto_maquina.setStyleSheet(_estilo_zona_arrastre())
        else:
            self.lbl_foto_maquina.setPixmap(QPixmap()); self.lbl_foto_maquina.setText(tt("lbl_sin_foto", "Sin foto"))
            self.lbl_foto_maquina.setStyleSheet(_estilo_zona_arrastre())
        self._actualizar_indicadores_maquina(datos["id"] if datos and datos.get("tipo") == "maquina" else None)
        self._actualizar_ficha_panel(datos["id"] if datos and datos.get("tipo") == "maquina" else None)
        self.refrescar_repuestos_maquina()
        self.refrescar_documentos_maquina()
        self.refrescar_avisos_maquina()

    def _maquina_ver_foto_grande(self, event):
        """Abre en grande la foto de la máquina seleccionada en el árbol,
        igual que al pulsar una foto de un trabajo."""
        item = self.arbol_maquinas.currentItem()
        datos = item.data(0, Qt.ItemDataRole.UserRole) if item else None
        if not datos or datos.get("tipo") != "maquina": return
        maquina = maquinas.obtener_maquina(datos["id"])
        if not maquina or not maquina.get("foto"): return
        ruta = os.path.join(self.carpeta_fotos, maquina["foto"])
        if os.path.exists(ruta): VisorFoto(ruta, self).exec()

    def _actualizar_ficha_panel(self, id_maquina):
        """Debajo de la foto: la ficha técnica y el último valor de cada contador (lo mismo que la web)."""
        lineas = []
        if id_maquina is not None:
            datos = ficha_maquinas.bajo_foto(id_maquina)
            if datos["ficha"]:
                lineas.append(f"<b><u>{escape(t('ficha_titulo'))}</u></b>")
                lineas += [f"<b>{escape(f['nombre'])}:</b> {escape(f['valor'])}" for f in datos["ficha"]]
            lineas += [f"<b>{escape(c['nombre'])}:</b> {escape(c['texto'])}" for c in datos["contadores"]]
        self.bloque_ficha_maquina.poner("<br>".join(lineas))

    def _actualizar_indicadores_maquina(self, id_maquina):
        """Muestra MTBF/MTTR de la máquina seleccionada (y sus submáquinas); lo calcula el núcleo, igual que la web."""
        if not hasattr(self, 'lbl_indicadores_maquina'):
            return
        if id_maquina is None:
            self.lbl_indicadores_maquina.setText("")
            return
        titulo, lineas, nota = ficha_maquinas.indicadores(id_maquina)
        self.lbl_indicadores_maquina.setText("<br>".join([f"<b>{titulo}</b>"] + lineas + ([f"<i>{nota}</i>"] if nota else [])))

    def refrescar_arbol_maquinas(self):
        if hasattr(self, "btn_costes_maquina"):
            self.btn_costes_maquina.setVisible(usuarios.es_admin())   # los costes: solo administradores
            self.btn_clases_maquina.setVisible(usuarios.es_admin())
        for b in getattr(self, "_botones_edicion_maquinas", ()) + getattr(self, "_botones_edicion_repuestos", ()):   # un técnico solo consulta
            b.setVisible(usuarios.es_admin())
        item_actual = self.arbol_maquinas.currentItem()
        id_seleccionado = item_actual.data(0, Qt.ItemDataRole.UserRole)["id"] if item_actual else None
        self.arbol_maquinas.setSortingEnabled(False)
        self.arbol_maquinas.clear()
        # Solo las máquinas de la sede elegida (las submáquinas van con su raíz); lo decide el núcleo, igual que la web
        for m in ficha_maquinas.raiz(self.sede_filtro(), self.combo_clase_maquinas.currentData()):
            item = self._crear_nodo_maquina(m)
            self.arbol_maquinas.addTopLevelItem(item)
            if id_seleccionado == m["id"]:
                self.arbol_maquinas.setCurrentItem(item)
        self.arbol_maquinas.setSortingEnabled(True)

        self._refrescar_combo_anio_grafico()
        self._refrescar_combo_zona_grafico()
        self._actualizar_grafico_trabajos()

    def _colores_arbol_maquinas(self):
        """Colores para diferenciar máquinas, años y zonas en el árbol, acordes al tema activo."""
        oscuro = QSettings("MyCompany", "MantenimientoApp").value("tema", "oscuro") == "oscuro"
        col_maquina = QColor("#5fa8e8") if oscuro else QColor("#0d3862")
        col_anio = QColor("#e0b34d") if oscuro else QColor("#8a6210")
        col_zona = QColor("#c98be0") if oscuro else QColor("#6a2d8a")
        return col_maquina, col_anio, col_zona

    def _crear_nodo_maquina(self, maquina):
        """[maquina]: un nodo de ficha_maquinas (id, nombre, trabajos, zona)."""
        total = maquina["trabajos"]
        item = _ItemArbolOrdenable([maquina["nombre"], str(total), "", maquina["zona"], maquina["clase_txt"]])
        item.setData(1, Qt.ItemDataRole.UserRole + 1, total)
        item.setData(0, Qt.ItemDataRole.UserRole, {"tipo": "maquina", "id": maquina["id"], "cargado": False})
        col_maquina, _, col_zona = self._colores_arbol_maquinas()
        item.setForeground(0, col_maquina)
        item.setForeground(3, col_zona)
        if maquina["clase"]:
            item.setForeground(4, QColor(criticidad.COLORES[maquina["clase"]]))
        item.addChild(_ItemArbolOrdenable([""]))  # hijo ficticio para mostrar la flecha de expandir
        return item

    def _maquina_item_expandido(self, item):
        datos = item.data(0, Qt.ItemDataRole.UserRole)
        if not datos or datos.get("cargado"):
            return
        item.takeChildren()
        tipo = datos["tipo"]
        if tipo == "maquina":
            colgado = ficha_maquinas.hijos(datos["id"])
            for sub in colgado["submaquinas"]:
                item.addChild(self._crear_nodo_maquina(sub))
            _, col_anio, _ = self._colores_arbol_maquinas()
            for anio, cnt in colgado["anios"]:
                nodo = _ItemArbolOrdenable([anio, str(cnt), ""])
                nodo.setData(1, Qt.ItemDataRole.UserRole + 1, cnt)
                nodo.setData(0, Qt.ItemDataRole.UserRole, {"tipo": "anio", "id": datos["id"], "anio": anio, "cargado": False})
                nodo.setForeground(0, col_anio)
                nodo.addChild(_ItemArbolOrdenable([""]))
                item.addChild(nodo)
        elif tipo == "anio":
            for trabajo in ficha_maquinas.trabajos_anio(datos["id"], datos["anio"]):
                resumen = trabajo["resumen"]
                fecha_fmt = self._formatear_fecha_corta(trabajo["fecha"])
                nodo = _ItemArbolOrdenable([resumen, "", fecha_fmt])
                nodo.setData(2, Qt.ItemDataRole.UserRole + 1, trabajo["fecha"])
                nodo.setData(0, Qt.ItemDataRole.UserRole, {"tipo": "trabajo", "id": trabajo["id"], "cargado": True})
                item.addChild(nodo)
        datos["cargado"] = True
        item.setData(0, Qt.ItemDataRole.UserRole, datos)

    def _refrescar_combo_anio_grafico(self):
        """Rellena el desplegable de años del gráfico, conservando la selección actual si sigue existiendo."""
        anio_actual = self.combo_anio_grafico.currentData()
        self.combo_anio_grafico.blockSignals(True)
        self.combo_anio_grafico.clear()
        self.combo_anio_grafico.addItem(tt("opcion_todos_los_anios", "TODOS"), None)
        for anio in maquinas.anios_disponibles():
            self.combo_anio_grafico.addItem(anio, anio)
        indice = self.combo_anio_grafico.findData(anio_actual)
        self.combo_anio_grafico.setCurrentIndex(indice if indice >= 0 else 0)
        self.combo_anio_grafico.blockSignals(False)

    def _refrescar_combo_zona_grafico(self):
        """Rellena el desplegable de zonas del gráfico, conservando la selección actual si sigue existiendo."""
        zona_actual = self.combo_zona_grafico.currentData()
        self.combo_zona_grafico.blockSignals(True)
        self.combo_zona_grafico.clear()
        self.combo_zona_grafico.addItem(tt("opcion_todas_las_zonas", "TODAS"), None)
        for z in maquinas.zonas_disponibles(self.sede_filtro()):
            self.combo_zona_grafico.addItem(z["nombre"], z["id"])
        indice = self.combo_zona_grafico.findData(zona_actual)
        self.combo_zona_grafico.setCurrentIndex(indice if indice >= 0 else 0)
        self.combo_zona_grafico.blockSignals(False)

    def _actualizar_grafico_trabajos(self):
        """Recalcula el gráfico circular de trabajos por máquina según el año y la zona elegidos
        en los desplegables, sumando en cada máquina de nivel superior los trabajos de sus submáquinas."""
        anio = self.combo_anio_grafico.currentData()
        zona_id = self.combo_zona_grafico.currentData()
        datos_grafico = ficha_maquinas.grafico(self.sede_filtro(), anio, zona_id)
        self.grafico_trabajos_maquina.establecer_datos(datos_grafico)

    def _formatear_fecha_corta(self, fecha_iso):
        return idiomas.formato_fecha_localizada(fecha_iso)

    def _maquinas_expandir_todo(self):
        """Expande todas las máquinas, años y trabajos, cargando bajo demanda
        (vía _maquina_item_expandido) los niveles que aún no se hayan abierto."""
        def expandir_recursivo(item):
            self.arbol_maquinas.expandItem(item)
            for i in range(item.childCount()):
                expandir_recursivo(item.child(i))
        for i in range(self.arbol_maquinas.topLevelItemCount()):
            expandir_recursivo(self.arbol_maquinas.topLevelItem(i))

    def _maquina_item_doble_click(self, item, columna):
        datos = item.data(0, Qt.ItemDataRole.UserRole)
        if datos and datos.get("tipo") == "trabajo":
            if self._puede_modificar(datos["id"]):
                self.proc_edit(datos["id"])
            else:
                self._ver_trabajo_solo_lectura(datos["id"])
        elif datos and datos.get("tipo") == "maquina":
            self._maquina_editar()

    def _ver_trabajo_solo_lectura(self, tarea_id):
        """El trabajo de otro (un técnico solo edita los suyos) abierto desde la ficha de la máquina: solo se lee."""
        d = historial.trabajo(self.db, usuarios.SESION_ACTUAL, tarea_id)
        if not d:
            return
        etiquetas = historial.etiquetas_visibles(d["tags"], t)
        QMessageBox.information(self, t("tab_historial"),
                                f"{d['fecha']}  ·  {d['autor']}\n\n{d['texto']}" + (f"\n\n{etiquetas}" if etiquetas else ""))

    def _guardar_foto_maquina(self, ruta_origen, anterior=None):
        """El nombre con el que queda la foto elegida; si no vale, avisa y se queda [anterior]."""
        if not ruta_origen: return None
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        nuevo = f"maquina_{ts}{os.path.splitext(ruta_origen)[1]}"
        destino = os.path.join(self.carpeta_fotos, nuevo)
        try:
            return importar_elegida(ruta_origen, destino)
        except FotoNoValida:
            QMessageBox.warning(self, t("title_error"), t("msg_no_imagen_valida"))
            return anterior
        except Exception:
            return None

    def _resolver_foto_maquina(self, datos, anterior=None):
        if not datos["ruta_foto_seleccionada"]:
            return None
        if os.path.dirname(os.path.abspath(datos["ruta_foto_seleccionada"])) == os.path.abspath(self.carpeta_fotos):
            return os.path.basename(datos["ruta_foto_seleccionada"])
        return self._guardar_foto_maquina(datos["ruta_foto_seleccionada"], anterior)

    def _maquina_nueva(self):
        if not usuarios.es_admin(): return
        dlg = DialogoEditarMaquina(self, sede_sugerida=self.sede_para_nuevo())
        if dlg.exec():
            datos = dlg.get_data()
            self._crear_maquina(datos)

    def _crear_maquina(self, datos):
        """Lo hace el núcleo, igual que MantPro Web (el diálogo ya ha preguntado por los nombres parecidos)."""
        foto = self._resolver_foto_maquina(datos)
        try:
            nueva = ficha_maquinas.crear(usuarios.SESION_ACTUAL, datos["nombre"], datos["padre_id"], datos["notas"], foto,
                                         datos["zona_id"], sede_id=datos["sede_id"], confirmar_parecido=True)
            criticidad.fijar(usuarios.SESION_ACTUAL, {nueva: datos.get("clase")})
            if datos.get("ficha"):
                self._guardar_ficha_maquina(nueva, datos["ficha"])
        except ValueError as e:
            print(f"No se ha podido crear la máquina: {e}")
        self.refrescar_arbol_maquinas()

    def _guardar_ficha_maquina(self, id_maquina, filas):
        """La ficha se guarda aparte de la máquina: si falla, se dice (la máquina ya está guardada)."""
        try:
            ficha_maquinas.guardar_ficha_tecnica(usuarios.SESION_ACTUAL, id_maquina, filas)
        except Exception as e:
            print(f"No se ha podido guardar la ficha técnica: {e}")
            QMessageBox.warning(self, t("title_error"), t("msg_ficha_no_guardada"))

    def _maquina_nueva_sub(self):
        if not usuarios.es_admin(): return
        item = self.arbol_maquinas.currentItem()
        datos_item = item.data(0, Qt.ItemDataRole.UserRole) if item else None
        if not datos_item or datos_item.get("tipo") != "maquina":
            QMessageBox.information(self, t("aviso"), tt("msg_selecciona_maquina_padre", "Selecciona primero la máquina superior."))
            return
        dlg = DialogoEditarMaquina(self, padre_sugerido=datos_item["id"])
        if dlg.exec():
            self._crear_maquina(dlg.get_data())

    def _maquina_editar(self):
        if not usuarios.es_admin(): return
        item = self.arbol_maquinas.currentItem()
        datos_item = item.data(0, Qt.ItemDataRole.UserRole) if item else None
        if not datos_item or datos_item.get("tipo") != "maquina":
            QMessageBox.information(self, t("aviso"), tt("msg_selecciona_maquina", "Selecciona primero una máquina."))
            return
        maquina = maquinas.obtener_maquina(datos_item["id"])
        excluir = set(maquinas.descendientes_ids(datos_item["id"]))
        dlg = DialogoEditarMaquina(self, maquina=maquina, excluir_ids=excluir)
        if dlg.exec():
            datos = dlg.get_data()
            foto = self._resolver_foto_maquina(datos, maquina.get("foto"))
            # Lo hace el núcleo, igual que MantPro Web; una máquina raíz puede cambiar de sede (con sus submáquinas
            # y sus trabajos)
            try:
                ficha_maquinas.editar(usuarios.SESION_ACTUAL, datos_item["id"], datos["nombre"], datos["padre_id"],
                                      datos["notas"], foto, datos["zona_id"], sede_id=datos["sede_id"], confirmar_parecido=True)
                if "clase" in datos:
                    criticidad.fijar(usuarios.SESION_ACTUAL, {datos_item["id"]: datos["clase"]})
                if "ficha" in datos:
                    self._guardar_ficha_maquina(datos_item["id"], datos["ficha"])
            except ValueError as e:
                print(f"No se ha podido guardar la máquina: {e}")
            self.refrescar_arbol_maquinas()
            self._maquina_mostrar_foto_seleccionada()
            if hasattr(self, "table_avisos"): self.refresh_avisos()      # la ruta o la sede de la máquina salen en los avisos

    def _maquina_contadores(self):
        id_maquina, nombre = self._maquina_seleccionada()
        if id_maquina is None:
            QMessageBox.information(self, tt("btn_contadores", "📟 Contadores"),
                                    tt("msg_elige_maquina", "Selecciona primero una máquina en la lista."))
            return
        from ..dialogos.contadores import DialogoContadores
        dlg = DialogoContadores(self, id_maquina, nombre)
        dlg.exec()
        if dlg.cambiado:
            self.refresh_avisos(); self.refresh_dashboard()
            self._actualizar_ficha_panel(id_maquina)

    def _maquina_lecturas(self):
        id_maquina, nombre = self._maquina_seleccionada()
        if id_maquina is None:
            QMessageBox.information(self, tt("btn_lecturas_checklist", "📈 Lecturas"),
                                    tt("msg_elige_maquina", "Selecciona primero una máquina en la lista."))
            return
        from ..dialogos.lecturas import DialogoLecturasChecklist
        DialogoLecturasChecklist(self, id_maquina, nombre).exec()

    def _maquinas_clases(self):
        """«🔠 Clasificación ABC» (solo administradores)."""
        if not usuarios.es_admin():
            return
        from ..dialogos.criticidad import DialogoClases
        if DialogoClases(self, self.sede_filtro()).exec():
            self.refrescar_arbol_maquinas()

    def _maquinas_coste_repuestos(self):
        if not usuarios.es_admin(): return
        from ..dialogos.costes import DialogoCosteRepuestos
        id_maquina, _nombre = self._maquina_seleccionada()
        DialogoCosteRepuestos(self, self.db, id_maquina).exec()

    def _maquinas_etiquetas_qr(self):
        """PDF con etiquetas QR (70 × 37 mm, 24 por folio A4) de la máquina
        seleccionada, de ella y sus submáquinas, o de todas."""
        item = self.arbol_maquinas.currentItem()
        datos_item = item.data(0, Qt.ItemDataRole.UserRole) if item else None
        seleccionada = datos_item["id"] if datos_item and datos_item.get("tipo") == "maquina" else None
        msg = QMessageBox(self)
        msg.setWindowTitle(tt("title_etiquetas_qr", "Etiquetas QR"))
        msg.setText(tt("msg_etiquetas_qr", "¿De qué máquinas quieres las etiquetas?\n\nSe generan en un PDF de folios A4 con 24 etiquetas de 70 × 37 mm (hojas adhesivas tipo Apli 1274 / Avery 3474, o folio normal para recortar)."))
        b_una = b_rama = None
        if seleccionada is not None:
            b_una = msg.addButton(tt("btn_qr_seleccionada", "Solo la seleccionada"), QMessageBox.ButtonRole.AcceptRole)
            b_rama = msg.addButton(tt("btn_qr_con_submaquinas", "La seleccionada y sus submáquinas"), QMessageBox.ButtonRole.AcceptRole)
        b_todas = msg.addButton(tt("btn_qr_todas", "Todas las máquinas"), QMessageBox.ButtonRole.AcceptRole)
        msg.addButton(t("btn_cancelar"), QMessageBox.ButtonRole.RejectRole)
        msg.exec()
        pulsado = msg.clickedButton()
        if pulsado is b_una and b_una is not None:
            modo = "una"
        elif pulsado is b_rama and b_rama is not None:
            modo = "rama"
        elif pulsado is b_todas:
            modo = "todas"
        else:
            return
        try:   # de qué máquinas: lo decide el núcleo, igual que MantPro Web (las de las sedes que ve el usuario)
            ids = ficha_maquinas.ids_etiquetas(usuarios.SESION_ACTUAL, modo, seleccionada)
        except ValueError:
            return
        if not ids:
            return
        nombre = tt("nombre_pdf_etiquetas", "etiquetas_qr_maquinas") + ".pdf"
        ruta = self.guardar_archivo_dialogo(tt("title_etiquetas_qr", "Etiquetas QR"), nombre, "PDF (*.pdf)")
        if not ruta:
            return
        if not ruta.lower().endswith(".pdf"):
            ruta += ".pdf"
        try:
            n = etiquetas.generar_pdf(ruta, ids)
        except Exception as e:
            QMessageBox.critical(self, t("title_error"), str(e))
            return
        abrir_url_externa("file://" + os.path.abspath(ruta))
        QMessageBox.information(self, tt("title_etiquetas_qr", "Etiquetas QR"),
                                tt("msg_etiquetas_generadas", "{n} etiquetas guardadas en:\n{ruta}").format(n=n, ruta=ruta))

    def _maquina_eliminar(self):
        if not usuarios.es_admin(): return
        item = self.arbol_maquinas.currentItem()
        datos_item = item.data(0, Qt.ItemDataRole.UserRole) if item else None
        if not datos_item or datos_item.get("tipo") != "maquina":
            QMessageBox.information(self, t("aviso"), tt("msg_selecciona_maquina", "Selecciona primero una máquina."))
            return
        if QMessageBox.question(self, t("aviso"),
                tt("msg_confirmar_eliminar_maquina", "¿Eliminar esta máquina y sus submáquinas?\nLos trabajos ya registrados no se borrarán, quedarán sin máquina asignada.")
                ) == QMessageBox.StandardButton.Yes:
            try:
                ficha_maquinas.borrar(usuarios.SESION_ACTUAL, datos_item["id"])   # con sus submáquinas y repuestos
            except ValueError as e:
                print(f"No se ha podido borrar la máquina: {e}")
            self.refrescar_arbol_maquinas()
            if hasattr(self, "table_avisos"): self.refresh_avisos()      # los avisos de esas máquinas se quedan sin máquina
