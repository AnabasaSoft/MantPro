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

"""Documentación técnica por máquina (manuales, planos, esquemas): PDF o imagen (sin Qt).

Los ficheros viven en una carpeta PROPIA, hermana de la de fotos (`documentos_maquinas`), detrás de una interfaz
(`AlmacenLocal` hoy; mañana puede ser otra con los mismos métodos). Los datos (título, tipo, tamaño, huella…) van en
la tabla `maquina_documentos` de mantenimiento.db y viajan con la sincronización como cualquier otra entidad; los
FICHEROS viajan aparte (`sincro_fotos.py`, tipo «documentos»).

Solo los ADMINISTRADORES añaden, cambian el título y quitan: se comprueba aquí, en el núcleo (lo usan el PC, la
API de los móviles y MantPro Web), no solo ocultando botones. El resto solo ve y abre.

El nombre en disco es `doc_<uuid4 hex>.<ext>` (nunca el que puso el usuario, que solo es el título visible). Los
errores son CÓDIGOS (ValueError), nunca texto: TEXTOS da la clave de traducción de cada uno."""

import hashlib
import os
import re
import shutil
import tempfile
import uuid
from datetime import datetime

from .. import idiomas
from . import cifrado_ficheros, seguridad
from . import sedes as _sedes
from . import usuarios as _usuarios

CARPETA = "documentos_maquinas"
NOMBRE_FICHERO = re.compile(r"^doc_[0-9a-f]{32}\.(pdf|jpg|jpeg|png|webp)$")
MAX_TITULO = 200

TEXTOS = {"solo_admin": "doc_err_solo_admin", "tipo_no_permitido": "doc_err_tipo", "documento_vacio": "doc_err_vacio",
          "documento_demasiado_grande": "doc_err_grande", "documento_no_valido": "doc_err_no_valido",
          "maquina_no_existe": "doc_err_maquina", "no_existe": "doc_err_no_existe", "nombre_invalido": "doc_err_no_valido",
          "titulo_vacio": "doc_err_titulo", "no_guardado": "doc_err_no_guardado"}


def texto_error(codigo):
    return idiomas.t(TEXTOS.get(codigo, "doc_err_no_valido"))


def carpeta_documentos(carpeta_datos):
    """La carpeta de documentos dentro de la carpeta de datos [carpeta_datos]."""
    return os.path.join(carpeta_datos, CARPETA)


def carpeta_hermana(carpeta_fotos):
    """La carpeta de documentos que acompaña a la de fotos [carpeta_fotos] (misma carpeta padre)."""
    return carpeta_documentos(os.path.dirname(os.path.abspath(carpeta_fotos)))


# ---------------------------------------------------------------- dónde se guardan los ficheros

class AlmacenLocal:
    """Los ficheros de documentos en una carpeta del disco. Cualquier otro almacén (S3…) debe tener estos mismos
    métodos. Solo admite nombres `doc_<hex>.<ext>`: nada de rutas ni nombres del usuario."""

    def __init__(self, carpeta):
        self.carpeta = carpeta

    @staticmethod
    def nombre_valido(nombre):
        return isinstance(nombre, str) and bool(NOMBRE_FICHERO.match(nombre))

    def ruta(self, nombre):
        """Ruta del fichero [nombre] (exista o no). ValueError «nombre_invalido» si el nombre no es de un documento."""
        if not self.nombre_valido(nombre):
            raise ValueError("nombre_invalido")
        return os.path.join(self.carpeta, nombre)

    def guardar(self, nombre, origen):
        """Guarda [origen] (bytes o ruta de un fichero) como [nombre], escribiendo a un temporal y renombrando: nadie
        ve un documento a medias."""
        destino = self.ruta(nombre)
        cifrado_ficheros.carpeta_privada(self.carpeta)
        if isinstance(origen, (bytes, bytearray)):
            cifrado_ficheros.escribir(destino, origen)       # atómico; cifrado si hay clave
        else:
            cifrado_ficheros.escribir_desde(destino, origen)
        try:
            os.chmod(destino, cifrado_ficheros.modo_fichero())
        except OSError:
            pass
        return destino

    def existe(self, nombre):
        return self.nombre_valido(nombre) and os.path.isfile(os.path.join(self.carpeta, nombre))

    def borrar(self, nombre):
        """Borra el fichero. True si existía."""
        ruta = self.ruta(nombre)
        try:
            os.remove(ruta)
            return True
        except OSError:
            return False

    def listar(self):
        """Nombres de los documentos que hay en la carpeta."""
        try:
            return sorted(e.name for e in os.scandir(self.carpeta) if e.is_file() and self.nombre_valido(e.name))
        except OSError:
            return []


# ---------------------------------------------------------------- tabla

def _conectar(db):
    """[db]: un objeto con conectar() (GestorBaseDatos) o la ruta de mantenimiento.db."""
    if isinstance(db, (str, os.PathLike)):
        from .conexion_bd import conectar
        return conectar(db, timeout=20)
    return db.conectar()


def inicializar(db):
    """Crea la tabla `maquina_documentos` si falta (idempotente)."""
    con = _conectar(db)
    try:
        con.execute("""
            CREATE TABLE IF NOT EXISTS maquina_documentos (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                uuid        TEXT UNIQUE,
                maquina_id  INTEGER NOT NULL,
                titulo      TEXT NOT NULL,
                fichero     TEXT NOT NULL,
                tipo        TEXT,
                tamano      INTEGER,
                sha256      TEXT,
                creado      TEXT
            )""")
        con.execute("CREATE INDEX IF NOT EXISTS idx_maquina_documentos_maquina ON maquina_documentos(maquina_id)")
        con.commit()
    finally:
        con.close()


_CAMPOS = "d.id, d.uuid, d.maquina_id, d.titulo, d.fichero, d.tipo, d.tamano, d.sha256, d.creado"


def _fila(f):
    return {"id": f[0], "uuid": f[1], "maquina_id": f[2], "titulo": f[3], "fichero": f[4], "tipo": f[5],
            "tamano": f[6] or 0, "sha256": f[7] or "", "creado": f[8] or ""}


def _admin(usuario):
    # es_admin(None) miraría la sesión del PC: aquí quien lo hace se pide siempre de forma explícita
    if not usuario or not _usuarios.es_admin(usuario):
        raise ValueError("solo_admin")


def _por_uuid(con, uuid_doc):
    f = con.execute(f"SELECT {_CAMPOS} FROM maquina_documentos d WHERE d.uuid = ?", (uuid_doc,)).fetchone()
    if not f:
        raise ValueError("no_existe")
    return _fila(f)


def _nombre_maquina(con, maquina_id):
    f = con.execute("SELECT nombre FROM maquinas WHERE id = ?", (maquina_id,)).fetchone()
    return f[0] if f else str(maquina_id)


def titulo_de_fichero(ruta_o_nombre):
    """El título por defecto: el nombre del fichero sin carpeta ni extensión."""
    return os.path.splitext(os.path.basename(str(ruta_o_nombre)))[0].strip()[:MAX_TITULO]


def _titulo(titulo, por_defecto):
    t = (titulo if titulo is not None else por_defecto or "").strip()[:MAX_TITULO]
    if not t:
        raise ValueError("titulo_vacio")
    return t


def _sha256(ruta):
    h = hashlib.sha256()
    with open(ruta, "rb") as f:
        for bloque in iter(lambda: f.read(1024 * 1024), b""):
            h.update(bloque)
    return h.hexdigest()


# ---------------------------------------------------------------- escribir (solo administradores)

def _anadir_sin_registro(db, almacen, usuario, maquina_id, ruta_origen, titulo=None, nombre_original=None):
    _admin(usuario)
    temporal = None
    if isinstance(ruta_origen, (bytes, bytearray)):
        # Bytes (p. ej. lo que sube MantPro Web): se validan igual que un fichero, vía un temporal con su extensión
        ext_orig = os.path.splitext(str(nombre_original or ""))[1].lower()
        fd, temporal = tempfile.mkstemp(suffix=ext_orig or ".bin")
        with os.fdopen(fd, "wb") as f:
            f.write(ruta_origen)
        ruta_origen = temporal
    try:
        original = str(nombre_original or ruta_origen)
        error = seguridad.comprobar_documento(ruta_origen, original)
        if error:
            raise ValueError(error)
        con = _conectar(db)
        try:
            if con.execute("SELECT 1 FROM maquinas WHERE id = ?", (maquina_id,)).fetchone() is None:
                raise ValueError("maquina_no_existe")
            titulo = _titulo(titulo, titulo_de_fichero(original))
            extension = os.path.splitext(original)[1].lower()
            fichero = f"doc_{uuid.uuid4().hex}{extension}"
            almacen.guardar(fichero, ruta_origen)
            try:
                tamano, huella = os.path.getsize(ruta_origen), _sha256(ruta_origen)
                nuevo = uuid.uuid4().hex
                con.execute("INSERT INTO maquina_documentos (uuid, maquina_id, titulo, fichero, tipo, tamano, sha256, creado) "
                            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                            (nuevo, maquina_id, titulo, fichero, seguridad.tipo_documento(fichero), tamano, huella,
                             datetime.now().strftime("%Y-%m-%d %H:%M:%S")))
                con.commit()
            except Exception:
                almacen.borrar(fichero)
                raise
            doc = _por_uuid(con, nuevo)
            doc["maquina"] = _nombre_maquina(con, maquina_id)
            return doc
        finally:
            con.close()
    finally:
        if temporal:
            try:
                os.remove(temporal)
            except OSError:
                pass


def anadir(db, almacen, usuario, maquina_id, ruta_origen, titulo=None, nombre_original=None):
    """Añade un documento a la máquina [maquina_id] (solo administradores). [ruta_origen]: ruta del fichero (o sus
    bytes, con [nombre_original] para saber el tipo). [titulo]: por defecto el nombre del fichero sin extensión.
    Devuelve el documento (dict con id, uuid, maquina_id, titulo, fichero, tipo, tamano, sha256, creado).
    Códigos: solo_admin, maquina_no_existe, tipo_no_permitido, documento_vacio, documento_demasiado_grande,
    documento_no_valido, titulo_vacio."""
    doc = _anadir_sin_registro(db, almacen, usuario, maquina_id, ruta_origen, titulo, nombre_original)
    _usuarios.auditar("maquinas", "editar", doc["maquina"],
                      cambios=[{"campo": "Documento", "antes": "", "despues": doc["titulo"]}])
    return doc


def _cambiar_titulo_sin_registro(db, usuario, uuid_doc, titulo):
    _admin(usuario)
    con = _conectar(db)
    try:
        antes = _por_uuid(con, uuid_doc)
        titulo = _titulo(titulo, None)
        con.execute("UPDATE maquina_documentos SET titulo = ? WHERE uuid = ?", (titulo, uuid_doc))
        con.commit()
        return antes, _nombre_maquina(con, antes["maquina_id"]), titulo
    finally:
        con.close()


def cambiar_titulo(db, usuario, uuid_doc, titulo):
    """Cambia el título visible del documento [uuid_doc] (solo administradores). Códigos: solo_admin, no_existe,
    titulo_vacio."""
    antes, maquina, nuevo = _cambiar_titulo_sin_registro(db, usuario, uuid_doc, titulo)
    _usuarios.auditar("maquinas", "editar", maquina, cambios=[{"campo": "Documento", "antes": antes["titulo"], "despues": nuevo}])
    return nuevo


def _quitar_sin_registro(db, almacen, usuario, uuid_doc):
    _admin(usuario)
    con = _conectar(db)
    try:
        doc = _por_uuid(con, uuid_doc)
        maquina = _nombre_maquina(con, doc["maquina_id"])
        con.execute("DELETE FROM maquina_documentos WHERE uuid = ?", (uuid_doc,))
        con.commit()
        otros = con.execute("SELECT COUNT(*) FROM maquina_documentos WHERE fichero = ?", (doc["fichero"],)).fetchone()[0]
    finally:
        con.close()
    if not otros and AlmacenLocal.nombre_valido(doc["fichero"]):
        almacen.borrar(doc["fichero"])
        _avisar_borrado([doc["fichero"]], almacen)
    return doc, maquina


def _avisar_borrado(nombres, almacen):
    """Apunta los ficheros borrados para avisar a la nube en la próxima pasada (si este PC sincroniza)."""
    try:
        from . import sincro_fotos
        sincro_fotos.anotar_borradas(nombres, os.path.dirname(os.path.abspath(almacen.carpeta)), sincro_fotos.DOCUMENTOS)
    except Exception as ex:      # noqa: BLE001  (no debe impedir quitar)
        print(f"Documentos: no se pudo anotar el borrado ({ex})")


def quitar(db, almacen, usuario, uuid_doc):
    """Quita el documento [uuid_doc] (la fila y el fichero) (solo administradores). Códigos: solo_admin, no_existe."""
    doc, maquina = _quitar_sin_registro(db, almacen, usuario, uuid_doc)
    _usuarios.auditar("maquinas", "editar", maquina, cambios=[{"campo": "Documento", "antes": doc["titulo"], "despues": ""}])
    return True


ALMACEN = None       # el almacén de este proceso (lo fija el PC o el servidor de móviles al arrancar)


def configurar_almacen(almacen):
    global ALMACEN
    ALMACEN = almacen


def borrar_de_maquinas(db, almacen, maquina_ids):
    """Borra los documentos (filas y ficheros) de las máquinas [maquina_ids]: se llama al borrar una máquina con sus
    submáquinas. No comprueba el usuario (quien borra la máquina ya lo ha comprobado). Sin [almacen] usa el del
    proceso (`configurar_almacen`); si no hay ninguno solo se borran las filas (los ficheros sueltos los recoge la
    limpieza de la sincronización). Devuelve cuántos se quitaron."""
    ids = list(maquina_ids)
    almacen = almacen or ALMACEN
    if not ids:
        return 0
    marcas = ",".join("?" * len(ids))
    con = _conectar(db)
    try:
        ficheros = [f[0] for f in con.execute(f"SELECT fichero FROM maquina_documentos WHERE maquina_id IN ({marcas})", ids)]
        con.execute(f"DELETE FROM maquina_documentos WHERE maquina_id IN ({marcas})", ids)
        con.commit()
        quedan = {f[0] for f in con.execute("SELECT fichero FROM maquina_documentos")}
    finally:
        con.close()
    if almacen is not None:
        for f in ficheros:
            if f not in quedan and AlmacenLocal.nombre_valido(f):
                almacen.borrar(f)
        if ficheros:
            _avisar_borrado(ficheros, almacen)
    return len(ficheros)


def borrar_de_maquinas_inexistentes(con, carpeta_ficheros=None):
    """Quita los documentos cuya máquina ya no existe (la borró otro PC y el borrado llegó con la sincronización)
    y sus ficheros locales. [con]: la conexión de mantenimiento.db, SIN silenciar: el borrado se anota y se propaga.
    Una fila que llegue con `maquina_id` NULL no entra (la columna es NOT NULL: la bajada la rechaza y la cuenta en
    «rechazados»), así que nunca se borra por error un documento cuya máquina aún no ha llegado. Devuelve cuántas
    filas se quitaron."""
    filas = con.execute("SELECT d.uuid, d.fichero FROM maquina_documentos d LEFT JOIN maquinas m ON m.id = d.maquina_id "
                        "WHERE m.id IS NULL").fetchall()
    for uuid_doc, _ in filas:
        con.execute("DELETE FROM maquina_documentos WHERE uuid = ?", (uuid_doc,))
    con.commit()
    if filas:
        quedan = {f[0] for f in con.execute("SELECT fichero FROM maquina_documentos")}
        almacen = ALMACEN or (AlmacenLocal(carpeta_ficheros) if carpeta_ficheros else None)
        if almacen is not None:
            for _, f in filas:
                if f not in quedan and AlmacenLocal.nombre_valido(f):
                    almacen.borrar(f)
    return len(filas)


# ---------------------------------------------------------------- leer (todos)

def de_maquina(db, maquina_id):
    """Los documentos de una máquina, por título: [{id, uuid, maquina_id, titulo, fichero, tipo, tamano, sha256, creado}]."""
    con = _conectar(db)
    try:
        return [_fila(f) for f in con.execute(
            f"SELECT {_CAMPOS} FROM maquina_documentos d WHERE d.maquina_id = ? ORDER BY d.titulo COLLATE NOCASE, d.id",
            (maquina_id,))]
    finally:
        con.close()


def todos(db, sedes_permitidas=None):
    """Todos los documentos de las máquinas de las sedes [sedes_permitidas] (lo que da `sedes.permitidas(usuario)`:
    None = todas, o la lista de ids), por máquina y título."""
    con = _conectar(db)
    try:
        filtro = _sedes.condicion(sedes_permitidas, "m.sede_id")
        return [_fila(f) for f in con.execute(
            f"SELECT {_CAMPOS} FROM maquina_documentos d JOIN maquinas m ON m.id = d.maquina_id WHERE {filtro} "
            "ORDER BY d.maquina_id, d.titulo COLLATE NOCASE, d.id")]
    finally:
        con.close()


def por_fichero(db, fichero):
    """El documento con ese nombre de fichero (dict) o None, con `sede_id` de su máquina (para comprobar quién lo ve)."""
    con = _conectar(db)
    try:
        f = con.execute(f"SELECT {_CAMPOS}, m.sede_id FROM maquina_documentos d JOIN maquinas m ON m.id = d.maquina_id "
                        "WHERE d.fichero = ?", (fichero,)).fetchone()
        return {**_fila(f), "sede_id": f[9]} if f else None
    finally:
        con.close()


def visible_para(doc, sedes_permitidas):
    """True si el documento [doc] (con `sede_id`, de `por_fichero`) es de una sede que ve el usuario."""
    return _sedes.de_la_sede(doc.get("sede_id"), sedes_permitidas)


def en_uso(db):
    """Nombres de fichero que usa algún documento de este PC (para la sincronización y la limpieza): los de las
    máquinas, los de las contratas (documentos de la contrata y adjuntos de trabajos) y los adjuntos de trabajos,
    pendientes y pedidos, que comparten carpeta."""
    con = _conectar(db)
    try:
        usados = {f[0] for f in con.execute("SELECT fichero FROM maquina_documentos")}
    finally:
        con.close()
    from . import adjuntos, contratas
    return usados | contratas.en_uso() | adjuntos.en_uso()


def tamano_legible(n):
    """«1,2 MB», «340 KB»… para las tablas (coma decimal salvo en inglés y chino)."""
    n = float(n or 0)
    for unidad in ("B", "KB", "MB", "GB"):
        if n < 1024 or unidad == "GB":
            texto = f"{n:.0f}" if unidad == "B" else f"{n:.1f}"
            if idiomas.get_idioma() not in ("en", "zh"):
                texto = texto.replace(".", ",")
            return f"{texto} {unidad}"
        n /= 1024
