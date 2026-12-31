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

"""Diálogos de los estados de la orden: «Cambiar estado» (pestaña Pendientes) y Herramientas → «Plazos y motivos de
espera» (solo administradores; el núcleo lo vuelve a comprobar al guardar)."""

from PyQt6.QtCore import QEvent, Qt
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QGroupBox,
                             QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QPushButton,
                             QSpinBox, QVBoxLayout)

from ...idiomas import t
from ...nucleo import ordenes, pendientes, usuarios

PLAZOS_DE_ENTRADA = {"Crítica": 1, "Alta": 3, "Media": 15, "Baja": 30}      # la primera vez que se activan


def _botones(dialogo):
    caja = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
    caja.button(QDialogButtonBox.StandardButton.Ok).setText(t("btn_aceptar"))
    caja.button(QDialogButtonBox.StandardButton.Cancel).setText(t("btn_cancelar"))
    caja.accepted.connect(dialogo.accept)
    caja.rejected.connect(dialogo.reject)
    return caja


class DialogoEstadoPendientes(QDialog):
    def __init__(self, parent, filas):
        """[filas]: los pendientes elegidos, cada uno con asignado_id, estado y espera_motivo."""
        super().__init__(parent)
        self.setWindowTitle(t("ord_btn_cambiar"))
        self.setMinimumWidth(380)
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel(t("ord_campo_estado") + ":"))
        self.combo_estado = QComboBox()
        for estado in ordenes.ESTADOS:
            self.combo_estado.addItem(t(pendientes.CLAVES_ESTADO[estado]), estado)
        lay.addWidget(self.combo_estado)
        self.lbl_motivo = QLabel(t("ord_campo_motivo") + ":")
        lay.addWidget(self.lbl_motivo)
        self.combo_motivo = QComboBox()
        self.combo_motivo.addItem("—", None)
        for valor, texto in pendientes.opciones_motivo([f.get("espera_motivo") for f in filas]):
            self.combo_motivo.addItem(texto, valor)
        lay.addWidget(self.combo_motivo)
        self.lbl_nota = QLabel(t("ord_nota_asignar"))
        self.lbl_nota.setWordWrap(True)
        self.lbl_nota.setStyleSheet("color: gray;")
        lay.addWidget(self.lbl_nota)
        self.hay_sin_asignar = not usuarios.es_admin() and any(f.get("asignado_id") is None for f in filas)
        actual = filas[0].get("estado") if len(filas) == 1 else "en_curso"
        self.combo_estado.setCurrentIndex(max(0, self.combo_estado.findData(actual)))
        if len(filas) == 1:
            self.combo_motivo.setCurrentIndex(max(0, self.combo_motivo.findData(filas[0].get("espera_motivo"))))
        self.combo_estado.currentIndexChanged.connect(self._actualizar)
        lay.addWidget(_botones(self))
        self._actualizar()

    def _actualizar(self, *_):
        estado = self.combo_estado.currentData()
        self.lbl_motivo.setVisible(estado == "en_espera")
        self.combo_motivo.setVisible(estado == "en_espera")
        self.lbl_nota.setVisible(self.hay_sin_asignar and estado == "en_curso")
        self.adjustSize()

    def accept(self):
        if self.combo_estado.currentData() == "en_espera" and self.combo_motivo.currentData() is None:
            QMessageBox.warning(self, t("aviso"), t("ord_err_motivo"))
            return
        super().accept()

    def valores(self):
        """(estado, motivo)."""
        estado = self.combo_estado.currentData()
        return estado, self.combo_motivo.currentData() if estado == "en_espera" else None


class DialogoPlazosMotivos(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(t("ord_titulo_ajustes"))
        self.setMinimumWidth(460)
        lay = QVBoxLayout(self)
        plazos = ordenes.plazos()
        self.chk_proponer = QCheckBox(t("ord_chk_proponer"))
        self.chk_proponer.setChecked(bool(plazos))
        lay.addWidget(self.chk_proponer)
        self.grupo_plazos = QGroupBox(t("ord_grupo_plazos"))
        formulario = QFormLayout(self.grupo_plazos)
        self.spins = {}
        for prioridad in reversed(pendientes.PRIORIDADES):
            spin = QSpinBox()
            spin.setRange(-1, ordenes.MAX_PLAZO)          # -1 = sin fecha propuesta para esa prioridad
            spin.setSpecialValueText("—")
            spin.setValue(plazos.get(prioridad, -1) if plazos else PLAZOS_DE_ENTRADA[prioridad])
            spin.installEventFilter(self)
            formulario.addRow(t(pendientes.CLAVES_PRIORIDAD[prioridad]) + ":", spin)
            self.spins[prioridad] = spin
        self.grupo_plazos.setEnabled(bool(plazos))
        self.chk_proponer.toggled.connect(self.grupo_plazos.setEnabled)
        lay.addWidget(self.grupo_plazos)

        grupo = QGroupBox(t("aud_f_motivos_espera"))
        caja = QVBoxLayout(grupo)
        self.lista = QListWidget()
        self.lista.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        for motivo in ordenes.MOTIVOS:                    # los fijos: en gris y no se quitan
            fijo = QListWidgetItem(pendientes.texto_motivo(motivo))
            fijo.setFlags(Qt.ItemFlag.NoItemFlags)
            fijo.setForeground(QColor("gray"))            # los temas no atenúan solos los desactivados
            self.lista.addItem(fijo)
        for propio in ordenes.motivos_propios():
            self._anadir_propio(propio)
        caja.addWidget(self.lista)
        fila = QHBoxLayout()
        self.nuevo = QLineEdit()
        self.nuevo.setMaxLength(ordenes.MAX_LARGO_MOTIVO)
        self.nuevo.setPlaceholderText(t("ord_ph_motivo"))
        self.nuevo.installEventFilter(self)
        fila.addWidget(self.nuevo, 1)
        self.btn_anadir = QPushButton(t("btn_anadir"))
        self.btn_anadir.clicked.connect(self.anadir)
        fila.addWidget(self.btn_anadir)
        self.btn_quitar = QPushButton(t("btn_quitar"))
        self.btn_quitar.clicked.connect(self.quitar)
        fila.addWidget(self.btn_quitar)
        caja.addLayout(fila)
        lay.addWidget(grupo)
        botones = _botones(self)
        lay.addWidget(botones)

    def _anadir_propio(self, texto):
        self.lista.addItem(QListWidgetItem(texto))

    def propios(self):
        return [self.lista.item(i).text() for i in range(len(ordenes.MOTIVOS), self.lista.count())]

    def eventFilter(self, campo, evento):
        # «Intro» en el motivo nuevo lo añade y en los días solo da por escrito el número: nunca cierra el diálogo.
        # No vale quitar el botón por defecto: QDialogButtonBox vuelve a marcar «Aceptar» al mostrarse
        if evento.type() == QEvent.Type.KeyPress and evento.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if campo is self.nuevo:
                self.anadir()
            else:
                campo.interpretText()
            return True
        return super().eventFilter(campo, evento)

    def anadir(self):
        """Pasa lo escrito a la lista. False si no cabe (se avisa y lo escrito se conserva)."""
        texto = self.nuevo.text().strip()
        if not texto:
            return True
        if texto.casefold() not in {x.casefold() for x in self.propios()}:
            if len(self.propios()) >= ordenes.MAX_MOTIVOS:
                QMessageBox.warning(self, t("aviso"), t("ord_err_max_motivos").format(n=ordenes.MAX_MOTIVOS))
                return False
            self._anadir_propio(texto)
        self.nuevo.clear()
        return True

    def quitar(self):
        for item in self.lista.selectedItems():
            self.lista.takeItem(self.lista.row(item))

    def plazos(self):
        """{prioridad: días}; {} = desactivados."""
        if not self.chk_proponer.isChecked():
            return {}
        return {p: s.value() for p, s in self.spins.items() if s.value() >= 0}

    def accept(self):
        if not self.anadir():                           # lo escrito sin pulsar «Añadir» no se pierde
            return
        if self.chk_proponer.isChecked() and not self.plazos():
            QMessageBox.warning(self, t("aviso"), t("ord_err_sin_dias"))
            return
        try:
            ordenes.guardar_motivos(usuarios.SESION_ACTUAL, self.propios())
            ordenes.guardar_plazos(usuarios.SESION_ACTUAL, self.plazos())
        except ValueError as e:
            clave = "msg_solo_admin_accion" if str(e) == "solo_admin" else "ord_err_plazo"
            QMessageBox.warning(self, t("aviso"), t(clave))
            return
        super().accept()
