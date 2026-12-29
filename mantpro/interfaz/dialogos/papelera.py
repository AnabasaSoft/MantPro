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

"""Herramientas → Papelera: lo borrado (trabajos, pendientes y avisos) durante los últimos días, para restaurarlo.
Todos los usuarios con acceso la ven (un técnico, solo lo que ha borrado él); eliminar definitivamente, vaciarla y
cambiar los días que se guarda es cosa del administrador."""

import os

from PyQt6.QtCore import QSize, Qt
from PyQt6.QtGui import QIcon
from PyQt6.QtWidgets import (QAbstractItemView, QComboBox, QDialog, QHBoxLayout, QHeaderView, QLabel, QMessageBox,
                             QPushButton, QSpinBox, QTableWidget, QTableWidgetItem, QVBoxLayout)

from ...idiomas import formato_fecha_localizada, t
from ..comun import pixmap_de, tt
from ...nucleo import papelera, seguridad, usuarios


def nombres_tipo():
    return {"trabajo": tt("papelera_tipo_trabajo", "Trabajo"), "pendiente": tt("papelera_tipo_pendiente", "Pendiente"),
            "aviso": tt("papelera_tipo_aviso", "Aviso"), "foto": tt("papelera_tipo_foto", "Foto")}


def miniatura(nombre):
    """El icono de la foto [nombre] de la carpeta de fotos (nulo si es un vídeo o no está)."""
    ruta = os.path.join(papelera.carpeta_fotos(), nombre or "")
    if not nombre or seguridad.es_video(nombre) or not os.path.isfile(ruta):
        return QIcon()
    pixmap = pixmap_de(ruta)
    return QIcon() if pixmap.isNull() else QIcon(
        pixmap.scaled(64, 64, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))


def fecha_hora(fecha_borrado):
    """«2026-12-17 10:30:00» con la fecha en el formato del idioma («17/12/2026 10:30»)."""
    return f"{formato_fecha_localizada((fecha_borrado or '')[:10])} {(fecha_borrado or '')[11:16]}".strip()


class DialogoPapelera(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.db = parent.db
        self.admin = usuarios.es_admin()
        self.setWindowTitle(tt("papelera_titulo", "Papelera de reciclaje"))
        self.resize(900, 520)
        lay = QVBoxLayout(self)

        filtro = QHBoxLayout()
        filtro.addWidget(QLabel(tt("papelera_col_tipo", "Tipo") + ":"))
        self.combo_tipo = QComboBox()
        self.combo_tipo.addItem(tt("papelera_tipo_todos", "Todos"), None)
        for clave, nombre in nombres_tipo().items():
            self.combo_tipo.addItem(nombre, clave)
        self.combo_tipo.currentIndexChanged.connect(self.cargar)
        filtro.addWidget(self.combo_tipo)
        filtro.addStretch()
        if self.admin:
            filtro.addWidget(QLabel(tt("papelera_lbl_dias", "Días en la papelera") + ":"))
            self.spin_dias = QSpinBox()
            self.spin_dias.setRange(1, papelera.DIAS_MAX)
            self.spin_dias.setValue(papelera.dias())
            self.spin_dias.editingFinished.connect(self.cambiar_dias)
            filtro.addWidget(self.spin_dias)
        lay.addLayout(filtro)

        self.tabla = QTableWidget(0, 5)
        self.tabla.setHorizontalHeaderLabels([tt("papelera_col_tipo", "Tipo"), tt("papelera_col_titulo", "Título"),
                                              tt("papelera_col_borrado", "Borrado el"), tt("papelera_col_por", "Borrado por"),
                                              tt("papelera_col_quedan", "Quedan (días)")])
        self.tabla.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.tabla.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.tabla.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.tabla.setAlternatingRowColors(True)
        self.tabla.setIconSize(QSize(64, 64))
        self.tabla.verticalHeader().setVisible(False)
        cab = self.tabla.horizontalHeader()
        cab.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        for c in (0, 2, 3, 4):
            cab.setSectionResizeMode(c, QHeaderView.ResizeMode.ResizeToContents)
        lay.addWidget(self.tabla, 1)
        self.lbl_vacia = QLabel(tt("papelera_vacia", "La papelera está vacía."))
        self.lbl_vacia.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(self.lbl_vacia)

        botones = QHBoxLayout()
        self.btn_restaurar = QPushButton(tt("papelera_btn_restaurar", "♻️ Restaurar"))
        self.btn_restaurar.clicked.connect(self.restaurar)
        botones.addWidget(self.btn_restaurar)
        if self.admin:
            self.btn_eliminar = QPushButton(tt("papelera_btn_eliminar", "Eliminar definitivamente"))
            self.btn_eliminar.clicked.connect(self.eliminar)
            botones.addWidget(self.btn_eliminar)
            self.btn_vaciar = QPushButton(tt("papelera_btn_vaciar", "Vaciar papelera"))
            self.btn_vaciar.clicked.connect(self.vaciar)
            botones.addWidget(self.btn_vaciar)
        botones.addStretch()
        cerrar = QPushButton(t("btn_cerrar"))
        cerrar.clicked.connect(self.accept)
        botones.addWidget(cerrar)
        lay.addLayout(botones)
        self.cargar()

    def cargar(self, *_):
        try:
            entradas = papelera.listar(self.db, usuarios.SESION_ACTUAL, self.combo_tipo.currentData())
        except ValueError:
            entradas = []
        nombres = nombres_tipo()
        self.tabla.setRowCount(len(entradas))
        for fila, e in enumerate(entradas):
            valores = (nombres.get(e["tipo"], e["tipo"]), e["titulo"], fecha_hora(e["fecha_borrado"]),
                       e["borrado_por_nombre"], str(e["dias_restantes"]))
            for col, valor in enumerate(valores):
                item = QTableWidgetItem(valor)
                if col == 0:
                    item.setData(Qt.ItemDataRole.UserRole, e["id"])
                elif col == 1 and e["tipo"] == "foto":
                    item.setIcon(miniatura(e["nombre"]))
                self.tabla.setItem(fila, col, item)
            # las filas con miniatura, más altas
            self.tabla.setRowHeight(fila, 70 if e["tipo"] == "foto" else self.tabla.verticalHeader().defaultSectionSize())
        self.lbl_vacia.setVisible(not entradas)
        self.tabla.setVisible(bool(entradas))

    def _ids(self):
        filas = sorted({i.row() for i in self.tabla.selectedIndexes()})
        return [self.tabla.item(f, 0).data(Qt.ItemDataRole.UserRole) for f in filas]

    def _refrescar_ventana(self):
        padre = self.parent()
        if padre is not None and hasattr(padre, "refresh_all"):
            padre.refresh_all()

    def restaurar(self):
        ids = self._ids()
        if not ids:
            return
        motivos = set()
        try:
            n, saltados = papelera.restaurar(self.db, usuarios.SESION_ACTUAL, ids, motivos)
        except ValueError as e:
            QMessageBox.warning(self, t("aviso"), papelera.texto_error(str(e)))
            return
        if saltados:
            aviso = tt("papelera_msg_saltados", "{n} elemento(s) no se han podido restaurar (no tienes permiso o ya no están).").format(n=saltados)
            if "padre_no_existe" in motivos:
                aviso += "\n\n" + tt("papelera_err_padre_no_existe", "Restaura antes el trabajo o pendiente al que pertenece la foto.")
            QMessageBox.information(self, t("aviso"), aviso)
        self.cargar()
        if n:
            self._refrescar_ventana()

    def _confirmar(self, texto):
        msg = QMessageBox(self)
        msg.setIcon(QMessageBox.Icon.Warning)
        msg.setWindowTitle(tt("papelera_titulo", "Papelera de reciclaje"))
        msg.setText(texto)
        si = msg.addButton(t("btn_si"), QMessageBox.ButtonRole.YesRole)
        msg.addButton(t("btn_no"), QMessageBox.ButtonRole.NoRole)
        msg.exec()
        return msg.clickedButton() == si

    def eliminar(self):
        ids = self._ids()
        if not ids or not self._confirmar(tt(
                "papelera_msg_eliminar", "¿Eliminar definitivamente {n} elemento(s)? No se podrán recuperar.").format(n=len(ids))):
            return
        try:
            papelera.eliminar(self.db, usuarios.SESION_ACTUAL, ids)
        except ValueError as e:
            QMessageBox.warning(self, t("aviso"), papelera.texto_error(str(e)))
        self.cargar()

    def vaciar(self):
        total = self.tabla.rowCount()
        if self.combo_tipo.currentData() is not None:       # el filtro no limita: «vaciar» es toda la papelera
            total = len(papelera.listar(self.db, usuarios.SESION_ACTUAL))
        if not total or not self._confirmar(tt(
                "papelera_msg_vaciar", "¿Vaciar la papelera? Se eliminarán definitivamente {n} elemento(s) y no se podrán recuperar.").format(n=total)):
            return
        try:
            papelera.vaciar(self.db, usuarios.SESION_ACTUAL)
        except ValueError as e:
            QMessageBox.warning(self, t("aviso"), papelera.texto_error(str(e)))
        self.cargar()

    def cambiar_dias(self):
        if getattr(self, "_cambiando", False):      # el cuadro de confirmación vuelve a disparar editingFinished: no se reentra
            return
        self._cambiando = True
        try:
            nuevo = self.spin_dias.value()
            actual = papelera.dias()
            if nuevo != actual:
                if nuevo < actual:      # guardar menos días elimina lo que lleve más tiempo: se avisa antes
                    caducarian = papelera.caducarian(self.db, nuevo)
                    if caducarian and not self._confirmar(tt(
                            "papelera_msg_reducir", "Con {dias} días se eliminarán definitivamente {n} elemento(s) que llevan más tiempo en la papelera. ¿Continuar?"
                            ).format(dias=nuevo, n=caducarian)):
                        nuevo = actual
                if nuevo != actual:
                    try:
                        papelera.fijar_dias(usuarios.SESION_ACTUAL, nuevo)
                    except ValueError as e:
                        QMessageBox.warning(self, t("aviso"), papelera.texto_error(str(e)))
            self.spin_dias.blockSignals(True)      # el cuadro siempre muestra lo que de verdad está guardado
            self.spin_dias.setValue(papelera.dias())
            self.spin_dias.blockSignals(False)
        finally:
            self._cambiando = False
        self.cargar()
