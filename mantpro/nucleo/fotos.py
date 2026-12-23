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

import os
import re

# --- Colección de fotos de un trabajo -------------------------------------
# Además de la foto de antes ([FOTO: x]) y la de después ([FOTO_DESPUES: y]),
# un trabajo puede llevar una colección de fotos extra, guardada igual que
# las otras: como una marca en la propia descripción, [FOTOS: a.jpg, b.jpg].
# Así viaja sola con el trabajo (pendiente -> historial, revertir, editar,
# sincronizar con el móvil) sin cambiar el esquema de la base de datos.
_RE_GALERIA = re.compile(r"\[FOTOS:\s*(.*?)\]")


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


def guardar_recibida(fichero, carpeta, nombre, solo_imagen=False):
    """Guarda una foto o un vídeo recibido ([fichero]: lo que tenga .save(ruta), como los de Flask) en [carpeta]
    con [nombre] saneado, y la comprueba (extensión, tamaño y que sea de verdad lo que dice; ver seguridad.py).
    Con [solo_imagen] (fotos de antes y de después) un vídeo no vale. Devuelve el nombre guardado, o None si no
    vale (y entonces no deja nada en la carpeta)."""
    from . import cifrado_ficheros, seguridad
    nombre = nombre_seguro(nombre)
    ruta = ruta_en(carpeta, nombre)
    if ruta is None or (solo_imagen and seguridad.es_video(nombre)):
        return None
    # Se guarda en claro en un temporal, se valida y solo entonces se publica (cifrada si hay clave)
    temporal = cifrado_ficheros.ruta_temporal_clara(ruta)
    try:
        fichero.save(temporal)
        if not seguridad.foto_valida(temporal):
            return None
        cifrado_ficheros.publicar(temporal, ruta)
    except (OSError, cifrado_ficheros.ErrorCifrado):
        return None
    finally:
        try:
            os.remove(temporal)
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
