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

"""Utilidades compartidas por la interfaz: traducciones, recursos, URLs y
pequeños ayudantes de widgets."""

import sys
import os
from PyQt6.QtWidgets import QCheckBox, QMessageBox
from PyQt6.QtCore import QSettings, QTranslator, QLibraryInfo
from PyQt6.QtGui import QImageReader
from .qt_traducciones_extra import COMPLEMENTOS, TRADUCCIONES, TraductorQtExtra

from ..idiomas import t
from ..nucleo import maquinas, frecuencias, cifrado_ficheros, usuarios

# Qt no carga imágenes de más de 256 MB ya decodificadas (unos 64 MP): menos que MAXIMO_PIXELES_FOTO (4 bytes por píxel)
QImageReader.setAllocationLimit(384)

def solo_admin(padre):
    """True si la sesión es de un administrador; si no, lo avisa (importar, restaurar y exportar son solo suyos)."""
    if usuarios.es_admin():
        return True
    QMessageBox.warning(padre, t("title_error"), t("msg_solo_admin_accion"))
    return False

def tt(clave, defecto):
    """t() con texto por defecto: si la clave aún no está en idiomas.py,
    devuelve el literal en castellano en vez del nombre de la clave."""
    valor = t(clave)
    return defecto if valor == clave else valor


def imagen_de(ruta):
    """QImage de la foto o firma [ruta], descifrándola si está cifrada (QImage(ruta) no sabe leerlas). Si no se
    puede leer, una QImage nula (como QImage(ruta) con un fichero que no existe)."""
    from PyQt6.QtGui import QImage
    imagen = QImage()
    if ruta:
        try:
            imagen.loadFromData(cifrado_ficheros.leer(ruta))
        except (OSError, cifrado_ficheros.ErrorCifrado):
            pass
    return imagen


def pixmap_de(ruta):
    """QPixmap de la foto o firma [ruta], descifrándola si está cifrada. Nulo si no se puede leer."""
    from PyQt6.QtGui import QPixmap
    pixmap = QPixmap()
    if ruta:
        try:
            pixmap.loadFromData(cifrado_ficheros.leer(ruta))
        except (OSError, cifrado_ficheros.ErrorCifrado):
            pass
    return pixmap


def abrir_fichero_local(ruta):
    """Abre [ruta] (foto o documento) con el programa del sistema. Si está cifrada, abre una copia en claro en una
    carpeta temporal privada (se borra al cerrar MantPro)."""
    from PyQt6.QtCore import QUrl
    from PyQt6.QtGui import QDesktopServices
    try:
        ruta = cifrado_ficheros.copia_temporal_clara(ruta)
    except (OSError, cifrado_ficheros.ErrorCifrado) as ex:
        from PyQt6.QtWidgets import QApplication, QMessageBox
        codigo = getattr(ex, "codigo", "")
        QMessageBox.warning(QApplication.activeWindow(), t("title_error"), tt("msg_no_se_puede_descifrar",
            "No se puede abrir el fichero: está cifrado y no se ha podido descifrar (falta la clave, es otra o el "
            "fichero está dañado).") + (f"\n\n({codigo})" if codigo else ""))
        return False
    return QDesktopServices.openUrl(QUrl.fromLocalFile(ruta))


def traducir_motivo_movimiento(motivo):
    """Los motivos de movimiento de stock que pone la propia aplicación, en el idioma activo (lo decide el núcleo,
    igual que en MantPro Web); los que escribe el usuario, tal cual."""
    from ..nucleo import ficha_stock
    return ficha_stock.motivo_visible(motivo)


# ==========================================
# GESTIÓN DE RUTAS (INTELIGENTE)
# ==========================================

# Raíz del proyecto (donde están main.py y recursos/), sea cual sea la carpeta
# desde la que se lance "python main.py".
RAIZ_PROYECTO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def resource_path(relative_path):
    """ Para recursos ESTÁTICOS (solo lectura) empaquetados (recursos/icono.png).
    En el binario de PyInstaller están en sys._MEIPASS, con la misma ruta
    relativa que en el proyecto (ver --add-data en build_desktop.yml). """
    base_path = getattr(sys, "_MEIPASS", RAIZ_PROYECTO)
    return os.path.join(base_path, relative_path)


def entorno_sistema():
    """Entorno para lanzar programas del sistema desde el binario de PyInstaller.
    PyInstaller apunta LD_LIBRARY_PATH a su carpeta temporal (/tmp/_MEI…), y un
    programa del sistema que la herede carga bibliotecas empaquetadas
    incompatibles (p. ej. /bin/sh con su libreadline revienta con
    "undefined symbol: rl_full_quoting_desired"). Se restaura el valor original,
    que PyInstaller guarda en <VAR>_ORIG."""
    env = dict(os.environ)
    if not getattr(sys, "frozen", False):
        return env
    for var in [k for k in env if k.endswith("_ORIG")]:
        env[var[:-5]] = env.pop(var)
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        for var in [k for k, v in env.items() if meipass in v]:
            del env[var]
    return env


def abrir_url_externa(url):
    """Abre una URL en el navegador del sistema."""
    import webbrowser
    if sys.platform.startswith("linux"):
        try:
            import subprocess
            # Sin shell: la URL va como argumento y no pasa por /bin/sh.
            subprocess.Popen(["xdg-open", url], env=entorno_sistema(),
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, start_new_session=True)
            return
        except Exception as e:
            print(f"xdg-open falló ({e}), probando webbrowser")
    webbrowser.open(url)


def _carpetas_traducciones_qt():
    """Dónde buscar los qtbase_<idioma>.qm: la carpeta que dice Qt y, por si
    en el ejecutable empaquetado (PyInstaller) no apunta bien, la que
    PyInstaller descomprime junto al programa y la de PyQt6 en el entorno."""
    carpetas = [QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)]
    base_pyinstaller = getattr(sys, "_MEIPASS", None)
    if base_pyinstaller:
        carpetas.append(os.path.join(base_pyinstaller, "PyQt6", "Qt6", "translations"))
    try:
        import PyQt6
        carpetas.append(os.path.join(os.path.dirname(PyQt6.__file__), "Qt6", "translations"))
    except ImportError:
        pass
    return [c for c in carpetas if c and os.path.isdir(c)]


def cargar_fuente_china(app):
    """Registra en Qt la Noto Sans SC que va con MantPro (la misma de los PDF) y la pone de
    reserva de las fuentes de la interfaz. Sin ella, en un ordenador sin fuentes chinas
    instaladas (muchos Linux) el chino sale en cuadraditos: Qt solo tira de las del sistema.
    Se carga siempre, no solo en chino: así también se ven los datos escritos en chino
    (nombres de máquinas, artículos…) con la interfaz en otro idioma.
    Devuelve el nombre de la familia registrada, o None si no se pudo cargar."""
    from PyQt6.QtGui import QFont, QFontDatabase
    from ..nucleo.fuentes_pdf import CARPETA_FUENTES
    familias = []
    for fichero in ("NotoSansSC-Regular.ttf", "NotoSansSC-Bold.ttf"):
        id_fuente = QFontDatabase.addApplicationFont(os.path.join(CARPETA_FUENTES, fichero))
        if id_fuente >= 0:
            familias += QFontDatabase.applicationFontFamilies(id_fuente)
    if not familias:
        return None
    china = familias[0]
    # Las sustitutas de una familia entran en la lista de reserva de Qt: los caracteres que
    # no tenga la fuente principal (los chinos) se dibujan con esta. Van la fuente por
    # defecto de la app y las que fijan los temas (temas.py) o algún widget.
    for familia in {app.font().family(), "Segoe UI", "Tahoma", "MS Sans Serif",
                    "sans-serif", "Sans Serif", "monospace"}:
        # Qt guarda las sustitutas en minúsculas: se compara así para no repetirla.
        if china.lower() not in [s.lower() for s in QFont.substitutes(familia)]:
            QFont.insertSubstitution(familia, china)
    return china


def instalar_traductor_qt(app, codigo_idioma):
    """Traduce los textos propios de Qt (menú contextual de cortar/copiar/pegar,
    botones de QMessageBox, etc.) al idioma de la app. Sin esto, esos textos
    siempre salen en inglés aunque el resto de la interfaz esté en español.
    El euskera y el gallego no tienen traducción oficial en Qt: para ellos se
    usan las traducciones escritas a mano de qt_traducciones_extra.py.
    Se puede llamar de nuevo al cambiar de idioma con la app abierta: retira
    antes el traductor anterior, para que no se quede el idioma viejo."""
    for anterior in getattr(app, "_traductores_qt", []):
        app.removeTranslator(anterior)
    app._traductores_qt = []  # también evita que el GC los destruya

    def _instalar(traductor):
        app.installTranslator(traductor)
        app._traductores_qt.append(traductor)

    if codigo_idioma in TRADUCCIONES:
        _instalar(TraductorQtExtra(codigo_idioma, app))
        return
    traductor = QTranslator(app)
    # Qt trae el portugués de Brasil como "pt_BR", no como "pt", y el chino simplificado como "zh_CN".
    codigo_qt = {"pt": "pt_BR", "zh": "zh_CN"}.get(codigo_idioma, codigo_idioma)
    for ruta_traducciones in _carpetas_traducciones_qt():
        if traductor.load(f"qtbase_{codigo_qt}", ruta_traducciones):
            _instalar(traductor)
            break
    if codigo_idioma in COMPLEMENTOS:
        _instalar(TraductorQtExtra(codigo_idioma, app))


def _estilo_zona_arrastre(activo=False):
    """Estilo de las zonas de 'arrastra una foto aquí', adaptado al tema actual
    (oscuro/claro/retro), para no quedar siempre en negro en temas claros."""
    oscuro = QSettings("MyCompany", "MantenimientoApp").value("tema", "oscuro") == "oscuro"
    if activo:
        return ("border: 2px dashed #3daee9; background: #333; color: #3daee9;" if oscuro
                else "border: 2px dashed #0078d4; background: #eaf3fb; color: #0078d4;")
    return ("border: 2px dashed #666; color: #888; background: #2b2b2b;" if oscuro
            else "border: 2px dashed #999; color: #666; background: #f0f0f0;")


def _estilo_check_etiqueta():
    """Estilo de los checkboxes de 'Etiquetas rápidas' (Urgente/Eléctrico/...),
    adaptado al tema actual para que el texto no quede gris clarito sobre fondo claro."""
    oscuro = QSettings("MyCompany", "MantenimientoApp").value("tema", "oscuro") == "oscuro"
    return "font-weight: bold; color: #bbb;" if oscuro else "font-weight: bold; color: #555;"


def _crear_checks_etiquetas(host, layout, incluir_averia=True):
    """Crea los checkboxes de 'etiquetas rápidas' (Urgente/Eléctrico/Mecánico/
    Preventivo y, si procede, Avería), los deja guardados en host.chk_urgente/
    chk_electrico/chk_mecanico/chk_prev/chk_averia y los añade a layout con el
    estilo común. Evita repetir esta construcción en cada diálogo/pestaña."""
    host.chk_urgente = QCheckBox(t("tag_urgente"))
    host.chk_electrico = QCheckBox(t("tag_electrico"))
    host.chk_mecanico = QCheckBox(t("tag_mecanico"))
    host.chk_prev = QCheckBox(t("tag_preventivo"))
    checks = [host.chk_urgente, host.chk_electrico, host.chk_mecanico, host.chk_prev]
    if incluir_averia:
        host.chk_averia = QCheckBox(tt("tag_averia", "Avería"))
        checks.append(host.chk_averia)
    for c in checks:
        c.setStyleSheet(_estilo_check_etiqueta())
        layout.addWidget(c)


def _tags_desde_checks(host, incluir_averia=True):
    """Devuelve la lista de etiquetas marcadas en los checks creados por
    _crear_checks_etiquetas, en el mismo orden en que se guardaban antes de
    unificar esta lógica (para no alterar el texto ya guardado en BD)."""
    tags = []
    if host.chk_urgente.isChecked(): tags.append("Urgente")
    if host.chk_electrico.isChecked(): tags.append("Eléctrico")
    if host.chk_mecanico.isChecked(): tags.append("Mecánico")
    if host.chk_prev.isChecked(): tags.append("Preventivo")
    if incluir_averia and host.chk_averia.isChecked(): tags.append("Avería")
    return tags


def _estilo_label_dialogo():
    """Estilo de las etiquetas de campo de formularios de diálogo (p.ej. AvisoEditDialog),
    adaptado al tema para que no queden en gris clarito sobre fondo claro."""
    oscuro = QSettings("MyCompany", "MantenimientoApp").value("tema", "oscuro") == "oscuro"
    return f"font-weight: bold; font-size: 14px; color: {'#ccc' if oscuro else '#444'};"


def _poblar_combo_maquinas(combo, seleccion_id=None, sede=None):
    """Rellena un QComboBox con el árbol de máquinas (indentado por nivel) y una
    primera opción de 'sin máquina', dejando seleccionada la máquina indicada.
    [sede]: solo las máquinas de esa sede (None = todas)."""
    combo.clear()
    combo.addItem(tt("lbl_sin_maquina", "— Sin máquina —"), None)
    for maquina_id, nivel, nombre in maquinas.para_elegir(sede):     # el árbol lo da el núcleo (también a MantPro Web)
        combo.addItem(("    " * nivel) + nombre, maquina_id)
    idx = combo.findData(seleccion_id)
    if idx >= 0:
        combo.setCurrentIndex(idx)


def traducir_tags_bd(tags_bd):
    from ..nucleo import historial            # lo mismo que enseña MantPro Web
    return historial.etiquetas_visibles(tags_bd, t)


def combo_frecuencias(combo, actual=None):
    """Rellena un QComboBox con las frecuencias (texto en el idioma activo, dato la forma
    canónica) y elige [actual], guardada en cualquier idioma (vacía: la de por defecto)."""
    combo.clear()
    for canonica, texto in frecuencias.opciones():
        combo.addItem(texto, canonica)
    i = combo.findData(frecuencias.canonica(actual))
    combo.setCurrentIndex(i if i >= 0 else combo.findData(frecuencias.POR_DEFECTO))
