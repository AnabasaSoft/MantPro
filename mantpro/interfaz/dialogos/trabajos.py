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

"""Diálogos de trabajos, pendientes, avisos y exportación."""

import os
import shutil
import re
from datetime import datetime
from PyQt6.QtWidgets import (QVBoxLayout, QHBoxLayout, QLabel, QLineEdit, QTextEdit, QPushButton,
                             QDateEdit, QMessageBox, QDialog, QDialogButtonBox, QComboBox,
                             QGroupBox, QCheckBox, QSpinBox, QDoubleSpinBox, QRadioButton)
from PyQt6.QtCore import QDate, Qt, QSettings
from PyQt6.QtGui import QPixmap

from ... import idiomas
from ...idiomas import t
from ..comun import (pixmap_de, _crear_checks_etiquetas, _estilo_label_dialogo, _estilo_zona_arrastre,
                     _poblar_combo_maquinas, _tags_desde_checks, tt, combo_frecuencias)
from ..widgets.fotos import DialogoSelectorFoto, GaleriaFotosWidget, LabelArrastrable, VisorFoto, dibujar_y_usar
from ...nucleo import maquinas, sedes, usuarios
from ...nucleo.avisos import MANTENER


def _combo_sede(dialogo, sede_id):
    """Desplegable para cambiar la sede de un pendiente o aviso (solo con varias sedes visibles).
    Devuelve el widget a añadir o None. dialogo.sede_elegida() da la elegida."""
    visibles = sedes.visibles()
    dialogo._combo_sede = None
    if len(visibles) < 2:
        return None
    combo = QComboBox()
    for s in visibles:
        combo.addItem(s["nombre"], s["id"])
    combo.setCurrentIndex(max(0, combo.findData(sedes.efectiva(sede_id))))
    dialogo._combo_sede = combo
    return combo
from ...nucleo.fotos import con_fotos_galeria, fotos_galeria, importar_elegida, quitar_marcas_foto, FotoNoValida

def _montar_con_desplazamiento(dialogo, contenido, botones):
    """Pone el formulario [contenido] (un layout) dentro de una zona con barra
    de desplazamiento y los [botones] fijos debajo. Así, si el formulario no
    cabe en la altura de la pantalla, se desplaza en vez de aplastar las fotos
    y montar unos controles encima de otros. Ajusta la altura a la pantalla."""
    from PyQt6.QtWidgets import QScrollArea, QFrame, QWidget, QApplication
    interior = QWidget(); interior.setLayout(contenido)
    zona = QScrollArea(); zona.setWidgetResizable(True); zona.setFrameShape(QFrame.Shape.NoFrame)
    zona.setWidget(interior)
    exterior = QVBoxLayout(); exterior.setContentsMargins(0, 0, 0, 8)
    exterior.addWidget(zona, 1)
    fila = QHBoxLayout(); fila.setContentsMargins(10, 0, 10, 0); fila.addWidget(botones)
    exterior.addLayout(fila)
    dialogo.setLayout(exterior)
    pantalla = QApplication.primaryScreen()
    if pantalla is not None:
        alto_max = pantalla.availableGeometry().height() - 60
        deseado = interior.sizeHint().height() + botones.sizeHint().height() + 30
        dialogo.resize(max(dialogo.width(), interior.sizeHint().width() + 30), min(deseado, alto_max))


class EditDialog(QDialog):
    def __init__(self, parent=None, fecha="", desc="", tags="", usuario_id=None, usuario_nombre="", maquina_id=None, horas_paro=None,
                 repuestos=None, tiempo=None, ver_lista=None, ver_firma=None, tarea_id=None, contrata=None):
        """[tarea_id] y [contrata] (contratas.de_tarea): el trabajo que se edita y la contrata que ya tiene."""
        super().__init__(parent)
        self._ver_lista = ver_lista       # si el trabajo lleva lista de comprobación: abrirla (ver, corregir, imprimir)
        self.carpeta_fotos = parent.carpeta_fotos if parent else ""
        self.foto_filename = None
        self.ref_oculta = ""
        self._usuario_id_original = usuario_id
        self._usuario_nombre_original = usuario_nombre
        self.setWindowTitle(t("title_editar_registro"))
        self.resize(600, 650)
        l = QVBoxLayout()
        self.de = QDateEdit(); self.de.setDate(QDate.fromString(fecha, "yyyy-MM-dd")); self.de.setCalendarPopup(True); self.de.setDisplayFormat("yyyy-MM-dd")
        l.addWidget(QLabel(t("lbl_fecha"))); l.addWidget(self.de)

        # --- Combo de técnico (solo editable por admin) ---
        fila_autor = QHBoxLayout()
        fila_autor.addWidget(QLabel(tt("hdr_realizado_por", "Realizado por") + ":"))
        self.combo_autor = QComboBox()
        self.combo_autor.addItem(usuarios.ETIQUETA_HISTORICO, None)
        for u in usuarios.listar_usuarios(incluir_inactivos=True):
            self.combo_autor.addItem(u["nombre"], u["id"])
        idx = self.combo_autor.findData(usuario_id)
        if idx >= 0:
            self.combo_autor.setCurrentIndex(idx)
        elif usuario_nombre:
            idx_nombre = self.combo_autor.findText(usuario_nombre)
            if idx_nombre >= 0: self.combo_autor.setCurrentIndex(idx_nombre)
        if not usuarios.es_admin():
            self.combo_autor.setEnabled(False)
            self.combo_autor.setToolTip(tt("msg_solo_admin_autor", "Solo un administrador puede cambiar el autor"))
        fila_autor.addWidget(self.combo_autor, 1)
        l.addLayout(fila_autor)

        # --- Combo de máquina vinculada ---
        fila_maquina = QHBoxLayout()
        fila_maquina.addWidget(QLabel(tt("lbl_maquina", "Máquina") + ":"))
        self.combo_maquina = QComboBox()
        _poblar_combo_maquinas(self.combo_maquina, maquina_id)
        fila_maquina.addWidget(self.combo_maquina, 1)
        l.addLayout(fila_maquina)

        texto_limpio, nombre_foto, nombre_foto_d, ref_encontrada = self.separar_datos(desc)
        self.foto_filename = nombre_foto
        self.foto_despues_filename = nombre_foto_d
        self.ref_oculta = ref_encontrada
        self.te = QTextEdit(); self.te.setText(texto_limpio)
        l.addWidget(QLabel(t("lbl_descripcion"))); l.addWidget(self.te)

        l.addWidget(QLabel(t("lbl_fotos_antes_despues")))
        h_fotos = QHBoxLayout()
        v_antes = QVBoxLayout(); v_antes.addWidget(QLabel(t("lbl_antes")))
        self.lbl_foto = LabelArrastrable(); self.lbl_foto.setFixedHeight(150); self.lbl_foto.setCursor(Qt.CursorShape.PointingHandCursor)
        self.lbl_foto.mousePressEvent = self.abrir_o_buscar; self.lbl_foto.archivo_soltado.connect(self.procesar_nueva_foto)
        v_antes.addWidget(self.lbl_foto)
        h_btns_a = QHBoxLayout()
        btn_foto = QPushButton(t("btn_cambiar_foto")); btn_foto.clicked.connect(self.seleccionar_foto_boton); h_btns_a.addWidget(btn_foto)
        btn_dib_a = QPushButton(t("btn_dibujar")); btn_dib_a.clicked.connect(lambda: dibujar_y_usar(self, self.carpeta_fotos, self.foto_filename, self.procesar_nueva_foto)); h_btns_a.addWidget(btn_dib_a)
        btn_borrar_a = QPushButton(t("btn_borrar_foto")); btn_borrar_a.setStyleSheet("background-color: #c0392b; color: white;"); btn_borrar_a.clicked.connect(self.borrar_foto_antes); h_btns_a.addWidget(btn_borrar_a)
        v_antes.addLayout(h_btns_a)
        h_fotos.addLayout(v_antes)

        v_despues = QVBoxLayout(); v_despues.addWidget(QLabel(t("lbl_despues")))
        self.lbl_foto_d = LabelArrastrable(); self.lbl_foto_d.setFixedHeight(150); self.lbl_foto_d.setCursor(Qt.CursorShape.PointingHandCursor)
        self.lbl_foto_d.mousePressEvent = self.abrir_o_buscar_d; self.lbl_foto_d.archivo_soltado.connect(self.procesar_nueva_foto_d)
        v_despues.addWidget(self.lbl_foto_d)
        h_btns_d = QHBoxLayout()
        btn_foto_d = QPushButton(t("btn_cambiar_foto")); btn_foto_d.clicked.connect(self.seleccionar_foto_boton_d); h_btns_d.addWidget(btn_foto_d)
        btn_dib_d = QPushButton(t("btn_dibujar")); btn_dib_d.clicked.connect(lambda: dibujar_y_usar(self, self.carpeta_fotos, self.foto_despues_filename, self.procesar_nueva_foto_d)); h_btns_d.addWidget(btn_dib_d)
        btn_borrar_d = QPushButton(t("btn_borrar_foto")); btn_borrar_d.setStyleSheet("background-color: #c0392b; color: white;"); btn_borrar_d.clicked.connect(self.borrar_foto_despues); h_btns_d.addWidget(btn_borrar_d)
        v_despues.addLayout(h_btns_d)
        h_fotos.addLayout(v_despues)

        l.addLayout(h_fotos)
        self.actualizar_vista_foto()
        self.galeria = GaleriaFotosWidget(self.carpeta_fotos, self, self.fotos_galeria_iniciales)
        l.addWidget(self.galeria)
        l.addWidget(QLabel(t("lbl_etiquetas")))
        h_tags = QHBoxLayout()
        _crear_checks_etiquetas(self, h_tags)
        lista_actual = [t.strip().lower() for t in tags.split(',')]
        def check_and_clean(texto_check, chk_box):
            if texto_check.lower() in lista_actual:
                chk_box.setChecked(True)
                while texto_check.lower() in lista_actual: lista_actual.remove(texto_check.lower())
        check_and_clean("urgente", self.chk_urgente); check_and_clean("eléctrico", self.chk_electrico)
        if "electrico" in lista_actual: self.chk_electrico.setChecked(True); lista_actual.remove("electrico")
        check_and_clean("mecánico", self.chk_mecanico)
        if "mecanico" in lista_actual: self.chk_mecanico.setChecked(True); lista_actual.remove("mecanico")
        check_and_clean("preventivo", self.chk_prev)
        check_and_clean("avería", self.chk_averia)
        if "averia" in lista_actual: self.chk_averia.setChecked(True); lista_actual.remove("averia")
        l.addLayout(h_tags)
        texto_manual = ", ".join([x for x in tags.split(',') if x.strip().lower() in lista_actual])
        self.tag = QLineEdit(); self.tag.setText(texto_manual); self.tag.setPlaceholderText(t("ph_otros_tags"))
        l.addWidget(self.tag)

        # --- Horas de parada (para MTBF/MTTR) ---
        fila_horas_paro = QHBoxLayout()
        fila_horas_paro.addWidget(QLabel(tt("lbl_horas_paro", "Horas de parada (si es avería)") + ":"))
        self.spin_horas_paro = QDoubleSpinBox(); self.spin_horas_paro.setRange(0, 999); self.spin_horas_paro.setDecimals(1)
        self.spin_horas_paro.setSuffix(" h"); self.spin_horas_paro.setEnabled(self.chk_averia.isChecked())
        if horas_paro is not None: self.spin_horas_paro.setValue(horas_paro)
        self.chk_averia.toggled.connect(self.spin_horas_paro.setEnabled)
        fila_horas_paro.addWidget(self.spin_horas_paro)
        l.addLayout(fila_horas_paro)

        from ..widgets.tiempo import CampoTiempoTrabajo
        self.tiempo = CampoTiempoTrabajo(self, (tiempo or {}).get("minutos"), (tiempo or {}).get("personas", 1))
        l.addWidget(self.tiempo)
        # Repuestos usados: al cambiarlos se ajusta el stock por la diferencia
        from ..widgets.repuestos import RepuestosUsadosWidget
        self.repuestos = RepuestosUsadosWidget(self, repuestos or [])
        self.repuestos.set_maquina(self.combo_maquina.currentData())
        self.combo_maquina.currentIndexChanged.connect(lambda _i: self.repuestos.set_maquina(self.combo_maquina.currentData()))
        l.addWidget(self.repuestos)
        # Contrata externa que lo hizo (el importe, la factura y los adjuntos, solo para administradores)
        from ..widgets.contrata import CampoContrata
        self.contrata = CampoContrata(self, getattr(parent, "db", None), tarea_id, contrata)
        l.addWidget(self.contrata)
        from ..widgets.adjuntos import CampoAdjuntos
        self.adjuntos = CampoAdjuntos(self, "trabajo", tarea_id)        # solo administradores
        l.addWidget(self.adjuntos)

        if ver_lista:
            btn_lista = QPushButton(tt("btn_ver_checklist_trabajo", "☑️ Ver lista de comprobación (imprimir / exportar)"))
            btn_lista.clicked.connect(ver_lista)
            l.addWidget(btn_lista)
        # «✍️ Ver firma»: solo si el trabajo lleva firma o el motivo de no haberla
        self.btn_ver_firma = None
        if ver_firma:
            self.btn_ver_firma = QPushButton(t("firma_ctx_ver"))
            self.btn_ver_firma.clicked.connect(ver_firma)
            l.addWidget(self.btn_ver_firma)

        b = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        b.button(QDialogButtonBox.StandardButton.Ok).setText(t("btn_aceptar")); b.button(QDialogButtonBox.StandardButton.Cancel).setText(t("btn_cancelar"))
        b.accepted.connect(self.accept); b.rejected.connect(self.reject)
        _montar_con_desplazamiento(self, l, b)

    def accept(self):
        if self.contrata.validar(self):          # un importe de contrata que no vale no deja cerrar
            super().accept()

    def separar_datos(self, texto):
        self.fotos_galeria_iniciales = fotos_galeria(texto)
        texto = con_fotos_galeria(texto, [])
        ref = ""; m_ref = re.search(r"\[REF:\s*(\d+)\]", texto)
        if m_ref: ref = m_ref.group(0); texto = re.sub(r"\[REF:.*?\]", "", texto)
        foto = None; m_foto = re.search(r"\[FOTO:\s*(.*?)\]", texto)
        if m_foto: foto = m_foto.group(1).strip().split("]")[0]; texto = re.sub(r"\[FOTO:.*?\]", "", texto)
        foto_d = None; m_foto_d = re.search(r"\[FOTO_DESPUES:\s*(.*?)\]", texto)
        if m_foto_d: foto_d = m_foto_d.group(1).strip().split("]")[0]; texto = re.sub(r"\[FOTO_DESPUES:.*?\]", "", texto)
        return texto.strip(), foto, foto_d, ref
    def actualizar_vista_foto(self):
        if self.foto_filename:
            ruta = os.path.join(self.carpeta_fotos, self.foto_filename)
            if os.path.exists(ruta):
                self.lbl_foto.setPixmap(pixmap_de(ruta).scaled(self.lbl_foto.size(), Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
                self.lbl_foto.setStyleSheet("border: 2px solid #3daee9;")
            else: self.lbl_foto.setText(t("lbl_error_foto").format(nombre=self.foto_filename))
        else: self.lbl_foto.setText(t("lbl_arrastra_click")); self.lbl_foto.setStyleSheet(_estilo_zona_arrastre())

        if hasattr(self, 'foto_despues_filename') and self.foto_despues_filename:
            ruta_d = os.path.join(self.carpeta_fotos, self.foto_despues_filename)
            if os.path.exists(ruta_d):
                self.lbl_foto_d.setPixmap(pixmap_de(ruta_d).scaled(self.lbl_foto_d.size(), Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
                self.lbl_foto_d.setStyleSheet("border: 2px solid #2ecc71;")
            else: self.lbl_foto_d.setText(t("lbl_error_foto").format(nombre=self.foto_despues_filename))
        else: self.lbl_foto_d.setText(t("lbl_arrastra_click")); self.lbl_foto_d.setStyleSheet(_estilo_zona_arrastre())

    def abrir_o_buscar(self, event):
        if self.foto_filename and os.path.exists(os.path.join(self.carpeta_fotos, self.foto_filename)): VisorFoto(os.path.join(self.carpeta_fotos, self.foto_filename), self).exec()
        else: self.seleccionar_foto_boton()
    def seleccionar_foto_boton(self):
        dlg = DialogoSelectorFoto(self)
        if dlg.exec() and dlg.selectedFiles(): self.procesar_nueva_foto(dlg.selectedFiles()[0])
    def procesar_nueva_foto(self, ruta_origen):
        try:
            nuevo = f"pc_drag_{datetime.now().strftime('%Y%m%d_%H%M%S')}{os.path.splitext(ruta_origen)[1]}"; destino = os.path.join(self.carpeta_fotos, nuevo)
            self.foto_filename = importar_elegida(ruta_origen, destino); self.actualizar_vista_foto()
        except FotoNoValida: QMessageBox.warning(self, t("title_error"), t("msg_no_imagen_valida"))
        except Exception as e: QMessageBox.critical(self, t("title_error"), str(e))

    def abrir_o_buscar_d(self, event):
        if hasattr(self, 'foto_despues_filename') and self.foto_despues_filename and os.path.exists(os.path.join(self.carpeta_fotos, self.foto_despues_filename)): VisorFoto(os.path.join(self.carpeta_fotos, self.foto_despues_filename), self).exec()
        else: self.seleccionar_foto_boton_d()
    def seleccionar_foto_boton_d(self):
        dlg = DialogoSelectorFoto(self)
        if dlg.exec() and dlg.selectedFiles(): self.procesar_nueva_foto_d(dlg.selectedFiles()[0])
    def procesar_nueva_foto_d(self, ruta_origen):
        try:
            nuevo = f"pc_drag_d_{datetime.now().strftime('%Y%m%d_%H%M%S')}{os.path.splitext(ruta_origen)[1]}"; destino = os.path.join(self.carpeta_fotos, nuevo)
            self.foto_despues_filename = importar_elegida(ruta_origen, destino); self.actualizar_vista_foto()
        except FotoNoValida: QMessageBox.warning(self, t("title_error"), t("msg_no_imagen_valida"))
        except Exception as e: QMessageBox.critical(self, t("title_error"), str(e))
    def borrar_foto_antes(self):
        self.foto_filename = None; self.actualizar_vista_foto()
    def borrar_foto_despues(self):
        self.foto_despues_filename = None; self.actualizar_vista_foto()
    def get_data(self):
        d = self.te.toPlainText().strip()
        if self.ref_oculta: d += f" {self.ref_oculta}"
        if self.foto_filename: d += f"\n[FOTO: {self.foto_filename}]"
        if hasattr(self, 'foto_despues_filename') and self.foto_despues_filename: d += f"\n[FOTO_DESPUES: {self.foto_despues_filename}]"
        d = con_fotos_galeria(d, self.galeria.nombres())
        final_tags = _tags_desde_checks(self)
        manual = self.tag.text().strip()
        if manual: final_tags.append(manual)
        usuario_id = self.combo_autor.currentData()
        usuario_nombre = self.combo_autor.currentText() if usuario_id is not None else usuarios.ETIQUETA_HISTORICO
        maquina_id = self.combo_maquina.currentData()
        horas_paro = self.spin_horas_paro.value() if self.chk_averia.isChecked() else None
        return (self.de.date().toString("yyyy-MM-dd"), d, ", ".join(final_tags), usuario_id, usuario_nombre, maquina_id, horas_paro)


class DialogoEditarPendiente(QDialog):
    def __init__(self, parent=None, titulo="", detalles="", ruta_foto="", prioridad="Media", asignado_a=None, especialidad_id=None, fotos_coleccion=None, checklist_id=None, sede_id=None, maquina_id=None, pendiente_id=None, fecha_limite=None):
        super().__init__(parent)
        self.setWindowTitle(t("title_editar_tarea_pendiente"))
        self.fotos_coleccion_iniciales = fotos_coleccion or []
        self.resize(550, 700)
        self.ruta_foto_seleccionada = ruta_foto
        l = QVBoxLayout()
        l.addWidget(QLabel(t("lbl_titulo"))); self.t = QLineEdit(titulo); l.addWidget(self.t)
        l.addWidget(QLabel(t("lbl_detalles"))); self.d = QTextEdit(); self.d.setText(detalles); self.d.setMaximumHeight(100); l.addWidget(self.d)
        fila_prioridad = QHBoxLayout()
        fila_prioridad.addWidget(QLabel(tt("lbl_prioridad", "Prioridad") + ":"))
        self.combo_prioridad = QComboBox()
        if parent is not None and hasattr(parent, "_llenar_combo_prioridad"):
            parent._llenar_combo_prioridad(self.combo_prioridad, prioridad)
        fila_prioridad.addWidget(self.combo_prioridad, 1)
        l.addLayout(fila_prioridad)
        from ..widgets.fecha_limite import CampoFechaLimite
        self.campo_fecha = CampoFechaLimite()                # solo la cambia un administrador
        self.campo_fecha.poner(fecha_limite)
        self.campo_fecha.setEnabled(usuarios.es_admin())
        l.addWidget(self.campo_fecha)
        fila_asig = QHBoxLayout()
        fila_asig.addWidget(QLabel(tt("lbl_asignar_a", "Asignar a") + ":"))
        self.combo_asignar = QComboBox()
        if parent is not None and hasattr(parent, "_llenar_combo_usuarios"):
            parent._llenar_combo_usuarios(self.combo_asignar, incluir_sin_asignar=True)
        idx_asig = self.combo_asignar.findData(asignado_a)
        self.combo_asignar.setCurrentIndex(idx_asig if idx_asig >= 0 else 0)
        fila_asig.addWidget(self.combo_asignar, 1)
        l.addLayout(fila_asig)
        fila_especialidad = QHBoxLayout()
        fila_especialidad.addWidget(QLabel(tt("usuarios_col_especialidad", "Especialidad") + ":"))
        self.combo_especialidad = QComboBox()
        if parent is not None and hasattr(parent, "_llenar_combo_especialidades"):
            parent._llenar_combo_especialidades(self.combo_especialidad)
        idx_esp = self.combo_especialidad.findData(especialidad_id)
        self.combo_especialidad.setCurrentIndex(idx_esp if idx_esp >= 0 else 0)
        fila_especialidad.addWidget(self.combo_especialidad, 1)
        l.addLayout(fila_especialidad)
        from .checklists import llenar_combo_plantillas
        fila_checklist = QHBoxLayout()
        fila_checklist.addWidget(QLabel(tt("lbl_checklist", "Lista de comprobación") + ":"))
        self.combo_checklist = QComboBox()
        llenar_combo_plantillas(self.combo_checklist, checklist_id)
        fila_checklist.addWidget(self.combo_checklist, 1)
        l.addLayout(fila_checklist)
        fila_maquina = QHBoxLayout()
        fila_maquina.addWidget(QLabel(tt("lbl_maquina", "Máquina") + ":"))
        self.combo_maquina = QComboBox()
        _poblar_combo_maquinas(self.combo_maquina, maquina_id, sedes.efectiva(sede_id))
        if maquina_id and self.combo_maquina.findData(maquina_id) < 0:       # la actual no sale en la lista filtrada: no se pierde al guardar
            self.combo_maquina.addItem((maquinas.obtener_maquina(maquina_id) or {}).get("nombre", str(maquina_id)), maquina_id)
            self.combo_maquina.setCurrentIndex(self.combo_maquina.count() - 1)
        fila_maquina.addWidget(self.combo_maquina, 1)
        l.addLayout(fila_maquina)
        combo = _combo_sede(self, sede_id)
        if combo is not None:
            fila_sede = QHBoxLayout()
            fila_sede.addWidget(QLabel(tt("lbl_sede_maquina", "Sede") + ":"))
            fila_sede.addWidget(combo, 1)
            l.addLayout(fila_sede)
            combo.currentIndexChanged.connect(self._recargar_maquinas_de_sede)
        # Un técnico solo puede fijar la asignación/especialidad al CREAR un
        # trabajo; modificarlas en uno ya existente es cosa exclusiva de admin.
        if not usuarios.es_admin():
            self.combo_asignar.setEnabled(False)
            self.combo_especialidad.setEnabled(False)
        l.addWidget(QLabel(t("lbl_foto_adjunta")))
        self.lbl_preview = LabelArrastrable(); self.lbl_preview.setFixedSize(400, 300)
        self.lbl_preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_preview.archivo_soltado.connect(self.procesar_foto_arrastrada)
        h_center = QHBoxLayout(); h_center.addStretch(); h_center.addWidget(self.lbl_preview); h_center.addStretch(); l.addLayout(h_center)
        h_btns = QHBoxLayout(); self.lbl_nombre = QLabel(""); self.lbl_nombre.setStyleSheet("color: #777; font-size: 10px;"); h_btns.addWidget(self.lbl_nombre); h_btns.addStretch()
        btn_ver = QPushButton(t("btn_ver_grande")); btn_ver.clicked.connect(self.ver_grande); h_btns.addWidget(btn_ver)
        btn_dib = QPushButton(t("btn_dibujar")); btn_dib.clicked.connect(lambda: dibujar_y_usar(self, "", self.ruta_foto_seleccionada, self.procesar_foto_arrastrada)); h_btns.addWidget(btn_dib)
        btn_cambiar = QPushButton(t("btn_cambiar_foto")); btn_cambiar.clicked.connect(self.seleccionar_foto); h_btns.addWidget(btn_cambiar)
        btn_borrar = QPushButton(t("btn_borrar_foto")); btn_borrar.setStyleSheet("background-color: #c0392b; color: white;"); btn_borrar.clicked.connect(self.borrar_foto); h_btns.addWidget(btn_borrar)
        l.addLayout(h_btns)
        self.actualizar_vista_foto()
        self.galeria = GaleriaFotosWidget(parent.carpeta_fotos if parent is not None else "", self, self.fotos_coleccion_iniciales)
        l.addWidget(self.galeria)
        from ..widgets.adjuntos import CampoAdjuntos
        self.adjuntos = CampoAdjuntos(self, "pendiente", pendiente_id)  # solo administradores
        l.addWidget(self.adjuntos)
        b = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel); b.button(QDialogButtonBox.StandardButton.Ok).setText(t("btn_aceptar")); b.button(QDialogButtonBox.StandardButton.Cancel).setText(t("btn_cancelar")); b.accepted.connect(self.accept); b.rejected.connect(self.reject); _montar_con_desplazamiento(self, l, b)
    def actualizar_vista_foto(self):
        if self.ruta_foto_seleccionada and os.path.exists(self.ruta_foto_seleccionada):
            pix = pixmap_de(self.ruta_foto_seleccionada)
            if not pix.isNull():
                self.lbl_preview.setPixmap(pix.scaled(self.lbl_preview.size(), Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
                self.lbl_preview.setStyleSheet("border: 2px solid #3daee9; background-color: #000;")
                self.lbl_nombre.setText(os.path.basename(self.ruta_foto_seleccionada))
            else: self.lbl_preview.setText(t("lbl_error_imagen")); self.lbl_preview.setStyleSheet("border: 2px dashed red;")
        else: self.lbl_preview.setPixmap(QPixmap()); self.lbl_preview.setText(t("lbl_sin_foto")); self.lbl_preview.setStyleSheet("border: 2px dashed #555; color: #777;"); self.lbl_nombre.setText("")
    def seleccionar_foto(self):
        dlg = DialogoSelectorFoto(self)
        if dlg.exec() and dlg.selectedFiles(): self.ruta_foto_seleccionada = dlg.selectedFiles()[0]; self.actualizar_vista_foto()
    def procesar_foto_arrastrada(self, ruta):
        self.ruta_foto_seleccionada = ruta; self.actualizar_vista_foto()
    def ver_grande(self):
        if self.ruta_foto_seleccionada and os.path.exists(self.ruta_foto_seleccionada): VisorFoto(self.ruta_foto_seleccionada, self).exec()
    def borrar_foto(self):
        self.ruta_foto_seleccionada = ""; self.actualizar_vista_foto()
    def get_data(self):
        uid = self.combo_asignar.currentData()
        nombre = self.combo_asignar.currentText() if uid is not None else None
        especialidad_id = self.combo_especialidad.currentData()
        return (self.t.text().strip(), self.d.toPlainText().strip(), self.ruta_foto_seleccionada,
                self.combo_prioridad.currentData(), uid, nombre, especialidad_id, self.galeria.nombres())

    def sede_elegida(self):
        """Sede elegida en el desplegable (None si no se muestra: no cambia)."""
        combo = getattr(self, "_combo_sede", None)
        return combo.currentData() if combo is not None else None

    def checklist_id(self):
        return self.combo_checklist.currentData()

    def _recargar_maquinas_de_sede(self, _i=None):
        """Al cambiar la sede, el desplegable de máquinas pasa a ser el de la sede nueva: conserva la elegida si
        sigue en la lista y, si no, deja «Sin máquina»."""
        _poblar_combo_maquinas(self.combo_maquina, self.combo_maquina.currentData(), self.sede_elegida())

    def maquina_elegida(self):
        """La máquina elegida (None = sin máquina)."""
        return self.combo_maquina.currentData()


class CompleteDialog(QDialog):
    def __init__(self, parent=None, titulo="", detalles="", borrador=None, maquina_id=None, sede_id=None, pendiente_id=None):
        """[borrador]: datos de un trabajo empezado en el móvil (nucleo.pendientes.datos_borrador); precargan
        etiquetas, tiempo, personas y repuestos, que se pueden cambiar antes de aceptar. [maquina_id]: la del
        pendiente, que se puede cambiar o quitar; se eligen las de [sede_id], la sede del pendiente."""
        super().__init__(parent)
        self.carpeta_fotos = parent.carpeta_fotos if parent else ""
        self.foto_filename = None
        self.setWindowTitle(t("title_completar_trabajo").format(titulo=titulo)); self.resize(500, 550); l = QVBoxLayout()
        oscuro = QSettings("MyCompany", "MantenimientoApp").value("tema", "oscuro") == "oscuro"
        lbl_info = QLabel(f"<b>{tt('lbl_trabajo', 'Trabajo:')}</b> {titulo}<br><i>{quitar_marcas_foto(detalles)}</i>"); lbl_info.setWordWrap(True)
        lbl_info.setStyleSheet("background-color: #333; padding: 10px; border-radius: 5px; color: #eee;" if oscuro
                                else "background-color: #eee; padding: 10px; border-radius: 5px; color: #333;")
        l.addWidget(lbl_info)
        l.addWidget(QLabel(t("lbl_fecha_finalizacion"))); self.de = QDateEdit(); self.de.setDate(QDate.currentDate()); self.de.setCalendarPopup(True); self.de.setDisplayFormat("yyyy-MM-dd"); l.addWidget(self.de)
        fila_maquina = QHBoxLayout()
        fila_maquina.addWidget(QLabel(tt("lbl_maquina", "Máquina") + ":"))
        self.combo_maquina = QComboBox()
        _poblar_combo_maquinas(self.combo_maquina, maquina_id, sedes.efectiva(sede_id))
        if maquina_id and self.combo_maquina.findData(maquina_id) < 0:       # la actual no sale en la lista filtrada: no se pierde al aceptar
            self.combo_maquina.addItem((maquinas.obtener_maquina(maquina_id) or {}).get("nombre", str(maquina_id)), maquina_id)
            self.combo_maquina.setCurrentIndex(self.combo_maquina.count() - 1)
        fila_maquina.addWidget(self.combo_maquina, 1)
        l.addLayout(fila_maquina)
        self.lbl_foto = LabelArrastrable(); self.lbl_foto.setFixedHeight(180); self.lbl_foto.setCursor(Qt.CursorShape.PointingHandCursor)
        self.lbl_foto.mousePressEvent = self.click_foto; self.lbl_foto.archivo_soltado.connect(self.procesar_foto); l.addWidget(self.lbl_foto)
        btn = QPushButton(t("btn_buscar_foto_manual")); btn.clicked.connect(self.buscar_foto); l.addWidget(btn)
        btn_dib = QPushButton(t("btn_dibujar")); btn_dib.clicked.connect(lambda: dibujar_y_usar(self, self.carpeta_fotos, self.foto_filename, self.procesar_foto)); l.addWidget(btn_dib)
        l.addWidget(QLabel(t("lbl_etiquetas_rapidas"))); h_tags = QHBoxLayout()
        _crear_checks_etiquetas(self, h_tags, incluir_averia=False)
        l.addLayout(h_tags)
        l.addWidget(QLabel(t("lbl_otros_tags"))); self.tag = QLineEdit(); self.tag.setPlaceholderText(t("ph_ejemplo_tags")); l.addWidget(self.tag)
        self.galeria = GaleriaFotosWidget(self.carpeta_fotos, self, fotos_galeria(detalles))
        l.addWidget(self.galeria)
        from ..widgets.repuestos import RepuestosUsadosWidget
        from ..widgets.tiempo import CampoTiempoTrabajo
        from ...nucleo import pendientes as _pend_nucleo, almacen as _almacen
        borrador = borrador or {}
        rapidas, otras = _pend_nucleo.partir_etiquetas(borrador.get("tags"))
        self.chk_urgente.setChecked("Urgente" in rapidas); self.chk_electrico.setChecked("Eléctrico" in rapidas)
        self.chk_mecanico.setChecked("Mecánico" in rapidas); self.chk_prev.setChecked("Preventivo" in rapidas)
        self.tag.setText(otras)
        self.tiempo = CampoTiempoTrabajo(self, minutos=borrador.get("minutos_trabajo"), personas=borrador.get("personas") or 1)
        l.addWidget(self.tiempo)
        iniciales, perdidos = [], []
        for m in borrador.get("materiales") or []:
            if m.get("material_id") is None:           # el artículo ya no existe: se avisa y nunca se descuenta
                perdidos.append(m)
                continue
            ficha = _almacen.obtener_material(m["material_id"]) or {}
            iniciales.append({"material_id": m["material_id"], "codigo": ficha.get("codigo"), "nombre": ficha.get("nombre") or m.get("nombre") or "",
                              "unidad": ficha.get("unidad"), "cantidad": m["cantidad"], "precio": ficha.get("precio")})
        self.repuestos = RepuestosUsadosWidget(self, iniciales=iniciales)
        self.repuestos.set_maquina(self.combo_maquina.currentData())
        self.combo_maquina.currentIndexChanged.connect(lambda _i: self.repuestos.set_maquina(self.combo_maquina.currentData()))
        if perdidos:
            aviso = QLabel("<br>".join(t("msg_borrador_material_no_existe").format(
                nombre=m.get("nombre") or "?", cantidad=f"{m['cantidad']:g} {m.get('unidad') or ''}".strip()) for m in perdidos))
            aviso.setWordWrap(True); aviso.setStyleSheet("color: #e67e22;")
            l.addWidget(aviso)
        l.addWidget(self.repuestos)
        # Contrata externa que lo hizo (el importe, la factura y los adjuntos, solo para administradores)
        from ..widgets.contrata import CampoContrata
        # (si el trabajo empezado en el móvil ya traía contrata, sale elegida; solo si sigue siendo una contrata válida)
        self.contrata = CampoContrata(self, getattr(parent, "db", None))
        self.contrata.preseleccionar(borrador.get("contrata_id"))
        l.addWidget(self.contrata)
        from ..widgets.adjuntos import CampoAdjuntos
        self.adjuntos = CampoAdjuntos(self, "pendiente", pendiente_id)  # los que ya trae el pendiente (solo admin)
        l.addWidget(self.adjuntos)
        b = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel); b.button(QDialogButtonBox.StandardButton.Ok).setText(t("btn_aceptar")); b.button(QDialogButtonBox.StandardButton.Cancel).setText(t("btn_cancelar")); b.accepted.connect(self.accept); b.rejected.connect(self.reject); _montar_con_desplazamiento(self, l, b)
    def accept(self):
        if self.contrata.validar(self):          # un importe de contrata que no vale no deja cerrar
            super().accept()
    def click_foto(self, e):
        if self.foto_filename:
            ruta = os.path.join(self.carpeta_fotos, self.foto_filename)
            if os.path.exists(ruta): VisorFoto(ruta, self).exec()
        else: self.buscar_foto()
    def buscar_foto(self):
        dlg = DialogoSelectorFoto(self)
        if dlg.exec() and dlg.selectedFiles(): self.procesar_foto(dlg.selectedFiles()[0])
    def procesar_foto(self, ruta):
        try:
            ts = datetime.now().strftime("%Y%m%d_%H%M%S"); ext = os.path.splitext(ruta)[1]
            nuevo = f"pc_complete_{ts}{ext}"; dest = os.path.join(self.carpeta_fotos, nuevo)
            self.foto_filename = importar_elegida(ruta, dest); dest = os.path.join(self.carpeta_fotos, self.foto_filename)
            self.lbl_foto.setPixmap(pixmap_de(dest).scaled(self.lbl_foto.size(), Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
            self.lbl_foto.setStyleSheet("border: 2px solid #3daee9;")
        except FotoNoValida: QMessageBox.warning(self, t("title_error"), t("msg_no_imagen_valida"))
        except Exception as e: QMessageBox.critical(self, t("title_error"), str(e))
    def get_data(self):
        from ...nucleo import pendientes as pendientes_nucleo
        tags = pendientes_nucleo.etiquetas(_tags_desde_checks(self, incluir_averia=False), self.tag.text())
        return (self.de.date().toString("yyyy-MM-dd"), tags, self.foto_filename, self.galeria.nombres())

    def maquina(self):
        """La máquina elegida (None = sin máquina)."""
        return self.combo_maquina.currentData()


class AvisoEditDialog(QDialog):
    def __init__(self, parent=None, titulo="", inicio="", freq="", duracion=1, asignado_a=None, especialidad_id=None, checklist_id=None,
                 contador=None, sede_id=None, maquina_id=None, nuevo=False, contrata_id=None):
        """[maquina_id]: la máquina del aviso. [nuevo]: es un alta (título vacío, la máquina ya puesta y maquina()
        devuelve siempre la elegida) y no una edición. [contrata_id]: su contrata habitual."""
        super().__init__(parent)
        self._nuevo = nuevo
        self._contrata_original = contrata_id
        self._maquina_original = None if nuevo else maquina_id      # para pasar solo lo que cambia (MANTENER si no)
        self._sede_original = sedes.efectiva(sede_id)               # idem con la sede (None = no tocar)
        self._previa = maquina_id                                   # la máquina de antes de fijarla el contador
        self._sede_previa = None
        self._bloqueado = False
        self.setWindowTitle(tt("title_nuevo_aviso", "Nuevo aviso") if nuevo else t("title_editar_aviso")); self.resize(540, 820)
        l = QVBoxLayout(); l.setSpacing(15); l.setContentsMargins(20, 20, 20, 20); lbl_style = _estilo_label_dialogo()
        l.addWidget(QLabel(t("lbl_titulo_aviso"), styleSheet=lbl_style)); self.titulo = QLineEdit(titulo); self.titulo.setMinimumHeight(35); l.addWidget(self.titulo)
        l.addWidget(QLabel(t("lbl_fecha_inicio"), styleSheet=lbl_style)); self.inicio = QDateEdit(); self.inicio.setCalendarPopup(True); self.inicio.setDisplayFormat("yyyy-MM-dd"); self.inicio.setMinimumHeight(35)
        if inicio: self.inicio.setDate(QDate.fromString(inicio, "yyyy-MM-dd"))
        else: self.inicio.setDate(QDate.currentDate())
        l.addWidget(self.inicio)
        l.addWidget(QLabel(t("lbl_frecuencia_repeticion"), styleSheet=lbl_style)); self.freq = QComboBox()
        # Por su forma canónica: un aviso guardado en otro idioma («Monthly») se reconoce y no se cambia al editarlo
        combo_frecuencias(self.freq, freq); self.freq.setMinimumHeight(35); l.addWidget(self.freq)
        l.addWidget(QLabel(t("lbl_dias_margen"), styleSheet=lbl_style)); self.dur = QSpinBox(); self.dur.setRange(1, 365); self.dur.setValue(int(duracion)); self.dur.setMinimumHeight(35); l.addWidget(self.dur)
        l.addWidget(QLabel(tt("lbl_asignar_a", "Asignar a") + ":", styleSheet=lbl_style)); self.combo_asignar = QComboBox(); self.combo_asignar.setMinimumHeight(35)
        if parent is not None and hasattr(parent, "_llenar_combo_usuarios"):
            parent._llenar_combo_usuarios(self.combo_asignar, incluir_sin_asignar=True)
        idx = self.combo_asignar.findData(asignado_a)
        self.combo_asignar.setCurrentIndex(idx if idx >= 0 else 0)
        l.addWidget(self.combo_asignar)
        l.addWidget(QLabel(tt("usuarios_col_especialidad", "Especialidad") + ":", styleSheet=lbl_style)); self.combo_especialidad = QComboBox(); self.combo_especialidad.setMinimumHeight(35)
        if parent is not None and hasattr(parent, "_llenar_combo_especialidades"):
            parent._llenar_combo_especialidades(self.combo_especialidad)
        idx_e = self.combo_especialidad.findData(especialidad_id)
        self.combo_especialidad.setCurrentIndex(idx_e if idx_e >= 0 else 0)
        l.addWidget(self.combo_especialidad)
        from .checklists import llenar_combo_plantillas
        l.addWidget(QLabel(tt("lbl_checklist", "Lista de comprobación") + ":", styleSheet=lbl_style))
        self.combo_checklist = QComboBox(); self.combo_checklist.setMinimumHeight(35)
        llenar_combo_plantillas(self.combo_checklist, checklist_id)
        l.addWidget(self.combo_checklist)
        # Contrata habitual (opcional): sale elegida al completar el aviso
        from ..widgets.contrata import llenar_combo_habitual
        l.addWidget(QLabel(tt("aviso_lbl_contrata_habitual", "Contrata habitual") + ":", styleSheet=lbl_style))
        self.combo_contrata = QComboBox(); self.combo_contrata.setMinimumHeight(35)
        llenar_combo_habitual(self.combo_contrata, contrata_id)
        l.addWidget(self.combo_contrata)
        combo = _combo_sede(self, sede_id)
        if combo is not None:
            self._asegurar_sede(self._sede_original)          # una sede desactivada no sale en la lista: se añade
            combo.setCurrentIndex(max(0, combo.findData(self._sede_original)))
            l.addWidget(QLabel(tt("lbl_sede_maquina", "Sede") + ":", styleSheet=lbl_style))
            combo.setMinimumHeight(35)
            l.addWidget(combo)
        # Máquina del aviso (una sola; para varias a la vez está el alta de la pestaña Avisos)
        l.addWidget(QLabel(tt("lbl_aviso_maquina", "🛠️ Máquina:"), styleSheet=lbl_style))
        self.combo_maquina = QComboBox(); self.combo_maquina.setMinimumHeight(35)
        self._poblar_maquinas(maquina_id)
        l.addWidget(self.combo_maquina)
        self.lbl_aviso_maquina = QLabel(); self.lbl_aviso_maquina.setWordWrap(True)
        self.lbl_aviso_maquina.setStyleSheet("color: #e67e22;"); self.lbl_aviso_maquina.setVisible(False)
        l.addWidget(self.lbl_aviso_maquina)
        # Preventivo por contador (horas, ciclos, km), solo o «lo que antes llegue»
        from .contadores import CamposContadorAviso
        self.campos_contador = CamposContadorAviso(self, contador)
        l.addWidget(self.campos_contador)
        self.combo_maquina.currentIndexChanged.connect(self._al_elegir_maquina)
        if self._combo_sede is not None:
            self._combo_sede.currentIndexChanged.connect(self._al_cambiar_sede)
        self.campos_contador.maquina_cambiada.connect(self._al_cambiar_contador)
        self._al_cambiar_contador()
        l.addStretch()
        b = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        b.button(QDialogButtonBox.StandardButton.Ok).setText(t("btn_aceptar")); b.button(QDialogButtonBox.StandardButton.Cancel).setText(t("btn_cancelar"))
        for btn in b.buttons(): btn.setMinimumHeight(40); btn.setStyleSheet("font-size: 14px;")
        b.accepted.connect(self.accept); b.rejected.connect(self.reject)
        _montar_con_desplazamiento(self, l, b)      # si no cabe en la pantalla, se desplaza
    def get_data(self):
        uid = self.combo_asignar.currentData()
        nombre = self.combo_asignar.currentText() if uid is not None else None
        especialidad_id = self.combo_especialidad.currentData()
        return (self.titulo.text(), self.inicio.date().toString("yyyy-MM-dd"), self.freq.currentData(), self.dur.value(), uid, nombre, especialidad_id)

    def contrata_habitual(self):
        """La contrata habitual elegida; en una edición, MANTENER si no se ha cambiado."""
        from ...nucleo.avisos import MANTENER
        elegida = self.combo_contrata.currentData()
        return MANTENER if not self._nuevo and elegida == self._contrata_original else elegida

    def _poblar_maquinas(self, maquina_id):
        """Las máquinas de las sedes permitidas (rutas «Padre > Hija»), «— Sin máquina —» y, si la del aviso ya no
        sale (otra sede o borrada), una entrada «(no disponible)» para no perderla al aceptar."""
        rutas = maquinas.mapa_rutas_completas()
        self.combo_maquina.addItem(tt("lbl_sin_maquina", "— Sin máquina —"), None)
        for m, _nivel, nombre in maquinas.para_elegir(sedes.permitidas()):
            self.combo_maquina.addItem(rutas.get(m, nombre), m)
        self._asegurar_maquina(maquina_id, rutas)
        self.combo_maquina.setCurrentIndex(max(0, self.combo_maquina.findData(maquina_id)))

    def _asegurar_maquina(self, maquina_id, rutas=None):
        if maquina_id is not None and self.combo_maquina.findData(maquina_id) < 0:
            rutas = rutas if rutas is not None else maquinas.mapa_rutas_completas()
            self.combo_maquina.addItem(tt("msg_maquina_no_disponible", "{nombre} (no disponible)").format(
                nombre=rutas.get(maquina_id) or str(maquina_id)), maquina_id)

    def sede_elegida(self):
        """La sede elegida, o None si es la que ya tenía (no se toca: así un aviso de una sede desactivada no pasa a
        la principal ni pierde su máquina al aceptar sin cambiar nada)."""
        combo = getattr(self, "_combo_sede", None)
        if combo is None or combo.currentData() == self._sede_original:
            return None
        return combo.currentData()

    def _asegurar_sede(self, sede_id):
        """Añade al desplegable una sede que no sale en él (desactivada) para que se vea bien."""
        combo = self._combo_sede
        if combo is not None and sede_id is not None and combo.findData(sede_id) < 0:
            nueva = sedes.obtener(sede_id) or {}
            combo.addItem(tt("msg_maquina_no_disponible", "{nombre} (no disponible)").format(
                nombre=nueva.get("nombre", str(sede_id))), sede_id)

    def _poner_sede(self, sede_id):
        if self._combo_sede is not None:
            self._asegurar_sede(sedes.efectiva(sede_id))
            self._combo_sede.blockSignals(True)
            self._combo_sede.setCurrentIndex(max(0, self._combo_sede.findData(sedes.efectiva(sede_id))))
            self._combo_sede.blockSignals(False)

    def _al_elegir_maquina(self, _i=None):
        """Elegir una máquina pone la sede en la suya."""
        self.lbl_aviso_maquina.setVisible(False)
        m = self.combo_maquina.currentData()
        if m is not None and self._combo_sede is not None:
            self._poner_sede(sedes.sede_de_maquina(m))

    def _al_cambiar_sede(self, _i=None):
        """Otra sede que no es la de la máquina: el aviso se queda sin máquina (se avisa aquí mismo)."""
        m = self.combo_maquina.currentData()
        if m is None:
            return
        if not self.combo_maquina.isEnabled():          # por contador: la sede es siempre la de la máquina
            self._poner_sede(sedes.sede_de_maquina(m))
            return
        if sedes.efectiva(self._combo_sede.currentData()) != sedes.efectiva(sedes.sede_de_maquina(m)):
            self.combo_maquina.blockSignals(True); self.combo_maquina.setCurrentIndex(0); self.combo_maquina.blockSignals(False)
            self.lbl_aviso_maquina.setText(tt("msg_aviso_sede_quita_maquina",
                                              "La máquina es de otra sede: el aviso se queda sin máquina."))
            self.lbl_aviso_maquina.setVisible(True)

    def _al_cambiar_contador(self):
        """Con contador, la máquina es la de su contador y no se puede cambiar; sin él se desbloquea (conservándola)."""
        m = self.campos_contador.maquina_id()
        if m is not None and not self._bloqueado:          # al fijarla el contador se recuerda la de antes
            self._previa = self.combo_maquina.currentData()
            self._sede_previa = self._combo_sede.currentData() if self._combo_sede is not None else None
        if m is None and self._bloqueado:                  # al quitar el contador vuelve la de antes
            self._asegurar_maquina(self._previa)
            self.combo_maquina.blockSignals(True)
            self.combo_maquina.setCurrentIndex(max(0, self.combo_maquina.findData(self._previa)))
            self.combo_maquina.blockSignals(False)
            if self._combo_sede is not None and self._sede_previa is not None:
                self._poner_sede(self._sede_previa)
        self._bloqueado = m is not None
        if m is not None:
            self._asegurar_maquina(m)
            self.combo_maquina.blockSignals(True); self.combo_maquina.setCurrentIndex(self.combo_maquina.findData(m))
            self.combo_maquina.blockSignals(False)
            self.lbl_aviso_maquina.setVisible(False)
            self._poner_sede(sedes.sede_de_maquina(m))
        self.combo_maquina.setEnabled(m is None)
        self.combo_maquina.setToolTip("" if m is None else tt(
            "msg_aviso_maquina_distinta_contador",
            "Un aviso por contador es siempre de la máquina de su contador: no se puede elegir otra."))
        if self._combo_sede is not None:
            self._combo_sede.setEnabled(m is None)

    def maquina(self):
        """Para avisos_nucleo.editar/crear: la máquina elegida (None = sin máquina) o, en una edición, MANTENER si no
        se ha cambiado."""
        actual = self.combo_maquina.currentData()
        if self._nuevo:
            return actual
        return MANTENER if actual == self._maquina_original else actual

    def checklist_id(self):
        return self.combo_checklist.currentData()

    def contador(self):
        """Config del preventivo por contador, o None si es solo por fecha."""
        return self.campos_contador.config()

    def accept(self):
        if self._nuevo and not self.titulo.text().strip():
            QMessageBox.warning(self, self.windowTitle(), tt("msg_aviso_titulo_obligatorio", "Escribe un título para el aviso."))
            return
        error = self.campos_contador.validar(self)
        if error:
            QMessageBox.warning(self, self.windowTitle(), error)
            return
        super().accept()


class DialogoExportarPDF(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(t("title_exportar_pdf"))
        self.resize(400, 270)
        l = QVBoxLayout()
        g = QGroupBox(t("lbl_opciones_exportacion")); gl = QVBoxLayout()

        self.rb_todo = QRadioButton(t("lbl_exportar_todo")); self.rb_todo.setChecked(True); self.rb_todo.toggled.connect(self.toggle_fechas); gl.addWidget(self.rb_todo)

        # Nueva opción por meses
        texto_meses = t("lbl_exportar_por_mes")
        self.rb_meses = QRadioButton(texto_meses); self.rb_meses.toggled.connect(self.toggle_fechas); gl.addWidget(self.rb_meses)

        self.rb_rango = QRadioButton(t("lbl_exportar_rango")); gl.addWidget(self.rb_rango)

        h = QHBoxLayout()
        self.d_inicio = QDateEdit(QDate.currentDate().addMonths(-1)); self.d_inicio.setCalendarPopup(True); self.d_inicio.setDisplayFormat("yyyy-MM-dd"); self.d_inicio.setEnabled(False)
        self.d_fin = QDateEdit(QDate.currentDate()); self.d_fin.setCalendarPopup(True); self.d_fin.setDisplayFormat("yyyy-MM-dd"); self.d_fin.setEnabled(False)

        h.addWidget(QLabel(t("lbl_de"))); h.addWidget(self.d_inicio); h.addWidget(QLabel(t("lbl_a"))); h.addWidget(self.d_fin)
        gl.addLayout(h); gl.addSpacing(10)

        fila_u = QHBoxLayout()
        fila_u.addWidget(QLabel(tt("hdr_realizado_por", "Realizado por") + ":"))
        self.combo_usuario = QComboBox()
        self.combo_usuario.addItem(tt("filtro_todos", "Todos"), "TODOS")
        try:
            for u in usuarios.listar_usuarios():
                self.combo_usuario.addItem(u["nombre"], u["nombre"])
            self.combo_usuario.addItem(usuarios.ETIQUETA_HISTORICO, usuarios.ETIQUETA_HISTORICO)
        except Exception:
            pass
        fila_u.addWidget(self.combo_usuario, 1)
        gl.addLayout(fila_u)

        self.chk_graficos = QCheckBox(tt("chk_incluir_graficos_pdf", "Incluir página de gráficos y estadísticas"))
        self.chk_graficos.setChecked(True)
        gl.addWidget(self.chk_graficos)

        g.setLayout(gl); l.addWidget(g)
        b = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        b.button(QDialogButtonBox.StandardButton.Ok).setText(t("btn_aceptar"))
        b.button(QDialogButtonBox.StandardButton.Cancel).setText(t("btn_cancelar"))
        b.accepted.connect(self.accept); b.rejected.connect(self.reject)
        l.addWidget(b); self.setLayout(l)

    def toggle_fechas(self):
        estado = self.rb_rango.isChecked()
        self.d_inicio.setEnabled(estado)
        self.d_fin.setEnabled(estado)

    def get_data(self):
        usuario = self.combo_usuario.currentData()
        if usuario == "TODOS": usuario = None
        incluir_graficos = self.chk_graficos.isChecked()
        if self.rb_todo.isChecked():
            return "TODO", None, None, usuario, incluir_graficos
        elif self.rb_meses.isChecked():
            return "MESES", None, None, usuario, incluir_graficos
        else:
            return ("RANGO", self.d_inicio.date().toString("yyyy-MM-dd"),
                    self.d_fin.date().toString("yyyy-MM-dd"), usuario, incluir_graficos)


class DialogoFiltroTecnico(QDialog):
    def __init__(self, parent=None, titulo=None):
        super().__init__(parent)
        self.setWindowTitle(titulo or tt("title_filtrar_tecnico", "Filtrar por Técnico"))
        l = QVBoxLayout()
        fila = QHBoxLayout()
        fila.addWidget(QLabel(tt("hdr_realizado_por", "Realizado por") + ":"))
        self.combo_usuario = QComboBox()
        self.combo_usuario.addItem(tt("filtro_todos", "Todos"), "TODOS")
        try:
            for u in usuarios.listar_usuarios():
                self.combo_usuario.addItem(u["nombre"], u["nombre"])
            self.combo_usuario.addItem(usuarios.ETIQUETA_HISTORICO, usuarios.ETIQUETA_HISTORICO)
        except Exception:
            pass
        fila.addWidget(self.combo_usuario, 1)
        l.addLayout(fila)
        b = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        b.button(QDialogButtonBox.StandardButton.Ok).setText(t("btn_aceptar"))
        b.button(QDialogButtonBox.StandardButton.Cancel).setText(t("btn_cancelar"))
        b.accepted.connect(self.accept); b.rejected.connect(self.reject)
        l.addWidget(b); self.setLayout(l)

    def get_filtro(self):
        usuario = self.combo_usuario.currentData()
        return None if usuario == "TODOS" else usuario


class DialogoTiempoGuardado(QDialog):
    """Pide cuánto tiempo hacia atrás (desde hoy) se conservan los trabajos
    del historial: un número y una unidad (años, meses o días)."""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tt("title_tiempo_guardado", "Tiempo máximo de guardado de trabajos"))
        l = QVBoxLayout()
        lbl = QLabel(tt("lbl_tiempo_guardado", "Conservar los trabajos de los últimos:"))
        lbl.setWordWrap(True); l.addWidget(lbl)
        fila = QHBoxLayout()
        self.spin = QSpinBox(); self.spin.setRange(1, 999); self.spin.setValue(5)
        self.combo = QComboBox()
        self.combo.addItem(tt("unidad_anos", "años"), "anos")
        self.combo.addItem(tt("unidad_meses", "meses"), "meses")
        self.combo.addItem(tt("unidad_dias", "días"), "dias")
        fila.addWidget(self.spin); fila.addWidget(self.combo, 1)
        l.addLayout(fila)
        self.lbl_corte = QLabel(); self.lbl_corte.setWordWrap(True); self.lbl_corte.setStyleSheet("color: #c0392b;")
        l.addWidget(self.lbl_corte)
        self.spin.valueChanged.connect(self._actualizar); self.combo.currentIndexChanged.connect(self._actualizar)
        b = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        b.button(QDialogButtonBox.StandardButton.Ok).setText(t("btn_aceptar"))
        b.button(QDialogButtonBox.StandardButton.Cancel).setText(t("btn_cancelar"))
        b.accepted.connect(self.accept); b.rejected.connect(self.reject)
        l.addWidget(b); self.setLayout(l)
        self._actualizar()

    def fecha_corte(self):
        """Primer día que se conserva: se borra todo lo anterior a esta fecha."""
        n, hoy = self.spin.value(), QDate.currentDate()
        unidad = self.combo.currentData()
        if unidad == "anos": return hoy.addYears(-n)
        if unidad == "meses": return hoy.addMonths(-n)
        return hoy.addDays(-n)

    def _actualizar(self):
        corte = idiomas.formato_fecha_localizada(self.fecha_corte().toString("yyyy-MM-dd"))
        self.lbl_corte.setText(tt("lbl_se_borrara_antes_de", "Se borrarán los trabajos anteriores al {fecha}.").format(fecha=corte))
