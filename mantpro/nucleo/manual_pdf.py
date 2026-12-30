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

"""El manual de ayuda en PDF: portada, índice con páginas, un capítulo por apartado y capturas de pantalla.

Sale del mismo manual que abre el menú Ayuda (mantpro/idiomas/ayuda/<idioma>.html), así que no hay que mantenerlo aparte.
Lo usan el PC (ventana de Instrucciones), MantPro Web y la web pública (MantPro-Cloud/web/fuente/generar_manuales.py).

Las capturas están en mantpro/recursos/manual/<idioma>/<apartado>.png, con datos de demostración (las saca
herramientas/capturas_manual.py). Si a un apartado le falta la suya, sale sin ella.

El HTML del manual solo lleva h1-h3, p, ul, ol, li, b, i, code y a. Los emojis no están en las fuentes de los PDF: salen
como imagen (mantpro/recursos/manual/emojis/<código>.png, del mismo guion) o, si no hay, se quitan."""

import os
import re
from html.parser import HTMLParser
from xml.sax.saxutils import escape, quoteattr, unescape

from .. import idiomas
from . import fuentes_pdf

_PAQUETE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CARPETA_AYUDA = os.path.join(_PAQUETE, "idiomas", "ayuda")
CARPETA_CAPTURAS = os.path.join(_PAQUETE, "recursos", "manual")
CARPETA_EMOJIS = os.path.join(CARPETA_CAPTURAS, "emojis")
AZUL, GRIS = "#1f4e79", "#5d6d7e"
WEB = "https://mantpro-cloud.com"
MARGEN = 56


def nombre_fichero():
    return f"MantPro-manual-{idiomas.get_idioma()}.pdf"


def _leer(idioma):
    ruta = os.path.join(CARPETA_AYUDA, f"{idioma}.html")
    with open(ruta if os.path.isfile(ruta) else os.path.join(CARPETA_AYUDA, "es.html"), encoding="utf-8") as f:
        return f.read()


def _sin_marcas(texto):
    return re.sub(r"<[^>]*>", "", texto).strip()


class _Lector(HTMLParser):
    """El HTML del manual en bloques: [(tipo, nivel, viñeta, ancla, texto con las marcas de reportlab)], con tipo h1, h2, h3,
    p o li. [glifos](texto) lo deja con lo que se puede pintar, ya escapado."""

    def __init__(self, glifos):
        super().__init__(convert_charrefs=True)
        self.bloques, self.glifos = [], glifos
        self.listas = []                     # [tipo, por dónde va] de cada lista abierta
        self.tipo, self.ancla, self.texto, self.cierres = None, "", "", []
        self.vineta = ""

    def _cerrar(self):
        """Guarda el bloque abierto, si tiene algo."""
        texto = re.sub(r"\s+", " ", self.texto).strip()
        if self.tipo and _sin_marcas(texto):
            self.bloques.append((self.tipo, len(self.listas), self.vineta, self.ancla, texto))
            self.vineta = ""                 # si el <li> sigue después de una lista interior, sin repetirla
        self.texto, self.ancla = "", ""

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag in ("ul", "ol"):
            self._cerrar()
            self.listas.append([tag, 0])
        elif tag in ("h1", "h2", "h3", "p", "li"):
            self._cerrar()
            self.tipo = tag
            if tag == "li" and self.listas:
                self.listas[-1][1] += 1
                self.vineta = f"{self.listas[-1][1]}." if self.listas[-1][0] == "ol" else "•"
        elif tag == "a" and a.get("name"):
            self.ancla = a["name"]
            self.cierres.append("")
        elif tag in ("b", "i", "code", "a"):
            abre, cierra = {"b": ("<b>", "</b>"), "i": (f'<font color="{AZUL}">', "</font>"),
                            "code": ('<font color="#a04000">', "</font>"),
                            "a": (f'<a href={quoteattr(a.get("href") or "#")} color="#2471a3">', "</a>")}[tag]
            self.texto += abre
            self.cierres.append(cierra)

    def handle_endtag(self, tag):
        if tag in ("ul", "ol"):
            self._cerrar()
            if self.listas:
                self.listas.pop()
        elif tag in ("h1", "h2", "h3", "p", "li"):
            self._cerrar()
            self.tipo = "li" if self.listas and tag != "li" else None
        elif tag in ("b", "i", "code", "a") and self.cierres:
            self.texto += self.cierres.pop()

    def handle_data(self, datos):
        self.texto += self.glifos(datos)


def _pintable():
    """Función que deja un texto con lo que se puede pintar: cada carácter con la fuente del idioma o, si no lo tiene, con
    la otra; los emojis, como imagen."""
    from reportlab.pdfbase import pdfmetrics
    normal = fuentes_pdf.fuente()
    con = pdfmetrics.getFont(normal).face.charToGlyph
    otra = fuentes_pdf.fuente_latina() if normal != fuentes_pdf.fuente_latina() else None
    con_otra = pdfmetrics.getFont(otra).face.charToGlyph if otra else {}

    emojis = {os.path.splitext(f)[0] for f in os.listdir(CARPETA_EMOJIS)} if os.path.isdir(CARPETA_EMOJIS) else set()

    def limpio(texto):
        salida = []
        for c in texto:
            if c.isspace():
                salida.append(" ")
            elif 0xFE00 <= ord(c) <= 0xFE0F or c == "\u200d":
                continue                     # variantes de emoji: no se ven
            elif f"{ord(c):x}" in emojis:
                ruta = os.path.join(CARPETA_EMOJIS, f"{ord(c):x}.png").replace(os.sep, "/")
                salida.append(f'<img src={quoteattr(ruta)} width="10.5" height="10.5" valign="-2"/>')
            elif ord(c) in con:
                salida.append(escape(c))
            elif ord(c) in con_otra:
                salida.append(f'<font name="{otra}">{escape(c)}</font>')
        return "".join(salida)
    return limpio


def bloques(idioma=None):
    """Los bloques del manual (ver _Lector) en [idioma] (por defecto, el activo)."""
    lector = _Lector(_pintable())
    lector.feed(_leer(idioma or idiomas.get_idioma()))
    lector.close()
    return lector.bloques


def _captura(ancla, ancho):
    from reportlab.lib import colors
    from reportlab.platypus import Image, Table, TableStyle
    for idioma in (idiomas.get_idioma(), "en"):
        ruta = os.path.join(CARPETA_CAPTURAS, idioma, f"{ancla}.png")
        if os.path.isfile(ruta):
            imagen = Image(ruta)
            imagen.drawHeight, imagen.drawWidth = ancho * imagen.imageHeight / imagen.imageWidth, ancho
            marco = Table([[imagen]], colWidths=[ancho], rowHeights=[imagen.drawHeight])
            marco.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 0.6, colors.HexColor("#aeb6bf"))]
                                      + [(f"{lado}PADDING", (0, 0), (-1, -1), 0) for lado in ("LEFT", "RIGHT", "TOP", "BOTTOM")]))
            return marco
    return None


def generar(destino, version=""):
    """Escribe el manual en [destino] (ruta o fichero abierto) en el idioma activo. La [version], en la portada
    (si es un número: al ejecutar desde el código fuente no lo es)."""
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.pdfbase.pdfmetrics import stringWidth
    from reportlab.platypus import (BaseDocTemplate, CondPageBreak, Frame, KeepTogether, NextPageTemplate, PageBreak, PageTemplate,
                                    Paragraph, Spacer)
    from reportlab.platypus.tableofcontents import TableOfContents
    partes = bloques()
    titulo = unescape(_sin_marcas(next(p[4] for p in partes if p[0] == "h1")))
    primero = next(i for i, p in enumerate(partes) if p[0] == "h2")
    # De la introducción solo vale el primer párrafo: el resto explica cómo moverse por la ventana de ayuda
    presentacion = next((p[4] for p in partes[:primero] if p[0] == "p"), "")
    normal, negrita = fuentes_pdf.fuente(), fuentes_pdf.fuente_negrita()
    ancho, alto = A4
    util = ancho - 2 * MARGEN
    azul, gris = colors.HexColor(AZUL), colors.HexColor(GRIS)
    ajuste = {"wordWrap": fuentes_pdf.ajuste()} if fuentes_pdf.ajuste() else {}
    texto = ParagraphStyle("ManTexto", fontName=normal, fontSize=9.5, leading=14, spaceAfter=6, **ajuste)
    capitulo = ParagraphStyle("ManH2", parent=texto, fontName=negrita, fontSize=17, leading=22, textColor=azul, spaceAfter=10)
    apartado = ParagraphStyle("ManH3", parent=texto, fontName=negrita, fontSize=12, leading=16, textColor=azul, spaceBefore=8, spaceAfter=5)
    listas = [ParagraphStyle(f"ManLi{n}", parent=texto, leftIndent=14 * n + 4, bulletIndent=14 * (n - 1) + 4, bulletFontName=normal,
                             bulletFontSize=9.5, spaceAfter=4) for n in range(1, 5)]
    lema = ParagraphStyle("ManLema", parent=texto, fontSize=11, leading=17, textColor=gris, alignment=1, **ajuste)

    def portada(c, _doc):
        c.saveState()
        c.setFillColor(azul)
        c.rect(0, alto * 0.42, ancho, alto * 0.58, stroke=0, fill=1)
        logo = os.path.join(CARPETA_CAPTURAS, "logo.png")
        if os.path.isfile(logo):
            c.drawImage(logo, ancho / 2 - 75, alto * 0.70, 150, 150, mask="auto", preserveAspectRatio=True)
        c.setFillColor(colors.white)
        y = alto * 0.62
        for linea in fuentes_pdf.partir(titulo, negrita, 28, util):
            c.setFont(negrita, 28)
            c.drawCentredString(ancho / 2, y, linea)
            y -= 36
        if version[:1].isdigit():
            c.setFont(normal, 12)
            c.drawCentredString(ancho / 2, y, idiomas.t("manual_pdf_version").format(v=version))
        parrafo = Paragraph(presentacion, lema)
        _, h = parrafo.wrap(util - 40, alto)
        parrafo.drawOn(c, MARGEN + 20, alto * 0.36 - h)
        c.setFillColor(gris)
        c.setFont(normal, 9)
        c.drawCentredString(ancho / 2, 50, "AnabasaSoft · mantpro-cloud.com")
        c.linkURL(WEB, (MARGEN, 45, ancho - MARGEN, 62), relative=0)
        c.restoreState()

    def pie(c, doc):
        c.saveState()
        c.setStrokeColor(colors.HexColor("#d5d8dc"))
        c.line(MARGEN, 42, ancho - MARGEN, 42)
        c.setFillColor(gris)
        c.setFont(normal, 8)
        c.drawString(MARGEN, 29, titulo)
        c.drawRightString(ancho - MARGEN, 29, str(doc.page))
        c.restoreState()

    class Documento(BaseDocTemplate):
        def afterFlowable(self, f):
            clave = getattr(f, "clave_manual", None)
            if clave:
                self.canv.bookmarkPage(clave)
                self.canv.addOutlineEntry(f.titulo_manual, clave, f.nivel_manual, closed=True)
                self.notify("TOCEntry", (f.nivel_manual, escape(f.titulo_manual), self.page, clave))

    doc = Documento(destino, pagesize=A4, title=titulo, author="AnabasaSoft", subject="MantPro", lang=idiomas.get_idioma(),
                    invariant=1)             # el mismo manual da siempre el mismo fichero
    marco = Frame(MARGEN, 54, util, alto - 54 - MARGEN, id="n", leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0)
    doc.addPageTemplates([PageTemplate("portada", [marco], onPage=portada), PageTemplate("normal", [marco], onPage=pie)])
    indice = TableOfContents()
    indice.dotsMinLevel = 0
    indice.levelStyles = [ParagraphStyle("ManToc0", parent=texto, fontSize=10.5, leading=20, spaceAfter=0),
                          ParagraphStyle("ManToc1", parent=texto, fontSize=9, leading=15, leftIndent=16, spaceAfter=0)]
    historia = [NextPageTemplate("normal"), PageBreak(), Paragraph(escape(idiomas.t("manual_pdf_indice")), capitulo), indice, PageBreak()]
    hueco = max(stringWidth("00.", normal, 9.5) + 4, 14)
    captura = None                           # la del capítulo, detrás de su primer párrafo
    for n, (tipo, nivel, vineta, ancla, x) in enumerate(partes[primero:]):
        if captura is not None and partes[primero + n - 1][0] != "h2":
            historia += [Spacer(1, 4), captura, Spacer(1, 12)]
            captura = None
        if tipo in ("h2", "h3"):
            lado = 17 if tipo == "h2" else 12.5          # el icono, del tamaño del título
            p = Paragraph(x.replace('width="10.5" height="10.5"', f'width="{lado}" height="{lado}"'), capitulo if tipo == "h2" else apartado)
            p.clave_manual, p.titulo_manual = ancla or f"apartado-{n}", unescape(_sin_marcas(x))
            p.nivel_manual = 0 if tipo == "h2" else 1
            p.keepWithNext = 1
            if tipo == "h2":
                captura = _captura(ancla, util)
                if n:
                    # Página nueva solo si no caben el título, el primer párrafo y la captura (o un buen trozo de texto)
                    historia += [Spacer(1, 18), CondPageBreak(110 + captura._rowHeights[0] if captura is not None else alto / 4)]
            historia.append(p)
        elif tipo == "li":
            estilo = listas[min(max(nivel, 1), len(listas)) - 1]
            if not vineta:
                historia.append(Paragraph(x, estilo))
            else:
                if vineta != "•":
                    estilo = ParagraphStyle("ManOl", parent=estilo, leftIndent=estilo.bulletIndent + hueco)
                historia.append(Paragraph(x, estilo, bulletText=vineta))
        else:
            historia.append(Paragraph(x, texto))
    if captura is not None:
        historia.append(KeepTogether([captura]))
    doc.multiBuild(historia)
