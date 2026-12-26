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
almacen.py — Control de stock de material de almacén para MantPro.

Vive en una base de datos SQLite propia, independiente de la de los
trabajos de mantenimiento, para mantener ambos ámbitos desacoplados.

Modelo de ubicación (inspirado en la codificación de ubicaciones de
almacén Estantería-Balda-Sección, análogo a Aisle-Rack-Shelf-Bin):

    Estantería  -> Balda (numerada de abajo a arriba, empezando en 1;
                   la balda 0 representa el hueco en el suelo, si existe)
                -> Sección (subdivisión dentro de la balda)

Cada material se ubica en una sección concreta. El stock se modifica
únicamente a través de movimientos (entrada/salida), que quedan
registrados para trazabilidad.

Uso desde la interfaz (mantpro/interfaz/app.py):

    from mantpro.nucleo import almacen
    almacen.configurar_db(RUTA_DB_ALMACEN)
    almacen.inicializar()
"""

import re
from .conexion_bd import sqlite3, conectar

from . import nombres

RUTA_DB = "almacen.db"


def configurar_db(ruta):
    """Fija la ruta de la base de datos que usará este módulo."""
    global RUTA_DB
    RUTA_DB = ruta


def _conn():
    # timeout=20: igual que en main.py, para no dar "database is locked" cuando
    # el hilo del servidor Flask lee mientras el PC está escribiendo mucho
    # seguido (p. ej. al crear de golpe toda la estructura de un almacén).
    con = conectar(RUTA_DB, timeout=20)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    return con


def _columnas(con, tabla):
    try:
        return {fila["name"] for fila in con.execute(f"PRAGMA table_info({tabla})")}
    except sqlite3.Error:
        return set()


def inicializar():
    """Crea las tablas si no existen. Idempotente."""
    con = _conn()
    cur = con.cursor()
    cur.execute("""
        CREATE TABLE IF NOT EXISTS zonas (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            nombre TEXT NOT NULL
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS estanterias (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            nombre TEXT NOT NULL,
            tiene_hueco_suelo INTEGER NOT NULL DEFAULT 0,
            estilo_baldas TEXT NOT NULL DEFAULT 'numero',
            zona_id INTEGER REFERENCES zonas(id)
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS baldas (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            estanteria_id INTEGER NOT NULL REFERENCES estanterias(id) ON DELETE CASCADE,
            numero INTEGER NOT NULL
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS secciones (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            balda_id INTEGER NOT NULL REFERENCES baldas(id) ON DELETE CASCADE,
            nombre TEXT NOT NULL,
            implicita INTEGER NOT NULL DEFAULT 0
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS materiales (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            codigo TEXT,
            nombre TEXT NOT NULL,
            descripcion TEXT,
            unidad TEXT,
            stock_actual REAL NOT NULL DEFAULT 0,
            stock_minimo REAL NOT NULL DEFAULT 0,
            seccion_id INTEGER REFERENCES secciones(id) ON DELETE SET NULL,
            foto TEXT
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS movimientos (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            material_id INTEGER NOT NULL REFERENCES materiales(id) ON DELETE CASCADE,
            fecha TEXT NOT NULL,
            tipo TEXT NOT NULL,
            cantidad REAL NOT NULL,
            usuario_id INTEGER,
            usuario_nombre TEXT,
            motivo TEXT
        )
    """)

    # Repuestos de cada máquina: qué artículos lleva montados y cuántos. Las
    # máquinas viven en mantenimiento.db, así que maquina_id no puede ser una
    # clave ajena: al borrar una máquina se llama a borrar_repuestos_de_maquinas().
    cur.execute("""
        CREATE TABLE IF NOT EXISTS maquina_repuestos (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            maquina_id INTEGER NOT NULL,
            material_id INTEGER NOT NULL REFERENCES materiales(id) ON DELETE CASCADE,
            cantidad REAL NOT NULL DEFAULT 1,
            notas TEXT,
            UNIQUE (maquina_id, material_id)
        )
    """)
    cur.execute("CREATE INDEX IF NOT EXISTS idx_repuestos_material ON maquina_repuestos(material_id)")

    # --- columnas nuevas en tablas existentes ---
    if "estilo_baldas" not in _columnas(con, "estanterias"):
        cur.execute("ALTER TABLE estanterias ADD COLUMN estilo_baldas TEXT NOT NULL DEFAULT 'numero'")
    if "zona_id" not in _columnas(con, "estanterias"):
        cur.execute("ALTER TABLE estanterias ADD COLUMN zona_id INTEGER REFERENCES zonas(id)")
    if "implicita" not in _columnas(con, "secciones"):
        cur.execute("ALTER TABLE secciones ADD COLUMN implicita INTEGER NOT NULL DEFAULT 0")

    # --- migración: agrupar en una zona "Almacén" las estanterías que ya
    # existieran de antes de añadir el concepto de zonas (o cualquier
    # estantería que, por lo que sea, se quede sin zona asignada). ---
    huerfanas = cur.execute("SELECT COUNT(*) AS n FROM estanterias WHERE zona_id IS NULL").fetchone()["n"]
    if huerfanas:
        cols_zonas = _columnas(con, "zonas")   # al principio: del almacén principal (si ya hay almacenes)
        zona = cur.execute("SELECT id FROM zonas" + (" WHERE almacen_id IS NULL" if "almacen_id" in cols_zonas else "")
                           + " ORDER BY id LIMIT 1").fetchone()
        zona_id = zona["id"] if zona else cur.execute(
            "INSERT INTO zonas (nombre) VALUES ('Almacén')").lastrowid
        cur.execute("UPDATE estanterias SET zona_id=? WHERE zona_id IS NULL", (zona_id,))

    # Varios almacenes (nucleo/almacenes.py): tabla, almacen_id en materiales y zonas, almacén principal
    from . import almacenes
    almacenes.inicializar(con)

    con.commit()
    con.close()


# ---------------------------------------------------------------------- zonas

def crear_zona(nombre, almacen_id=None):
    """Crea una zona de almacén (espacio físico que agrupa estanterías) en [almacen_id]
    (None = el principal)."""
    from . import almacenes
    con = _conn()
    cur = con.cursor()
    cur.execute("INSERT INTO zonas (nombre, almacen_id) VALUES (?, ?)", (nombre, almacenes.guardable(almacen_id)))
    zona_id = cur.lastrowid
    con.commit()
    con.close()
    return zona_id


def listar_zonas(almacen_ids=None):
    """Zonas de [almacen_ids] (un id, una lista o None = de todos los almacenes)."""
    from . import almacenes
    con = _conn()
    zonas = sorted(
        (dict(row) for row in con.execute("SELECT * FROM zonas WHERE " + almacenes.condicion(almacen_ids))),
        key=lambda z: _clave_orden_natural(z["nombre"]))
    con.close()
    return zonas


def renombrar_zona(zona_id, nombre):
    con = _conn()
    con.execute("UPDATE zonas SET nombre=? WHERE id=?", (nombre, zona_id))
    con.commit()
    con.close()


def zona_estanterias(zona_id):
    """Ids de las estanterías que pertenecen a una zona."""
    con = _conn()
    ids = [r["id"] for r in con.execute("SELECT id FROM estanterias WHERE zona_id=?", (zona_id,))]
    con.close()
    return ids


def eliminar_zona(zona_id, forzar=False):
    """Borra una zona. Si contiene estanterías:
    - Sin `forzar`, no borra nada y devuelve (False, "contiene_estanterias"),
      para que la interfaz pueda avisar de que esas estanterías (y toda su
      estructura) se eliminarán también antes de pedir confirmación.
    - Con `forzar=True`, borra primero cada estantería de la zona (lo que a su
      vez falla, igual que al borrarlas una a una, si alguna todavía tiene
      material ubicado dentro).
    Devuelve (True, None) si se ha borrado, o (False, motivo) si no."""
    ids_est = zona_estanterias(zona_id)
    if ids_est and not forzar:
        return False, "contiene_estanterias"
    for estanteria_id in ids_est:
        ok, error = eliminar_estanteria(estanteria_id)
        if not ok:
            return False, error
    con = _conn()
    con.execute("DELETE FROM zonas WHERE id=?", (zona_id,))
    con.commit()
    con.close()
    return True, None


# ---------------------------------------------------------------- estructura

def _letra_seccion(indice):
    """Convierte un índice (1, 2, 3...) en letras estilo columnas de hoja de
    cálculo: A, B, ..., Z, AA, AB... para no limitar a 26 secciones por balda."""
    letras = ""
    while indice > 0:
        indice, resto = divmod(indice - 1, 26)
        letras = chr(ord('A') + resto) + letras
    return letras


def texto_balda(numero, estilo_baldas="numero"):
    """Texto identificativo de una balda (sin el prefijo "Balda"/"Suelo": eso lo
    añade cada interfaz en su propio idioma). La balda 0 (hueco de suelo) no
    tiene número visible, así que se devuelve como cadena vacía."""
    if numero == 0:
        return ""
    return _letra_seccion(numero) if estilo_baldas == "letra" else str(numero)


def crear_estanteria(nombre, num_baldas, tiene_hueco_suelo, num_secciones=0,
                      estilo_baldas="numero", estilo_secciones="letra", zona_id=None):
    """Crea una estantería con sus baldas (numeradas internamente de 1 a
    num_baldas, de abajo a arriba; ese número interno se usa siempre para
    ordenar, aunque en pantalla se muestre como letra si estilo_baldas="letra").
    Si tiene_hueco_suelo, añade también la balda 0.
    Si num_secciones > 0, crea esa cantidad de secciones ("Sección A"/"Sección 1"...
    según estilo_secciones) en cada balda creada.
    zona_id indica en qué zona (espacio físico del almacén) queda ubicada."""
    con = _conn()
    cur = con.cursor()
    cur.execute("INSERT INTO estanterias (nombre, tiene_hueco_suelo, estilo_baldas, zona_id) VALUES (?, ?, ?, ?)",
                (nombre, 1 if tiene_hueco_suelo else 0, estilo_baldas, zona_id))
    estanteria_id = cur.lastrowid

    def _crear_balda(numero):
        cur.execute("INSERT INTO baldas (estanteria_id, numero) VALUES (?, ?)", (estanteria_id, numero))
        balda_id = cur.lastrowid
        for i in range(1, int(num_secciones) + 1):
            etiqueta = _letra_seccion(i) if estilo_secciones == "letra" else str(i)
            cur.execute("INSERT INTO secciones (balda_id, nombre) VALUES (?, ?)",
                        (balda_id, f"Sección {etiqueta}"))

    if tiene_hueco_suelo:
        _crear_balda(0)
    for numero in range(1, int(num_baldas) + 1):
        _crear_balda(numero)
    con.commit()
    con.close()
    return estanteria_id


def eliminar_estanteria(estanteria_id):
    """Borra la estantería y su estructura. Falla si contiene material ubicado."""
    if _estanteria_tiene_material(estanteria_id):
        return False, "no_vacio"
    con = _conn()
    con.execute("DELETE FROM estanterias WHERE id=?", (estanteria_id,))
    con.commit()
    con.close()
    return True, None


def renombrar_estanteria(estanteria_id, nombre):
    """Cambia el nombre de una estantería ya creada."""
    con = _conn()
    con.execute("UPDATE estanterias SET nombre=? WHERE id=?", (nombre, estanteria_id))
    con.commit()
    con.close()


def editar_estanteria(estanteria_id, nombre, num_baldas, tiene_hueco_suelo, num_secciones=0,
                       estilo_baldas="numero", estilo_secciones="letra"):
    """Aplica en bloque, sobre una estantería ya creada, los mismos campos que se
    piden al crearla (mismo diálogo reutilizado en modo edición):
    - Renombra y cambia el estilo de numeración de las baldas.
    - Si tiene_hueco_suelo pasa a True y no lo tenía, añade el hueco de suelo; si
      pasa a False y lo tenía, lo borra (si está vacío; si tiene material, se deja
      como estaba).
    - Si num_baldas es mayor que las baldas normales (numero>0) que ya tiene, añade
      las que falten (continuando la numeración) y les crea num_secciones secciones
      nuevas con estilo_secciones. Si es menor, borra las de numeración más alta
      hasta llegar a esa cantidad, parando en la primera que tenga material ubicado.
    Devuelve el número de baldas que no se han podido borrar por no estar vacías."""
    renombrar_estanteria(estanteria_id, nombre)
    cambiar_estilo_baldas(estanteria_id, estilo_baldas)

    con = _conn()
    tenia_suelo = con.execute(
        "SELECT 1 FROM baldas WHERE estanteria_id=? AND numero=0", (estanteria_id,)).fetchone() is not None
    baldas_normales = [dict(r) for r in con.execute(
        "SELECT id, numero FROM baldas WHERE estanteria_id=? AND numero>0 ORDER BY numero", (estanteria_id,))]
    con.close()

    if tiene_hueco_suelo and not tenia_suelo:
        anadir_hueco_suelo(estanteria_id)
    elif not tiene_hueco_suelo and tenia_suelo:
        con = _conn()
        fila = con.execute("SELECT id FROM baldas WHERE estanteria_id=? AND numero=0", (estanteria_id,)).fetchone()
        con.close()
        if fila:
            eliminar_balda(fila["id"])

    actuales = len(baldas_normales)
    baldas_no_borradas = 0
    if num_baldas > actuales:
        for _ in range(int(num_baldas) - actuales):
            nueva_balda_id = anadir_balda(estanteria_id)
            crear_secciones_iniciales(nueva_balda_id, num_secciones, estilo_secciones)
    elif num_baldas < actuales:
        for balda in reversed(baldas_normales[int(num_baldas):]):
            ok, _ = eliminar_balda(balda["id"])
            if not ok:
                baldas_no_borradas += 1
                break
    return baldas_no_borradas


def _estanteria_tiene_material(estanteria_id):
    con = _conn()
    fila = con.execute("""
        SELECT COUNT(*) AS n FROM materiales m
        JOIN secciones s ON m.seccion_id = s.id
        JOIN baldas b ON s.balda_id = b.id
        WHERE b.estanteria_id = ?
    """, (estanteria_id,)).fetchone()
    con.close()
    return fila["n"] > 0


def anadir_balda(estanteria_id):
    """Añade una balda nueva por encima de las existentes (no reinicia numeración).
    Devuelve el id de la balda creada."""
    con = _conn()
    cur = con.cursor()
    fila = cur.execute(
        "SELECT MAX(numero) AS maximo FROM baldas WHERE estanteria_id=? AND numero > 0",
        (estanteria_id,)).fetchone()
    siguiente = (fila["maximo"] or 0) + 1
    cur.execute("INSERT INTO baldas (estanteria_id, numero) VALUES (?, ?)", (estanteria_id, siguiente))
    balda_id = cur.lastrowid
    con.commit()
    con.close()
    return balda_id


def crear_secciones_iniciales(balda_id, num_secciones, estilo_secciones):
    """Crea num_secciones secciones nuevas ("Sección A"/"Sección 1"... según
    estilo_secciones) en una balda que todavía no tiene ninguna, igual que hace
    crear_estanteria() para las baldas creadas junto con la estantería."""
    if int(num_secciones) <= 0:
        return
    con = _conn()
    for i in range(1, int(num_secciones) + 1):
        etiqueta = _letra_seccion(i) if estilo_secciones == "letra" else str(i)
        con.execute("INSERT INTO secciones (balda_id, nombre) VALUES (?, ?)",
                    (balda_id, f"Sección {etiqueta}"))
    con.commit()
    con.close()


def eliminar_balda(balda_id):
    """Borra una balda (y sus secciones). Falla si contiene material ubicado."""
    if _balda_tiene_material(balda_id):
        return False, "no_vacio"
    con = _conn()
    fila = con.execute("SELECT estanteria_id, numero FROM baldas WHERE id=?", (balda_id,)).fetchone()
    con.execute("DELETE FROM baldas WHERE id=?", (balda_id,))
    if fila is not None and fila["numero"] == 0:
        con.execute("UPDATE estanterias SET tiene_hueco_suelo=0 WHERE id=?", (fila["estanteria_id"],))
    con.commit()
    con.close()
    return True, None


def anadir_hueco_suelo(estanteria_id):
    """Añade la balda 0 (hueco de suelo) a una estantería si todavía no la
    tiene. Devuelve True si la ha creado, False si ya existía (no hace nada)."""
    con = _conn()
    existe = con.execute(
        "SELECT 1 FROM baldas WHERE estanteria_id=? AND numero=0", (estanteria_id,)).fetchone()
    if existe:
        con.close()
        return False
    con.execute("INSERT INTO baldas (estanteria_id, numero) VALUES (?, 0)", (estanteria_id,))
    con.execute("UPDATE estanterias SET tiene_hueco_suelo=1 WHERE id=?", (estanteria_id,))
    con.commit()
    con.close()
    return True


def cambiar_estilo_baldas(estanteria_id, estilo):
    """Cambia cómo se muestra el número de balda de una estantería: 'numero' o 'letra'."""
    con = _conn()
    con.execute("UPDATE estanterias SET estilo_baldas=? WHERE id=?", (estilo, estanteria_id))
    con.commit()
    con.close()


def _balda_tiene_material(balda_id):
    con = _conn()
    fila = con.execute("""
        SELECT COUNT(*) AS n FROM materiales m
        JOIN secciones s ON m.seccion_id = s.id
        WHERE s.balda_id = ?
    """, (balda_id,)).fetchone()
    con.close()
    return fila["n"] > 0


def crear_seccion(balda_id, nombre, implicita=False):
    """Crea una sección. Si `implicita` es True se marca como creada
    automáticamente al ubicar un material sin elegir sección explícita (ver
    seccion_para_balda): no aparece como una sección más en los árboles de
    estructura ni en la ubicación del material, y se borra sola en cuanto se
    queda sin material (ver _borrar_seccion_si_implicita_y_vacia). Si se crea
    una sección normal (implicita=False) en una balda que ya tenía una
    implícita, esta deja de estar oculta: al haber ahora una organización
    explícita en esa balda tiene sentido que se vean las dos."""
    con = _conn()
    cur = con.cursor()
    if not implicita:
        cur.execute("UPDATE secciones SET implicita=0 WHERE balda_id=? AND implicita=1", (balda_id,))
    cur.execute("INSERT INTO secciones (balda_id, nombre, implicita) VALUES (?, ?, ?)",
                (balda_id, nombre, 1 if implicita else 0))
    seccion_id = cur.lastrowid
    con.commit()
    con.close()
    return seccion_id


def seccion_para_balda(balda_id):
    """Para poder ubicar un material directamente en una balda o un hueco de
    suelo sin tener que crear antes una sección desde el escritorio (p. ej. al
    añadir un artículo desde el móvil dejando pulsado sobre la balda): si ya
    tiene una sección implícita (creada de la misma forma anteriormente), la
    reutiliza; si no, crea una nueva marcada como implícita y devuelve su id.
    El material sigue quedando ubicado en una sección concreta, solo que se
    crea de forma transparente y no se muestra como tal."""
    con = _conn()
    fila = con.execute(
        "SELECT id FROM secciones WHERE balda_id=? AND implicita=1 ORDER BY id LIMIT 1", (balda_id,)).fetchone()
    con.close()
    if fila:
        return fila["id"]
    return crear_seccion(balda_id, "Sección A", implicita=True)


def _borrar_seccion_si_implicita_y_vacia(con, seccion_id):
    """Si `seccion_id` es una sección implícita que se ha quedado sin
    material, la borra: no tiene sentido dejar un hueco vacío en el árbol por
    una sección que el usuario nunca llegó a crear a propósito."""
    if not seccion_id:
        return
    fila = con.execute("SELECT implicita FROM secciones WHERE id=?", (seccion_id,)).fetchone()
    if fila is None or not fila["implicita"]:
        return
    quedan = con.execute(
        "SELECT COUNT(*) AS n FROM materiales WHERE seccion_id=?", (seccion_id,)).fetchone()["n"]
    if quedan == 0:
        con.execute("DELETE FROM secciones WHERE id=?", (seccion_id,))


def eliminar_seccion(seccion_id):
    """Borra una sección. Falla si contiene material ubicado."""
    con = _conn()
    fila = con.execute("SELECT COUNT(*) AS n FROM materiales WHERE seccion_id=?", (seccion_id,)).fetchone()
    if fila["n"] > 0:
        con.close()
        return False, "no_vacio"
    con.execute("DELETE FROM secciones WHERE id=?", (seccion_id,))
    con.commit()
    con.close()
    return True, None


def _clave_orden_natural(nombre):
    """Trocea el nombre en fragmentos de texto y número para poder ordenar
    '1, 2, 3, ..., 10, 11' en vez del orden alfabético '1, 10, 11, 2, 3...'."""
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r'(\d+)', nombre or "")]


def almacen_de_seccion(seccion_id):
    """Almacén (efectivo) en el que está una sección, o None si no existe."""
    from . import almacenes
    con = _conn()
    fila = con.execute("""
        SELECT z.almacen_id FROM secciones s JOIN baldas b ON s.balda_id = b.id
        JOIN estanterias e ON b.estanteria_id = e.id JOIN zonas z ON e.zona_id = z.id
        WHERE s.id = ?""", (seccion_id,)).fetchone()
    con.close()
    return almacenes.efectivo(fila[0]) if fila else None


def almacen_de_balda(balda_id):
    """Almacén (efectivo) en el que está una balda, o None si no existe."""
    from . import almacenes
    con = _conn()
    fila = con.execute("""
        SELECT z.almacen_id FROM baldas b JOIN estanterias e ON b.estanteria_id = e.id
        JOIN zonas z ON e.zona_id = z.id WHERE b.id = ?""", (balda_id,)).fetchone()
    con.close()
    return almacenes.efectivo(fila[0]) if fila else None


def listar_estructura(zona_id=None, almacen_ids=None):
    """Devuelve la estructura completa anidada:
    [{id, nombre, tiene_hueco_suelo, zona_id, baldas: [{id, numero, secciones: [{id, nombre}, ...]}, ...]}, ...]
    Las baldas se devuelven ordenadas de arriba hacia abajo (más intuitivo visualmente),
    dejando la balda 0 (hueco de suelo) siempre al final.
    Si se indica zona_id, solo devuelve las estanterías de esa zona."""
    from . import almacenes
    con = _conn()
    if zona_id is not None:
        filas = con.execute("SELECT * FROM estanterias WHERE zona_id=?", (zona_id,))
    elif almacen_ids is not None:
        filas = con.execute("SELECT * FROM estanterias WHERE zona_id IN (SELECT id FROM zonas WHERE "
                            + almacenes.condicion(almacen_ids) + ")")
    else:
        filas = con.execute("SELECT * FROM estanterias")
    estanterias = sorted(
        (dict(row) for row in filas),
        key=lambda e: _clave_orden_natural(e["nombre"]))
    for est in estanterias:
        baldas = [dict(row) for row in con.execute(
            "SELECT * FROM baldas WHERE estanteria_id=? ORDER BY numero DESC", (est["id"],))]
        for balda in baldas:
            balda["secciones"] = [dict(row) for row in con.execute(
                "SELECT * FROM secciones WHERE balda_id=? ORDER BY nombre", (balda["id"],))]
        est["baldas"] = baldas
    con.close()
    return estanterias


def obtener_ubicacion_texto(seccion_id, formato_balda="Balda {n}", texto_suelo="Suelo"):
    """Devuelve una cadena tipo 'Estantería A > Balda 2 > Sección B' para una
    sección. Si la sección es implícita (el material se ubicó directamente en
    la balda, sin elegir sección) se omite ese último tramo, ya que para el
    usuario el material está "en la balda", no en una sección con nombre."""
    if not seccion_id:
        return ""
    con = _conn()
    fila = con.execute("""
        SELECT e.nombre AS estanteria, e.estilo_baldas AS estilo_baldas, b.numero AS balda,
               s.nombre AS seccion, s.implicita AS implicita
        FROM secciones s
        JOIN baldas b ON s.balda_id = b.id
        JOIN estanterias e ON b.estanteria_id = e.id
        WHERE s.id = ?
    """, (seccion_id,)).fetchone()
    con.close()
    if not fila:
        return ""
    nombre_balda = texto_suelo if fila["balda"] == 0 else formato_balda.format(n=texto_balda(fila['balda'], fila['estilo_baldas']))
    ubicacion = f"{fila['estanteria']} > {nombre_balda}"
    if not fila["implicita"]:
        ubicacion += f" > {fila['seccion']}"
    return ubicacion


# ---------------------------------------------------------------- materiales

def _crear_material_sin_registro(codigo, nombre, descripcion, unidad, stock_minimo, seccion_id, foto,
                                stock_inicial=0, usuario_id=None, usuario_nombre=None, almacen_id=None):
    from . import almacenes
    if seccion_id:   # ubicado: está en el almacén de su ubicación
        almacen_id = almacen_de_seccion(seccion_id) or almacen_id
    con = _conn()
    cur = con.cursor()
    cur.execute("""
        INSERT INTO materiales (codigo, nombre, descripcion, unidad, stock_actual, stock_minimo, seccion_id, foto, almacen_id)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (codigo, nombre, descripcion, unidad, 0, stock_minimo, seccion_id, foto, almacenes.guardable(almacen_id)))
    material_id = cur.lastrowid
    con.commit()
    con.close()
    if stock_inicial and float(stock_inicial) > 0:
        registrar_movimiento(material_id, "entrada", float(stock_inicial),
                              usuario_id, usuario_nombre, motivo=MOTIVO_ALTA_INICIAL)
    return material_id


def _actualizar_material_sin_registro(material_id, codigo, nombre, descripcion, unidad, stock_minimo, seccion_id, foto,
                                      usuario_id=None, usuario_nombre=None):
    con = _conn()
    seccion_anterior = con.execute(
        "SELECT seccion_id FROM materiales WHERE id=?", (material_id,)).fetchone()["seccion_id"]
    con.close()
    cambia_seccion = seccion_id != seccion_anterior
    # Hay que leer la ubicación de origen antes de tocar nada: si la sección
    # anterior era implícita y se queda vacía se borra más abajo, y entonces
    # ya no se podría recuperar su nombre para el registro del traslado.
    origen = obtener_ubicacion_texto(seccion_anterior) if cambia_seccion else None

    con = _conn()
    con.execute("""
        UPDATE materiales SET codigo=?, nombre=?, descripcion=?, unidad=?, stock_minimo=?, seccion_id=?, foto=?
        WHERE id=?
    """, (codigo, nombre, descripcion, unidad, stock_minimo, seccion_id, foto, material_id))
    if cambia_seccion:
        _borrar_seccion_si_implicita_y_vacia(con, seccion_anterior)
    con.commit()
    con.close()
    if cambia_seccion:
        destino = obtener_ubicacion_texto(seccion_id) or "Sin ubicación"
        _registrar_traslado(material_id, origen or "Sin ubicación", destino, usuario_id, usuario_nombre)


def _registrar_traslado(material_id, origen, destino, usuario_id, usuario_nombre):
    from datetime import datetime
    con = _conn()
    con.execute("""
        INSERT INTO movimientos (material_id, fecha, tipo, cantidad, usuario_id, usuario_nombre, motivo)
        VALUES (?, ?, 'traslado', 0, ?, ?, ?)
    """, (material_id, datetime.now().strftime("%Y-%m-%d %H:%M:%S"), usuario_id, usuario_nombre,
          f"De {origen} a {destino}"))
    con.commit()
    con.close()


def _borrar_material_sin_registro(material_id):
    con = _conn()
    fila = con.execute("SELECT seccion_id FROM materiales WHERE id=?", (material_id,)).fetchone()
    seccion_id = fila["seccion_id"] if fila else None
    con.execute("DELETE FROM materiales WHERE id=?", (material_id,))
    _borrar_seccion_si_implicita_y_vacia(con, seccion_id)
    con.commit()
    con.close()


# ---------------------------------------------------------------- repuestos por máquina

def repuestos_de_maquina(maquina_id):
    """Artículos vinculados a la máquina, con la cantidad montada y su stock:
    dicts con material_id, codigo, nombre, unidad, stock_actual, stock_minimo,
    seccion_id, cantidad y notas, ordenados por nombre."""
    con = _conn()
    filas = con.execute("""
        SELECT r.material_id, m.codigo, m.nombre, m.unidad, m.stock_actual, m.stock_minimo,
               m.seccion_id, r.cantidad, r.notas
        FROM maquina_repuestos r JOIN materiales m ON m.id = r.material_id
        WHERE r.maquina_id = ? ORDER BY m.nombre COLLATE NOCASE
    """, (maquina_id,)).fetchall()
    con.close()
    return [dict(f) for f in filas]


def _guardar_repuesto_sin_registro(maquina_id, material_id, cantidad=1, notas=""):
    """Vincula el artículo a la máquina, o cambia su cantidad y notas si ya lo estaba."""
    con = _conn()
    con.execute("""
        INSERT INTO maquina_repuestos (maquina_id, material_id, cantidad, notas) VALUES (?, ?, ?, ?)
        ON CONFLICT (maquina_id, material_id) DO UPDATE SET cantidad=excluded.cantidad, notas=excluded.notas
    """, (maquina_id, material_id, float(cantidad), (notas or "").strip()))
    con.commit()
    con.close()


def _quitar_repuesto_sin_registro(maquina_id, material_id):
    con = _conn()
    con.execute("DELETE FROM maquina_repuestos WHERE maquina_id=? AND material_id=?", (maquina_id, material_id))
    con.commit()
    con.close()


def borrar_repuestos_de_maquinas(maquina_ids):
    """Quita los vínculos de las máquinas borradas (los artículos no se tocan)."""
    ids = list(maquina_ids)
    if not ids:
        return
    con = _conn()
    con.execute(f"DELETE FROM maquina_repuestos WHERE maquina_id IN ({','.join('?' * len(ids))})", ids)
    con.commit()
    con.close()


def maquinas_de_material(material_id):
    """[(maquina_id, cantidad)] de las máquinas que llevan este artículo."""
    con = _conn()
    filas = con.execute("SELECT maquina_id, cantidad FROM maquina_repuestos WHERE material_id=?",
                        (material_id,)).fetchall()
    con.close()
    return [(f["maquina_id"], f["cantidad"]) for f in filas]


def repuestos_de_material(material_id):
    """{maquina_id: (cantidad, notas)} de las máquinas que llevan este artículo."""
    con = _conn()
    filas = con.execute("SELECT maquina_id, cantidad, notas FROM maquina_repuestos WHERE material_id=?",
                        (material_id,)).fetchall()
    con.close()
    return {f["maquina_id"]: (f["cantidad"], f["notas"] or "") for f in filas}


def _fijar_maquinas_sin_registro(material_id, vinculos):
    """Deja el artículo vinculado exactamente a las máquinas de «vinculos»
    ({maquina_id: (cantidad, notas)}), quitando las que ya no estén."""
    con = _conn()
    con.execute("DELETE FROM maquina_repuestos WHERE material_id=?", (material_id,))
    con.executemany("INSERT INTO maquina_repuestos (maquina_id, material_id, cantidad, notas) VALUES (?, ?, ?, ?)",
                    [(mid, material_id, float(c), (n or "").strip()) for mid, (c, n) in vinculos.items()])
    con.commit()
    con.close()


def listar_repuestos():
    """Todos los vínculos máquina ↔ artículo (para la API de los móviles)."""
    con = _conn()
    filas = con.execute("SELECT maquina_id, material_id, cantidad, notas FROM maquina_repuestos").fetchall()
    con.close()
    return [dict(f) for f in filas]


def materiales_parecidos(codigo, nombre, excluir_id=None):
    """Artículos de todo el almacén con el mismo código o un nombre igual o
    muy parecido (ver nucleo/nombres.py), para avisar antes de dar de alta
    el mismo material dos veces. Devuelve dicts con id, codigo, nombre y
    seccion_id."""
    codigo_buscado = nombres.normalizar(codigo)
    con = _conn()
    filas = con.execute("SELECT id, codigo, nombre, seccion_id FROM materiales ORDER BY nombre").fetchall()
    con.close()
    return [dict(f) for f in filas
            if f["id"] != excluir_id and (
                (codigo_buscado and nombres.normalizar(f["codigo"]) == codigo_buscado)
                or nombres.son_parecidos(nombre, f["nombre"]))]


def obtener_material(material_id):
    con = _conn()
    fila = con.execute("SELECT * FROM materiales WHERE id=?", (material_id,)).fetchone()
    con.close()
    return dict(fila) if fila else None


def listar_materiales(filtro_texto=None, zona_id=None, estanteria_id=None, almacen_ids=None):
    """Si se indica zona_id (o estanteria_id), solo devuelve los materiales ubicados
    en esa zona (o estantería); los que no tienen ubicación quedan fuera del filtro.
    [almacen_ids]: solo los de ese almacén o almacenes (None = todos)."""
    from . import almacenes
    con = _conn()
    condiciones = [almacenes.condicion(almacen_ids, "m.almacen_id")]
    parametros = []
    if filtro_texto:
        patron = f"%{filtro_texto}%"
        condiciones.append("(m.nombre LIKE ? OR m.codigo LIKE ? OR m.descripcion LIKE ? OR e.nombre LIKE ? OR s.nombre LIKE ?)")
        parametros += [patron, patron, patron, patron, patron]
    if zona_id is not None:
        condiciones.append("e.zona_id = ?")
        parametros.append(zona_id)
    if estanteria_id is not None:
        condiciones.append("e.id = ?")
        parametros.append(estanteria_id)
    sql = """
        SELECT DISTINCT m.* FROM materiales m
        LEFT JOIN secciones s ON m.seccion_id = s.id
        LEFT JOIN baldas b ON s.balda_id = b.id
        LEFT JOIN estanterias e ON b.estanteria_id = e.id
    """
    if condiciones:
        sql += " WHERE " + " AND ".join(condiciones)
    sql += " ORDER BY m.nombre"
    filas = con.execute(sql, parametros).fetchall()
    con.close()
    return [dict(f) for f in filas]


def esta_bajo_minimo(m):
    """Sin stock (aunque no tenga mínimo) o por debajo de su mínimo."""
    return m["stock_actual"] <= 0 or m["stock_actual"] < m["stock_minimo"]


def esta_en_minimo(m):
    """Justo en su mínimo (con un mínimo configurado y algo de stock)."""
    return m["stock_minimo"] > 0 and m["stock_actual"] == m["stock_minimo"]


def materiales_bajo_minimo(incluir_en_minimo=False, almacen_ids=None):
    """Materiales sin stock (aunque no tengan mínimo configurado) o por debajo
    de su mínimo; con [incluir_en_minimo], también los que están justo en él.
    [almacen_ids]: solo los de ese almacén o almacenes (None = todos)."""
    from . import almacenes
    con = _conn()
    condicion = "stock_actual <= 0 OR stock_actual < stock_minimo"
    if incluir_en_minimo:
        condicion += " OR (stock_minimo > 0 AND stock_actual = stock_minimo)"
    filas = con.execute(f"SELECT * FROM materiales WHERE ({condicion}) AND {almacenes.condicion(almacen_ids)} "
                        "ORDER BY nombre").fetchall()
    con.close()
    return [dict(f) for f in filas]


# ---------------------------------------------------------------- movimientos

# Motivos que genera la propia aplicación. Se guardan siempre en esta forma
# canónica (en español) y se traducen al mostrarlos, en el PC y en la app de
# stock, para que salgan en el idioma de quien los mira y no en el que tenía
# el PC al registrarlos. Si se cambian, hay que cambiarlos también en
# mantpro_stock_app/lib/modelos.dart.
MOTIVO_ALTA_INICIAL = "Alta inicial"
# Diferencia de stock al actualizar un artículo desde una importación de Excel/CSV
# (ver importar.py): el stock nunca se pisa sin dejar el movimiento.
MOTIVO_AJUSTE_IMPORTACION = "Ajuste por importación"
PREFIJO_MOTIVO_USADO_EN_TRABAJO = "Usado en trabajo: "


def registrar_movimiento(material_id, tipo, cantidad, usuario_id, usuario_nombre, motivo="", permitir_negativo=False):
    """tipo: 'entrada' o 'salida'. Actualiza el stock y deja constancia del movimiento.
    Devuelve (True, None) o (False, "stock_insuficiente").
    Si permitir_negativo es True, una salida puede dejar el stock en negativo en
    lugar de bloquearse (uso: descuento automático de material usado en un trabajo,
    donde el movimiento ya ha ocurrido en la realidad aunque falte stock registrado)."""
    from datetime import datetime
    con = _conn()
    cur = con.cursor()
    fila = cur.execute("SELECT stock_actual FROM materiales WHERE id=?", (material_id,)).fetchone()
    if fila is None:
        con.close()
        return False, "material_no_existe"
    stock_actual = fila["stock_actual"]
    if tipo == "salida" and cantidad > stock_actual and not permitir_negativo:
        con.close()
        return False, "stock_insuficiente"
    nuevo_stock = stock_actual + cantidad if tipo == "entrada" else stock_actual - cantidad
    cur.execute("UPDATE materiales SET stock_actual=? WHERE id=?", (nuevo_stock, material_id))
    cur.execute("""
        INSERT INTO movimientos (material_id, fecha, tipo, cantidad, usuario_id, usuario_nombre, motivo)
        VALUES (?, ?, ?, ?, ?, ?, ?)
    """, (material_id, datetime.now().strftime("%Y-%m-%d %H:%M:%S"), tipo, cantidad,
          usuario_id, usuario_nombre, motivo))
    con.commit()
    con.close()
    return True, None


def listar_movimientos(limite=2000, almacen_ids=None):
    """Últimos movimientos de todo el almacén (entradas, salidas y traslados),
    del más reciente al más antiguo, con el código y el nombre del artículo.
    Los de artículos ya borrados no aparecen: se borran con el artículo.
    [almacen_ids]: solo los de ese almacén o almacenes (None = todos)."""
    from . import almacenes
    con = _conn()
    filas = con.execute(f"""
        SELECT mv.*, m.codigo AS material_codigo, m.nombre AS material_nombre
        FROM movimientos mv JOIN materiales m ON m.id = mv.material_id
        WHERE {almacenes.condicion(almacen_ids, "m.almacen_id")}
        ORDER BY mv.fecha DESC, mv.id DESC LIMIT ?""", (limite,)).fetchall()
    con.close()
    return [dict(f) for f in filas]


def obtener_movimientos(material_id, limite=20):
    con = _conn()
    filas = con.execute(
        "SELECT * FROM movimientos WHERE material_id=? ORDER BY id DESC LIMIT ?",
        (material_id, limite)).fetchall()
    con.close()
    return [dict(f) for f in filas]


# ---------------------------------------------------------------- registro de cambios
# Altas, cambios y bajas de artículos, repuestos de máquinas y estructura del
# almacén quedan en el registro de cambios (los movimientos de stock ya tienen
# su propio historial). Valen igual desde el PC que desde MantPro Stock.
from . import usuarios as _usuarios


def _foto_material(material_id):
    m = obtener_material(material_id)
    if not m:
        return {}
    return {"codigo": m.get("codigo") or "", "nombre": m.get("nombre") or "", "descripcion": m.get("descripcion") or "",
            "unidad": m.get("unidad") or "", "minimo": m.get("stock_minimo"),
            "ubicacion": obtener_ubicacion_texto(m.get("seccion_id")) or "", "foto": "Sí" if m.get("foto") else "No",
            "precio": "" if m.get("precio") is None else f"{m['precio']:g}"}


_ETIQ_MATERIAL = {"codigo": "Código", "nombre": "Nombre", "descripcion": "Descripción", "unidad": "Unidad",
                  "minimo": "Stock mínimo", "ubicacion": "Ubicación", "foto": "Foto", "precio": "Precio unitario"}


def _objeto_material(foto):
    return f"{foto.get('codigo')} · {foto.get('nombre')}" if foto.get("codigo") else foto.get("nombre", "")


def _nombre_maquina(maquina_id):
    from . import maquinas
    return maquinas.mapa_rutas_completas().get(maquina_id, str(maquina_id))


def crear_material(codigo, nombre, descripcion, unidad, stock_minimo, seccion_id, foto,
                   stock_inicial=0, usuario_id=None, usuario_nombre=None, precio=None, almacen_id=None):
    material_id = _crear_material_sin_registro(codigo, nombre, descripcion, unidad, stock_minimo, seccion_id, foto,
                                               stock_inicial, usuario_id, usuario_nombre, almacen_id)
    if precio is not None:
        _fijar_precio(material_id, precio)
    despues = _foto_material(material_id)
    _usuarios.auditar("almacen", "crear", _objeto_material(despues),
                      detalle=f"Stock inicial: {stock_inicial}" if stock_inicial else "",
                      cambios=_usuarios.diferencias({}, despues, _ETIQ_MATERIAL))
    return material_id


def actualizar_material(material_id, codigo, nombre, descripcion, unidad, stock_minimo, seccion_id, foto,
                        usuario_id=None, usuario_nombre=None, precio=None, cambiar_precio=False):
    """[precio] solo se cambia con cambiar_precio=True (quien no sabe del precio,
    como las versiones antiguas de MantPro Stock, no lo borra)."""
    antes = _foto_material(material_id)
    resultado = _actualizar_material_sin_registro(material_id, codigo, nombre, descripcion, unidad, stock_minimo,
                                                  seccion_id, foto, usuario_id, usuario_nombre)
    if cambiar_precio:
        _fijar_precio(material_id, precio)
    despues = _foto_material(material_id)
    _usuarios.auditar("almacen", "editar", _objeto_material(despues),
                      cambios=_usuarios.diferencias(antes, despues, _ETIQ_MATERIAL))
    return resultado


def borrar_material(material_id):
    antes = _foto_material(material_id)
    stock = (obtener_material(material_id) or {}).get("stock_actual")
    resultado = _borrar_material_sin_registro(material_id)
    if antes:
        _usuarios.auditar("almacen", "borrar", _objeto_material(antes),
                          detalle=f"Stock en el momento de borrarlo: {stock}\nUbicación: {antes.get('ubicacion') or '-'}")
    return resultado


def guardar_repuesto(maquina_id, material_id, cantidad=1, notas=""):
    anterior = next((r for r in repuestos_de_maquina(maquina_id) if r["material_id"] == material_id), None)
    resultado = _guardar_repuesto_sin_registro(maquina_id, material_id, cantidad, notas)
    articulo = _objeto_material(_foto_material(material_id))
    _usuarios.auditar("maquinas", "editar" if anterior else "crear", _nombre_maquina(maquina_id),
                      cambios=[{"campo": f"Repuesto {articulo}",
                                "antes": f"{anterior['cantidad']:g}" if anterior else "",
                                "despues": f"{float(cantidad):g}" + (f" ({notas})" if notas else "")}])
    return resultado


def quitar_repuesto(maquina_id, material_id):
    resultado = _quitar_repuesto_sin_registro(maquina_id, material_id)
    _usuarios.auditar("maquinas", "borrar", _nombre_maquina(maquina_id),
                      detalle=f"Repuesto quitado: {_objeto_material(_foto_material(material_id))}")
    return resultado


def fijar_maquinas_de_material(material_id, vinculos):
    antes = dict(maquinas_de_material(material_id))       # [(maquina_id, cantidad)]
    resultado = _fijar_maquinas_sin_registro(material_id, vinculos)
    despues = {mid: float(c) for mid, (c, _n) in vinculos.items()}
    cambios = [{"campo": f"Máquina {_nombre_maquina(mid)}",
                "antes": f"{antes[mid]:g}" if mid in antes else "",
                "despues": f"{despues[mid]:g}" if mid in despues else ""}
               for mid in sorted(set(antes) | set(despues)) if antes.get(mid) != despues.get(mid)]
    if cambios:
        _usuarios.auditar("almacen", "editar", _objeto_material(_foto_material(material_id)), cambios=cambios,
                          detalle="Máquinas en las que se usa como repuesto")
    return resultado


def _envolver_estructura(nombre_funcion, accion, describir):
    original = globals()[nombre_funcion]

    def envoltorio(*args, **kwargs):
        try:
            objeto = describir(*args)   # antes: al borrar, después ya no estaría
        except Exception:
            objeto = ""
        resultado = original(*args, **kwargs)
        fallo = resultado is False or (isinstance(resultado, tuple) and resultado and resultado[0] is False)
        if not fallo:
            _usuarios.auditar("almacen", accion, objeto)
        return resultado
    envoltorio.__doc__ = original.__doc__
    globals()[nombre_funcion] = envoltorio


_envolver_estructura("crear_zona", "crear", lambda nombre, *a: f"Zona «{nombre}»")
_envolver_estructura("renombrar_zona", "editar", lambda zid, nombre, *a: f"Zona «{_nombre_zona(zid)}» → «{nombre}»")
def _nombre_zona(zid):
    con = _conn(); f = con.execute("SELECT nombre FROM zonas WHERE id=?", (zid,)).fetchone(); con.close()
    return f[0] if f else str(zid)


def _nombre_estanteria(eid):
    con = _conn(); f = con.execute("SELECT nombre FROM estanterias WHERE id=?", (eid,)).fetchone(); con.close()
    return f[0] if f else str(eid)


_envolver_estructura("eliminar_zona", "borrar", lambda zid, *a: f"Zona «{_nombre_zona(zid)}»")
_envolver_estructura("crear_estanteria", "crear", lambda nombre, num_baldas, *a: f"Estantería «{nombre}» ({num_baldas} baldas)")
_envolver_estructura("editar_estanteria", "editar", lambda eid, nombre, num_baldas, *a: f"Estantería «{nombre}» ({num_baldas} baldas)")
_envolver_estructura("renombrar_estanteria", "editar", lambda eid, nombre, *a: f"Estantería «{_nombre_estanteria(eid)}» → «{nombre}»")
_envolver_estructura("eliminar_estanteria", "borrar", lambda eid, *a: f"Estantería «{_nombre_estanteria(eid)}»")


def _fijar_precio(material_id, precio):
    con = _conn()
    con.execute("UPDATE materiales SET precio=? WHERE id=?", (precio, material_id))
    con.commit()
    con.close()
