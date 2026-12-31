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

"""Campo «Fecha límite» de un pendiente (casilla y selector de fecha), en «Nuevo trabajo» y en «Editar»."""

from PyQt6.QtCore import QDate
from PyQt6.QtWidgets import QCheckBox, QDateEdit, QHBoxLayout, QWidget

from ...idiomas import t
from ...nucleo import ordenes
from ..dialogos.contratas import formato_qdate


class CampoFechaLimite(QWidget):
    """Sin marcar = sin fecha. [a_mano] queda a True en cuanto el usuario la toca: desde entonces no se le propone otra."""

    def __init__(self, parent=None):
        super().__init__(parent)
        fila = QHBoxLayout(self)
        fila.setContentsMargins(0, 0, 0, 0)
        self.casilla = QCheckBox(t("ord_campo_limite"))
        fila.addWidget(self.casilla)
        self.fecha = QDateEdit()
        self.fecha.setCalendarPopup(True)
        self.fecha.setDisplayFormat(formato_qdate())
        self.fecha.setDateRange(QDate(2000, 1, 1), QDate(2100, 12, 31))
        fila.addWidget(self.fecha, 1)
        self.poner(None)
        self.casilla.toggled.connect(self._tocada)
        self.fecha.dateChanged.connect(self._tocada)

    def _tocada(self, *_):
        self.a_mano = True
        self.fecha.setEnabled(self.casilla.isChecked())

    def poner(self, fecha):
        """Enseña [fecha] (AAAA-MM-DD o None) sin contarlo como cambio del usuario."""
        dia = QDate.fromString(fecha or "", "yyyy-MM-dd")
        for w, valor in ((self.casilla, dia.isValid()), (self.fecha, dia if dia.isValid() else QDate.currentDate())):
            w.blockSignals(True)
            w.setChecked(valor) if w is self.casilla else w.setDate(valor)
            w.blockSignals(False)
        self.fecha.setEnabled(dia.isValid())
        self.a_mano = False

    def proponer(self, prioridad):
        """La fecha propuesta para [prioridad] (sin marcar si no hay plazo), mientras no se haya tocado a mano."""
        if not self.a_mano:
            self.poner(ordenes.fecha_propuesta(prioridad))

    def valor(self):
        """AAAA-MM-DD, o None sin fecha."""
        return self.fecha.date().toString("yyyy-MM-dd") if self.casilla.isChecked() else None
