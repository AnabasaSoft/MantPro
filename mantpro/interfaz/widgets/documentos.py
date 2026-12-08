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

"""Panel que acepta ficheros arrastrados desde el explorador (documentos de una máquina)."""

from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWidgets import QWidget


class ZonaSoltarFicheros(QWidget):
    """Un panel normal que, mientras [acepta] sea True, admite ficheros arrastrados encima y los da como lista de rutas
    locales en `ficheros_soltados`. Con [acepta] a False (quien no es administrador) ignora el arrastre."""
    ficheros_soltados = pyqtSignal(list)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.acepta = True
        self.setAcceptDrops(True)

    @staticmethod
    def _rutas(mime):
        return [u.toLocalFile() for u in mime.urls() if u.isLocalFile()]

    def dragEnterEvent(self, event):
        if self.acepta and self._rutas(event.mimeData()):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event):
        self.dragEnterEvent(event)

    def dropEvent(self, event):
        rutas = self._rutas(event.mimeData()) if self.acepta else []
        if rutas:
            event.acceptProposedAction()
            self.ficheros_soltados.emit(rutas)
        else:
            event.ignore()
