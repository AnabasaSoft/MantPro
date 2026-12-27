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


"""Adjuntos (PDF o imagen) de un trabajo, un pendiente o un pedido de compra (sin Qt): ofertas, confirmaciones de
pedido, facturas…

  * `trabajo_adjuntos` (mantenimiento.db): de un trabajo (`tarea_id`) o de un pendiente (`pendiente_id`), nunca de los
    dos. Al completar un pendiente sus adjuntos pasan al trabajo (`pasar_a_trabajo`) y al revertirlo vuelven
    (`pasar_a_pendiente`).
  * `pedido_adjuntos` (almacen.db): de un pedido de compra.

Los FICHEROS van donde los documentos de máquina y los de contratas (carpeta `documentos_maquinas`, nombre
`doc_<uuid4 hex>.<ext>`, `documentos.ALMACEN`): así los llevan solos las copias, el cifrado y la sincronización.
Son aparte de los adjuntos de CONTRATA (`trabajo_adjuntos_contrata`, ver contratas.py).

Llevan precios: SOLO los administradores los ven, añaden, renombran o quitan, y se comprueba aquí, en el núcleo.
Las funciones `_x_sin_registro` hacen el trabajo y las públicas lo apuntan en el registro de cambios.

Los errores son CÓDIGOS (ValueError), nunca texto: TEXTOS da la clave de traducción de cada uno."""

import os
import uuid
from datetime import datetime

from .. import idiomas
from . import almacen as _almacen
from . import contratas, documentos, maquinas, sedes
from . import usuarios as _usuarios
from .conexion_bd import conectar, sqlite3 as _sqlite3

MAX_ADJUNTOS = 50          # por trabajo, pendiente o pedido
MAX_TITULO = 120

# destino: (base, tabla de adjuntos, columna que lo une con el destino, tabla del destino)
_DESTINOS = {"trabajo": ("mant", "trabajo_adjuntos", "tarea_id", "tareas"),
             "pendiente": ("mant", "trabajo_adjuntos", "pendiente_id", "pendientes"),
             "pedido": ("alma", "pedido_adjuntos", "pedido_id", "pedidos")}
_TABLAS = (("mant", "trabajo_adjuntos"), ("alma", "pedido_adjuntos"))
_CAMPOS = "uuid, titulo, fichero, tipo, tamano, creado, usuario_nombre"

TEXTOS = {"solo_admin": "adj_err_solo_admin", "demasiados_adjuntos": "adj_err_max",
          "destino_no_existe": "adj_err_destino", "tipo_no_permitido": "doc_err_tipo",
          "documento_vacio": "doc_err_vacio", "documento_demasiado_grande": "doc_err_grande",
          "documento_no_valido": "doc_err_no_valido", "no_existe": "doc_err_no_existe",
          "titulo_vacio": "doc_err_titulo", "no_guardado": "doc_err_no_guardado"}


def texto_error(codigo):
    return idiomas.t(TEXTOS.get(codigo, "doc_err_no_valido")).replace("{n}", str(MAX_ADJUNTOS))


def _con(base):
    return _usuarios._conn() if base == "mant" else _almacen._conn()


# ---------------------------------------------------------------- tablas

def inicializar():
    """Crea las dos tablas si faltan (idempotente). No llevan CHECK de «un solo destino»: la sincronización puede
    dejar una referencia vacía un momento; lo garantizan las funciones de este módulo."""
    columnas = """titulo TEXT NOT NULL, fichero TEXT NOT NULL, tipo TEXT, tamano INTEGER, sha256 TEXT, creado TEXT,
                  usuario_nombre TEXT"""
    con = _con("mant")
    try:
        con.execute(f"""CREATE TABLE IF NOT EXISTS trabajo_adjuntos (
            id INTEGER PRIMARY KEY AUTOINCREMENT, uuid TEXT UNIQUE, tarea_id INTEGER, pendiente_id INTEGER, {columnas})""")
        con.execute("CREATE INDEX IF NOT EXISTS idx_trabajo_adjuntos_tarea ON trabajo_adjuntos(tarea_id)")
        con.execute("CREATE INDEX IF NOT EXISTS idx_trabajo_adjuntos_pendiente ON trabajo_adjuntos(pendiente_id)")
        con.commit()
    finally:
        con.close()
    con = _con("alma")
    try:
        con.execute(f"""CREATE TABLE IF NOT EXISTS pedido_adjuntos (
            id INTEGER PRIMARY KEY AUTOINCREMENT, uuid TEXT UNIQUE, pedido_id INTEGER, {columnas})""")
        con.execute("CREATE INDEX IF NOT EXISTS idx_pedido_adjuntos_pedido ON pedido_adjuntos(pedido_id)")
        con.commit()
    finally:
        con.close()


def _admin(usuario):
    # es_admin(None) miraría la sesión del PC: aquí quien lo hace se pide siempre de forma explícita
    if not usuario or not _usuarios.es_admin(usuario):
        raise ValueError("solo_admin")


def _titulo(titulo, por_defecto):
    """En una línea, sin marcas de foto ni de referencia y como mucho MAX_TITULO (el saneado de la ficha técnica)."""
    t = " ".join(maquinas._texto_ficha(titulo if titulo is not None else por_defecto, MAX_TITULO).split())
    if not t:
        raise ValueError("titulo_vacio")
    return t


# ---------------------------------------------------------------- leer

def _lista(usuario, destino, id_destino):
    _admin(usuario)
    base, tabla, columna, _ = _DESTINOS[destino]
    con = _con(base)
    try:
        filas = con.execute(f"SELECT {_CAMPOS} FROM {tabla} WHERE {columna} = ? ORDER BY creado, id",
                            (id_destino,)).fetchall()
    finally:
        con.close()
    return [{"uuid": f[0], "titulo": f[1], "fichero": f[2], "tipo": f[3], "tamano": f[4] or 0, "creado": f[5] or "",
             "usuario_nombre": f[6] or ""} for f in filas]


def de_trabajo(usuario, tarea_id):
    """Los adjuntos del trabajo, del más antiguo al más nuevo (solo administradores; código solo_admin)."""
    return _lista(usuario, "trabajo", tarea_id)


def de_pendiente(usuario, pendiente_id):
    """Los adjuntos del pendiente (solo administradores)."""
    return _lista(usuario, "pendiente", pendiente_id)


def de_pedido(usuario, pedido_id):
    """Los adjuntos del pedido de compra (solo administradores)."""
    return _lista(usuario, "pedido", pedido_id)


def contar(usuario, destino, ids):
    """{id: cuántos adjuntos} de los [ids] que tienen alguno. A quien no es administrador, {} (ni sabe que existen)."""
    if not usuario or not _usuarios.es_admin(usuario):
        return {}
    base, tabla, columna, _ = _DESTINOS[destino]
    ids = set(ids)
    if not ids:
        return {}
    con = _con(base)
    try:
        filas = con.execute(f"SELECT {columna}, COUNT(*) FROM {tabla} WHERE {columna} IS NOT NULL GROUP BY {columna}").fetchall()
    finally:
        con.close()
    return {f[0]: f[1] for f in filas if f[0] in ids}


# ---------------------------------------------------------------- escribir (solo administradores)

def _objeto(usuario, destino, id_destino):
    """(categoría, «Afecta a», id de trabajo) del destino en el registro de cambios. ValueError
    «destino_no_existe» si no existe o es de una sede que [usuario] no ve."""
    base, _, _, tabla = _DESTINOS[destino]
    campo = {"trabajo": "descripcion", "pendiente": "titulo", "pedido": "proveedor_id"}[destino]
    con = _con(base)
    try:
        fila = con.execute(f"SELECT {campo} FROM {tabla} WHERE id = ?", (id_destino,)).fetchone()
        if fila is None:
            raise ValueError("destino_no_existe")
        if destino == "pedido":
            try:
                p = con.execute("SELECT nombre FROM proveedores WHERE id = ?", (fila[0],)).fetchone()
            except _sqlite3.OperationalError:
                p = None
            return "almacen", f"Pedido {id_destino} a {p[0] if p else fila[0]}", None
    finally:
        con.close()
    if not sedes.de_la_sede(sedes.sede_de(tabla, id_destino), sedes.permitidas(usuario)):
        raise ValueError("destino_no_existe")
    objeto = (fila[0] or "").split("\n")[0][:120]
    return ("trabajos", objeto, id_destino) if destino == "trabajo" else ("pendientes", objeto, None)


def _auditar(usuario, destino, id_destino, campo, antes, despues):
    try:
        categoria, objeto, tarea_id = _objeto(usuario, destino, id_destino)
    except ValueError:
        categoria, objeto, tarea_id = "trabajos", str(id_destino), None
    _usuarios.auditar(categoria, "editar", objeto, objeto_id=tarea_id,
                      cambios=[{"campo": campo, "antes": antes, "despues": despues}])


def _anadir_sin_registro(usuario, destino, id_destino, ruta_origen, titulo=None):
    _admin(usuario)
    if destino not in _DESTINOS:
        raise ValueError("destino_no_existe")
    _objeto(usuario, destino, id_destino)
    ficheros = documentos.ALMACEN
    if ficheros is None:
        raise ValueError("no_guardado")
    base, tabla, columna, _ = _DESTINOS[destino]
    con = _con(base)
    try:
        if con.execute(f"SELECT COUNT(*) FROM {tabla} WHERE {columna} = ?", (id_destino,)).fetchone()[0] >= MAX_ADJUNTOS:
            raise ValueError("demasiados_adjuntos")
        datos = contratas._guardar_fichero(ficheros, ruta_origen, None)
        try:
            titulo = _titulo(titulo, documentos.titulo_de_fichero(datos["original"]))
            nuevo = uuid.uuid4().hex
            con.execute(f"INSERT INTO {tabla} (uuid, {columna}, titulo, fichero, tipo, tamano, sha256, creado, "
                        "usuario_nombre) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        (nuevo, id_destino, titulo, datos["fichero"], datos["tipo"], datos["tamano"], datos["sha256"],
                         datetime.now().strftime("%Y-%m-%d %H:%M:%S"), usuario.get("nombre") or ""))
            con.commit()
        except Exception:
            ficheros.borrar(datos["fichero"])
            raise
    finally:
        con.close()
    return nuevo, titulo


def anadir(usuario, destino, id_destino, ruta_origen, titulo=None):
    """Añade el fichero [ruta_origen] a [destino] («trabajo», «pendiente» o «pedido») y devuelve su uuid. [titulo]:
    por defecto el nombre del fichero. Códigos: solo_admin, destino_no_existe, demasiados_adjuntos, tipo_no_permitido,
    documento_vacio, documento_demasiado_grande, documento_no_valido, titulo_vacio, no_guardado."""
    nuevo, titulo = _anadir_sin_registro(usuario, destino, id_destino, ruta_origen, titulo)
    _auditar(usuario, destino, id_destino, "Adjunto añadido", "", titulo)
    return nuevo


def _buscar(uuid_adj):
    """(base, tabla, destino, id del destino, título, fichero) del adjunto. ValueError «no_existe»."""
    for base, tabla in _TABLAS:
        con = _con(base)
        try:
            columnas = "tarea_id, pendiente_id" if base == "mant" else "pedido_id, NULL"
            f = con.execute(f"SELECT {columnas}, titulo, fichero FROM {tabla} WHERE uuid = ?", (uuid_adj,)).fetchone()
        finally:
            con.close()
        if f is None:
            continue
        if base == "alma":
            destino, id_destino = "pedido", f[0]
        else:
            destino, id_destino = ("trabajo", f[0]) if f[0] is not None else ("pendiente", f[1])
        return base, tabla, destino, id_destino, f[2], f[3]
    raise ValueError("no_existe")


def _cambiar_titulo_sin_registro(usuario, uuid_adj, titulo):
    _admin(usuario)
    base, tabla, destino, id_destino, antes, _ = _buscar(uuid_adj)
    titulo = _titulo(titulo, None)
    con = _con(base)
    try:
        con.execute(f"UPDATE {tabla} SET titulo = ? WHERE uuid = ?", (titulo, uuid_adj))
        con.commit()
    finally:
        con.close()
    return destino, id_destino, antes, titulo


def cambiar_titulo(usuario, uuid, titulo):
    """Cambia el título del adjunto [uuid] (solo administradores). Códigos: solo_admin, no_existe, titulo_vacio."""
    destino, id_destino, antes, despues = _cambiar_titulo_sin_registro(usuario, uuid, titulo)
    if antes != despues:
        _auditar(usuario, destino, id_destino, "Adjunto renombrado", antes, despues)
    return True


def _quitar_sin_registro(usuario, uuids):
    _admin(usuario)
    hallados = [(u, _buscar(u)) for u in dict.fromkeys(uuids)]      # todos o ninguno
    for base, _ in _TABLAS:
        de_la_base = [(u, h) for u, h in hallados if h[0] == base]
        if not de_la_base:
            continue
        con = _con(base)
        try:
            for u, h in de_la_base:
                con.execute(f"DELETE FROM {h[1]} WHERE uuid = ?", (u,))
            con.commit()
        finally:
            con.close()
    contratas._borrar_ficheros(documentos.ALMACEN, [h[5] for _, h in hallados])
    return [(h[2], h[3], h[4]) for _, h in hallados]


def quitar(usuario, uuids):
    """Quita los adjuntos [uuids] (filas, y los ficheros que ya no use nada) (solo administradores). Devuelve cuántos.
    Códigos: solo_admin, no_existe."""
    quitados = _quitar_sin_registro(usuario, uuids)
    for destino, id_destino, titulo in quitados:
        _auditar(usuario, destino, id_destino, "Adjunto quitado", titulo, "")
    return len(quitados)


# ---------------------------------------------------------------- interno (sin permisos: quien llama ya los ha mirado)

def pasar_a_trabajo(pendiente_id, tarea_id):
    """Los adjuntos del pendiente [pendiente_id] pasan al trabajo [tarea_id] (al completarlo). Devuelve cuántos."""
    con = _con("mant")
    try:
        n = con.execute("UPDATE trabajo_adjuntos SET tarea_id = ?, pendiente_id = NULL WHERE pendiente_id = ?",
                        (tarea_id, pendiente_id)).rowcount
        con.commit()
    finally:
        con.close()
    return n


def pasar_a_pendiente(tarea_id, pendiente_id):
    """Los adjuntos del trabajo [tarea_id] vuelven al pendiente [pendiente_id] (al revertirlo). Devuelve cuántos."""
    con = _con("mant")
    try:
        n = con.execute("UPDATE trabajo_adjuntos SET pendiente_id = ?, tarea_id = NULL WHERE tarea_id = ?",
                        (pendiente_id, tarea_id)).rowcount
        con.commit()
    finally:
        con.close()
    return n


def tiene(destino, id_destino):
    """True si el trabajo o pendiente tiene algún adjunto."""
    base, tabla, columna, _ = _DESTINOS[destino]
    con = _con(base)
    try:
        return con.execute(f"SELECT 1 FROM {tabla} WHERE {columna} = ? LIMIT 1", (id_destino,)).fetchone() is not None
    finally:
        con.close()


def exigir_admin_si_tiene(usuario, destino, id_destino):
    """Lo que tiene adjuntos solo lo borra un administrador. Mismo código que con los datos de contrata, para no
    decir a los demás que hay adjuntos (ValueError «contrata_solo_admin»)."""
    if not _usuarios.es_admin(usuario) and tiene(destino, id_destino):
        raise ValueError("contrata_solo_admin")


def borrar_de(destino, ids, conservar_ficheros=False):
    """Quita los adjuntos (filas y ficheros) de los trabajos, pendientes o pedidos [ids]: se llama al borrarlos.
    Con [conservar_ficheros] (van a la papelera) solo las filas. Devuelve cuántos."""
    ids = list(ids)
    if not ids:
        return 0
    base, tabla, columna, _ = _DESTINOS[destino]
    nombres = []
    con = _con(base)
    try:
        for i in ids:
            nombres += [f[0] for f in con.execute(f"SELECT fichero FROM {tabla} WHERE {columna} = ?", (i,))]
            con.execute(f"DELETE FROM {tabla} WHERE {columna} = ?", (i,))
        con.commit()
    finally:
        con.close()
    if nombres and not conservar_ficheros:
        contratas._borrar_ficheros(documentos.ALMACEN, nombres)
    return len(nombres)


# ---------------------------------------------------------------- ficheros vivos (limpiezas, copias, sincronización)

_VIVOS = {"mant": ("SELECT a.fichero FROM trabajo_adjuntos a JOIN tareas t ON t.id = a.tarea_id",
                   "SELECT a.fichero FROM trabajo_adjuntos a JOIN pendientes p ON p.id = a.pendiente_id",
                   # sin padre (un conflicto de sincronización): su fichero no se borra
                   "SELECT fichero FROM trabajo_adjuntos WHERE tarea_id IS NULL AND pendiente_id IS NULL"),
          "alma": ("SELECT a.fichero FROM pedido_adjuntos a JOIN pedidos p ON p.id = a.pedido_id",)}


def _vivos(con, base):
    usados = set()
    for consulta in _VIVOS[base]:
        try:
            usados |= {f[0] for f in con.execute(consulta)}
        except _sqlite3.OperationalError as e:      # base de antes de los adjuntos (copia antigua): no hay ninguno
            if "no such table" not in str(e):
                raise
    return usados


def en_uso():
    """Nombres de fichero que usa algún adjunto de un trabajo, pendiente o pedido que existe (bases de este proceso).
    Los de la papelera los cuenta `contratas.en_uso`."""
    usados = set()
    for base, _ in _TABLAS:
        con = _con(base)
        try:
            usados |= _vivos(con, base)
        finally:
            con.close()
    return usados


def ficheros_vivos_en(carpeta):
    """Como `en_uso`, sobre las bases de la carpeta de datos [carpeta]. Lanza una excepción si no se puede leer
    alguna (no crea ninguna): quien lo use no debe borrar nada en ese caso."""
    vivos = set()
    for base, nombre in (("mant", "mantenimiento.db"), ("alma", "almacen.db")):
        ruta = os.path.join(carpeta, nombre)
        if not os.path.isfile(ruta):
            raise FileNotFoundError(nombre)
        con = conectar(ruta, timeout=10)
        try:
            vivos |= _vivos(con, base)
        finally:
            con.close()
    return vivos
