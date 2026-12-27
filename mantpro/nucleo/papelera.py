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

"""Papelera de reciclaje (sin Qt): lo que se borra de trabajos, pendientes y avisos se guarda aquí unos días y se puede
recuperar. Lo usan el PC, la API de los móviles y (en una fase posterior) MantPro Web.

Tabla `papelera` (mantenimiento.db, sincronizada): una fila por cosa borrada, con `datos` = JSON de la instantánea.

Formato de `datos` (versión 1), SIN ids locales (cambian de un PC a otro; la sincronización usa uuid):
  {"version": 1, "tipo": "trabajo"|"pendiente"|"aviso", "uuid_original": "<uuid que tenía (solo informativo)>",
   "fila": {...columnas de la fila, sin `id` ni `uuid`...}, ...hijos...}
Cada columna de referencia de `fila` y de los hijos (las de `refs` de sincronizacion.TABLAS para esa tabla) se guarda
con el UUID de la fila a la que apuntaba (o null), con el mismo nombre de columna: p. ej. "maquina_id": "9f3c…".
Al restaurar se traduce al id local de ESE uuid; si ya no existe en este PC la columna queda a NULL (la sede, que
es la principal). Los uuid solo existen si la sincronización con la nube está preparada (sincronizacion.preparar_base);
si no, la referencia se guarda como «id:N» (el id local, estable porque entonces solo hay un PC) y solo se resuelve
mientras la tabla siga sin uuid: con la sincronización ya activa se ignora (NULL), porque ese id no vale en otro PC. El hijo no repite la columna que lo une con su padre (`tarea_id`, `aviso_id`, `pendiente_id`).
Hijos por tipo:
  trabajo   -> "checklist_resultados", "materiales" (trabajo_materiales, almacen.db), "adjuntos" (trabajo_adjuntos_contrata),
               "adjuntos_trabajo" (trabajo_adjuntos), "lecturas" [{"uuid", "aviso_uuid"}] (lecturas de contador que apuntaban a él) y "aviso"
               {"aviso_uuid", "ultima_completada_anterior"} si al borrarlo dejó un aviso sin completar.
  pendiente -> "borrador" (checklist_borradores, si había) y "adjuntos_trabajo" (trabajo_adjuntos).
  aviso     -> "borrador", "tareas" [uuid] y "lecturas" [uuid] que apuntaban a él (borrar_aviso les quita el aviso).
"incompleto": true si, para no pasar de ~60 KB (la nube rechaza registros de más de 64 KB), se han quitado hijos.

Mientras algo está en la papelera NINGÚN fichero suyo (fotos, firma, adjuntos) se borra del disco ni cuenta
como huérfano: `fotos_en_uso`, `adjuntos_en_uso` y `textos_en_uso` lo dicen a las limpiezas (fotos.en_uso,
contratas.en_uso, sincro_fotos…). Al restaurar se reinserta con id local y uuid NUEVOS (la nube guarda la baja del
borrado: con uuid nuevo es un alta más).

Quién puede qué: el administrador, todo. Un técnico solo ve y restaura lo que borró él (y que hoy vería por sede); un
trabajo con datos de contrata o un aviso solo los restaura un administrador. Eliminar, vaciar y cambiar los días solo
el administrador. Almacén y operario no tienen papelera. Los errores son CÓDIGOS (ValueError); TEXTOS da su clave."""

import json
import re
import uuid as _uuid
from datetime import datetime, timedelta

from .. import idiomas
from . import almacen as _almacen
from . import sedes
from . import sincronizacion
from . import usuarios as _usuarios
from .conexion_bd import sqlite3 as _sqlite3

CLAVE_DIAS = "papelera_dias"
DIAS_DEFECTO = 30
DIAS_MAX = 365
MAX_BYTES = 56 * 1024                  # la nube rechaza registros de más de 64 KB (MAX_REGISTRO): se mide como ella, con margen
# Espacio de nombres propio de MantPro para los uuid de lo restaurado (uuid5): dos PCs que restauren la misma entrada
# obtienen los mismos uuid y la sincronización los junta en vez de duplicarlos
ESPACIO_UUID = _uuid.UUID("3f6c1e5a-8b7d-4c2e-9a41-5d0e7b9a2c11")
TIPOS = ("trabajo", "pendiente", "aviso")
CATEGORIA = {"trabajo": "trabajos", "pendiente": "pendientes", "aviso": "avisos"}
FORMATO_FECHA = "%Y-%m-%d %H:%M:%S"
VERSION = 1
PREFIJO_PREVENTIVO = "Mantenimiento Preventivo: "

TEXTOS = {"solo_admin": "papelera_err_solo_admin", "sin_permiso": "papelera_err_sin_permiso",
          "papelera_dias_no_valido": "papelera_err_dias", "no_encontrado": "papelera_err_no_existe"}


def texto_error(codigo):
    return idiomas.t(TEXTOS.get(codigo, "papelera_err_no_existe"))


# ---------------------------------------------------------------- tabla y conexiones

def _con_mant():
    return _usuarios._conn()


def inicializar():
    """Crea la tabla `papelera` si falta (idempotente)."""
    con = _con_mant()
    try:
        con.execute("""
            CREATE TABLE IF NOT EXISTS papelera (
                id                  INTEGER PRIMARY KEY AUTOINCREMENT,
                tipo                TEXT NOT NULL,
                titulo              TEXT,
                fecha_borrado       TEXT NOT NULL,
                borrado_por         INTEGER,
                borrado_por_nombre  TEXT,
                sede_id             INTEGER,
                datos               TEXT NOT NULL
            )""")
        con.execute("CREATE INDEX IF NOT EXISTS idx_papelera_fecha ON papelera(fecha_borrado)")
        con.commit()
    finally:
        con.close()


class _Conexiones:
    """Una conexión por base (mant, alma), abiertas cuando se piden y cerradas al salir."""

    def __init__(self):
        self._abiertas = {}
        self.cache = {}

    def __getitem__(self, base):
        if base not in self._abiertas:
            self._abiertas[base] = _con_mant() if base == "mant" else _almacen._conn()
        return self._abiertas[base]

    def get(self, base):
        return self._abiertas.get(base)

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.cerrar()

    def cerrar(self):
        for con in self._abiertas.values():
            try:
                con.close()
            except Exception:      # noqa: BLE001
                pass
        self._abiertas = {}


def _columnas(con, tabla):
    return {f[1] for f in con.execute(f"PRAGMA table_info({sincronizacion._nombre(tabla)})")}


# ---------------------------------------------------------------- fila <-> dict con uuid

def _tiene_uuid(cons, base, tabla):
    cache = cons.cache
    if (base, tabla) not in cache:
        cache[(base, tabla)] = "uuid" in _columnas(cons[base], tabla)
    return cache[(base, tabla)]


def _clave(cons, base, tabla, id_):
    """La clave estable de la fila [id_] de [base].[tabla]: su uuid (o «id:N» si la tabla aún no tiene uuid);
    None si no hay id o la fila no existe."""
    if id_ is None:
        return None
    t = sincronizacion._nombre(tabla)
    if _tiene_uuid(cons, base, tabla):
        f = cons[base].execute(f"SELECT uuid FROM {t} WHERE id = ?", (id_,)).fetchone()
        return f[0] if f else None
    return f"id:{id_}" if cons[base].execute(f"SELECT 1 FROM {t} WHERE id = ?", (id_,)).fetchone() else None


def _local(cons, base, tabla, clave):
    """El id local de la fila con esa clave (ver `_clave`); None si no hay clave o ya no existe en este PC."""
    if not clave:
        return None
    t = sincronizacion._nombre(tabla)
    if str(clave).startswith("id:"):
        if _tiene_uuid(cons, base, tabla):
            return None
        try:
            id_ = int(str(clave)[3:])
        except ValueError:
            return None
        return id_ if cons[base].execute(f"SELECT 1 FROM {t} WHERE id = ?", (id_,)).fetchone() else None
    if not _tiene_uuid(cons, base, tabla):
        return None
    f = cons[base].execute(f"SELECT id FROM {t} WHERE uuid = ?", (clave,)).fetchone()
    return f[0] if f else None


def _uuid_de(cons, destino, valor):
    """Clave (uuid) de la fila [valor] (id local) de [destino] «base.tabla»; None si no hay valor o no existe."""
    if valor is None:
        return None
    base, tabla = destino.split(".", 1)
    return _clave(cons, base, tabla, valor)


def _id_de(cons, destino, uuid_):
    """Id local de la fila con esa clave en [destino]; None si no hay clave o ya no existe en este PC."""
    base, tabla = destino.split(".", 1)
    return _local(cons, base, tabla, uuid_)


def _a_dict(cons, base, tabla, fila, omitir=()):
    """Una fila de [base].[tabla] como dict listo para guardar: sin `id` ni `uuid` (ni las columnas derivadas y las
    de [omitir]) y con las referencias traducidas a uuid."""
    espec = sincronizacion.TABLAS[base][tabla]
    quitar = {"id", "uuid"} | set(espec.get("derivadas", ())) | set(omitir)
    refs = espec.get("refs", {})
    datos = {}
    for col in fila.keys():
        if col in quitar:
            continue
        datos[col] = _uuid_de(cons, refs[col], fila[col]) if col in refs else fila[col]
    return datos


def _uuid_restaurado(uuid_papelera, tabla, indice):
    """uuid determinista de lo que se restaura de la entrada [uuid_papelera] (None = sin uuid: uno aleatorio al insertar).
    Distinto siempre del uuid original."""
    if not uuid_papelera:
        return None
    return _uuid.uuid5(ESPACIO_UUID, f"{uuid_papelera}|{tabla}|{indice}").hex


def _insertar(cons, base, tabla, datos, fijos=None, uuid_fijo=None, creados=None):
    """Inserta [datos] (formato de `_a_dict`) en [base].[tabla] con id nuevo; las referencias que ya no existen quedan a
    NULL. [fijos]: columnas ya resueltas (la del padre). [uuid_fijo]: el uuid (ver `_uuid_restaurado`); si ya hay una
    fila con él (un reintento, u otro PC que ya restauró), no se duplica: se reutiliza y se le ponen los [fijos].
    [creados]: lista a la que se apunta (base, tabla, id) de lo insertado de verdad. Devuelve el id. No hace commit."""
    espec = sincronizacion.TABLAS[base][tabla]
    refs = espec.get("refs", {})
    con = cons[base]
    reales = _columnas(con, tabla)
    t = sincronizacion._nombre(tabla)
    if uuid_fijo and "uuid" in reales:
        f = con.execute(f"SELECT id FROM {t} WHERE uuid = ?", (uuid_fijo,)).fetchone()
        if f:
            for col, valor in (fijos or {}).items():
                con.execute(f"UPDATE {t} SET {sincronizacion._nombre(col)} = ? WHERE id = ?", (valor, f[0]))
            return f[0]
    valores = {}
    for col, valor in datos.items():
        if col not in reales or col in ("id", "uuid"):
            continue
        valores[col] = _id_de(cons, refs[col], valor) if col in refs else valor
    valores.update(fijos or {})
    if "uuid" in reales:
        valores["uuid"] = uuid_fijo or _uuid.uuid4().hex
    columnas = list(valores)
    cur = con.execute(
        f"INSERT INTO {t} ({', '.join(sincronizacion._nombre(c) for c in columnas)}) "
        f"VALUES ({', '.join('?' * len(columnas))})", [valores[c] for c in columnas])
    if creados is not None:
        creados.append((base, tabla, cur.lastrowid))
    return cur.lastrowid


def _filas_de(cons, base, tabla, columna, valor, omitir=()):
    con = cons[base]
    return [_a_dict(cons, base, tabla, f, omitir)
            for f in con.execute(f"SELECT * FROM {sincronizacion._nombre(tabla)} WHERE {sincronizacion._nombre(columna)} = ?", (valor,))]


def _claves_de(cons, tabla, columna, valor):
    """Las claves (uuid) de las filas de mant.[tabla] cuya [columna] vale [valor]."""
    return [_clave(cons, "mant", tabla, f[0]) for f in
            cons["mant"].execute(f"SELECT id FROM {sincronizacion._nombre(tabla)} WHERE {sincronizacion._nombre(columna)} = ?", (valor,))]


# ---------------------------------------------------------------- días de la papelera (ajuste de la empresa)

def dias():
    """Cuántos días se guarda lo borrado antes de eliminarse del todo (ajuste; por defecto 30)."""
    con = _con_mant()
    try:
        fila = con.execute("SELECT valor FROM config WHERE clave = ?", (CLAVE_DIAS,)).fetchone()
    except _sqlite3.OperationalError as e:      # sin tabla config todavía: el valor por defecto; otro error se propaga
        if "no such table" not in str(e):
            raise
        fila = None
    finally:
        con.close()
    try:
        n = int(str(fila[0]).strip()) if fila else DIAS_DEFECTO
    except (TypeError, ValueError):
        return DIAS_DEFECTO
    return n if 1 <= n <= DIAS_MAX else DIAS_DEFECTO


def _admin(usuario):
    # es_admin(None) miraría la sesión del PC: aquí quien lo hace se pide siempre de forma explícita
    if not usuario or not _usuarios.es_admin(usuario):
        raise ValueError("solo_admin")


def fijar_dias(usuario, n):
    """Fija los días de la papelera (1 a 365) (solo administradores). Códigos: solo_admin, papelera_dias_no_valido."""
    _admin(usuario)
    if isinstance(n, bool):
        raise ValueError("papelera_dias_no_valido")
    try:
        d = int(str(n).strip())
    except (TypeError, ValueError):
        raise ValueError("papelera_dias_no_valido") from None
    if not 1 <= d <= DIAS_MAX:
        raise ValueError("papelera_dias_no_valido")
    anterior = dias()
    con = _con_mant()
    try:
        con.execute("CREATE TABLE IF NOT EXISTS config (clave TEXT PRIMARY KEY, valor TEXT)")
        con.execute("INSERT OR REPLACE INTO config (clave, valor) VALUES (?, ?)", (CLAVE_DIAS, str(d)))
        con.commit()
    finally:
        con.close()
    if anterior != d:
        _usuarios.auditar("configuracion", "configurar", "Días en la papelera",
                          cambios=[{"campo": "Días en la papelera", "antes": str(anterior), "despues": str(d)}])
    return d


# ---------------------------------------------------------------- guardar (al borrar)

def _titulo_de(tipo, fila):
    if tipo == "trabajo":
        return ((fila["descripcion"] or "").split("\n")[0].strip())[:120]
    return (fila["titulo"] or "").strip()[:120]


def _instantanea(cons, tipo, id_local, extra):
    """(datos, título, sede_id local) de lo que se va a borrar, o None si ya no existe."""
    tabla = {"trabajo": "tareas", "pendiente": "pendientes", "aviso": "avisos_recurrentes"}[tipo]
    fila = cons["mant"].execute(f"SELECT * FROM {tabla} WHERE id = ?", (id_local,)).fetchone()
    if fila is None:
        return None
    datos = {"version": VERSION, "tipo": tipo, "uuid_original": _clave(cons, "mant", tabla, id_local),
             "fila": _a_dict(cons, "mant", tabla, fila)}
    if tipo == "trabajo":
        datos["checklist_resultados"] = _filas_de(cons, "mant", "checklist_resultados", "tarea_id", id_local, ("tarea_id",))
        datos["adjuntos"] = _filas_de(cons, "mant", "trabajo_adjuntos_contrata", "tarea_id", id_local, ("tarea_id",))
        datos["adjuntos_trabajo"] = _filas_de(cons, "mant", "trabajo_adjuntos", "tarea_id", id_local, ("tarea_id", "pendiente_id"))
        datos["materiales"] = _filas_de(cons, "alma", "trabajo_materiales", "tarea_id", id_local, ("tarea_id",))
        datos["lecturas"] = [{"uuid": _clave(cons, "mant", "lecturas_contador", f[0]),
                              "aviso_uuid": _uuid_de(cons, "mant.avisos_recurrentes", f[1])}
                             for f in cons["mant"].execute("SELECT id, aviso_id FROM lecturas_contador WHERE tarea_id = ?", (id_local,))]
        if extra.get("aviso"):
            datos["aviso"] = {"aviso_uuid": _uuid_de(cons, "mant.avisos_recurrentes", extra["aviso"]["aviso_id"]),
                              "ultima_completada_anterior": extra["aviso"].get("ultima_completada_anterior")}
    elif tipo == "pendiente":
        datos["borrador"] = (_filas_de(cons, "mant", "checklist_borradores", "pendiente_id", id_local,
                                       ("aviso_id", "pendiente_id")) or [None])[0]
        datos["adjuntos_trabajo"] = _filas_de(cons, "mant", "trabajo_adjuntos", "pendiente_id", id_local,
                                              ("tarea_id", "pendiente_id"))
    else:
        datos["borrador"] = (_filas_de(cons, "mant", "checklist_borradores", "aviso_id", id_local,
                                       ("aviso_id", "pendiente_id")) or [None])[0]
        datos["tareas"] = _claves_de(cons, "tareas", "aviso_id", id_local)
        datos["lecturas"] = _claves_de(cons, "lecturas_contador", "aviso_id", id_local)
    return datos, _titulo_de(tipo, fila), (fila["sede_id"] if "sede_id" in fila.keys() else None)


def _tamano_registro(tipo, titulo, nombre, texto):
    """Bytes que ocupa la fila de la papelera tal como la sube la sincronización: el registro serializado entero, con
    `datos` (texto JSON) escapado dentro de él. Es lo que mide la nube contra su límite (MAX_REGISTRO)."""
    registro = {"tipo": tipo, "titulo": titulo, "fecha_borrado": "0000-00-00 00:00:00", "borrado_por": "0" * 32,
                "borrado_por_nombre": nombre, "sede_id": "0" * 32, "datos": texto}
    return len(json.dumps(registro, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))


def _a_texto(datos, tipo="", titulo="", nombre=""):
    """El JSON de [datos]; si el registro completo (ver `_tamano_registro`) pasa de MAX_BYTES, sin los hijos que más
    ocupen (primero lo menos importante) y con "incompleto": true. Nunca falla (un trabajo enorme se guarda igual).
    "adjuntos_trabajo" no se quita nunca: sin él, sus ficheros dejarían de estar en uso y se borrarían."""
    texto = json.dumps(datos, ensure_ascii=False, separators=(",", ":"))
    for hijo in ("checklist_resultados", "borrador", "materiales", "lecturas", "tareas", "adjuntos"):
        if _tamano_registro(tipo, titulo, nombre, texto) <= MAX_BYTES:
            break
        if datos.get(hijo):
            datos[hijo] = [] if isinstance(datos[hijo], list) else None
            datos["incompleto"] = True
            texto = json.dumps(datos, ensure_ascii=False, separators=(",", ":"))
    return texto


def _ahora():
    return datetime.now().strftime(FORMATO_FECHA)


def guardar(db, usuario, tipo, id_local, extra=None):
    """Guarda la instantánea de un trabajo, pendiente o aviso ANTES de borrarlo. Devuelve el id de la papelera (None
    si ya no existe). [extra]: {"aviso": {"aviso_id", "ultima_completada_anterior"}} (lo que dio `_descompletar_aviso`).
    Si falla, lanza la excepción: quien borra no debe borrar sin papelera."""
    if tipo not in TIPOS:
        raise ValueError("tipo_no_valido")
    purgar_caducados(db)
    actor = usuario or _usuarios.SESION_ACTUAL or {}
    with _Conexiones() as cons:
        res = _instantanea(cons, tipo, id_local, extra or {})
        if res is None:
            return None
        datos, titulo, sede_id = res
        texto = _a_texto(datos, tipo, titulo, actor.get("nombre") or "")
        con = cons["mant"]
        cur = con.execute(
            "INSERT INTO papelera (tipo, titulo, fecha_borrado, borrado_por, borrado_por_nombre, sede_id, datos) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (tipo, titulo, _ahora(), actor.get("id"), actor.get("nombre") or "", sede_id, texto))
        con.commit()
        return cur.lastrowid


def descartar(papelera_id):
    """Quita una entrada recién guardada (el borrado que la motivó ha fallado)."""
    con = _con_mant()
    try:
        con.execute("DELETE FROM papelera WHERE id = ?", (papelera_id,))
        con.commit()
    finally:
        con.close()


# ---------------------------------------------------------------- listar

def _puede_ver(usuario):
    if not usuario or not (_usuarios.es_admin(usuario) or _usuarios.puede_hacer_trabajos(usuario)):
        raise ValueError("sin_permiso")


def _restantes(fecha_borrado, d):
    try:
        borrado = datetime.strptime(fecha_borrado, FORMATO_FECHA)
    except (TypeError, ValueError):
        return d
    return max(0, d - (datetime.now() - borrado).days)


def listar(db, usuario, tipo=None):
    """Lo que hay en la papelera (lo más reciente primero): todo para un administrador; para un técnico, lo que borró
    él y hoy vería por sede. Otros roles: ValueError «sin_permiso». Antes elimina lo caducado."""
    _puede_ver(usuario)
    purgar_caducados(db)
    d = dias()
    admin = _usuarios.es_admin(usuario)
    permitidas = sedes.permitidas(usuario)
    con = _con_mant()
    try:
        sql = "SELECT id, tipo, titulo, fecha_borrado, borrado_por, borrado_por_nombre, sede_id FROM papelera"
        filas = con.execute(sql + (" WHERE tipo = ?" if tipo else "") + " ORDER BY fecha_borrado DESC, id DESC",
                            (tipo,) if tipo else ()).fetchall()
    finally:
        con.close()
    return [{"id": f[0], "tipo": f[1], "titulo": f[2] or "", "fecha_borrado": f[3], "borrado_por": f[4],
             "borrado_por_nombre": f[5] or "", "dias_restantes": _restantes(f[3], d)}
            for f in filas if admin or (f[4] == usuario.get("id") and sedes.de_la_sede(f[6], permitidas))]


# ---------------------------------------------------------------- restaurar

def _auditar(usuario, accion, tipo, titulo, detalle=""):
    actor = usuario or {}
    _usuarios.registrar_auditoria(actor.get("id"), None, accion, detalle, CATEGORIA.get(tipo, "trabajos"), titulo)


def _con_datos_de_contrata(datos):
    f = datos.get("fila") or {}
    return f.get("contrata_importe") is not None or bool((f.get("contrata_factura") or "").strip()) or bool(datos.get("adjuntos"))


def _puede_restaurar(cons, usuario, fila_papelera, datos):
    """¿Puede [usuario] restaurar esta entrada? (el administrador siempre)."""
    if _usuarios.es_admin(usuario):
        return True
    if not _usuarios.puede_hacer_trabajos(usuario) or fila_papelera["borrado_por"] != usuario.get("id"):
        return False
    if not sedes.de_la_sede(fila_papelera["sede_id"], sedes.permitidas(usuario)):
        return False
    tipo = fila_papelera["tipo"]
    if tipo == "aviso":
        return False
    if tipo == "trabajo":
        if _con_datos_de_contrata(datos):
            return False
        from . import trabajos
        autor = _id_de(cons, "mant.usuarios", (datos.get("fila") or {}).get("usuario_id"))
        return trabajos.puede_modificar(usuario, (None, None, None, None, autor))
    return True


def _reinsertar(cons, tipo, datos, uuid_papelera, creados):
    """Reinserta lo guardado en `datos` con id nuevo y uuid determinista (`_uuid_restaurado`; idempotente si se
    repite). Devuelve el id nuevo. No hace commit."""
    def u(tabla, i):
        return _uuid_restaurado(uuid_papelera, tabla, i)

    if tipo == "trabajo":
        nuevo = _insertar(cons, "mant", "tareas", datos["fila"], uuid_fijo=u("tareas", 0), creados=creados)
        for i, h in enumerate(datos.get("checklist_resultados") or []):
            _insertar(cons, "mant", "checklist_resultados", h, {"tarea_id": nuevo}, u("checklist_resultados", i), creados)
        for i, h in enumerate(datos.get("adjuntos") or []):
            _insertar(cons, "mant", "trabajo_adjuntos_contrata", h, {"tarea_id": nuevo}, u("trabajo_adjuntos_contrata", i), creados)
        for i, h in enumerate(datos.get("adjuntos_trabajo") or []):
            _insertar(cons, "mant", "trabajo_adjuntos", h, {"tarea_id": nuevo, "pendiente_id": None}, u("trabajo_adjuntos", i), creados)
        for i, h in enumerate(datos.get("materiales") or []):
            _insertar(cons, "alma", "trabajo_materiales", h, {"tarea_id": nuevo}, u("trabajo_materiales", i), creados)
        for lec in datos.get("lecturas") or []:
            id_lec = _local(cons, "mant", "lecturas_contador", lec.get("uuid"))
            if id_lec is not None:       # solo si sigue suelta: una lectura que ya apunta a otro trabajo no se roba
                cons["mant"].execute("UPDATE lecturas_contador SET tarea_id = ?, aviso_id = ? WHERE id = ? AND tarea_id IS NULL",
                                     (nuevo, _id_de(cons, "mant.avisos_recurrentes", lec.get("aviso_uuid")), id_lec))
        return nuevo
    if tipo == "pendiente":
        nuevo = _insertar(cons, "mant", "pendientes", datos["fila"], uuid_fijo=u("pendientes", 0), creados=creados)
        if datos.get("borrador"):
            _insertar(cons, "mant", "checklist_borradores", datos["borrador"], {"pendiente_id": nuevo}, u("checklist_borradores", 0), creados)
        for i, h in enumerate(datos.get("adjuntos_trabajo") or []):
            _insertar(cons, "mant", "trabajo_adjuntos", h, {"pendiente_id": nuevo, "tarea_id": None}, u("trabajo_adjuntos", i), creados)
        return nuevo
    nuevo = _insertar(cons, "mant", "avisos_recurrentes", datos["fila"], uuid_fijo=u("avisos_recurrentes", 0), creados=creados)
    if datos.get("borrador"):
        _insertar(cons, "mant", "checklist_borradores", datos["borrador"], {"aviso_id": nuevo}, u("checklist_borradores", 0), creados)
    for clave in datos.get("tareas") or []:
        id_t = _local(cons, "mant", "tareas", clave)
        if id_t is not None:
            cons["mant"].execute("UPDATE tareas SET aviso_id = ? WHERE id = ? AND aviso_id IS NULL", (nuevo, id_t))
    for clave in datos.get("lecturas") or []:
        id_l = _local(cons, "mant", "lecturas_contador", clave)
        if id_l is not None:
            cons["mant"].execute("UPDATE lecturas_contador SET aviso_id = ? WHERE id = ? AND aviso_id IS NULL", (nuevo, id_l))
    _reapuntar_avisos(cons, datos.get("uuid_original"), _clave(cons, "mant", "avisos_recurrentes", nuevo))
    return nuevo


def _reapuntar_avisos(cons, viejo, nuevo):
    """Al restaurar un aviso (con otro uuid), los trabajos que siguen en la papelera y apuntaban al antiguo pasan a
    apuntar al nuevo: así, al restaurarlos después, recuperan el enlace."""
    if not viejo or not nuevo or viejo == nuevo:
        return
    con = cons["mant"]
    for pid, texto in con.execute("SELECT id, datos FROM papelera WHERE tipo = 'trabajo' AND datos LIKE ?",
                                  (f'%"{viejo}"%',)).fetchall():
        try:
            d = json.loads(texto)
        except (TypeError, ValueError):
            continue
        cambiado = False
        if (d.get("fila") or {}).get("aviso_id") == viejo:
            d["fila"]["aviso_id"] = nuevo
            cambiado = True
        if (d.get("aviso") or {}).get("aviso_uuid") == viejo:
            d["aviso"]["aviso_uuid"] = nuevo
            cambiado = True
        for lec in d.get("lecturas") or []:
            if isinstance(lec, dict) and lec.get("aviso_uuid") == viejo:
                lec["aviso_uuid"] = nuevo
                cambiado = True
        if cambiado:
            con.execute("UPDATE papelera SET datos = ? WHERE id = ?",
                        (json.dumps(d, ensure_ascii=False, separators=(",", ":")), pid))


def _recompletar_aviso(cons, datos):
    """Un trabajo que venía de completar un aviso: si el aviso sigue ahí y su «última vez» está vacía o es anterior,
    vuelve a quedar completado el día del trabajo (en la misma transacción que la restauración)."""
    fila = datos.get("fila") or {}
    aviso_uuid = (datos.get("aviso") or {}).get("aviso_uuid")
    if not aviso_uuid and (fila.get("descripcion") or "").startswith(PREFIJO_PREVENTIVO):
        aviso_uuid = fila.get("aviso_id")
    aviso_id = _id_de(cons, "mant.avisos_recurrentes", aviso_uuid)
    if aviso_id is None or not fila.get("fecha"):
        return
    ultima = cons["mant"].execute("SELECT ultima_completada FROM avisos_recurrentes WHERE id = ?", (aviso_id,)).fetchone()
    if ultima is not None and (not ultima[0] or ultima[0] < fila["fecha"]):
        cons["mant"].execute("UPDATE avisos_recurrentes SET ultima_completada = ? WHERE id = ?", (fila["fecha"], aviso_id))


def _deshacer_almacen(creados):
    """Quita de almacen.db lo que se insertó y se confirmó antes de fallar la confirmación de mantenimiento.db."""
    con = _almacen._conn()
    try:
        for base, tabla, id_ in creados:
            if base == "alma":
                con.execute(f"DELETE FROM {sincronizacion._nombre(tabla)} WHERE id = ?", (id_,))
        con.commit()
    finally:
        con.close()


def _restaurar_sin_registro(db, usuario, ids):
    """Restaura las entradas [ids] que [usuario] puede. Devuelve (restaurados, saltados, lista de (tipo, título, id nuevo)).
    Orden: se inserta todo sin confirmar; se confirma almacen.db, y por último mantenimiento.db, en cuya misma transacción
    se borra la entrada de la papelera. Si algo falla antes, nada queda a medias (y la entrada sigue en la papelera); si
    falla esa última confirmación, se deshace lo de almacen.db. Con uuid (nube) reintentar es idempotente."""
    _puede_ver(usuario)
    ids = [int(i) for i in ids]
    hechos, saltados = [], 0
    for pid in ids:
        con = _con_mant()
        try:
            columnas = {f[1] for f in con.execute("PRAGMA table_info(papelera)")}
            fila = con.execute("SELECT id, tipo, titulo, borrado_por, sede_id, datos"
                               + (", uuid" if "uuid" in columnas else ", NULL") + " FROM papelera WHERE id = ?", (pid,)).fetchone()
        finally:
            con.close()
        if fila is None:
            saltados += 1
            continue
        try:
            datos = json.loads(fila["datos"])
        except (TypeError, ValueError):
            saltados += 1
            continue
        creados, nuevo, alma_confirmada = [], None, False
        with _Conexiones() as cons:
            try:
                if not _puede_restaurar(cons, usuario, fila, datos):
                    saltados += 1
                    continue
                nuevo = _reinsertar(cons, fila["tipo"], datos, fila[6], creados)
                if fila["tipo"] == "trabajo":
                    _recompletar_aviso(cons, datos)
                if cons.get("alma") is not None:
                    cons["alma"].commit()
                    alma_confirmada = True
                cons["mant"].execute("DELETE FROM papelera WHERE id = ?", (pid,))
                cons["mant"].commit()
            except Exception as e:      # noqa: BLE001  (una entrada rota no frena las demás)
                print(f"Error restaurando de la papelera ({pid}): {e}")
                for c in (cons.get("mant"), cons.get("alma")):
                    if c is not None:
                        try:
                            c.rollback()
                        except Exception:      # noqa: BLE001
                            pass
                cons.cerrar()
                if alma_confirmada:
                    try:
                        _deshacer_almacen(creados)
                    except Exception as e2:      # noqa: BLE001
                        print(f"Error deshaciendo almacen.db tras fallar la restauración ({pid}): {e2}")
                saltados += 1
                continue
        hechos.append((fila["tipo"], fila["titulo"] or "", nuevo))
    return len(hechos), saltados, hechos


def restaurar(db, usuario, ids):
    """Restaura lo que hay en la papelera con esos ids (con id y uuid nuevos). Devuelve (restaurados, saltados): saltadas
    las que [usuario] no puede (ver la cabecera) o que ya no están. «sin_permiso» si no es admin ni técnico."""
    n, saltados, hechos = _restaurar_sin_registro(db, usuario, ids)
    for tipo, titulo, _nuevo in hechos:
        _auditar(usuario, "recuperar", tipo, titulo)
    return n, saltados


# ---------------------------------------------------------------- al activar la sincronización con la nube

class _Prestadas(dict):
    """Conexiones ya abiertas por otro (las de la sincronización), con la misma interfaz que `_Conexiones`."""

    def __init__(self, cons):
        super().__init__(cons)
        self.cache = {}

    def get(self, base, defecto=None):
        return super().get(base, defecto)


def _a_uuid(cons, destino, valor):
    """«id:N» -> uuid de esa fila (None si ya no existe); cualquier otro valor, igual."""
    if isinstance(valor, str) and valor.startswith("id:"):
        try:
            id_ = int(valor[3:])
        except ValueError:
            return valor
        base, tabla = destino.split(".", 1)
        real = _clave(cons, base, tabla, id_)
        if real is not None and not real.startswith("id:"):
            return real
        # La fila ya no existe (p. ej. un aviso que está en la papelera, borrado antes de la nube): un uuid sintético
        # determinista, el MISMO en el `uuid_original` de esa entrada y en las referencias de lo que la apuntaba, para
        # que al restaurarla (que lo reapunta a su uuid nuevo) lo demás recupere el enlace.
        return _uuid.uuid5(ESPACIO_UUID, f"papelera-id|{destino}|{id_}").hex
    return valor


def _migrar_datos(cons, tipo, d):
    """Cambia en [d] las referencias «id:N» por uuid. Devuelve True si ha cambiado algo."""
    cambiado = False

    def fila(base, tabla, dic):
        nonlocal cambiado
        if not isinstance(dic, dict):
            return
        for col, destino in sincronizacion.TABLAS[base][tabla].get("refs", {}).items():
            if col in dic:
                nuevo = _a_uuid(cons, destino, dic[col])
                if nuevo != dic[col]:
                    dic[col], cambiado = nuevo, True

    def lista(d_, clave, destino):
        nonlocal cambiado
        if isinstance(d_.get(clave), list):
            nuevas = [_a_uuid(cons, destino, v) for v in d_[clave]]
            if nuevas != d_[clave]:
                d_[clave], cambiado = nuevas, True

    tabla = {"trabajo": "tareas", "pendiente": "pendientes", "aviso": "avisos_recurrentes"}[tipo]
    fila("mant", tabla, d.get("fila"))
    nuevo = _a_uuid(cons, f"mant.{tabla}", d.get("uuid_original"))
    if nuevo != d.get("uuid_original"):
        d["uuid_original"], cambiado = nuevo, True
    for h in d.get("checklist_resultados") or []:
        fila("mant", "checklist_resultados", h)
    for h in d.get("adjuntos") or []:
        fila("mant", "trabajo_adjuntos_contrata", h)
    for h in d.get("adjuntos_trabajo") or []:
        fila("mant", "trabajo_adjuntos", h)
    for h in d.get("materiales") or []:
        fila("alma", "trabajo_materiales", h)
    fila("mant", "checklist_borradores", d.get("borrador"))
    if tipo == "trabajo":
        for lec in d.get("lecturas") or []:
            if isinstance(lec, dict):
                for clave, destino in (("uuid", "mant.lecturas_contador"), ("aviso_uuid", "mant.avisos_recurrentes")):
                    nuevo = _a_uuid(cons, destino, lec.get(clave))
                    if nuevo != lec.get(clave):
                        lec[clave], cambiado = nuevo, True
        if isinstance(d.get("aviso"), dict):
            nuevo = _a_uuid(cons, "mant.avisos_recurrentes", d["aviso"].get("aviso_uuid"))
            if nuevo != d["aviso"].get("aviso_uuid"):
                d["aviso"]["aviso_uuid"], cambiado = nuevo, True
    elif tipo == "aviso":
        lista(d, "tareas", "mant.tareas")
        lista(d, "lecturas", "mant.lecturas_contador")
    return cambiado


def migrar_a_uuid(cons):
    """Justo después de preparar las bases para sincronizar (ya tienen uuid): lo guardado en la papelera antes, con
    referencias «id:N» (que en otro PC no valdrían), pasa a uuid. [cons]: {"mant": conexión, "alma": conexión}.
    Idempotente; nunca lanza (no debe impedir sincronizar). Devuelve cuántas entradas ha cambiado."""
    try:
        c = _Prestadas(cons)
        filas = cons["mant"].execute("SELECT id, tipo, datos FROM papelera WHERE datos LIKE '%\"id:%'").fetchall()
        n = 0
        for pid, tipo, texto in filas:
            try:
                d = json.loads(texto)
            except (TypeError, ValueError):
                continue
            if tipo in TIPOS and _migrar_datos(c, tipo, d):
                cons["mant"].execute("UPDATE papelera SET datos = ? WHERE id = ?",
                                     (json.dumps(d, ensure_ascii=False, separators=(",", ":")), pid))
                n += 1
        cons["mant"].commit()
        return n
    except Exception as e:      # noqa: BLE001
        print(f"Error migrando la papelera a uuid: {e}")
        return 0


# ---------------------------------------------------------------- eliminar y vaciar

def _ficheros_de_adjuntos(datos_texto):
    try:
        datos = json.loads(datos_texto)
    except (TypeError, ValueError):
        return set()
    return {a.get("fichero") for clave in ("adjuntos", "adjuntos_trabajo") for a in (datos.get(clave) or [])
            if isinstance(a, dict) and a.get("fichero")}


def _eliminar_filas(ids=None, antes_de=None):
    """Borra de la papelera las entradas [ids] (None = todas) o las de antes de [antes_de] y, ya fuera, los ficheros
    de adjuntos que nadie más usa. Devuelve [(tipo, título)] de lo borrado."""
    from . import contratas
    con = _con_mant()
    try:
        if ids is not None:
            ids = [int(i) for i in ids]
            filas = con.execute(f"SELECT id, tipo, titulo, datos FROM papelera WHERE id IN ({','.join('?' * len(ids))})", ids).fetchall() if ids else []
        elif antes_de is not None:
            filas = con.execute("SELECT id, tipo, titulo, datos FROM papelera WHERE fecha_borrado < ?", (antes_de,)).fetchall()
        else:
            filas = con.execute("SELECT id, tipo, titulo, datos FROM papelera").fetchall()
        if filas:
            con.executemany("DELETE FROM papelera WHERE id = ?", [(f[0],) for f in filas])
            con.commit()
    finally:
        con.close()
    nombres = set()
    for f in filas:
        nombres |= _ficheros_de_adjuntos(f[3])
    if nombres:
        contratas._borrar_ficheros(contratas._almacen_del_proceso(), nombres)
    return [(f[1], f[2] or "") for f in filas]


def eliminar(db, usuario, ids):
    """Elimina definitivamente las entradas [ids] (solo administradores). Devuelve cuántas."""
    _admin(usuario)
    borradas = _eliminar_filas(ids)
    for tipo, titulo in borradas:
        _auditar(usuario, "vaciar", tipo, titulo)
    return len(borradas)


def vaciar(db, usuario):
    """Elimina todo lo que hay en la papelera (solo administradores). Devuelve cuántas."""
    _admin(usuario)
    borradas = _eliminar_filas()
    for tipo, titulo in borradas:
        _auditar(usuario, "vaciar", tipo, titulo)
    return len(borradas)


def caducarian(db, n):
    """Cuántas entradas se eliminarían si la papelera guardara solo [n] días (las que llevan más tiempo)."""
    corte = (datetime.now() - timedelta(days=int(n))).strftime(FORMATO_FECHA)
    con = _con_mant()
    try:
        return con.execute("SELECT COUNT(*) FROM papelera WHERE fecha_borrado < ?", (corte,)).fetchone()[0]
    finally:
        con.close()


def purgar_caducados(db=None):
    """Elimina lo que lleva más de `dias()` días en la papelera. Devuelve cuántas."""
    try:
        d = dias()
    except Exception as e:      # noqa: BLE001  (sin poder leer el ajuste no se purga: se podría borrar lo que se puede restaurar)
        print(f"Error leyendo los días de la papelera; no se purga: {e}")
        return 0
    corte = (datetime.now() - timedelta(days=d)).strftime(FORMATO_FECHA)
    try:
        borradas = _eliminar_filas(antes_de=corte)
    except Exception as e:      # noqa: BLE001  (sin tabla todavía, base bloqueada…: no es motivo para fallar)
        print(f"Error purgando la papelera: {e}")
        return 0
    for tipo, titulo in borradas:
        _auditar(None, "vaciar", tipo, titulo, f"Caducado tras {d} días en la papelera")
    return len(borradas)


# ---------------------------------------------------------------- lo que usa la papelera (para las limpiezas)

_RE_FOTO = re.compile(r"\[FOTO(?:_DESPUES)?:\s*(.*?)\]")


def _textos(con):
    """Los `datos` de la papelera. Solo si la tabla aún no existe se da por vacía; cualquier otro error se propaga
    (una papelera «vacía» por un fallo haría que las limpiezas borraran ficheros que se pueden restaurar)."""
    try:
        return [f[0] for f in con.execute("SELECT datos FROM papelera") if f[0]]
    except _sqlite3.OperationalError as e:
        if "no such table" in str(e):
            return []
        raise


def textos_en_uso(db=None, con=None):
    """Los textos `datos` (JSON) de todo lo que hay en la papelera, para que las limpiezas los respeten."""
    if con is not None:
        return _textos(con)
    c = _con_mant()
    try:
        return _textos(c)
    finally:
        c.close()


def fotos_en_uso(con=None):
    """Nombres de foto y de firma que usa lo que hay en la papelera (marcas [FOTO:], [FOTO_DESPUES:], [FOTOS:] y la
    columna `firma`)."""
    from . import fotos
    usadas = set()
    for texto in textos_en_uso(con=con):
        try:
            datos = json.loads(texto)
        except (TypeError, ValueError):
            datos = None
        cadenas = [v for v in ((datos or {}).get("fila") or {}).values() if isinstance(v, str)] if datos else [texto]
        for t in cadenas:
            usadas.update(m.strip() for m in _RE_FOTO.findall(t))
            usadas.update(fotos.fotos_galeria(t))
        firma = ((datos or {}).get("fila") or {}).get("firma")
        if isinstance(firma, str) and firma.strip():
            usadas.add(firma.strip())
    return usadas


def adjuntos_en_uso(con=None):
    """Ficheros de adjuntos (de contrata y de trabajos o pendientes) que guarda lo que hay en la papelera."""
    usados = set()
    for texto in textos_en_uso(con=con):
        usados |= _ficheros_de_adjuntos(texto)
    return usados
