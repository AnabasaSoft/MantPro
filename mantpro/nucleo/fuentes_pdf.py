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
"""Fuentes de los PDF, incrustadas (las Helvetica de serie de PDF no tienen cirílico ni chino): DejaVu Sans en todos
los idiomas menos el chino, que usa Noto Sans SC.

Van en mantpro/recursos/fuentes/ (con sus licencias). Los informes piden aquí sus estilos (estilos()) y los nombres de
fuente (fuente(), fuente_negrita()) en el momento de generar cada PDF, porque dependen del idioma activo (en MantPro
Web, el de cada petición)."""

import os
import threading

from .. import idiomas

_DEJAVU = ("DejaVuSans", "DejaVuSans-Bold")
_CHINA = ("NotoSansSC", "NotoSansSC-Bold")
_FICHEROS = {"NotoSansSC": "NotoSansSC-Regular"}      # las demás se llaman como su fichero

# Relativa a este fichero: vale desde el código fuente, desde el paquete instalado y desde PyInstaller
# (que descomprime mantpro/recursos en sys._MEIPASS, con la misma ruta relativa).
CARPETA_FUENTES = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "recursos", "fuentes")

_cerrojo = threading.Lock()       # MantPro Web genera PDF desde varios hilos
_registradas = set()


def _familia():
    """(normal, negrita) del idioma activo, registradas en reportlab (cada familia, solo la primera vez que se
    pide: las chinas pesan unos 10 MB cada una)."""
    familia = _CHINA if idiomas.get_idioma() == "zh" else _DEJAVU
    with _cerrojo:
        if familia not in _registradas:
            from reportlab.pdfbase import pdfmetrics
            from reportlab.pdfbase.ttfonts import TTFont
            for nombre in familia:
                pdfmetrics.registerFont(TTFont(nombre, os.path.join(CARPETA_FUENTES, f"{_FICHEROS.get(nombre, nombre)}.ttf")))
            # No llevamos cursiva: <i> sale en redonda.
            normal, negrita = familia
            pdfmetrics.registerFontFamily(normal, normal=normal, bold=negrita, italic=normal, boldItalic=negrita)
            _registradas.add(familia)
    return familia


def fuente():
    """Nombre de la fuente normal de los PDF en el idioma activo."""
    return _familia()[0]


def fuente_negrita():
    """Nombre de la fuente en negrita de los PDF en el idioma activo."""
    return _familia()[1]


def ajuste():
    """wordWrap de los párrafos: «CJK» en chino (no lleva espacios y, sin eso, las líneas no se cortan) o None."""
    return "CJK" if idiomas.get_idioma() == "zh" else None


def partir(texto, nombre_fuente, tam, ancho):
    """Líneas de [texto] que caben en [ancho] puntos, para dibujar directamente en el canvas (como simpleSplit, pero
    en chino corta también entre caracteres)."""
    from reportlab.lib.textsplit import wordSplit
    from reportlab.lib.utils import simpleSplit
    if not ajuste():
        return simpleSplit(texto, nombre_fuente, tam, ancho)
    return [trozo for linea in str(texto).split("\n") for _, trozo in wordSplit(linea, ancho, nombre_fuente, tam)]


def estilos():
    """getSampleStyleSheet() con la fuente del idioma en lugar de Helvetica. Los ParagraphStyle que los informes
    crean a partir de estos (parent=) heredan también el ajuste de línea."""
    from reportlab.lib.styles import getSampleStyleSheet
    normal, negrita = _familia()
    hoja = getSampleStyleSheet()
    for estilo in hoja.byName.values():
        for atributo in ("fontName", "bulletFontName"):
            nombre = getattr(estilo, atributo, "")
            if nombre.startswith(("Helvetica", "Times")):
                setattr(estilo, atributo, negrita if "Bold" in nombre else normal)
        if ajuste() and hasattr(estilo, "wordWrap"):
            estilo.wordWrap = ajuste()
    return hoja
