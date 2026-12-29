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

"""Contratas externas (sin Qt): documentos de cada contrata con vencimiento, adjuntos de un trabajo y los datos de la
contrata de cada trabajo (importe, factura).

Las contratas son filas de la tabla `proveedores` con `es_contrata = 1`, pero una cosa APARTE de los proveedores de
artículos (ver proveedores.py: `listar_contratas`, `crear_contrata`…). Aquí viven:
  * `contrata_documentos` (almacen.db, junto a `proveedores`): seguros, certificados, etc., con un vencimiento opcional.
  * `trabajo_adjuntos_contrata` (mantenimiento.db, junto a `tareas`): albaranes, facturas escaneadas de un trabajo.
  * las columnas `contrata_id`, `contrata_nombre`, `contrata_importe` y `contrata_factura` de `tareas`.

Los FICHEROS van en la MISMA carpeta que los documentos de máquina (`documentos_maquinas`; en la nube,
`<datos>/documentos/<empresa>/`), con el mismo AlmacenLocal (`documentos.ALMACEN`), cifrado, formatos (PDF o imagen),
tamaño máximo y nombre `doc_<uuid4 hex>.<ext>`: así las copias, el cifrado y la sincronización de ficheros los llevan
solos. No se sirven por /api/documento ni por la web de documentos, que solo entregan los presentes en
`maquina_documentos`. La lógica es la de documentos.py, importada, no copiada; `documentos.en_uso` cuenta también
lo de las contratas.

Quién ve qué: los técnicos solo ven y marcan QUÉ contrata hizo un trabajo (su nombre). El importe, el nº de factura, los
adjuntos y los documentos de la contrata son SOLO de administradores, y se comprueba aquí, en el núcleo (el PC, la API
de los móviles y MantPro Web lo usan): quien no lo es no puede ni leerlos ni escribirlos, y el importe y la factura que
envíe un no administrador se ignoran en silencio (como el precio de un repuesto).

Un documento caducado (o a punto de caducar) AVISA, pero NUNCA impide asignar la contrata a un trabajo.

Los errores son CÓDIGOS (ValueError), nunca texto: TEXTOS da la clave de traducción de cada uno."""

import math
import os
import re
import tempfile
import uuid
from datetime import date, datetime, timedelta

from .. import idiomas
from . import almacen as _almacen
from . import seguridad
from . import usuarios as _usuarios
from . import documentos
from .documentos import AlmacenLocal, _sha256, titulo_de_fichero

MAX_TITULO = 200
MAX_FACTURA = 100
MAX_IMPORTE = 1e9
CLAVE_DIAS_AVISO = "contratas_dias_aviso"
DIAS_AVISO_DEFECTO = 30
DIAS_AVISO_MAX = 365
COLUMNAS_TAREA = ("contrata_id", "contrata_nombre", "contrata_importe", "contrata_factura")

TEXTOS = {"solo_admin": "contrata_err_solo_admin", "tipo_no_permitido": "doc_err_tipo", "documento_vacio": "doc_err_vacio",
          "documento_demasiado_grande": "doc_err_grande", "documento_no_valido": "doc_err_no_valido",
          "no_existe": "doc_err_no_existe", "nombre_invalido": "doc_err_no_valido", "titulo_vacio": "doc_err_titulo",
          "no_guardado": "doc_err_no_guardado", "vence_no_valido": "contrata_err_vence",
          "proveedor_no_existe": "contrata_err_proveedor", "tarea_no_existe": "contrata_err_trabajo",
          "contrata_no_valida": "contrata_err_no_valida", "contrata_habitual_no_valida": "aviso_err_contrata_habitual", "contrata_solo_admin": "contrata_err_solo_admin_datos", "importe_no_valido": "contrata_err_importe",
          "dias_aviso_no_valido": "contrata_err_dias"}


def texto_error(codigo):
    return idiomas.t(TEXTOS.get(codigo, "doc_err_no_valido"))


def _almacen_del_proceso():
    """El almacén de ficheros de este proceso: el de los documentos de máquina (`documentos.configurar_almacen`)."""
    return documentos.ALMACEN


# ---------------------------------------------------------------- tablas

def _con_mant():
    return _usuarios._conn()


def inicializar():
    """Crea las tablas y las columnas de `tareas` y de `avisos_recurrentes` si faltan (idempotente)."""
    con = _almacen._conn()
    try:
        con.execute("""
            CREATE TABLE IF NOT EXISTS contrata_documentos (
                id           INTEGER PRIMARY KEY AUTOINCREMENT,
                uuid         TEXT UNIQUE,
                proveedor_id INTEGER NOT NULL,
                titulo       TEXT NOT NULL,
                fichero      TEXT NOT NULL,
                tipo         TEXT,
                tamano       INTEGER,
                sha256       TEXT,
                vence        TEXT,
                creado       TEXT
            )""")
        con.execute("CREATE INDEX IF NOT EXISTS idx_contrata_documentos_proveedor ON contrata_documentos(proveedor_id)")
        con.commit()
    finally:
        con.close()
    con = _con_mant()
    try:
        con.execute("""
            CREATE TABLE IF NOT EXISTS trabajo_adjuntos_contrata (
                id      INTEGER PRIMARY KEY AUTOINCREMENT,
                uuid    TEXT UNIQUE,
                tarea_id INTEGER NOT NULL,
                titulo  TEXT NOT NULL,
                fichero TEXT NOT NULL,
                tipo    TEXT,
                tamano  INTEGER,
                sha256  TEXT,
                creado  TEXT
            )""")
        con.execute("CREATE INDEX IF NOT EXISTS idx_trabajo_adjuntos_contrata_tarea ON trabajo_adjuntos_contrata(tarea_id)")
        columnas = {f[1] for f in con.execute("PRAGMA table_info(tareas)")}
        for columna, tipo in (("contrata_id", "INTEGER"), ("contrata_nombre", "TEXT"),
                              ("contrata_importe", "REAL"), ("contrata_factura", "TEXT")):
            if columna not in columnas:
                con.execute(f"ALTER TABLE tareas ADD COLUMN {columna} {tipo}")
        # La contrata habitual de cada aviso preventivo (opcional): sale elegida al completarlo
        columnas = {f[1] for f in con.execute("PRAGMA table_info(avisos_recurrentes)")}
        if columnas and "contrata_id" not in columnas:
            con.execute("ALTER TABLE avisos_recurrentes ADD COLUMN contrata_id INTEGER")
        con.commit()
    finally:
        con.close()


def _admin(usuario):
    # es_admin(None) miraría la sesión del PC: aquí quien lo hace se pide siempre de forma explícita
    if not usuario or not _usuarios.es_admin(usuario):
        raise ValueError("solo_admin")


def _titulo(titulo, por_defecto):
    t = (titulo if titulo is not None else por_defecto or "").strip()[:MAX_TITULO]
    if not t:
        raise ValueError("titulo_vacio")
    return t


def validar_vence(vence):
    """La fecha de vencimiento como AAAA-MM-DD, o None si va vacía. ValueError «vence_no_valido» si no es una fecha."""
    if vence is None:
        return None
    if isinstance(vence, datetime):
        vence = vence.date()
    if isinstance(vence, date):
        return vence.isoformat()
    texto = str(vence).strip()
    if not texto:
        return None
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", texto):
        raise ValueError("vence_no_valido")
    try:
        return datetime.strptime(texto, "%Y-%m-%d").date().isoformat()
    except ValueError:
        raise ValueError("vence_no_valido") from None


# ---------------------------------------------------------------- guardar un fichero (común a documentos y adjuntos)

def _guardar_fichero(ficheros, ruta_origen, nombre_original):
    """Valida [ruta_origen] (ruta o bytes, con [nombre_original] para saber el tipo) y lo guarda en [ficheros] con
    nombre nuevo. Devuelve {fichero, tipo, tamano, sha256, original}. Quien llama debe borrarlo si luego falla."""
    temporal = None
    if isinstance(ruta_origen, (bytes, bytearray)):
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
        fichero = f"doc_{uuid.uuid4().hex}{os.path.splitext(original)[1].lower()}"
        ficheros.guardar(fichero, ruta_origen)
        try:
            return {"fichero": fichero, "tipo": seguridad.tipo_documento(fichero), "tamano": os.path.getsize(ruta_origen),
                    "sha256": _sha256(ruta_origen), "original": original}
        except Exception:
            ficheros.borrar(fichero)
            raise
    finally:
        if temporal:
            try:
                os.remove(temporal)
            except OSError:
                pass


def _avisar_borrado(nombres, ficheros):
    """Apunta los ficheros borrados para avisar a la nube en la próxima pasada (mismo tipo que los documentos)."""
    documentos._avisar_borrado(nombres, ficheros)


def _borrar_ficheros(ficheros, nombres):
    """Borra los ficheros [nombres] de [ficheros] si ya no los usa nada: ni las contratas, ni los documentos de
    máquina, ni los adjuntos de trabajos, pendientes y pedidos (comparten carpeta)."""
    from . import adjuntos
    usados = en_uso() | adjuntos.en_uso()
    con = _con_mant()
    try:
        usados |= {f[0] for f in con.execute("SELECT fichero FROM maquina_documentos")}
    except Exception:      # noqa: BLE001  (sin esa tabla no hay documentos de máquina)
        pass
    finally:
        con.close()
    borrados = [n for n in set(nombres) if n not in usados and AlmacenLocal.nombre_valido(n)]
    if ficheros is not None:
        for n in borrados:
            ficheros.borrar(n)
        if borrados:
            _avisar_borrado(borrados, ficheros)


# ---------------------------------------------------------------- documentos de la contrata (solo administradores)

_CAMPOS_DOC = "id, uuid, proveedor_id, titulo, fichero, tipo, tamano, sha256, vence, creado"


def _fila_doc(f):
    return {"id": f[0], "uuid": f[1], "proveedor_id": f[2], "titulo": f[3], "fichero": f[4], "tipo": f[5],
            "tamano": f[6] or 0, "sha256": f[7] or "", "vence": f[8] or None, "creado": f[9] or ""}


def _doc_por_uuid(con, uuid_doc):
    f = con.execute(f"SELECT {_CAMPOS_DOC} FROM contrata_documentos WHERE uuid = ?", (uuid_doc,)).fetchone()
    if not f:
        raise ValueError("no_existe")
    return _fila_doc(f)


def _nombre_proveedor(con, proveedor_id):
    f = con.execute("SELECT nombre FROM proveedores WHERE id = ?", (proveedor_id,)).fetchone()
    return f[0] if f else str(proveedor_id)


def _anadir_documento_sin_registro(ficheros, usuario, proveedor_id, ruta_origen, titulo=None, vence=None,
                                   nombre_original=None):
    _admin(usuario)
    vence = validar_vence(vence)
    con = _almacen._conn()
    try:
        fila = con.execute("SELECT es_contrata FROM proveedores WHERE id = ?", (proveedor_id,)).fetchone()
        if fila is None:
            raise ValueError("proveedor_no_existe")
        if not fila[0]:                 # los documentos son de las contratas, no de los proveedores de artículos
            raise ValueError("contrata_no_valida")
        datos = _guardar_fichero(ficheros, ruta_origen, nombre_original)
        try:
            titulo = _titulo(titulo, titulo_de_fichero(datos["original"]))
            nuevo = uuid.uuid4().hex
            con.execute("INSERT INTO contrata_documentos (uuid, proveedor_id, titulo, fichero, tipo, tamano, sha256, vence, "
                        "creado) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        (nuevo, proveedor_id, titulo, datos["fichero"], datos["tipo"], datos["tamano"], datos["sha256"],
                         vence, datetime.now().strftime("%Y-%m-%d %H:%M:%S")))
            con.commit()
        except Exception:
            ficheros.borrar(datos["fichero"])
            raise
        doc = _doc_por_uuid(con, nuevo)
        doc["proveedor"] = _nombre_proveedor(con, proveedor_id)
        return doc
    finally:
        con.close()


def anadir_documento(ficheros, usuario, proveedor_id, ruta_origen, titulo=None, vence=None, nombre_original=None):
    """Añade un documento a la contrata [proveedor_id] (solo administradores). [ficheros]: el AlmacenLocal de
    `documentos_maquinas`. [ruta_origen]: ruta del fichero (o sus bytes, con [nombre_original]). [vence]: AAAA-MM-DD
    o vacío. Devuelve el documento (dict). Códigos: solo_admin, proveedor_no_existe, vence_no_valido, tipo_no_permitido,
    documento_vacio, documento_demasiado_grande, documento_no_valido, titulo_vacio."""
    doc = _anadir_documento_sin_registro(ficheros, usuario, proveedor_id, ruta_origen, titulo, vence, nombre_original)
    _usuarios.auditar("almacen", "editar", doc["proveedor"],
                      cambios=[{"campo": "Documento de contrata", "antes": "", "despues": doc["titulo"]}])
    return doc


def _editar_documento_sin_registro(usuario, uuid_doc, titulo, vence):
    _admin(usuario)
    nueva_fecha = validar_vence(vence)
    con = _almacen._conn()
    try:
        antes = _doc_por_uuid(con, uuid_doc)
        titulo = _titulo(titulo, None)
        con.execute("UPDATE contrata_documentos SET titulo = ?, vence = ? WHERE uuid = ?", (titulo, nueva_fecha, uuid_doc))
        con.commit()
        return antes, _nombre_proveedor(con, antes["proveedor_id"]), titulo, nueva_fecha
    finally:
        con.close()


def editar_documento(usuario, uuid_doc, titulo, vence):
    """Cambia el título y el vencimiento del documento [uuid_doc] (solo administradores). Códigos: solo_admin,
    no_existe, titulo_vacio, vence_no_valido."""
    antes, proveedor, titulo, nueva = _editar_documento_sin_registro(usuario, uuid_doc, titulo, vence)
    _usuarios.auditar("almacen", "editar", proveedor, cambios=_usuarios.diferencias(
        {"titulo": antes["titulo"], "vence": antes["vence"] or ""}, {"titulo": titulo, "vence": nueva or ""},
        {"titulo": "Documento de contrata", "vence": "Vencimiento del documento"}))
    return True


def _quitar_documento_sin_registro(ficheros, usuario, uuid_doc):
    _admin(usuario)
    con = _almacen._conn()
    try:
        doc = _doc_por_uuid(con, uuid_doc)
        proveedor = _nombre_proveedor(con, doc["proveedor_id"])
        con.execute("DELETE FROM contrata_documentos WHERE uuid = ?", (uuid_doc,))
        con.commit()
    finally:
        con.close()
    _borrar_ficheros(ficheros, [doc["fichero"]])
    return doc, proveedor


def quitar_documento(ficheros, usuario, uuid_doc):
    """Quita el documento [uuid_doc] (fila y fichero) (solo administradores). Códigos: solo_admin, no_existe."""
    doc, proveedor = _quitar_documento_sin_registro(ficheros, usuario, uuid_doc)
    _usuarios.auditar("almacen", "editar", proveedor,
                      cambios=[{"campo": "Documento de contrata", "antes": doc["titulo"], "despues": ""}])
    return True


def documentos_de(usuario, proveedor_id):
    """Los documentos de la contrata (solo administradores), por título."""
    _admin(usuario)
    con = _almacen._conn()
    try:
        return [_fila_doc(f) for f in con.execute(
            f"SELECT {_CAMPOS_DOC} FROM contrata_documentos WHERE proveedor_id = ? ORDER BY titulo COLLATE NOCASE, id",
            (proveedor_id,))]
    finally:
        con.close()


# ---------------------------------------------------------------- adjuntos de un trabajo (solo administradores)

_CAMPOS_ADJ = "id, uuid, tarea_id, titulo, fichero, tipo, tamano, sha256, creado"


def _fila_adj(f):
    return {"id": f[0], "uuid": f[1], "tarea_id": f[2], "titulo": f[3], "fichero": f[4], "tipo": f[5],
            "tamano": f[6] or 0, "sha256": f[7] or "", "creado": f[8] or ""}


def _conectar(db):
    """[db]: un objeto con conectar() (GestorBaseDatos) o la ruta de mantenimiento.db."""
    if isinstance(db, (str, os.PathLike)):
        from .conexion_bd import conectar
        return conectar(db, timeout=20)
    return db.conectar()


def _adj_por_uuid(con, uuid_adj):
    f = con.execute(f"SELECT {_CAMPOS_ADJ} FROM trabajo_adjuntos_contrata WHERE uuid = ?", (uuid_adj,)).fetchone()
    if not f:
        raise ValueError("no_existe")
    return _fila_adj(f)


def _titulo_trabajo(con, tarea_id):
    f = con.execute("SELECT descripcion FROM tareas WHERE id = ?", (tarea_id,)).fetchone()
    if f is None:
        raise ValueError("tarea_no_existe")
    return (f[0] or "").split("\n")[0][:120]


def _anadir_adjunto_sin_registro(db, ficheros, usuario, tarea_id, ruta_origen, titulo=None, nombre_original=None):
    _admin(usuario)
    con = _conectar(db)
    try:
        objeto = _titulo_trabajo(con, tarea_id)
        datos = _guardar_fichero(ficheros, ruta_origen, nombre_original)
        try:
            titulo = _titulo(titulo, titulo_de_fichero(datos["original"]))
            nuevo = uuid.uuid4().hex
            con.execute("INSERT INTO trabajo_adjuntos_contrata (uuid, tarea_id, titulo, fichero, tipo, tamano, sha256, "
                        "creado) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                        (nuevo, tarea_id, titulo, datos["fichero"], datos["tipo"], datos["tamano"], datos["sha256"],
                         datetime.now().strftime("%Y-%m-%d %H:%M:%S")))
            con.commit()
        except Exception:
            ficheros.borrar(datos["fichero"])
            raise
        adj = _adj_por_uuid(con, nuevo)
        adj["trabajo"] = objeto
        return adj
    finally:
        con.close()


def anadir_adjunto(db, ficheros, usuario, tarea_id, ruta_origen, titulo=None, nombre_original=None):
    """Añade un adjunto (albarán, factura escaneada…) al trabajo [tarea_id] (solo administradores). Mismos formatos
    y códigos que `anadir_documento`, más tarea_no_existe."""
    adj = _anadir_adjunto_sin_registro(db, ficheros, usuario, tarea_id, ruta_origen, titulo, nombre_original)
    _usuarios.auditar("trabajos", "editar", adj["trabajo"], objeto_id=tarea_id,
                      cambios=[{"campo": "Adjunto de contrata", "antes": "", "despues": adj["titulo"]}])
    return adj


def _quitar_adjunto_sin_registro(db, ficheros, usuario, uuid_adj):
    _admin(usuario)
    con = _conectar(db)
    try:
        adj = _adj_por_uuid(con, uuid_adj)
        try:
            objeto = _titulo_trabajo(con, adj["tarea_id"])
        except ValueError:
            objeto = str(adj["tarea_id"])
        con.execute("DELETE FROM trabajo_adjuntos_contrata WHERE uuid = ?", (uuid_adj,))
        con.commit()
    finally:
        con.close()
    _borrar_ficheros(ficheros, [adj["fichero"]])
    return adj, objeto


def quitar_adjunto(db, ficheros, usuario, uuid_adj):
    """Quita el adjunto [uuid_adj] (fila y fichero) (solo administradores). Códigos: solo_admin, no_existe."""
    adj, objeto = _quitar_adjunto_sin_registro(db, ficheros, usuario, uuid_adj)
    _usuarios.auditar("trabajos", "editar", objeto, objeto_id=adj["tarea_id"],
                      cambios=[{"campo": "Adjunto de contrata", "antes": adj["titulo"], "despues": ""}])
    return True


def adjuntos_de(db, usuario, tarea_id):
    """Los adjuntos de contrata del trabajo (solo administradores), por título."""
    _admin(usuario)
    con = _conectar(db)
    try:
        return [_fila_adj(f) for f in con.execute(
            f"SELECT {_CAMPOS_ADJ} FROM trabajo_adjuntos_contrata WHERE tarea_id = ? ORDER BY titulo COLLATE NOCASE, id",
            (tarea_id,))]
    finally:
        con.close()


def borrar_de_trabajos(tarea_ids, ficheros=None, conservar_ficheros=False):
    """Quita los adjuntos (filas y ficheros) de los trabajos [tarea_ids]: se llama al borrar trabajos. No comprueba
    el usuario (quien borra el trabajo ya lo ha hecho). Sin [ficheros] usa el del proceso. Devuelve cuántos.
    Con [conservar_ficheros] (el trabajo va a la papelera) solo se quitan las filas: los ficheros se quedan."""
    ids = list(tarea_ids)
    if not ids:
        return 0
    marcas = ",".join("?" * len(ids))
    con = _con_mant()
    try:
        nombres = [f[0] for f in con.execute(f"SELECT fichero FROM trabajo_adjuntos_contrata WHERE tarea_id IN ({marcas})", ids)]
        con.execute(f"DELETE FROM trabajo_adjuntos_contrata WHERE tarea_id IN ({marcas})", ids)
        con.commit()
    finally:
        con.close()
    if not conservar_ficheros:
        _borrar_ficheros(ficheros or _almacen_del_proceso(), nombres)
    return len(nombres)


def al_borrar_proveedor(proveedor_id, ficheros=None):
    """Lo que hay que limpiar al borrar un proveedor (lo llama proveedores.borrar_proveedor): sus documentos (filas
    y ficheros), la referencia `contrata_id` de los trabajos, que quedan con `contrata_nombre` (el historial no
    pierde el nombre), y la de los avisos que la tenían como contrata habitual, que se quedan sin ella. Sin [ficheros] usa el del proceso; si no hay ninguno solo se borran las filas."""
    con = _almacen._conn()
    try:
        nombres = [f[0] for f in con.execute("SELECT fichero FROM contrata_documentos WHERE proveedor_id = ?", (proveedor_id,))]
        con.execute("DELETE FROM contrata_documentos WHERE proveedor_id = ?", (proveedor_id,))
        con.commit()
    finally:
        con.close()
    con = _con_mant()
    try:
        con.execute("UPDATE tareas SET contrata_id = NULL WHERE contrata_id = ?", (proveedor_id,))
        if "contrata_id" in {f[1] for f in con.execute("PRAGMA table_info(avisos_recurrentes)")}:
            con.execute("UPDATE avisos_recurrentes SET contrata_id = NULL WHERE contrata_id = ?", (proveedor_id,))
        con.commit()
    finally:
        con.close()
    _borrar_ficheros(ficheros or _almacen_del_proceso(), nombres)


def en_uso():
    """Nombres de fichero que usa algún documento de una contrata que existe o algún adjunto de un trabajo que existe
    (como `ficheros_vivos_en`, pero sobre las bases de este proceso)."""
    usados = set()
    con = _almacen._conn()
    try:
        usados |= {f[0] for f in con.execute(
            "SELECT d.fichero FROM contrata_documentos d JOIN proveedores p ON p.id = d.proveedor_id")}
    finally:
        con.close()
    con = _con_mant()
    try:
        usados |= {f[0] for f in con.execute(
            "SELECT a.fichero FROM trabajo_adjuntos_contrata a JOIN tareas t ON t.id = a.tarea_id")}
        from . import papelera
        usados |= papelera.adjuntos_en_uso(con)         # los de trabajos que están en la papelera
    finally:
        con.close()
    return usados


def ficheros_vivos_en(carpeta):
    """Nombres de fichero de los documentos de contratas (de proveedores que existen) y de los adjuntos de trabajos
    (de trabajos que existen) de las bases de datos de la carpeta de datos [carpeta] (mantenimiento.db y almacen.db).
    Es lo que se suma a los documentos de máquina para saber qué ficheros de la carpeta de documentos están vivos
    (sincronización, limpieza y restauración de copias). Lanza una excepción si no se puede leer alguna base: quien
    lo use debe tratarlo como «no sé» y no borrar nada, nunca como un conjunto parcial. No crea ninguna base: si
    falta una, lanza FileNotFoundError."""
    from .conexion_bd import conectar
    for base in ("almacen.db", "mantenimiento.db"):
        if not os.path.isfile(os.path.join(carpeta, base)):
            raise FileNotFoundError(base)
    vivos = set()
    con = conectar(os.path.join(carpeta, "almacen.db"), timeout=10)
    try:
        vivos |= {f[0] for f in con.execute(
            "SELECT d.fichero FROM contrata_documentos d JOIN proveedores p ON p.id = d.proveedor_id")}
    finally:
        con.close()
    con = conectar(os.path.join(carpeta, "mantenimiento.db"), timeout=10)
    try:
        vivos |= {f[0] for f in con.execute(
            "SELECT a.fichero FROM trabajo_adjuntos_contrata a JOIN tareas t ON t.id = a.tarea_id")}
        from . import papelera
        vivos |= papelera.adjuntos_en_uso(con)          # los de trabajos que están en la papelera
    finally:
        con.close()
    return vivos


# ---------------------------------------------------------------- vencimientos

COLOR_CADUCADO, COLOR_POR_VENCER = "#c0392b", "#e67e22"      # rojo y naranja (PC; la web usa sus clases CSS)
# Estado de un documento: (clave de texto, texto en español por defecto). Lo traduce cada frontal en su idioma.
_ESTADOS = {"contrata_estado_ayer": "Caducó ayer", "contrata_estado_caducado_n": "Caducado hace {n} días",
            "contrata_estado_hoy": "Vence hoy", "contrata_estado_vigente": "Vigente",
            "contrata_estado_manana": "Vence mañana", "contrata_estado_vence_n": "Vence en {n} días"}


def dias_hasta(vence_iso, hoy=None):
    """Días de [hoy] a la fecha AAAA-MM-DD (negativo = pasada); None si no hay fecha o no vale."""
    if not vence_iso:
        return None
    try:
        return (date.fromisoformat(vence_iso) - (hoy or date.today())).days
    except (TypeError, ValueError):
        return None


def estado_vencimiento(dias, aviso=None):
    """(clave de texto, valores, texto por defecto) del estado de un documento según los días que le faltan (negativo =
    ya caducado): «Caducado hace 3 días», «Vence en 12 días», «Vigente»… [aviso]: días de aviso (None = el ajuste)."""
    if dias < 0:
        clave, valores = ("contrata_estado_ayer", {}) if dias == -1 else ("contrata_estado_caducado_n", {"n": -dias})
    elif dias == 0:
        clave, valores = "contrata_estado_hoy", {}
    elif dias > (dias_aviso() if aviso is None else aviso):
        clave, valores = "contrata_estado_vigente", {}
    else:
        clave, valores = ("contrata_estado_manana", {}) if dias == 1 else ("contrata_estado_vence_n", {"n": dias})
    return clave, valores, _ESTADOS[clave]


def nivel_vencimiento(dias, aviso=None):
    """«caducado» si ya ha caducado, «por_vencer» si vence dentro de los días de aviso, None si está vigente."""
    if dias < 0:
        return "caducado"
    return "por_vencer" if dias <= (dias_aviso() if aviso is None else aviso) else None


def color_vencimiento(dias, aviso=None):
    """Rojo si ha caducado, naranja si vence dentro de los días de aviso, None si está vigente."""
    return {"caducado": COLOR_CADUCADO, "por_vencer": COLOR_POR_VENCER}.get(nivel_vencimiento(dias, aviso))


def dias_aviso():
    """Con cuántos días de antelación avisa un documento que vence (ajuste; por defecto 30)."""
    con = _con_mant()
    try:
        fila = con.execute("SELECT valor FROM config WHERE clave = ?", (CLAVE_DIAS_AVISO,)).fetchone()
    except Exception:      # noqa: BLE001  (sin tabla config todavía)
        fila = None
    finally:
        con.close()
    try:
        n = int(str(fila[0]).strip()) if fila else DIAS_AVISO_DEFECTO
    except (TypeError, ValueError):
        return DIAS_AVISO_DEFECTO
    return n if 1 <= n <= DIAS_AVISO_MAX else DIAS_AVISO_DEFECTO


def fijar_dias_aviso(usuario, n):
    """Fija los días de aviso (1 a 365) (solo administradores). Códigos: solo_admin, dias_aviso_no_valido."""
    _admin(usuario)
    if isinstance(n, bool):
        raise ValueError("dias_aviso_no_valido")
    try:
        dias = int(str(n).strip())
    except (TypeError, ValueError):
        raise ValueError("dias_aviso_no_valido") from None
    if not 1 <= dias <= DIAS_AVISO_MAX:
        raise ValueError("dias_aviso_no_valido")
    anterior = dias_aviso()
    con = _con_mant()
    try:
        con.execute("CREATE TABLE IF NOT EXISTS config (clave TEXT PRIMARY KEY, valor TEXT)")
        con.execute("INSERT OR REPLACE INTO config (clave, valor) VALUES (?, ?)", (CLAVE_DIAS_AVISO, str(dias)))
        con.commit()
    finally:
        con.close()
    if anterior != dias:
        _usuarios.auditar("configuracion", "configurar", "Aviso de vencimiento de documentos de contratas",
                          cambios=[{"campo": "Días de aviso", "antes": str(anterior), "despues": str(dias)}])
    return dias


def vencimientos(hoy=None, dias=None):
    """SOLO ADMIN (la API debe filtrar: no se ofrece a un técnico). Los documentos de contratas que ya han vencido o vencen dentro de [dias] (por defecto `dias_aviso()`) desde
    [hoy], por fecha: [{proveedor_id, contrata, uuid, titulo, vence, dias_restantes}] (`dias_restantes` negativo =
    caducado). Solo de proveedores marcados como contrata. Dato interno: quien lo ofrezca a un usuario debe comprobar
    antes que es administrador."""
    hoy = hoy or date.today()
    dias = dias_aviso() if dias is None else dias
    limite = (hoy + timedelta(days=dias)).isoformat()
    con = _almacen._conn()
    try:
        filas = con.execute(
            "SELECT d.proveedor_id, p.nombre, d.uuid, d.titulo, d.vence FROM contrata_documentos d "
            "JOIN proveedores p ON p.id = d.proveedor_id "
            "WHERE p.es_contrata = 1 AND d.vence IS NOT NULL AND d.vence != '' AND d.vence <= ? "
            "ORDER BY d.vence, p.nombre COLLATE NOCASE, d.id", (limite,)).fetchall()
    finally:
        con.close()
    resultado = []
    for proveedor_id, nombre, uuid_doc, titulo, vence in filas:
        try:
            restantes = (datetime.strptime(vence, "%Y-%m-%d").date() - hoy).days
        except ValueError:
            continue
        resultado.append({"proveedor_id": proveedor_id, "contrata": nombre, "uuid": uuid_doc, "titulo": titulo,
                          "vence": vence, "dias_restantes": restantes})
    return resultado


def estado_documentos(hoy=None):
    """{proveedor_id: (caducada, por_vencer)} de las contratas con algún documento caducado o a punto de caducar."""
    estado = {}
    for v in vencimientos(hoy):
        caducada, por_vencer = estado.get(v["proveedor_id"], (False, False))
        if v["dias_restantes"] < 0:
            caducada = True
        else:
            por_vencer = True
        estado[v["proveedor_id"]] = (caducada, por_vencer)
    return estado


def caducada(proveedor_id, hoy=None):
    """SOLO ADMIN (la API debe filtrar; a un técnico se le da `proveedores.contratas_para_elegir`). True si la contrata
    tiene algún documento ya vencido. Solo informa: nunca impide asignarla a un trabajo."""
    return estado_documentos(hoy).get(proveedor_id, (False, False))[0]


# ---------------------------------------------------------------- la contrata de un trabajo

def de_tarea(tarea_id, con=None):
    """{contrata_id, contrata_nombre, contrata_importe, contrata_factura} guardados en el trabajo (todo None si no
    hay trabajo o no tiene contrata)."""
    propia = con is None
    if propia:
        con = _con_mant()
    try:
        f = con.execute("SELECT contrata_id, contrata_nombre, contrata_importe, contrata_factura FROM tareas WHERE id = ?",
                        (tarea_id,)).fetchone()
    finally:
        if propia:
            con.close()
    return dict(zip(COLUMNAS_TAREA, f)) if f else dict.fromkeys(COLUMNAS_TAREA)


def de_tareas(tarea_ids):
    """{tarea_id: {contrata_id, contrata_nombre, contrata_importe, contrata_factura}} de los trabajos que tienen
    contrata. Incluye importe y factura: quien lo enseñe debe quitarlos a quien no es administrador."""
    ids = list(tarea_ids)
    resultado = {}
    if not ids:
        return resultado
    con = _con_mant()
    try:
        for i in range(0, len(ids), 500):
            lote = ids[i:i + 500]
            for f in con.execute(
                    "SELECT id, contrata_id, contrata_nombre, contrata_importe, contrata_factura FROM tareas "
                    f"WHERE (contrata_id IS NOT NULL OR contrata_nombre IS NOT NULL) AND id IN ({','.join('?' * len(lote))})",
                    lote):
                resultado[f[0]] = dict(zip(COLUMNAS_TAREA, f[1:]))
    finally:
        con.close()
    return resultado


def _importe(valor):
    """El importe como float >= 0 sin IVA (None = sin importe). ValueError «importe_no_valido» si no vale."""
    if valor is None or (isinstance(valor, str) and not valor.strip()):
        return None
    if isinstance(valor, bool):
        raise ValueError("importe_no_valido")
    try:
        n = float(valor.strip().replace(",", ".")) if isinstance(valor, str) else float(valor)
    except (TypeError, ValueError):
        raise ValueError("importe_no_valido") from None
    if not math.isfinite(n) or not 0 <= n <= MAX_IMPORTE:
        raise ValueError("importe_no_valido")
    return round(n, 2)


def _factura(valor):
    t = str(valor if valor is not None else "").strip()[:MAX_FACTURA]
    return t or None


def tiene_datos(tarea_id):
    """True si el trabajo tiene importe o factura de contrata, o adjuntos de contrata (lo que solo un administrador
    puede deshacer, borrar o dejar sin contrata)."""
    if not tarea_id:
        return False
    con = _con_mant()
    try:
        f = con.execute("SELECT contrata_importe, contrata_factura FROM tareas WHERE id = ?", (tarea_id,)).fetchone()
        if f and (f[0] is not None or (f[1] or "").strip()):
            return True
        return con.execute("SELECT 1 FROM trabajo_adjuntos_contrata WHERE tarea_id = ? LIMIT 1", (tarea_id,)).fetchone() is not None
    finally:
        con.close()


def exigir_admin_si_tiene_datos(usuario, tarea_id):
    """ValueError «contrata_solo_admin» si [usuario] no es administrador y el trabajo tiene datos de contrata."""
    if not _usuarios.es_admin(usuario) and tiene_datos(tarea_id):
        raise ValueError("contrata_solo_admin")


def preparar(usuario, actual, contrata_id, importe, factura, mantener, tarea_id=None, estricto=True):
    """Resuelve la contrata de un trabajo ANTES de guardar nada (para fallar sin dejar cambios a medias).
    [actual]: lo que ya tiene el trabajo (`de_tarea`; {} si es nuevo). [mantener]: el centinela de quien llama
    («dejar como estaba»). Devuelve el dict con las cuatro columnas nuevas, o None si no hay nada que cambiar.
    Reglas: la contrata debe existir y estar marcada como contrata (aunque tenga documentos caducados: eso NUNCA
    bloquea); al fijarla se copia su nombre; quitarla (None) borra también importe y factura; el importe (>= 0, sin
    IVA) y la factura solo los cambia un administrador: de un no administrador se ignoran en silencio.
    Al CAMBIAR a otra contrata distinta, el importe y la factura se ponen a None salvo que un administrador los envíe
    en la misma llamada. Quitar la contrata (None) de un trabajo con importe, factura o adjuntos ([tarea_id]) solo
    lo hace un administrador: a otro usuario se le rechaza con «contrata_solo_admin» (con [estricto]=False, la cola
    de un móvil, se ignora y la contrata se queda como estaba).
    ValueError: contrata_no_valida, importe_no_valido, contrata_solo_admin."""
    actual = dict(dict.fromkeys(COLUMNAS_TAREA), **(actual or {}))
    admin = _usuarios.es_admin(usuario)
    if contrata_id is mantener:
        # Se conserva TAL CUAL lo que tenía (aunque su proveedor ya no exista: el historial no cambia); solo el
        # importe y la factura de un administrador pueden cambiar. Sin contrata no hay nada que hacer.
        if actual["contrata_id"] is None and not actual["contrata_nombre"]:
            return None
        resultado = {k: actual[k] for k in COLUMNAS_TAREA}
        if admin:
            if importe is not mantener:
                resultado["contrata_importe"] = _importe(importe)
            if factura is not mantener:
                resultado["contrata_factura"] = _factura(factura)
    elif contrata_id is None:
        if not admin and (actual["contrata_id"] is not None or actual["contrata_nombre"]) and (
                actual["contrata_importe"] is not None or actual["contrata_factura"] or tiene_datos(tarea_id)):
            if estricto:
                raise ValueError("contrata_solo_admin")
            return None
        resultado = dict.fromkeys(COLUMNAS_TAREA)  # quitarla borra también importe y factura
    else:
        if isinstance(contrata_id, bool):
            raise ValueError("contrata_no_valida")
        try:
            nuevo_id = int(contrata_id)
        except (TypeError, ValueError):
            raise ValueError("contrata_no_valida") from None
        if (not admin and nuevo_id != actual["contrata_id"] and (actual["contrata_id"] is not None or actual["contrata_nombre"])
                and (actual["contrata_importe"] is not None or actual["contrata_factura"] or tiene_datos(tarea_id))):
            if estricto:                           # un técnico no destruye el importe y la factura de otra contrata
                raise ValueError("contrata_solo_admin")
            return None
        if nuevo_id == actual["contrata_id"] and actual["contrata_nombre"]:
            nombre = actual["contrata_nombre"]       # la misma de siempre: no se consulta (puede estar ya borrada)
        else:
            con = _almacen._conn()
            try:
                f = con.execute("SELECT nombre, es_contrata FROM proveedores WHERE id = ?", (nuevo_id,)).fetchone()
            finally:
                con.close()
            if f is None or not f[1]:
                raise ValueError("contrata_no_valida")
            nombre = f[0]
        if nuevo_id == actual["contrata_id"]:
            importe_nuevo, factura_nueva = actual["contrata_importe"], actual["contrata_factura"]
        else:
            importe_nuevo = factura_nueva = None       # otra contrata: lo de la anterior no vale
        if admin:
            if importe is not mantener:
                importe_nuevo = _importe(importe)
            if factura is not mantener:
                factura_nueva = _factura(factura)
        resultado = {"contrata_id": nuevo_id, "contrata_nombre": nombre, "contrata_importe": importe_nuevo,
                     "contrata_factura": factura_nueva}
    return None if resultado == {k: actual[k] for k in COLUMNAS_TAREA} else resultado


def aplicar(tarea_id, valores, registrar=True, con=None):
    """Guarda en el trabajo lo que devolvió `preparar` (None = nada). Con [registrar], apunta el cambio en el registro
    de cambios (al crear el trabajo no se apunta: ya se ve en el propio trabajo). Si quitar o cambiar la contrata implica
    borrar los adjuntos, `borrar_de_trabajos` abre OTRA conexión: con una [con] ajena abierta y con escrituras sin
    confirmar daría «database is locked», así que quien pase [con] debe haber confirmado antes (hoy nadie la pasa)."""
    if valores is None:
        return
    propia = con is None
    if propia:
        con = _con_mant()
    try:
        antes = de_tarea(tarea_id, con)
        desc = con.execute("SELECT descripcion FROM tareas WHERE id = ?", (tarea_id,)).fetchone()
        con.execute("UPDATE tareas SET contrata_id=?, contrata_nombre=?, contrata_importe=?, contrata_factura=? WHERE id=?",
                    (valores["contrata_id"], valores["contrata_nombre"], valores["contrata_importe"],
                     valores["contrata_factura"], tarea_id))
        if propia:
            con.commit()
    finally:
        if propia:
            con.close()
    # Quitar la contrata o cambiarla a OTRA borra también los adjuntos del trabajo (filas y ficheros), igual que el importe
    # y la factura: eran de la contrata anterior. Va en el núcleo para que valga también para la API, el móvil y la web.
    quitados = []
    if (antes["contrata_id"] is not None or antes["contrata_nombre"]) and (
            (antes["contrata_id"], antes["contrata_nombre"]) != (valores["contrata_id"], valores["contrata_nombre"])):
        con2 = _con_mant()
        try:
            quitados = [f[0] for f in con2.execute("SELECT titulo FROM trabajo_adjuntos_contrata WHERE tarea_id = ? ORDER BY id",
                                                   (tarea_id,))]
        finally:
            con2.close()
        borrar_de_trabajos([tarea_id])
    if registrar and desc is not None:
        etiquetas = {"contrata_nombre": "Contrata", "contrata_importe": "Importe de la contrata (sin IVA)",
                     "contrata_factura": "Factura de la contrata"}
        cambios = _usuarios.diferencias(antes, valores, etiquetas)
        cambios += [{"campo": "Adjunto de contrata", "antes": titulo, "despues": ""} for titulo in quitados]
        _usuarios.auditar("trabajos", "editar", (desc[0] or "").split("\n")[0], objeto_id=tarea_id, cambios=cambios)


def trabajos_de(usuario, proveedor_id):
    """Los trabajos hechos por la contrata [proveedor_id] (solo administradores), del más reciente al más antiguo:
    [{id, fecha, titulo, maquina_id, importe}] (`importe` sin IVA, None si no lo tiene). Códigos: solo_admin."""
    _admin(usuario)
    con = _con_mant()
    try:
        filas = con.execute("SELECT id, fecha, descripcion, maquina_id, contrata_importe FROM tareas WHERE contrata_id = ? "
                            "ORDER BY fecha DESC, id DESC", (proveedor_id,)).fetchall()
    finally:
        con.close()
    resultado = []
    for tid, fecha, desc, maquina_id, importe in filas:
        titulo = re.sub(r"\[[A-Z_]+:.*?\]", "", (desc or "").split("\n")[0]).strip()
        resultado.append({"id": tid, "fecha": fecha or "", "titulo": titulo, "maquina_id": maquina_id,
                          "importe": None if importe is None else float(importe)})
    return resultado


def quitar_datos_de_contrata(fila):
    """Una copia de [fila] (dict de un trabajo) sin el importe ni la factura de la contrata: lo que se da a quien no
    es administrador (siguen el nombre y el id de la contrata)."""
    return {k: v for k, v in dict(fila).items() if k not in ("contrata_importe", "contrata_factura")}


def importes_de(tarea_ids):
    """{tarea_id: importe de contrata} de los trabajos que tienen importe. Dato de coste (el que lo muestre decide
    quién lo ve: las pantallas de costes son de administradores)."""
    ids = list(tarea_ids)
    resultado = {}
    if not ids:
        return resultado
    con = _con_mant()
    try:
        for i in range(0, len(ids), 500):
            lote = ids[i:i + 500]
            for tid, imp in con.execute(
                    f"SELECT id, contrata_importe FROM tareas WHERE contrata_importe IS NOT NULL AND id IN ({','.join('?' * len(lote))})",
                    lote):
                resultado[tid] = float(imp)
    finally:
        con.close()
    return resultado
