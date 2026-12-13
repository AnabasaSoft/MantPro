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

"""Cuadro de la primera vez: elegir el idioma de MantPro (se guarda y se puede cambiar desde el menú)."""

from PyQt6.QtWidgets import QDialog, QVBoxLayout, QLabel, QListWidget, QListWidgetItem, QPushButton
from PyQt6.QtCore import Qt

from ... import idiomas
from ...idiomas import t


class DialogoElegirIdioma(QDialog):
    """Lista de idiomas con su nombre propio. Al cambiar la selección se cambia el idioma
    en el acto y se retraducen el título, el texto y el botón. Cerrar con la X o Esc
    equivale a aceptar el idioma seleccionado: nunca sale de la aplicación."""

    def __init__(self, preseleccionado="en", parent=None):
        super().__init__(parent)
        # Ventana de nivel superior y modal a toda la aplicación: así en Wayland
        # no queda detrás de ninguna otra ventana de MantPro.
        self.setWindowFlag(Qt.WindowType.Window, True)
        self.setWindowModality(Qt.WindowModality.ApplicationModal)
        self.setMinimumWidth(360)
        validos = [c for c, _ in idiomas.IDIOMAS_DISPONIBLES]
        self._codigo = preseleccionado if preseleccionado in validos else "en"

        lay = QVBoxLayout(self)
        self.lbl_texto = QLabel()
        self.lbl_texto.setWordWrap(True)
        lay.addWidget(self.lbl_texto)
        self.lista = QListWidget()
        for codigo, nombre in idiomas.IDIOMAS_DISPONIBLES:
            it = QListWidgetItem(nombre)
            it.setData(Qt.ItemDataRole.UserRole, codigo)
            self.lista.addItem(it)
            if codigo == self._codigo:
                self.lista.setCurrentItem(it)
        lay.addWidget(self.lista)
        self.btn = QPushButton()
        self.btn.setDefault(True)
        lay.addWidget(self.btn)

        self.lista.currentItemChanged.connect(self._cambiada)
        self.lista.itemDoubleClicked.connect(lambda _it: self.accept())
        self.btn.clicked.connect(self.accept)
        idiomas.set_idioma(self._codigo)
        self._traducir()

    def _traducir(self):
        self.setWindowTitle(t("elegir_idioma_titulo"))
        self.lbl_texto.setText(t("elegir_idioma_texto"))
        self.btn.setText(t("elegir_idioma_continuar"))

    def _cambiada(self, actual, _anterior):
        if actual is None:
            return
        self._codigo = actual.data(Qt.ItemDataRole.UserRole)
        idiomas.set_idioma(self._codigo)
        self._traducir()

    def codigo(self):
        return self._codigo

    def mostrar(self):
        """Lo abre delante de todo y devuelve el código elegido."""
        self.show()
        self.raise_()
        self.activateWindow()
        self.lista.setFocus()
        self.exec()
        return self._codigo
