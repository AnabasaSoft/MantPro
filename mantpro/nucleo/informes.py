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

"""Informes configurables: el administrador elige datos (trabajos o máquinas), columnas, periodo, filtros y agrupación,
y los guarda para repetirlos. Son de toda la empresa (se sincronizan) y solo los ven los administradores.

- La definición se guarda en JSON (`definicion`); la máquina del filtro va en su columna (`maquina_id`) para que la
  sincronización traduzca su id en cada equipo.
- El periodo puede ser relativo («mes anterior», «este año»…): el mismo informe sirve cada mes.
- Todo se calcula a partir de conjuntos de trabajos (`_medidas`): una fila, un grupo o el total. Así el total de un
  informe de máquinas no cuenta dos veces los trabajos de las submáquinas.
- La sede no se guarda: vale la elegida en la ventana principal, como en las demás pantallas.

Lógica pura (sin Qt): el PC y MantPro Web solo pintan lo que devuelve `calcular`. Vive en mantenimiento.db."""

import calendar
import json
import re
from datetime import date, datetime

from . import almacen, almacenes, consumos, contratas, criticidad, estadisticas, historial, mano_obra, maquinas, sedes, usuarios
from .conexion_bd import sqlite3

TRABAJOS, MAQUINAS, ARTICULOS, MOVIMIENTOS = "trabajos", "maquinas", "articulos", "movimientos"
DATOS = {TRABAJOS: "hdr_trabajos", MAQUINAS: "inf_maquinas", ARTICULOS: "inf_articulos", MOVIMIENTOS: "inf_movimientos"}
ALMACEN = (ARTICULOS, MOVIMIENTOS)                     # los del almacén
CON_MAQUINA = (TRABAJOS, MAQUINAS, ARTICULOS)          # se pueden limitar a una máquina (artículos: sus repuestos)
CON_PERSONA = (TRABAJOS, MAQUINAS, MOVIMIENTOS)        # y a un técnico (movimientos: quién lo hizo)
NOMBRE_MAX, TEXTO_MAX = 100, 100

# columna: (clave del rótulo, clase). Clases: texto, fecha, entero, decimal (horas, días), cantidad (en la unidad del
# artículo: solo se suma si todos llevan la misma) y dinero
_NUMEROS = {"averias": ("hdr_averias", "entero"), "preventivos": ("hdr_preventivos", "entero"),
            "horas_paro": ("hdr_horas_paro", "decimal"), "mtbf": ("inf_mtbf", "decimal"), "mttr": ("inf_mttr", "decimal"),
            "horas": ("inf_horas", "decimal"), "mano_obra": ("lbl_mano_obra", "dinero"),
            "coste_repuestos": ("inf_coste_repuestos", "dinero"), "coste_contrata": ("inf_coste_contrata", "dinero"),
            "total": ("inf_coste_total", "dinero")}
_E_S = {"entradas": ("txt_entradas", "cantidad"), "salidas": ("txt_salidas", "cantidad"),
        "valor_entradas": ("inf_valor_entradas", "dinero"), "valor_salidas": ("inf_valor_salidas", "dinero")}
_ARTICULO = {"codigo": ("aud_f_codigo", "texto"), "articulo": ("rev_col_articulo", "texto")}
_SITIO = {"almacen": ("lbl_almacen", "texto"), "ubicacion": ("lbl_ubicacion", "texto"), "proveedor": ("prov_lbl_habitual", "texto")}
COLUMNAS = {
    TRABAJOS: {"fecha": ("aud_f_fecha", "fecha"), "maquina": ("hdr_maquina", "texto"), "clase": ("clase_hdr", "texto"),
               "zona": ("lbl_zona", "texto"), "sede": ("alm_lbl_sede", "texto"), "tecnico": ("hdr_tecnico", "texto"), "descripcion": ("aud_f_descripcion", "texto"),
               "etiquetas": ("aud_f_etiquetas", "texto"), "contrata": ("hdr_contrata", "texto"),
               "repuestos": ("lbl_repuestos_corto", "texto"),
               **{c: _NUMEROS[c] for c in ("horas_paro", "horas", "mano_obra", "coste_repuestos", "coste_contrata", "total")}},
    MAQUINAS: {"maquina": ("hdr_maquina", "texto"), "clase": ("clase_hdr", "texto"), "zona": ("lbl_zona", "texto"),
               "sede": ("alm_lbl_sede", "texto"), "ultimo": ("inf_ultimo", "fecha"), "trabajos": ("hdr_trabajos", "entero"), **_NUMEROS},
    ARTICULOS: {**_ARTICULO, "descripcion": ("aud_f_descripcion", "texto"), **_SITIO, "estado": ("hdr_estado", "texto"),
                "stock": ("lbl_stock_actual", "cantidad"), "minimo": ("lbl_stock_minimo", "cantidad"),
                "unidad": ("lbl_unidad", "texto"), "precio": ("tar_campo_precio", "dinero"),
                "valor": ("inf_valor_stock", "dinero"), **_E_S, "ultimo": ("inf_ult_mov", "fecha")},
    MOVIMIENTOS: {"fecha": ("aud_f_fecha", "fecha"), **_ARTICULO, **_SITIO, "movimiento": ("inf_movimiento", "texto"),
                  "motivo": ("inf_motivo", "texto"), "usuario": ("aud_usuario", "texto"), "unidad": ("lbl_unidad", "texto"), **_E_S},
}
POR_DEFECTO = {TRABAJOS: ["fecha", "maquina", "tecnico", "descripcion", "horas_paro", "horas", "total"],
               MAQUINAS: ["maquina", "trabajos", "averias", "horas_paro", "mtbf", "mttr", "total"],
               ARTICULOS: ["codigo", "articulo", "almacen", "stock", "minimo", "unidad", "precio", "valor", "salidas"],
               MOVIMIENTOS: ["fecha", "codigo", "articulo", "movimiento", "motivo", "usuario", "unidad", "entradas", "salidas"]}
ORDEN = {TRABAJOS: "fecha", MAQUINAS: "total", ARTICULOS: "valor", MOVIMIENTOS: "fecha"}        # el de partida
PERIODOS = {"mes": "inf_per_mes", "mes_anterior": "inf_per_mes_anterior", "anio": "inf_per_anio",
            "anio_anterior": "inf_per_anio_anterior", "12_meses": "inf_per_12", "todo": "inf_per_todo", "fechas": "inf_per_fechas"}
AGRUPAR = {TRABAJOS: {"": "inf_sin_agrupar", "maquina": "hdr_maquina", "clase": "clase_hdr", "zona": "lbl_zona",
                      "sede": "alm_lbl_sede", "tecnico": "hdr_tecnico", "tipo": "inf_tipo", "contrata": "hdr_contrata", "mes": "pres_mes"},
           MAQUINAS: {"": "inf_sin_agrupar", "clase": "clase_hdr", "zona": "lbl_zona", "sede": "alm_lbl_sede"},
           ARTICULOS: {"": "inf_sin_agrupar", "almacen": "lbl_almacen", "proveedor": "prov_lbl_habitual", "estado": "hdr_estado"},
           MOVIMIENTOS: {"": "inf_sin_agrupar", "articulo": "rev_col_articulo", "almacen": "lbl_almacen",
                         "proveedor": "prov_lbl_habitual", "movimiento": "inf_movimiento", "usuario": "aud_usuario", "mes": "pres_mes"}}
_TIPOS_TRABAJO = {"": "filtro_todos", "averias": "hdr_averias", "preventivos": "hdr_preventivos", "otros": "inf_otros"}
MOVIMIENTO = {"entrada": "inf_mov_entrada", "salida": "inf_mov_salida", "traspaso": "inf_mov_traspaso", "traslado": "inf_mov_traslado"}
TIPOS = {TRABAJOS: _TIPOS_TRABAJO, MAQUINAS: _TIPOS_TRABAJO,
         ARTICULOS: {"": "filtro_todos", "bajo": "titulo_informe_bajo_minimo", "sin_mov": "inf_sin_mov"},
         MOVIMIENTOS: {"": "filtro_todos", **MOVIMIENTO}}


def _t(clave, **valores):
    from ..idiomas import t
    return t(clave).format(**valores) if valores else t(clave)


def inicializar():
    con = usuarios._conn()
    con.execute("""
        CREATE TABLE IF NOT EXISTS informes (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            uuid        TEXT UNIQUE,
            nombre      TEXT NOT NULL,
            maquina_id  INTEGER,
            definicion  TEXT NOT NULL
        )
    """)
    con.commit()
    con.close()


# ---------------------------------------------------------------- definición

def nueva(datos=TRABAJOS):
    """La definición de partida de un informe."""
    return {"datos": datos, "columnas": list(POR_DEFECTO[datos]), "periodo": "mes", "desde": "", "hasta": "", "agrupar": "",
            "solo_totales": False, "orden": ORDEN[datos], "descendente": datos != TRABAJOS,
            "tipo": "", "tecnico": "", "texto": "", "principales": False, "con_maquina": False}


def _fecha(valor):
    try:
        return datetime.strptime(str(valor or "").strip(), "%Y-%m-%d").strftime("%Y-%m-%d")
    except ValueError:
        return ""


def limpiar(d):
    """[d] con solo lo que se conoce y valores válidos (lo puede haber escrito otra versión o la web). Lo que no vale
    vuelve a su valor de partida."""
    d = d if isinstance(d, dict) else {}
    datos = d.get("datos") if isinstance(d.get("datos"), str) and d["datos"] in DATOS else TRABAJOS
    r = nueva(datos)
    pedidas = d.get("columnas") if isinstance(d.get("columnas"), (list, tuple)) else r["columnas"]
    r["columnas"] = [c for c in COLUMNAS[datos] if c in pedidas]          # siempre en el mismo orden
    for campo, validos in (("periodo", PERIODOS), ("agrupar", AGRUPAR[datos]), ("orden", COLUMNAS[datos]), ("tipo", TIPOS[datos])):
        if isinstance(d.get(campo), str) and d[campo] in validos:
            r[campo] = d[campo]
    for campo in ("solo_totales", "descendente", "principales", "con_maquina"):
        r[campo] = bool(d.get(campo, r[campo]))
    for campo in ("tecnico", "texto"):
        r[campo] = str(d.get(campo) or "").strip()[:TEXTO_MAX]
    if r["periodo"] == "fechas":
        r["desde"], r["hasta"] = _fecha(d.get("desde")), _fecha(d.get("hasta"))
    if datos != MAQUINAS:
        r["principales"] = False
    if datos not in CON_PERSONA:
        r["tecnico"] = ""
    if datos not in CON_MAQUINA:
        r["con_maquina"] = False
    if not r["agrupar"]:
        r["solo_totales"] = False
    return r


def _validar(nombre, definicion, maquina_id):
    nombre = " ".join(str(nombre or "").split())[:NOMBRE_MAX]
    if not nombre:
        raise ValueError("nombre")
    d = limpiar(definicion)
    if not d["columnas"]:
        raise ValueError("columnas")
    if d["periodo"] == "fechas" and (not d["desde"] or not d["hasta"] or d["desde"] > d["hasta"]):
        raise ValueError("fechas")
    if maquina_id is not None and maquina_id not in maquinas.mapa_rutas_completas():
        raise ValueError("maquina")
    d["con_maquina"] = maquina_id is not None and d["datos"] in CON_MAQUINA
    return nombre, d


def listar():
    """Los informes guardados [{id, nombre, maquina_id, definicion}], por nombre."""
    con = usuarios._conn()
    filas = [dict(f) for f in con.execute("SELECT id, nombre, maquina_id, definicion FROM informes").fetchall()]
    con.close()
    for f in filas:
        try:
            f["definicion"] = limpiar(json.loads(f["definicion"]))
        except (TypeError, ValueError):
            f["definicion"] = nueva()
    return sorted(filas, key=lambda f: (f["nombre"].casefold(), f["id"]))


def obtener(informe_id):
    return next((f for f in listar() if f["id"] == informe_id), None)


def guardar(nombre, definicion, maquina_id=None, informe_id=None, usuario=None):
    """Crea el informe o, con [informe_id], lo cambia. Devuelve su id. ValueError: «solo_admin», «nombre», «repetido»,
    «columnas» (ninguna), «fechas», «maquina» (no existe) o «no_existe»."""
    usuarios.exigir_admin(usuario)
    nombre, d = _validar(nombre, definicion, maquina_id)
    if not d["con_maquina"]:
        maquina_id = None
    todos = listar()
    if informe_id is not None and not any(f["id"] == informe_id for f in todos):
        raise ValueError("no_existe")
    if any(f["nombre"].casefold() == nombre.casefold() and f["id"] != informe_id for f in todos):
        raise ValueError("repetido")
    texto = json.dumps(d, ensure_ascii=False, sort_keys=True)
    con = usuarios._conn()
    try:
        if informe_id is None:
            informe_id = con.execute("INSERT INTO informes (nombre, maquina_id, definicion) VALUES (?,?,?)",
                                     (nombre, maquina_id, texto)).lastrowid
            accion = "crear"
        else:
            con.execute("UPDATE informes SET nombre=?, maquina_id=?, definicion=? WHERE id=?", (nombre, maquina_id, texto, informe_id))
            accion = "editar"
        con.commit()
    finally:
        con.close()
    usuarios.auditar("configuracion", accion, nombre, "Informe configurable", objeto_id=informe_id)
    return informe_id


def borrar(informe_id, usuario=None):
    """Borra el informe guardado (los trabajos no se tocan)."""
    usuarios.exigir_admin(usuario)
    antes = obtener(informe_id)
    if antes is None:
        return
    con = usuarios._conn()
    con.execute("DELETE FROM informes WHERE id = ?", (informe_id,))
    con.commit()
    con.close()
    usuarios.auditar("configuracion", "borrar", antes["nombre"], "Informe configurable", objeto_id=informe_id)


def olvidar_maquinas(ids):
    """Al borrar máquinas: sus informes se quedan sin ella y lo avisan (no pasan a contar todas)."""
    con = usuarios._conn()
    try:
        con.executemany("UPDATE informes SET maquina_id = NULL WHERE maquina_id = ?", [(i,) for i in ids])
        con.commit()
    except sqlite3.OperationalError:
        pass                                 # base antigua sin la tabla (aún sin inicializar)
    finally:
        con.close()


# ---------------------------------------------------------------- periodo

def rango(d, hoy=None):
    """(desde, hasta) «AAAA-MM-DD» del periodo, o (None, None) si es todo."""
    hoy = hoy or date.today()

    def mes(anio, m):
        return f"{anio:04d}-{m:02d}-01", f"{anio:04d}-{m:02d}-{calendar.monthrange(anio, m)[1]:02d}"
    p = d["periodo"]
    if p == "mes":
        return mes(hoy.year, hoy.month)
    if p == "mes_anterior":
        return mes(hoy.year - (hoy.month == 1), hoy.month - 1 or 12)
    if p in ("anio", "anio_anterior"):
        anio = hoy.year - (p == "anio_anterior")
        return f"{anio:04d}-01-01", f"{anio:04d}-12-31"
    if p == "12_meses":                      # el mes actual y los 11 anteriores, como el Dashboard
        anio, m = (hoy.year, 1) if hoy.month == 12 else (hoy.year - 1, hoy.month + 1)
        return mes(anio, m)[0], mes(hoy.year, hoy.month)[1]
    if p == "fechas":
        return d["desde"], d["hasta"]
    return None, None


def texto_periodo(d, hoy=None):
    from ..idiomas import formato_fecha_localizada as f
    desde, hasta = rango(d, hoy)
    return _t("inf_per_todo") if desde is None else f"{f(desde)} – {f(hasta)}"


# ---------------------------------------------------------------- cálculo

def _es_averia(tags):
    return estadisticas._es(tags, "avería") or estadisticas._es(tags, "averia")


def _leer_trabajos(d, maquina_id, sede, hoy):
    """Los trabajos que entran en el informe, con todo lo que se puede enseñar de cada uno."""
    desde, hasta = rango(d, hoy)
    sql = ("SELECT id, fecha, maquina_id, descripcion, tags, usuario_nombre, horas_paro, contrata_nombre, contrata_importe, "
           "sede_id FROM tareas WHERE fecha IS NOT NULL AND fecha != '' AND " + sedes.condicion(sede))
    valores = []
    if desde:
        sql += " AND fecha BETWEEN ? AND ?"
        valores += [desde, hasta]
    con = usuarios._conn()
    filas = [dict(f) for f in con.execute(sql + " ORDER BY fecha, id", valores).fetchall()]
    con.close()
    suyas = set(maquinas.descendientes_ids(maquina_id)) if maquina_id is not None else None
    buscado = d["texto"].casefold()
    lista = []
    for f in filas:
        f["averia"], f["preventivo"] = _es_averia(f["tags"]), estadisticas.es_preventivo(f["tags"])
        f["tecnico"] = (f["usuario_nombre"] or "").strip() or usuarios.ETIQUETA_HISTORICO
        f["descripcion"] = historial.texto_visible(f["descripcion"])
        if suyas is not None and f["maquina_id"] not in suyas:
            continue
        if d["tecnico"] and f["tecnico"] != d["tecnico"]:
            continue
        if (d["tipo"] == "averias" and not f["averia"]) or (d["tipo"] == "preventivos" and not f["preventivo"]) \
                or (d["tipo"] == "otros" and (f["averia"] or f["preventivo"])):
            continue
        if buscado and buscado not in f"{f['descripcion']} {f['tags'] or ''}".casefold():
            continue
        lista.append(f)
    ids = [f["id"] for f in lista]
    usados, tiempos = consumos.materiales_de_trabajos(ids), mano_obra.tiempos_de(ids)
    importes = contratas.importes_de(ids)
    for f in lista:
        mats, tiempo = usados.get(f["id"], []), tiempos.get(f["id"])
        f["mats"] = mats
        f["coste_repuestos"], falta = consumos.coste(mats) if mats else (0.0, False)
        f["horas"] = tiempo["horas"] if tiempo else 0.0
        f["mano_obra"] = (tiempo["importe"] or 0.0) if tiempo else 0.0
        f["coste_contrata"] = importes.get(f["id"], 0.0)
        f["sin_precio"] = bool(falta or (tiempo and tiempo["importe"] is None))
    return lista


def medidas(trabajos):
    """Los números de un conjunto de trabajos (una fila, un grupo o el total)."""
    averias = [t for t in trabajos if t["averia"]]
    paradas = [float(t["horas_paro"]) for t in averias if t["horas_paro"] is not None]
    fechas = []
    for t in averias:
        try:
            fechas.append(datetime.strptime(t["fecha"], "%Y-%m-%d"))
        except ValueError:
            pass
    r = {"trabajos": len(trabajos), "averias": len(averias), "preventivos": sum(t["preventivo"] for t in trabajos),
         "horas_paro": sum(paradas), "mttr": sum(paradas) / len(paradas) if paradas else None,
         "mtbf": (max(fechas) - min(fechas)).days / (len(fechas) - 1) if len(fechas) > 1 else None,
         "ultimo": max((t["fecha"] for t in trabajos), default="")}
    for c in ("horas", "mano_obra", "coste_repuestos", "coste_contrata"):
        r[c] = sum(t[c] for t in trabajos)
    r["total"] = r["mano_obra"] + r["coste_repuestos"] + r["coste_contrata"]
    return r


def leer_trabajos(periodo, hoy=None):
    """Todos los trabajos de un periodo de PERIODOS, con sus costes (para nucleo/criticidad.py)."""
    return _leer_trabajos(limpiar({"periodo": periodo}), None, None, hoy)


def personas(db, elegida=""):
    """Los nombres para el filtro «Técnico»: los de los trabajos y los de los movimientos del almacén (y el [elegida])."""
    con = almacen._conn()
    otros = {(f[0] or "").strip() for f in con.execute("SELECT DISTINCT usuario_nombre FROM movimientos").fetchall()}
    con.close()
    nombres = historial.tecnicos(db)
    return nombres + sorted((otros | {elegida}) - set(nombres) - {""}, key=str.casefold)


def _leer_almacen(d, maquina_id, sede, hoy):
    """Los artículos o los movimientos que entran en el informe, de los almacenes que se ven desde [sede]. El programa no
    guarda a qué precio se movió cada cosa: todo se valora al precio actual del artículo."""
    from . import ficha_stock, proveedores
    ids = almacenes.ids_de_sede(sede)
    nombres_alm = almacenes.nombres()
    de_proveedor = {p["id"]: p["nombre"] for p in proveedores.listar_proveedores(incluir_contratas=True)}
    sitios, articulos = {}, {}
    for m in almacen.listar_materiales(almacen_ids=ids):
        sec = m["seccion_id"]
        if sec not in sitios:
            sitios[sec] = ficha_stock.ubicacion(sec) if sec else ""
        estado = "inf_est_sin" if m["stock_actual"] <= 0 else "inf_est_bajo" if almacen.esta_bajo_minimo(m) else "inf_est_ok"
        articulos[m["id"]] = {
            "id": m["id"], "codigo": m.get("codigo") or "", "articulo": m["nombre"], "descripcion": m.get("descripcion") or "",
            "almacen": nombres_alm.get(almacenes.efectivo(m.get("almacen_id")), ""), "ubicacion": sitios[sec] or "",
            "proveedor": de_proveedor.get(m.get("proveedor_id"), ""), "estado": _t(estado), "bajo": estado != "inf_est_ok",
            "unidad": m.get("unidad") or "", "stock": m["stock_actual"], "minimo": m["stock_minimo"], "precio": m.get("precio")}
    desde, hasta = rango(d, hoy)
    donde, valores = "", []
    if desde:
        donde, valores = " WHERE substr(fecha, 1, 10) BETWEEN ? AND ?", [desde, hasta]
    buscado, con = d["texto"].casefold(), almacen._conn()
    try:
        if d["datos"] == ARTICULOS:
            sumas = {(f[0], f[1]): f[2] for f in con.execute(
                "SELECT material_id, tipo, SUM(cantidad) FROM movimientos" + donde + " GROUP BY material_id, tipo", valores)}
            ultimos = {f[0]: (f[1] or "")[:10] for f in con.execute(
                "SELECT material_id, MAX(fecha) FROM movimientos WHERE tipo != 'traslado' GROUP BY material_id")}
            filas = None
        else:
            # Los del mismo día, en su orden (o del último al primero si el informe va en descendente)
            sentido = " DESC" if d["descendente"] else ""
            filas = [dict(f) for f in con.execute("SELECT id, material_id, fecha, tipo, cantidad, usuario_nombre, motivo FROM movimientos"
                                                  + donde + f" ORDER BY fecha{sentido}, id{sentido}", valores).fetchall()]
    finally:
        con.close()

    def valorar(f):
        precio = f["precio"]
        for c in ("entradas", "salidas"):
            f["valor_" + c] = (f[c] or 0) * (precio or 0)
        f["sin_precio"] = precio is None and bool(f["entradas"] or f["salidas"] or (f.get("stock") or 0) > 0)
        return f
    lista = []
    if d["datos"] == ARTICULOS:
        repuestos = None
        if maquina_id is not None:
            suyas = set(maquinas.descendientes_ids(maquina_id))
            repuestos = {r["material_id"] for r in almacen.listar_repuestos() if r["maquina_id"] in suyas}
        for i, a in articulos.items():
            f = dict(a, entradas=sumas.get((i, "entrada"), 0), salidas=sumas.get((i, "salida"), 0), ultimo=ultimos.get(i, ""),
                     valor=max(a["stock"], 0) * (a["precio"] or 0))
            if (repuestos is not None and i not in repuestos) or (d["tipo"] == "bajo" and not f["bajo"]) \
                    or (d["tipo"] == "sin_mov" and (f["entradas"] or f["salidas"])) \
                    or (buscado and buscado not in f"{f['codigo']} {f['articulo']} {f['descripcion']}".casefold()):
                continue
            lista.append(valorar(f))
        return lista
    traspasos = (almacenes.PREFIJO_TRASPASO_A, almacenes.PREFIJO_TRASPASO_DESDE)
    for mv in filas:
        a = articulos.get(mv["material_id"])
        if a is None:
            continue
        motivo, tipo = mv["motivo"] or "", mv["tipo"]
        clase = "traspaso" if tipo in ("entrada", "salida") and motivo.startswith(traspasos) else tipo
        f = dict(a, id=mv["id"], fecha=(mv["fecha"] or "")[:10], mes=(mv["fecha"] or "")[:7], usuario=(mv["usuario_nombre"] or "").strip(),
                 motivo=ficha_stock.motivo_visible(motivo), movimiento=_t(MOVIMIENTO[clase]) if clase in MOVIMIENTO else clase, stock=0,
                 entradas=mv["cantidad"] if tipo == "entrada" else None, salidas=mv["cantidad"] if tipo == "salida" else None)
        if (d["tipo"] and clase != d["tipo"]) or (d["tecnico"] and f["usuario"] != d["tecnico"]) \
                or (buscado and buscado not in f"{f['codigo']} {f['articulo']} {f['motivo']}".casefold()):
            continue
        lista.append(valorar(f))
    return lista


def _medidas_almacen(piezas):
    """Los totales de unos artículos o movimientos. Las cantidades, solo si todas van en la misma unidad."""
    r = {c: sum(f.get(c) or 0 for f in piezas) for c in ("valor", "valor_entradas", "valor_salidas")}
    if len({f["unidad"].strip().casefold() for f in piezas}) == 1:
        r.update({c: sum(f.get(c) or 0 for f in piezas) for c in ("stock", "minimo", "entradas", "salidas")})
    return r


def _contexto():
    """Nombres de máquina, zona y sede."""
    zonas = {z["id"]: z["nombre"] for z in maquinas.listar_zonas()}
    return {"rutas": maquinas.mapa_rutas_completas(), "clases": criticidad.efectivas(), "maquinas": {m["id"]: m for m in maquinas.listar_maquinas()},
            "zonas": zonas, "sedes": {s["id"]: s["nombre"] for s in sedes.listar(incluir_inactivas=True)},
            "principal": sedes.principal_id()}


def _de_maquina(x, mid):
    m = x["maquinas"].get(mid)
    return {"maquina": x["rutas"].get(mid, ""), "clase": x["clases"].get(mid, ("",))[0], "zona": x["zonas"].get(m.get("zona_id"), "") if m else "",
            "sede": x["sedes"].get((m.get("sede_id") if m else None) or x["principal"], "")}


def _fila_trabajo(t, x):
    f = _de_maquina(x, t["maquina_id"])
    f["sede"] = x["sedes"].get(t["sede_id"] or x["principal"], "")
    f.update(medidas([t]), fecha=t["fecha"], tecnico=t["tecnico"], descripcion=t["descripcion"],
             etiquetas=historial.etiquetas_visibles(t["tags"], _t), contrata=t["contrata_nombre"] or "",
             tipo="averias" if t["averia"] else "preventivos" if t["preventivo"] else "otros", mes=t["fecha"][:7],
             repuestos=", ".join(f"{m['cantidad']:g} {m.get('unidad') or ''} {m['nombre']}".replace("  ", " ") for m in t["mats"]))
    return f


def _titulo_grupo(agrupar, valor):
    if agrupar == "tipo":
        return _t(_TIPOS_TRABAJO[valor])
    if agrupar == "clase" and valor:
        return _t(criticidad.CLASES[valor])
    if agrupar == "mes":
        return f"{_t('mes_' + valor[5:7])} {valor[:4]}" if re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", valor) else valor
    return valor or _t({"maquina": "lbl_sin_maquina", "zona": "txt_sin_zona", "clase": "clase_sin", "proveedor": "inf_sin_proveedor",
                        "contrata": "inf_sin_contrata"}.get(agrupar, "inf_otros"))


def calcular(definicion, maquina_id=None, sede=None, hoy=None):
    """El resultado, listo para pintar:
    {"columnas": [{clave, texto, clase}], "bloques": [{"titulo" (None sin agrupar), "filas": [[valor…]], "total": [valor…]}],
     "total": [valor…], "n" (filas), "periodo", "filtros" (texto), "sin_precio" (la clave del texto que lo
     avisa, o ""),
     "aviso" (clave de texto o None)}. Un valor None va vacío. Con «solo totales» hay un bloque sin título, con una fila
    por grupo. Los totales de las columnas que no se suman son None."""
    d = limpiar(definicion)
    datos, agrupar = d["datos"], d["agrupar"]
    columnas = [{"clave": c, "texto": _t(COLUMNAS[datos][c][0]), "clase": COLUMNAS[datos][c][1]} for c in d["columnas"]]
    r = {"columnas": columnas, "bloques": [], "total": [], "n": 0, "periodo": texto_periodo(d, hoy), "filtros": "",
         "sin_precio": "", "aviso": None}
    if d["con_maquina"] and maquina_id is None:
        r["aviso"] = "inf_aviso_maquina"     # se borró, o no ha bajado todavía: no se cuentan todas por error
        return r
    if datos not in CON_MAQUINA:
        maquina_id = None
    x = _contexto()
    dinero = any(c["clase"] == "dinero" for c in columnas)
    # [trabajos]: lo que se cuenta y se suma; en los del almacén, los artículos o los movimientos
    trabajos = _leer_almacen(d, maquina_id, sede, hoy) if datos in ALMACEN else _leer_trabajos(d, maquina_id, sede, hoy)
    r["filtros"] = " · ".join(p for p in (
        x["rutas"].get(maquina_id, "") if maquina_id is not None else "", d["tecnico"], _t(TIPOS[datos][d["tipo"]]) if d["tipo"] else "",
        f"«{d['texto']}»" if d["texto"] else "", _t("inf_precio_actual") if datos in ALMACEN and dinero else "") if p)
    if datos in ALMACEN:
        filas = [(f, [f]) for f in trabajos]
    elif datos == TRABAJOS:
        filas = [(_fila_trabajo(t, x), [t]) for t in trabajos]
    else:
        de = {}
        for t in trabajos:
            de.setdefault(t["maquina_id"], []).append(t)
        dentro = set(maquinas.descendientes_ids(maquina_id)) if maquina_id is not None else None
        filas = []
        for mid, m in x["maquinas"].items():
            if not sedes.de_la_sede(m.get("sede_id"), sede) or (dentro is not None and mid not in dentro) \
                    or (d["principales"] and m["padre_id"] is not None and mid != maquina_id):
                continue
            suyos = [t for sub in maquinas.descendientes_ids(mid) for t in de.get(sub, [])]
            filas.append((dict(_de_maquina(x, mid), **medidas(suyos)), suyos))

    clase_orden = COLUMNAS[datos][d["orden"]][1]

    def clave(fila):
        v = fila[0][d["orden"]]
        return v.casefold() if clase_orden == "texto" else v

    def ordenar(lista):                      # lo que no tiene dato, siempre al final
        con_dato = [f for f in lista if f[0].get(d["orden"]) not in (None, "")]
        return sorted(con_dato, key=clave, reverse=d["descendente"]) + [f for f in lista if f[0].get(d["orden"]) in (None, "")]

    def valores(fila):
        return [fila[c] for c in d["columnas"]]

    def total(lista):
        unicos = {t["id"]: t for _, suyos in lista for t in suyos}
        m = (_medidas_almacen if datos in ALMACEN else medidas)(list(unicos.values()))
        return [None if COLUMNAS[datos][c][1] in ("texto", "fecha") else m.get(c) for c in d["columnas"]]

    r["n"] = len(filas)
    r["total"] = total(filas) if filas else []
    if dinero and any(t["sin_precio"] for t in trabajos):
        r["sin_precio"] = "inf_nota_sin_precio_alm" if datos in ALMACEN else "inf_nota_sin_precio"
    if not agrupar:
        r["bloques"] = [{"titulo": None, "filas": [valores(f) for f, _ in ordenar(filas)], "total": None}] if filas else []
        return r
    grupos = {}
    for f in filas:
        grupos.setdefault(f[0].get(agrupar) or "", []).append(f)
    # Por meses, en orden; lo demás, por nombre, y al final lo que no tiene (sin zona, sin máquina…)
    orden_grupos = sorted(grupos, key=lambda g: (g == "", g if agrupar == "mes" else _titulo_grupo(agrupar, g).casefold()))
    if not d["solo_totales"]:
        r["bloques"] = [{"titulo": _titulo_grupo(agrupar, g), "filas": [valores(f) for f, _ in ordenar(grupos[g])],
                         "total": total(grupos[g])} for g in orden_grupos]
        return r
    # Solo totales: una fila por grupo, con su nombre, cuántos y las columnas que se suman
    suman = [i for i, c in enumerate(columnas) if c["clase"] not in ("texto", "fecha") and c["clave"] not in ("trabajos", "precio")]
    lineas = []
    for g in orden_grupos:
        parcial = total(grupos[g])
        cuantos = len({t["id"] for _, suyos in grupos[g] for t in suyos})
        lineas.append([_titulo_grupo(agrupar, g), cuantos] + [parcial[i] for i in suman])
    r["columnas"] = [{"clave": agrupar, "texto": _t(AGRUPAR[datos][agrupar]), "clase": "texto"},
                     {"clave": "trabajos", "texto": _t(DATOS[datos] if datos in ALMACEN else "hdr_trabajos"), "clase": "entero"}] + [columnas[i] for i in suman]
    if d["orden"] in [c["clave"] for c in r["columnas"][1:]]:
        i = [c["clave"] for c in r["columnas"]].index(d["orden"])
        lineas = sorted([f for f in lineas if f[i] is not None], key=lambda f: f[i], reverse=d["descendente"]) \
            + [f for f in lineas if f[i] is None]
    r["n"] = len(lineas)
    if filas:
        r["bloques"] = [{"titulo": None, "filas": lineas, "total": None}]
        r["total"] = [None, len(trabajos) if datos != MAQUINAS else len({t["id"] for _, s in filas for t in s})] \
            + [r["total"][i] for i in suman]
    return r


def texto(valor, clase, moneda=None):
    """Un valor como se enseña en pantalla y en el PDF."""
    if valor is None or valor == "":
        return ""
    if clase == "fecha":
        from ..idiomas import formato_fecha_localizada
        return formato_fecha_localizada(valor)
    if clase == "dinero":
        return consumos.formato_importe(valor, moneda or consumos.moneda()) if valor else ""
    if clase == "decimal":
        return _decimal(valor)
    if clase == "cantidad":                  # hasta tres decimales, sin ceros de más: «2», «2,5»
        entero, _, resto = f"{valor:.3f}".partition(".")
        separador, resto = consumos.formato_importe(0.5, "")[1], resto.rstrip("0")
        return (entero if entero != "-0" or resto else "0") + (separador + resto if resto else "")
    return str(valor)


def _decimal(valor):
    """Con un decimal y el separador del idioma: «1.234,5»."""
    return consumos.formato_importe(round(valor, 1), "")[:-1]


# ---------------------------------------------------------------- Excel y PDF

def nombre_fichero(nombre, formato):
    limpio = re.sub(r"[^\w\- ]", "", nombre, flags=re.UNICODE).strip().replace(" ", "_")[:80] or _t("inf_fichero")
    return f"{limpio}_{date.today().isoformat()}.{formato}"


def _subtitulo(r):
    return " · ".join(x for x in (_t("aud_periodo") + ": " + r["periodo"], r["filtros"]) if x)


def excel(destino, nombre, r, usuario=None):
    """[r]: lo de `calcular`. Los números y las fechas van como números y fechas, para seguir calculando en Excel."""
    usuarios.exigir_admin(usuario)
    import xlsxwriter
    mon = consumos.moneda()
    libro = xlsxwriter.Workbook(destino, {"in_memory": True, "strings_to_formulas": False, "strings_to_urls": False})
    titulo = libro.add_format({"bold": True, "font_size": 14})
    cab = libro.add_format({"bold": True, "bg_color": "#2c3e50", "font_color": "white", "text_wrap": True})
    formatos = {"texto": {}, "entero": {"num_format": "#,##0"}, "decimal": {"num_format": "#,##0.0"}, "cantidad": {"num_format": "#,##0.###"},
                "dinero": {"num_format": "#,##0.00"}, "fecha": {"num_format": "yyyy-mm-dd", "align": "left"}}
    normal = {k: libro.add_format(dict(v, valign="top")) for k, v in formatos.items()}
    suma = {k: libro.add_format(dict(v, bold=True, bg_color="#ecf0f1")) for k, v in formatos.items()}
    grupo = libro.add_format({"bold": True, "font_color": "#2980b9"})
    hoja = libro.add_worksheet(re.sub(r"[\[\]:*?/\\']", " ", nombre).strip()[:31] or _t("inf_fichero")[:31])
    hoja.write_string(0, 0, nombre, titulo)
    hoja.write_string(1, 0, _subtitulo(r))
    clases = [c["clase"] for c in r["columnas"]]

    def escribir(fila, valores, estilos, rotulo=None):
        for i, (v, clase) in enumerate(zip(valores, clases)):
            if v is None or v == "":
                hoja.write_blank(fila, i, None, estilos[clase])
            elif clase == "fecha" and _fecha(v):
                hoja.write_datetime(fila, i, datetime.strptime(v, "%Y-%m-%d"), estilos[clase])
            elif clase in ("texto", "fecha"):
                hoja.write_string(fila, i, str(v), estilos[clase])
            else:
                hoja.write_number(fila, i, round(v, 3 if clase == "cantidad" else 2), estilos[clase])
        if rotulo and valores and valores[0] is None:
            hoja.write_string(fila, 0, rotulo, estilos["texto"])
    for i, c in enumerate(r["columnas"]):
        hoja.write_string(3, i, c["texto"] + (f" ({mon})" if c["clase"] == "dinero" else ""), cab)
        hoja.set_column(i, i, {"texto": 28, "fecha": 12}.get(c["clase"], 14) if c["clave"] != "descripcion" else 55)
    hoja.freeze_panes(4, 0)
    n = 4
    for b in r["bloques"]:
        if b["titulo"] is not None:
            hoja.write_string(n, 0, b["titulo"], grupo)
            n += 1
        for f in b["filas"]:
            escribir(n, f, normal)
            n += 1
        if b["total"] is not None:
            escribir(n, b["total"], suma, _t("lbl_total"))
            n += 1
    if r["total"]:
        escribir(n, r["total"], suma, _t("inf_total_general"))
        n += 1
    if r["sin_precio"]:
        hoja.write_string(n + 1, 0, _t(r["sin_precio"]))
    libro.close()


def pdf(destino, nombre, r, ruta_logo=None, usuario=None):
    usuarios.exigir_admin(usuario)
    import os

    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import cm
    from reportlab.platypus import Image, SimpleDocTemplate, Spacer, Table, TableStyle

    from . import fuentes_pdf
    cols, mon = r["columnas"], consumos.moneda()
    pesos = [{"descripcion": 3.4, "maquina": 2.2, "repuestos": 2.4, "etiquetas": 1.6}.get(c["clave"], 1.5 if c["clase"] == "texto" else 1.15)
             for c in cols]
    pagina = landscape(A4) if sum(pesos) > 8 else A4
    doc = SimpleDocTemplate(destino, pagesize=pagina, rightMargin=30, leftMargin=30, topMargin=30, bottomMargin=30,
                            initialFontName=fuentes_pdf.fuente(), title=nombre)
    estilos = fuentes_pdf.estilos()
    tam = 8 if len(cols) <= 10 else 6.5
    celda = ParagraphStyle("CeldaInf", parent=estilos["BodyText"], fontSize=tam, leading=tam + 2, spaceBefore=0, spaceAfter=0)
    derecha = ParagraphStyle("NumInf", parent=celda, alignment=2)
    negrita = ParagraphStyle("NegInf", parent=celda, fontName=fuentes_pdf.fuente_negrita())
    negrita_d = ParagraphStyle("NegDInf", parent=negrita, alignment=2)
    cabecera = ParagraphStyle("CabInf", parent=negrita, textColor=colors.whitesmoke)

    def esc(s):
        return (s or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace("\n", "<br/>")

    def linea(valores, estilo, estilo_num, rotulo=None):
        salida = []
        for i, (v, c) in enumerate(zip(valores, cols)):
            txt = rotulo if rotulo and i == 0 and v is None else texto(v, c["clase"], mon)
            if c["clave"] in ("descripcion", "motivo") and len(txt) > 600:
                txt = txt[:600] + "…"        # una celda más alta que la página no cabría
            salida.append(fuentes_pdf.parrafo(esc(txt), estilo if c["clase"] in ("texto", "fecha") or (rotulo and i == 0 and v is None) else estilo_num))
        return salida
    elementos = []
    if ruta_logo and os.path.exists(ruta_logo):
        try:
            logo = Image(ruta_logo, width=4 * cm, height=2 * cm, kind="proportional")
            logo.hAlign = "LEFT"
            elementos += [logo, Spacer(1, 8)]
        except Exception:
            pass                             # un logo que no se puede leer no impide el informe
    elementos += [fuentes_pdf.parrafo(esc(nombre), estilos["Title"]), fuentes_pdf.parrafo(esc(_subtitulo(r)), estilos["Normal"]), Spacer(1, 8)]
    filas, estilo = [[fuentes_pdf.parrafo(esc(c["texto"]), cabecera) for c in cols]], [
        ("FONTNAME", (0, 0), (-1, -1), fuentes_pdf.fuente()), ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#2c3e50")),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.lightgrey), ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 2), ("BOTTOMPADDING", (0, 0), (-1, -1), 3)]
    for b in r["bloques"]:
        if b["titulo"] is not None:
            estilo += [("SPAN", (0, len(filas)), (-1, len(filas))), ("BACKGROUND", (0, len(filas)), (-1, len(filas)), colors.HexColor("#d6eaf8"))]
            filas.append([fuentes_pdf.parrafo(esc(b["titulo"]), negrita)] + [""] * (len(cols) - 1))
        filas += [linea(f, celda, derecha) for f in b["filas"]]
        if b["total"] is not None:
            estilo.append(("BACKGROUND", (0, len(filas)), (-1, len(filas)), colors.HexColor("#ecf0f1")))
            filas.append(linea(b["total"], negrita, negrita_d, _t("lbl_total")))
    if r["total"]:
        estilo.append(("BACKGROUND", (0, len(filas)), (-1, len(filas)), colors.HexColor("#d5dbdb")))
        filas.append(linea(r["total"], negrita, negrita_d, _t("inf_total_general")))
    ancho = pagina[0] - 60
    tabla = Table(filas, colWidths=[ancho * p / sum(pesos) for p in pesos], repeatRows=1)
    tabla.setStyle(TableStyle(estilo))
    elementos.append(tabla)
    if r["sin_precio"]:
        elementos += [Spacer(1, 6), fuentes_pdf.parrafo(esc(_t(r["sin_precio"])), celda)]
    doc.build(elementos)


def generar(destino, formato, nombre, r, ruta_logo=None, usuario=None):
    if formato == "pdf":
        pdf(destino, nombre, r, ruta_logo, usuario)
    elif formato == "xlsx":
        excel(destino, nombre, r, usuario)
    else:
        raise ValueError("formato")
