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

"""Marcas de fotos dentro de la descripción de un trabajo ([FOTOS: ...])."""

import math
import os
import re
import struct
import tempfile

# --- Colección de fotos de un trabajo -------------------------------------
# Además de la foto de antes ([FOTO: x]) y la de después ([FOTO_DESPUES: y]),
# un trabajo puede llevar una colección de fotos extra, guardada igual que
# las otras: como una marca en la propia descripción, [FOTOS: a.jpg, b.jpg].
# Así viaja sola con el trabajo (pendiente -> historial, revertir, editar,
# sincronizar con el móvil) sin cambiar el esquema de la base de datos.
_RE_GALERIA = re.compile(r"\[FOTOS:\s*(.*?)\]")


def partes_movil(desc):
    """La descripción de un trabajo como la recibe el móvil: texto limpio, nombres de sus fotos y la original."""
    antes = re.search(r"\[FOTO:\s*(.*?)\]", desc)
    despues = re.search(r"\[FOTO_DESPUES:\s*(.*?)\]", desc)
    limpia = re.sub(r"\[REF:.*?\]", "", re.sub(r"\[FOTO.*?:.*?\]", "", desc)).strip()
    return {"descripcion": limpia,
            "foto": antes.group(1).split("]")[0].strip() if antes else None,
            "foto_d": despues.group(1).split("]")[0].strip() if despues else None,
            "fotos": fotos_galeria(desc), "raw_desc": desc}


def fotos_galeria(texto):
    """Lista de nombres de fichero de la colección de fotos de [texto]."""
    m = _RE_GALERIA.search(texto or "")
    if not m: return []
    return [f.strip() for f in m.group(1).split(",") if f.strip()]


def con_fotos_galeria(texto, nombres):
    """Devuelve [texto] con la marca de colección sustituida por [nombres]
    (o quitada si la lista está vacía)."""
    texto = re.sub(r"\n?\[FOTOS:\s*.*?\]", "", texto or "").rstrip()          # todas, como las leen los lectores
    nombres = [n for n in nombres if n]
    if nombres:
        texto += ("\n" if texto else "") + f"[FOTOS: {', '.join(nombres)}]"
    return texto


def quitadas(antes, despues):
    """Las fotos que una edición ha quitado: [(nombre, «antes»|«despues»|«galeria»)] de las marcas de [antes] cuyo
    fichero ya no sale en ninguna marca de [despues] (moverla de sitio no es quitarla)."""
    quedan = set(_nombres_de_todas(despues))
    res, vistas = [], set()
    halladas = [(m.group(2).split("]")[0].strip(), "antes" if m.group(1) == "FOTO" else "despues")
                for m in re.finditer(r"\[(FOTO|FOTO_DESPUES):\s*(.*?)\]", antes or "")]
    halladas += [(f.strip(), "galeria") for m in _RE_GALERIA.finditer(antes or "") for f in m.group(1).split(",")]
    for nombre, campo in halladas:
        if nombre and nombre not in quedan and nombre not in vistas:
            vistas.add(nombre)
            res.append((nombre, campo))
    return res


def con_foto_repuesta(texto, nombre, campo):
    """[texto] con la foto [nombre] de vuelta: en su sitio («antes»/«despues») si está libre y, si no, en la colección.
    Si ya sale en el texto, no cambia."""
    texto = texto or ""
    if nombre in _nombres_de_todas(texto):
        return texto
    marca = {"antes": "FOTO", "despues": "FOTO_DESPUES"}.get(campo)
    if marca and not re.search(rf"\[{marca}:", texto):
        return texto.rstrip() + f"\n[{marca}: {nombre}]"
    return con_fotos_galeria(texto, fotos_galeria(texto) + [nombre])


def quitar_marcas_foto(texto):
    """Quita del texto todas las marcas de foto ([FOTO:], [FOTO_DESPUES:],
    [FOTOS:]) y la de referencia [REF:], para mostrarlo."""
    texto = re.sub(r"\[FOTO.*?:.*?\]", "", texto or "")
    return re.sub(r"\[REF:.*?\]", "", texto).strip()


# --- Fotos recibidas (móviles y MantPro Web) -------------------------------

def nombres_en(texto):
    """Todos los ficheros de las marcas de [texto]: la foto de antes, la de después y la colección."""
    texto = texto or ""
    nombres = [m.group(2).split("]")[0].strip() for m in re.finditer(r"\[(FOTO|FOTO_DESPUES):\s*(.*?)\]", texto)]
    return [n for n in nombres if n] + fotos_galeria(texto)


def _escapar_like(texto):
    """[texto] con «\\», «%» y «_» escapados para un LIKE ... ESCAPE '\\'."""
    return texto.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def visible_para(db, usuario, nombre):
    """True si [usuario] puede ver el fichero [nombre]: la foto de una máquina o de un artículo, o una que sale en
    un pendiente o en un trabajo (o la firma de uno) de las sedes que ve. Un administrador lo ve todo sin consultar
    nada; un operario solo las fotos de los pendientes que avisó él. Un técnico, solo las de los pendientes que ve
    (los suyos y los libres de su especialidad) y las de los trabajos que puede leer (los suyos y los de una máquina);
    almacén, ninguna de trabajos ni de pendientes. [usuario] None = el de este PC. [db]: la base
    (con .conectar())."""
    from . import almacen, almacenes, sedes, trabajos, usuarios
    nombre = (nombre or "").strip()
    if not nombre:
        return False
    if usuarios.es_admin(usuario):
        return True
    if usuarios.es_solo_almacen(usuario):           # almacén: solo las fotos de los artículos de sus almacenes
        return _foto_de_articulo(nombre, sedes.permitidas(usuario))
    patron = "%" + _escapar_like(nombre) + "%"
    actual = usuario or usuarios.SESION_ACTUAL
    operario = usuarios.es_operario(usuario)
    permitidas = None if operario else sedes.permitidas(usuario)
    con = db.conectar()
    try:
        if operario:
            filas = con.execute("SELECT detalles FROM pendientes WHERE creado_por = ? AND detalles LIKE ? ESCAPE '\\'",
                                (actual["id"], patron)).fetchall()
            return any(nombre in nombres_en(f[0]) for f in filas)
        # La foto de una máquina o de un artículo (consultas directas, antes que los LIKE)
        if any(sedes.de_la_sede(f[0], permitidas) for f in
               con.execute("SELECT sede_id FROM maquinas WHERE foto = ?", (nombre,)).fetchall()):
            return True
        cond = sedes.condicion(permitidas)
        filas = con.execute(f"SELECT detalles, asignado_a, especialidad_id FROM pendientes WHERE {cond} "
                            "AND detalles LIKE ? ESCAPE '\\'", (patron,)).fetchall()
        if any(nombre in nombres_en(f[0]) and usuarios.asignacion_visible(usuario, f[1], f[2]) for f in filas):
            return True

        def trabajo_legible(autor_id, maquina_id):      # como el detalle del Historial: lo suyo y lo de una máquina
            return trabajos.puede_ver(usuario, (None, None, None, None, autor_id, None, maquina_id), lectura_maquina=True)
        filas = con.execute(f"SELECT descripcion, usuario_id, maquina_id FROM tareas WHERE {cond} "
                            "AND descripcion LIKE ? ESCAPE '\\'", (patron,)).fetchall()
        if any(nombre in nombres_en(f[0]) and trabajo_legible(f[1], f[2]) for f in filas):
            return True
        # La firma del cliente de un trabajo de esas sedes (columna `firma`, no sale en la descripción)
        if any(trabajo_legible(f[0], f[1]) for f in con.execute(
                f"SELECT usuario_id, maquina_id FROM tareas WHERE firma = ? AND {cond}", (nombre,)).fetchall()):
            return True
    finally:
        con.close()
    return _foto_de_articulo(nombre, permitidas)


def _foto_de_articulo(nombre, permitidas):
    """True si [nombre] es la foto de un artículo de un almacén de las sedes [permitidas]."""
    from . import almacen, almacenes
    ids = almacenes.ids_de_sede(permitidas)
    conx = almacen._conn()
    try:
        filas = conx.execute("SELECT almacen_id FROM materiales WHERE foto = ?", (nombre,)).fetchall()
    finally:
        conx.close()
    return any(ids is None or almacenes.efectivo(f[0]) in ids for f in filas)


_RE_MARCA_FOTO = re.compile(r"(\n?)\[(FOTO|FOTO_DESPUES):\s*(.*?)\]")
_RE_MARCA_GALERIA = re.compile(r"(\n?)\[FOTOS:\s*(.*?)\]")
_RE_MARCA_REF = re.compile(r"[ \n]?\[REF:.*?\]")
_RE_REF_MOVIL = re.compile(r"\[REF:[0-9A-Za-z_-]{1,40}\]")          # la que pone el móvil (sin espacios; como _like_ref)
_RE_CUALQUIER_MARCA = re.compile(r"\[(?:FOTO|FOTO_DESPUES):\s*.*?\]|\[FOTOS:\s*.*?\]|\[REF:.*?\]")


def refs_en(texto):
    """Las marcas [REF:...] de [texto] con la forma que usa el móvil (letras, números, «_» y «-»), enteras."""
    return _RE_REF_MOVIL.findall(texto or "")


def limpiar_marcas(db, usuario, texto, conservar_ref=False):
    """[texto] escrito por un usuario sin las marcas de foto que no puede poner: se queda cada [FOTO: x] y
    [FOTO_DESPUES: x] solo si [usuario] ve esa foto (visible_para), y [FOTOS: a, b] solo con los nombres que ve (si no
    queda ninguno, se quita la marca). Las marcas vacías se quitan siempre. Las marcas se leen igual que los lectores
    (nombres_en, fotos_galeria). La referencia [REF:...] del móvil se quita salvo con [conservar_ref]. Sin marcas que
    quitar, el texto no cambia. Esto limpia la ENTRADA; lo que de verdad se guarda lo comprueba
    guardar_descripcion_segura."""
    if not texto:
        return ""
    vistos = {}

    def ve(nombre):
        if nombre not in vistos:
            vistos[nombre] = visible_para(db, usuario, nombre)
        return vistos[nombre]

    def una_foto(m):
        nombre = m.group(3).split("]")[0].strip()
        return m.group(0) if nombre and ve(nombre) else ""

    def galeria(m):
        nombres = [f.strip() for f in m.group(2).split(",") if f.strip()]
        buenos = [n for n in nombres if ve(n)]
        if nombres and len(buenos) == len(nombres):
            return m.group(0)
        return f"{m.group(1)}[FOTOS: {', '.join(buenos)}]" if buenos else ""

    # Hasta que no cambie nada: al quitar una marca pueden juntarse trozos y formar otra («[FO[FOTO: x]TO: y]»). Cada
    # vuelta acorta el texto o lo deja igual; si aun así se repitiera un estado, se para (la guarda final lo cubre).
    vistos_texto = {texto}
    while True:
        nuevo = _RE_MARCA_GALERIA.sub(galeria, _RE_MARCA_FOTO.sub(una_foto, texto))
        if not conservar_ref:
            nuevo = _RE_MARCA_REF.sub("", nuevo)
        if nuevo == texto:
            return nuevo
        if nuevo in vistos_texto:                    # no se estabiliza: sin ninguna marca (la guarda final lo cubre igual)
            return _sin_ninguna_marca(nuevo)
        vistos_texto.add(nuevo)
        texto = nuevo


def _sin_ninguna_marca(texto):
    """[texto] sin ninguna marca de foto ni [REF:] (se repite hasta que no quede ninguna)."""
    while True:
        nuevo = _RE_CUALQUIER_MARCA.sub("", texto)
        if nuevo == texto:
            return nuevo
        texto = nuevo


_N = r"[^\[\],\x00-\x1f\x7f]+"          # un nombre: sin corchetes, comas ni caracteres de control (admite espacios)
# Las ÚNICAS formas que escriben los escritores legítimos (con_fotos_galeria, trabajos.descripcion, la API, el móvil)
_RE_CANONICA = re.compile(rf"\[FOTO: ({_N})\]|\[FOTO_DESPUES: ({_N})\]|\[FOTOS: ({_N}(?:, {_N})*)\]"
                          r"|(\[REF:[0-9A-Za-z_-]{1,40}\])")


def _nombre_marca_valido(nombre):
    """True si [nombre] se puede escribir en una marca y leerse igual: no vacío, sin espacios en los extremos, hasta 255
    caracteres, sin «[», «]», «,», «/», «\\», caracteres de control ni «..». Admite mayúsculas en la extensión (el PC
    no las pasa a minúsculas), espacios internos y guiones (versiones antiguas). La seguridad no depende de esto sino de que
    no queden «[FOTO» ni «[REF» sueltos y de visible_para / extra."""
    return (bool(nombre) and nombre == nombre.strip() and len(nombre) <= 255 and ".." not in nombre
            and re.search(r"[\[\],/\\\x00-\x1f\x7f]", nombre) is None)


def _marcas_canonicas(texto):
    """(True, nombres, refs) si TODAS las apariciones de «[FOTO» y «[REF» de [texto] son el comienzo de una marca
    canónica bien formada (a lo sumo una [FOTO:], una [FOTO_DESPUES:] y una [FOTOS:]; nombres que no cambia
    nombre_seguro) y al quitarlas no se junta ningún trozo para formar otra; si no, (False, [], [])."""
    coincidencias = list(_RE_CANONICA.finditer(texto))
    if texto.count("[FOTO") + texto.count("[REF") != len(coincidencias):
        return False, [], []
    if any(sum(1 for m in coincidencias if m.group(g)) > 1 for g in (1, 2, 3)):
        return False, [], []
    nombres = []
    for m in coincidencias:
        if m.group(1) or m.group(2):
            nombres.append(m.group(1) or m.group(2))
        elif m.group(3):
            nombres += m.group(3).split(", ")
    if not all(_nombre_marca_valido(n) for n in nombres):
        return False, [], []
    resto = _RE_CANONICA.sub("", texto)
    if "[FOTO" in resto or "[REF" in resto:
        return False, [], []
    return True, nombres, [m.group(4) for m in coincidencias if m.group(4)]


def nombres_canonicos(texto):
    """Los nombres de las marcas de [texto] si tiene la forma canónica; si no, ninguno (un texto raro no da nombres)."""
    bien, nombres, _ = _marcas_canonicas(texto or "")
    return nombres if bien else []


def guardar_descripcion_segura(db, usuario, texto_final, extra=(), refs=()):
    """Guarda final, justo antes de escribir en pendientes.detalles o tareas.descripcion un texto que viene de un
    usuario o se compone con él. [texto_final]: lo que se va a escribir ya compuesto. Lo devuelve SIN TOCAR solo si
    tiene la forma canónica (cada «[FOTO» y «[REF» es una marca bien formada, a lo sumo una [FOTO:], una
    [FOTO_DESPUES:] y una [FOTOS:], y al quitarlas no se junta ningún trozo para formar otra), todo nombre está en
    [extra] o lo ve el usuario (visible_para) y toda [REF:] está en [refs] (marcas enteras, ver refs_en). Si no, lo
    RECONSTRUYE: el cuerpo sin marcas y con «[» cambiado por «(» (no puede quedar ninguna) y, en forma canónica,
    solo las fotos legítimas (la primera [FOTO:] como foto de antes, la primera [FOTO_DESPUES:] como la de después y
    los nombres legítimos de TODAS las [FOTOS:] en una sola colección) y las [REF:] permitidas. [extra]: nombres que
    añade la propia operación (subidas nuevas, las del original que se edita o completa). [refs]: las [REF:]
    permitidas (la del original, la que trae el móvil)."""
    texto_final = texto_final or ""
    extra = {n for n in (extra or ()) if n}
    refs = set(refs or ())
    legitimo = {}

    def ok(nombre):
        if nombre not in legitimo:
            legitimo[nombre] = _nombre_marca_valido(nombre) and (nombre in extra or visible_para(db, usuario, nombre))
        return legitimo[nombre]

    bien, nombres, en_texto = _marcas_canonicas(texto_final)
    if bien and all(ok(n) for n in nombres) and all(r in refs for r in en_texto):
        return texto_final
    from . import usuarios
    actual = usuario or usuarios.SESION_ACTUAL or {}
    print(f"Descripción reconstruida: marcas de foto no permitidas (usuario {actual.get('id')})")
    # Las fotos, leídas como los lectores (con espacios y saltos), solo si son legítimas
    def primera(marca):
        for m in re.finditer(rf"\[{marca}:\s*(.*?)\]", texto_final):
            n = m.group(1).split("]")[0].strip()
            if ok(n):
                return n
        return None

    galeria = []
    for m in re.finditer(r"\[FOTOS:\s*(.*?)\]", texto_final):
        galeria += [n.strip() for n in m.group(1).split(",") if ok(n.strip())]
    galeria = list(dict.fromkeys(galeria))
    antes, despues = primera("FOTO"), primera("FOTO_DESPUES")
    cuerpo = _sin_ninguna_marca(texto_final)
    cuerpo = re.sub(r"\[FOTO.*?:.*?\]", "", cuerpo).replace("[", "(").strip()
    for r in dict.fromkeys(re.findall(r"\[REF:.*?\]", texto_final)):
        if r in refs and _RE_REF_MOVIL.fullmatch(r):
            cuerpo += f" {r}"
    if antes:
        cuerpo += f"\n[FOTO: {antes}]"
    if despues:
        cuerpo += f"\n[FOTO_DESPUES: {despues}]"
    return con_fotos_galeria(cuerpo, galeria)


def nombre_seguro(nombre):
    """[nombre] con solo letras, números y «_» (y la extensión en minúsculas): no puede salirse de la carpeta
    de fotos (sin «/», «\\» ni «..») y cabe en los nombres que admite MantPro Cloud."""
    base, extension = os.path.splitext(os.path.basename(str(nombre or "")))
    base = re.sub(r"[^a-zA-Z0-9_]", "_", base)[:100] or "foto"
    return base + re.sub(r"[^a-zA-Z0-9.]", "", extension.lower())[:10]


def ruta_en(carpeta, nombre):
    """Ruta de [nombre] dentro de [carpeta], o None si el nombre no es sencillo o se saldría de ella."""
    if not nombre or nombre != nombre_seguro(nombre):
        return None
    carpeta = os.path.realpath(carpeta)
    ruta = os.path.realpath(os.path.join(carpeta, nombre))
    return ruta if os.path.dirname(ruta) == carpeta else None


# --- Fotos que añade una persona (PC y MantPro Web): las grandes se reducen en vez de rechazarse ---------------
# Va aquí y no en seguridad.py porque transforma la foto; allí quedan los topes y la validación. La API del móvil y
# la sincronización no pasan por aquí.
MAXIMO_PIXELES_REDUCIBLE = 400_000_000       # por encima no se intenta (memoria)
MAXIMO_PIXELES_REDUCIBLE_WEB = 205_000_000   # el de las entradas remotas (solo_jpeg): cabe 16384x12288
MAXIMO_BYTES_REDUCIBLE = 200 * 1024 * 1024   # fichero más grande que se reduce de los que elige el usuario del PC
_MARGEN_REDUCCION = 0.98
_CALIDADES_JPEG = (92, 88, 84, 80)
_EXTENSION_DE_FORMATO = {"JPEG": ".jpg", "PNG": ".png", "WEBP": ".webp", "GIF": ".gif", "BMP": ".bmp"}


def _abrir_sin_tope(flujo, formato):
    """La imagen de [flujo] si es de [formato]; si no, None. Llama al plugin de Pillow directamente porque Image.open
    aplica Image.MAX_IMAGE_PIXELS, que es global y compartido entre hilos: así no hay que tocarlo. Quien llama comprueba
    el tamaño ANTES de decodificar."""
    from PIL import Image
    Image.init()
    fabrica, acepta = Image.OPEN[formato]
    flujo.seek(0)
    if acepta(flujo.read(16)) is not True:
        return None
    flujo.seek(0)
    try:
        return fabrica(flujo, "")
    except (SyntaxError, IndexError, TypeError, struct.error, OSError, ValueError):     # las de Image.open
        return None


def _reducir(imagen, formato, por_partes, carpeta, por_filas=False):
    """Escribe en un temporal de [carpeta] la foto reducida para caber en los topes, con su EXIF (la orientación va en
    él: los píxeles no se giran) y su perfil de color. Devuelve su ruta, o None si ni así cabe. [por_partes] (solo
    JPEG): Pillow la decodifica ya a 1/2, 1/4 u 1/8, sin tener nunca la foto entera en memoria. [por_filas] (JPEG del PC
    que libjpeg decodifica por filas): a 1/2 solo si así no baja del tope, para no perder resolución."""
    from PIL import Image
    from . import seguridad
    ancho, alto = imagen.size
    tope = seguridad.MAXIMO_PIXELES_FOTO * _MARGEN_REDUCCION
    if por_partes and ancho * alto > seguridad.MAXIMO_PIXELES_FOTO:
        divisor = next(d for d in (2, 4, 8) if math.ceil(ancho / d) * math.ceil(alto / d) <= tope)
        imagen.draft("RGB", (ancho // divisor, alto // divisor))
    elif por_filas and math.ceil(ancho / 2) * math.ceil(alto / 2) >= tope:
        imagen.draft("RGB", (ancho // 2, alto // 2))
    imagen.load()
    extras = {clave: imagen.info[clave] for clave in ("exif", "icc_profile") if imagen.info.get(clave)}
    if formato == "BMP":                     # un BMP de foto no cabe en 30 MB ni reducido: pasa a JPEG
        formato = "JPEG"
    elif formato == "GIF":                   # solo el primer fotograma, sin pérdida
        formato = "PNG"
    if imagen.mode == "P":
        imagen = imagen.convert("RGBA" if "transparency" in imagen.info else "RGB")
    elif imagen.mode == "1":
        imagen = imagen.convert("L")
    if formato == "JPEG" and imagen.mode not in ("RGB", "L", "CMYK"):
        imagen = imagen.convert("RGB")
    escala = math.sqrt(tope / (imagen.width * imagen.height))
    if escala < 1 and imagen.width * imagen.height > seguridad.MAXIMO_PIXELES_FOTO:
        imagen = imagen.resize((max(1, int(imagen.width * escala)), max(1, int(imagen.height * escala))),
                               Image.Resampling.LANCZOS)
    descriptor, ruta = tempfile.mkstemp(prefix=".bajando-", suffix=_EXTENSION_DE_FORMATO[formato], dir=carpeta)
    os.close(descriptor)
    hecho = False
    try:
        for calidad in (_CALIDADES_JPEG if formato == "JPEG" else (92,)):
            opciones = {"optimize": True} if formato == "PNG" else {"quality": calidad}
            imagen.save(ruta, formato, **opciones, **extras)
            if os.path.getsize(ruta) <= seguridad.TAMANO_MAXIMO_FOTO:
                hecho = True
                return ruta
        return None
    finally:
        if not hecho:
            os.remove(ruta)


def preparar_foto(ruta_origen, nombre_original, solo_jpeg=False, carpeta_temporal=None):
    """Deja lista la foto que una persona quiere añadir, antes de validarla. Devuelve (ruta_lista, nombre_final) o None
    si no vale:
    - vídeos y HEIC/HEIF, tal cual;
    - si el contenido es de otro formato admitido que el de su extensión, [nombre_final] lleva la correcta;
    - si pasa de los topes de píxeles o de tamaño, [ruta_lista] es un temporal reducido en [carpeta_temporal] (por
      defecto, la del sistema), que borra quien llama. Con [solo_jpeg] (entradas remotas: la web y la subida por QR)
      solo se reducen los JPEG secuenciales de un escaneo, hasta MAXIMO_PIXELES_REDUCIBLE_WEB.
    Un fichero de más de TAMANO_MAXIMO_FOTO ni se abre con [solo_jpeg]; sin él, solo si es JPEG o BMP y no pasa de
    MAXIMO_BYTES_REDUCIBLE. Un JPEG con la cabecera excesiva o sin escaneo (ver seguridad.cabecera_jpeg) tampoco, ni un GIF con la suya
    excesiva o sin imagen (cabecera_gif).
    Si [ruta_lista] es [ruta_origen] no se ha recomprimido nada."""
    from . import seguridad
    base, extension = os.path.splitext(str(nombre_original or ""))
    extension = extension.lower()
    if extension in seguridad.EXTENSIONES_VIDEO or extension in (".heic", ".heif"):
        return ruta_origen, nombre_original
    propio = seguridad.FORMATOS_PILLOW.get(extension)
    try:
        tamano = os.path.getsize(ruta_origen)
        if tamano > seguridad.TAMANO_MAXIMO_FOTO and (solo_jpeg or tamano > MAXIMO_BYTES_REDUCIBLE):
            return None
        with open(ruta_origen, "rb") as flujo:
            # Antes de darle nada a Pillow: algún plugin (WEBP) lee el fichero entero al abrirlo y el de JPEG se
            # atasca con una cabecera enorme
            inicio = flujo.read(3)
            cabecera = seguridad.cabecera_jpeg(flujo) if inicio == b"\xff\xd8\xff" else None
            if cabecera in ("excesiva", "sin_escaneo"):
                return None
            if inicio == b"GIF" and seguridad.cabecera_gif(flujo) != "bien":
                return None
            if tamano > seguridad.TAMANO_MAXIMO_FOTO and cabecera is None and inicio[:2] != b"BM":
                return None
            for formato in dict.fromkeys([propio, *seguridad.FORMATOS_PILLOW.values()]):
                imagen = _abrir_sin_tope(flujo, formato) if formato else None
                if imagen is not None:
                    break
            else:
                return None
            nombre = nombre_original if formato == propio else base + _EXTENSION_DE_FORMATO[formato]
            pixeles = imagen.width * imagen.height
            if pixeles <= seguridad.MAXIMO_PIXELES_FOTO and tamano <= seguridad.TAMANO_MAXIMO_FOTO:
                return ruta_origen, nombre
            if pixeles > (MAXIMO_PIXELES_REDUCIBLE_WEB if solo_jpeg else MAXIMO_PIXELES_REDUCIBLE):
                return None
            if solo_jpeg and (formato != "JPEG" or cabecera != "por_filas"):
                return None
            ruta = _reducir(imagen, formato, solo_jpeg, carpeta_temporal, cabecera == "por_filas")
        if ruta is None:
            return None
        return ruta, os.path.splitext(nombre)[0] + os.path.splitext(ruta)[1] if formato in ("BMP", "GIF") else nombre
    except Exception:
        return None


class FotoNoValida(ValueError):
    """La foto elegida no se puede preparar (no es una imagen admitida o es demasiado grande)."""


def importar_elegida(ruta_origen, destino):
    """Mete en la carpeta de fotos la foto elegida en el PC (reducida o con la extensión corregida si hace falta; ver
    preparar_foto) y devuelve el nombre con el que queda. FotoNoValida si no se puede preparar: no copia nada."""
    from . import cifrado_ficheros
    carpeta = os.path.dirname(os.path.abspath(destino))
    preparada = preparar_foto(ruta_origen, os.path.basename(destino), carpeta_temporal=carpeta)
    if preparada is None:
        raise FotoNoValida(ruta_origen)
    lista, nombre = preparada
    try:
        cifrado_ficheros.importar(lista, os.path.join(carpeta, nombre))
    finally:
        if lista != ruta_origen:
            os.remove(lista)
    return nombre


def guardar_recibida(fichero, carpeta, nombre, solo_imagen=False, preparar=False, solo_jpeg=False):
    """Guarda una foto o un vídeo recibido ([fichero]: lo que tenga .save(ruta), como los de Flask) en [carpeta]
    con [nombre] saneado, y la comprueba (extensión, tamaño y que sea de verdad lo que dice; ver seguridad.py).
    Con [solo_imagen] (fotos de antes y de después) un vídeo no vale. Devuelve el nombre guardado, o None si no
    vale (y entonces no deja nada en la carpeta).
    Con [preparar] (una persona en el navegador, no las apps) pasa antes por preparar_foto ([solo_jpeg]: entradas remotas)."""
    from . import cifrado_ficheros, seguridad
    nombre = nombre_seguro(nombre)
    ruta = ruta_en(carpeta, nombre)
    if ruta is None or (solo_imagen and seguridad.es_video(nombre)):
        return None
    # Se guarda en claro en un temporal, se valida y solo entonces se publica (cifrada si hay clave)
    temporal = cifrado_ficheros.ruta_temporal_clara(ruta)
    temporales = [temporal]
    try:
        fichero.save(temporal)
        lista = temporal
        if preparar:
            preparada = preparar_foto(temporal, nombre, solo_jpeg, carpeta_temporal=carpeta)
            if preparada is None:
                return None
            lista, final = preparada
            temporales.append(lista)
            if final != nombre:
                nombre = nombre_seguro(final)
                ruta = ruta_en(carpeta, nombre)
                if ruta is None:
                    return None
                # foto_valida juzga por la extensión: el temporal tiene que llevar la nueva
                corregido = cifrado_ficheros.ruta_temporal_clara(ruta)
                os.replace(lista, corregido)
                lista = corregido
                temporales.append(lista)
        if not seguridad.foto_valida(lista, cabecera_amplia=not preparar):      # sin preparar: la API de las apps
            return None
        cifrado_ficheros.publicar(lista, ruta)
    except (OSError, cifrado_ficheros.ErrorCifrado):
        return None
    finally:
        for sobra in temporales:
            try:
                os.remove(sobra)
            except OSError:
                pass
    return nombre


def neutralizar_nombres(texto, nombres):
    """[texto] con las marcas de las fotos de [nombres] desactivadas, sin perder el nombre: [FOTO: x] pasa a (FOTO: x),
    [FOTO_DESPUES: x] a (FOTO_DESPUES: x) y los de [FOTOS: a, b] salen de la colección (si no queda ninguno, se quita la
    marca) a una línea final (FOTOS: a). Las marcas se leen como los lectores (nombres_en), todas las colecciones
    incluidas: al quitar la primera, la segunda pasaría a leerse. Lo demás no cambia."""
    texto = texto or ""
    nombres = set(nombres)
    quitados = []

    def una_foto(m):
        if m.group(3).split("]")[0].strip() not in nombres:
            return m.group(0)
        return f"{m.group(1)}({m.group(2)}: {m.group(3).replace('[', '(')})"

    def galeria(m):
        lista = [f.strip() for f in m.group(2).split(",") if f.strip()]
        malos = [n for n in lista if n in nombres]
        if not malos:
            return m.group(0)
        quitados.extend(malos)
        buenos = [n for n in lista if n not in nombres]
        return f"{m.group(1)}[FOTOS: {', '.join(buenos)}]" if buenos else ""

    while True:                       # al quitar una marca pueden juntarse trozos y formar otra; cada vuelta acorta marcas
        nuevo = _RE_MARCA_GALERIA.sub(galeria, _RE_MARCA_FOTO.sub(una_foto, texto))
        if nuevo == texto:
            break
        texto = nuevo
    if quitados:
        linea = ", ".join(dict.fromkeys(quitados)).replace("[", "(")
        texto += ("\n" if texto else "") + f"(FOTOS: {linea})"
    return texto


# Marca (en `config`, local de cada base) de que ya se ha hecho el barrido de las marcas antiguas
CLAVE_BARRIDO = "m13_marcas_barridas"
# False = no barrer al abrir la base (GestorBaseDatos): el trabajador de la nube descarta lo que se anota al arrancar,
# así que llama al barrido él mismo cuando ya tiene los datos de la empresa (movil_trabajador.preparar_copia)
BARRIDO_AL_ABRIR = True


def barrer_marcas_antiguas(db):
    """Barrido ÚNICO de las marcas de foto que un usuario pudo plantar antes de que se comprobaran al escribir (M13 de
    la auditoría). Es sospechoso el nombre que (a) es la foto de una máquina o de un artículo o la firma de un trabajo,
    o (b) sale en marcas de varios pendientes o trabajos que no son todos del mismo autor y la misma sede. Se
    neutraliza en todos (neutralizar_nombres), se apunta en el registro de cambios y no se borra ningún fichero.
    Devuelve cuántos registros han cambiado. Si falla, no deja la marca de hecho y se reintenta en otro arranque."""
    from . import almacen, sedes, usuarios
    if db.get_config(CLAVE_BARRIDO):
        return 0
    conx = almacen._conn()
    try:
        ajenas = {f[0].strip() for f in conx.execute("SELECT foto FROM materiales WHERE foto IS NOT NULL")}
    finally:
        conx.close()
    principal = sedes.principal_id()
    registros = {}                    # (tabla, id) -> [texto original, texto nuevo, (autor, sede), título]
    con = db.conectar()
    try:
        con.execute("BEGIN IMMEDIATE")
        for sentencia in ("SELECT foto FROM maquinas WHERE foto IS NOT NULL",
                          "SELECT firma FROM tareas WHERE firma IS NOT NULL"):
            ajenas.update(f[0].strip() for f in con.execute(sentencia))
        ajenas.discard("")
        for tabla, sentencia in (
                ("pendientes", "SELECT id, detalles, COALESCE(creado_por, asignado_a), sede_id, titulo FROM pendientes "
                               "WHERE instr(detalles, '[FOTO') > 0"),
                ("tareas", "SELECT id, descripcion, usuario_id, sede_id, NULL FROM tareas "
                           "WHERE instr(descripcion, '[FOTO') > 0")):
            for id_, texto, autor, sede, titulo in con.execute(sentencia).fetchall():
                registros[(tabla, id_)] = [texto, texto, (autor, principal if sede is None else sede), titulo]
        apariciones, sospechosas = {}, set()
        # Varias vueltas: al neutralizar la primera colección de un texto puede quedar a la vista otra
        while True:
            for clave, r in registros.items():
                for nombre in nombres_en(r[1]):
                    apariciones.setdefault(nombre, set()).add(clave)
            sospechosas.update(n for n, claves in apariciones.items()
                               if n in ajenas or len({registros[c][2] for c in claves}) > 1)
            cambiado = False
            for r in registros.values():
                nuevo = neutralizar_nombres(r[1], sospechosas)
                cambiado = cambiado or nuevo != r[1]
                r[1] = nuevo
            if not cambiado:
                break
        cambiados = [(clave, r) for clave, r in registros.items() if r[1] != r[0]]
        # Una base sin ningún pendiente ni trabajo (PC nuevo, copia nueva de la nube) aún no tiene sus datos: no se da
        # por barrida, para que se barra en cuanto le lleguen
        vacia = not con.execute("SELECT EXISTS (SELECT 1 FROM pendientes) OR EXISTS (SELECT 1 FROM tareas)").fetchone()[0]
        for (tabla, id_), r in cambiados:
            columna = "detalles" if tabla == "pendientes" else "descripcion"
            con.execute(f"UPDATE {tabla} SET {columna} = ? WHERE id = ?", (r[1], id_))
        con.commit()
    except BaseException:
        con.rollback()
        raise
    finally:
        con.close()
    for (tabla, id_), (antes, despues, _, titulo) in cambiados:
        nombres = [n for n in dict.fromkeys(_nombres_de_todas(antes)) if n in sospechosas]
        es_trabajo = tabla == "tareas"
        usuarios.registrar_auditoria(
            None, id_ if es_trabajo else None, "editar",
            f"Marcas de foto neutralizadas (#{id_}): {', '.join(nombres)}",
            "trabajos" if es_trabajo else "pendientes",
            titulo or quitar_marcas_foto(antes).split("\n")[0],
            [{"campo": "Descripción" if es_trabajo else "Detalles", "antes": antes[:2000], "despues": despues[:2000]}])
    if not vacia:
        db.set_config(CLAVE_BARRIDO, "1")
    return len(cambiados)


def _nombres_de_todas(texto):
    """Como nombres_en, pero con los nombres de TODAS las colecciones [FOTOS:] (para contar lo que se ha quitado)."""
    return nombres_en(texto) + [f.strip() for m in _RE_GALERIA.finditer(texto) for f in m.group(1).split(",") if f.strip()]


def en_uso(db):
    """Nombres de fichero de foto que usa cualquier dato (trabajos, pendientes, fotos de máquinas y de artículos del
    almacén, que comparten la carpeta aunque vivan en almacen.db). Para saber qué foto es basura y cuál hay que
    restaurar de una copia; sin filtrar nombres, para no borrar nunca una foto que se usa."""
    from . import almacen
    usadas = set()
    conn = db.conectar()
    try:
        c = conn.cursor()
        for sentencia in ("SELECT descripcion FROM tareas", "SELECT detalles FROM pendientes"):
            for (texto,) in c.execute(sentencia).fetchall():
                texto = texto or ""
                for patron in (r"\[FOTO:\s*(.*?)\]", r"\[FOTO_DESPUES:\s*(.*?)\]"):
                    m = re.search(patron, texto)
                    if m:
                        usadas.add(m.group(1).strip())
                usadas.update(fotos_galeria(texto))
        try:                                   # las firmas de los trabajos (columna `firma`) también cuentan
            for (firma,) in c.execute("SELECT firma FROM tareas WHERE firma IS NOT NULL").fetchall():
                if firma:
                    usadas.add(firma.strip())
        except Exception:                      # noqa: BLE001  (base antigua sin la columna)
            pass
        for (foto,) in c.execute("SELECT foto FROM maquinas WHERE foto IS NOT NULL").fetchall():
            if foto:
                usadas.add(foto.strip())
        from . import papelera                 # lo que está en la papelera se puede restaurar: sus fotos y firmas cuentan
        usadas |= papelera.fotos_en_uso(conn)
    finally:
        conn.close()
    for material in almacen.listar_materiales():
        if material.get("foto"):
            usadas.add(material["foto"].strip())
    return usadas
