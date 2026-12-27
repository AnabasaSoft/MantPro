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

"""Herramientas → Contratas: la lista de contratas externas (aparte de los proveedores del almacén), su alta, edición y
baja, los días de aviso de vencimiento y, por cada una, sus documentos (seguros, certificados…) con la fecha de
vencimiento y los trabajos que ha hecho (con el total por año). Solo administradores: el menú ya lo es y el núcleo lo
vuelve a comprobar en cada llamada."""

import os
from datetime import date

from PyQt6.QtCore import QDate, Qt
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import (QAbstractItemView, QApplication, QCheckBox, QDateEdit, QDialog, QDialogButtonBox, QFileDialog,
                             QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMessageBox, QPushButton, QSpinBox,
                             QTableWidget, QTableWidgetItem, QTabWidget, QTextEdit, QVBoxLayout, QWidget)

from ... import idiomas
from ...idiomas import t
from ..comun import abrir_fichero_local, tt
from ...nucleo import consumos, contratas, documentos, ficha_proveedores, maquinas, proveedores, seguridad, usuarios
from ...nucleo.documentos import titulo_de_fichero

COLOR_CADUCADO, COLOR_POR_VENCER = "#c0392b", "#e67e22"


def formato_qdate():
    """El formato corto de fecha del idioma para un QDateEdit (AAAA/MM/DD en euskera, DD.MM.AAAA en alemán)."""
    return {"eu": "yyyy/MM/dd", "de": "dd.MM.yyyy", "ru": "dd.MM.yyyy"}.get(idiomas.get_idioma(), "dd/MM/yyyy")


def texto_vencimiento(dias_restantes, dias_aviso=None):
    """El estado de un documento según los días que le faltan (negativo = ya caducado): «Caducado hace 3 días»,
    «Vence en 12 días», «Vigente»…"""
    n = dias_restantes
    if n < 0:
        return tt("contrata_estado_ayer", "Caducó ayer") if n == -1 else \
            tt("contrata_estado_caducado_n", "Caducado hace {n} días").format(n=-n)
    if n == 0:
        return tt("contrata_estado_hoy", "Vence hoy")
    aviso = contratas.dias_aviso() if dias_aviso is None else dias_aviso
    if n > aviso:
        return tt("contrata_estado_vigente", "Vigente")
    return tt("contrata_estado_manana", "Vence mañana") if n == 1 else tt("contrata_estado_vence_n", "Vence en {n} días").format(n=n)


def color_vencimiento(dias_restantes, dias_aviso=None):
    """Rojo si ha caducado, naranja si vence dentro de los días de aviso, None si está vigente."""
    if dias_restantes < 0:
        return COLOR_CADUCADO
    aviso = contratas.dias_aviso() if dias_aviso is None else dias_aviso
    return COLOR_POR_VENCER if dias_restantes <= aviso else None


def dias_hasta(vence_iso, hoy=None):
    """Días de [hoy] a la fecha AAAA-MM-DD (negativo = pasada); None si no hay fecha."""
    if not vence_iso:
        return None
    try:
        return (date.fromisoformat(vence_iso) - (hoy or date.today())).days
    except ValueError:
        return None


def _padre(por_defecto):
    """Los cuadros abiertos desde otro diálogo modal cuelgan de la ventana modal activa (Wayland los deja detrás si no)."""
    return QApplication.activeModalWidget() or QApplication.activeWindow() or por_defecto


class DialogoDocumentoContrata(QDialog):
    """Título (solo si se pide) y vencimiento de un documento: «Sin vencimiento» o una fecha."""
    def __init__(self, parent=None, titulo=None, vence=None, nuevo=True):
        """[titulo]: None = no se pide (varios ficheros a la vez). [vence]: AAAA-MM-DD o None."""
        super().__init__(parent)
        self.setWindowTitle(tt("contrata_dlg_doc_nuevo", "Añadir documento de la contrata") if nuevo
                            else tt("contrata_dlg_doc_editar", "Título y vencimiento del documento"))
        self.setWindowModality(Qt.WindowModality.ApplicationModal)
        self.resize(420, 200)
        l = QVBoxLayout(self)
        self.campo_titulo = None
        if titulo is not None:
            l.addWidget(QLabel(tt("doc_lbl_titulo", "Título del documento:")))
            self.campo_titulo = QLineEdit(titulo); self.campo_titulo.setMaxLength(contratas.MAX_TITULO)
            l.addWidget(self.campo_titulo)
        l.addWidget(QLabel(tt("contrata_lbl_vence", "Vencimiento") + ":"))
        fila = QHBoxLayout()
        self.fecha = QDateEdit(); self.fecha.setCalendarPopup(True); self.fecha.setDisplayFormat(formato_qdate())
        inicial = QDate.fromString(vence, "yyyy-MM-dd") if vence else QDate()
        self.fecha.setDate(inicial if inicial.isValid() else QDate.currentDate().addYears(1))
        fila.addWidget(self.fecha)
        self.chk_sin = QCheckBox(tt("contrata_sin_vencimiento", "Sin vencimiento"))
        self.chk_sin.toggled.connect(lambda marcado: self.fecha.setEnabled(not marcado))
        self.chk_sin.setChecked(not vence)        # sin fecha: «Sin vencimiento» marcado por defecto
        self.fecha.setEnabled(not self.chk_sin.isChecked())
        fila.addWidget(self.chk_sin); fila.addStretch()
        l.addLayout(fila)
        b = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        b.button(QDialogButtonBox.StandardButton.Ok).setText(t("btn_aceptar"))
        b.button(QDialogButtonBox.StandardButton.Cancel).setText(t("btn_cancelar"))
        b.accepted.connect(self._validar); b.rejected.connect(self.reject)
        l.addWidget(b)

    def _validar(self):
        if self.campo_titulo is not None and not self.campo_titulo.text().strip():
            QMessageBox.warning(self, t("aviso"), contratas.texto_error("titulo_vacio"))
            return
        self.accept()

    def titulo(self):
        return self.campo_titulo.text().strip() if self.campo_titulo is not None else None

    def vence(self):
        """AAAA-MM-DD, o None si va «sin vencimiento»."""
        return None if self.chk_sin.isChecked() else self.fecha.date().toString("yyyy-MM-dd")


class DialogoContrata(QDialog):
    """Documentos y trabajos de una contrata (proveedor marcado como contrata)."""
    def __init__(self, parent, proveedor_id):
        super().__init__(parent)
        self.setWindowModality(Qt.WindowModality.ApplicationModal)
        self.proveedor_id = proveedor_id
        self.moneda = consumos.moneda()
        proveedor = proveedores.obtener_proveedor(proveedor_id) or {}
        self.nombre = proveedor.get("nombre", str(proveedor_id))
        self.setWindowTitle(tt("contrata_dlg_title", "Contrata: {nombre}").format(nombre=self.nombre))
        self.resize(820, 520)
        l = QVBoxLayout(self)
        self.pestanas = QTabWidget()
        l.addWidget(self.pestanas)

        # ---- documentos
        w_docs = QWidget()
        d = QVBoxLayout(w_docs)
        self.tabla_docs = self._tabla([t("doc_hdr_titulo"), tt("contrata_hdr_vence", "VENCIMIENTO"),
                                       tt("contrata_hdr_estado", "ESTADO")])
        self.tabla_docs.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.tabla_docs.itemDoubleClicked.connect(lambda _i: self.abrir())
        self.tabla_docs.itemSelectionChanged.connect(self._botones)
        d.addWidget(self.tabla_docs)
        h = QHBoxLayout()
        self.btn_anadir = QPushButton(t("doc_btn_anadir")); self.btn_anadir.clicked.connect(self.anadir)
        self.btn_abrir = QPushButton(t("doc_btn_abrir")); self.btn_abrir.clicked.connect(self.abrir)
        self.btn_editar = QPushButton(tt("contrata_btn_editar_doc", "✏️ Título y vencimiento")); self.btn_editar.clicked.connect(self.editar)
        self.btn_quitar = QPushButton(t("doc_btn_quitar")); self.btn_quitar.clicked.connect(self.quitar)
        for b in (self.btn_anadir, self.btn_abrir, self.btn_editar, self.btn_quitar):
            h.addWidget(b)
        h.addStretch()
        d.addLayout(h)
        self.pestanas.addTab(w_docs, tt("contrata_tab_documentos", "📄 Documentos"))

        # ---- trabajos
        w_trab = QWidget()
        v = QVBoxLayout(w_trab)
        self.tabla_trab = self._tabla([t("hdr_fecha"), t("hdr_descripcion"), tt("hdr_maquina", "Máquina"), t("lbl_importe")])
        v.addWidget(self.tabla_trab)
        self.lbl_totales = QLabel(); self.lbl_totales.setWordWrap(True)
        v.addWidget(self.lbl_totales)
        nota = QLabel(tt("contrata_nota_sin_iva", "Importes sin IVA.")); nota.setStyleSheet("color: gray;")
        v.addWidget(nota)
        self.pestanas.addTab(w_trab, tt("contrata_tab_trabajos", "🔧 Trabajos"))

        h2 = QHBoxLayout(); h2.addStretch()
        cerrar = QPushButton(t("btn_cerrar")); cerrar.clicked.connect(self.accept)
        h2.addWidget(cerrar)
        l.addLayout(h2)
        self.refrescar_documentos()
        self.refrescar_trabajos()

    @staticmethod
    def _tabla(cabeceras):
        tb = QTableWidget(0, len(cabeceras))
        tb.setHorizontalHeaderLabels(cabeceras)
        tb.horizontalHeader().setSectionResizeMode(0 if len(cabeceras) == 3 else 1, QHeaderView.ResizeMode.Stretch)
        tb.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        tb.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        tb.setAlternatingRowColors(True)
        tb.verticalHeader().setVisible(False)
        return tb

    # ------------------------------------------------------------------ documentos

    def refrescar_documentos(self):
        try:
            self._docs = contratas.documentos_de(usuarios.SESION_ACTUAL, self.proveedor_id)
        except ValueError:
            self._docs = []
        hoy, aviso = date.today(), contratas.dias_aviso()
        self.tabla_docs.setRowCount(len(self._docs))
        for fila, doc in enumerate(self._docs):
            dias = dias_hasta(doc["vence"], hoy)
            if dias is None:
                vence, estado, color = tt("contrata_sin_vencimiento", "Sin vencimiento"), "", None
            else:
                vence, estado, color = idiomas.formato_fecha_localizada(doc["vence"]), texto_vencimiento(dias, aviso), color_vencimiento(dias, aviso)
            for col, valor in enumerate((doc["titulo"], vence, estado)):
                item = QTableWidgetItem(valor)
                if col == 0:
                    item.setData(Qt.ItemDataRole.UserRole, doc["uuid"])
                if color:
                    item.setForeground(QColor(color))
                self.tabla_docs.setItem(fila, col, item)
        self._botones()

    def _elegidos(self):
        por_uuid = {d["uuid"]: d for d in getattr(self, "_docs", [])}
        elegidos = []
        for indice in sorted(self.tabla_docs.selectionModel().selectedRows(), key=lambda i: i.row()):
            item = self.tabla_docs.item(indice.row(), 0)
            doc = por_uuid.get(item.data(Qt.ItemDataRole.UserRole)) if item is not None else None
            if doc is not None:
                elegidos.append(doc)
        return elegidos

    def _botones(self):
        n = len(self._elegidos())
        self.btn_abrir.setEnabled(n == 1); self.btn_editar.setEnabled(n == 1); self.btn_quitar.setEnabled(n >= 1)

    def anadir(self):
        if not usuarios.es_admin():
            return
        extensiones = " ".join("*" + e for e in sorted(seguridad.EXTENSIONES_DOCUMENTO))
        selector = QFileDialog(_padre(self), tt("doc_dlg_anadir", "Añadir documentos"))
        selector.setFileMode(QFileDialog.FileMode.ExistingFiles)
        selector.setNameFilter(tt("doc_filtro", "Documentos ({extensiones})").format(extensiones=extensiones))
        selector.setOption(QFileDialog.Option.DontUseNativeDialog, True)
        selector.setWindowModality(Qt.WindowModality.ApplicationModal)
        if selector.exec():
            self.anadir_rutas(selector.selectedFiles())

    def anadir_rutas(self, rutas, pedir_datos=True, vence=None, titulo=None):
        """Añade los ficheros a la contrata. Con [pedir_datos] pregunta el título (si es uno solo) y el vencimiento; si no,
        usa [vence] y [titulo] (para las pruebas). Lo valida el núcleo (solo administradores, PDF o imagen, 100 MB)."""
        if not rutas:
            return
        if pedir_datos:
            dlg = DialogoDocumentoContrata(_padre(self), titulo_de_fichero(os.path.basename(rutas[0])) if len(rutas) == 1 else None)
            if not dlg.exec():
                return
            titulo, vence = dlg.titulo(), dlg.vence()
        fallos = []
        for ruta in rutas:
            try:
                contratas.anadir_documento(documentos.ALMACEN, usuarios.SESION_ACTUAL, self.proveedor_id, ruta, titulo, vence)
            except ValueError as e:
                fallos.append(f"{os.path.basename(ruta)}: {contratas.texto_error(str(e))}")
            except OSError as e:
                fallos.append(f"{os.path.basename(ruta)}: {e.strerror or e}")
        self.refrescar_documentos()
        if fallos:
            self._cuadro(QMessageBox.Icon.Warning, tt("doc_msg_no_anadidos", "No se han podido añadir estos documentos:") + "\n\n" + "\n".join(fallos))

    def _cuadro(self, icono, texto, botones=QMessageBox.StandardButton.Ok):
        caja = QMessageBox(icono, t("aviso"), texto, botones, _padre(self))
        caja.setTextFormat(Qt.TextFormat.PlainText)          # los títulos los escribe el usuario: nada de HTML
        caja.setWindowModality(Qt.WindowModality.ApplicationModal)
        return caja.exec()

    def abrir(self):
        elegidos = self._elegidos()
        if len(elegidos) != 1:
            return
        almacen = documentos.ALMACEN
        if almacen is None or not almacen.existe(elegidos[0]["fichero"]):
            self._cuadro(QMessageBox.Icon.Information, tt("doc_msg_sin_fichero", "El fichero de este documento todavía no está en este equipo (se descarga al sincronizar con MantPro Cloud)."))
            return
        abrir_fichero_local(almacen.ruta(elegidos[0]["fichero"]))

    def editar(self):
        elegidos = self._elegidos()
        if len(elegidos) != 1:
            return
        doc = elegidos[0]
        dlg = DialogoDocumentoContrata(_padre(self), doc["titulo"], doc["vence"], nuevo=False)
        if not dlg.exec():
            return
        self.editar_documento(doc["uuid"], dlg.titulo(), dlg.vence())

    def editar_documento(self, uuid_doc, titulo, vence):
        try:
            contratas.editar_documento(usuarios.SESION_ACTUAL, uuid_doc, titulo, vence)
        except ValueError as e:
            self._cuadro(QMessageBox.Icon.Warning, contratas.texto_error(str(e)))
        self.refrescar_documentos()

    def quitar(self, confirmar=True):
        elegidos = self._elegidos()
        if not elegidos:
            return
        if confirmar:
            if len(elegidos) == 1:
                pregunta = tt("contrata_msg_quitar_doc", "¿Quitar «{titulo}» de la contrata «{contrata}»?").format(
                    titulo=elegidos[0]["titulo"], contrata=self.nombre)
            else:
                pregunta = tt("contrata_msg_quitar_docs", "¿Quitar {n} documentos de la contrata «{contrata}»?\n\n{lista}").format(
                    n=len(elegidos), contrata=self.nombre, lista="\n".join(f"• {d['titulo']}" for d in elegidos[:15])
                    + ("\n…" if len(elegidos) > 15 else ""))
            if self._cuadro(QMessageBox.Icon.Question, pregunta,
                            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
                return
        errores = []
        for doc in elegidos:                                  # uno a uno: un fallo no impide quitar los demás
            try:
                contratas.quitar_documento(documentos.ALMACEN, usuarios.SESION_ACTUAL, doc["uuid"])
            except ValueError as e:
                errores.append(f"{doc['titulo']}: {contratas.texto_error(str(e))}")
            except OSError as e:
                errores.append(f"{doc['titulo']}: {e.strerror or e}")
        self.refrescar_documentos()
        if errores:
            self._cuadro(QMessageBox.Icon.Warning, "\n".join(errores))

    # ------------------------------------------------------------------ trabajos

    def refrescar_trabajos(self):
        try:
            trabajos = contratas.trabajos_de(usuarios.SESION_ACTUAL, self.proveedor_id)
        except ValueError:
            trabajos = []
        rutas = maquinas.mapa_rutas_completas()
        self.tabla_trab.setRowCount(len(trabajos))
        por_anio = {}
        for fila, tr in enumerate(trabajos):
            importe = "" if tr["importe"] is None else consumos.formato_importe(tr["importe"], self.moneda)
            valores = (idiomas.formato_fecha_localizada(tr["fecha"]), tr["titulo"], rutas.get(tr["maquina_id"], "") if tr["maquina_id"] else "", importe)
            for col, valor in enumerate(valores):
                item = QTableWidgetItem(valor)
                if col == 3:
                    item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                self.tabla_trab.setItem(fila, col, item)
            if tr["importe"] is not None:
                por_anio[tr["fecha"][:4]] = por_anio.get(tr["fecha"][:4], 0.0) + tr["importe"]
        self.totales_por_anio = por_anio
        self.lbl_totales.setText("   ".join(
            tt("contrata_total_anio", "Total {anio}: {importe}").format(anio=a, importe=consumos.formato_importe(v, self.moneda))
            for a, v in sorted(por_anio.items(), reverse=True)))
        self.lbl_totales.setVisible(bool(por_anio))
        if not trabajos:
            self.lbl_totales.setText(tt("contrata_trabajos_vacio", "Esta contrata aún no tiene trabajos."))
            self.lbl_totales.setVisible(True)


# ------------------------------------------------------------------ la ventana de contratas (Herramientas → Contratas)

def texto_error_contrata(codigo):
    """Mensaje traducido de un código de error del núcleo al guardar o borrar una contrata."""
    if codigo == "nombre_obligatorio":
        return tt("contratas_msg_nombre_obligatorio", "El nombre de la contrata es obligatorio.")
    if codigo == "repetido":
        return tt("contratas_msg_repetido", "Ya existe una contrata con ese nombre.")
    if codigo in ("solo_admin", "contrata_no_valida"):
        return contratas.texto_error(codigo)
    return tt("contratas_msg_no_existe", "La contrata ya no existe.")


class DialogoEditarContrata(QDialog):
    """Alta o edición de una contrata: nombre, especialidad (oficio), contacto, teléfono, correo y nota."""
    def __init__(self, parent=None, contrata=None):
        super().__init__(parent)
        self.setWindowTitle(tt("contratas_title_editar", "Editar contrata") if contrata
                            else tt("contratas_title_nueva", "Nueva contrata"))
        self.resize(420, 500)
        contrata = contrata or {}
        l = QVBoxLayout(self)

        def campo(clave_texto, texto, valor):
            l.addWidget(QLabel(tt(clave_texto, texto)))
            c = QLineEdit(valor or "")
            l.addWidget(c)
            return c

        self.campo_nombre = campo("contratas_lbl_nombre", "Nombre de la contrata", contrata.get("nombre"))
        self.campo_especialidad = campo("prov_lbl_especialidad", "Especialidad (oficio)", contrata.get("especialidad"))
        self.campo_especialidad.setPlaceholderText(tt("prov_ph_especialidad", "p. ej. Electricidad, Fontanería"))
        self.campo_contacto = campo("prov_lbl_contacto", "Persona de contacto", contrata.get("contacto"))
        self.campo_telefono = campo("prov_lbl_telefono", "Teléfono", contrata.get("telefono"))
        self.campo_correo = campo("prov_lbl_correo", "Correo electrónico", contrata.get("correo"))
        l.addWidget(QLabel(tt("prov_lbl_nota", "Notas")))
        self.campo_nota = QTextEdit(contrata.get("nota") or "")
        self.campo_nota.setAcceptRichText(False)
        l.addWidget(self.campo_nota)
        b = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        b.button(QDialogButtonBox.StandardButton.Ok).setText(t("btn_aceptar"))
        b.button(QDialogButtonBox.StandardButton.Cancel).setText(t("btn_cancelar"))
        b.accepted.connect(self._validar); b.rejected.connect(self.reject)
        l.addWidget(b)

    def _validar(self):
        if not self.campo_nombre.text().strip():
            QMessageBox.warning(self, t("aviso"), texto_error_contrata("nombre_obligatorio"))
            return
        self.accept()

    def get_data(self):
        return {"nombre": self.campo_nombre.text().strip(), "especialidad": self.campo_especialidad.text().strip(),
                "contacto": self.campo_contacto.text().strip(), "telefono": self.campo_telefono.text().strip(),
                "correo": self.campo_correo.text().strip(), "nota": self.campo_nota.toPlainText().strip()}


class DialogoContratas(QDialog):
    """La lista de contratas con sus botones de alta, edición, baja y «Documentos y trabajos», y el ajuste de los días
    de aviso de vencimiento. Solo para administradores."""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tt("contratas_title", "Contratas"))
        self.resize(900, 460)
        l = QVBoxLayout(self)

        # Días de antelación con que avisa un documento de contrata que vence
        f = QHBoxLayout()
        f.addWidget(QLabel(tt("contrata_lbl_dias_aviso", "Aviso de vencimiento de contratas (días)") + ":"))
        self.spin_dias_aviso = QSpinBox(); self.spin_dias_aviso.setRange(1, contratas.DIAS_AVISO_MAX)
        self.spin_dias_aviso.setValue(contratas.dias_aviso())
        self.spin_dias_aviso.setEnabled(usuarios.es_admin())
        self.spin_dias_aviso.setToolTip(tt("contrata_tt_dias_aviso", "Con cuántos días de antelación avisa un documento de una contrata que vence (de 1 a 365). Solo lo cambia un administrador."))
        self.spin_dias_aviso.editingFinished.connect(self._guardar_dias_aviso)
        f.addWidget(self.spin_dias_aviso)
        f.addStretch()
        l.addLayout(f)

        self.tabla = QTableWidget(0, 6)
        self.tabla.setHorizontalHeaderLabels([
            tt("prov_hdr_contrata", "CONTRATA"), tt("contratas_hdr_especialidad", "ESPECIALIDAD"),
            tt("prov_hdr_contacto", "CONTACTO"), tt("prov_hdr_telefono", "TELÉFONO"),
            tt("prov_hdr_correo", "CORREO"), tt("contratas_hdr_documentacion", "DOCUMENTACIÓN")])
        cab = self.tabla.horizontalHeader()
        for col in (0, 1, 4):
            cab.setSectionResizeMode(col, QHeaderView.ResizeMode.Stretch)
        cab.setSectionResizeMode(5, QHeaderView.ResizeMode.ResizeToContents)
        self.tabla.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.tabla.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.tabla.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.tabla.setAlternatingRowColors(True)
        self.tabla.itemDoubleClicked.connect(lambda _: self.editar())
        l.addWidget(self.tabla)

        self.lbl_vacio = QLabel(tt("contratas_vacio", "Aún no hay contratas. Pulsa «Nueva contrata» para añadir la primera."))
        self.lbl_vacio.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_vacio.setWordWrap(True)
        l.addWidget(self.lbl_vacio)

        h = QHBoxLayout()
        self.btn_nueva = QPushButton(tt("contratas_btn_nueva", "➕ Nueva contrata")); self.btn_nueva.clicked.connect(self.nueva)
        self.btn_editar = QPushButton(tt("prov_btn_editar", "✏️ Editar")); self.btn_editar.clicked.connect(self.editar)
        self.btn_eliminar = QPushButton(tt("contratas_btn_eliminar", "🗑️ Eliminar")); self.btn_eliminar.clicked.connect(self.eliminar)
        self.btn_docs = QPushButton(tt("prov_btn_contrata", "📑 Documentos y trabajos…")); self.btn_docs.clicked.connect(self.abrir_documentos)
        for b in (self.btn_nueva, self.btn_editar, self.btn_eliminar, self.btn_docs):
            h.addWidget(b)
        h.addStretch()
        btn_cerrar = QPushButton(t("btn_cerrar")); btn_cerrar.clicked.connect(self.accept)
        h.addWidget(btn_cerrar)
        l.addLayout(h)
        self.refrescar()

    def _guardar_dias_aviso(self):
        try:
            contratas.fijar_dias_aviso(usuarios.SESION_ACTUAL, self.spin_dias_aviso.value())
        except ValueError as e:
            QMessageBox.warning(self, t("aviso"), contratas.texto_error(str(e)))
            self.spin_dias_aviso.setValue(contratas.dias_aviso())
        self.refrescar(self._seleccionada())      # el aviso cambia qué documentos están «por vencer»

    def refrescar(self, seleccionar_id=None):
        try:
            lista = ficha_proveedores.lista_contratas(usuarios.SESION_ACTUAL)
        except ValueError:
            lista = []
        self.tabla.setRowCount(len(lista))
        for fila, c in enumerate(lista):
            aviso, color = "", None
            if c["caducada"]:
                aviso, color = tt("prov_tt_doc_caducada", "⚠ Tiene documentación caducada"), COLOR_CADUCADO
            elif c["por_vencer"]:
                aviso, color = tt("prov_tt_doc_por_vencer", "⚠ Tiene documentación a punto de vencer"), COLOR_POR_VENCER
            for col, valor in enumerate((c["nombre"], c["especialidad"], c["contacto"], c["telefono"], c["correo"], aviso)):
                item = QTableWidgetItem(valor)
                if col == 0:
                    item.setData(Qt.ItemDataRole.UserRole, c["id"])
                if col == 5 and color:
                    item.setForeground(QColor(color))
                self.tabla.setItem(fila, col, item)
            if c["id"] == seleccionar_id:
                self.tabla.selectRow(fila)
        self.tabla.setVisible(bool(lista))
        self.lbl_vacio.setVisible(not lista)

    def _seleccionada(self):
        fila = self.tabla.currentRow()
        item = self.tabla.item(fila, 0) if fila >= 0 else None
        return item.data(Qt.ItemDataRole.UserRole) if item else None

    def _con_seleccion(self):
        contrata_id = self._seleccionada()
        if contrata_id is None:
            QMessageBox.information(self, t("aviso"), tt("contratas_msg_sin_seleccion", "Selecciona una contrata de la lista."))
        return contrata_id

    def nueva(self):
        dlg = DialogoEditarContrata(self)
        if not dlg.exec():
            return
        try:
            contrata_id = ficha_proveedores.guardar_contrata(usuarios.SESION_ACTUAL, None, dlg.get_data())
        except ValueError as e:
            QMessageBox.warning(self, t("aviso"), texto_error_contrata(str(e)))
            return
        self.refrescar(contrata_id)

    def editar(self):
        contrata_id = self._con_seleccion()
        if contrata_id is None:
            return
        contrata = proveedores.obtener_contrata(contrata_id)
        if contrata is None:            # ya no existe (o ya no es una contrata): se refresca la lista
            self.refrescar(); return
        dlg = DialogoEditarContrata(self, contrata)
        if not dlg.exec():
            return
        try:
            ficha_proveedores.guardar_contrata(usuarios.SESION_ACTUAL, contrata_id, dlg.get_data())
        except ValueError as e:
            QMessageBox.warning(self, t("aviso"), texto_error_contrata(str(e)))
        self.refrescar(contrata_id)

    def eliminar(self):
        contrata_id = self._con_seleccion()
        if contrata_id is None:
            return
        c = proveedores.obtener_contrata(contrata_id)
        if c is None:
            self.refrescar(); return
        texto = tt("contratas_msg_confirmar_borrar", "¿Eliminar la contrata «{nombre}»? Se borrarán sus documentos; los trabajos que hizo conservarán su nombre en el historial.").format(nombre=c["nombre"])
        if QMessageBox.question(self, t("aviso"), texto) != QMessageBox.StandardButton.Yes:
            return
        try:
            ficha_proveedores.borrar_contrata(usuarios.SESION_ACTUAL, contrata_id)
        except ValueError as e:
            QMessageBox.warning(self, t("aviso"), texto_error_contrata(str(e)))
        self.refrescar()

    def abrir_documentos(self):
        contrata_id = self._con_seleccion()
        if contrata_id is None or not usuarios.es_admin():
            return
        if proveedores.obtener_contrata(contrata_id) is None:
            self.refrescar(); return
        DialogoContrata(_padre(self), contrata_id).exec()
        self.refrescar(contrata_id)
