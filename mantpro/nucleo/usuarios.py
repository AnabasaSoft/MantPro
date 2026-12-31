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

"""
usuarios.py — Gestión de usuarios, autenticación y sesiones para MantPro.

Sin dependencias externas: solo stdlib (sqlite3, hashlib, hmac, secrets).

Uso desde la interfaz (mantpro/interfaz/app.py):

    from mantpro.nucleo import usuarios
    usuarios.configurar_db(RUTA_DB)      # la misma ruta que usa el resto de la app
    usuarios.inicializar()               # crea tablas + migra columnas (idempotente)

El usuario autenticado se guarda en usuarios.SESION_ACTUAL (dict o None).
"""

from .conexion_bd import sqlite3, conectar
from . import seguridad
import hashlib
import logging
import hmac
import secrets
import base64
import json
import re
import threading
from collections import deque
from datetime import datetime, timedelta, timezone

RUTA_DB = "mantenimiento.db"

# Usuario autenticado en la app de escritorio (proceso actual)
SESION_ACTUAL = None

ITERACIONES = 200_000
ETIQUETA_HISTORICO = "Histórico"
# Las sesiones del móvil caducan tras estos días SIN conectar con el PC; cada
# contacto las renueva (ver registrar_contacto), así que quien usa la app no
# tiene que volver a entrar. Configurable por el administrador (config
# «dias_sesion», en Sesiones de dispositivos).
DIAS_VALIDEZ_TOKEN = 60
OPCIONES_DIAS_SESION = (30, 60, 90, 180, 365)
# Sesiones de MantPro Web (el navegador, en MantPro Cloud): su «dispositivo» empieza por este prefijo, NO cuentan
# como móviles (ni para el tope del plan ni para adjudicar) y caducan tras unas horas SIN USO en vez de días.
PREFIJO_WEB = "🌐 Web"
# El «admin / admin» que se crea en una base sin usuarios. En la nube (MantPro Web y móviles por la nube) esa
# contraseña de serie NO abre nada: cualquiera que supiera el nombre de la empresa podría entrar el primero. Allí el
# primer administrador entra con la cuenta de MantPro Cloud (reclamar_admin_de_serie). Lo activa el trabajador.
CLAVE_DE_SERIE = "admin"
CLAVE_DE_SERIE_BLOQUEADA = False
HORAS_SESION_WEB = 8
# Tope absoluto (B7): por mucho que se use, una sesión de MantPro Web no pasa de estos días desde que se abrió (columna
# «creado»); después hay que volver a entrar. No se aplica mientras está en modo quiosco (decisión del usuario).
DIAS_TOPE_SESION_WEB = 7

# Política de contraseñas. En el PC (y en cualquier uso local) el mínimo es de 4 caracteres; en MantPro Cloud (MantPro Web
# y la API de los móviles por la nube), que está expuesta a internet, es de 8 y además se rechazan las claves triviales
# (seguridad.clave_trivial). La activa el trabajador de la nube al arrancar; el PC nunca.
MINIMO_CLAVE_LOCAL = 4
MINIMO_CLAVE_NUBE = 8
_POLITICA_NUBE = False


def activar_politica_nube():
    """Activa la política de contraseñas de MantPro Cloud (mínimo 8 y sin claves triviales) en este proceso."""
    global _POLITICA_NUBE
    _POLITICA_NUBE = True


def politica_nube_activa():
    return _POLITICA_NUBE


def minimo_clave():
    """Longitud mínima de una contraseña: 8 con la política de la nube activa, 4 si no."""
    return MINIMO_CLAVE_NUBE if _POLITICA_NUBE else MINIMO_CLAVE_LOCAL


def minimo_clave_de(usuario):
    """El «minlength» de los formularios: 4 para un operario (PIN), el de la política para los demás."""
    return MINIMO_CLAVE_LOCAL if usuario and es_operario(usuario) else minimo_clave()


def _solo_operario(roles):
    return bool(roles) and es_operario({"roles": normalizar_roles(roles)})


def es_pin_operario(password, roles):
    """¿Es [password] un PIN válido (4 dígitos o más) de un usuario con [roles] SOLO de operario? Los operarios entran
    con él aunque el mínimo sea mayor (MantPro Cloud). Los intentos siguen limitados (seguridad.LOGIN_RED_*)."""
    return _solo_operario(roles) \
        and re.fullmatch(r"[0-9]{%d,}" % MINIMO_CLAVE_LOCAL, password or "") is not None


def pin_trivial(pin):
    """¿Es [pin] (solo cifras) demasiado fácil: todas iguales o seguidas, hacia arriba o hacia abajo (0000, 1234,
    4321...)? Solo se mira al PONER un PIN, no al entrar."""
    if re.fullmatch(r"[0-9]{%d,}" % MINIMO_CLAVE_LOCAL, pin or "") is None:
        return False
    return {int(b) - int(a) for a, b in zip(pin, pin[1:])} in ({0}, {1}, {-1})


def clave_corta(password, roles=None):
    """True si [password] no llega al mínimo para un usuario con [roles]."""
    return len(password or "") < minimo_clave() and not es_pin_operario(password, roles)


def error_clave(password, login="", roles=None):
    """Comprueba [password] contra la política: None si vale, «clave_corta» si no llega al mínimo o «clave_trivial»
    (solo con la política de la nube activa) si es fácil de adivinar. Con [roles] de operario vale un PIN que no sea
    trivial («pin_trivial») y la que no llega es «clave_corta_operario»."""
    if es_pin_operario(password, roles):
        return "pin_trivial" if pin_trivial(password) else None
    if len(password or "") < minimo_clave():
        return "clave_corta_operario" if _solo_operario(roles) else "clave_corta"
    if _POLITICA_NUBE and seguridad.clave_trivial(password, login):
        return "clave_trivial"
    return None


def _mensaje_error_clave(codigo):
    if codigo == "clave_trivial":
        return "La contraseña es demasiado fácil de adivinar: elige otra."
    if codigo == "pin_trivial":
        return "PIN demasiado fácil (no valen 0000, 1234, números repetidos ni seguidos)."
    if codigo == "clave_corta_operario":
        return f"Basta un PIN de 4 cifras o una contraseña de al menos {minimo_clave()} caracteres."
    return f"La contraseña debe tener al menos {minimo_clave()} caracteres."


# ---------------------------------------------------------------- B19: contraseñas comprobadas en la nube
# Con la política de la nube, un token de móvil solo vale si la nube ha visto que la contraseña ACTUAL de su usuario
# cumple el mínimo: al entrar con ella (móvil o web) o al ponerla en la nube. Así no valen en la nube las sesiones
# hechas contra un PC (mínimo 4, llegan por la sincronización con la huella del token) ni las de antes de M6; el
# móvil recibe «sesión no válida» y vuelve a entrar (lo pendiente se queda en su cola). La tabla no viaja al PC
# (sincronizacion.TABLAS_LOCALES) y se guarda la huella del hash: si la contraseña cambia en el PC, deja de valer.
# Al crearla se apuntan los usuarios con una sesión hecha en la nube desde que M6 está desplegado (esas entraron
# con 8 o más: con menos, el móvil recibe 403 sin sesión y la web marca la sesión con cambio_clave).
CORTE_M6 = "2026-12-22T22:00:00"   # M6 se desplegó el 22-12 (antes de las 22:00)
_CLAVES_NUBE_LISTA = False


def _roles_en(con, usuario_id):
    """Los roles guardados de [usuario_id] (con el rol antiguo si no tiene la lista)."""
    roles = [f[0] for f in con.execute("SELECT rol FROM usuario_roles WHERE usuario_id = ?", (usuario_id,))]
    if not roles:
        roles = [f[0] for f in con.execute("SELECT rol FROM usuarios WHERE id = ?", (usuario_id,))]
    return roles


def _huella_clave(password_hash):
    return hashlib.sha256(("mantpro-clave-nube:" + (password_hash or "")).encode()).hexdigest()


def _preparar_claves_nube(con):
    global _CLAVES_NUBE_LISTA
    if _CLAVES_NUBE_LISTA:
        return
    if not con.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'claves_nube'").fetchone():
        con.execute("CREATE TABLE claves_nube (usuario_id INTEGER PRIMARY KEY, huella TEXT NOT NULL)")
        filas = con.execute(
            "SELECT DISTINCT u.id, u.password_hash FROM sesiones s JOIN usuarios u ON u.id = s.usuario_id "
            "WHERE s.token NOT LIKE '~%' AND s.creado >= ? AND COALESCE(s.cambio_clave, 0) = 0", (CORTE_M6,)).fetchall()
        con.executemany("INSERT OR REPLACE INTO claves_nube (usuario_id, huella) VALUES (?, ?)",
                        [(f[0], _huella_clave(f[1])) for f in filas])
        con.commit()
    _CLAVES_NUBE_LISTA = True


def anotar_clave_nube(usuario_id, con=None):
    """B19: la contraseña actual de [usuario_id] cumple el mínimo de la nube (se acaba de comprobar o de poner).
    Sin la política de la nube no hace nada."""
    if not _POLITICA_NUBE or not usuario_id:
        return
    propia = con is None
    con = con or _conn()
    try:
        _preparar_claves_nube(con)
        fila = con.execute("SELECT password_hash FROM usuarios WHERE id = ?", (usuario_id,)).fetchone()
        if fila:
            # La de un operario (quizá un PIN) solo vale mientras siga siendo solo operario
            marca = "operario:" if es_operario({"roles": _roles_en(con, usuario_id)}) else ""
            con.execute("INSERT OR REPLACE INTO claves_nube (usuario_id, huella) VALUES (?, ?)",
                        (usuario_id, marca + _huella_clave(fila[0])))
            if propia:
                con.commit()
    finally:
        if propia:
            con.close()


def _clave_comprobada_nube(con, usuario_id, password_hash):
    _preparar_claves_nube(con)
    fila = con.execute("SELECT huella FROM claves_nube WHERE usuario_id = ?", (usuario_id,)).fetchone()
    if fila is None:
        return False
    guardada = fila[0]
    if guardada.startswith("operario:"):
        if not es_operario({"roles": _roles_en(con, usuario_id)}):
            return False
        guardada = guardada.removeprefix("operario:")
    return hmac.compare_digest(guardada, _huella_clave(password_hash))


def es_sesion_web(sesion):
    """True si [sesion] (fila o dict con «dispositivo») es de MantPro Web y no de un móvil."""
    return str((sesion or {}).get("dispositivo") or "").startswith(PREFIJO_WEB)


def dias_sesion():
    try:
        con = _conn()
        fila = con.execute("SELECT valor FROM config WHERE clave='dias_sesion'").fetchone()
        con.close()
        return int(fila[0]) if fila and str(fila[0]).isdigit() else DIAS_VALIDEZ_TOKEN
    except Exception:
        return DIAS_VALIDEZ_TOKEN


def fijar_dias_sesion(dias):
    """Cambia el plazo y lo aplica ya a las sesiones abiertas (contando desde
    su último contacto): acortarlo cierra al momento las que lleven más tiempo
    sin conectar."""
    dias = int(dias)
    anterior = dias_sesion()
    con = _conn()
    con.execute("CREATE TABLE IF NOT EXISTS config (clave TEXT PRIMARY KEY, valor TEXT)")
    con.execute("INSERT OR REPLACE INTO config (clave, valor) VALUES ('dias_sesion', ?)", (str(dias),))
    for token, ultimo, creado in con.execute("SELECT token, ultimo_contacto, creado FROM sesiones "
                                             "WHERE COALESCE(dispositivo, '') NOT LIKE ?", (PREFIJO_WEB + "%",)).fetchall():
        base = _ULTIMO_CONTACTO.get(token) or datetime.fromisoformat(ultimo or creado)
        con.execute("UPDATE sesiones SET expira=? WHERE token=?",
                    ((base + timedelta(days=dias)).isoformat(timespec="seconds"), token))
    con.commit()
    con.close()
    if anterior != dias:
        auditar("seguridad", "configurar", "Caducidad de las sesiones del móvil",
                cambios=[{"campo": "Días sin conectar", "antes": str(anterior), "despues": str(dias)}])


# ---------------------------------------------------------------- infraestructura

def configurar_db(ruta):
    """Fija la ruta de la base de datos que usará este módulo."""
    global RUTA_DB
    RUTA_DB = ruta


def _conn():
    # timeout=20: igual que en main.py, para no dar "database is locked" cuando
    # el hilo del servidor Flask comprueba la sesión de un móvil justo mientras
    # el PC está escribiendo mucho seguido (p. ej. al crear un almacén entero).
    con = conectar(RUTA_DB, timeout=20)
    con.row_factory = sqlite3.Row
    return con


def _columnas(con, tabla):
    try:
        return {fila["name"] for fila in con.execute(f"PRAGMA table_info({tabla})")}
    except sqlite3.Error:
        return set()


def _tabla_existe(con, tabla):
    fila = con.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name=?", (tabla,)
    ).fetchone()
    return fila is not None


# ---------------------------------------------------------------- hashing

def hash_password(password, salt=None):
    """Devuelve 'pbkdf2_sha256$iteraciones$salt_b64$hash_b64'."""
    if salt is None:
        salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, ITERACIONES)
    return "pbkdf2_sha256${}${}${}".format(
        ITERACIONES,
        base64.b64encode(salt).decode(),
        base64.b64encode(dk).decode(),
    )


def verificar_password(password, almacenado):
    """Comparación en tiempo constante contra el hash guardado."""
    try:
        algoritmo, iteraciones, salt_b64, hash_b64 = almacenado.split("$")
        if algoritmo != "pbkdf2_sha256":
            return False
        salt = base64.b64decode(salt_b64)
        esperado = base64.b64decode(hash_b64)
        dk = hashlib.pbkdf2_hmac(
            "sha256", password.encode("utf-8"), salt, int(iteraciones)
        )
        return hmac.compare_digest(dk, esperado)
    except (ValueError, TypeError, AttributeError):
        return False


# ---------------------------------------------------------------- esquema y migración

def inicializar():
    """Crea las tablas de usuarios/sesiones y migra las tablas existentes.

    Es idempotente: se puede llamar en cada arranque sin efectos secundarios.
    Devuelve True si ha creado el admin inicial (para avisar al usuario).
    """
    global _CLAVES_NUBE_LISTA
    con = _conn()
    cur = con.cursor()

    cur.execute("""
        CREATE TABLE IF NOT EXISTS usuarios (
            id             INTEGER PRIMARY KEY AUTOINCREMENT,
            login          TEXT    NOT NULL UNIQUE COLLATE NOCASE,
            nombre         TEXT    NOT NULL,
            password_hash  TEXT    NOT NULL,
            rol            TEXT    NOT NULL DEFAULT 'tecnico',
            activo         INTEGER NOT NULL DEFAULT 1,
            debe_cambiar   INTEGER NOT NULL DEFAULT 0,
            creado         TEXT    NOT NULL,
            ultimo_acceso  TEXT
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS sesiones (
            token       TEXT PRIMARY KEY,
            usuario_id  INTEGER NOT NULL,
            dispositivo TEXT,
            creado      TEXT NOT NULL,
            expira      TEXT NOT NULL,
            FOREIGN KEY (usuario_id) REFERENCES usuarios(id) ON DELETE CASCADE
        )
    """)
    cur.execute("CREATE INDEX IF NOT EXISTS idx_sesiones_usuario ON sesiones(usuario_id)")
    # Último contacto del móvil con el servidor, para saber en "Sesiones de
    # dispositivos" si está en línea (ver registrar_contacto).
    if "ultimo_contacto" not in _columnas(con, "sesiones"):
        cur.execute("ALTER TABLE sesiones ADD COLUMN ultimo_contacto TEXT")
    # Si el móvil se conectó la última vez por la conexión cifrada (1), sin
    # cifrar (0, app antigua) o no se sabe aún (NULL). Ver sesiones_sin_cifrar.
    if "cifrada" not in _columnas(con, "sesiones"):
        cur.execute("ALTER TABLE sesiones ADD COLUMN cifrada INTEGER")
    # Identificador propio del móvil (el mismo para MantPro y MantPro Stock en
    # el mismo teléfono) y los móviles adjudicados a un técnico.
    if "dispositivo_id" not in _columnas(con, "sesiones"):
        cur.execute("ALTER TABLE sesiones ADD COLUMN dispositivo_id TEXT")
    # Huella SHA-256 del token. Es lo que viaja a MantPro Cloud para que la sesión de un móvil valga en
    # todos los PCs de la empresa SIN guardar nunca el token (una credencial) en la nube. Ver huella_token().
    if "huella" not in _columnas(con, "sesiones"):
        cur.execute("ALTER TABLE sesiones ADD COLUMN huella TEXT")
    # Administrador que ha bloqueado esta sesión web en modo quiosco (NULL = sesión normal). Local de cada PC:
    # no viaja en la sincronización (ver "ignorar" de «sesiones» en sincronizacion.TABLAS).
    if "quiosco_admin" not in _columnas(con, "sesiones"):
        cur.execute("ALTER TABLE sesiones ADD COLUMN quiosco_admin INTEGER")
    # Sesión web que entró con una contraseña por debajo del mínimo de la nube (1): hasta que la cambie, MantPro Web
    # solo le deja ir a «Cambiar contraseña». Va ligada a la SESIÓN, no al usuario (usuarios.debe_cambiar viaja al PC,
    # donde el mínimo sigue siendo 4). Local de cada PC/nube: no viaja en la sincronización.
    if "cambio_clave" not in _columnas(con, "sesiones"):
        cur.execute("ALTER TABLE sesiones ADD COLUMN cambio_clave INTEGER")
    # Sesión web abierta por alguien que era SOLO operario (quizá con un PIN): deja de valer si ya no lo es (como la
    # marca «operario:» de claves_nube con los móviles). Local: no viaja en la sincronización.
    if "de_operario" not in _columnas(con, "sesiones"):
        cur.execute("ALTER TABLE sesiones ADD COLUMN de_operario INTEGER")
    for (token,) in cur.execute("SELECT token FROM sesiones WHERE huella IS NULL").fetchall():
        con.execute("UPDATE sesiones SET huella = ? WHERE token = ?", (huella_token(token), token))
    # B6: en la base no se guarda el token de ninguna sesión, solo «~huella» (ver _clave_sesion). El orden importa: el
    # relleno de B19 reconoce por el token sin «~» las sesiones hechas aquí, así que tiene que verlas ANTES de
    # convertirlas (también en el PC, donde la tabla claves_nube no se usa para nada).
    _CLAVES_NUBE_LISTA = False          # se mira en ESTA base, aunque el proceso ya haya preparado otra
    _preparar_claves_nube(con)
    # La que ya volvió por la nube está dos veces: se queda la de «~huella». Ambas sentencias son idempotentes.
    con.execute("DELETE FROM sesiones WHERE token NOT LIKE '~%' AND '~' || huella IN (SELECT token FROM sesiones)")
    con.execute("UPDATE sesiones SET token = '~' || huella WHERE token NOT LIKE '~%' AND huella IS NOT NULL")
    cur.execute("""
        CREATE TABLE IF NOT EXISTS moviles (
            dispositivo_id TEXT PRIMARY KEY,
            modelo         TEXT NOT NULL DEFAULT '',
            usuario_id     INTEGER REFERENCES usuarios(id) ON DELETE SET NULL,
            visto          TEXT NOT NULL
        )
    """)
    # Altas previas de móviles por QR de un solo uso. Se guarda la HUELLA (SHA-256) del código, nunca el
    # código en claro. usuario_id NULL = «Nadie»: el móvil se da de alta sin adjudicarlo. Viaja a la nube.
    cur.execute("""
        CREATE TABLE IF NOT EXISTS altas_movil (
            huella         TEXT PRIMARY KEY,
            usuario_id     INTEGER REFERENCES usuarios(id) ON DELETE CASCADE,
            creado         TEXT NOT NULL,
            expira         TEXT NOT NULL,
            usado          TEXT,
            dispositivo_id TEXT
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS auditoria (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            fecha       TEXT    NOT NULL,
            usuario_id  INTEGER,
            usuario_nombre TEXT,
            tarea_id    INTEGER,
            accion      TEXT    NOT NULL,
            detalle     TEXT,
            FOREIGN KEY (usuario_id) REFERENCES usuarios(id)
        )
    """)
    # Ampliación del registro de cambios: de qué tipo es (categoría), sobre
    # qué (objeto), qué ha cambiado campo a campo (cambios, JSON
    # [{campo, antes, despues}]) y desde dónde (origen: «PC» o el móvil).
    for columna in ("categoria", "objeto", "cambios", "origen"):
        if columna not in _columnas(con, "auditoria"):
            cur.execute(f"ALTER TABLE auditoria ADD COLUMN {columna} TEXT")
    cur.execute("CREATE INDEX IF NOT EXISTS idx_auditoria_tarea ON auditoria(tarea_id)")
    cur.execute("CREATE INDEX IF NOT EXISTS idx_auditoria_fecha ON auditoria(fecha DESC)")

    cur.execute("""
        CREATE TABLE IF NOT EXISTS usuario_roles (
            usuario_id  INTEGER NOT NULL,
            rol         TEXT    NOT NULL,
            PRIMARY KEY (usuario_id, rol),
            FOREIGN KEY (usuario_id) REFERENCES usuarios(id) ON DELETE CASCADE
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS especialidades (
            id      INTEGER PRIMARY KEY AUTOINCREMENT,
            nombre  TEXT    NOT NULL UNIQUE COLLATE NOCASE
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS usuario_especialidades (
            usuario_id      INTEGER NOT NULL,
            especialidad_id INTEGER NOT NULL,
            PRIMARY KEY (usuario_id, especialidad_id),
            FOREIGN KEY (usuario_id) REFERENCES usuarios(id) ON DELETE CASCADE,
            FOREIGN KEY (especialidad_id) REFERENCES especialidades(id) ON DELETE CASCADE
        )
    """)
    # Migración: un técnico podía tener antes una única especialidad, guardada
    # en la columna especialidad_id de usuarios. Se traslada ese valor a la
    # nueva tabla muchos-a-muchos (usuario_especialidades) la primera vez que
    # se detecta, para no perder la asignación ya existente.
    if "especialidad_id" in _columnas(con, "usuarios"):
        cur.execute("""
            INSERT OR IGNORE INTO usuario_especialidades (usuario_id, especialidad_id)
            SELECT id, especialidad_id FROM usuarios WHERE especialidad_id IS NOT NULL
        """)
    # Migración: cada usuario que aún no tenga fila en usuario_roles recibe
    # su rol único de siempre como primer rol (así los usuarios ya existentes
    # no pierden permisos al pasar al modelo de varios roles por usuario).
    cur.execute("""
        INSERT OR IGNORE INTO usuario_roles (usuario_id, rol)
        SELECT id, rol FROM usuarios
        WHERE id NOT IN (SELECT usuario_id FROM usuario_roles)
    """)

    # --- columnas nuevas en tablas existentes ---
    if _tabla_existe(con, "tareas"):
        cols = _columnas(con, "tareas")
        if "usuario_id" not in cols:
            cur.execute("ALTER TABLE tareas ADD COLUMN usuario_id INTEGER")
        if "usuario_nombre" not in cols:
            cur.execute("ALTER TABLE tareas ADD COLUMN usuario_nombre TEXT")
        # Registros anteriores al sistema de usuarios
        cur.execute(
            "UPDATE tareas SET usuario_nombre = ? "
            "WHERE usuario_nombre IS NULL OR TRIM(usuario_nombre) = ''",
            (ETIQUETA_HISTORICO,),
        )
        cur.execute(
            "CREATE INDEX IF NOT EXISTS idx_tareas_usuario ON tareas(usuario_id)"
        )
        if "fecha_limite" not in cols:          # la que tenía el pendiente al completarlo
            cur.execute("ALTER TABLE tareas ADD COLUMN fecha_limite TEXT")
        if "pendiente_uuid" not in cols:        # el uuid del pendiente del que salió (para la cola de los móviles)
            cur.execute("ALTER TABLE tareas ADD COLUMN pendiente_uuid TEXT")

    if _tabla_existe(con, "pendientes"):
        cols = _columnas(con, "pendientes")
        if "asignado_a" not in cols:
            cur.execute("ALTER TABLE pendientes ADD COLUMN asignado_a INTEGER")
        if "asignado_nombre" not in cols:
            cur.execute("ALTER TABLE pendientes ADD COLUMN asignado_nombre TEXT")
        if "prioridad" not in cols:
            cur.execute("ALTER TABLE pendientes ADD COLUMN prioridad TEXT DEFAULT 'Media'")
        if "especialidad_id" not in cols:
            cur.execute("ALTER TABLE pendientes ADD COLUMN especialidad_id INTEGER")
        if "creado_por" not in cols:            # quién lo avisó (el operario ve los suyos)
            cur.execute("ALTER TABLE pendientes ADD COLUMN creado_por INTEGER")
        if "borrador" not in cols:              # trabajo empezado en el móvil: JSON con materiales, tiempo, etc.
            cur.execute("ALTER TABLE pendientes ADD COLUMN borrador TEXT")
        if "maquina_id" not in cols:            # máquina del trabajo en borrador (pasa a la tarea al completar)
            cur.execute("ALTER TABLE pendientes ADD COLUMN maquina_id INTEGER")
        if "estado" not in cols:                # estado de la orden (nucleo/ordenes.py)
            cur.execute("ALTER TABLE pendientes ADD COLUMN estado TEXT DEFAULT 'sin_empezar'")
        for columna in ("espera_motivo", "estado_desde", "fecha_limite"):
            if columna not in cols:
                cur.execute(f"ALTER TABLE pendientes ADD COLUMN {columna} TEXT")

    if _tabla_existe(con, "avisos_recurrentes"):
        cols = _columnas(con, "avisos_recurrentes")
        if "asignado_a" not in cols:
            cur.execute("ALTER TABLE avisos_recurrentes ADD COLUMN asignado_a INTEGER")
        if "asignado_nombre" not in cols:
            cur.execute("ALTER TABLE avisos_recurrentes ADD COLUMN asignado_nombre TEXT")
        if "especialidad_id" not in cols:
            cur.execute("ALTER TABLE avisos_recurrentes ADD COLUMN especialidad_id INTEGER")

    cols_usuarios = _columnas(con, "usuarios")
    if "especialidad_id" not in cols_usuarios:
        cur.execute("ALTER TABLE usuarios ADD COLUMN especialidad_id INTEGER")

    # --- admin inicial ---
    creado_admin = False
    total = cur.execute("SELECT COUNT(*) FROM usuarios").fetchone()[0]
    if total == 0:
        cur.execute(
            "INSERT INTO usuarios (login, nombre, password_hash, rol, activo, "
            "debe_cambiar, creado) VALUES (?, ?, ?, 'admin', 1, 1, ?)",
            ("admin", "Administrador", hash_password("admin"),
             datetime.now().isoformat(timespec="seconds")),
        )
        cur.execute("INSERT INTO usuario_roles (usuario_id, rol) VALUES (?, 'admin')", (cur.lastrowid,))
        creado_admin = True

    con.commit()
    con.close()
    return creado_admin


# ---------------------------------------------------------------- autenticación

_HASH_FALSO = None


def _hash_falso():
    """Hash de una contraseña al azar (se calcula una vez, al primer uso), para que un usuario que no existe tarde lo
    mismo en rechazarse que uno que sí."""
    global _HASH_FALSO
    if _HASH_FALSO is None:
        _HASH_FALSO = hash_password(secrets.token_urlsafe(24))
    return _HASH_FALSO


def autenticar(login, password):
    """Devuelve dict del usuario si las credenciales son válidas, si no None."""
    con = _conn()
    fila = con.execute(
        "SELECT * FROM usuarios WHERE login = ? COLLATE NOCASE", (login.strip(),)
    ).fetchone()

    if fila is None or not fila["activo"]:
        con.close()
        verificar_password(password, _hash_falso())     # mismo coste: no se averigua por el tiempo si existe
        return None
    if not verificar_password(password, fila["password_hash"]):
        con.close()
        return None
    if CLAVE_DE_SERIE_BLOQUEADA and hmac.compare_digest(password.encode("utf-8"), CLAVE_DE_SERIE.encode("utf-8")):
        con.close()
        return None

    ahora = datetime.now().isoformat(timespec="seconds")
    con.execute("UPDATE usuarios SET ultimo_acceso = ? WHERE id = ?", (ahora, fila["id"]))
    con.commit()
    usuario = _a_dict(fila, con)
    con.close()
    return usuario


def admin_de_serie():
    """Id del «admin» de serie si sigue activo y con la contraseña de serie (nadie lo ha reclamado), o None."""
    con = _conn()
    try:
        fila = con.execute("SELECT id, password_hash FROM usuarios WHERE login = 'admin' COLLATE NOCASE AND activo = 1"
                           ).fetchone()
    finally:
        con.close()
    return fila["id"] if fila and verificar_password(CLAVE_DE_SERIE, fila["password_hash"]) else None


def fijar_clave_de_cuenta(login, password):
    """B23 (solo en la nube): el dueño ha restablecido la contraseña de su cuenta de MantPro Cloud ([login] = su correo).
    El usuario de MantPro Web que entra con ese correo (el administrador que reclamó con la cuenta) pasa a tener esa
    misma contraseña y se cierran todas sus sesiones (web y móvil): quien conociera la vieja queda fuera. Devuelve True
    si había ese usuario y se ha cambiado."""
    login = (login or "").strip()
    if not login or error_clave(password, login):
        return False
    con = _conn()
    try:
        fila = con.execute("SELECT id FROM usuarios WHERE login = ? COLLATE NOCASE", (login,)).fetchone()
        if not fila:
            return False
        usuario_id = fila[0]
        con.execute("UPDATE usuarios SET password_hash = ?, debe_cambiar = 0 WHERE id = ?", (hash_password(password), usuario_id))
        con.execute("DELETE FROM sesiones WHERE usuario_id = ?", (usuario_id,))
        anotar_clave_nube(usuario_id, con)
        con.commit()
    finally:
        con.close()
    registrar_auditoria(usuario_id, None, "editar",
                        f"Contraseña restablecida desde la cuenta de MantPro Cloud «{login}»; se cierran sus sesiones",
                        "seguridad", objeto=f"Usuario «{login}»", origen=PREFIJO_WEB)
    return True


def reclamar_admin_de_serie(login, nombre, password):
    """En la nube: el dueño de la cuenta de MantPro Cloud (ya comprobada) se convierte en el primer administrador.
    Si la empresa tiene el «admin» de serie sin reclamar (llegó de un PC donde nadie cambió «admin»), pasa a ser suyo
    con login = [login] (su correo), su [nombre] y su [password]; si la empresa no tiene NINGÚN usuario (usa la nube
    sin PC), se crea así. Devuelve el usuario (dict) o None si ya hay usuarios y ningún admin de serie que reclamar,
    o si el login ya lo tiene otro usuario."""
    login, nombre = (login or "").strip(), (nombre or "").strip() or "Administrador"
    if not login or len(password or "") < minimo_clave():
        return None
    uid = admin_de_serie()
    con = _conn()
    try:
        if con.execute("SELECT 1 FROM usuarios WHERE login = ? COLLATE NOCASE AND id IS NOT ?", (login, uid)).fetchone():
            return None
        if uid is None:
            if con.execute("SELECT COUNT(*) FROM usuarios").fetchone()[0]:
                return None
        else:
            con.execute("UPDATE usuarios SET login = ?, nombre = ?, password_hash = ?, debe_cambiar = 0 WHERE id = ?",
                        (login, nombre, hash_password(password), uid))
            con.commit()
    finally:
        con.close()
    if uid is None:
        ok, _ = crear_usuario(login, nombre, password, roles=("admin",), debe_cambiar=False)
        if not ok:
            return None
    u = autenticar(login, password)
    if u:
        registrar_auditoria(u["id"], None, "editar", f"Primer administrador con la cuenta de MantPro Cloud: «{login}»",
                            "seguridad", objeto=f"Usuario «{login}»", origen=PREFIJO_WEB)
    return u


def obtener_roles(con, usuario_id):
    """Lista de roles asignados a un usuario (puede tener varios, p.ej. técnico y almacén)."""
    filas = con.execute(
        "SELECT rol FROM usuario_roles WHERE usuario_id = ? ORDER BY rol", (usuario_id,)
    ).fetchall()
    return [f["rol"] for f in filas]


def _a_dict(fila, con=None):
    roles = obtener_roles(con, fila["id"]) if con is not None else [fila["rol"]]
    especialidades = _especialidades_de_usuario(con, fila["id"]) if con is not None else []
    return {
        "id": fila["id"],
        "login": fila["login"],
        "nombre": fila["nombre"],
        "rol": fila["rol"],  # compat: rol principal (el primero usado antes del sistema multi-rol)
        "roles": roles,
        "activo": bool(fila["activo"]),
        "debe_cambiar": bool(fila["debe_cambiar"]),
        # Un técnico puede tener varias especialidades a la vez.
        "especialidad_ids": [e["id"] for e in especialidades],
        "especialidad_nombres": [e["nombre"] for e in especialidades],
    }


def _especialidades_de_usuario(con, usuario_id):
    filas = con.execute(
        "SELECT e.id, e.nombre FROM especialidades e "
        "JOIN usuario_especialidades ue ON ue.especialidad_id = e.id "
        "WHERE ue.usuario_id = ? ORDER BY e.nombre COLLATE NOCASE",
        (usuario_id,),
    ).fetchall()
    return [dict(f) for f in filas]


ROLES = ("admin", "tecnico", "almacen", "operario")
# Operario: solo avisa de trabajos pendientes (y ve los que ha avisado él). Va solo: con otro rol, cuenta el otro.
ROLES_COMPLETOS = ("admin", "tecnico", "almacen")


def roles_de(usuario):
    """Los roles de [usuario] (dict), con el rol antiguo si no tiene la lista."""
    return list(usuario.get("roles") or [usuario.get("rol")]) if usuario else []


def normalizar_roles(roles):
    """Los roles válidos de [roles], como las casillas del PC: administrador va solo, operario va solo (con otro
    rol, sobra) y sin ninguno, técnico."""
    roles = [r for r in ROLES if r in set(roles or ())]
    if "admin" in roles:
        return ["admin"]
    if "operario" in roles and len(roles) > 1:
        roles.remove("operario")
    return roles or ["tecnico"]


def es_operario(usuario=None):
    """¿Es [usuario] (o el de la sesión) SOLO operario? Solo puede avisar de pendientes y ver los suyos."""
    u = usuario or SESION_ACTUAL
    roles = roles_de(u)
    return bool(u) and "operario" in roles and not any(r in roles for r in ROLES_COMPLETOS)


def puede_avisar_pendientes(usuario=None):
    """True para quien puede dar de alta pendientes: administrador, técnico y operario."""
    u = usuario or SESION_ACTUAL
    roles = roles_de(u)
    return bool(u) and any(r in roles for r in ("admin", "tecnico", "operario"))


def es_admin(usuario=None):
    u = usuario or SESION_ACTUAL
    return bool(u) and "admin" in (u.get("roles") or [u.get("rol")])


def exigir_admin(usuario=None):
    """ValueError «solo_admin» si [usuario] (o el de la sesión) no es administrador. Importar, restaurar y cualquier
    exportación son solo de administradores (salvo las etiquetas QR de las máquinas). Quien no tenga sesión de PC
    (MantPro Web, API) tiene que pasar siempre su usuario. Un usuario vacío no es «el de la sesión»: se niega."""
    if (usuario is not None and not usuario) or not es_admin(usuario):
        raise ValueError("solo_admin")


def puede_gestionar_almacen(usuario=None):
    """True para admin y para el rol almacén: son quienes pueden dar de alta o
    editar artículos y registrar entradas/salidas de stock desde la app móvil."""
    u = usuario or SESION_ACTUAL
    roles = u.get("roles") or [u.get("rol")] if u else []
    return bool(u) and ("admin" in roles or "almacen" in roles)


def puede_hacer_trabajos(usuario=None):
    """True para admin y para el rol técnico: son quienes pueden crear, editar,
    completar o borrar trabajos y avisos desde la app móvil de mantenimiento."""
    u = usuario or SESION_ACTUAL
    roles = u.get("roles") or [u.get("rol")] if u else []
    return bool(u) and ("admin" in roles or "tecnico" in roles)


def es_solo_almacen(usuario=None):
    """¿Es [usuario] (o el de la sesión) de almacén y nada más? Solo usa el stock: ni trabajos, ni avisos, ni pendientes."""
    u = usuario or SESION_ACTUAL
    return bool(u) and puede_gestionar_almacen(u) and not puede_hacer_trabajos(u)


def asignacion_visible(usuario, asignado_id, especialidad_id):
    """La regla de avisos y pendientes (igual en PC, web y API): el administrador ve todo; el técnico, lo asignado a
    él y lo SIN asignar de alguna de sus especialidades o sin especialidad (nunca lo asignado a otro técnico);
    cualquier otro rol (almacén, operario) no ve ninguno. [usuario]: dict de sesión (None = el del PC)."""
    u = usuario or SESION_ACTUAL
    if es_admin(u):
        return True
    if not puede_hacer_trabajos(u):
        return False
    if asignado_id is not None:
        return asignado_id == u.get("id")
    return especialidad_id is None or especialidad_id in (u.get("especialidad_ids") or [])


def nombre_actual():
    """Nombre a estampar en los registros creados desde el escritorio."""
    return SESION_ACTUAL["nombre"] if SESION_ACTUAL else ETIQUETA_HISTORICO


def id_actual():
    return SESION_ACTUAL["id"] if SESION_ACTUAL else None


# ---------------------------------------------------------------- CRUD

def listar_usuarios(incluir_inactivos=True):
    con = _conn()
    sql = "SELECT * FROM usuarios"
    if not incluir_inactivos:
        sql += " WHERE activo = 1"
    sql += " ORDER BY activo DESC, nombre COLLATE NOCASE"
    filas = con.execute(sql).fetchall()
    resultado = [
        dict(_a_dict(f, con), ultimo_acceso=f["ultimo_acceso"], creado=f["creado"])
        for f in filas
    ]
    con.close()
    return resultado


def usuarios_para_quiosco():
    """Operarios activos (la lista «¿Quién eres?» de la tablet de MantPro Operarios): id, login y nombre. Ni
    contraseñas ni hashes: lo que se teclea en la tablet lo comprueba el servidor (/api/quiosco/comprobar)."""
    return [{"id": u["id"], "login": u["login"], "nombre": u["nombre"]} for u in candidatos_quiosco("avisar", todos=True)]


def candidatos_quiosco(para, usuario_id=0, login="", todos=False):
    """Usuarios activos cuya contraseña puede valer en la tablet: para «avisar», solo los operarios; para «cerrar», solo
    los administradores. Con [usuario_id] o [login], ese si cumple (si no, lista vacía). Sin ninguno de los dos, todos
    los administradores al cerrar y nadie al avisar (salvo [todos])."""
    regla = es_admin if para == "cerrar" else es_operario
    lista = [u for u in listar_usuarios(incluir_inactivos=False) if regla(u)]
    if usuario_id:
        return [u for u in lista if u["id"] == usuario_id]
    if login:
        return [u for u in lista if u["login"].lower() == login.lower()]
    return lista if todos or para == "cerrar" else []


def guardar_ultimo_usuario(login):
    """Recuerda el último login usado, para preseleccionarlo en el desplegable de acceso."""
    try:
        con = _conn()
        con.execute(
            "CREATE TABLE IF NOT EXISTS config (clave TEXT PRIMARY KEY, valor TEXT)")
        con.execute(
            "INSERT OR REPLACE INTO config (clave, valor) VALUES ('ultimo_usuario', ?)",
            (login,))
        con.commit()
        con.close()
    except sqlite3.Error:
        pass


def obtener_ultimo_usuario():
    """Devuelve el login recordado de la última sesión, o None si no hay ninguno."""
    try:
        con = _conn()
        fila = con.execute(
            "SELECT valor FROM config WHERE clave = 'ultimo_usuario'").fetchone()
        con.close()
        return fila["valor"] if fila else None
    except sqlite3.Error:
        return None


def _crear_usuario_sin_registro(login, nombre, password, roles=("tecnico",), debe_cambiar=True, especialidad_ids=None):
    """Devuelve (ok, mensaje). `roles` acepta uno o varios valores de ROLES
    (p.ej. un usuario puede ser a la vez "tecnico" y "almacen"). `especialidad_ids`
    acepta cero, una o varias especialidades a la vez."""
    login = (login or "").strip()
    nombre = (nombre or "").strip()
    if not login or not nombre:
        return False, "El usuario y el nombre son obligatorios."
    codigo = error_clave(password, login, roles)
    if codigo:
        return False, _mensaje_error_clave(codigo)
    roles = normalizar_roles(roles)
    rol_principal = "admin" if "admin" in roles else roles[0]

    con = _conn()
    try:
        cur = con.cursor()
        cur.execute(
            "INSERT INTO usuarios (login, nombre, password_hash, rol, activo, "
            "debe_cambiar, creado) VALUES (?, ?, ?, ?, 1, ?, ?)",
            (login, nombre, hash_password(password), rol_principal, int(debe_cambiar),
             datetime.now().isoformat(timespec="seconds")),
        )
        usuario_id = cur.lastrowid
        cur.executemany(
            "INSERT INTO usuario_roles (usuario_id, rol) VALUES (?, ?)",
            [(usuario_id, r) for r in roles],
        )
        establecer_especialidades_usuario(usuario_id, especialidad_ids, con=con)
        anotar_clave_nube(usuario_id, con)          # B19: puesta en la nube, ya ha pasado su política
        con.commit()
        return True, "Usuario creado."
    except sqlite3.IntegrityError:
        return False, "Ya existe un usuario con ese login."
    finally:
        con.close()


def _actualizar_usuario_sin_registro(usuario_id, nombre=None, roles=None, activo=None, especialidad_ids=None):
    """Si se indica `roles` (lista de valores de ROLES), sustituye por completo
    el conjunto de roles del usuario. `especialidad_ids` solo se toca si se pasa
    explícitamente (None es el valor por defecto que significa "no tocar"; pasa
    una lista, vacía o no, para sustituir el conjunto de especialidades)."""
    campos, valores = [], []
    if nombre is not None:
        campos.append("nombre = ?"); valores.append(nombre.strip())
    roles_validos = None
    if roles is not None:
        roles_validos = normalizar_roles(roles)
        rol_principal = "admin" if "admin" in roles_validos else roles_validos[0]
        campos.append("rol = ?"); valores.append(rol_principal)
    if activo is not None:
        campos.append("activo = ?"); valores.append(int(bool(activo)))
    if not campos and especialidad_ids is None:
        return False, "Nada que actualizar."

    con = _conn()
    # No permitir quedarse sin ningún admin activo
    deja_de_ser_admin = roles_validos is not None and "admin" not in roles_validos
    if (deja_de_ser_admin or activo is False) and _es_ultimo_admin(con, usuario_id):
        con.close()
        return False, "Debe quedar al menos un administrador activo."

    if campos:
        valores.append(usuario_id)
        con.execute(f"UPDATE usuarios SET {', '.join(campos)} WHERE id = ?", valores)
    if roles_validos is not None:
        # En la nube, quien deja de ser solo operario quizá tiene un PIN: se cierran sus sesiones y al volver a entrar
        # se le exige el mínimo de su rol nuevo
        if _POLITICA_NUBE and es_operario({"roles": _roles_en(con, usuario_id)}) \
                and not es_operario({"roles": roles_validos}):
            con.execute("DELETE FROM sesiones WHERE usuario_id = ?", (usuario_id,))
        con.execute("DELETE FROM usuario_roles WHERE usuario_id = ?", (usuario_id,))
        con.executemany(
            "INSERT INTO usuario_roles (usuario_id, rol) VALUES (?, ?)",
            [(usuario_id, r) for r in roles_validos],
        )
    if especialidad_ids is not None:
        establecer_especialidades_usuario(usuario_id, especialidad_ids, con=con)
    if activo is False:
        con.execute("DELETE FROM sesiones WHERE usuario_id = ?", (usuario_id,))
    con.commit()
    con.close()
    return True, "Usuario actualizado."


def _es_ultimo_admin(con, usuario_id):
    fila = con.execute("SELECT activo FROM usuarios WHERE id = ?", (usuario_id,)).fetchone()
    if not fila or not fila["activo"]:
        return False
    es_admin_actual = con.execute(
        "SELECT 1 FROM usuario_roles WHERE usuario_id = ? AND rol = 'admin'", (usuario_id,)
    ).fetchone()
    if not es_admin_actual:
        return False
    otros = con.execute(
        "SELECT COUNT(*) FROM usuario_roles ur JOIN usuarios u ON u.id = ur.usuario_id "
        "WHERE ur.rol = 'admin' AND u.activo = 1 AND u.id != ?",
        (usuario_id,),
    ).fetchone()[0]
    return otros == 0


def _cambiar_password_sin_registro(usuario_id, password_nueva, password_actual=None, forzar=False):
    """Si forzar=False exige la contraseña actual (cambio por el propio usuario)."""
    con = _conn()
    fila = con.execute("SELECT * FROM usuarios WHERE id = ?", (usuario_id,)).fetchone()
    if fila is None:
        con.close()
        return False, "Usuario no encontrado."
    codigo = error_clave(password_nueva, fila["login"], _roles_en(con, usuario_id))
    if codigo:
        con.close()
        return False, _mensaje_error_clave(codigo)
    if not forzar and not verificar_password(password_actual or "", fila["password_hash"]):
        con.close()
        return False, "La contraseña actual no es correcta."

    con.execute(
        "UPDATE usuarios SET password_hash = ?, debe_cambiar = ? WHERE id = ?",
        (hash_password(password_nueva), 1 if forzar else 0, usuario_id),
    )
    # Un cambio de contraseña invalida las sesiones móviles de ese usuario
    con.execute("DELETE FROM sesiones WHERE usuario_id = ?", (usuario_id,))
    anotar_clave_nube(usuario_id, con)              # B19: puesta en la nube, ya ha pasado su política
    con.commit()
    con.close()
    if SESION_ACTUAL and SESION_ACTUAL.get("id") == usuario_id:
        SESION_ACTUAL["debe_cambiar"] = bool(forzar)
    return True, "Contraseña actualizada."


def desactivar_usuario(usuario_id):
    """Baja lógica: nunca se borra, para no romper el histórico."""
    return actualizar_usuario(usuario_id, activo=False)


# ---------------------------------------------------------------- especialidades

def listar_especialidades():
    con = _conn()
    filas = con.execute("SELECT id, nombre FROM especialidades ORDER BY nombre COLLATE NOCASE").fetchall()
    con.close()
    return [dict(f) for f in filas]


def _crear_especialidad_sin_registro(nombre):
    """Devuelve (ok, mensaje_o_id)."""
    nombre = (nombre or "").strip()
    if not nombre:
        return False, "El nombre de la especialidad es obligatorio."
    con = _conn()
    try:
        cur = con.cursor()
        cur.execute("INSERT INTO especialidades (nombre) VALUES (?)", (nombre,))
        con.commit()
        return True, cur.lastrowid
    except sqlite3.IntegrityError:
        return False, "Ya existe una especialidad con ese nombre."
    finally:
        con.close()


def _renombrar_especialidad_sin_registro(especialidad_id, nombre_nuevo):
    nombre_nuevo = (nombre_nuevo or "").strip()
    if not nombre_nuevo:
        return False, "El nombre de la especialidad es obligatorio."
    con = _conn()
    try:
        con.execute("UPDATE especialidades SET nombre = ? WHERE id = ?", (nombre_nuevo, especialidad_id))
        con.commit()
        return True, "Especialidad actualizada."
    except sqlite3.IntegrityError:
        return False, "Ya existe una especialidad con ese nombre."
    finally:
        con.close()


def especialidades_de_usuario(usuario_id):
    """Especialidades (lista de dicts id/nombre) asignadas a un usuario."""
    con = _conn()
    resultado = _especialidades_de_usuario(con, usuario_id)
    con.close()
    return resultado


def establecer_especialidades_usuario(usuario_id, especialidad_ids, con=None):
    """Sustituye por completo el conjunto de especialidades de un usuario.
    Un técnico puede tener cero, una o varias a la vez."""
    cerrar = con is None
    if con is None:
        con = _conn()
    ids = sorted({int(e) for e in (especialidad_ids or [])})
    con.execute("DELETE FROM usuario_especialidades WHERE usuario_id = ?", (usuario_id,))
    if ids:
        con.executemany(
            "INSERT INTO usuario_especialidades (usuario_id, especialidad_id) VALUES (?, ?)",
            [(usuario_id, eid) for eid in ids],
        )
    if cerrar:
        con.commit()
        con.close()


def _borrar_especialidad_sin_registro(especialidad_id):
    """Borra la especialidad y desvincula a quien la tuviera asignada (usuarios,
    pendientes/trabajos y avisos recurrentes), en vez de dejar referencias rotas."""
    con = _conn()
    con.execute("DELETE FROM usuario_especialidades WHERE especialidad_id = ?", (especialidad_id,))
    if _tabla_existe(con, "pendientes"):
        con.execute("UPDATE pendientes SET especialidad_id = NULL WHERE especialidad_id = ?", (especialidad_id,))
    if _tabla_existe(con, "avisos_recurrentes"):
        con.execute("UPDATE avisos_recurrentes SET especialidad_id = NULL WHERE especialidad_id = ?", (especialidad_id,))
    con.execute("DELETE FROM especialidades WHERE id = ?", (especialidad_id,))
    con.commit()
    con.close()
    return True, "Especialidad eliminada."


# ---------------------------------------------------------------- sesiones (móvil)

def huella_token(token):
    """Huella SHA-256 (hexadecimal) del token de un móvil. Es irreversible: con ella se reconoce la sesión
    en otro PC (el móvil presenta el token, se calcula su huella y se compara), pero no se puede sacar el token."""
    return hashlib.sha256((token or "").encode("utf-8")).hexdigest()


def _clave_sesion(token):
    """Lo que se guarda en sesiones.token (y con lo que se indexa lo que hay en memoria): «~huella», nunca el token
    (B6), para que una copia de la base no sirva para entrar. Admite también un valor «~huella» ya guardado."""
    token = token or ""
    return token if token.startswith("~") else "~" + huella_token(token)


def crear_token(usuario_id, dispositivo=None, dispositivo_id=None, horas=None):
    """Abre una sesión y devuelve su token. [horas]: sesión de MantPro Web, que caduca tras esas horas sin uso
    (ver renovar_sesion_web) y no sustituye a otra (cada navegador es una sesión aparte, aunque se llamen igual)."""
    token = secrets.token_urlsafe(32)
    dispositivo_id = limpiar_dispositivo_id(dispositivo_id)
    if dispositivo_id:
        # En modo estricto, entrar (p. ej. un administrador) NO da de alta un móvil desconocido: solo lo
        # hace un QR de alta o el modo normal. La sesión se crea igual.
        con0 = _conn()
        conocido = con0.execute("SELECT 1 FROM moviles WHERE dispositivo_id = ?", (dispositivo_id,)).fetchone()
        con0.close()
        if conocido or not solo_moviles_dados_de_alta():
            registrar_movil(dispositivo_id, dispositivo)
    ahora = datetime.now()
    caduca = ahora + (timedelta(hours=horas) if horas else timedelta(days=dias_sesion()))
    con = _conn()
    if dispositivo and not horas:
        # Si ese mismo usuario ya tenía una sesión abierta desde el mismo
        # dispositivo (p. ej. reconecta el móvil tras cerrar/reinstalar la
        # app), la sustituimos en vez de dejarla acumulada como sesión suelta.
        con.execute(
            "DELETE FROM sesiones WHERE usuario_id = ? AND dispositivo = ?",
            (usuario_id, dispositivo),
        )
    con.execute(
        "INSERT INTO sesiones (token, usuario_id, dispositivo, creado, expira, dispositivo_id, huella) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (_clave_sesion(token), usuario_id, dispositivo or "",
         ahora.isoformat(timespec="seconds"), caduca.isoformat(timespec="seconds"),
         dispositivo_id, huella_token(token)),
    )
    if horas and es_operario({"roles": _roles_en(con, usuario_id)}):
        con.execute("UPDATE sesiones SET de_operario = 1 WHERE huella = ?", (huella_token(token),))
    con.commit()
    con.close()
    return token


def usuario_por_token(token):
    """Devuelve el usuario asociado al token, o None si no existe/expiró/está inactivo."""
    # Un token que empieza por «~» NUNCA vale: es lo que se guarda en lugar del token («~huella», ver _clave_sesion)
    # y la huella no es secreta. Los tokens reales no pueden empezar así.
    if not token or token.startswith("~"):
        return None
    con = _conn()
    # Por la huella: el token no se guarda en ningún sitio.
    fila = con.execute(
        "SELECT u.*, s.expira, s.token AS token_guardado, s.dispositivo AS sesion_dispositivo, "
        "s.de_operario AS sesion_de_operario FROM sesiones s "
        "JOIN usuarios u ON u.id = s.usuario_id WHERE s.huella = ?",
        (huella_token(token),),
    ).fetchone()
    if fila is None:
        con.close()
        return None
    if not fila["activo"] or fila["expira"] < datetime.now().isoformat(timespec="seconds"):
        con.execute("DELETE FROM sesiones WHERE token = ?", (fila["token_guardado"],))
        con.commit()
        con.close()
        return None
    # B19: en la nube, una sesión de móvil solo vale si la contraseña actual de su usuario se ha comprobado allí
    # (sin borrarla: es la misma que usa ese móvil contra el PC en la red local)
    if _POLITICA_NUBE and not es_sesion_web({"dispositivo": fila["sesion_dispositivo"]}) \
            and not _clave_comprobada_nube(con, fila["id"], fila["password_hash"]):
        con.close()
        return None
    # Lo mismo en la web: el cambio de rol puede llegar por la sincronización, sin cerrar la sesión
    if _POLITICA_NUBE and fila["sesion_de_operario"] and not es_operario({"roles": _roles_en(con, fila["id"])}):
        con.close()
        return None
    usuario = _a_dict(fila, con)
    con.close()
    return usuario


def revocar_token(token):
    """Cierra una sesión. [token]: el del cliente o el «~huella» que devuelve listar_sesiones."""
    con = _conn()
    con.execute("DELETE FROM sesiones WHERE token = ? OR huella = ?", (_clave_sesion(token), huella_token(token)))
    con.commit()
    con.close()


def listar_sesiones():
    """Todas las sesiones de dispositivos de todos los usuarios, con el estado calculado."""
    con = _conn()
    filas = con.execute(
        "SELECT s.token, s.dispositivo, s.creado, s.expira, s.ultimo_contacto, s.cifrada, s.dispositivo_id, "
        "u.id AS usuario_id, u.login, u.nombre, "
        "m.usuario_id AS adjudicado_id, ua.nombre AS adjudicado_nombre "
        "FROM sesiones s JOIN usuarios u ON u.id = s.usuario_id "
        "LEFT JOIN moviles m ON m.dispositivo_id = s.dispositivo_id AND s.dispositivo_id != '' "
        "LEFT JOIN usuarios ua ON ua.id = m.usuario_id "
        "ORDER BY s.creado DESC"
    ).fetchall()
    con.close()
    ahora = datetime.now().isoformat(timespec="seconds")
    sesiones = []
    for f in filas:
        d = dict(f)
        d["activa"] = d["expira"] >= ahora
        # La hora en memoria es la más reciente (la de la BD se guarda como
        # mucho una vez por minuto); la de la BD sirve tras reiniciar el PC.
        en_memoria = _ULTIMO_CONTACTO.get(d["token"])
        if en_memoria and (not d["ultimo_contacto"] or en_memoria.isoformat(timespec="seconds") > d["ultimo_contacto"]):
            d["ultimo_contacto"] = en_memoria.isoformat(timespec="seconds")
        d["en_linea"] = en_linea(d["token"], d["activa"])
        if d["token"] in _CIFRADA:
            d["cifrada"] = _CIFRADA[d["token"]]
        d["cifrada"] = None if d["cifrada"] is None else bool(d["cifrada"])
        sesiones.append(d)
    return sesiones


# El PC no puede preguntar a un móvil si está conectado (es el móvil quien
# llama al PC), así que se deduce del tiempo sin contacto. MantPro llama cada
# 5 s mientras está abierta y MantPro Stock cada 25 s, de modo que el margen se
# adapta al ritmo de cada sesión: el doble de su intervalo más largo reciente
# más 5 s de cortesía (MantPro ~15 s, MantPro Stock ~55 s), entre 15 y 90 s.
# Mientras no hay intervalos conocidos se usa SEGUNDOS_EN_LINEA. Además, las
# apps avisan al cerrarse o pasar a segundo plano (registrar_desconexion).
SEGUNDOS_EN_LINEA = 60
_MARGEN_MINIMO, _MARGEN_MAXIMO = 15, 90

# Todo lo de abajo va por _clave_sesion(token), que es lo que devuelve listar_sesiones.
# token -> datetime del último contacto. En memoria porque lo actualiza cada
# petición de los móviles; en la BD se guarda como mucho una vez por minuto.
_ULTIMO_CONTACTO = {}
_ULTIMA_ESCRITURA_CONTACTO = {}
_INTERVALOS = {}       # token -> últimos intervalos entre contactos (s)
_DESCONECTADO = {}     # token -> hora del aviso "me desconecto" de la app
_CIFRADA = {}          # token -> True/False: si su último contacto fue por HTTPS


def margen_en_linea(token):
    """Segundos sin contacto a partir de los cuales una sesión pasa a "Sin conexión"."""
    intervalos = _INTERVALOS.get(_clave_sesion(token))
    if not intervalos:
        return SEGUNDOS_EN_LINEA
    return min(_MARGEN_MAXIMO, max(_MARGEN_MINIMO, 2 * max(intervalos) + 5))


def en_linea(token, activa=True):
    """True si el móvil de esta sesión está conectado ahora mismo."""
    token = _clave_sesion(token)
    ultimo = _ULTIMO_CONTACTO.get(token)
    if not (activa and ultimo) or token in _DESCONECTADO:
        return False
    return (datetime.now() - ultimo).total_seconds() <= margen_en_linea(token)


def registrar_desconexion(token):
    """La app avisa de que se cierra o pasa a segundo plano: deja de estar en
    línea al momento, sin esperar al margen. Su siguiente contacto la vuelve
    a poner en línea."""
    if token:
        _DESCONECTADO[_clave_sesion(token)] = datetime.now()


def registrar_contacto(token, cifrada=None):
    """Anota que el móvil de esta sesión acaba de hablar con el servidor, y si
    lo ha hecho por la conexión cifrada. Lo llama el servidor de
    sincronización en cada petición con un token válido."""
    if not token:
        return
    ahora = datetime.now()
    huella, token = huella_token(token), _clave_sesion(token)
    cambio_conexion = cifrada is not None and _CIFRADA.get(token) != cifrada
    if cifrada is not None:
        _CIFRADA[token] = cifrada
    anterior = _ULTIMO_CONTACTO.get(token)
    if anterior is not None:
        hueco = (ahora - anterior).total_seconds()
        # Huecos largos = la app estuvo cerrada; no cuentan para su ritmo.
        if hueco <= 120:
            _INTERVALOS.setdefault(token, deque(maxlen=8)).append(hueco)
    _ULTIMO_CONTACTO[token] = ahora
    _DESCONECTADO.pop(token, None)
    ultima = _ULTIMA_ESCRITURA_CONTACTO.get(token)
    if ultima and (ahora - ultima).total_seconds() < 60 and not cambio_conexion:
        return
    _ULTIMA_ESCRITURA_CONTACTO[token] = ahora
    try:
        con = _conn()
        # Cada contacto renueva la sesión: caduca tras X días SIN conectar (las de MantPro Web no: caducan por
        # horas sin uso, ver renovar_sesion_web, aunque alguien use su token contra la API de los móviles)
        con.execute("UPDATE sesiones SET ultimo_contacto = ?, cifrada = COALESCE(?, cifrada), expira = ? "
                    "WHERE huella = ? AND COALESCE(dispositivo, '') NOT LIKE ?",
                    (ahora.isoformat(timespec="seconds"), None if cifrada is None else int(cifrada),
                     (ahora + timedelta(days=dias_sesion())).isoformat(timespec="seconds"), huella,
                     PREFIJO_WEB + "%"))
        con.commit()
        con.close()
    except sqlite3.Error:
        pass  # no es crítico: la hora en memoria sigue valiendo para "en línea"


def renovar_sesion_web(token, horas=HORAS_SESION_WEB):
    """El usuario de MantPro Web acaba de hacer algo: su sesión caduca [horas] después de AHORA (caducidad por
    inactividad). Se escribe como mucho una vez por minuto; lo que la web pide sola para refrescar la pantalla
    no debe llamar aquí, o una pestaña olvidada no caducaría nunca.
    Nunca pasa de DIAS_TOPE_SESION_WEB desde «creado» (B7), salvo en modo quiosco."""
    if not token or token.startswith("~"):
        return
    ahora = datetime.now()
    huella, token = huella_token(token), _clave_sesion(token)
    ultima = _ULTIMA_ESCRITURA_CONTACTO.get(token)
    if ultima and (ahora - ultima).total_seconds() < 60:
        return
    _ULTIMA_ESCRITURA_CONTACTO[token] = ahora
    nueva = (ahora + timedelta(hours=horas)).isoformat(timespec="seconds")
    try:
        con = _conn()
        # «creado» va en ISO (AAAA-MM-DDTHH:MM:SS), que strftime de SQLite entiende; si no lo entendiera, sin tope
        # antes que dejar la sesión con expira NULL.
        con.execute("UPDATE sesiones SET ultimo_contacto = ?, expira = CASE WHEN quiosco_admin IS NOT NULL THEN ? "
                    "ELSE MIN(?, COALESCE(strftime('%Y-%m-%dT%H:%M:%S', creado, ?), ?)) END "
                    "WHERE huella = ? AND expira >= ?",
                    (ahora.isoformat(timespec="seconds"), nueva, nueva, f"+{DIAS_TOPE_SESION_WEB} days", nueva,
                     huella, ahora.isoformat(timespec="seconds")))
        con.commit()
        con.close()
    except sqlite3.Error:
        pass  # no es crítico: como mucho la sesión caduca antes


def bloquear_quiosco(token, admin_id):
    """Pone la sesión web [token] en modo quiosco, a nombre del administrador [admin_id] (solo él la desbloquea).
    La caducidad de la sesión no cambia: caduca a las HORAS_SESION_WEB sin uso (renovar_sesion_web), y cada petición
    normal de la pantalla del quiosco la renueva. Lo que se pide solo (cabecera «HX-Trigger: refresco») no cuenta
    como uso, así que quien tenga el quiosco abierto con la página tiene que seguir pidiendo algo (MantPro Web lo hace
    con un latido de la propia pantalla). Si la sesión caduca, la fila se borra y con ella el bloqueo."""
    con = _conn()
    con.execute("UPDATE sesiones SET quiosco_admin = ? WHERE huella = ?", (admin_id, huella_token(token)))
    con.commit()
    con.close()


def desbloquear_quiosco(token):
    """Saca la sesión del modo quiosco. Para hacerlo el administrador acaba de poner su contraseña, así que el tope
    absoluto (DIAS_TOPE_SESION_WEB) vuelve a contar desde ahora: si no, un quiosco de semanas caducaría al momento."""
    con = _conn()
    con.execute("UPDATE sesiones SET quiosco_admin = NULL, creado = ? WHERE huella = ?",
                (datetime.now().isoformat(timespec="seconds"), huella_token(token)))
    con.commit()
    con.close()


def exigir_cambio_clave_sesion(token):
    """Marca la sesión web [token] para que cambie su contraseña (entró con una por debajo del mínimo de la nube)."""
    con = _conn()
    con.execute("UPDATE sesiones SET cambio_clave = 1 WHERE huella = ?", (huella_token(token),))
    con.commit()
    con.close()


def sesion_exige_cambio_clave(token):
    """True si la sesión [token] está marcada para cambiar su contraseña (la marca se va con la sesión: cambiar la
    contraseña cierra todas las sesiones del usuario)."""
    if not token or token.startswith("~"):
        return False
    con = _conn()
    fila = con.execute("SELECT cambio_clave FROM sesiones WHERE huella = ?", (huella_token(token),)).fetchone()
    con.close()
    return bool(fila and fila[0])


def quiosco_de(token):
    """Id del administrador que tiene la sesión [token] en modo quiosco, o None."""
    if not token or token.startswith("~"):
        return None
    con = _conn()
    fila = con.execute("SELECT quiosco_admin FROM sesiones WHERE huella = ?", (huella_token(token),)).fetchone()
    con.close()
    return fila[0] if fila and fila[0] is not None else None


def sesiones_sin_cifrar():
    """Sesiones activas cuyo móvil se conectó la última vez sin cifrar (una
    app anterior a la conexión cifrada): mientras haya alguna, conviene no
    desactivar la conexión sin cifrar."""
    return [s for s in listar_sesiones() if s["activa"] and s.get("cifrada") is False]


# Conexión sin cifrar (HTTP) desactivada: el PC solo atiende por HTTPS. Se
# guarda en la tabla config; en memoria para no leer la BD en cada petición.
_HTTP_DESACTIVADO = None


def http_desactivado():
    global _HTTP_DESACTIVADO
    if _HTTP_DESACTIVADO is None:
        try:
            con = _conn()
            fila = con.execute("SELECT valor FROM config WHERE clave = 'http_desactivado'").fetchone()
            con.close()
            _HTTP_DESACTIVADO = bool(fila) and fila[0] == "1"
        except sqlite3.Error:
            return False
    return _HTTP_DESACTIVADO


def fijar_http_desactivado(desactivado):
    global _HTTP_DESACTIVADO
    con = _conn()
    con.execute("CREATE TABLE IF NOT EXISTS config (clave TEXT PRIMARY KEY, valor TEXT)")
    con.execute("INSERT OR REPLACE INTO config (clave, valor) VALUES ('http_desactivado', ?)",
                ("1" if desactivado else "0",))
    con.commit()
    con.close()
    _HTTP_DESACTIVADO = bool(desactivado)


# ---------------------------------------------------------------- auditoría

# Quién hace la petición en el servidor de los móviles (cada petición va en
# su propio hilo): el servidor lo fija al validar el token, y así las
# funciones del núcleo apuntan en el registro al usuario y al móvil correctos
# en vez de al usuario con la sesión abierta en el PC.
_actor = threading.local()


def fijar_actor_peticion(usuario, dispositivo=None, origen=None):
    """[origen]: el texto del origen tal cual (MantPro Web pasa PREFIJO_WEB); si no, el del móvil."""
    _actor.usuario = usuario
    _actor.origen = origen or (f"📱 {dispositivo}" if dispositivo else "📱")


def limpiar_actor_peticion():
    _actor.usuario = None
    _actor.origen = None


def _actor_actual():
    """(usuario_id, origen) de quien hace el cambio ahora mismo."""
    u = getattr(_actor, "usuario", None)
    if u:
        return u.get("id"), getattr(_actor, "origen", None) or "📱"
    return id_actual(), "💻 PC"


def _texto(v):
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    if isinstance(v, (list, tuple, set)):
        return ", ".join(str(x) for x in v)
    return str(v)


def diferencias(antes, despues, etiquetas=None):
    """Cambios campo a campo entre dos dicts: [{campo, antes, despues}].
    [etiquetas] da el nombre legible de cada campo (y solo esos se miran)."""
    etiquetas = etiquetas or {k: k for k in set(antes or {}) | set(despues or {})}
    cambios = []
    for clave, nombre in etiquetas.items():
        a, d = _texto((antes or {}).get(clave)), _texto((despues or {}).get(clave))
        if a.strip() != d.strip():
            cambios.append({"campo": nombre, "antes": a[:2000], "despues": d[:2000]})
    return cambios


def registrar_auditoria(usuario_id, tarea_id, accion, detalle="", categoria="trabajos",
                        objeto="", cambios=None, origen=None):
    """Apunta un cambio en el registro (Herramientas → Registro de cambios).

    - accion: crear, editar, borrar, revertir, completar, descompletar,
      restaurar, importar, configurar…
    - categoria: trabajos, pendientes, avisos, usuarios, seguridad, almacen,
      maquinas, checklists, copias, configuracion.
    - objeto: a qué afecta, en texto («Compresor GA30», «usuario jperez»…).
    - cambios: [{campo, antes, despues}] (ver diferencias()).
    Si usuario_id u origen no se dan, se toman de quien hace la petición (el
    móvil, en el servidor) o del usuario con la sesión abierta en el PC."""
    try:
        actor_id, actor_origen = _actor_actual()
        if usuario_id is None:
            usuario_id = actor_id
        origen = origen or actor_origen
        con = _conn()
        nombre = ""
        if usuario_id:
            fila = con.execute("SELECT nombre FROM usuarios WHERE id = ?", (usuario_id,)).fetchone()
            nombre = fila["nombre"] if fila else ""
        con.execute(
            "INSERT INTO auditoria (fecha, usuario_id, usuario_nombre, tarea_id, accion, detalle, "
            "categoria, objeto, cambios, origen) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (datetime.now().isoformat(timespec="seconds"), usuario_id, nombre,
             tarea_id, accion, (detalle or "")[:2000], categoria, (objeto or "")[:300],
             json.dumps(cambios, ensure_ascii=False) if cambios else None, origen),
        )
        con.commit()
        con.close()
    except Exception as e:
        print(f"Error registrar_auditoria: {e}")


def auditar(categoria, accion, objeto="", detalle="", cambios=None, objeto_id=None):
    """Atajo para apuntar un cambio de quien lo hace ahora (PC o móvil). Si es
    una edición sin cambios reales, no apunta nada."""
    if accion == "editar" and cambios is not None and not cambios and not detalle:
        return
    registrar_auditoria(None, objeto_id, accion, detalle, categoria, objeto, cambios)


def obtener_auditoria(usuario_id=None, accion=None, tarea_id=None, limite=200, categoria=None,
                      texto=None, desde=None, hasta=None, desplazamiento=0):
    """Registros del registro de cambios, los más recientes primero. [desde] y
    [hasta] son fechas AAAA-MM-DD (incluidas); [texto] busca en el objeto, el
    detalle, los cambios y el usuario."""
    con = _conn()
    sql = "SELECT * FROM auditoria WHERE 1=1"
    params = []
    if usuario_id is not None:
        sql += " AND usuario_id = ?"; params.append(usuario_id)
    if accion is not None:
        sql += " AND accion = ?"; params.append(accion)
    if tarea_id is not None:
        sql += " AND tarea_id = ?"; params.append(tarea_id)
    if categoria is not None:
        # Los registros antiguos no tienen categoría: eran todos de trabajos
        sql += " AND COALESCE(categoria, 'trabajos') = ?"; params.append(categoria)
    if desde:
        sql += " AND fecha >= ?"; params.append(desde)
    if hasta:
        sql += " AND fecha < ?"; params.append(hasta + "T99")
    if texto:
        sql += (" AND (COALESCE(objeto,'') || ' ' || COALESCE(detalle,'') || ' ' || COALESCE(cambios,'')"
                " || ' ' || COALESCE(usuario_nombre,'')) LIKE ?")
        params.append(f"%{texto}%")
    sql += " ORDER BY id DESC LIMIT ? OFFSET ?"
    params += [limite, desplazamiento]
    filas = con.execute(sql, params).fetchall()
    con.close()
    resultado = []
    for f in filas:
        d = dict(f)
        d["categoria"] = d.get("categoria") or "trabajos"
        try:
            d["cambios"] = json.loads(d["cambios"]) if d.get("cambios") else []
        except ValueError:
            d["cambios"] = []
        resultado.append(d)
    return resultado

# ------------------------------------------- registro de cambios de usuarios
# Las funciones de gestión de usuarios y especialidades apuntan lo que cambian
# (sirven igual desde el PC que desde el servidor de los móviles).

_NOMBRES_ROL = {"admin": "Administrador", "tecnico": "Técnico", "almacen": "Almacén", "operario": "Operario"}
_ETIQUETAS_USUARIO = {"nombre": "Nombre", "roles": "Roles", "activo": "Activo", "especialidades": "Especialidades"}


def _foto_usuario(usuario_id):
    """Estado de un usuario para comparar antes y después de un cambio."""
    u = next((x for x in listar_usuarios() if x["id"] == usuario_id), None)
    if not u:
        return {}
    return {"login": u.get("login"), "nombre": u.get("nombre"),
            "roles": sorted(_NOMBRES_ROL.get(r, r) for r in (u.get("roles") or [])),
            "activo": "Sí" if u.get("activo") else "No",
            "especialidades": sorted(e["nombre"] for e in especialidades_de_usuario(usuario_id))}


def _objeto_usuario(foto):
    return f"{foto.get('nombre', '')} ({foto.get('login', '')})" if foto else ""


def crear_usuario(login, nombre, password, roles=("tecnico",), debe_cambiar=True, especialidad_ids=None):
    ok, mensaje = _crear_usuario_sin_registro(login, nombre, password, roles, debe_cambiar, especialidad_ids)
    if ok:
        u = next((x for x in listar_usuarios() if x["login"] == (login or "").strip()), None)
        foto = _foto_usuario(u["id"]) if u else {}
        auditar("usuarios", "crear", _objeto_usuario(foto),
                cambios=diferencias({}, foto, _ETIQUETAS_USUARIO), objeto_id=u["id"] if u else None)
    return ok, mensaje


def actualizar_usuario(usuario_id, nombre=None, roles=None, activo=None, especialidad_ids=None):
    antes = _foto_usuario(usuario_id)
    ok, mensaje = _actualizar_usuario_sin_registro(usuario_id, nombre, roles, activo, especialidad_ids)
    if ok:
        despues = _foto_usuario(usuario_id)
        accion = "desactivar" if antes.get("activo") == "Sí" and despues.get("activo") == "No" else \
                 "activar" if antes.get("activo") == "No" and despues.get("activo") == "Sí" else "editar"
        auditar("usuarios", accion, _objeto_usuario(despues),
                cambios=diferencias(antes, despues, _ETIQUETAS_USUARIO), objeto_id=usuario_id)
    return ok, mensaje


def cambiar_password(usuario_id, password_nueva, password_actual=None, forzar=False):
    ok, mensaje = _cambiar_password_sin_registro(usuario_id, password_nueva, password_actual, forzar)
    if ok:
        foto = _foto_usuario(usuario_id)
        auditar("usuarios", "contrasena", _objeto_usuario(foto),
                detalle=("Contraseña restablecida por un administrador (deberá cambiarla al entrar); se cierran sus sesiones"
                         if forzar else "Contraseña cambiada por el propio usuario; se cierran sus sesiones"),
                objeto_id=usuario_id)
    return ok, mensaje


def borrar_usuario(usuario_id):
    """Borra el usuario de la lista. Su nombre se conserva en los trabajos,
    movimientos de almacén, revisiones, lecturas de contadores y registro de
    cambios, porque todos guardan una copia del nombre (usuario_nombre) y no
    dependen de que la fila exista. Devuelve (ok, mensaje)."""
    if SESION_ACTUAL and SESION_ACTUAL.get("id") == usuario_id:
        return False, "No puedes borrar tu propio usuario."
    foto = _foto_usuario(usuario_id)
    if not foto:
        return False, "Usuario no encontrado."
    con = _conn()
    if _es_ultimo_admin(con, usuario_id):
        con.close()
        return False, "Debe quedar al menos un administrador activo."
    # Las claves foráneas no están activas en esta conexión: se limpia a mano.
    con.execute("DELETE FROM sesiones WHERE usuario_id = ?", (usuario_id,))
    con.execute("DELETE FROM usuario_roles WHERE usuario_id = ?", (usuario_id,))
    con.execute("DELETE FROM usuario_especialidades WHERE usuario_id = ?", (usuario_id,))
    try:   # qué sedes ve (nucleo/sedes.py); la tabla puede no existir aún en una base vieja
        con.execute("DELETE FROM usuario_sedes WHERE usuario_id = ?", (usuario_id,))
    except Exception:      # noqa: BLE001
        pass
    con.execute("UPDATE moviles SET usuario_id = NULL WHERE usuario_id = ?", (usuario_id,))
    con.execute("DELETE FROM usuarios WHERE id = ?", (usuario_id,))
    con.commit()
    con.close()
    auditar("usuarios", "borrar", _objeto_usuario(foto),
            cambios=diferencias(foto, {}, _ETIQUETAS_USUARIO), objeto_id=usuario_id)
    return True, "Usuario borrado."


def crear_especialidad(nombre):
    ok, resultado = _crear_especialidad_sin_registro(nombre)
    if ok:
        auditar("usuarios", "crear", f"Especialidad «{(nombre or '').strip()}»")
    return ok, resultado


def renombrar_especialidad(especialidad_id, nombre_nuevo):
    anterior = next((e["nombre"] for e in listar_especialidades() if e["id"] == especialidad_id), "")
    ok, mensaje = _renombrar_especialidad_sin_registro(especialidad_id, nombre_nuevo)
    if ok:
        auditar("usuarios", "editar", f"Especialidad «{(nombre_nuevo or '').strip()}»",
                cambios=diferencias({"n": anterior}, {"n": (nombre_nuevo or "").strip()}, {"n": "Nombre"}))
    return ok, mensaje


def borrar_especialidad(especialidad_id):
    anterior = next((e["nombre"] for e in listar_especialidades() if e["id"] == especialidad_id), "")
    resultado = _borrar_especialidad_sin_registro(especialidad_id)
    auditar("usuarios", "borrar", f"Especialidad «{anterior}»",
            detalle="Se quita a los usuarios, pendientes y avisos que la tenían")
    return resultado


def limpiar_dispositivo_id(valor):
    """Identificador del móvil tal como lo manda la app (letras, cifras y
    «-_.:»; hasta 64), o None si falta o no vale."""
    valor = (valor or "").strip() if isinstance(valor, str) else ""
    if not valor or len(valor) > 64 or not all(c.isalnum() or c in "-_.:" for c in valor):
        return None
    return valor


def registrar_movil(dispositivo_id, modelo=None):
    """Anota (o actualiza) que este móvil ha conectado. El modelo se guarda sin
    el « (Stock)» que MantPro Stock añade a su nombre, para que las dos apps del
    mismo teléfono lo llamen igual."""
    con = _conn()
    _registrar_movil_en(con, dispositivo_id, modelo)
    con.commit()
    con.close()


def _registrar_movil_en(con, dispositivo_id, modelo=None):
    """registrar_movil sobre una conexión abierta, sin confirmar (para hacerlo en la transacción de quien llama)."""
    modelo = (modelo or "").replace(" (Stock)", "").strip()[:120]
    con.execute(
        "INSERT INTO moviles (dispositivo_id, modelo, visto) VALUES (?, ?, ?) "
        "ON CONFLICT(dispositivo_id) DO UPDATE SET modelo = CASE WHEN excluded.modelo != '' "
        "THEN excluded.modelo ELSE moviles.modelo END, visto = excluded.visto",
        (dispositivo_id, modelo, datetime.now().isoformat(timespec="seconds")))


def listar_moviles_sin_sesion():
    """Móviles de `moviles` que no tienen ninguna sesión (dados de alta por QR y aún sin entrar, o con todas las
    sesiones revocadas): [{dispositivo_id, modelo, visto, adjudicado_id, adjudicado_nombre}]."""
    con = _conn()
    filas = con.execute(
        "SELECT m.dispositivo_id, m.modelo, m.visto, m.usuario_id AS adjudicado_id, ua.nombre AS adjudicado_nombre "
        "FROM moviles m LEFT JOIN usuarios ua ON ua.id = m.usuario_id "
        "WHERE NOT EXISTS (SELECT 1 FROM sesiones s WHERE s.dispositivo_id = m.dispositivo_id) "
        "ORDER BY m.visto DESC").fetchall()
    con.close()
    return [dict(f) for f in filas]


def movil_adjudicado(dispositivo_id):
    """{id, login, nombre} del técnico al que está adjudicado el móvil, o None
    si no lo está (o su usuario está dado de baja)."""
    dispositivo_id = limpiar_dispositivo_id(dispositivo_id)
    if not dispositivo_id:
        return None
    con = _conn()
    fila = con.execute(
        "SELECT u.id, u.login, u.nombre FROM moviles m JOIN usuarios u ON u.id = m.usuario_id "
        "WHERE m.dispositivo_id = ? AND u.activo = 1", (dispositivo_id,)).fetchone()
    con.close()
    return dict(fila) if fila else None


CLAVE_SOLO_MOVILES_ALTA = "solo_moviles_alta"   # ajuste de empresa (config compartida, viaja a la nube)
HORAS_VALIDEZ_ALTA = 24
_ALFABETO_ALTA = frozenset("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_")


def solo_moviles_dados_de_alta():
    """True si la empresa exige que el móvil esté dado de alta (modo estricto). Desactivado por defecto."""
    try:
        con = _conn()
        fila = con.execute("SELECT valor FROM config WHERE clave = ?", (CLAVE_SOLO_MOVILES_ALTA,)).fetchone()
        con.close()
        return bool(fila) and str(fila[0]) == "1"
    except Exception:
        # Si no se puede leer el ajuste, se falla CERRADO (modo estricto): el administrador entra igualmente
        logging.getLogger(__name__).exception("No se pudo leer el ajuste «solo móviles dados de alta»: se asume activado")
        return True


def fijar_solo_moviles_dados_de_alta(activo):
    """Activa o desactiva el modo estricto y lo apunta en el registro de cambios."""
    antes = solo_moviles_dados_de_alta()
    con = _conn()
    con.execute("INSERT OR REPLACE INTO config (clave, valor) VALUES (?, ?)",
                (CLAVE_SOLO_MOVILES_ALTA, "1" if activo else "0"))
    con.commit()
    con.close()
    if antes != bool(activo):
        auditar("seguridad", "configurar", "Solo pueden entrar los móviles dados de alta",
                cambios=[{"campo": "Solo pueden entrar los móviles dados de alta",
                          "antes": "Sí" if antes else "No", "despues": "Sí" if activo else "No"}])


def movil_permite_a(usuario, dispositivo_id):
    """(True, None) si [usuario] puede iniciar sesión en ese móvil, o
    (False, adjudicado) si está adjudicado a otro técnico. Los administradores
    pueden entrar en cualquiera (para probar o ayudar); un móvil sin
    adjudicar o que no manda identificador no restringe a nadie.
    Con el modo estricto (solo_moviles_dados_de_alta), un móvil que no está en
    `moviles` (o que no manda identificador) no deja entrar a nadie salvo a un
    administrador: devuelve (False, None) (adjudicado None = «no dado de alta»).
    OJO: el dispositivo_id lo envía el cliente y no es un secreto (cualquiera que lo conozca puede mandarlo):
    el modo estricto frena móviles ajenos, no a un atacante que ya conozca el identificador de uno dado de alta."""
    if es_admin(usuario):
        return True, None
    if solo_moviles_dados_de_alta():
        dispositivo = limpiar_dispositivo_id(dispositivo_id)
        if not dispositivo:
            return False, None
        con = _conn()
        conocido = con.execute("SELECT 1 FROM moviles WHERE dispositivo_id = ?", (dispositivo,)).fetchone()
        con.close()
        if not conocido:
            return False, None
    adjudicado = movil_adjudicado(dispositivo_id)
    if adjudicado is None or adjudicado["id"] == usuario["id"]:
        return True, None
    return False, adjudicado


def adjudicar_movil(dispositivo_id, usuario_id):
    """Adjudica el móvil a un técnico (usuario_id None: lo deja libre). Queda
    en el registro de cambios. Al adjudicarlo a alguien se CIERRAN las sesiones
    abiertas en ese móvil de cualquier otro usuario (administradores incluidos);
    las de ese técnico y las de otros móviles no se tocan. Al dejarlo libre no
    se cierra ninguna."""
    dispositivo_id = limpiar_dispositivo_id(dispositivo_id)
    if not dispositivo_id:
        return False
    con = _conn()
    fila = con.execute("SELECT modelo, usuario_id FROM moviles WHERE dispositivo_id = ?", (dispositivo_id,)).fetchone()
    if fila is None:
        con.close()
        return False
    def nombre(uid):
        u = con.execute("SELECT nombre FROM usuarios WHERE id = ?", (uid,)).fetchone() if uid else None
        return u[0] if u else ""
    antes, despues = nombre(fila["usuario_id"]), nombre(usuario_id)
    con.execute("UPDATE moviles SET usuario_id = ? WHERE dispositivo_id = ?", (usuario_id, dispositivo_id))
    if usuario_id is not None:
        con.execute("DELETE FROM sesiones WHERE dispositivo_id = ? AND usuario_id != ?", (dispositivo_id, usuario_id))
    con.commit()
    con.close()
    if antes != despues:
        auditar("seguridad", "configurar", fila["modelo"] or dispositivo_id,
                cambios=[{"campo": "Móvil adjudicado a", "antes": antes, "despues": despues}])
    return True


def quitar_movil(dispositivo_id):
    """Quita el móvil de los dados de alta: borra su fila de `moviles`, cierra TODAS sus sesiones y olvida los
    códigos de alta que usó (para que su QR no lo vuelva a dar de alta). Queda en el registro de cambios."""
    dispositivo_id = limpiar_dispositivo_id(dispositivo_id)
    if not dispositivo_id:
        return False
    con = _conn()
    fila = con.execute("SELECT modelo FROM moviles WHERE dispositivo_id = ?", (dispositivo_id,)).fetchone()
    if fila is None:
        con.close()
        return False
    con.execute("DELETE FROM sesiones WHERE dispositivo_id = ?", (dispositivo_id,))
    con.execute("DELETE FROM altas_movil WHERE dispositivo_id = ?", (dispositivo_id,))
    con.execute("DELETE FROM moviles WHERE dispositivo_id = ?", (dispositivo_id,))
    con.commit()
    con.close()
    auditar("seguridad", "borrar", fila["modelo"] or dispositivo_id,
            detalle="Móvil quitado de los dados de alta y sus sesiones cerradas")
    return True


# ---------------------------------------------------------------- alta previa de móviles por QR

def limpiar_codigo_alta(valor):
    """El código de alta tal como lo manda la app (letras, cifras, «-» y «_»; hasta 64), o None si no vale."""
    if not isinstance(valor, str):
        return None
    valor = valor.strip()
    if not valor or len(valor) > 64 or not all(c in _ALFABETO_ALTA for c in valor):
        return None
    return valor


def _ahora_utc():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def crear_alta_movil(usuario_id=None):
    """Crea un alta de móvil de un solo uso (válida 24 h) y devuelve el CÓDIGO EN CLARO (solo se guarda su huella).
    [usuario_id]: el técnico al que se adjudicará el móvil, o None («Nadie»: se da de alta sin adjudicar).
    Lanza ValueError si el usuario no existe o no está activo. De paso limpia las altas caducadas o usadas hace
    más de 7 días."""
    con = _conn()
    nombre = ""
    if usuario_id is not None:
        u = con.execute("SELECT nombre, activo FROM usuarios WHERE id = ?", (usuario_id,)).fetchone()
        if u is None or not u["activo"]:
            con.close()
            raise ValueError("no_existe")
        nombre = u["nombre"]
    ahora = datetime.now(timezone.utc)
    ahora_txt = ahora.strftime("%Y-%m-%dT%H:%M:%SZ")
    con.execute("DELETE FROM altas_movil WHERE (usado IS NULL AND expira < ?) OR (usado IS NOT NULL AND usado < ?)",
                (ahora_txt, (ahora - timedelta(days=7)).strftime("%Y-%m-%dT%H:%M:%SZ")))
    codigo = secrets.token_urlsafe(18)
    con.execute("INSERT INTO altas_movil (huella, usuario_id, creado, expira) VALUES (?, ?, ?, ?)",
                (huella_token(codigo), usuario_id, ahora_txt,
                 (ahora + timedelta(hours=HORAS_VALIDEZ_ALTA)).strftime("%Y-%m-%dT%H:%M:%SZ")))
    con.commit()
    con.close()
    auditar("seguridad", "crear", f"Alta de móvil para {nombre or 'nadie (sin adjudicar)'}",
            detalle="QR de un solo uso, caduca en 24 h")
    return codigo


def aplicar_alta_movil(codigo, dispositivo_id, modelo=None):
    """Aplica un código de alta al móvil [dispositivo_id]: lo da de alta, lo adjudica al técnico del alta (si lo
    hay; cierra las sesiones de otros en ese móvil) y marca el código como usado. Devuelve
    {"adjudicado": {id, login, nombre} o None si es un alta sin técnico}, o None si el código no vale (no existe,
    caducado, o ya lo usó OTRO móvil). Idempotente: el mismo móvil con el mismo código ya usado vuelve a recibir
    éxito (reintentos sin conexión).
    Limitación conocida (carrera PC↔nube): si el MISMO código se aplica en el PC y en la nube antes de que se
    sincronicen, ambos lo darán por bueno y quedarán dos móviles dados de alta. Exige que el QR se haya filtrado
    y que dos móviles lo usen en esa ventana; la sincronización posterior deja usado el código en ambos."""
    codigo = limpiar_codigo_alta(codigo)
    dispositivo_id = limpiar_dispositivo_id(dispositivo_id)
    if not codigo or not dispositivo_id:
        return None
    huella = huella_token(codigo)
    ahora = _ahora_utc()
    con = _conn()
    fila = con.execute("SELECT usuario_id, expira, usado, dispositivo_id FROM altas_movil WHERE huella = ?",
                       (huella,)).fetchone()
    if fila is None:
        con.close()
        return None
    if fila["usado"]:
        if fila["dispositivo_id"] != dispositivo_id:
            con.close()
            return None
        # Reintento del mismo móvil: se asegura de que sigue dado de alta (p. ej. si se quitó y se reintenta)
        if con.execute("SELECT 1 FROM moviles WHERE dispositivo_id = ?", (dispositivo_id,)).fetchone() is None:
            _registrar_movil_en(con, dispositivo_id, modelo)
            con.commit()
        con.close()
        return {"adjudicado": movil_adjudicado(dispositivo_id)}
    if fila["expira"] < ahora:
        con.close()
        return None
    # Reserva el código de forma atómica: si dos móviles llegan a la vez, solo uno lo consigue
    cur = con.execute("UPDATE altas_movil SET usado = ?, dispositivo_id = ? WHERE huella = ? AND usado IS NULL",
                      (ahora, dispositivo_id, huella))
    if cur.rowcount != 1:
        con.rollback()
        con.close()
        return None
    # El móvil se registra en la MISMA transacción que marca el código como usado
    _registrar_movil_en(con, dispositivo_id, modelo)
    con.commit()
    con.close()
    adjudicado = None
    if fila["usuario_id"] is not None:
        con = _conn()
        u = con.execute("SELECT activo FROM usuarios WHERE id = ?", (fila["usuario_id"],)).fetchone()
        con.close()
        if u is not None and u["activo"]:
            adjudicar_movil(dispositivo_id, fila["usuario_id"])
            adjudicado = movil_adjudicado(dispositivo_id)
    auditar("seguridad", "configurar", (modelo or "").replace(" (Stock)", "").strip() or dispositivo_id,
            detalle="Móvil dado de alta por QR" + (f" y adjudicado a {adjudicado['nombre']}" if adjudicado else ""))
    return {"adjudicado": adjudicado}


def dispositivo_id_de_token(token):
    try:
        con = _conn()
        fila = con.execute("SELECT dispositivo_id FROM sesiones WHERE huella = ?", (huella_token(token),)).fetchone()
        con.close()
        return (fila[0] or None) if fila else None
    except sqlite3.Error:
        return None


def dispositivo_de_token(token):
    """Modelo del móvil de una sesión («OPPO CPH2781»), o None."""
    try:
        con = _conn()
        fila = con.execute("SELECT dispositivo FROM sesiones WHERE huella = ?", (huella_token(token),)).fetchone()
        con.close()
        return fila[0] if fila else None
    except sqlite3.Error:
        return None
