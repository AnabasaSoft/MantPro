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

"""Pestañas «Stock de almacén» y «Stock bajo mínimo»."""

import os
import shutil
from datetime import datetime
from PyQt6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton,
                             QListWidget, QMessageBox, QTableWidget, QHeaderView, QAbstractItemView,
                             QComboBox, QMenu, QSplitter, QScrollArea, QFrame)
from PyQt6.QtCore import Qt, QItemSelection, QItemSelectionModel, QSettings
from PyQt6.QtGui import QColor, QBrush

from ...idiomas import t, formato_fecha_localizada
from ..comun import solo_admin, tt
from ..dialogos.almacen import (DialogoHistorialAlmacen, DialogoConfigurarAlmacen, DialogoEditarMaterial,
                                DialogoExportarStock, DialogoMovimientoStock,
                                DialogoSeleccionarUbicacion)
from ..widgets.ordenables import _ItemTablaOrdenable
from ..widgets.fotos import VistaPreviaFoto
from ...nucleo import usuarios, almacen, almacenes, consumos, ficha_stock, informe_stock
from ...nucleo.fotos import importar_elegida, FotoNoValida

# En QSettings (cada PC el suyo): posición de los divisores de la pestaña de stock.
CLAVE_DIVISOR_STOCK = "stock_divisor_tabla"          # tabla ↕ historial
CLAVE_DIVISOR_FICHA_STOCK = "stock_divisor_ficha"    # historial ↔ foto y descripción

class PestanaStock:
    """Pestañas «Stock de almacén» y «Stock bajo mínimo».

    Mixin de MaintenanceApp: sus métodos usan el estado de la ventana
    principal (self.db, self.tabs...) como si estuvieran en la propia clase."""

    # ==========================================
    # STOCK DE ALMACÉN
    # ==========================================
    def init_stock_tab(self):
        l = QVBoxLayout()

        barra = QHBoxLayout()
        # Almacén (solo con varios): siempre se trabaja en uno concreto, de los que se ven desde la sede elegida
        self.lbl_almacen_stock = QLabel(tt("lbl_almacen", "Almacén"))
        self.combo_almacen_stock = QComboBox()
        self.combo_almacen_stock.currentIndexChanged.connect(self._al_cambiar_almacen_stock)
        barra.addWidget(self.lbl_almacen_stock)
        barra.addWidget(self.combo_almacen_stock)
        self.stock_buscar = QLineEdit(); self.stock_buscar.setPlaceholderText(tt("ph_buscar_material", "Buscar material..."))
        self.stock_buscar.setMinimumWidth(170)
        self.stock_buscar.textChanged.connect(self.refresh_stock)
        barra.addWidget(self.stock_buscar, 1)
        barra.addWidget(QLabel(tt("lbl_zona", "Zona")))
        self.combo_zona_stock = QComboBox()
        self.combo_zona_stock.currentIndexChanged.connect(self.refresh_stock)
        barra.addWidget(self.combo_zona_stock)
        btn_add = QPushButton(tt("btn_add_material", "➕ Añadir material")); btn_add.clicked.connect(self.stock_anadir_material)
        btn_edit = QPushButton(tt("btn_editar_material", "✏️ Editar")); btn_edit.clicked.connect(self.stock_editar_material)
        btn_del = QPushButton(tt("btn_borrar_material", "🗑️ Eliminar")); btn_del.setStyleSheet("background-color:#c0392b; color:white;"); btn_del.clicked.connect(lambda: self.stock_borrar_material())
        btn_entrada = QPushButton(tt("btn_entrada_stock", "📥 Entrada")); btn_entrada.setStyleSheet("background-color:#27ae60; color:white;"); btn_entrada.clicked.connect(lambda: self.stock_registrar_movimiento("entrada"))
        btn_salida = QPushButton(tt("btn_salida_stock", "📤 Salida")); btn_salida.setStyleSheet("background-color:#d35400; color:white;"); btn_salida.clicked.connect(lambda: self.stock_registrar_movimiento("salida"))
        btn_exportar = QPushButton(tt("btn_exportar_stock", "📄 Exportar")); btn_exportar.clicked.connect(lambda: self.stock_exportar())
        self.btn_exportar_stock = btn_exportar          # solo administradores (se actualiza al refrescar)
        btn_historial = QPushButton(tt("btn_historial_almacen", "📜 Historial")); btn_historial.clicked.connect(self.stock_ver_historial)
        self.btn_traspasar = QPushButton(tt("btn_traspasar", "🔁 Traspasar"))
        self.btn_traspasar.clicked.connect(lambda: self.stock_traspasar())
        # Dos filas (arriba, qué se ve y la gestión; abajo, las acciones): en una sola la
        # ventana no podía estrecharse por debajo de unos 1600 píxeles
        barra_acciones = QHBoxLayout()
        for b in (btn_add, btn_edit, btn_del, btn_entrada, btn_salida, self.btn_traspasar, btn_exportar, btn_historial):
            barra_acciones.addWidget(b)
        barra_acciones.addStretch()
        self.btn_proveedores = QPushButton(tt("btn_proveedores", "🏭 Proveedores"))
        self.btn_proveedores.clicked.connect(self.stock_gestionar_proveedores)
        barra.addWidget(self.btn_proveedores)
        self.btn_pedidos = QPushButton(tt("cmp_btn_pedidos", "🛒 Pedidos"))
        self.btn_pedidos.clicked.connect(self.stock_abrir_pedidos)
        barra.addWidget(self.btn_pedidos)
        self.btn_configurar_almacen = QPushButton(tt("btn_configurar_almacen", "⚙️ Configurar almacén"))
        self.btn_configurar_almacen.clicked.connect(self.stock_configurar_almacen)
        barra.addWidget(self.btn_configurar_almacen)
        # Lo que no tiene sentido si la sede elegida no tiene almacén
        self._botones_escritura_stock = (btn_add, btn_edit, btn_del, btn_entrada, btn_salida, self.btn_traspasar)
        self._botones_con_almacen = (btn_add, btn_edit, btn_del, btn_entrada, btn_salida, self.btn_traspasar,
                                     btn_exportar, self.btn_configurar_almacen)
        l.addLayout(barra)
        l.addLayout(barra_acciones)

        split = QSplitter(Qt.Orientation.Vertical)
        self.tabla_stock = QTableWidget(0, 6)
        self.tabla_stock.setHorizontalHeaderLabels([
            tt("hdr_codigo", "CÓDIGO"), tt("hdr_material", "MATERIAL"), tt("hdr_ubicacion", "UBICACIÓN"),
            tt("hdr_stock", "STOCK"), tt("hdr_minimo", "MÍNIMO"), tt("hdr_unidad", "UNIDAD")])
        self.tabla_stock.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.tabla_stock.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        # Por defecto, ordenada por ubicación (como se recorre el almacén); si
        # el usuario pulsa otra cabecera, se respeta su elección al recargar.
        self.tabla_stock.horizontalHeader().setSortIndicator(2, Qt.SortOrder.AscendingOrder)
        self.tabla_stock.setSortingEnabled(True)
        self.tabla_stock.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.tabla_stock.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.tabla_stock.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.tabla_stock.setAlternatingRowColors(True)
        self.tabla_stock.itemSelectionChanged.connect(self.refresh_historial_stock)
        self.tabla_stock.itemDoubleClicked.connect(lambda _: self.stock_editar_material())
        self.tabla_stock.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tabla_stock.customContextMenuRequested.connect(self._menu_contextual_stock)
        split.addWidget(self.tabla_stock)

        panel_hist = QWidget(); vh = QVBoxLayout(panel_hist)
        self.lbl_historial_stock = QLabel(tt("lbl_historial_movimientos", "Historial de movimientos"))
        vh.addWidget(self.lbl_historial_stock)
        # Máquinas que llevan el artículo seleccionado (sus repuestos).
        self.lbl_usado_en_stock = QLabel("")
        self.lbl_usado_en_stock.setWordWrap(True)
        vh.addWidget(self.lbl_usado_en_stock)
        self.lista_historial_stock = QListWidget()
        vh.addWidget(self.lista_historial_stock)

        # A la derecha del historial, la foto y la descripción del artículo, con un divisor movible.
        self.split_historial_stock = QSplitter(Qt.Orientation.Horizontal)
        self.split_historial_stock.addWidget(panel_hist)
        panel_ficha = QWidget(); vf = QVBoxLayout(panel_ficha)
        self.foto_stock = VistaPreviaFoto()
        vf.addWidget(self.foto_stock, 3)
        self.lbl_descripcion_stock = QLabel("")
        self.lbl_descripcion_stock.setWordWrap(True)
        self.lbl_descripcion_stock.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        self.lbl_descripcion_stock.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        zona_desc = QScrollArea(); zona_desc.setWidgetResizable(True); zona_desc.setFrameShape(QFrame.Shape.NoFrame)
        zona_desc.setWidget(self.lbl_descripcion_stock)
        vf.addWidget(zona_desc, 2)
        self.split_historial_stock.addWidget(panel_ficha)
        self.split_historial_stock.setStretchFactor(0, 3); self.split_historial_stock.setStretchFactor(1, 1)

        split.addWidget(self.split_historial_stock)
        split.setStretchFactor(0, 3); split.setStretchFactor(1, 1)
        self.split_stock = split
        # Cada PC recuerda dónde dejó los divisores.
        ajustes = QSettings("MyCompany", "MantenimientoApp")
        for divisor, clave in ((split, CLAVE_DIVISOR_STOCK), (self.split_historial_stock, CLAVE_DIVISOR_FICHA_STOCK)):
            guardado = ajustes.value(clave)
            if guardado: divisor.restoreState(guardado)
            divisor.splitterMoved.connect(lambda *_, d=divisor, c=clave:
                                          QSettings("MyCompany", "MantenimientoApp").setValue(c, d.saveState()))
        l.addWidget(split)

        self.tab_stock.setLayout(l)
        self._cargar_almacenes_stock()

    def _cargar_almacenes_stock(self, cambio_de_sede=False):
        """Rellena el desplegable de almacenes (los que se ven desde la sede elegida) y después las
        zonas. Conserva el elegido si sigue a la vista; [cambio_de_sede] elige el primero propio de la
        sede (no uno común). Si la sede no tiene ninguno, lo dice y no enseña nada (nunca el de otra sede)."""
        if not hasattr(self, "combo_almacen_stock"): return
        previo = None if cambio_de_sede else self.combo_almacen_stock.currentData()
        lista = almacenes.listar(self.sede_filtro())
        self.combo_almacen_stock.blockSignals(True)
        self.combo_almacen_stock.clear()
        for a in lista:
            self.combo_almacen_stock.addItem(("🌐 " if a["comun"] else "") + a["nombre"], a["id"])
        if not lista:
            self.combo_almacen_stock.addItem(tt("txt_sede_sin_almacen", "— Esta sede no tiene almacén —"), None)
        idx = self.combo_almacen_stock.findData(previo) if previo is not None else -1
        if idx < 0:   # el primero propio de la sede; si no hay, el primero (común)
            idx = next((i for i, a in enumerate(lista) if not a["comun"]), 0)
        self.combo_almacen_stock.setCurrentIndex(idx)
        self.combo_almacen_stock.blockSignals(False)
        from ...nucleo import sedes
        for w in (self.lbl_almacen_stock, self.combo_almacen_stock):
            w.setVisible(almacenes.hay_varios() or sedes.hay_varias())
        self.btn_traspasar.setVisible(almacenes.hay_varios())
        for b in getattr(self, "_botones_con_almacen", ()):
            b.setEnabled(bool(lista))
        self._cargar_zonas_stock()

    def almacen_stock(self):
        """Almacén en el que se trabaja en la pestaña de stock, o None si la sede elegida no tiene."""
        combo = getattr(self, "combo_almacen_stock", None)
        if combo is None:
            return almacenes.principal_id()
        return combo.currentData()

    def _ids_stock(self):
        """Para filtrar listados: [el almacén elegido], o [] (nada) si la sede no tiene almacén."""
        elegido = self.almacen_stock()
        return [] if elegido is None else [elegido]

    def _al_cambiar_almacen_stock(self, _idx):
        self._cargar_zonas_stock()
        self.refresh_stock()

    def _cargar_zonas_stock(self):
        """Rellena el desplegable de zonas de la pestaña de stock, conservando
        la zona seleccionada si sigue existiendo (o "Todas las zonas" si no)."""
        if not hasattr(self, "combo_zona_stock"): return
        zona_previa = self.combo_zona_stock.currentData()
        self.combo_zona_stock.blockSignals(True)
        self.combo_zona_stock.clear()
        self.combo_zona_stock.addItem(tt("txt_todas_zonas", "Todas las zonas"), None)
        for zona in almacen.listar_zonas(self._ids_stock()):
            self.combo_zona_stock.addItem(zona["nombre"], zona["id"])
        idx = self.combo_zona_stock.findData(zona_previa)
        self.combo_zona_stock.setCurrentIndex(idx if idx >= 0 else 0)
        self.combo_zona_stock.blockSignals(False)

    def init_stock_alertas_tab(self):
        l = QVBoxLayout()
        l.addWidget(QLabel(tt("lbl_stock_bajo_minimo_2", "Materiales sin stock o por debajo del mínimo (en rojo), y los que están justo en el mínimo")))
        self.tabla_stock_alertas = QTableWidget(0, 6)
        self.tabla_stock_alertas.setHorizontalHeaderLabels([
            tt("hdr_codigo", "CÓDIGO"), tt("hdr_material", "MATERIAL"), tt("hdr_ubicacion", "UBICACIÓN"),
            tt("hdr_stock", "STOCK"), tt("hdr_minimo", "MÍNIMO"), tt("hdr_unidad", "UNIDAD")])
        self.tabla_stock_alertas.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.tabla_stock_alertas.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self.tabla_stock_alertas.setSortingEnabled(True)
        self.tabla_stock_alertas.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.tabla_stock_alertas.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.tabla_stock_alertas.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.tabla_stock_alertas.setAlternatingRowColors(True)
        self.tabla_stock_alertas.itemDoubleClicked.connect(lambda _: self.stock_alerta_ir_a_material())
        l.addWidget(self.tabla_stock_alertas)

        barra = QHBoxLayout()
        btn_ir = QPushButton(tt("btn_ir_a_material", "🔎 Ver en Stock de almacén")); btn_ir.clicked.connect(self.stock_alerta_ir_a_material)
        btn_entrada = QPushButton(tt("btn_entrada_stock", "📥 Entrada")); btn_entrada.setStyleSheet("background-color:#27ae60; color:white;")
        btn_entrada.clicked.connect(self.stock_alerta_entrada)
        btn_exportar = QPushButton(tt("btn_exportar_stock", "📄 Exportar"))
        btn_exportar.clicked.connect(lambda: self.stock_exportar(solo_bajo_minimo=True))
        self.btn_exportar_alertas = btn_exportar
        barra.addWidget(btn_ir); barra.addWidget(btn_entrada); barra.addWidget(btn_exportar)
        self.btn_entrada_alertas = btn_entrada
        self.btn_pedido_sugerido = QPushButton(tt("cmp_btn_sugerido", "🛒 Pedido sugerido…"))
        self.btn_pedido_sugerido.clicked.connect(lambda: self.stock_abrir_pedidos(sugerido=True))
        barra.addWidget(self.btn_pedido_sugerido)
        l.addLayout(barra)

        self.tab_stock_alertas.setLayout(l)

    @staticmethod
    def _color_stock(actual, minimo):
        """Rojo por debajo del mínimo, verde por encima, color por defecto si coincide."""
        if actual < minimo:
            return QColor("#e74c3c")
        if actual > minimo:
            return QColor("#27ae60")
        return None

    def _texto_ubicacion(self, seccion_id):
        return almacen.obtener_ubicacion_texto(
            seccion_id, tt("txt_balda_num", "Balda {n}"), tt("txt_hueco_suelo_corto", "Hueco de suelo"))

    def _material_seleccionado_alerta(self):
        fila = self.tabla_stock_alertas.currentRow()
        if fila < 0: return None
        return self.tabla_stock_alertas.item(fila, 0).data(Qt.ItemDataRole.UserRole)

    def refresh_stock_alertas(self):
        if not hasattr(self, "tabla_stock_alertas"): return
        if hasattr(self, "btn_pedido_sugerido"):
            self.btn_pedido_sugerido.setVisible(usuarios.es_admin())   # pedidos: solo administradores
        if hasattr(self, "btn_exportar_alertas"):
            self.btn_exportar_alertas.setVisible(usuarios.es_admin())    # exportar: solo administradores
        if hasattr(self, "btn_entrada_alertas"):
            self.btn_entrada_alertas.setVisible(usuarios.puede_gestionar_almacen())   # un técnico solo consulta
        # También los que están justo en el mínimo (sin color: ni rojo ni verde)
        # De todos los almacenes que se ven desde la sede elegida
        materiales, n_bajo = ficha_stock.bajo_minimo(self.sede_filtro())     # lo mismo que la web
        header = self.tabla_stock_alertas.horizontalHeader()
        # Al pulsar una cabecera para ordenar, Qt guarda esa columna y sentido en
        # el propio header; los recuperamos para que el orden elegido por el
        # usuario sobreviva a los refrescos automáticos de la tabla en vez de
        # volver siempre al orden natural de la base de datos.
        col_orden, orden = header.sortIndicatorSection(), header.sortIndicatorOrder()
        self.tabla_stock_alertas.setSortingEnabled(False)
        self.tabla_stock_alertas.setRowCount(len(materiales))
        self._pintar_filas_stock(self.tabla_stock_alertas, materiales)
        self.tabla_stock_alertas.setSortingEnabled(True)
        if col_orden >= 0: self.tabla_stock_alertas.sortItems(col_orden, orden)
        if hasattr(self, "tabs") and hasattr(self, "tab_stock_alertas"):
            idx = self.tabs.indexOf(self.tab_stock_alertas)
            if idx >= 0:
                # El número cuenta solo los que están por debajo (los que son alerta)
                sufijo = f" ({n_bajo})" if n_bajo else ""
                self.tabs.setTabText(idx, tt("tab_stock_alertas", "⚠️ Stock bajo mínimo") + sufijo)

    def stock_alerta_ir_a_material(self):
        material_id = self._material_seleccionado_alerta()
        if not material_id: return
        m = almacen.obtener_material(material_id)
        if not m: return
        self._elegir_almacen_stock(m["almacen_id"])
        self.tabs.setCurrentWidget(self.tab_stock)
        self.stock_buscar.setText(m.get("codigo") or m["nombre"])
        self.refresh_stock()
        for fila in range(self.tabla_stock.rowCount()):
            if self.tabla_stock.item(fila, 0).data(Qt.ItemDataRole.UserRole) == material_id:
                self.tabla_stock.selectRow(fila); break

    def stock_alerta_entrada(self):
        if not usuarios.puede_gestionar_almacen(): return self._sin_permiso_stock()
        material_id = self._material_seleccionado_alerta()
        if not material_id: return
        m = almacen.obtener_material(material_id)
        if not m: return
        dlg = DialogoMovimientoStock(self, m, "entrada")
        if dlg.exec():
            self._aplicar_movimiento(material_id, "entrada", dlg)
            self.refresh_stock(); self.refresh_stock_alertas()

    def _aplicar_movimiento(self, material_id, tipo, dlg):
        """Registra el movimiento del diálogo. En una entrada con proveedor, lo apunta
        en el historial de precios y, si el precio es distinto al del artículo,
        pregunta si se actualiza (nunca cambia solo: afecta a los costes)."""
        cantidad, motivo = dlg.get_data()
        proveedor_id, precio = dlg.get_compra() if tipo == "entrada" else (None, None)
        try:   # lo hace el núcleo, igual que MantPro Web
            r = ficha_stock.movimiento(usuarios.SESION_ACTUAL, material_id, tipo, cantidad, motivo, proveedor_id, precio)
        except ValueError as e:
            return False, str(e)
        if r["diferencias"]:
            self._avisar_precio_distinto(r["diferencias"])
        if r["precio_distinto"]:
            nuevo, actual = r["precio_distinto"]
            moneda = consumos.moneda()
            texto = tt("prov_msg_actualizar_precio",
                       "El precio de esta compra es {nuevo}; el del artículo es {actual}.\n\n¿Actualizar el precio del artículo? Cambiará el coste de los trabajos a partir de ahora.").format(
                nuevo=consumos.formato_importe(nuevo, moneda),
                actual=consumos.formato_importe(actual, moneda) if actual is not None else tt("ph_precio", "sin precio"))
            if QMessageBox.question(self, tt("prov_title_actualizar_precio", "Actualizar precio"), texto) == QMessageBox.StandardButton.Yes:
                ficha_stock.fijar_precio(usuarios.SESION_ACTUAL, material_id, nuevo)
        return True, None

    def _pintar_avisos_pedidos(self):
        """El botón «Pedidos» cuenta los pedidos que piden atención (sin enviar o con
        retraso) de los almacenes de la sede elegida. Solo administradores."""
        from ...nucleo import ficha_pedidos
        a = ficha_pedidos.avisos(usuarios.SESION_ACTUAL, almacenes.ids_de_sede(self.sede_filtro()))
        self.btn_pedidos.setText(a["texto"]); self.btn_pedidos.setToolTip(a["detalle"])
        self.btn_pedidos.setStyleSheet("color: #d35400; font-weight: bold;" if a["n"] else "")

    def _avisar_precio_distinto(self, diferencias):
        """Avisa de que una entrada llega a un precio distinto del que se puso en su pedido."""
        moneda = consumos.moneda()
        lineas = []
        for d in diferencias:
            pct = f" ({d['porcentaje']:+.1f} %)" if d["porcentaje"] is not None else ""
            lineas.append("• " + tt("cmp_msg_precio_linea", "Pedido n.º {n} del {fecha} a {proveedor}: {pedido} → ahora {real}{pct}").format(
                n=d["pedido_id"], fecha=formato_fecha_localizada(d["fecha"]), proveedor=d["proveedor_nombre"],
                pedido=consumos.formato_importe(d["precio_pedido"], moneda),
                real=consumos.formato_importe(d["precio_real"], moneda), pct=pct))
        QMessageBox.information(self, tt("cmp_title_precio_distinto", "Precio distinto al del pedido"),
                                tt("cmp_msg_precio_distinto", "Esta entrada llega a un precio distinto del que se puso en el pedido:")
                                + "\n\n" + "\n".join(lineas))

    def _material_seleccionado(self):
        fila = self.tabla_stock.currentRow()
        if fila < 0: return None
        return self.tabla_stock.item(fila, 0).data(Qt.ItemDataRole.UserRole)

    def _materiales_seleccionados(self):
        filas = {i.row() for i in self.tabla_stock.selectedIndexes()}
        return [self.tabla_stock.item(f, 0).data(Qt.ItemDataRole.UserRole) for f in sorted(filas)]

    def _sin_permiso_stock(self):
        QMessageBox.warning(self, tt("aviso", "Aviso"), t("api_sin_permiso_almacen"))

    def _menu_contextual_stock(self, pos):
        ids = self._materiales_seleccionados()
        if not ids or not usuarios.puede_gestionar_almacen(): return
        menu = QMenu(self)
        if len(ids) == 1:
            accion_editar = menu.addAction(tt("btn_editar_material", "✏️ Editar"))
            accion_entrada = menu.addAction(tt("btn_entrada_stock", "📥 Entrada"))
            accion_salida = menu.addAction(tt("btn_salida_stock", "📤 Salida"))
            menu.addSeparator()
        accion_mover = menu.addAction(tt("btn_mover_material", "📦 Mover a..."))
        accion_borrar = menu.addAction(tt("btn_borrar_material", "🗑️ Eliminar"))
        elegida = menu.exec(self.tabla_stock.viewport().mapToGlobal(pos))
        if elegida is None: return
        if len(ids) == 1:
            if elegida == accion_editar: self.stock_editar_material()
            elif elegida == accion_entrada: self.stock_registrar_movimiento("entrada")
            elif elegida == accion_salida: self.stock_registrar_movimiento("salida")
        if elegida == accion_mover: self.stock_mover_materiales(ids)
        elif elegida == accion_borrar: self.stock_borrar_material(ids)

    def refresh_stock(self):
        if not hasattr(self, "tabla_stock"): return
        texto = self.stock_buscar.text().strip() if hasattr(self, "stock_buscar") else ""
        zona_id = self.combo_zona_stock.currentData() if hasattr(self, "combo_zona_stock") else None
        materiales = ficha_stock.lista(self.almacen_stock(), texto, zona_id)      # lo mismo que la web
        # La selección se guarda por id de material, no por número de fila:
        # al reescribir y reordenar la tabla, la misma fila pasa a ser otro
        # material y la barra de selección saltaba a uno cualquiera.
        id_actual = self._material_seleccionado()
        ids_sel = set(self._materiales_seleccionados())
        self.tabla_stock.blockSignals(True)
        header = self.tabla_stock.horizontalHeader()
        col_orden, orden = header.sortIndicatorSection(), header.sortIndicatorOrder()
        self.tabla_stock.setSortingEnabled(False)
        self.tabla_stock.setRowCount(len(materiales))
        self._pintar_filas_stock(self.tabla_stock, materiales)
        self.tabla_stock.setSortingEnabled(True)
        if col_orden >= 0: self.tabla_stock.sortItems(col_orden, orden)
        self._restaurar_seleccion_stock(id_actual, ids_sel)
        self.tabla_stock.blockSignals(False)
        # Un técnico solo consulta el stock (y descuenta repuestos en sus partes, que es otro camino): sin acciones de escritura
        gestiona = usuarios.puede_gestionar_almacen()
        for b in getattr(self, "_botones_escritura_stock", ()):
            b.setVisible(gestiona and (b is not self.btn_traspasar or almacenes.hay_varios()))
        if hasattr(self, "btn_exportar_stock"):
            self.btn_exportar_stock.setVisible(usuarios.es_admin())      # exportar: solo administradores
        if hasattr(self, "btn_configurar_almacen"):
            self.btn_configurar_almacen.setVisible(usuarios.es_admin())
        if hasattr(self, "btn_proveedores"):
            self.btn_proveedores.setVisible(usuarios.es_admin())
        if hasattr(self, "btn_pedidos"):
            self.btn_pedidos.setVisible(usuarios.es_admin())
            self._pintar_avisos_pedidos()
        self.refresh_historial_stock()
        self.refresh_stock_alertas()

    def _pintar_filas_stock(self, tabla, materiales):
        """Las filas de las dos tablas (filas de nucleo/ficha_stock): código, material, ubicación, stock (rojo por
        debajo del mínimo, verde por encima), mínimo y unidad."""
        for fila, m in enumerate(materiales):
            valores = [m.get("codigo") or "", m["nombre"], m["ubicacion"],
                       f"{m['stock_actual']:g}", f"{m['stock_minimo']:g}", m.get("unidad") or ""]
            claves = {2: m["orden_ubicacion"], 3: m["stock_actual"], 4: m["stock_minimo"]}
            color = {"bajo": QColor("#e74c3c"), "sobre": QColor("#27ae60")}.get(m["color"])
            for col, val in enumerate(valores):
                item = _ItemTablaOrdenable(val)
                if col in claves: item.setData(Qt.ItemDataRole.UserRole + 1, claves[col])
                if col == 0: item.setData(Qt.ItemDataRole.UserRole, m["id"])
                if col == 3 and color is not None: item.setForeground(QBrush(color))
                tabla.setItem(fila, col, item)

    def _restaurar_seleccion_stock(self, id_actual, ids_sel):
        tabla = self.tabla_stock
        tabla.clearSelection()
        tabla.setCurrentItem(None)
        if not ids_sel and id_actual is None:
            return
        modelo, sel = tabla.selectionModel(), QItemSelection()
        fila_actual = -1
        for fila in range(tabla.rowCount()):
            mid = tabla.item(fila, 0).data(Qt.ItemDataRole.UserRole)
            if mid in ids_sel:
                sel.select(tabla.model().index(fila, 0), tabla.model().index(fila, tabla.columnCount() - 1))
            if mid == id_actual:
                fila_actual = fila
        if fila_actual >= 0:
            modelo.setCurrentIndex(tabla.model().index(fila_actual, 0), QItemSelectionModel.SelectionFlag.NoUpdate)
            tabla.scrollToItem(tabla.item(fila_actual, 0))
        modelo.select(sel, QItemSelectionModel.SelectionFlag.Select)

    def refresh_historial_stock(self):
        if not hasattr(self, "lista_historial_stock"): return
        self.lista_historial_stock.clear()
        self.lbl_historial_stock.setText(tt("lbl_historial_movimientos", "Historial de movimientos"))
        self.lbl_usado_en_stock.setText(""); self.lbl_usado_en_stock.setVisible(False)
        self.foto_stock.mostrar(""); self.lbl_descripcion_stock.setText("")
        material_id = self._material_seleccionado()
        if not material_id: return
        m = almacen.obtener_material(material_id) or {}
        foto = os.path.basename(m.get("foto") or "")
        self.foto_stock.mostrar(os.path.join(self.carpeta_fotos, foto) if foto else "")
        self.lbl_descripcion_stock.setText(m.get("descripcion") or "")
        d = ficha_stock.detalle(material_id)      # lo mismo que la web
        texto = "\n".join(x for x in (("🔩 " + d["usado_en"]) if d["usado_en"] else "", ("🏬 " + d["otros_almacenes"]) if d["otros_almacenes"] else "") if x)
        self.lbl_usado_en_stock.setText(texto); self.lbl_usado_en_stock.setVisible(bool(texto))
        self.lbl_historial_stock.setText(d["titulo"])
        for mov in d["movimientos"]:
            self.lista_historial_stock.addItem(mov["texto"])

    def stock_ver_historial(self):
        DialogoHistorialAlmacen(self, al_elegir_material=self._ir_a_material_stock).exec()

    def _elegir_almacen_stock(self, almacen_id):
        """Pone en el desplegable el almacén [almacen_id] (None = principal), si está a la vista."""
        idx = self.combo_almacen_stock.findData(almacenes.efectivo(almacen_id))
        if idx >= 0 and idx != self.combo_almacen_stock.currentIndex():
            self.combo_almacen_stock.setCurrentIndex(idx)

    def _ir_a_material_stock(self, material_id):
        """Selecciona el artículo en la tabla (quitando filtros si no está a la vista)."""
        m = almacen.obtener_material(material_id)
        if m:
            self._elegir_almacen_stock(m["almacen_id"])
        for _ in range(2):
            for fila in range(self.tabla_stock.rowCount()):
                item = self.tabla_stock.item(fila, 0)
                if item is not None and item.data(Qt.ItemDataRole.UserRole) == material_id:
                    self.tabla_stock.selectRow(fila)
                    self.tabla_stock.scrollToItem(item)
                    return
            self.stock_buscar.clear(); self.combo_zona_stock.setCurrentIndex(0); self.refresh_stock()

    # ------------------------------------------------------- exportar stock
    @staticmethod
    def _bajo_minimo(m):
        return almacen.esta_bajo_minimo(m)

    def stock_exportar(self, solo_bajo_minimo=False):
        if not solo_admin(self): return
        zona_actual = self.combo_zona_stock.currentData() if hasattr(self, "combo_zona_stock") else None
        dlg = DialogoExportarStock(self, zona_actual, opcion_en_minimo=solo_bajo_minimo, almacen_id=self.almacen_stock())
        if solo_bajo_minimo:
            dlg.setWindowTitle(tt("title_exportar_bajo_minimo", "Exportar stock bajo mínimo"))
        if not dlg.exec(): return
        formato, zona_id, est_id, ambito = dlg.get_data()

        # Los datos y el informe los hace el núcleo (nucleo/informe_stock.py), igual que MantPro Web
        materiales = informe_stock.materiales(self.almacen_stock(), zona_id, est_id, solo_bajo_minimo,
                                              dlg.incluir_en_minimo() if solo_bajo_minimo else True)
        if not materiales:
            QMessageBox.information(self, tt("aviso", "Aviso"),
                tt("msg_stock_sin_materiales", "No hay materiales que exportar con ese filtro.")); return
        filtros = {"pdf": "PDF (*.pdf)", "csv": "CSV (*.csv)", "xlsx": "Excel (*.xlsx)"}
        archivo = self.guardar_archivo_dialogo(tt("title_exportar_stock", "Exportar stock de almacén"),
                                               informe_stock.nombre_fichero(solo_bajo_minimo, ambito, formato), filtros[formato])
        if not archivo: return
        if not archivo.lower().endswith("." + formato): archivo += "." + formato
        if formato == "xlsx":
            try: import xlsxwriter  # noqa: F401
            except ImportError: QMessageBox.warning(self, t("title_falta_libreria"), t("msg_instalar_xlsxwriter")); return
        try:
            informe_stock.generar(archivo, formato, informe_stock.titulo(solo_bajo_minimo, ambito), materiales)
            QMessageBox.information(self, t("title_exportado"),
                tt("msg_stock_exportado", "Stock exportado en:\n{ruta}").format(ruta=archivo))
        except Exception as e:
            QMessageBox.critical(self, t("title_error"), str(e))

    def _guardar_foto_material(self, ruta_origen, anterior=None):
        """El nombre con el que queda la foto elegida; si no vale, avisa y se queda [anterior]."""
        if not ruta_origen: return None
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        nuevo = f"almacen_{ts}{os.path.splitext(ruta_origen)[1]}"
        destino = os.path.join(self.carpeta_fotos, nuevo)
        try:
            return importar_elegida(ruta_origen, destino)
        except FotoNoValida:
            QMessageBox.warning(self, t("title_error"), t("msg_no_imagen_valida"))
            return anterior
        except Exception:
            return None

    def stock_anadir_material(self):
        if not usuarios.puede_gestionar_almacen(): return self._sin_permiso_stock()
        dlg = DialogoEditarMaterial(self, almacen_id=self.almacen_stock())
        if dlg.exec():
            d = dlg.get_data()
            if not d["nombre"]: return
            d["foto"] = self._guardar_foto_material(d["ruta_foto_seleccionada"])
            self._guardar_material(None, d)

    def _guardar_material(self, material_id, d):
        """Lo hace el núcleo, igual que MantPro Web (el diálogo ya ha preguntado por los artículos parecidos; los
        datos de compras y pedidos solo cuentan si es administrador)."""
        try:
            ficha_stock.guardar_material(usuarios.SESION_ACTUAL, material_id, d, almacen_id=self.almacen_stock(),
                                         confirmar_parecido=True)
        except ValueError as e:     # el diálogo ya lo comprueba todo; no debería pasar
            print(f"No se ha podido guardar el artículo: {e}")
        self.refresh_stock()

    def stock_editar_material(self):
        if not usuarios.puede_gestionar_almacen(): return self._sin_permiso_stock()
        material_id = self._material_seleccionado()
        if not material_id:
            QMessageBox.information(self, tt("aviso", "Aviso"), tt("msg_sin_material_seleccionado", "Selecciona un material de la lista.")); return
        material = almacen.obtener_material(material_id)
        dlg = DialogoEditarMaterial(self, material)
        if dlg.exec():
            d = dlg.get_data()
            if not d["nombre"]: return
            if not d["ruta_foto_seleccionada"]:
                foto_final = None
            elif os.path.dirname(os.path.abspath(d["ruta_foto_seleccionada"])) == os.path.abspath(self.carpeta_fotos):
                foto_final = os.path.basename(d["ruta_foto_seleccionada"])
            else:
                foto_final = self._guardar_foto_material(d["ruta_foto_seleccionada"], material.get("foto"))
            d["foto"] = foto_final
            self._guardar_material(material_id, d)

    def stock_borrar_material(self, ids=None):
        if not usuarios.puede_gestionar_almacen(): return self._sin_permiso_stock()
        ids = ids if ids is not None else self._materiales_seleccionados()
        if not ids:
            QMessageBox.information(self, tt("aviso", "Aviso"), tt("msg_sin_material_seleccionado", "Selecciona un material de la lista.")); return
        mensaje = (tt("msg_confirmar_borrar_material", "¿Eliminar este material del almacén? Se perderá su historial de movimientos.")
                   if len(ids) == 1 else
                   tt("msg_confirmar_borrar_materiales", "¿Eliminar estos {n} materiales del almacén? Se perderá su historial de movimientos.").format(n=len(ids)))
        if QMessageBox.question(self, tt("aviso", "Aviso"), mensaje) != QMessageBox.StandardButton.Yes:
            return
        try:
            ficha_stock.borrar_materiales(usuarios.SESION_ACTUAL, ids)      # igual que la web
        except ValueError as e:
            print(f"No se han podido borrar: {e}")
        self.refresh_stock()

    def stock_mover_materiales(self, ids=None):
        if not usuarios.puede_gestionar_almacen(): return self._sin_permiso_stock()
        ids = ids if ids is not None else self._materiales_seleccionados()
        if not ids:
            QMessageBox.information(self, tt("aviso", "Aviso"), tt("msg_sin_material_seleccionado", "Selecciona un material de la lista.")); return
        dlg = DialogoSeleccionarUbicacion(self, almacen_id=self.almacen_stock())
        if not dlg.exec(): return
        try:
            ficha_stock.mover_materiales(usuarios.SESION_ACTUAL, ids, dlg.get_seccion_id())   # igual que la web
        except ValueError as e:
            print(f"No se han podido mover: {e}")
        self.refresh_stock()

    def stock_registrar_movimiento(self, tipo):
        if not usuarios.puede_gestionar_almacen(): return self._sin_permiso_stock()
        material_id = self._material_seleccionado()
        if not material_id:
            QMessageBox.information(self, tt("aviso", "Aviso"), tt("msg_sin_material_seleccionado", "Selecciona un material de la lista.")); return
        material = almacen.obtener_material(material_id)
        dlg = DialogoMovimientoStock(self, material, tipo)
        if dlg.exec():
            ok, error = self._aplicar_movimiento(material_id, tipo, dlg)
            if not ok:
                QMessageBox.warning(self, tt("aviso", "Aviso"), t("api_sin_permiso_almacen") if error == "sin_permiso"
                                    else tt("msg_stock_insuficiente", "No hay stock suficiente para esta salida."))
            self.refresh_stock()

    def stock_traspasar(self, material_id=None):
        """Lleva stock del artículo seleccionado a otro almacén (lo crea allí si no está)."""
        if not usuarios.puede_gestionar_almacen(): return self._sin_permiso_stock()
        material_id = material_id or self._material_seleccionado()
        if not material_id:
            QMessageBox.information(self, tt("aviso", "Aviso"), tt("msg_sin_material_seleccionado", "Selecciona un material de la lista.")); return
        from ..dialogos.almacenes import DialogoTraspaso, texto_error
        material = almacen.obtener_material(material_id)
        dlg = DialogoTraspaso(self, material)
        if dlg.exec():
            destino, cantidad = dlg.get_data()
            try:   # lo hace el núcleo, igual que MantPro Web
                ficha_stock.traspasar(usuarios.SESION_ACTUAL, material_id, destino, cantidad)
            except ValueError as e:
                QMessageBox.warning(self, tt("aviso", "Aviso"), texto_error(str(e)))
            self.refresh_stock()
            self.refresh_historial_stock()

    def stock_abrir_pedidos(self, *_, sugerido=False):
        """Pedidos de material (solo administradores). Con [sugerido], abre antes el pedido sugerido."""
        if not usuarios.es_admin(): return
        from ..dialogos.compras import DialogoPedidos, DialogoPedidoSugerido
        seleccionar = None
        # Solo los almacenes de la sede elegida; sale marcado el que se está viendo
        visibles = almacenes.listar(self.sede_filtro())
        actual = self.combo_almacen_stock.currentData() if hasattr(self, "combo_almacen_stock") else None
        if sugerido:
            dlg = DialogoPedidoSugerido(self, visibles, actual)
            if not dlg.exec() or not dlg.pedidos_creados:
                return
            seleccionar = dlg.pedidos_creados[0]
        DialogoPedidos(self, seleccionar, visibles, actual).exec()
        self.refresh_stock_alertas()
        self._pintar_avisos_pedidos()

    def stock_gestionar_proveedores(self):
        if not usuarios.es_admin(): return
        from ..dialogos.proveedores import DialogoProveedores
        DialogoProveedores(self).exec()

    def stock_configurar_almacen(self):
        if not usuarios.es_admin(): return
        DialogoConfigurarAlmacen(self, almacen_id=self.almacen_stock()).exec()
        self._cargar_zonas_stock()
        self.refresh_stock()
