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

"""Mini encuesta anónima al abrir MantPro (la lógica y el envío están en nucleo/encuesta.py)."""

from PyQt6.QtCore import QTimer
from PyQt6.QtWidgets import QApplication, QMessageBox

from ...idiomas import t, get_idioma
from ...nucleo import encuesta

SEGUNDOS_PRIMER_INTENTO_ENCUESTA = 15   # tras abrir: primer intento de enseñar el cuadro
SEGUNDOS_REINTENTO_ENCUESTA = 4         # si la ventana no está a la vista y activa o hay otro cuadro abierto
SEGUNDOS_ENVIO_ENCUESTA = 20            # tras abrir: envía lo pendiente (en un hilo)


class AccionesEncuesta:

    def iniciar_encuesta(self):
        """Se llama una vez, al crear la ventana: cuenta el arranque, programa el envío de lo pendiente
        y, si toca, el cuadro."""
        try:
            estado = encuesta.registrar_arranque()
            encuesta.enviar_en_segundo_plano(SEGUNDOS_ENVIO_ENCUESTA)
            if encuesta.debe_mostrarse(estado):
                self.temporizador_encuesta = QTimer(self)
                self.temporizador_encuesta.setSingleShot(True)
                self.temporizador_encuesta.timeout.connect(self._intentar_encuesta)
                self.temporizador_encuesta.start(SEGUNDOS_PRIMER_INTENTO_ENCUESTA * 1000)
        except Exception:
            pass        # la encuesta nunca debe romper el arranque

    def _intentar_encuesta(self):
        # Wayland (KDE): solo con la ventana a la vista y activa y ningún otro cuadro modal abierto; el cuadro es hijo
        # modal de la ventana y NO se sube ni se activa la ventana principal (se quedaría detrás de él).
        if not (self.isVisible() and not self.isMinimized() and self.isActiveWindow()) \
                or QApplication.activeModalWidget() is not None:
            self.temporizador_encuesta.start(SEGUNDOS_REINTENTO_ENCUESTA * 1000)
            return
        try:
            self._mostrar_encuesta()
        except Exception:
            pass

    def _mostrar_encuesta(self):
        from ..dialogos.encuesta import DialogoEncuesta, ACCION_ENVIAR, ACCION_RECHAZAR
        dlg = DialogoEncuesta(self)
        dlg.exec()
        idioma = get_idioma()
        if dlg.accion == ACCION_ENVIAR:
            encuesta.contestar(dlg.respuestas(), dlg.texto_libre(), idioma)
        elif dlg.accion == ACCION_RECHAZAR:
            encuesta.rechazar(idioma)
        else:
            encuesta.posponer(idioma)
        encuesta.enviar_en_segundo_plano()
        if dlg.accion == ACCION_ENVIAR:
            QMessageBox.information(self, t("encuesta_titulo"), t("encuesta_gracias"))
