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

"""Almacén → Proveedores: alta, edición y baja de los proveedores del almacén
(nombre, contacto, teléfono, correo y notas). El proveedor habitual de cada
artículo se elige en la ficha del artículo."""

from PyQt6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton, QTableWidget,
                             QTableWidgetItem, QHeaderView, QAbstractItemView, QDialogButtonBox, QMessageBox,
                             QTextEdit, QSpinBox, QCheckBox)
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor

from ...idiomas import t
from ..comun import tt
from ...nucleo import ficha_proveedores, proveedores, usuarios


def texto_error(codigo):
    """Mensaje traducido de un código de error del núcleo de proveedores."""
    if codigo == "nombre_obligatorio":
        return tt("prov_msg_nombre_obligatorio", "El nombre del proveedor es obligatorio.")
    if codigo == "repetido":
        return tt("prov_msg_repetido", "Ya existe un proveedor con ese nombre.")
    return tt("prov_msg_no_existe", "El proveedor ya no existe.")


class DialogoEditarProveedor(QDialog):
    """Alta o edición de un proveedor."""
    def __init__(self, parent=None, proveedor=None):
        super().__init__(parent)
        self.setWindowTitle(tt("prov_title_editar", "Editar proveedor") if proveedor
                            else tt("prov_title_nuevo", "Nuevo proveedor"))
        self.resize(420, 520)
        l = QVBoxLayout()
        proveedor = proveedor or {}

        def campo(clave_texto, texto, valor):
            l.addWidget(QLabel(tt(clave_texto, texto)))
            c = QLineEdit(valor or "")
            l.addWidget(c)
            return c

        self.campo_nombre = campo("prov_lbl_nombre", "Nombre del proveedor", proveedor.get("nombre"))
        self.campo_contacto = campo("prov_lbl_contacto", "Persona de contacto", proveedor.get("contacto"))
        self.campo_telefono = campo("prov_lbl_telefono", "Teléfono", proveedor.get("telefono"))
        self.campo_correo = campo("prov_lbl_correo", "Correo electrónico", proveedor.get("correo"))
        # Plazo de entrega habitual: pasado ese plazo desde que se envía, un pedido sin llegar sale «con retraso»
        l.addWidget(QLabel(tt("prov_lbl_plazo", "Plazo de entrega habitual (días)")))
        self.campo_plazo = QSpinBox()
        self.campo_plazo.setRange(0, proveedores.PLAZO_MAX)
        self.campo_plazo.setSpecialValueText(tt("prov_sin_plazo", "Sin plazo"))
        self.campo_plazo.setValue(proveedor.get("plazo_entrega") or 0)
        self.campo_plazo.setToolTip(tt("prov_tip_plazo", "Si un pedido enviado no ha llegado entero pasados estos días, MantPro avisa de que va con retraso."))
        l.addWidget(self.campo_plazo)
        # Contrata externa: se podrá marcar como la que hizo un trabajo
        self.chk_contrata = QCheckBox(tt("prov_lbl_es_contrata", "Hace trabajos (contrata)"))
        self.chk_contrata.setChecked(bool(proveedor.get("es_contrata")))
        l.addWidget(self.chk_contrata)
        self.campo_especialidad = campo("prov_lbl_especialidad", "Especialidad (oficio)", proveedor.get("especialidad"))
        self.campo_especialidad.setPlaceholderText(tt("prov_ph_especialidad", "p. ej. Electricidad, Fontanería"))
        self.campo_especialidad.setEnabled(self.chk_contrata.isChecked())
        self.chk_contrata.toggled.connect(self.campo_especialidad.setEnabled)
        l.addWidget(QLabel(tt("prov_lbl_nota", "Notas")))
        self.campo_nota = QTextEdit(proveedor.get("nota") or "")
        self.campo_nota.setAcceptRichText(False)
        l.addWidget(self.campo_nota)

        b = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        b.button(QDialogButtonBox.StandardButton.Ok).setText(t("btn_aceptar"))
        b.button(QDialogButtonBox.StandardButton.Cancel).setText(t("btn_cancelar"))
        b.accepted.connect(self._validar); b.rejected.connect(self.reject)
        l.addWidget(b)
        self.setLayout(l)

    def _validar(self):
        if not self.campo_nombre.text().strip():
            QMessageBox.warning(self, tt("aviso", "Aviso"), texto_error("nombre_obligatorio"))
            return
        self.accept()

    def get_data(self):
        return {"nombre": self.campo_nombre.text().strip(), "contacto": self.campo_contacto.text().strip(),
                "telefono": self.campo_telefono.text().strip(), "correo": self.campo_correo.text().strip(),
                "nota": self.campo_nota.toPlainText().strip(), "plazo_entrega": self.campo_plazo.value() or None,
                "es_contrata": self.chk_contrata.isChecked(),
                "especialidad": self.campo_especialidad.text().strip() if self.chk_contrata.isChecked() else ""}


class DialogoProveedores(QDialog):
    """Lista de proveedores del almacén con sus botones de alta, edición y baja."""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tt("prov_title", "Proveedores"))
        self.resize(760, 460)
        l = QVBoxLayout()

        self.tabla = QTableWidget(0, 6)
        self.tabla.setHorizontalHeaderLabels([
            tt("prov_hdr_nombre", "PROVEEDOR"), tt("prov_hdr_contacto", "CONTACTO"),
            tt("prov_hdr_telefono", "TELÉFONO"), tt("prov_hdr_correo", "CORREO"),
            tt("prov_hdr_articulos", "ARTÍCULOS"), tt("prov_hdr_contrata", "CONTRATA")])
        cab = self.tabla.horizontalHeader()
        cab.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        cab.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        cab.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        self.tabla.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.tabla.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.tabla.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.tabla.setAlternatingRowColors(True)
        self.tabla.itemDoubleClicked.connect(lambda _: self.editar())
        l.addWidget(self.tabla)

        self.lbl_vacio = QLabel(tt("prov_vacio", "Aún no hay proveedores. Pulsa «Nuevo proveedor» para añadir el primero."))
        self.lbl_vacio.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_vacio.setWordWrap(True)
        l.addWidget(self.lbl_vacio)

        h = QHBoxLayout()
        btn_nuevo = QPushButton(tt("prov_btn_nuevo", "➕ Nuevo proveedor")); btn_nuevo.clicked.connect(self.nuevo)
        btn_editar = QPushButton(tt("prov_btn_editar", "✏️ Editar")); btn_editar.clicked.connect(self.editar)
        btn_borrar = QPushButton(tt("prov_btn_borrar", "🗑️ Borrar")); btn_borrar.clicked.connect(self.borrar)
        btn_tarifa = QPushButton(tt("tar_btn_importar", "📥 Importar tarifa…")); btn_tarifa.clicked.connect(self.importar_tarifa)
        btn_tarifa.setToolTip(tt("tar_tt_importar", "Cargar la tarifa de precios del proveedor seleccionado desde un Excel o CSV."))
        self.btn_contrata = QPushButton(tt("prov_btn_contrata", "📑 Documentos y trabajos…")); self.btn_contrata.clicked.connect(self.abrir_contrata)
        self.btn_contrata.setEnabled(False)
        self.tabla.itemSelectionChanged.connect(self._botones)
        for b in (btn_nuevo, btn_editar, btn_borrar, btn_tarifa, self.btn_contrata):
            h.addWidget(b)
        h.addStretch()
        btn_cerrar = QPushButton(t("btn_cerrar")); btn_cerrar.clicked.connect(self.accept)
        h.addWidget(btn_cerrar)
        l.addLayout(h)
        self.setLayout(l)
        self.refrescar()

    def refrescar(self, seleccionar_id=None):
        lista = ficha_proveedores.lista()          # lo mismo que la web
        estado = {c["id"]: c for c in proveedores.listar_contratas()}      # con «caducada» y «por_vencer»
        self.tabla.setRowCount(len(lista))
        for fila, p in enumerate(lista):
            c = estado.get(p["id"])
            texto_contrata, aviso = "", ""
            if p.get("es_contrata"):
                texto_contrata = p.get("especialidad") or tt("prov_txt_es_contrata", "Sí")
                if c and c["caducada"]:
                    texto_contrata, aviso = "⚠ " + texto_contrata, tt("prov_tt_doc_caducada", "⚠ Tiene documentación caducada")
                elif c and c["por_vencer"]:
                    texto_contrata, aviso = "⚠ " + texto_contrata, tt("prov_tt_doc_por_vencer", "⚠ Tiene documentación a punto de vencer")
            for col, valor in enumerate((p["nombre"], p["contacto"], p["telefono"], p["correo"], str(p["articulos"]), texto_contrata)):
                item = QTableWidgetItem(valor)
                if col == 0:
                    item.setData(Qt.ItemDataRole.UserRole, p["id"])
                    item.setData(Qt.ItemDataRole.UserRole + 1, bool(p.get("es_contrata")))
                if col == 4:
                    item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                if col == 5 and aviso:
                    item.setToolTip(aviso)
                    item.setForeground(QColor("#c0392b" if c["caducada"] else "#e67e22"))
                self.tabla.setItem(fila, col, item)
            if p["id"] == seleccionar_id:
                self.tabla.selectRow(fila)
        self.tabla.setVisible(bool(lista))
        self.lbl_vacio.setVisible(not lista)
        self._botones()

    def _botones(self):
        """«Documentos y trabajos» solo para una contrata."""
        fila = self.tabla.currentRow()
        item = self.tabla.item(fila, 0) if fila >= 0 else None
        self.btn_contrata.setEnabled(bool(item is not None and item.data(Qt.ItemDataRole.UserRole + 1)))

    def abrir_contrata(self):
        proveedor_id = self._seleccionado()
        if proveedor_id is None:
            self._avisar_seleccion(); return
        if not usuarios.es_admin() or not (proveedores.obtener_proveedor(proveedor_id) or {}).get("es_contrata"):
            return
        from .contratas import DialogoContrata, _padre
        DialogoContrata(_padre(self), proveedor_id).exec()
        self.refrescar(proveedor_id)

    def _seleccionado(self):
        fila = self.tabla.currentRow()
        item = self.tabla.item(fila, 0) if fila >= 0 else None
        return item.data(Qt.ItemDataRole.UserRole) if item else None

    def _avisar_seleccion(self):
        QMessageBox.information(self, tt("aviso", "Aviso"),
                                tt("prov_msg_sin_seleccion", "Selecciona un proveedor de la lista."))

    def nuevo(self):
        dlg = DialogoEditarProveedor(self)
        if not dlg.exec():
            return
        try:   # lo hace el núcleo, igual que la web
            proveedor_id = ficha_proveedores.guardar(usuarios.SESION_ACTUAL, None, dlg.get_data())
        except ValueError as e:
            QMessageBox.warning(self, tt("aviso", "Aviso"), texto_error(str(e)))
            return
        self.refrescar(proveedor_id)

    def editar(self):
        proveedor_id = self._seleccionado()
        if proveedor_id is None:
            self._avisar_seleccion(); return
        dlg = DialogoEditarProveedor(self, proveedores.obtener_proveedor(proveedor_id))
        if not dlg.exec():
            return
        try:
            ficha_proveedores.guardar(usuarios.SESION_ACTUAL, proveedor_id, dlg.get_data())
        except ValueError as e:
            QMessageBox.warning(self, tt("aviso", "Aviso"), texto_error(str(e)))
        self.refrescar(proveedor_id)

    def importar_tarifa(self):
        proveedor_id = self._seleccionado()
        if proveedor_id is None:
            self._avisar_seleccion(); return
        from .tarifas import DialogoImportarTarifa
        DialogoImportarTarifa(self, proveedor_id).exec()
        self.refrescar(proveedor_id)

    def borrar(self):
        proveedor_id = self._seleccionado()
        if proveedor_id is None:
            self._avisar_seleccion(); return
        p = proveedores.obtener_proveedor(proveedor_id)
        if p is None:
            self.refrescar(); return
        if p["articulos"]:
            texto = tt("prov_msg_confirmar_borrar_con_articulos",
                       "¿Borrar al proveedor «{nombre}»? Es el proveedor habitual de {n} artículos, que se quedarán sin proveedor habitual.").format(
                nombre=p["nombre"], n=p["articulos"])
        else:
            texto = tt("prov_msg_confirmar_borrar", "¿Borrar al proveedor «{nombre}»?").format(nombre=p["nombre"])
        if QMessageBox.question(self, tt("aviso", "Aviso"), texto) != QMessageBox.StandardButton.Yes:
            return
        try:
            ficha_proveedores.borrar(usuarios.SESION_ACTUAL, proveedor_id)
        except ValueError as e:
            QMessageBox.warning(self, tt("aviso", "Aviso"), texto_error(str(e)))
        self.refrescar()


# ------------------------------------------------- precios por proveedor

def _qdate_formato():
    from ... import idiomas
    return {"eu": "yyyy/MM/dd", "de": "dd.MM.yyyy"}.get(idiomas.get_idioma(), "dd/MM/yyyy")


class DialogoApuntarPrecio(QDialog):
    """Apunta a mano un precio (una oferta o una compra) de un artículo a un proveedor."""
    def __init__(self, parent=None, proveedor_id=None):
        super().__init__(parent)
        from PyQt6.QtWidgets import QComboBox, QDateEdit
        from PyQt6.QtCore import QDate
        self.setWindowTitle(tt("prov_precio_title_nuevo", "Apuntar precio"))
        self.resize(380, 300)
        l = QVBoxLayout()
        l.addWidget(QLabel(tt("prov_lbl_proveedor", "Proveedor")))
        self.combo = QComboBox()
        for p in proveedores.listar_proveedores():
            self.combo.addItem(p["nombre"], p["id"])
        if proveedor_id is not None and self.combo.findData(proveedor_id) >= 0:
            self.combo.setCurrentIndex(self.combo.findData(proveedor_id))
        l.addWidget(self.combo)
        l.addWidget(QLabel(tt("prov_lbl_precio", "Precio unitario")))
        self.campo_precio = QLineEdit()
        l.addWidget(self.campo_precio)
        l.addWidget(QLabel(tt("prov_lbl_fecha", "Fecha")))
        self.campo_fecha = QDateEdit(QDate.currentDate())
        self.campo_fecha.setCalendarPopup(True)
        self.campo_fecha.setDisplayFormat(_qdate_formato())
        l.addWidget(self.campo_fecha)
        l.addWidget(QLabel(tt("prov_lbl_referencia", "Referencia del proveedor (opcional)")))
        self.campo_ref = QLineEdit()
        l.addWidget(self.campo_ref)
        b = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        b.button(QDialogButtonBox.StandardButton.Ok).setText(t("btn_aceptar"))
        b.button(QDialogButtonBox.StandardButton.Cancel).setText(t("btn_cancelar"))
        b.accepted.connect(self._validar); b.rejected.connect(self.reject)
        l.addWidget(b)
        self.setLayout(l)

    def _validar(self):
        from ...nucleo import consumos
        if consumos.numero(self.campo_precio.text()) is None:
            QMessageBox.warning(self, tt("aviso", "Aviso"), tt("prov_msg_precio_obligatorio", "Escribe el precio."))
            return
        self.accept()

    def get_data(self):
        from ...nucleo import consumos
        return {"proveedor_id": self.combo.currentData(), "precio": consumos.numero(self.campo_precio.text()),
                "fecha": self.campo_fecha.date().toString("yyyy-MM-dd"), "referencia": self.campo_ref.text().strip()}


class DialogoPreciosProveedor(QDialog):
    """Precios de un artículo por proveedor: el último de cada uno (con el más
    barato resaltado y cómo ha variado) y todo el historial. Solo administradores."""
    def __init__(self, parent=None, material=None):
        super().__init__(parent)
        from ...nucleo import consumos
        self.material = material
        self.moneda = consumos.moneda()
        self.setWindowTitle(tt("prov_precios_title", "Precios por proveedor") + f" — {material['nombre']}")
        self.resize(820, 560)
        l = QVBoxLayout()

        l.addWidget(QLabel("<b>" + tt("prov_precios_resumen", "Último precio de cada proveedor") + "</b>"))
        self.tabla_resumen = self._tabla([tt("prov_hdr_nombre", "PROVEEDOR"), tt("prov_hdr_precio", "PRECIO"),
                                          tt("prov_hdr_fecha", "FECHA"), tt("prov_hdr_referencia", "REFERENCIA"),
                                          tt("prov_hdr_variacion", "VARIACIÓN")])
        self.tabla_resumen.setMaximumHeight(160)
        l.addWidget(self.tabla_resumen)
        self.lbl_leyenda = QLabel(tt("prov_precios_leyenda", "En verde, el proveedor más barato."))
        l.addWidget(self.lbl_leyenda)

        l.addWidget(QLabel("<b>" + tt("tar_referencias_titulo", "Referencia en cada proveedor") + "</b>"))
        self.tabla_refs = self._tabla([tt("prov_hdr_nombre", "PROVEEDOR"), tt("prov_hdr_referencia", "REFERENCIA"),
                                       tt("tar_hdr_tarifa", "TARIFA"), tt("tar_hdr_dto", "DTO. %"), tt("tar_hdr_neto", "NETO"),
                                       tt("prov_hdr_fecha", "FECHA")])
        self.tabla_refs.setMaximumHeight(130)
        l.addWidget(self.tabla_refs)

        l.addWidget(QLabel("<b>" + tt("prov_precios_historial", "Historial de precios") + "</b>"))
        self.tabla = self._tabla([tt("prov_hdr_fecha", "FECHA"), tt("prov_hdr_nombre", "PROVEEDOR"),
                                  tt("prov_hdr_precio", "PRECIO"), tt("prov_hdr_cantidad", "CANTIDAD"),
                                  tt("prov_hdr_referencia", "REFERENCIA"), tt("prov_hdr_nota", "NOTA")])
        l.addWidget(self.tabla, 1)
        self.lbl_vacio = QLabel(tt("prov_msg_sin_precios", "Aún no hay precios apuntados para este artículo."))
        self.lbl_vacio.setAlignment(Qt.AlignmentFlag.AlignCenter)
        l.addWidget(self.lbl_vacio)

        h = QHBoxLayout()
        b1 = QPushButton(tt("prov_btn_apuntar_precio", "➕ Apuntar precio")); b1.clicked.connect(self.apuntar)
        b2 = QPushButton(tt("prov_btn_usar_precio", "💲 Usar como precio del artículo")); b2.clicked.connect(self.usar_precio)
        b3 = QPushButton(tt("prov_btn_borrar_apunte", "🗑️ Borrar apunte")); b3.clicked.connect(self.borrar_apunte)
        b4 = QPushButton(tt("tar_btn_referencia", "🔖 Referencia del proveedor…")); b4.clicked.connect(self.cambiar_referencia)
        for b in (b1, b2, b3, b4):
            h.addWidget(b)
        h.addStretch()
        bc = QPushButton(t("btn_cerrar")); bc.clicked.connect(self.accept)
        h.addWidget(bc)
        l.addLayout(h)
        self.setLayout(l)
        self.refrescar()

    def _tabla(self, cabeceras):
        tb = QTableWidget(0, len(cabeceras))
        tb.setHorizontalHeaderLabels(cabeceras)
        tb.horizontalHeader().setStretchLastSection(True)
        tb.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        tb.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        tb.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        tb.setAlternatingRowColors(True)
        return tb

    def _importe(self, valor):
        from ...nucleo import consumos
        return consumos.formato_importe(valor, self.moneda) if valor is not None else "—"

    def refrescar(self):
        """Los textos los hace el núcleo (ficha_proveedores.precios), igual que la web."""
        from PyQt6.QtGui import QColor, QFont
        datos = ficha_proveedores.precios(self.material["id"])
        resumen = datos["resumen"]
        self.tabla_resumen.setRowCount(len(resumen))
        for fila, r in enumerate(resumen):
            for col, valor in enumerate((r["proveedor"], r["precio_txt"], r["fecha_txt"], r["referencia"], r["variacion"])):
                item = QTableWidgetItem(valor)
                if r["mas_barato"]:
                    item.setForeground(QColor(ficha_proveedores.COLOR_BARATO)); f = QFont(item.font()); f.setBold(True); item.setFont(f)
                elif col == 4 and r["color_variacion"]:
                    item.setForeground(QColor(r["color_variacion"]))
                self.tabla_resumen.setItem(fila, col, item)
        self.tabla_resumen.setVisible(bool(resumen))
        self.lbl_leyenda.setVisible(any(r["mas_barato"] for r in resumen))

        refs = datos["referencias"]
        self.tabla_refs.setRowCount(len(refs))
        for fila, r in enumerate(refs):
            for col, valor in enumerate((r["proveedor"], r["referencia"], r["tarifa_txt"], r["dto_txt"], r["neto_txt"], r["fecha_txt"])):
                item = QTableWidgetItem(valor)
                if col == 0:
                    item.setData(Qt.ItemDataRole.UserRole, r["proveedor_id"])
                self.tabla_refs.setItem(fila, col, item)

        hist = datos["historial"]
        self.tabla.setRowCount(len(hist))
        for fila, h in enumerate(hist):
            for col, valor in enumerate((h["fecha_txt"], h["proveedor"], h["precio_txt"], h["cantidad_txt"], h["referencia"], h["nota"])):
                item = QTableWidgetItem(valor)
                if col == 0:
                    item.setData(Qt.ItemDataRole.UserRole, h["id"])
                    item.setData(Qt.ItemDataRole.UserRole + 1, h["precio"])
                self.tabla.setItem(fila, col, item)
        self.tabla.setVisible(bool(hist))
        self.lbl_vacio.setVisible(not hist)

    def _apunte_seleccionado(self):
        fila = self.tabla.currentRow()
        item = self.tabla.item(fila, 0) if fila >= 0 else None
        if item is None:
            QMessageBox.information(self, tt("aviso", "Aviso"),
                                    tt("prov_msg_sin_apunte", "Selecciona un apunte del historial."))
            return None
        return item

    def apuntar(self):
        if not proveedores.listar_proveedores():
            QMessageBox.information(self, tt("aviso", "Aviso"), tt(
                "prov_msg_sin_proveedores", "Primero da de alta algún proveedor (botón «🏭 Proveedores» de la pestaña de stock)."))
            return
        dlg = DialogoApuntarPrecio(self, self.material.get("proveedor_id"))
        if not dlg.exec():
            return
        d = dlg.get_data()
        try:
            ficha_proveedores.apuntar_precio(usuarios.SESION_ACTUAL, self.material["id"], d["proveedor_id"], d["precio"],
                                             d["fecha"], d["referencia"])
        except ValueError as e:
            QMessageBox.warning(self, tt("aviso", "Aviso"), texto_error(str(e)))
        self.refrescar()

    def cambiar_referencia(self):
        """Pone o quita la referencia de un proveedor para este artículo (la que enlaza su tarifa)."""
        lista = proveedores.listar_proveedores()
        if not lista:
            QMessageBox.information(self, tt("aviso", "Aviso"), tt(
                "prov_msg_sin_proveedores", "Primero da de alta algún proveedor (botón «🏭 Proveedores» de la pestaña de stock)."))
            return
        from ...nucleo import tarifas
        actuales = {r["proveedor_id"]: r["referencia"] for r in tarifas.proveedores_de_articulo(self.material["id"])}
        fila = self.tabla_refs.currentRow()
        item = self.tabla_refs.item(fila, 0) if fila >= 0 else None
        elegido = item.data(Qt.ItemDataRole.UserRole) if item else self.material.get("proveedor_id")
        dlg = QDialog(self)
        dlg.setWindowTitle(tt("tar_ref_title", "Referencia del proveedor"))
        from PyQt6.QtWidgets import QComboBox, QFormLayout
        form = QFormLayout(dlg)
        combo = QComboBox()
        for p in lista:
            combo.addItem(p["nombre"], p["id"])
        if combo.findData(elegido) >= 0:
            combo.setCurrentIndex(combo.findData(elegido))
        txt = QLineEdit(actuales.get(combo.currentData(), ""))
        txt.setPlaceholderText(tt("tar_ph_referencia", "Vacío: quitar la referencia"))
        combo.currentIndexChanged.connect(lambda _: txt.setText(actuales.get(combo.currentData(), "")))
        form.addRow(tt("tar_lbl_proveedor", "Proveedor:"), combo)
        form.addRow(tt("tar_lbl_referencia", "Referencia:"), txt)
        botones = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        botones.accepted.connect(dlg.accept); botones.rejected.connect(dlg.reject)
        form.addRow(botones)
        if not dlg.exec():
            return
        try:
            ficha_proveedores.fijar_referencia(usuarios.SESION_ACTUAL, self.material["id"], combo.currentData(), txt.text())
            ok, error = True, None
        except ValueError as e:
            ok, error = False, str(e)
        if not ok:
            QMessageBox.warning(self, tt("aviso", "Aviso"), tt(
                "tar_msg_referencia_repetida", "Otro artículo ya tiene esa referencia de este proveedor.")
                if error == "referencia_repetida" else texto_error(error))
        self.refrescar()

    def borrar_apunte(self):
        item = self._apunte_seleccionado()
        if item is None:
            return
        if QMessageBox.question(self, tt("aviso", "Aviso"), tt(
                "prov_msg_confirmar_borrar_apunte", "¿Borrar este apunte del historial de precios?")) != QMessageBox.StandardButton.Yes:
            return
        try:
            ficha_proveedores.borrar_apunte(usuarios.SESION_ACTUAL, self.material["id"], item.data(Qt.ItemDataRole.UserRole))
        except ValueError:
            pass
        self.refrescar()

    def usar_precio(self):
        """Pone el precio del apunte seleccionado como precio del artículo (con confirmación)."""
        item = self._apunte_seleccionado()
        if item is None:
            return
        precio = item.data(Qt.ItemDataRole.UserRole + 1)
        if precio is None:
            QMessageBox.information(self, tt("aviso", "Aviso"),
                                    tt("prov_msg_sin_precio_sel", "El apunte seleccionado no tiene precio."))
            return
        if QMessageBox.question(self, tt("prov_title_actualizar_precio", "Actualizar precio"), tt(
                "prov_msg_confirmar_usar_precio",
                "¿Poner {precio} como precio del artículo? Cambiará el coste de los trabajos a partir de ahora.").format(
                precio=self._importe(precio))) != QMessageBox.StandardButton.Yes:
            return
        try:
            ficha_proveedores.usar_precio(usuarios.SESION_ACTUAL, self.material["id"], item.data(Qt.ItemDataRole.UserRole))
        except ValueError:
            return
        self.precio_cambiado = True
