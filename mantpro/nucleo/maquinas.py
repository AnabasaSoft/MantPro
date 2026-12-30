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
maquinas.py — Listado de maquinaria y su histórico de trabajos para MantPro.

Las máquinas forman un árbol (una máquina puede tener submáquinas, para poder
agrupar por planta/línea/equipo). Cada trabajo de la tabla "tareas" puede
vincularse opcionalmente a una máquina mediante la columna tareas.maquina_id.

Uso desde la interfaz (mantpro/interfaz/app.py):

    from mantpro.nucleo import maquinas
    maquinas.configurar_db(RUTA_DB)   # la misma BD que usa el resto de la app
    maquinas.inicializar()            # crea la tabla + migra la columna (idempotente)
"""

from .conexion_bd import sqlite3, conectar
from datetime import datetime

from . import nombres

RUTA_DB = "mantenimiento.db"


def configurar_db(ruta):
    """Fija la ruta de la base de datos que usará este módulo."""
    global RUTA_DB
    RUTA_DB = ruta


def _conn():
    # timeout=20: igual que en almacen.py/usuarios.py, para no dar "database
    # is locked" cuando el hilo del servidor Flask lee mientras el PC está
    # escribiendo mucho seguido en mantenimiento.db.
    con = conectar(RUTA_DB, timeout=20)
    con.row_factory = sqlite3.Row
    return con


def inicializar():
    """Crea la tabla de máquinas y añade la columna de vínculo en tareas.

    Es idempotente: se puede llamar en cada arranque sin efectos secundarios.
    """
    con = _conn()
    cur = con.cursor()
    cur.execute("""
        CREATE TABLE IF NOT EXISTS maquinas (
            id        INTEGER PRIMARY KEY AUTOINCREMENT,
            nombre    TEXT NOT NULL,
            padre_id  INTEGER,
            notas     TEXT,
            creado    TEXT
        )
    """)
    cur.execute("CREATE INDEX IF NOT EXISTS idx_maquinas_padre ON maquinas(padre_id)")

    cols = {fila[1] for fila in cur.execute("PRAGMA table_info(tareas)")}
    if "maquina_id" not in cols:
        cur.execute("ALTER TABLE tareas ADD COLUMN maquina_id INTEGER")
    cur.execute("CREATE INDEX IF NOT EXISTS idx_tareas_maquina ON tareas(maquina_id)")
    if "horas_paro" not in cols:
        cur.execute("ALTER TABLE tareas ADD COLUMN horas_paro REAL")

    cols_maquinas = {fila[1] for fila in cur.execute("PRAGMA table_info(maquinas)")}
    if "foto" not in cols_maquinas:
        cur.execute("ALTER TABLE maquinas ADD COLUMN foto TEXT")

    cur.execute("""
        CREATE TABLE IF NOT EXISTS zonas (
            id     INTEGER PRIMARY KEY AUTOINCREMENT,
            nombre TEXT NOT NULL UNIQUE
        )
    """)
    if "zona_id" not in cols_maquinas:
        cur.execute("ALTER TABLE maquinas ADD COLUMN zona_id INTEGER")
    if "clase" not in cols_maquinas:                      # clasificación ABC (nucleo/criticidad.py): A, B, C o nada
        cur.execute("ALTER TABLE maquinas ADD COLUMN clase TEXT")

    # Ficha técnica: filas «nombre: valor» libres por máquina, en el orden que les dio el usuario
    cur.execute("""
        CREATE TABLE IF NOT EXISTS maquina_ficha (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            uuid        TEXT UNIQUE,
            maquina_id  INTEGER NOT NULL,
            orden       INTEGER NOT NULL DEFAULT 0,
            nombre      TEXT NOT NULL,
            valor       TEXT NOT NULL DEFAULT ''
        )
    """)
    cur.execute("CREATE INDEX IF NOT EXISTS idx_maquina_ficha_maquina ON maquina_ficha(maquina_id)")

    con.commit()
    con.close()


# ---------------------------------------------------------------- zonas (ubicaciones)

def listar_zonas(sede=None):
    """Zonas dadas de alta, ordenadas por nombre. [sede]: las que usan máquinas de esa sede
    más las que todavía no usa ninguna máquina (None = todas)."""
    con = _conn()
    sql = "SELECT id, nombre FROM zonas"
    if sede is not None:
        sql += (" WHERE id IN (SELECT zona_id FROM maquinas WHERE zona_id IS NOT NULL AND " + _sedes_cond(sede) + ")"
                " OR id NOT IN (SELECT zona_id FROM maquinas WHERE zona_id IS NOT NULL)")
    filas = con.execute(sql + " ORDER BY nombre COLLATE NOCASE").fetchall()
    con.close()
    return [dict(f) for f in filas]


def agregar_zona(nombre):
    """Da de alta una zona nueva y devuelve su id (o el de la existente si ya había una con ese nombre)."""
    con = _conn()
    cur = con.cursor()
    cur.execute("INSERT OR IGNORE INTO zonas (nombre) VALUES (?)", (nombre.strip(),))
    con.commit()
    fila = cur.execute("SELECT id FROM zonas WHERE nombre=?", (nombre.strip(),)).fetchone()
    con.close()
    return fila[0] if fila else None


def zonas_disponibles(sede=None):
    """Zonas (id, nombre) con al menos una máquina asignada (de [sede]; None = todas), por nombre."""
    con = _conn()
    filas = con.execute(
        "SELECT DISTINCT z.id, z.nombre FROM zonas z JOIN maquinas m ON m.zona_id = z.id "
        "WHERE " + _sedes_cond(sede, "m.sede_id") + " "
        "ORDER BY z.nombre COLLATE NOCASE"
    ).fetchall()
    con.close()
    return [dict(f) for f in filas]


# ---------------------------------------------------------------- CRUD máquinas

def _agregar_maquina_sin_registro(nombre, padre_id=None, notas="", foto=None, zona_id=None, sede_id=None):
    con = _conn()
    cur = con.execute(
        "INSERT INTO maquinas (nombre, padre_id, notas, creado, foto, zona_id) VALUES (?, ?, ?, ?, ?, ?)",
        (nombre.strip(), padre_id, (notas or "").strip(),
         datetime.now().isoformat(timespec="seconds"), foto, zona_id),
    )
    nuevo = cur.lastrowid
    con.commit()
    con.close()
    # Una máquina raíz lleva la sede elegida; una submáquina, la de su superior (disparador)
    if padre_id is None and sede_id is not None:
        from . import sedes
        sedes.asignar_maquina(nuevo, sede_id)
    return nuevo


def _actualizar_maquina_sin_registro(id_maquina, nombre, padre_id, notas, foto=None, zona_id=None):
    con = _conn()
    con.execute(
        "UPDATE maquinas SET nombre=?, padre_id=?, notas=?, foto=?, zona_id=? WHERE id=?",
        (nombre.strip(), padre_id, (notas or "").strip(), foto, zona_id, id_maquina),
    )
    con.commit()
    con.close()
    # Si ahora cuelga de otra máquina, pasa (con sus submáquinas y trabajos) a la sede de esa
    from . import sedes
    sedes.al_mover_maquina(id_maquina)


def nombres_parecidos(nombre, padre_id, excluir_id=None):
    """Máquinas del mismo nivel (mismo padre_id) con un nombre igual o muy
    parecido a «nombre» (p. ej. «Extractor de finos» / «Extracción de finos»),
    para avisar antes de crear una repetida sin querer. No cuenta como parecido
    lo que solo cambia en el número («Lora 1» / «Lora 2»)."""
    con = _conn()
    if padre_id is None:
        filas = con.execute("SELECT id, nombre FROM maquinas WHERE padre_id IS NULL").fetchall()
    else:
        filas = con.execute("SELECT id, nombre FROM maquinas WHERE padre_id=?", (padre_id,)).fetchall()
    con.close()
    return [f["nombre"] for f in filas
            if f["id"] != excluir_id and nombres.son_parecidos(nombre, f["nombre"])]


def para_elegir(sede=None):
    """[(id, nivel, nombre)] del árbol de máquinas de [sede] (un id, una lista o None = todas), en el orden del
    desplegable del PC: cada una debajo de su padre (una submáquina cuyo padre es de otra sede no sale)."""
    from . import sedes
    todas = [m for m in listar_maquinas() if sedes.de_la_sede(m.get("sede_id"), sede)]
    por_padre = {}
    for m in todas:
        por_padre.setdefault(m["padre_id"], []).append(m)
    resultado = []

    def anadir(padre_id, nivel):
        for m in por_padre.get(padre_id, []):
            resultado.append((m["id"], nivel, m["nombre"]))
            anadir(m["id"], nivel + 1)

    anadir(None, 0)
    return resultado


def listar_maquinas():
    """Todas las máquinas (planas, con su padre_id, su zona y su uuid, o None si aún
    no tiene), ordenadas por nombre."""
    con = _conn()
    con_uuid = "uuid" in {f[1] for f in con.execute("PRAGMA table_info(maquinas)")}
    filas = con.execute(
        "SELECT m.id, m.nombre, m.padre_id, m.notas, m.foto, m.zona_id, z.nombre AS zona_nombre, m.sede_id, m.clase, "
        + ("m.uuid " if con_uuid else "NULL AS uuid ") +
        "FROM maquinas m LEFT JOIN zonas z ON z.id = m.zona_id "
        "ORDER BY m.nombre COLLATE NOCASE"
    ).fetchall()
    con.close()
    return [dict(f) for f in filas]


def asegurar_uuids(ids_maquinas):
    """{id: uuid} de esas máquinas, dándoselo a las que aún no tienen. El uuid identifica
    la máquina igual en el PC, en MantPro Cloud y en los demás equipos (el id es de cada
    base de datos), y es lo que lleva su etiqueta QR. Mismo formato que la sincronización
    (nucleo/sincronizacion.py), que respeta los que ya existan al activarse."""
    ids = [int(i) for i in ids_maquinas]
    con = _conn()
    if "uuid" not in {f[1] for f in con.execute("PRAGMA table_info(maquinas)")}:
        con.execute("ALTER TABLE maquinas ADD COLUMN uuid TEXT")
        con.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_maquinas_uuid ON maquinas(uuid)")
    resultado = {}
    for i in ids:
        con.execute("UPDATE maquinas SET uuid = lower(hex(randomblob(16))) WHERE id = ? AND uuid IS NULL", (i,))
        fila = con.execute("SELECT uuid FROM maquinas WHERE id = ?", (i,)).fetchone()
        if fila:
            resultado[i] = fila["uuid"]
    con.commit()
    con.close()
    return resultado


def obtener_maquina(id_maquina):
    con = _conn()
    fila = con.execute(
        "SELECT id, nombre, padre_id, notas, foto, zona_id, sede_id, clase FROM maquinas WHERE id=?", (id_maquina,)
    ).fetchone()
    con.close()
    return dict(fila) if fila else None


def mapa_rutas_completas():
    """Devuelve {id_maquina: 'Máquina padre > Submáquina'} para todas las
    máquinas, útil para mostrar en informes y exportaciones."""
    todas = {m["id"]: m for m in listar_maquinas()}
    cache = {}

    def ruta(id_maquina):
        if id_maquina in cache:
            return cache[id_maquina]
        m = todas.get(id_maquina)
        if not m:
            return ""
        padre = ruta(m["padre_id"]) if m["padre_id"] else ""
        completo = f"{padre} > {m['nombre']}" if padre else m["nombre"]
        cache[id_maquina] = completo
        return completo

    for id_maquina in todas:
        ruta(id_maquina)
    return cache


def _descendientes(con, id_maquina):
    """IDs de una máquina y de todas sus submáquinas, recursivamente."""
    ids = [id_maquina]
    for (hijo_id,) in con.execute("SELECT id FROM maquinas WHERE padre_id=?", (id_maquina,)):
        ids.extend(_descendientes(con, hijo_id))
    return ids


def descendientes_ids(id_maquina):
    """IDs de una máquina y de todas sus submáquinas, recursivamente."""
    con = _conn()
    ids = _descendientes(con, id_maquina)
    con.close()
    return ids


def _borrar_maquina_sin_registro(id_maquina):
    """Borra la máquina y sus submáquinas. Los trabajos ya registrados en ellas
    y los pendientes no se eliminan: simplemente quedan sin máquina asignada (igual que los avisos preventivos)."""
    con = _conn()
    ids = _descendientes(con, id_maquina)
    marcas = ",".join("?" * len(ids))
    con.execute(f"UPDATE tareas SET maquina_id=NULL WHERE maquina_id IN ({marcas})", ids)
    con.execute(f"UPDATE pendientes SET maquina_id=NULL WHERE maquina_id IN ({marcas})", ids)   # los pendientes quedan sin máquina
    try:        # los avisos preventivos de esas máquinas se conservan, sin máquina
        con.execute(f"UPDATE avisos_recurrentes SET maquina_id=NULL WHERE maquina_id IN ({marcas})", ids)
    except sqlite3.OperationalError:
        pass         # base antigua sin la tabla o la columna (aún sin inicializar)
    try:        # la ficha técnica se va con la máquina (fila a fila, para que la sincronización anote cada borrado)
        con.execute(f"DELETE FROM maquina_ficha WHERE maquina_id IN ({marcas})", ids)
    except sqlite3.OperationalError:
        pass         # base antigua sin la tabla (aún sin inicializar)
    try:        # y sus presupuestos
        con.execute(f"DELETE FROM presupuestos WHERE maquina_id IN ({marcas})", ids)
    except sqlite3.OperationalError:
        pass         # base antigua sin la tabla (aún sin inicializar)
    con.execute(f"DELETE FROM maquinas WHERE id IN ({marcas})", ids)
    con.commit()
    con.close()
    # Sus contadores y lecturas se van con ella; sus preventivos por contador
    # pasan a ser solo por fecha.
    from . import contadores
    contadores.borrar_contadores_de_maquinas(ids)
    from . import informes
    informes.olvidar_maquinas(ids)
    # Y sus documentos (manuales, planos): las filas y los ficheros
    from . import documentos
    try:
        documentos.borrar_de_maquinas(RUTA_DB, None, ids)
    except sqlite3.OperationalError:
        pass         # la tabla aún no existe (base antigua sin inicializar)


# ---------------------------------------------------------------- ficha técnica

FICHA_MAX_FILAS, FICHA_MAX_NOMBRE, FICHA_MAX_VALOR = 50, 60, 200
# Los nombres de serie que se sugieren (además de los ya usados), traducidos al idioma activo
FICHA_NOMBRES_DE_SERIE = ("ficha_campo_fabricante", "ficha_campo_modelo", "ficha_campo_serie",
                          "ficha_campo_anio", "ficha_campo_puesta_marcha")


def _texto_ficha(texto, maximo):
    """[texto] en una sola línea, sin marcas de foto ni de referencia y recortado a [maximo] caracteres."""
    from . import fotos, pendientes
    limpio = " ".join(str("" if texto is None else texto).split())
    anterior = None
    while limpio != anterior:        # al quitar una marca no puede quedar formada otra
        anterior, limpio = limpio, fotos.quitar_marcas_foto(limpio)
    return pendientes.recortar_texto(limpio, maximo).strip()


def normalizar_ficha(filas):
    """[{nombre, valor}] de [filas] (dicts o parejas) como se guardan: saneadas, recortadas, sin las de nombre vacío
    y como mucho FICHA_MAX_FILAS."""
    limpias = []
    for fila in filas or ():
        nombre, valor = (fila.get("nombre"), fila.get("valor")) if isinstance(fila, dict) else fila
        nombre = _texto_ficha(nombre, FICHA_MAX_NOMBRE)
        if nombre:
            limpias.append({"nombre": nombre, "valor": _texto_ficha(valor, FICHA_MAX_VALOR)})
    return limpias[:FICHA_MAX_FILAS]


def _leer_ficha(con, maquina_id):
    return [{"nombre": f[0], "valor": f[1] or ""} for f in con.execute(
        "SELECT f.nombre, f.valor FROM maquina_ficha f JOIN maquinas m ON m.id = f.maquina_id "
        "WHERE f.maquina_id=? ORDER BY f.orden, f.id", (maquina_id,))]


def _escribir_ficha(con, maquina_id, filas):
    """Deja la ficha de la máquina como [filas] (ya normalizadas), sin confirmar la transacción. Las filas que
    siguen (mismo nombre) conservan su registro, para que la sincronización solo vea lo que de verdad cambia."""
    antiguas = {}
    for f in con.execute("SELECT id, orden, nombre, valor FROM maquina_ficha WHERE maquina_id=? ORDER BY orden, id",
                         (maquina_id,)).fetchall():
        antiguas.setdefault(f[2].casefold(), []).append((f[0], f[1], f[2], f[3]))
    for orden, fila in enumerate(filas):
        previas = antiguas.get(fila["nombre"].casefold())
        if previas:
            id_fila, *antes = previas.pop(0)
            if antes != [orden, fila["nombre"], fila["valor"]]:
                con.execute("UPDATE maquina_ficha SET orden=?, nombre=?, valor=? WHERE id=?",
                            (orden, fila["nombre"], fila["valor"], id_fila))
        else:
            con.execute("INSERT INTO maquina_ficha (maquina_id, orden, nombre, valor) VALUES (?,?,?,?)",
                        (maquina_id, orden, fila["nombre"], fila["valor"]))
    for sobrantes in antiguas.values():
        for sobrante in sobrantes:
            con.execute("DELETE FROM maquina_ficha WHERE id=?", (sobrante[0],))


def ficha_tecnica(maquina_id):
    """La ficha técnica de la máquina: [{nombre, valor}] en su orden (también las filas sin valor)."""
    con = _conn()
    filas = _leer_ficha(con, maquina_id)
    con.close()
    return filas


def todas_las_fichas():
    """{maquina_id: [{nombre, valor}]} de todas las máquinas con ficha (también las filas sin valor), de una vez."""
    con = _conn()
    resultado = {}
    for f in con.execute("SELECT f.maquina_id, f.nombre, f.valor FROM maquina_ficha f "
                         "JOIN maquinas m ON m.id = f.maquina_id ORDER BY f.orden, f.id"):
        resultado.setdefault(f[0], []).append({"nombre": f[1], "valor": f[2] or ""})
    con.close()
    return resultado


def fichas_por_maquina():
    """{maquina_id: [{nombre, valor}]} solo con las filas que tienen valor, para el móvil."""
    llenas = ((i, [f for f in filas if f["valor"]]) for i, filas in todas_las_fichas().items())
    return {i: filas for i, filas in llenas if filas}


def nombres_sugeridos_ficha():
    """Los nombres de campo ya usados en cualquier máquina más los de serie traducidos, sin repetir y ordenados."""
    from .. import idiomas
    con = _conn()
    usados = [f[0] for f in con.execute("SELECT DISTINCT f.nombre FROM maquina_ficha f "
                                        "JOIN maquinas m ON m.id = f.maquina_id ORDER BY f.nombre")]
    con.close()
    vistos = {}
    for nombre in [idiomas.t(c) for c in FICHA_NOMBRES_DE_SERIE] + usados:
        vistos.setdefault(nombre.casefold(), nombre)
    return [vistos[clave] for clave in sorted(vistos)]


def _guardar_ficha_tecnica_sin_registro(maquina_id, filas):
    filas = normalizar_ficha(filas)
    con = _conn()
    try:
        con.execute("BEGIN IMMEDIATE")
        if con.execute("SELECT 1 FROM maquinas WHERE id=?", (maquina_id,)).fetchone():
            _escribir_ficha(con, maquina_id, filas)
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()


# ---------------------------------------------------------------- trabajos por máquina

def _contar_tareas(id_maquina, fecha_inicio=None, fecha_fin=None, solo_averias=False, solo_de=None):
    """Base común de contar_trabajos/contar_averias: cuenta las tareas de
    maquina_id, opcionalmente filtrando por tag 'Avería', por rango de
    fecha ('YYYY-MM-DD') y por autor ([solo_de]: tareas.usuario_id; ver trabajos.solo_de)."""
    sql = "SELECT COUNT(*) FROM tareas WHERE maquina_id=?"
    if solo_averias:
        sql += " AND tags LIKE '%Avería%'"
    parametros = [id_maquina]
    if solo_de is not None:
        sql += " AND usuario_id = ?"
        parametros.append(solo_de)
    if fecha_inicio and fecha_fin:
        sql += " AND fecha BETWEEN ? AND ?"
        parametros += [fecha_inicio, fecha_fin]
    con = _conn()
    fila = con.execute(sql, parametros).fetchone()
    con.close()
    return fila[0] if fila else 0


def contar_trabajos(id_maquina, fecha_inicio=None, fecha_fin=None, solo_de=None):
    """Nº de trabajos vinculados directamente a esta máquina (sin submáquinas),
    sea cual sea su etiqueta (avería, urgente, preventivo...). Si se indican
    fecha_inicio/fecha_fin ('YYYY-MM-DD'), solo cuenta los de ese rango."""
    return _contar_tareas(id_maquina, fecha_inicio, fecha_fin, solo_de=solo_de)


def _sedes_cond(sede, columna="sede_id"):
    """WHERE de sede (nucleo/sedes.py); None = todas."""
    from . import sedes
    return sedes.condicion(sede, columna)


def _de_sede(m, sede):
    from . import sedes
    return sedes.de_la_sede(m.get("sede_id"), sede)


def _ranking_por(contador, top_n=8, fecha_inicio=None, fecha_fin=None, sede=None, solo_de=None):
    """Base común de ranking_trabajos/ranking_averias: suma contador() sobre
    cada máquina de nivel superior (incluyendo sus submáquinas) y devuelve
    las top_n con más total, de más a menos, descartando las que están a 0."""
    top_level = [m for m in listar_maquinas() if m["padre_id"] is None and _de_sede(m, sede)]

    def total(id_maquina):
        return sum(contador(i, fecha_inicio, fecha_fin, solo_de) for i in descendientes_ids(id_maquina))

    datos = sorted(
        ((m["nombre"], total(m["id"])) for m in top_level),
        key=lambda par: par[1], reverse=True,
    )
    return [par for par in datos if par[1] > 0][:top_n]


def ranking_trabajos(top_n=8, fecha_inicio=None, fecha_fin=None, sede=None, solo_de=None):
    """Máquinas de nivel superior con más trabajos en total (sumando las de sus
    submáquinas), de más a menos, sea cual sea la etiqueta del trabajo (avería,
    urgente, preventivo...), para el ranking "más solicitadas" del dashboard.
    Solo incluye máquinas con al menos un trabajo. Si se indican
    fecha_inicio/fecha_fin ('YYYY-MM-DD'), solo cuenta los de ese rango."""
    return _ranking_por(contar_trabajos, top_n, fecha_inicio, fecha_fin, sede, solo_de)


def anios_de_maquina(id_maquina):
    """Años con trabajos en esta máquina y cuántos trabajos tiene cada uno."""
    con = _conn()
    filas = con.execute(
        "SELECT substr(fecha,1,4) AS anio, COUNT(*) FROM tareas "
        "WHERE maquina_id=? AND fecha IS NOT NULL AND fecha != '' "
        "GROUP BY anio ORDER BY anio DESC",
        (id_maquina,),
    ).fetchall()
    con.close()
    return [(f[0], f[1]) for f in filas]


def anios_disponibles(sede=None):
    """Años (texto 'YYYY') con al menos un trabajo vinculado a alguna máquina,
    de más reciente a más antiguo. [sede]: solo de esa sede (None = todas)."""
    con = _conn()
    filas = con.execute(
        "SELECT DISTINCT substr(fecha,1,4) AS anio FROM tareas "
        "WHERE maquina_id IS NOT NULL AND fecha IS NOT NULL AND fecha != '' AND " + _sedes_cond(sede) + " "
        "ORDER BY anio DESC"
    ).fetchall()
    con.close()
    return [f[0] for f in filas]


def contar_trabajos_anio(id_maquina, anio):
    """Nº de trabajos de esta máquina en el año dado (texto 'YYYY')."""
    con = _conn()
    fila = con.execute(
        "SELECT COUNT(*) FROM tareas WHERE maquina_id=? AND substr(fecha,1,4)=?",
        (id_maquina, anio),
    ).fetchone()
    con.close()
    return fila[0] if fila else 0


def trabajos_de_maquina_anio(id_maquina, anio):
    """Trabajos de esta máquina en el año dado, más recientes primero."""
    con = _conn()
    filas = con.execute(
        "SELECT id, fecha, descripcion, tags FROM tareas WHERE maquina_id=? "
        "AND substr(fecha,1,4)=? ORDER BY fecha DESC, id DESC",
        (id_maquina, anio),
    ).fetchall()
    con.close()
    return [dict(f) for f in filas]


def indicadores_fiabilidad(id_maquina):
    """MTBF (tiempo medio entre averías, en días) y MTTR (tiempo medio de
    reparación, en horas) de una máquina y sus submáquinas, calculados a
    partir de los trabajos marcados con la etiqueta 'Avería'.

    Devuelve {"num_averias": int, "mtbf_dias": float|None, "mttr_horas": float|None}.
    mtbf_dias solo se calcula con 2 o más averías (hace falta al menos un
    intervalo entre dos fechas); mttr_horas solo con averías que tengan
    horas de parada registradas.
    """
    ids = descendientes_ids(id_maquina)
    marcas = ",".join("?" * len(ids))
    con = _conn()
    filas = con.execute(
        f"SELECT fecha, horas_paro FROM tareas WHERE maquina_id IN ({marcas}) "
        f"AND tags LIKE '%Avería%' AND fecha IS NOT NULL AND fecha != '' "
        f"ORDER BY fecha ASC, id ASC",
        ids,
    ).fetchall()
    con.close()

    fechas = []
    for fila in filas:
        try:
            fechas.append(datetime.strptime(fila["fecha"], "%Y-%m-%d"))
        except (ValueError, TypeError):
            pass

    mtbf_dias = None
    if len(fechas) >= 2:
        total_dias = (fechas[-1] - fechas[0]).days
        mtbf_dias = total_dias / (len(fechas) - 1)

    horas = [fila["horas_paro"] for fila in filas if fila["horas_paro"] is not None]
    mttr_horas = (sum(horas) / len(horas)) if horas else None

    return {"num_averias": len(filas), "mtbf_dias": mtbf_dias, "mttr_horas": mttr_horas}


def indicadores_fiabilidad_global(fecha_inicio=None, fecha_fin=None, sede=None):
    """Igual que indicadores_fiabilidad, pero con las averías de todas las
    máquinas juntas (y las que no tienen máquina asignada), para dar una
    cifra de fiabilidad de toda la planta en el dashboard. Si se indican
    fecha_inicio/fecha_fin (formato 'YYYY-MM-DD'), solo se tienen en cuenta
    las averías de ese rango (p. ej. para un PDF exportado por rango)."""
    sql = ("SELECT fecha, horas_paro FROM tareas WHERE tags LIKE '%Avería%' AND fecha IS NOT NULL AND fecha != '' AND "
           + _sedes_cond(sede))
    parametros = []
    if fecha_inicio and fecha_fin:
        sql += " AND fecha BETWEEN ? AND ?"
        parametros = [fecha_inicio, fecha_fin]
    sql += " ORDER BY fecha ASC, id ASC"
    con = _conn()
    filas = con.execute(sql, parametros).fetchall()
    con.close()

    fechas = []
    for fila in filas:
        try:
            fechas.append(datetime.strptime(fila["fecha"], "%Y-%m-%d"))
        except (ValueError, TypeError):
            pass

    mtbf_dias = None
    if len(fechas) >= 2:
        total_dias = (fechas[-1] - fechas[0]).days
        mtbf_dias = total_dias / (len(fechas) - 1)

    horas = [fila["horas_paro"] for fila in filas if fila["horas_paro"] is not None]
    mttr_horas = (sum(horas) / len(horas)) if horas else None

    return {"num_averias": len(filas), "mtbf_dias": mtbf_dias, "mttr_horas": mttr_horas}


def contar_averias(id_maquina, fecha_inicio=None, fecha_fin=None, solo_de=None):
    """Nº de trabajos marcados como 'Avería' vinculados directamente a esta
    máquina (sin submáquinas). Si se indican fecha_inicio/fecha_fin
    ('YYYY-MM-DD'), solo cuenta las de ese rango."""
    return _contar_tareas(id_maquina, fecha_inicio, fecha_fin, solo_averias=True, solo_de=solo_de)


def ranking_averias(top_n=8, fecha_inicio=None, fecha_fin=None, sede=None, solo_de=None):
    """Máquinas de nivel superior con más averías (sumando las de sus
    submáquinas), de más a menos, para el ranking de "más problemáticas"
    del dashboard. Solo incluye máquinas con al menos una avería. Si se
    indican fecha_inicio/fecha_fin ('YYYY-MM-DD'), solo cuenta las averías
    de ese rango (p. ej. para un PDF exportado por rango)."""
    return _ranking_por(contar_averias, top_n, fecha_inicio, fecha_fin, sede, solo_de)


def averias_por_mes(n_meses=12, fecha_inicio=None, fecha_fin=None, sede=None, solo_de=None):
    """Nº de averías registradas por mes, en orden cronológico. Devuelve una
    lista de tuplas ('YYYY-MM', cantidad). Sin fecha_inicio/fecha_fin,
    cubre los últimos n_meses meses (incluido el actual), como en el
    dashboard. Con fecha_inicio/fecha_fin ('YYYY-MM-DD'), cubre en su lugar
    todos los meses de ese rango (p. ej. para un PDF exportado por rango)."""
    sql = ("SELECT substr(fecha,1,7) AS mes, COUNT(*) AS n FROM tareas WHERE tags LIKE '%Avería%' AND fecha IS NOT NULL AND fecha != '' AND "
           + _sedes_cond(sede))
    parametros = []
    if solo_de is not None:                 # un técnico, solo sus averías (trabajos.solo_de)
        sql += " AND usuario_id = ?"
        parametros.append(solo_de)
    if fecha_inicio and fecha_fin:
        sql += " AND fecha BETWEEN ? AND ?"
        parametros += [fecha_inicio, fecha_fin]
    sql += " GROUP BY mes"
    con = _conn()
    filas = con.execute(sql, parametros).fetchall()
    con.close()
    por_mes = {fila["mes"]: fila["n"] for fila in filas}

    if fecha_inicio and fecha_fin:
        inicio = datetime.strptime(fecha_inicio[:7], "%Y-%m")
        fin = datetime.strptime(fecha_fin[:7], "%Y-%m")
        meses = []
        anio, mes = inicio.year, inicio.month
        while (anio, mes) <= (fin.year, fin.month):
            clave = f"{anio:04d}-{mes:02d}"
            meses.append((clave, por_mes.get(clave, 0)))
            mes += 1
            if mes > 12:
                mes = 1
                anio += 1
        return meses

    hoy = datetime.now()
    meses = []
    for i in range(n_meses - 1, -1, -1):
        anio, mes = hoy.year, hoy.month - i
        while mes <= 0:
            mes += 12
            anio -= 1
        clave = f"{anio:04d}-{mes:02d}"
        meses.append((clave, por_mes.get(clave, 0)))
    return meses


# ---------------------------------------------------------------- registro de cambios
# Altas, cambios y bajas de máquinas y zonas quedan en el registro de cambios.
from . import usuarios as _usuarios


def _foto_maquina(id_maquina):
    con = _conn()
    f = con.execute("SELECT nombre, padre_id, notas, foto, zona_id FROM maquinas WHERE id=?", (id_maquina,)).fetchone()
    if not f:
        con.close()
        return {}
    zona = con.execute("SELECT nombre FROM zonas WHERE id=?", (f[4],)).fetchone() if f[4] else None
    con.close()
    rutas = mapa_rutas_completas()
    return {"nombre": f[0], "superior": rutas.get(f[1], "") if f[1] else "", "notas": f[2] or "",
            "zona": zona[0] if zona else "", "foto": "Sí" if f[3] else "No"}


_ETIQ_MAQUINA = {"nombre": "Nombre", "superior": "Máquina superior", "zona": "Zona", "notas": "Notas", "foto": "Foto"}


def agregar_maquina(nombre, padre_id=None, notas="", foto=None, zona_id=None, sede_id=None):
    nuevo = _agregar_maquina_sin_registro(nombre, padre_id, notas, foto, zona_id, sede_id)
    foto_m = _foto_maquina(nuevo) if nuevo else {}
    _usuarios.auditar("maquinas", "crear", mapa_rutas_completas().get(nuevo, nombre),
                      cambios=_usuarios.diferencias({}, foto_m, _ETIQ_MAQUINA))
    return nuevo


def actualizar_maquina(id_maquina, nombre, padre_id, notas, foto=None, zona_id=None):
    antes = _foto_maquina(id_maquina)
    _actualizar_maquina_sin_registro(id_maquina, nombre, padre_id, notas, foto, zona_id)
    _usuarios.auditar("maquinas", "editar", mapa_rutas_completas().get(id_maquina, nombre),
                      cambios=_usuarios.diferencias(antes, _foto_maquina(id_maquina), _ETIQ_MAQUINA))


def fijar_clase(id_maquina, clase):
    """Pone la clase ABC de una máquina (None: sin clase, o la de su superior)."""
    con = _conn()
    antes = con.execute("SELECT clase FROM maquinas WHERE id=?", (id_maquina,)).fetchone()
    con.execute("UPDATE maquinas SET clase=? WHERE id=?", (clase, id_maquina))
    con.commit()
    con.close()
    _usuarios.auditar("maquinas", "editar", mapa_rutas_completas().get(id_maquina, ""),
                      cambios=_usuarios.diferencias({"clase": (antes[0] if antes else "") or ""}, {"clase": clase or ""},
                                                    {"clase": "Clase"}))


def _ficha_en_texto(filas):
    return "; ".join(f"{f['nombre']}: {f['valor']}" for f in filas)


def guardar_ficha_tecnica(maquina_id, filas):
    """Sustituye de golpe la ficha técnica de la máquina por [filas] ([{nombre, valor}] o parejas, en orden)."""
    antes = _ficha_en_texto(ficha_tecnica(maquina_id))
    _guardar_ficha_tecnica_sin_registro(maquina_id, filas)
    _usuarios.auditar("maquinas", "editar", mapa_rutas_completas().get(maquina_id, ""),
                      cambios=_usuarios.diferencias({"ficha": antes}, {"ficha": _ficha_en_texto(ficha_tecnica(maquina_id))},
                                                    {"ficha": "Ficha técnica"}))


def borrar_maquina(id_maquina):
    nombre = mapa_rutas_completas().get(id_maquina, "")
    con = _conn()
    n_sub = len(_descendientes(con, id_maquina)) - 1
    con.close()
    _borrar_maquina_sin_registro(id_maquina)
    _usuarios.auditar("maquinas", "borrar", nombre,
                      detalle=(f"Con {n_sub} submáquinas; " if n_sub > 0 else "") +
                              "sus trabajos se conservan, sin máquina asignada")

