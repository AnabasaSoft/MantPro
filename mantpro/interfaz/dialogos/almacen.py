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

"""Diálogos del almacén: estructura, ubicaciones, materiales y movimientos."""

import os
from PyQt6.QtWidgets import (QVBoxLayout, QHBoxLayout, QLabel, QLineEdit, QTextEdit, QPushButton,
                             QMessageBox, QDialog, QDialogButtonBox, QAbstractItemView, QComboBox,
                             QGroupBox, QCheckBox, QSpinBox, QDoubleSpinBox, QRadioButton, QMenu,
                             QTreeWidget, QTreeWidgetItem, QInputDialog, QFormLayout,
                             QTableWidget, QTableWidgetItem, QHeaderView, QListWidget, QListWidgetItem,
                             QWidget, QScrollArea, QFrame)
from PyQt6.QtCore import Qt, QSettings
from PyQt6.QtGui import QColor, QPixmap

from ...idiomas import t
from ..comun import _estilo_zona_arrastre, _poblar_combo_maquinas, pixmap_de, tt
from ..widgets.fotos import DialogoSelectorFoto, VisorFoto
from ...nucleo import almacen, almacenes, maquinas, consumos, usuarios, proveedores, pedidos, compras, config_almacen

# ==========================================
# DIÁLOGOS DE STOCK DE ALMACÉN
# ==========================================
class DialogoNuevaEstanteria(QDialog):
    """Alta de una estantería nueva: nombre, número de baldas y si tiene hueco de suelo.
    Si se pasa `estanteria` (el dict que devuelve almacen.listar_estructura()), se abre
    en modo edición con la misma ventana y todos los campos rellenados con los valores
    actuales: se puede cambiar el nombre, el estilo de las baldas, el hueco de suelo y
    subir o bajar el número de baldas (al subir, se añaden por arriba continuando la
    numeración, creando en cada una el número de secciones indicado; al bajar, se
    borran las de numeración más alta, deteniéndose en la primera que tenga material).
    El número de secciones y su estilo solo se aplican a las baldas nuevas que se
    añadan aquí, no a las que ya existían."""
    def __init__(self, parent=None, estanteria=None):
        super().__init__(parent)
        self._editando = estanteria is not None
        self.setWindowTitle(tt("title_editar_estanteria", "Editar estantería") if self._editando
                             else tt("title_nueva_estanteria", "Nueva estantería"))
        self.resize(380, 220)
        l = QVBoxLayout()
        l.addWidget(QLabel(tt("lbl_nombre_estanteria", "Nombre de la estantería")))
        self.campo_nombre = QLineEdit(); self.campo_nombre.setPlaceholderText(tt("ph_nombre_estanteria", "ej. Estantería A"))
        l.addWidget(self.campo_nombre)
        lbl_num_baldas = QLabel(tt("lbl_num_baldas", "Número de baldas"))
        l.addWidget(lbl_num_baldas)
        self.spin_baldas = QSpinBox(); self.spin_baldas.setRange(1, 30); self.spin_baldas.setValue(3)
        l.addWidget(self.spin_baldas)
        lbl_num_secciones = QLabel(tt("lbl_num_secciones", "Número de secciones por balda"))
        l.addWidget(lbl_num_secciones)
        self.spin_secciones = QSpinBox(); self.spin_secciones.setRange(0, 30); self.spin_secciones.setValue(0)
        self.spin_secciones.setToolTip(tt("tt_num_secciones", "0 = sin secciones predefinidas (se pueden añadir después)"))
        l.addWidget(self.spin_secciones)
        self.chk_hueco_suelo = QCheckBox(tt("txt_hueco_suelo", "Tiene hueco en el suelo (bajo la balda inferior)"))
        l.addWidget(self.chk_hueco_suelo)

        l.addWidget(QLabel(tt("lbl_estilo_baldas", "Numerar las baldas con")))
        self.combo_estilo_baldas = QComboBox()
        self.combo_estilo_baldas.addItem(tt("txt_numeros", "Números (1, 2, 3...)"), "numero")
        self.combo_estilo_baldas.addItem(tt("txt_letras", "Letras (A, B, C...)"), "letra")
        l.addWidget(self.combo_estilo_baldas)

        lbl_estilo_secciones = QLabel(tt("lbl_estilo_secciones", "Nombrar las secciones con"))
        l.addWidget(lbl_estilo_secciones)
        self.combo_estilo_secciones = QComboBox()
        self.combo_estilo_secciones.addItem(tt("txt_letras", "Letras (A, B, C...)"), "letra")
        self.combo_estilo_secciones.addItem(tt("txt_numeros", "Números (1, 2, 3...)"), "numero")
        l.addWidget(self.combo_estilo_secciones)

        if self._editando:
            self.campo_nombre.setText(estanteria["nombre"])
            num_baldas_actual = sum(1 for b in estanteria["baldas"] if b["numero"] != 0)
            self.spin_baldas.setValue(max(1, num_baldas_actual))
            self.chk_hueco_suelo.setChecked(bool(estanteria.get("tiene_hueco_suelo")))
            idx = self.combo_estilo_baldas.findData(estanteria.get("estilo_baldas", "numero"))
            if idx >= 0:
                self.combo_estilo_baldas.setCurrentIndex(idx)
            self.spin_secciones.setValue(0)
            tt_solo_nuevas = tt("tt_solo_baldas_nuevas", "Solo se aplica a las baldas nuevas que se añadan al subir el número de baldas")
            lbl_num_secciones.setToolTip(tt_solo_nuevas)
            self.spin_secciones.setToolTip(tt_solo_nuevas)
            lbl_estilo_secciones.setToolTip(tt_solo_nuevas)
            self.combo_estilo_secciones.setToolTip(tt_solo_nuevas)

        b = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        b.button(QDialogButtonBox.StandardButton.Ok).setText(t("btn_aceptar")); b.button(QDialogButtonBox.StandardButton.Cancel).setText(t("btn_cancelar"))
        b.accepted.connect(self.accept); b.rejected.connect(self.reject)
        l.addWidget(b); self.setLayout(l)

    def get_datos(self):
        """Los campos tal como los pide config_almacen.datos_estanteria."""
        return {"nombre": self.campo_nombre.text(), "num_baldas": self.spin_baldas.value(),
                "hueco_suelo": self.chk_hueco_suelo.isChecked(), "num_secciones": self.spin_secciones.value(),
                "estilo_baldas": self.combo_estilo_baldas.currentData(),
                "estilo_secciones": self.combo_estilo_secciones.currentData()}

    def get_data(self):
        return (self.campo_nombre.text().strip(), self.spin_baldas.value(),
                self.chk_hueco_suelo.isChecked(), self.spin_secciones.value(),
                self.combo_estilo_baldas.currentData(), self.combo_estilo_secciones.currentData())


class DialogoConfigurarAlmacen(QDialog):
    """Gestión de la estructura del almacén: estanterías > baldas > secciones. Solo admin.
    [almacen_id]: el almacén cuya estructura se configura (None = el principal)."""
    def __init__(self, parent=None, almacen_id=None):
        super().__init__(parent)
        self.almacen_id = almacenes.efectivo(almacen_id)
        self.setWindowTitle(tt("title_configurar_almacen", "Configurar almacén"))
        self.resize(560, 520)
        l = QVBoxLayout()

        hz = QHBoxLayout()
        hz.addWidget(QLabel(tt("lbl_zona", "Zona")))
        self.combo_zona = QComboBox()
        self.combo_zona.currentIndexChanged.connect(self._cambiar_zona)
        hz.addWidget(self.combo_zona, 1)
        btn_nueva_zona = QPushButton(tt("btn_nueva_zona_almacen", "➕ Nueva zona")); btn_nueva_zona.clicked.connect(self.nueva_zona)
        btn_renombrar_zona = QPushButton(tt("btn_renombrar_zona", "✏️ Renombrar zona")); btn_renombrar_zona.clicked.connect(self.renombrar_zona)
        btn_eliminar_zona = QPushButton(tt("btn_eliminar_zona", "🗑️ Eliminar zona")); btn_eliminar_zona.clicked.connect(self.eliminar_zona)
        hz.addWidget(btn_nueva_zona); hz.addWidget(btn_renombrar_zona); hz.addWidget(btn_eliminar_zona)
        l.addLayout(hz)

        # Moneda de los precios de los artículos y del coste de los repuestos
        hm = QHBoxLayout()
        hm.addWidget(QLabel(tt("lbl_moneda", "Moneda de los precios") + ":"))
        self.campo_moneda = QLineEdit(consumos.moneda()); self.campo_moneda.setMaximumWidth(80)
        self.campo_moneda.editingFinished.connect(
            lambda: config_almacen.fijar_moneda(usuarios.SESION_ACTUAL, self.campo_moneda.text()))
        hm.addWidget(self.campo_moneda); hm.addStretch()
        l.addLayout(hm)

        # Objetivo por defecto de los artículos sin stock objetivo propio (para el pedido sugerido)
        hf = QHBoxLayout()
        etiqueta_factor = QLabel(tt("ped_lbl_factor", "Objetivo por defecto: stock mínimo ×") )
        etiqueta_factor.setToolTip(tt("ped_tt_factor", "Para los artículos sin stock objetivo propio, el objetivo es su stock mínimo multiplicado por este número."))
        hf.addWidget(etiqueta_factor)
        self.spin_factor = QDoubleSpinBox(); self.spin_factor.setRange(0.1, 100); self.spin_factor.setDecimals(1)
        self.spin_factor.setSingleStep(0.5); self.spin_factor.setValue(pedidos.factor_objetivo())
        self.spin_factor.setToolTip(etiqueta_factor.toolTip())
        self.spin_factor.editingFinished.connect(
            lambda: config_almacen.fijar_factor(usuarios.SESION_ACTUAL, self.spin_factor.value()))
        hf.addWidget(self.spin_factor); hf.addStretch()
        l.addLayout(hf)

        self.arbol = QTreeWidget(); self.arbol.setHeaderHidden(True)
        self.arbol.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.arbol.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.arbol.customContextMenuRequested.connect(self._mostrar_menu_contextual)
        l.addWidget(self.arbol)

        h0 = QHBoxLayout()
        btn_expandir = QPushButton(tt("btn_expandir_todo", "⬇️ Expandir todo")); btn_expandir.clicked.connect(self.arbol.expandAll)
        btn_contraer = QPushButton(tt("btn_contraer_todo", "⬆️ Contraer todo")); btn_contraer.clicked.connect(self.arbol.collapseAll)
        h0.addWidget(btn_expandir); h0.addWidget(btn_contraer)
        l.addLayout(h0)

        h1 = QHBoxLayout()
        btn_add_est = QPushButton(tt("btn_anadir_estanteria", "➕ Añadir estantería")); btn_add_est.clicked.connect(self.anadir_estanteria)
        btn_del_est = QPushButton(tt("btn_eliminar_estanteria", "🗑️ Eliminar estantería")); btn_del_est.clicked.connect(self.eliminar_estanteria)
        h1.addWidget(btn_add_est); h1.addWidget(btn_del_est)
        l.addLayout(h1)

        h2 = QHBoxLayout()
        btn_add_balda = QPushButton(tt("btn_anadir_balda", "➕ Añadir balda")); btn_add_balda.clicked.connect(self.anadir_balda)
        btn_del_balda = QPushButton(tt("btn_eliminar_balda", "🗑️ Eliminar balda")); btn_del_balda.clicked.connect(self.eliminar_balda)
        h2.addWidget(btn_add_balda); h2.addWidget(btn_del_balda)
        l.addLayout(h2)

        h3 = QHBoxLayout()
        btn_add_sec = QPushButton(tt("btn_anadir_seccion", "➕ Añadir sección")); btn_add_sec.clicked.connect(self.anadir_seccion)
        btn_del_sec = QPushButton(tt("btn_eliminar_seccion", "🗑️ Eliminar sección")); btn_del_sec.clicked.connect(self.eliminar_seccion)
        h3.addWidget(btn_add_sec); h3.addWidget(btn_del_sec)
        l.addLayout(h3)

        btn_cerrar = QPushButton(t("btn_cerrar")); btn_cerrar.clicked.connect(self.accept)
        l.addWidget(btn_cerrar)
        self.setLayout(l)
        self._cargar_zonas()

    def _cargar_zonas(self, preferir_id=None):
        """Rellena el desplegable de zonas conservando (o forzando con
        preferir_id) la selección actual, y refresca el árbol para la zona
        que quede seleccionada."""
        zona_previa = preferir_id if preferir_id is not None else self.combo_zona.currentData()
        self._zonas = config_almacen.zonas(self.almacen_id)
        self.combo_zona.blockSignals(True)
        self.combo_zona.clear()
        for zona in self._zonas:
            self.combo_zona.addItem(zona["nombre"], zona["id"])
        idx = self.combo_zona.findData(zona_previa)
        self.combo_zona.setCurrentIndex(idx if idx >= 0 else 0)
        self.combo_zona.blockSignals(False)
        self.refrescar()

    def _cambiar_zona(self, _idx):
        self.refrescar()

    def nueva_zona(self):
        nombre, ok = QInputDialog.getText(self, tt("title_nueva_zona_almacen", "Nueva zona"), tt("lbl_nombre_zona_almacen", "Nombre de la zona"))
        if ok and nombre.strip():
            zona_id = config_almacen.crear_zona(usuarios.SESION_ACTUAL, self.almacen_id, nombre)
            self._cargar_zonas(preferir_id=zona_id)

    def renombrar_zona(self):
        zona_id = self.combo_zona.currentData()
        if zona_id is None:
            QMessageBox.information(self, tt("aviso", "Aviso"), tt("msg_seleccion_zona_requerida", "Selecciona una zona.")); return
        nombre, ok = QInputDialog.getText(self, tt("title_renombrar_zona", "Renombrar zona"),
                                           tt("lbl_nombre_zona_almacen", "Nombre de la zona"), text=self.combo_zona.currentText())
        if ok and nombre.strip():
            config_almacen.renombrar_zona(usuarios.SESION_ACTUAL, self.almacen_id, zona_id, nombre)
            self._cargar_zonas(preferir_id=zona_id)

    def eliminar_zona(self):
        zona_id = self.combo_zona.currentData()
        if zona_id is None:
            QMessageBox.information(self, tt("aviso", "Aviso"), tt("msg_seleccion_zona_requerida", "Selecciona una zona.")); return
        nombre_zona = self.combo_zona.currentText()
        if QMessageBox.question(self, tt("aviso", "Aviso"), tt(
                "msg_confirmar_eliminar_zona", "¿Eliminar la zona «{nombre}»?").format(nombre=nombre_zona)) != QMessageBox.StandardButton.Yes:
            return
        ok = self._eliminar_zona(zona_id, False)
        if ok == "contiene_estanterias":
            n = config_almacen.estanterias_de_zona(zona_id)
            if QMessageBox.warning(self, tt("aviso", "Aviso"), tt(
                    "msg_zona_contiene_estanterias",
                    "Esta zona contiene {n} estantería(s). Si continúas, se eliminarán también esas estanterías y toda su estructura. ¿Continuar?").format(n=n),
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
                return
            ok = self._eliminar_zona(zona_id, True)
        if ok is not True:
            QMessageBox.warning(self, tt("aviso", "Aviso"), tt("msg_elemento_no_vacio", "No se puede eliminar: todavía contiene material ubicado."))
        self._cargar_zonas()

    def _eliminar_zona(self, zona_id, forzar):
        try:
            config_almacen.eliminar_zona(usuarios.SESION_ACTUAL, self.almacen_id, zona_id, forzar=forzar)
            return True
        except ValueError as e:
            return str(e)

    def refrescar(self):
        self.arbol.clear()
        # Un color de texto distinto por nivel (estantería/balda/hueco de suelo/sección)
        # para que la jerarquía se distinga de un vistazo, ajustado según el tema activo.
        oscuro = QSettings("MyCompany", "MantenimientoApp").value("tema", "oscuro") == "oscuro"
        col_est = QColor("#5fa8e8") if oscuro else QColor("#0d3862")
        col_balda = QColor("#6fcf7a") if oscuro else QColor("#1e6620")
        col_suelo = QColor("#e0b34d") if oscuro else QColor("#8a6210")
        col_sec = QColor("#c98be0") if oscuro else QColor("#6a2d8a")
        self._estructura = almacen.listar_estructura(self.combo_zona.currentData(), almacen_ids=self.almacen_id)
        for est in self._estructura:
            item_est = QTreeWidgetItem([f"🗄️ {est['nombre']}"])
            item_est.setData(0, Qt.ItemDataRole.UserRole, ("estanteria", est["id"]))
            item_est.setForeground(0, col_est)
            for balda in est["baldas"]:
                es_suelo = balda["numero"] == 0
                nombre_balda = tt("txt_hueco_suelo_corto", "Hueco de suelo") if es_suelo else tt(
                    "txt_balda_num", "Balda {n}").format(n=almacen.texto_balda(balda["numero"], est.get("estilo_baldas", "numero")))
                item_balda = QTreeWidgetItem([f"📚 {nombre_balda}"])
                item_balda.setData(0, Qt.ItemDataRole.UserRole, ("balda", balda["id"]))
                item_balda.setForeground(0, col_suelo if es_suelo else col_balda)
                for sec in balda["secciones"]:
                    # Las secciones implícitas (creadas solas al ubicar un
                    # material directamente en la balda, sin elegir sección)
                    # no se muestran aquí: para el usuario ese material está
                    # "en la balda", no en una sección que él haya creado.
                    if sec.get("implicita"):
                        continue
                    item_sec = QTreeWidgetItem([f"📦 {sec['nombre']}"])
                    item_sec.setData(0, Qt.ItemDataRole.UserRole, ("seccion", sec["id"]))
                    item_sec.setForeground(0, col_sec)
                    item_balda.addChild(item_sec)
                item_est.addChild(item_balda)
            self.arbol.addTopLevelItem(item_est)
        self.arbol.expandAll()

    def _seleccion(self):
        item = self.arbol.currentItem()
        if not item: return None, None
        return item.data(0, Qt.ItemDataRole.UserRole)

    def anadir_estanteria(self):
        zona_id = self.combo_zona.currentData()
        if zona_id is None:
            QMessageBox.information(self, tt("aviso", "Aviso"), tt("msg_crea_zona_primero", "Crea antes una zona para poder añadir estanterías.")); return
        dlg = DialogoNuevaEstanteria(self)
        if dlg.exec():
            nombre, num_baldas, hueco_suelo, num_secciones, estilo_baldas, estilo_secciones = dlg.get_data()
            if not nombre:
                QMessageBox.warning(self, tt("aviso", "Aviso"), tt("msg_nombre_obligatorio", "El nombre es obligatorio.")); return
            config_almacen.crear_estanteria(usuarios.SESION_ACTUAL, self.almacen_id, zona_id, dlg.get_datos())
            self.refrescar()

    def eliminar_estanteria(self):
        tipo, id_ = self._seleccion()
        if tipo != "estanteria":
            QMessageBox.information(self, tt("aviso", "Aviso"), tt("msg_seleccion_estanteria_requerida", "Selecciona una estantería.")); return
        if QMessageBox.question(self, tt("aviso", "Aviso"), tt("msg_confirmar_eliminar_estanteria", "¿Eliminar esta estantería y toda su estructura?")) != QMessageBox.StandardButton.Yes:
            return
        if config_almacen.eliminar_estanterias(usuarios.SESION_ACTUAL, self.almacen_id, [id_]):
            QMessageBox.warning(self, tt("aviso", "Aviso"), tt("msg_elemento_no_vacio", "No se puede eliminar: todavía contiene material ubicado."))
        self.refrescar()

    def anadir_balda(self):
        tipo, id_ = self._seleccion()
        estanteria_id = None
        item = self.arbol.currentItem()
        if tipo == "estanteria":
            estanteria_id = id_
        elif tipo == "balda":
            estanteria_id = item.parent().data(0, Qt.ItemDataRole.UserRole)[1]
        else:
            QMessageBox.information(self, tt("aviso", "Aviso"), tt("msg_seleccion_estanteria_requerida", "Selecciona una estantería.")); return
        config_almacen.anadir_baldas(usuarios.SESION_ACTUAL, self.almacen_id, [estanteria_id])
        self.refrescar()

    def eliminar_balda(self):
        tipo, id_ = self._seleccion()
        if tipo != "balda":
            QMessageBox.information(self, tt("aviso", "Aviso"), tt("msg_seleccion_balda_requerida", "Selecciona una balda.")); return
        if QMessageBox.question(self, tt("aviso", "Aviso"), tt("msg_confirmar_eliminar_balda", "¿Eliminar esta balda y sus secciones?")) != QMessageBox.StandardButton.Yes:
            return
        if config_almacen.eliminar_baldas(usuarios.SESION_ACTUAL, self.almacen_id, [id_]):
            QMessageBox.warning(self, tt("aviso", "Aviso"), tt("msg_elemento_no_vacio", "No se puede eliminar: todavía contiene material ubicado."))
        self.refrescar()

    def anadir_seccion(self):
        tipo, id_ = self._seleccion()
        if tipo != "balda":
            QMessageBox.information(self, tt("aviso", "Aviso"), tt("msg_seleccion_balda_requerida", "Selecciona una balda.")); return
        nombre, ok = QInputDialog.getText(self, tt("title_nueva_seccion", "Nueva sección"), tt("lbl_nombre_seccion", "Nombre de la sección"))
        if ok and nombre.strip():
            config_almacen.crear_seccion(usuarios.SESION_ACTUAL, self.almacen_id, id_, nombre)
            self.refrescar()

    def eliminar_seccion(self):
        tipo, id_ = self._seleccion()
        if tipo != "seccion":
            QMessageBox.information(self, tt("aviso", "Aviso"), tt("msg_seleccion_seccion_requerida", "Selecciona una sección.")); return
        if QMessageBox.question(self, tt("aviso", "Aviso"), tt("msg_confirmar_eliminar_seccion", "¿Eliminar esta sección?")) != QMessageBox.StandardButton.Yes:
            return
        try:
            config_almacen.eliminar_seccion(usuarios.SESION_ACTUAL, self.almacen_id, id_)
        except ValueError:
            QMessageBox.warning(self, tt("aviso", "Aviso"), tt("msg_elemento_no_vacio", "No se puede eliminar: todavía contiene material ubicado."))
        self.refrescar()

    def _mapa_baldas(self):
        """A partir de self._estructura (rellenada en refrescar), devuelve dos diccionarios:
        {balda_id: estanteria_id} y {balda_id: es_hueco_suelo}, para poder clasificar la
        selección múltiple del árbol sin volver a consultar la base de datos."""
        est_de_balda, es_suelo = {}, {}
        for est in self._estructura:
            for balda in est["baldas"]:
                est_de_balda[balda["id"]] = est["id"]
                es_suelo[balda["id"]] = balda["numero"] == 0
        return est_de_balda, es_suelo

    def _mostrar_menu_contextual(self, pos):
        items = self.arbol.selectedItems()
        if not items:
            return
        est_de_balda, es_suelo = self._mapa_baldas()
        ids_est, ids_balda, ids_suelo = set(), set(), set()
        estanterias_afectadas = set()
        for item in items:
            tipo, id_ = item.data(0, Qt.ItemDataRole.UserRole)
            if tipo == "estanteria":
                ids_est.add(id_)
                estanterias_afectadas.add(id_)
            elif tipo == "balda":
                estanterias_afectadas.add(est_de_balda.get(id_))
                (ids_suelo if es_suelo.get(id_) else ids_balda).add(id_)

        menu = QMenu(self)
        if len(ids_est) == 1:
            id_est = next(iter(ids_est))
            a = menu.addAction(tt("menu_editar_estanteria", "✏️ Editar estantería"))
            a.triggered.connect(lambda: self._editar_estanteria(id_est))
            menu.addSeparator()
        if ids_est:
            a = menu.addAction(tt("menu_borrar_estanterias", "🗑️ Borrar estanterías seleccionadas"))
            a.triggered.connect(lambda: self._borrar_estanterias_multiple(ids_est))
        if ids_balda:
            a = menu.addAction(tt("menu_borrar_baldas", "🗑️ Borrar baldas seleccionadas"))
            a.triggered.connect(lambda: self._borrar_baldas_multiple(ids_balda))
        if ids_suelo:
            a = menu.addAction(tt("menu_borrar_huecos_suelo", "🗑️ Borrar huecos de suelo seleccionados"))
            a.triggered.connect(lambda: self._borrar_baldas_multiple(ids_suelo))
        if estanterias_afectadas:
            if not menu.isEmpty():
                menu.addSeparator()
            a = menu.addAction(tt("menu_cambiar_a_numeros", "🔢 Cambiar baldas a números"))
            a.triggered.connect(lambda: self._cambiar_estilo_multiple(estanterias_afectadas, "numero"))
            a = menu.addAction(tt("menu_cambiar_a_letras", "🔤 Cambiar baldas a letras"))
            a.triggered.connect(lambda: self._cambiar_estilo_multiple(estanterias_afectadas, "letra"))
            menu.addSeparator()
            a = menu.addAction(tt("menu_anadir_baldas", "➕ Añadir balda a cada estantería seleccionada"))
            a.triggered.connect(lambda: self._anadir_baldas_multiple(estanterias_afectadas))
            a = menu.addAction(tt("menu_anadir_huecos_suelo", "➕ Añadir hueco de suelo a cada estantería seleccionada"))
            a.triggered.connect(lambda: self._anadir_huecos_suelo_multiple(estanterias_afectadas))
        if not menu.isEmpty():
            menu.exec(self.arbol.viewport().mapToGlobal(pos))

    def _editar_estanteria(self, estanteria_id):
        est = next((e for e in self._estructura if e["id"] == estanteria_id), None)
        if est is None:
            return
        dlg = DialogoNuevaEstanteria(self, estanteria=est)
        if dlg.exec():
            nombre, num_baldas, hueco_suelo, num_secciones, estilo_baldas, estilo_secciones = dlg.get_data()
            if not nombre:
                QMessageBox.warning(self, tt("aviso", "Aviso"), tt("msg_nombre_obligatorio", "El nombre es obligatorio.")); return
            no_borradas = config_almacen.editar_estanteria(usuarios.SESION_ACTUAL, self.almacen_id, estanteria_id,
                                                           dlg.get_datos())
            if no_borradas:
                QMessageBox.warning(self, tt("aviso", "Aviso"), tt(
                    "msg_baldas_no_borradas", "No se han podido quitar {n} balda(s): todavía contienen material ubicado.").format(n=no_borradas))
            self.refrescar()

    def _borrar_estanterias_multiple(self, ids):
        if QMessageBox.question(self, tt("aviso", "Aviso"), tt(
                "msg_confirmar_eliminar_estanterias", "¿Eliminar {n} estantería(s) y toda su estructura?").format(n=len(ids))) != QMessageBox.StandardButton.Yes:
            return
        fallidas = config_almacen.eliminar_estanterias(usuarios.SESION_ACTUAL, self.almacen_id, ids)
        if fallidas:
            QMessageBox.warning(self, tt("aviso", "Aviso"), tt(
                "msg_algunas_no_vacias", "{n} elemento(s) no se han podido borrar porque todavía contienen material ubicado.").format(n=fallidas))
        self.refrescar()

    def _borrar_baldas_multiple(self, ids):
        if QMessageBox.question(self, tt("aviso", "Aviso"), tt(
                "msg_confirmar_eliminar_baldas", "¿Eliminar {n} elemento(s) seleccionado(s) y sus secciones?").format(n=len(ids))) != QMessageBox.StandardButton.Yes:
            return
        fallidas = config_almacen.eliminar_baldas(usuarios.SESION_ACTUAL, self.almacen_id, ids)
        if fallidas:
            QMessageBox.warning(self, tt("aviso", "Aviso"), tt(
                "msg_algunas_no_vacias", "{n} elemento(s) no se han podido borrar porque todavía contienen material ubicado.").format(n=fallidas))
        self.refrescar()

    def _cambiar_estilo_multiple(self, estanteria_ids, estilo):
        config_almacen.cambiar_estilo(usuarios.SESION_ACTUAL, self.almacen_id, estanteria_ids, estilo)
        self.refrescar()

    def _anadir_baldas_multiple(self, estanteria_ids):
        config_almacen.anadir_baldas(usuarios.SESION_ACTUAL, self.almacen_id, estanteria_ids)
        self.refrescar()

    def _anadir_huecos_suelo_multiple(self, estanteria_ids):
        ya_existian = config_almacen.anadir_huecos_suelo(usuarios.SESION_ACTUAL, self.almacen_id, estanteria_ids)
        if ya_existian:
            QMessageBox.information(self, tt("aviso", "Aviso"), tt(
                "msg_huecos_suelo_ya_existian", "{n} estantería(s) ya tenían hueco de suelo y no se han modificado.").format(n=ya_existian))
        self.refrescar()


def _seccion_destino(seccion_id, balda_id):
    """Sección donde se ubica un material: la elegida o, si se deja "Sin
    sección", la implícita de la balda (se crea si hace falta, igual que desde
    el móvil). Así la sección siempre es opcional."""
    if seccion_id is not None: return seccion_id
    return almacen.seccion_para_balda(balda_id) if balda_id is not None else None


class DialogoSeleccionarUbicacion(QDialog):
    """Elige estantería/balda/sección de destino, sin más datos, para mover uno o varios materiales a la vez
    (dentro de [almacen_id]; para llevarlos a otro almacén está el traspaso)."""
    def __init__(self, parent=None, almacen_id=None):
        super().__init__(parent)
        self.almacen_id = almacenes.efectivo(almacen_id)
        self.setWindowTitle(tt("title_mover_material", "Mover a..."))
        self.resize(360, 200)
        l = QVBoxLayout()
        self.combo_estanteria = QComboBox(); self.combo_balda = QComboBox(); self.combo_seccion = QComboBox()
        l.addWidget(QLabel(tt("lbl_estanteria", "Estantería"))); l.addWidget(self.combo_estanteria)
        l.addWidget(QLabel(tt("lbl_balda", "Balda"))); l.addWidget(self.combo_balda)
        l.addWidget(QLabel(tt("lbl_seccion", "Sección"))); l.addWidget(self.combo_seccion)
        self._estructura = almacen.listar_estructura(almacen_ids=self.almacen_id)
        for est in self._estructura:
            self.combo_estanteria.addItem(est["nombre"], est["id"])
        self.combo_estanteria.currentIndexChanged.connect(self._actualizar_baldas)
        self.combo_balda.currentIndexChanged.connect(self._actualizar_secciones)
        self._actualizar_baldas()
        b = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        b.button(QDialogButtonBox.StandardButton.Ok).setText(t("btn_aceptar")); b.button(QDialogButtonBox.StandardButton.Cancel).setText(t("btn_cancelar"))
        b.accepted.connect(self._validar_aceptar); b.rejected.connect(self.reject)
        l.addWidget(b); self.setLayout(l)

    def _actualizar_baldas(self):
        self.combo_balda.clear()
        est_id = self.combo_estanteria.currentData()
        est = next((e for e in self._estructura if e["id"] == est_id), None)
        if est:
            for balda in est["baldas"]:
                nombre = tt("txt_hueco_suelo_corto", "Hueco de suelo") if balda["numero"] == 0 else tt(
                    "txt_balda_num", "Balda {n}").format(n=almacen.texto_balda(balda["numero"], est.get("estilo_baldas", "numero")))
                self.combo_balda.addItem(nombre, balda["id"])
        self._actualizar_secciones()

    def _actualizar_secciones(self):
        self.combo_seccion.clear()
        est_id = self.combo_estanteria.currentData()
        balda_id = self.combo_balda.currentData()
        est = next((e for e in self._estructura if e["id"] == est_id), None)
        if est:
            balda = next((b for b in est["baldas"] if b["id"] == balda_id), None)
            if balda:
                # La sección es opcional: "Sin sección" ubica el material en la
                # balda (ver _seccion_destino). Las implícitas, creadas solas
                # para eso, no se ofrecen como una sección más.
                self.combo_seccion.addItem(tt("lbl_sin_seccion", "Sin sección"), None)
                for sec in balda["secciones"]:
                    if sec.get("implicita"): continue
                    self.combo_seccion.addItem(sec["nombre"], sec["id"])

    def _validar_aceptar(self):
        if self.combo_balda.currentData() is None:
            QMessageBox.warning(self, tt("aviso", "Aviso"), tt("msg_selecciona_balda", "Selecciona una estantería y una balda.")); return
        self.accept()

    def get_seccion_id(self):
        return _seccion_destino(self.combo_seccion.currentData(), self.combo_balda.currentData())


class DialogoEditarMaterial(QDialog):
    """Alta/edición de un material del almacén, con ubicación y foto opcional. Las ubicaciones
    son las de su almacén ([almacen_id] en un alta; None = el principal)."""
    def __init__(self, parent=None, material=None, almacen_id=None):
        super().__init__(parent)
        self.almacen_id = almacenes.efectivo(material["almacen_id"] if material else almacen_id)
        self.material = material
        self.es_nuevo = material is None
        self.ruta_foto_seleccionada = ""
        self.foto_nombre_existente = material.get("foto") if material else None
        self.setWindowTitle(tt("title_nuevo_material", "Nuevo material") if self.es_nuevo else tt("title_editar_material", "Editar material"))
        self.resize(500, 800)
        l = QVBoxLayout()

        l.addWidget(QLabel(tt("lbl_codigo", "Código (opcional)")))
        self.campo_codigo = QLineEdit(material.get("codigo") or "" if material else "")
        l.addWidget(self.campo_codigo)

        l.addWidget(QLabel(tt("lbl_nombre_material", "Nombre del material")))
        self.campo_nombre = QLineEdit(material.get("nombre") or "" if material else "")
        l.addWidget(self.campo_nombre)

        l.addWidget(QLabel(tt("lbl_descripcion", "Descripción")))
        self.campo_desc = QTextEdit(material.get("descripcion") or "" if material else "")
        self.campo_desc.setMaximumHeight(70)
        l.addWidget(self.campo_desc)

        h_um = QHBoxLayout()
        v1 = QVBoxLayout(); v1.addWidget(QLabel(tt("lbl_unidad", "Unidad")))
        self.campo_unidad = QLineEdit(material.get("unidad") or "" if material else "")
        self.campo_unidad.setPlaceholderText(tt("ph_unidad", "ej. uds, m, kg..."))
        v1.addWidget(self.campo_unidad); h_um.addLayout(v1)
        v2 = QVBoxLayout(); v2.addWidget(QLabel(tt("lbl_stock_minimo", "Stock mínimo")))
        self.spin_minimo = QDoubleSpinBox(); self.spin_minimo.setRange(0, 999999); self.spin_minimo.setDecimals(2)
        self.spin_minimo.setValue(material.get("stock_minimo") or 0 if material else 0)
        v2.addWidget(self.spin_minimo); h_um.addLayout(v2)
        # Precio unitario (para el coste de los repuestos usados en los trabajos)
        v3 = QVBoxLayout(); v3.addWidget(QLabel(tt("lbl_precio_unitario", "Precio unitario") + f" ({consumos.moneda()})"))
        self.campo_precio = QLineEdit("" if not material or material.get("precio") is None else f"{material['precio']:g}".replace(".", ","))
        self.campo_precio.setPlaceholderText(tt("ph_precio", "sin precio"))
        if not usuarios.es_admin():
            self.campo_precio.setEnabled(False)
            self.campo_precio.setToolTip(tt("tt_precio_solo_admin", "Solo un administrador puede cambiar los precios."))
        v3.addWidget(self.campo_precio)
        if usuarios.es_admin():   # el precio solo lo ve y cambia un administrador
            h_um.addLayout(v3)
        l.addLayout(h_um)

        # Punto de pedido: hasta dónde se llena al pedir y en qué múltiplos se compra
        h_ped = QHBoxLayout()
        v4 = QVBoxLayout(); v4.addWidget(QLabel(tt("ped_lbl_objetivo", "Stock objetivo")))
        self.campo_objetivo = QLineEdit(self._texto_numero(material.get("stock_objetivo")) if material else "")
        self.campo_objetivo.setPlaceholderText(tt("ped_ph_objetivo", "vacío = mínimo × {factor}").format(
            factor=self._texto_numero(pedidos.factor_objetivo())))
        self.campo_objetivo.setToolTip(tt("ped_tt_objetivo", "Hasta cuánto se quiere llenar el artículo al pedirlo. Si lo dejas vacío se usa el stock mínimo multiplicado por el factor configurado en el almacén."))
        v4.addWidget(self.campo_objetivo); h_ped.addLayout(v4)
        v5 = QVBoxLayout(); v5.addWidget(QLabel(tt("ped_lbl_multiplo", "Múltiplo de pedido")))
        self.campo_multiplo = QLineEdit(self._texto_numero(material.get("multiplo_pedido")) if material else "")
        self.campo_multiplo.setPlaceholderText(tt("ped_ph_multiplo", "sin múltiplo"))
        self.campo_multiplo.setToolTip(tt("ped_tt_multiplo", "Si solo se compra en cajas o lotes (p. ej. de 10), escríbelo aquí: la cantidad sugerida se redondea hacia arriba a ese múltiplo."))
        v5.addWidget(self.campo_multiplo); h_ped.addLayout(v5)
        self.lbl_sugerida = QLabel(); self.lbl_sugerida.setWordWrap(True)
        # Todo lo de compras y pedidos (proveedores, precios, objetivo, múltiplo) solo
        # lo ven y usan los administradores: para el resto ni se muestra.
        if usuarios.es_admin():
            l.addLayout(h_ped)
            l.addWidget(self.lbl_sugerida)
        self.campo_objetivo.textChanged.connect(self._actualizar_sugerida)
        self.campo_multiplo.textChanged.connect(self._actualizar_sugerida)
        self.spin_minimo.valueChanged.connect(self._actualizar_sugerida)
        self.campo_unidad.textChanged.connect(self._actualizar_sugerida)

        # Proveedor habitual (el catálogo se gestiona desde el botón Proveedores)
        etiqueta_habitual = QLabel(tt("prov_lbl_habitual", "Proveedor habitual"))
        self.combo_proveedor = QComboBox()
        self.combo_proveedor.addItem(tt("prov_sin_proveedor", "— Sin proveedor —"), None)
        for prov in proveedores.listar_proveedores():
            self.combo_proveedor.addItem(prov["nombre"], prov["id"])
        if material and material.get("proveedor_id") is not None \
                and self.combo_proveedor.findData(material["proveedor_id"]) < 0:
            # Dato antiguo: el habitual es una contrata. Se muestra aparte para que guardar sin tocarlo no lo borre.
            vieja = proveedores.obtener_proveedor(material["proveedor_id"])
            if vieja is not None:
                self.combo_proveedor.addItem(tt("prov_txt_nombre_contrata", "{nombre} (contrata)").format(nombre=vieja["nombre"]), vieja["id"])
        if material and material.get("proveedor_id") is not None:
            idx = self.combo_proveedor.findData(material["proveedor_id"])
            if idx >= 0:
                self.combo_proveedor.setCurrentIndex(idx)
        self.combo_proveedor.currentIndexChanged.connect(self._actualizar_sugerida)     # el múltiplo de su tarifa
        if usuarios.es_admin():
            l.addWidget(etiqueta_habitual)
            l.addWidget(self.combo_proveedor)
        # Historial de precios por proveedor (solo administradores y con el artículo ya creado)
        if not self.es_nuevo and usuarios.es_admin():
            btn_precios = QPushButton(tt("prov_btn_precios", "💶 Precios por proveedor…"))
            btn_precios.clicked.connect(self._ver_precios_proveedor)
            l.addWidget(btn_precios)

        if self.es_nuevo:
            l.addWidget(QLabel(tt("lbl_stock_inicial", "Stock inicial")))
            self.spin_inicial = QDoubleSpinBox(); self.spin_inicial.setRange(0, 999999); self.spin_inicial.setDecimals(2)
            l.addWidget(self.spin_inicial)
            self.spin_inicial.valueChanged.connect(self._actualizar_sugerida)

        l.addWidget(QLabel(tt("lbl_ubicacion", "Ubicación")))
        self.combo_estanteria = QComboBox(); self.combo_balda = QComboBox(); self.combo_seccion = QComboBox()
        l.addWidget(QLabel(tt("lbl_estanteria", "Estantería"))); l.addWidget(self.combo_estanteria)
        l.addWidget(QLabel(tt("lbl_balda", "Balda"))); l.addWidget(self.combo_balda)
        l.addWidget(QLabel(tt("lbl_seccion", "Sección"))); l.addWidget(self.combo_seccion)
        self._estructura = almacen.listar_estructura(almacen_ids=self.almacen_id)
        self.combo_estanteria.addItem(tt("txt_sin_ubicacion", "— Sin ubicación —"), None)
        for est in self._estructura:
            self.combo_estanteria.addItem(est["nombre"], est["id"])
        self.combo_estanteria.currentIndexChanged.connect(self._actualizar_baldas)
        self.combo_balda.currentIndexChanged.connect(self._actualizar_secciones)
        self._actualizar_baldas()

        l.addWidget(QLabel(tt("lbl_foto_adjunta", "Foto adjunta")))
        self.lbl_preview = QLabel(tt("lbl_sin_foto", "Sin foto")); self.lbl_preview.setFixedSize(200, 150)
        self.lbl_preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_preview.setStyleSheet(_estilo_zona_arrastre())
        self.lbl_preview.setCursor(Qt.CursorShape.PointingHandCursor)
        self.lbl_preview.mousePressEvent = self._click_preview
        h_center = QHBoxLayout(); h_center.addWidget(self.lbl_preview); h_center.addStretch()
        l.addLayout(h_center)
        h_foto = QHBoxLayout()
        btn_cambiar = QPushButton(t("btn_cambiar_foto")); btn_cambiar.clicked.connect(self.seleccionar_foto)
        btn_borrar = QPushButton(t("btn_borrar_foto")); btn_borrar.clicked.connect(self.borrar_foto)
        h_foto.addWidget(btn_cambiar); h_foto.addWidget(btn_borrar)
        l.addLayout(h_foto)

        # Máquinas que llevan este artículo como repuesto (lo mismo que se
        # gestiona desde la pestaña Máquinas, pero desde el lado del artículo).
        # Un usuario solo de almacén no ve máquinas: la zona va en un contenedor que se le oculta
        self.zona_repuestos = QWidget()
        v_rep = QVBoxLayout(self.zona_repuestos); v_rep.setContentsMargins(0, 0, 0, 0)
        h_rep = QHBoxLayout()
        h_rep.addWidget(QLabel(tt("lbl_maquinas_del_material", "🔩 Se usa en las máquinas")), 1)
        for texto, tip, accion in (("➕", tt("btn_anadir_maquina_material", "Añadir máquina"), self._repuesto_anadir),
                                   ("✏️", tt("btn_editar_repuesto", "✏️ Cantidad"), self._repuesto_editar),
                                   ("🗑️", tt("btn_quitar_repuesto", "🗑️ Quitar"), self._repuesto_quitar)):
            b_rep = QPushButton(texto); b_rep.setFixedWidth(36); b_rep.setStyleSheet("padding: 0;")
            b_rep.setToolTip(tip); b_rep.clicked.connect(accion)
            h_rep.addWidget(b_rep)
        v_rep.addLayout(h_rep)
        self.lista_repuestos = QListWidget(); self.lista_repuestos.setMaximumHeight(90)
        self.lista_repuestos.itemDoubleClicked.connect(lambda _: self._repuesto_editar())
        v_rep.addWidget(self.lista_repuestos)
        l.addWidget(self.zona_repuestos)
        self.zona_repuestos.setVisible(not usuarios.es_solo_almacen())
        self._rutas_maquinas = maquinas.mapa_rutas_completas()
        self.repuestos = {mid: v for mid, v in (almacen.repuestos_de_material(material["id"]) if material else {}).items()
                          if mid in self._rutas_maquinas}
        self._pintar_repuestos()

        # Preselección de ubicación si estamos editando
        if material and material.get("seccion_id"):
            self._preseleccionar_ubicacion(material["seccion_id"])

        self._actualizar_preview_inicial()
        self._actualizar_sugerida()

        b = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        b.button(QDialogButtonBox.StandardButton.Ok).setText(t("btn_aceptar")); b.button(QDialogButtonBox.StandardButton.Cancel).setText(t("btn_cancelar"))
        b.accepted.connect(self._validar_aceptar); b.rejected.connect(self.reject)
        # El formulario es largo: va en una zona con scroll (los botones quedan fijos
        # abajo) para que en pantallas bajas no se aplaste y se solapen los controles.
        contenido = QWidget(); contenido.setLayout(l)
        scroll = QScrollArea(); scroll.setWidgetResizable(True); scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidget(contenido)
        externo = QVBoxLayout(); externo.addWidget(scroll, 1); externo.addWidget(b)
        self.setLayout(externo)

    @staticmethod
    def _texto_numero(valor):
        return "" if valor is None else f"{valor:g}".replace(".", ",")

    def _actualizar_sugerida(self, *_):
        """Avisa de cuánto se sugeriría pedir ahora con los valores del formulario."""
        stock = self.spin_inicial.value() if self.es_nuevo else (self.material.get("stock_actual") or 0)
        m = {"stock_actual": stock, "stock_minimo": self.spin_minimo.value(),
             "stock_objetivo": self.campo_objetivo.text(), "multiplo_pedido": self.campo_multiplo.text()}
        if pedidos.objetivo_efectivo(m) is None:
            texto = tt("ped_lbl_sin_calculo", "Sin stock mínimo ni objetivo: no se puede calcular qué pedir.")
        else:
            tarifa = compras.datos_tarifa(self.material["id"], self.combo_proveedor.currentData()) if self.material else {}
            n = pedidos.cantidad_sugerida(m, multiplo_tarifa=tarifa.get("multiplo"))
            if n > 0:
                texto = tt("ped_lbl_sugerida", "Con el stock actual se sugeriría pedir: {n} {unidad}").format(
                    n=self._texto_numero(n), unidad=self.campo_unidad.text().strip()).strip()
            else:
                texto = tt("ped_lbl_no_pedir", "Con el stock actual no hace falta pedir.")
        self.lbl_sugerida.setText(texto)

    def _ver_precios_proveedor(self):
        from .proveedores import DialogoPreciosProveedor
        DialogoPreciosProveedor(self, self.material).exec()
        # Si desde ahí se ha cambiado el precio del artículo, que la ficha no lo pise al guardar
        actual = almacen.obtener_material(self.material["id"]) or {}
        self.campo_precio.setText("" if actual.get("precio") is None else f"{actual['precio']:g}".replace(".", ","))

    def _pintar_repuestos(self):
        self.lista_repuestos.clear()
        for mid, (cantidad, notas) in sorted(self.repuestos.items(), key=lambda x: self._rutas_maquinas[x[0]].lower()):
            texto = f"{self._rutas_maquinas[mid]}  ×{cantidad:g}" + (f"  ({notas})" if notas else "")
            item = QListWidgetItem(texto); item.setData(Qt.ItemDataRole.UserRole, mid)
            self.lista_repuestos.addItem(item)
        if not self.repuestos:
            item = QListWidgetItem(tt("txt_sin_maquinas_material", "— En ninguna máquina —"))
            item.setFlags(Qt.ItemFlag.NoItemFlags)
            self.lista_repuestos.addItem(item)

    def _pedir_repuesto(self, maquina_id=None):
        """Diálogo pequeño: máquina (solo al añadir), cantidad que lleva y notas."""
        dlg = QDialog(self); dlg.setWindowTitle(tt("btn_anadir_maquina_material", "Añadir máquina"))
        form = QFormLayout(dlg)
        combo = QComboBox()
        if maquina_id is None:
            _poblar_combo_maquinas(combo)
            for mid in self.repuestos:  # las que ya lo llevan no se ofrecen
                combo.removeItem(combo.findData(mid))
            form.addRow(tt("lbl_maquina", "Máquina"), combo)
        else:
            form.addRow(QLabel(f"<b>{self._rutas_maquinas[maquina_id]}</b>"))
        cantidad = QDoubleSpinBox(); cantidad.setDecimals(2); cantidad.setRange(0.01, 99999)
        cant0, notas0 = self.repuestos.get(maquina_id, (1, ""))
        cantidad.setValue(float(cant0))
        form.addRow(tt("lbl_cantidad_montada", "Cantidad que lleva:"), cantidad)
        notas = QLineEdit(notas0); notas.setPlaceholderText(tt("ph_notas_repuesto", "Opcional, p. ej. «lado motor»"))
        form.addRow(tt("lbl_notas", "Notas"), notas)
        b = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        b.button(QDialogButtonBox.StandardButton.Ok).setText(t("btn_aceptar")); b.button(QDialogButtonBox.StandardButton.Cancel).setText(t("btn_cancelar"))
        b.accepted.connect(dlg.accept); b.rejected.connect(dlg.reject)
        form.addRow(b)
        self._dlg_repuesto = dlg  # para las pruebas
        if not dlg.exec():
            return
        mid = maquina_id if maquina_id is not None else combo.currentData()
        if mid is None:
            return
        self.repuestos[mid] = (cantidad.value(), notas.text().strip())
        self._pintar_repuestos()

    def _repuesto_actual(self):
        item = self.lista_repuestos.currentItem()
        return item.data(Qt.ItemDataRole.UserRole) if item else None

    def _repuesto_anadir(self):
        self._pedir_repuesto()

    def _repuesto_editar(self):
        mid = self._repuesto_actual()
        if mid is not None:
            self._pedir_repuesto(mid)

    def _repuesto_quitar(self):
        mid = self._repuesto_actual()
        if mid is not None:
            self.repuestos.pop(mid, None)
            self._pintar_repuestos()

    def _actualizar_baldas(self):
        self.combo_balda.clear()
        est_id = self.combo_estanteria.currentData()
        est = next((e for e in self._estructura if e["id"] == est_id), None)
        if est:
            for balda in est["baldas"]:
                nombre = tt("txt_hueco_suelo_corto", "Hueco de suelo") if balda["numero"] == 0 else tt(
                    "txt_balda_num", "Balda {n}").format(n=almacen.texto_balda(balda["numero"], est.get("estilo_baldas", "numero")))
                self.combo_balda.addItem(nombre, balda["id"])
        self._actualizar_secciones()

    def _actualizar_secciones(self):
        self.combo_seccion.clear()
        est_id = self.combo_estanteria.currentData()
        balda_id = self.combo_balda.currentData()
        est = next((e for e in self._estructura if e["id"] == est_id), None)
        if est:
            balda = next((b for b in est["baldas"] if b["id"] == balda_id), None)
            if balda:
                # La sección es opcional: "Sin sección" ubica el material en la
                # balda (ver _seccion_destino). Las implícitas, creadas solas
                # para eso, no se ofrecen como una sección más.
                self.combo_seccion.addItem(tt("lbl_sin_seccion", "Sin sección"), None)
                for sec in balda["secciones"]:
                    if sec.get("implicita"): continue
                    self.combo_seccion.addItem(sec["nombre"], sec["id"])

    def _preseleccionar_ubicacion(self, seccion_id):
        for est in self._estructura:
            for balda in est["baldas"]:
                for sec in balda["secciones"]:
                    if sec["id"] == seccion_id:
                        idx_est = self.combo_estanteria.findData(est["id"])
                        if idx_est >= 0: self.combo_estanteria.setCurrentIndex(idx_est)
                        idx_balda = self.combo_balda.findData(balda["id"])
                        if idx_balda >= 0: self.combo_balda.setCurrentIndex(idx_balda)
                        idx_sec = self.combo_seccion.findData(sec["id"])
                        if idx_sec >= 0: self.combo_seccion.setCurrentIndex(idx_sec)
                        return

    def _actualizar_preview_inicial(self):
        if self.foto_nombre_existente:
            carpeta_fotos = self.parent().carpeta_fotos if self.parent() else ""
            ruta = os.path.join(carpeta_fotos, self.foto_nombre_existente)
            if os.path.exists(ruta):
                self.ruta_foto_seleccionada = ruta
                self._refrescar_preview()

    def _refrescar_preview(self):
        if self.ruta_foto_seleccionada and os.path.exists(self.ruta_foto_seleccionada):
            pix = pixmap_de(self.ruta_foto_seleccionada)
            if not pix.isNull():
                self.lbl_preview.setPixmap(pix.scaled(self.lbl_preview.size(), Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
                self.lbl_preview.setStyleSheet("border: 2px solid #3daee9; background-color: #000;")
        else:
            self.lbl_preview.setPixmap(QPixmap()); self.lbl_preview.setText(tt("lbl_sin_foto", "Sin foto"))
            self.lbl_preview.setStyleSheet(_estilo_zona_arrastre())

    def seleccionar_foto(self):
        dlg = DialogoSelectorFoto(self)
        if dlg.exec() and dlg.selectedFiles():
            self.ruta_foto_seleccionada = dlg.selectedFiles()[0]
            self._refrescar_preview()

    def borrar_foto(self):
        self.ruta_foto_seleccionada = ""
        self.foto_nombre_existente = None
        self._refrescar_preview()

    def _click_preview(self, event):
        """Si ya hay foto la abre en grande (igual que en los trabajos); si no
        hay ninguna, abre directamente el selector de fichero."""
        if self.ruta_foto_seleccionada and os.path.exists(self.ruta_foto_seleccionada):
            VisorFoto(self.ruta_foto_seleccionada, self).exec()
        else:
            self.seleccionar_foto()

    def _validar_aceptar(self):
        if not self.campo_nombre.text().strip():
            QMessageBox.warning(self, tt("aviso", "Aviso"), tt("msg_nombre_material_obligatorio", "El nombre del material es obligatorio."))
            return
        # Avisar si ya hay otro artículo con el mismo código o un nombre muy
        # parecido (al editar, solo si cambia alguno de los dos).
        codigo, nombre = self.campo_codigo.text().strip(), self.campo_nombre.text().strip()
        cambia = self.es_nuevo or codigo != (self.material.get("codigo") or "") or nombre != self.material["nombre"]
        parecidos = almacen.materiales_parecidos(codigo, nombre, None if self.es_nuevo else self.material["id"]) if cambia else []
        if parecidos:
            ubicacion = getattr(self.parent(), "_texto_ubicacion", None)
            def linea(m):
                texto = f"[{m['codigo']}] {m['nombre']}" if m["codigo"] else m["nombre"]
                donde = ubicacion(m["seccion_id"]) if ubicacion and m["seccion_id"] else ""
                return f"  • {texto}" + (f" — {donde}" if donde else "")
            r = QMessageBox.question(
                self, tt("title_material_parecido", "Artículo parecido"),
                tt("msg_material_parecido", "Ya hay artículos con el mismo código o un nombre igual o muy parecido:\n\n{lista}\n\n¿Guardar igualmente?").format(
                    lista="\n".join(linea(m) for m in parecidos[:10])),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No)
            if r != QMessageBox.StandardButton.Yes:
                return
        self.accept()

    def get_data(self):
        return {
            "codigo": self.campo_codigo.text().strip(),
            "nombre": self.campo_nombre.text().strip(),
            "descripcion": self.campo_desc.toPlainText().strip(),
            "unidad": self.campo_unidad.text().strip(),
            "stock_minimo": self.spin_minimo.value(),
            "precio": consumos.numero(self.campo_precio.text()),
            "proveedor_id": self.combo_proveedor.currentData(),
            "stock_objetivo": self.campo_objetivo.text().strip(),
            "multiplo_pedido": self.campo_multiplo.text().strip(),
            "stock_inicial": self.spin_inicial.value() if self.es_nuevo else 0,
            "seccion_id": _seccion_destino(self.combo_seccion.currentData(), self.combo_balda.currentData()),
            "ruta_foto_seleccionada": self.ruta_foto_seleccionada,
            "foto_nombre_existente": self.foto_nombre_existente,
            "repuestos": dict(self.repuestos),
        }


class DialogoMovimientoStock(QDialog):
    """Registro rápido de una entrada o salida de stock para un material."""
    def __init__(self, parent=None, material=None, tipo="entrada"):
        super().__init__(parent)
        self.tipo = tipo
        titulo = tt("title_entrada_stock", "Entrada de stock") if tipo == "entrada" else tt("title_salida_stock", "Salida de stock")
        self.setWindowTitle(titulo)
        self.resize(380, 260)
        l = QVBoxLayout()
        info = QLabel(f"<b>{material['nombre']}</b><br>{tt('lbl_stock_actual', 'Stock actual')}: {material['stock_actual']} {material.get('unidad') or ''}")
        info.setWordWrap(True)
        l.addWidget(info)
        l.addWidget(QLabel(tt("lbl_cantidad", "Cantidad")))
        self.spin_cantidad = QDoubleSpinBox(); self.spin_cantidad.setRange(0.01, 999999); self.spin_cantidad.setDecimals(2); self.spin_cantidad.setValue(1)
        l.addWidget(self.spin_cantidad)
        l.addWidget(QLabel(tt("lbl_motivo", "Motivo (opcional)")))
        self.campo_motivo = QLineEdit()
        ph = tt("ph_motivo_entrada", "ej. Compra, devolución...") if tipo == "entrada" else tt("ph_motivo_salida", "ej. Usado en trabajo...")
        self.campo_motivo.setPlaceholderText(ph)
        l.addWidget(self.campo_motivo)

        # En una entrada, un administrador puede apuntar a quién se compró y a cuánto:
        # queda en el historial de precios del artículo.
        self.combo_proveedor = None
        self.campo_precio_compra = None
        if tipo == "entrada" and usuarios.es_admin():
            self.resize(380, 360)
            l.addWidget(QLabel(tt("prov_lbl_comprado_a", "Comprado a (opcional)")))
            self.combo_proveedor = QComboBox()
            self.combo_proveedor.addItem(tt("prov_sin_proveedor", "— Sin proveedor —"), None)
            for prov in proveedores.listar_proveedores():
                self.combo_proveedor.addItem(prov["nombre"], prov["id"])
            if material.get("proveedor_id") is not None:
                idx = self.combo_proveedor.findData(material["proveedor_id"])
                if idx >= 0:
                    self.combo_proveedor.setCurrentIndex(idx)
            l.addWidget(self.combo_proveedor)
            l.addWidget(QLabel(tt("prov_lbl_precio_compra", "Precio unitario de esta compra") + f" ({consumos.moneda()})"))
            self.campo_precio_compra = QLineEdit()
            self.campo_precio_compra.setPlaceholderText(tt("ph_precio", "sin precio"))
            l.addWidget(self.campo_precio_compra)
        b = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        b.button(QDialogButtonBox.StandardButton.Ok).setText(t("btn_aceptar")); b.button(QDialogButtonBox.StandardButton.Cancel).setText(t("btn_cancelar"))
        b.accepted.connect(self.accept); b.rejected.connect(self.reject)
        l.addWidget(b); self.setLayout(l)

    def get_data(self):
        return self.spin_cantidad.value(), self.campo_motivo.text().strip()

    def get_compra(self):
        """(proveedor_id, precio) de la compra; (None, None) si no se indicó proveedor."""
        if self.combo_proveedor is None or self.combo_proveedor.currentData() is None:
            return None, None
        precio = consumos.numero(self.campo_precio_compra.text()) if self.campo_precio_compra else None
        return self.combo_proveedor.currentData(), precio


class DialogoHistorialAlmacen(QDialog):
    """Todos los movimientos del almacén seguidos, del más reciente al más
    antiguo (entradas, salidas y traslados), sin tener que ir artículo por
    artículo. Con filtro por tipo y búsqueda por artículo, usuario o motivo.
    Doble clic en una fila: `al_elegir_material(material_id)`."""
    COLUMNAS = ("hdr_fecha", "hdr_codigo", "hdr_material", "hdr_movimiento", "hdr_cantidad", "hdr_detalle", "hdr_usuario")

    def __init__(self, parent=None, al_elegir_material=None):
        super().__init__(parent)
        self.al_elegir_material = al_elegir_material
        self.setWindowTitle(tt("title_historial_almacen", "Historial de movimientos del almacén"))
        self.resize(1100, 620)
        l = QVBoxLayout(self)
        filtros = QHBoxLayout()
        self.buscar = QLineEdit(); self.buscar.setPlaceholderText(tt("ph_buscar_movimientos", "Buscar artículo, usuario o motivo..."))
        self.buscar.textChanged.connect(self._filtrar)
        self.combo_tipo = QComboBox()
        for clave, defecto, tipo in (("filtro_todos", "Todos", None), ("txt_entradas", "Entradas", "entrada"),
                                     ("txt_salidas", "Salidas", "salida"), ("txt_traslados", "Traslados", "traslado")):
            self.combo_tipo.addItem(tt(clave, defecto), tipo)
        self.combo_tipo.currentIndexChanged.connect(self._filtrar)
        filtros.addWidget(self.buscar, 1); filtros.addWidget(QLabel(tt("lbl_tipo_movimiento", "Tipo") + ":")); filtros.addWidget(self.combo_tipo)
        l.addLayout(filtros)

        self.tabla = QTableWidget(0, len(self.COLUMNAS))
        self.tabla.setHorizontalHeaderLabels([tt(c, c) for c in self.COLUMNAS])
        self.tabla.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.tabla.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.tabla.verticalHeader().setVisible(False)
        self.tabla.itemDoubleClicked.connect(self._doble_clic)
        l.addWidget(self.tabla)

        pie = QHBoxLayout()
        self.lbl_total = QLabel(); pie.addWidget(self.lbl_total); pie.addStretch()
        btn_cerrar = QPushButton(t("btn_cerrar")); btn_cerrar.clicked.connect(self.accept); pie.addWidget(btn_cerrar)
        l.addLayout(pie)

        # Los de los almacenes que se ven desde la sede elegida en la ventana principal
        sede = parent.sede_filtro() if hasattr(parent, "sede_filtro") else None
        self.sede = sede
        self._filtrar()

    def _filtrar(self):
        """Lo calcula el núcleo (ficha_stock.historial_almacen), igual que MantPro Web."""
        from ...nucleo import ficha_stock
        filas = ficha_stock.historial_almacen(self.sede, self.combo_tipo.currentData(), self.buscar.text())
        self.tabla.setRowCount(len(filas))
        colores = {"entrada": QColor("#27ae60"), "salida": QColor("#d35400")}
        claves = ("fecha", "codigo", "material", "movimiento", "cantidad", "detalle", "usuario")
        for i, f in enumerate(filas):
            for j, clave in enumerate(claves):
                texto = f[clave]
                item = QTableWidgetItem(texto)
                item.setData(Qt.ItemDataRole.UserRole, f["material_id"])
                if texto and j in (2, 5):
                    item.setToolTip(texto)  # nombre o traslado largos, completos al pasar el ratón
                if j == 4 and f["tipo"] in colores:
                    item.setForeground(colores[f["tipo"]])
                    item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                self.tabla.setItem(i, j, item)
        self.tabla.resizeColumnsToContents()
        cab = self.tabla.horizontalHeader()
        cab.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        cab.setSectionResizeMode(5, QHeaderView.ResizeMode.Stretch)
        self.lbl_total.setText(tt("msg_n_movimientos", "{n} movimientos").format(n=len(filas)))

    def _doble_clic(self, item):
        if self.al_elegir_material:
            self.al_elegir_material(item.data(Qt.ItemDataRole.UserRole))
            self.accept()


class DialogoExportarStock(QDialog):
    """Elige formato (PDF/CSV/Excel) y alcance (todo, una zona o una estantería)
    para exportar el stock de almacén."""
    def __init__(self, parent=None, zona_inicial=None, opcion_en_minimo=False, almacen_id=None):
        super().__init__(parent)
        self.almacen_id = almacenes.efectivo(almacen_id)
        self.setWindowTitle(tt("title_exportar_stock", "Exportar stock de almacén"))
        self.chk_en_minimo = None
        l = QVBoxLayout()

        g_formato = QGroupBox(tt("lbl_formato", "Formato"))
        h = QHBoxLayout(g_formato)
        self.rb_pdf = QRadioButton("PDF"); self.rb_csv = QRadioButton("CSV"); self.rb_excel = QRadioButton("Excel")  # i18n: fijo (nombre de formato)
        self.rb_pdf.setChecked(True)
        for rb in (self.rb_pdf, self.rb_csv, self.rb_excel): h.addWidget(rb)
        l.addWidget(g_formato)

        g_alcance = QGroupBox(tt("lbl_que_exportar", "Qué exportar"))
        f = QFormLayout(g_alcance)
        self.combo_zona = QComboBox()
        self.combo_zona.addItem(tt("txt_todas_zonas", "Todas las zonas"), None)
        for zona in almacen.listar_zonas(self.almacen_id):
            self.combo_zona.addItem(zona["nombre"], zona["id"])
        idx = self.combo_zona.findData(zona_inicial)
        self.combo_zona.setCurrentIndex(idx if idx >= 0 else 0)
        self.combo_estanteria = QComboBox()
        self.combo_zona.currentIndexChanged.connect(self._cargar_estanterias)
        f.addRow(tt("lbl_zona", "Zona") + ":", self.combo_zona)
        f.addRow(tt("lbl_estanteria", "Estantería") + ":", self.combo_estanteria)
        l.addWidget(g_alcance)
        self._cargar_estanterias()
        if opcion_en_minimo:
            # Exportar el stock bajo mínimo: con o sin los que están justo en el mínimo
            self.chk_en_minimo = QCheckBox(tt("chk_incluir_en_minimo", "Incluir los artículos que están justo en el mínimo"))
            self.chk_en_minimo.setChecked(True)
            l.addWidget(self.chk_en_minimo)

        b = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        b.button(QDialogButtonBox.StandardButton.Ok).setText(tt("btn_exportar", "Exportar"))
        b.button(QDialogButtonBox.StandardButton.Cancel).setText(t("btn_cancelar"))
        b.accepted.connect(self.accept); b.rejected.connect(self.reject)
        l.addWidget(b); self.setLayout(l)

    def incluir_en_minimo(self):
        return self.chk_en_minimo is not None and self.chk_en_minimo.isChecked()

    def _cargar_estanterias(self):
        self.combo_estanteria.clear()
        self.combo_estanteria.addItem(tt("txt_todas_estanterias", "Todas las estanterías"), None)
        for est in almacen.listar_estructura(self.combo_zona.currentData(), almacen_ids=self.almacen_id):
            self.combo_estanteria.addItem(est["nombre"], est["id"])

    def get_data(self):
        formato = "pdf" if self.rb_pdf.isChecked() else ("csv" if self.rb_csv.isChecked() else "xlsx")
        zona_id = self.combo_zona.currentData()
        est_id = self.combo_estanteria.currentData()
        if est_id is not None:
            ambito = self.combo_estanteria.currentText()
            if zona_id is not None:
                ambito = f"{self.combo_zona.currentText()} · {ambito}"
        elif zona_id is not None:
            ambito = self.combo_zona.currentText()
        else:
            ambito = None
        return formato, zona_id, est_id, ambito
