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

"""Clasificación ABC de las máquinas (sin Qt): A crítica, B importante y C secundaria. La letra la pone un administrador
en la máquina (columna `clase`); una submáquina sin letra hereda la de su máquina superior. MantPro solo sugiere una,
con las averías, las horas de parada y el coste de los últimos 12 meses, y nunca la cambia por su cuenta. Lo usan el PC,
MantPro Web, la API de los móviles y los informes configurables."""

from . import maquinas, sedes, usuarios

CLASES = {"A": "clase_a", "B": "clase_b", "C": "clase_c"}         # clave del texto
SIN = "-"                                                          # en el filtro: las que no tienen clase
COLORES = {"A": "#e74c3c", "B": "#e67e22", "C": "#27ae60"}
HASTA_A, HASTA_B = 0.7, 0.9                                        # parte acumulada que se llevan las A, y las A y las B


def valida(clase):
    return clase if isinstance(clase, str) and clase in CLASES else ""


def efectivas(todas=None):
    """{id: (clase "A"/"B"/"C" o "", heredada)} de todas las máquinas."""
    todas = {m["id"]: m for m in (maquinas.listar_maquinas() if todas is None else todas)}
    resultado = {}
    for mid, m in todas.items():
        propia, vistas = valida(m.get("clase")), {mid}
        while not valida(m.get("clase")) and m["padre_id"] in todas and m["padre_id"] not in vistas:
            m = todas[m["padre_id"]]
            vistas.add(m["id"])
        resultado[mid] = (valida(m.get("clase")), not propia and bool(valida(m.get("clase"))))
    return resultado


def texto(clase, heredada=False):
    """Como se ve en las listas: «A», o «(A)» si la hereda."""
    return f"({clase})" if clase and heredada else clase


def prioridad_propuesta(maquina_id):
    """La prioridad con la que empieza un pendiente nuevo de esa máquina: «Alta» si es crítica, si no «Media»."""
    return "Alta" if efectivas().get(maquina_id, ("",))[0] == "A" else "Media"


def criticas():
    """Los id de las máquinas de clase A (también las que la heredan)."""
    return {i for i, (clase, _) in efectivas().items() if clase == "A"}


def con_clase(clase, todas=None):
    """Los id de las máquinas raíz que son de [clase] (o SIN), ellas o alguna de sus submáquinas."""
    todas = maquinas.listar_maquinas() if todas is None else todas
    por_id, raices = {m["id"]: m for m in todas}, set()
    for mid, (efectiva, _) in efectivas(todas).items():
        if (efectiva or SIN) != clase:
            continue
        m, vistas = por_id[mid], set()
        while m["padre_id"] in por_id and m["id"] not in vistas:
            vistas.add(m["id"])
            m = por_id[m["padre_id"]]
        raices.add(m["id"])
    return raices


def sugerencias(hoy=None):
    """{id: {averias, horas_paro, total, trabajos, clase}} de las máquinas raíz, con sus submáquinas, en los últimos 12
    meses. Se comparan todas las de la empresa: averías, parada y coste pesan lo mismo, y de mayor a menor son A las que
    acumulan el primer 70 %, B hasta el 90 % y C el resto. Sin trabajos en ese tiempo no hay nada en que basarse: «»."""
    from . import informes
    x = {"averias", "horas_paro", "total"}
    de = {}
    for t in informes.leer_trabajos("12_meses", hoy):
        de.setdefault(t["maquina_id"], []).append(t)
    r = {}
    for m in maquinas.listar_maquinas():
        if m["padre_id"] is None:
            suyos = [t for sub in maquinas.descendientes_ids(m["id"]) for t in de.get(sub, [])]
            medidas = informes.medidas(suyos)
            r[m["id"]] = dict({c: medidas[c] for c in x}, trabajos=len(suyos), clase="")
    totales = {c: sum(f[c] for f in r.values()) for c in x}
    cuentan = [c for c in sorted(x) if totales[c] > 0]
    peso = {i: sum(f[c] / totales[c] for c in cuentan) / len(cuentan) if cuentan else 0 for i, f in r.items()}
    acumulado = 0.0
    for i in sorted(r, key=lambda i: (-peso[i], i)):
        if r[i]["trabajos"]:
            antes = round(acumulado, 9)
            r[i]["clase"] = "C" if not peso[i] or antes >= HASTA_B else "B" if antes >= HASTA_A else "A"
        acumulado += peso[i]
    return r


def tabla(usuario=None, sede=None):
    """Las máquinas raíz de [sede] para la ventana «Clasificación ABC»: [{id, nombre, clase, sugerida, averias,
    horas_paro, total}], por nombre. Lleva costes: solo administradores."""
    usuarios.exigir_admin(usuario)
    sug = sugerencias()
    return [{"id": m["id"], "nombre": m["nombre"], "clase": valida(m.get("clase")), "sugerida": sug[m["id"]]["clase"],
             **{c: sug[m["id"]][c] for c in ("averias", "horas_paro", "total")}}
            for m in maquinas.listar_maquinas() if m["padre_id"] is None and sedes.de_la_sede(m.get("sede_id"), sede)]


def texto_sugerencia(maquina_id):
    """La línea de debajo del desplegable al editar una máquina raíz («Sugerida: A (…)»), o "" si es una submáquina."""
    from ..idiomas import t
    from . import consumos, informes
    s = sugerencias().get(maquina_id)
    if s is None:
        return ""
    if not s["clase"]:
        return t("clase_sin_datos")
    return t("clase_sugerencia").format(clase=s["clase"], averias=s["averias"], horas=informes.texto(s["horas_paro"], "decimal"),
                                        coste=consumos.formato_importe(s["total"], consumos.moneda()))


def fijar(usuario, clases):
    """Guarda {id: "A"/"B"/"C" o None}. Solo administradores ("solo_admin"); una máquina que no existe o que el usuario
    no ve, "no_encontrado"; otra letra, "clase_no_valida". Se comprueba todo antes de guardar nada. Devuelve cuántas
    han cambiado."""
    from . import ficha_maquinas
    ficha_maquinas._solo_admin(usuario)
    nuevas = {}
    for mid, clase in clases.items():
        if clase and clase not in CLASES:
            raise ValueError("clase_no_valida")
        if (ficha_maquinas.visible(usuario, mid).get("clase") or None) != (clase or None):
            nuevas[mid] = clase or None
    for mid, clase in nuevas.items():
        maquinas.fijar_clase(mid, clase)
    return len(nuevas)
