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

"""Lienzo para firmar con el ratón, el lápiz o el dedo (sin lógica de negocio: solo dibuja y da el PNG)."""

from PyQt6.QtCore import QBuffer, QByteArray, QIODevice, QPointF, QSize, Qt
from PyQt6.QtGui import QColor, QImage, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import QWidget, QSizePolicy

from ...idiomas import t


class LienzoFirma(QWidget):
    """Zona blanca donde se firma. Cada trazo es un QPainterPath; `borrar()` lo deja vacío."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(360, 160)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.setToolTip(t("firma_lienzo_tip"))
        self.setAttribute(Qt.WidgetAttribute.WA_AcceptTouchEvents, False)   # el táctil llega como ratón
        self._trazos = []             # lista de QPainterPath ya terminados
        self._actual = None           # el trazo que se está dibujando

    # ---- estado
    def esta_vacio(self):
        return not self._trazos and self._actual is None

    def borrar(self):
        self._trazos = []
        self._actual = None
        self.update()

    # ---- ratón / lápiz / táctil
    def mousePressEvent(self, e):
        if e.button() != Qt.MouseButton.LeftButton:
            return
        p = e.position()
        self._actual = QPainterPath(p)
        self._actual.lineTo(p + QPointF(0.01, 0))      # un toque sin mover deja un punto
        self.update()

    def mouseMoveEvent(self, e):
        if self._actual is not None:
            self._actual.lineTo(e.position())
            self.update()

    def mouseReleaseEvent(self, e):
        if self._actual is not None:
            self._trazos.append(self._actual)
            self._actual = None
            self.update()

    # ---- dibujo
    def _dibujar(self, pintor):
        pluma = QPen(QColor("#111111"), 3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        pintor.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        pintor.setPen(pluma)
        for trazo in self._trazos + ([self._actual] if self._actual is not None else []):
            pintor.drawPath(trazo)

    def paintEvent(self, _e):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("#ffffff"))
        p.setPen(QPen(QColor("#b0b0b0"), 1, Qt.PenStyle.DashLine))      # la línea donde firmar
        y = int(self.height() * 0.75)
        p.drawLine(16, y, self.width() - 16, y)
        self._dibujar(p)
        p.end()

    def png_bytes(self):
        """La firma como PNG (fondo blanco, trazo negro) o None si está vacía."""
        if self.esta_vacio():
            return None
        imagen = QImage(self.size() if not self.size().isEmpty() else QSize(480, 200), QImage.Format.Format_RGB32)
        imagen.fill(QColor("#ffffff"))
        p = QPainter(imagen)
        self._dibujar(p)
        p.end()
        datos = QByteArray()
        buf = QBuffer(datos)
        buf.open(QIODevice.OpenModeFlag.WriteOnly)
        imagen.save(buf, "PNG")
        buf.close()
        return bytes(datos)
