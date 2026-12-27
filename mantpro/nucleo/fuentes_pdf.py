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
"""Fuente de los PDF: DejaVu Sans, incrustada (las Helvetica de serie de PDF no tienen cirílico).

Va en mantpro/recursos/fuentes/ (con su licencia) y se usa en todos los idiomas. Los informes piden aquí sus
estilos (estilos()) y los nombres de fuente (FUENTE, FUENTE_NEGRITA)."""

import os
import threading

FUENTE = "DejaVuSans"
FUENTE_NEGRITA = "DejaVuSans-Bold"

# Relativa a este fichero: vale desde el código fuente, desde el paquete instalado y desde PyInstaller
# (que descomprime mantpro/recursos en sys._MEIPASS, con la misma ruta relativa).
CARPETA_FUENTES = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "recursos", "fuentes")

_cerrojo = threading.Lock()       # MantPro Web genera PDF desde varios hilos
_registradas = False


def registrar():
    """Registra las dos fuentes en reportlab (solo la primera vez)."""
    global _registradas
    with _cerrojo:
        if _registradas:
            return
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.ttfonts import TTFont
        for nombre in (FUENTE, FUENTE_NEGRITA):
            pdfmetrics.registerFont(TTFont(nombre, os.path.join(CARPETA_FUENTES, f"{nombre}.ttf")))
        # No llevamos cursiva: <i> sale en redonda.
        pdfmetrics.registerFontFamily(FUENTE, normal=FUENTE, bold=FUENTE_NEGRITA, italic=FUENTE,
                                      boldItalic=FUENTE_NEGRITA)
        _registradas = True


def estilos():
    """getSampleStyleSheet() con DejaVu en lugar de Helvetica."""
    from reportlab.lib.styles import getSampleStyleSheet
    registrar()
    hoja = getSampleStyleSheet()
    for estilo in hoja.byName.values():
        for atributo in ("fontName", "bulletFontName"):
            nombre = getattr(estilo, atributo, "")
            if nombre.startswith(("Helvetica", "Times")):
                setattr(estilo, atributo, FUENTE_NEGRITA if "Bold" in nombre else FUENTE)
    return hoja
