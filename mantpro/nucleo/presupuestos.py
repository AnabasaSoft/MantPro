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

"""Presupuesto anual de mantenimiento, por sede o por máquina, comparado con el coste real.

- Cada presupuesto es de un AÑO y de una sede o de una máquina (que suma sus submáquinas). Son
  independientes: los de las máquinas no tienen por qué sumar el de su sede.
- Se escribe el importe del año y se reparte en 12 partes iguales, o se ponen los 12 importes a mano
  (`meses`, JSON): entonces el del año es su suma.
- El gasto es el de «Costes» (nucleo/costes.py): repuestos, mano de obra y contratas.
- Avisa al llegar al 80 % («cerca») y al pasarse («pasado»). Solo para administradores.

`clave` identifica el presupuesto igual en todos los equipos («2026:sede:<uuid>»), así que el mismo
presupuesto puesto en dos PCs sin conexión es un solo registro al sincronizar.

Lógica pura (sin Qt): el PC y MantPro Web solo pintan lo que devuelve. Vive en mantenimiento.db."""

import json
from datetime import date

from . import consumos, costes, maquinas, sedes, usuarios
from .conexion_bd import sqlite3

SEDE, MAQUINA = "sede", "maquina"
CERCA, PASADO = "cerca", "pasado"
PORCENTAJE_AVISO = 80
ANIO_MIN, ANIO_MAX = 2000, 2100
IMPORTE_MAX = 1_000_000_000
AVISOS_DASHBOARD = 6


def inicializar():
    con = usuarios._conn()
    con.execute("""
        CREATE TABLE IF NOT EXISTS presupuestos (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            uuid        TEXT UNIQUE,
            clave       TEXT NOT NULL UNIQUE,
            anio        INTEGER NOT NULL,
            ambito      TEXT NOT NULL,
            sede_id     INTEGER,
            maquina_id  INTEGER,
            importe     REAL NOT NULL,
            meses       TEXT
        )
    """)
    con.commit()
    con.close()


# ---------------------------------------------------------------- importes

def repartir(importe):
    """[importe] en 12 partes iguales, en céntimos exactos (el pico, en diciembre)."""
    centimos = round(importe * 100)
    parte = centimos // 12
    return [parte / 100] * 11 + [(centimos - parte * 11) / 100]


def _importe(valor, minimo=0.0):
    """El importe escrito, en céntimos, o ValueError «importe»."""
    n = consumos.numero(valor)
    if n is None or n < minimo or n > IMPORTE_MAX:
        raise ValueError("importe")
    return round(n, 2)


def validar(importe, meses=None):
    """(importe del año, los 12 importes o None) a partir de lo escrito. Con [meses] (12 textos o números;
    vacío = 0) manda su suma y no se mira [importe]. ValueError «importe» si algo no vale o el año queda en 0."""
    if meses is None:
        total, limpios = _importe(importe), None
    else:
        if len(meses) != 12:
            raise ValueError("importe")
        limpios = [0.0 if m is None or str(m).strip() == "" else _importe(m) for m in meses]
        total = round(sum(limpios), 2)
        if limpios == repartir(total):
            limpios = None                   # son las 12 partes iguales de siempre
    if total <= 0 or total > IMPORTE_MAX:
        raise ValueError("importe")
    return total, limpios


def _doce(fila):
    """Los 12 importes mensuales de un presupuesto guardado."""
    try:
        meses = [float(x) for x in json.loads(fila["meses"])] if fila["meses"] else None
    except (TypeError, ValueError):
        meses = None
    return meses if meses and len(meses) == 12 else repartir(fila["importe"])


# ---------------------------------------------------------------- de quién es cada presupuesto

def _uuid_de(ambito, destino):
    if ambito == MAQUINA:
        return maquinas.asegurar_uuids([destino]).get(int(destino))
    con = usuarios._conn()
    con.execute("UPDATE sedes SET uuid = lower(hex(randomblob(16))) WHERE id = ? AND uuid IS NULL", (destino,))
    fila = con.execute("SELECT uuid FROM sedes WHERE id = ?", (destino,)).fetchone()
    con.commit()
    con.close()
    return fila[0] if fila else None


def _nombres():
    """({id de sede: nombre}, {id de máquina: ruta}, {id de máquina: su sede})."""
    from .. import idiomas
    de_sedes = {s["id"]: s["nombre"] for s in sedes.listar(incluir_inactivas=True)}
    if len(de_sedes) == 1:                   # sin varias sedes no se habla de «sede» en ninguna pantalla
        de_sedes = {i: idiomas.t("pres_todo") for i in de_sedes}
    return de_sedes, maquinas.mapa_rutas_completas(), {m["id"]: m.get("sede_id") for m in maquinas.listar_maquinas()}


def destinos(anio, sede=None):
    """[(«sede» o «maquina», id, nombre)] que todavía no tienen presupuesto en [anio], de [sede] (None = todas)."""
    usados = {(f["ambito"], f["destino"]) for f in _filas(anio)}
    de_sedes, rutas, sede_de = _nombres()
    activas = {s["id"] for s in sedes.listar()}
    lista = [(SEDE, i, n) for i, n in de_sedes.items() if i in activas and sedes.de_la_sede(i, sede)]
    lista += [(MAQUINA, i, r) for i, r in sorted(rutas.items(), key=lambda x: x[1].casefold())
              if sedes.de_la_sede(sede_de.get(i), sede)]
    return [d for d in lista if (d[0], d[1]) not in usados]


# ---------------------------------------------------------------- lectura

def _filas(anio=None, presupuesto_id=None):
    """Los guardados, con `destino` (id de la sede o de la máquina). Los que todavía no saben de quién son (su
    sede o su máquina no ha bajado aún de la nube) no se enseñan: sin esto parecerían de la sede principal."""
    donde, valores = [], []
    if anio is not None:
        donde.append("p.anio = ?")
        valores.append(int(anio))
    if presupuesto_id is not None:
        donde.append("p.id = ?")
        valores.append(presupuesto_id)
    con = usuarios._conn()
    filas = [dict(f) for f in con.execute(
        "SELECT p.*, s.uuid AS uuid_principal FROM presupuestos p LEFT JOIN sedes s ON s.principal = 1"
        + (" WHERE " + " AND ".join(donde) if donde else "") + " GROUP BY p.id ORDER BY p.id", valores).fetchall()]
    con.close()
    principal = sedes.principal_id()
    salida = []
    for f in filas:
        if f["ambito"] == MAQUINA:
            f["destino"] = f["maquina_id"]
        elif f["sede_id"] is None and f["clave"].split(":", 2)[-1] != f["uuid_principal"]:
            f["destino"] = None
        else:
            f["destino"] = f["sede_id"] if f["sede_id"] is not None else principal
        if f["destino"] is not None:
            salida.append(f)
    return salida


def anios(sede=None, hoy=None):
    """Años que se pueden elegir (enteros, del más nuevo al más antiguo): los que tienen presupuesto o
    trabajos, el actual y el siguiente (el presupuesto se prepara antes de que empiece)."""
    actual = (hoy or date.today()).year
    lista = {actual, actual + 1} | {f["anio"] for f in _filas()}
    lista |= {int(a) for a in maquinas.anios_disponibles(sede) if a.isdigit() and ANIO_MIN <= int(a) <= ANIO_MAX}
    return sorted(lista, reverse=True)


def nivel(gastado, importe):
    """None, «cerca» (80 % o más) o «pasado» (más de lo presupuestado)."""
    gastado, importe = round(gastado, 2), round(importe, 2)
    if gastado > importe:
        return PASADO
    return CERCA if gastado * 100 >= importe * PORCENTAJE_AVISO else None


def porcentaje(gastado, importe):
    """Entero para enseñar. Nunca un 100 % engañoso: hacia abajo si no se ha llegado, hacia arriba si se ha pasado."""
    gastado, importe = round(gastado * 100), round(importe * 100)
    if importe <= 0:
        return 0
    return -(-gastado * 100 // importe) if gastado > importe else gastado * 100 // importe


def listar(anio, sede=None, hoy=None):
    """Los presupuestos de [anio] con su gasto real: [{id, ambito, destino, nombre, importe, a_mano (importes
    puestos mes a mes), meses (12 importes), gastado, gastado_mes (12), quedan, previsto (lo presupuestado hasta
    este mes), porcentaje, nivel, sin_precio (el gasto se queda corto)}], las sedes primero. [sede]: solo los de
    esa sede y sus máquinas (None = todas)."""
    filas = _filas(anio)
    if not filas:
        return []
    hoy = hoy or date.today()
    anio = int(anio)
    cerrados = 12 if anio < hoy.year else 0 if anio > hoy.year else hoy.month
    de_sedes, rutas, sede_de = _nombres()
    desde, hasta = f"{anio:04d}-01-01", f"{anio:04d}-12-31"
    trabajos = {}

    def de(cual):                            # los de una sede (o todos, None), una sola vez
        if cual not in trabajos:
            trabajos[cual] = costes._trabajos_con_coste(desde, hasta, cual)
        return trabajos[cual]

    salida = []
    for f in filas:
        if f["ambito"] == MAQUINA:
            if f["destino"] not in rutas or not sedes.de_la_sede(sede_de.get(f["destino"]), sede):
                continue
            nombre, suyas = rutas[f["destino"]], set(maquinas.descendientes_ids(f["destino"]))
            propios = [t for t in de(None) if t["maquina_id"] in suyas]
        else:
            if f["destino"] not in de_sedes or not sedes.de_la_sede(f["destino"], sede):
                continue
            nombre, propios = de_sedes[f["destino"]], de(f["destino"])
        por_mes = [0.0] * 12
        for t in propios:
            mes = t["fecha"][5:7]
            if mes.isdigit() and 1 <= int(mes) <= 12:
                por_mes[int(mes) - 1] += t["importe"]
        por_mes = [round(x, 2) for x in por_mes]
        gastado, meses = round(sum(por_mes), 2), _doce(f)
        salida.append({"id": f["id"], "anio": anio, "ambito": f["ambito"], "destino": f["destino"], "nombre": nombre,
                       "importe": f["importe"], "a_mano": bool(f["meses"]), "meses": meses, "gastado": gastado,
                       "gastado_mes": por_mes, "quedan": round(f["importe"] - gastado, 2),
                       "previsto": round(sum(meses[:cerrados]), 2),
                       "porcentaje": porcentaje(gastado, f["importe"]), "nivel": nivel(gastado, f["importe"]),
                       "sin_precio": any(t["sin_precio"] for t in propios)})
    salida.sort(key=lambda p: (p["ambito"] != SEDE, p["nombre"].casefold()))
    return salida


def obtener(presupuesto_id):
    """{id, anio, ambito, destino, nombre, importe, a_mano, meses} o None."""
    filas = _filas(presupuesto_id=presupuesto_id)
    if not filas:
        return None
    f = filas[0]
    de_sedes, rutas, _ = _nombres()
    nombre = (rutas if f["ambito"] == MAQUINA else de_sedes).get(f["destino"])
    if nombre is None:
        return None
    return {"id": f["id"], "anio": f["anio"], "ambito": f["ambito"], "destino": f["destino"], "nombre": nombre,
            "importe": f["importe"], "a_mano": bool(f["meses"]), "meses": _doce(f)}


def para_dashboard(sede=None, hoy=None):
    """La tarjeta del Dashboard: los de las sedes, siempre, y los de las máquinas que ya avisan, los que peor
    van primero. {"anio", "lineas" (como listar), "mas"} o None si no hay nada que enseñar."""
    hoy = hoy or date.today()
    ver = [p for p in listar(hoy.year, sede, hoy) if p["ambito"] == SEDE or p["nivel"]]
    if not ver:
        return None
    ver.sort(key=lambda p: -p["porcentaje"])
    return {"anio": hoy.year, "lineas": ver[:AVISOS_DASHBOARD], "mas": max(0, len(ver) - AVISOS_DASHBOARD)}


# ---------------------------------------------------------------- altas, cambios y bajas (solo administradores)

def _texto_importe(importe, meses):
    texto = f"{importe:.2f}"
    return texto + (" (" + " · ".join(f"{m:.2f}" for m in meses) + ")" if meses else "")


def crear(anio, ambito, destino, importe, meses=None, usuario=None):
    """Pone el presupuesto de [anio] a una sede o a una máquina. Devuelve su id. ValueError: «solo_admin»,
    «anio», «destino» (no existe), «existe» (ya tiene el de ese año) o «importe»."""
    usuarios.exigir_admin(usuario)
    try:
        anio, destino = int(anio), int(destino)
    except (TypeError, ValueError):
        raise ValueError("destino") from None
    if not ANIO_MIN <= anio <= ANIO_MAX:
        raise ValueError("anio")
    de_sedes, rutas, _ = _nombres()
    nombre = {SEDE: de_sedes, MAQUINA: rutas}.get(ambito, {}).get(destino)
    if nombre is None:
        raise ValueError("destino")
    importe, meses = validar(importe, meses)
    clave = f"{anio}:{ambito}:{_uuid_de(ambito, destino)}"
    con = usuarios._conn()
    try:
        nuevo = con.execute(
            "INSERT INTO presupuestos (clave, anio, ambito, sede_id, maquina_id, importe, meses) VALUES (?,?,?,?,?,?,?)",
            (clave, anio, ambito, sedes.guardable(destino) if ambito == SEDE else None,
             destino if ambito == MAQUINA else None, importe, json.dumps(meses) if meses else None)).lastrowid
        con.commit()
    except sqlite3.IntegrityError:
        raise ValueError("existe") from None
    finally:
        con.close()
    usuarios.auditar("maquinas", "crear", nombre, f"Presupuesto de {anio}", objeto_id=nuevo,
                     cambios=[{"campo": "Presupuesto", "antes": "", "despues": _texto_importe(importe, meses)}])
    return nuevo


def editar(presupuesto_id, importe, meses=None, usuario=None):
    """Cambia los importes. ValueError: «solo_admin», «destino» (ya no existe) o «importe»."""
    usuarios.exigir_admin(usuario)
    antes = obtener(presupuesto_id)
    if antes is None:
        raise ValueError("destino")
    importe, meses = validar(importe, meses)
    previo = _texto_importe(antes["importe"], antes["meses"] if antes["a_mano"] else None)
    nuevo = _texto_importe(importe, meses)
    if previo == nuevo:
        return
    con = usuarios._conn()
    con.execute("UPDATE presupuestos SET importe = ?, meses = ? WHERE id = ?",
                (importe, json.dumps(meses) if meses else None, presupuesto_id))
    con.commit()
    con.close()
    usuarios.auditar("maquinas", "editar", antes["nombre"], f"Presupuesto de {antes['anio']}", objeto_id=presupuesto_id,
                     cambios=[{"campo": "Presupuesto", "antes": previo, "despues": nuevo}])


def borrar(presupuesto_id, usuario=None):
    """Quita el presupuesto (los trabajos y sus costes no se tocan)."""
    usuarios.exigir_admin(usuario)
    antes = obtener(presupuesto_id)
    if antes is None:
        return
    con = usuarios._conn()
    con.execute("DELETE FROM presupuestos WHERE id = ?", (presupuesto_id,))
    con.commit()
    con.close()
    usuarios.auditar("maquinas", "borrar", antes["nombre"], f"Presupuesto de {antes['anio']}", objeto_id=presupuesto_id)


# ---------------------------------------------------------------- Excel

def nombre_fichero(anio):
    from .. import idiomas
    return f"{idiomas.t('pres_fichero')}_{int(anio)}.xlsx"


def excel(destino, anio, filas, usuario=None):
    """Hoja con el resumen de cada presupuesto y hoja mes a mes. [filas]: las de listar."""
    usuarios.exigir_admin(usuario)
    import xlsxwriter

    from ..idiomas import t
    mon = consumos.moneda()
    libro = xlsxwriter.Workbook(destino, {"in_memory": True, "strings_to_formulas": False, "strings_to_urls": False})
    cabecera = libro.add_format({"bold": True, "bg_color": "#2c3e50", "font_color": "white"})
    dinero = libro.add_format({"num_format": "#,##0.00"})
    colores = {CERCA: libro.add_format({"num_format": "0%", "font_color": "#e67e22", "bold": True}),
               PASADO: libro.add_format({"num_format": "0%", "font_color": "#c0392b", "bold": True}),
               None: libro.add_format({"num_format": "0%"})}
    h1 = libro.add_worksheet(f"{t('pres_presupuesto')} {int(anio)}"[:31])
    for c, texto in enumerate((t("pres_para"), f"{t('pres_presupuesto')} ({mon})", f"{t('pres_gastado')} ({mon})", "%",
                               f"{t('pres_quedan')} ({mon})", f"{t('pres_previsto')} ({mon})")):
        h1.write(0, c, texto, cabecera)
    for f, p in enumerate(filas, start=1):
        h1.write(f, 0, p["nombre"])
        h1.write(f, 1, p["importe"], dinero)
        h1.write(f, 2, p["gastado"], dinero)
        h1.write(f, 3, p["porcentaje"] / 100, colores[p["nivel"]])
        h1.write(f, 4, p["quedan"], dinero)
        h1.write(f, 5, p["previsto"], dinero)
    if any(p["sin_precio"] for p in filas):
        h1.write(len(filas) + 2, 0, t("pres_nota_sin_precio"))
    h1.set_column(0, 0, 45)
    h1.set_column(1, 5, 20)
    h2 = libro.add_worksheet(t("pres_mes_hoja")[:31])
    for c, texto in enumerate((t("pres_para"), t("pres_mes"), f"{t('pres_presupuesto')} ({mon})",
                               f"{t('pres_gastado')} ({mon})", f"{t('pres_diferencia')} ({mon})")):
        h2.write(0, c, texto, cabecera)
    f = 1
    for p in filas:
        for m in range(12):
            h2.write(f, 0, p["nombre"])
            h2.write(f, 1, t(f"mes_{m + 1:02d}"))
            h2.write(f, 2, p["meses"][m], dinero)
            h2.write(f, 3, p["gastado_mes"][m], dinero)
            h2.write(f, 4, round(p["meses"][m] - p["gastado_mes"][m], 2), dinero)
            f += 1
    h2.set_column(0, 0, 45)
    h2.set_column(1, 4, 20)
    libro.close()
