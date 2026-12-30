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
los idiomas menos el chino, que usa Noto Sans SC. En los demás idiomas, los datos escritos en chino (o japonés) salen
también con Noto Sans SC: en los párrafos, solo esos caracteres (parrafo()); en el resto, el texto entero
(fuente(texto), fuente_negrita(texto)).

Van en mantpro/recursos/fuentes/ (con sus licencias). Los informes piden aquí sus estilos (estilos()) y los nombres de
fuente (fuente(), fuente_negrita()) en el momento de generar cada PDF, porque dependen del idioma activo (en MantPro
Web, el de cada petición)."""

import os
import re
import threading

from .. import idiomas

_DEJAVU = ("DejaVuSans", "DejaVuSans-Bold")
_CHINA = ("NotoSansSC", "NotoSansSC-Bold")
_FICHEROS = {"NotoSansSC": "NotoSansSC-Regular"}      # las demás se llaman como su fichero

# Lo que DejaVu no tiene y Noto Sans SC sí: ideogramas, kana, puntuación china y formas de ancho completo.
_CJK = re.compile("[\u2e80-\u9fff\uf900-\ufaff\ufe30-\ufe4f\uff00-\uffef\U00020000-\U0003ffff]+")

# Relativa a este fichero: vale desde el código fuente, desde el paquete instalado y desde PyInstaller
# (que descomprime mantpro/recursos en sys._MEIPASS, con la misma ruta relativa).
CARPETA_FUENTES = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "recursos", "fuentes")

_cerrojo = threading.Lock()       # MantPro Web genera PDF desde varios hilos
_registradas = set()


def _familia(texto=""):
    """(normal, negrita) del idioma activo, o las chinas si [texto] lleva caracteres chinos; registradas en reportlab
    (cada familia, solo la primera vez que se pide: las chinas pesan unos 10 MB cada una)."""
    return _registrar(_CHINA if idiomas.get_idioma() == "zh" or _CJK.search(str(texto)) else _DEJAVU)


def _registrar(familia):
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


def fuente(texto=""):
    """Nombre de la fuente normal de los PDF en el idioma activo (la china si [texto] lleva caracteres chinos)."""
    return _familia(texto)[0]


def fuente_negrita(texto=""):
    """Nombre de la fuente en negrita de los PDF en el idioma activo (la china si [texto] lleva caracteres chinos)."""
    return _familia(texto)[1]


def fuente_latina():
    """DejaVu, sea cual sea el idioma: tiene símbolos que faltan en la china."""
    return _registrar(_DEJAVU)[0]


def parrafo(texto, estilo):
    """Paragraph de reportlab en el que los caracteres chinos salen con la fuente china (en su negrita si toca), sea
    cual sea el idioma. Los informes lo usan siempre en lugar de Paragraph."""
    from reportlab.platypus import Paragraph
    p = Paragraph(texto, estilo)
    if idiomas.get_idioma() == "zh" or not any(_CJK.search(getattr(f, "text", "") or "") for f in p.frags):
        return p
    normal, negrita = _familia("中")
    trozos = []
    for f in p.frags:
        contenido = getattr(f, "text", "") or ""
        if not _CJK.search(contenido):
            trozos.append(f)
            continue
        letra_china = negrita if "Bold" in f.fontName else normal
        fin = 0
        for m in _CJK.finditer(contenido):
            if m.start() > fin:
                trozos.append(f.clone(text=contenido[fin:m.start()]))
            trozos.append(f.clone(text=m.group(), fontName=letra_china))
            fin = m.end()
        if fin < len(contenido):
            trozos.append(f.clone(text=contenido[fin:]))
    p.frags = trozos
    return p


def ajuste():
    """wordWrap de los párrafos: «CJK» en chino (no lleva espacios y, sin eso, las líneas no se cortan) o None."""
    return "CJK" if idiomas.get_idioma() == "zh" else None


def partir(texto, nombre_fuente, tam, ancho):
    """Líneas de [texto] que caben en [ancho] puntos, para dibujar directamente en el canvas (como simpleSplit, pero
    en chino, por idioma o por el propio texto, corta también entre caracteres)."""
    from reportlab.lib.textsplit import wordSplit
    from reportlab.lib.utils import simpleSplit
    if not ajuste() and not _CJK.search(str(texto)):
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
