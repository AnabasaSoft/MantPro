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

"""Trabajos pendientes (sin Qt): listar, crear, editar, borrar y reasignar. Lo usan la pestaña Pendientes del PC
y MantPro Web, para que hagan exactamente lo mismo.

En el PC los desplegables solo ofrecen lo que existe; en la web llega lo que mande el navegador. Por eso aquí se
comprueba todo: que existan el usuario, la especialidad, la lista y la sede, que el usuario vea la sede del
pendiente (un técnico con sedes marcadas no toca las demás) y que solo un administrador cambie la asignación de
un pendiente que ya existe. Los errores son códigos (ValueError), nunca texto.

La descripción guarda marcas que no se enseñan: [REF:n] (la del móvil), [FOTO: x], [FOTO_DESPUES: y] y la colección
[FOTOS: a, b]; al editar se conservan."""

import json
import os
import re
from datetime import datetime

from .. import idiomas
from . import adjuntos, almacen, checklists, consumos, contratas, firmas as _firmas, fotos as _fotos, mano_obra, maquinas, ordenes, papelera, sedes, usuarios

PRIORIDADES = ("Baja", "Media", "Alta", "Crítica")          # en el orden de los desplegables
_ORDEN = {"Crítica": 0, "Alta": 1, "Media": 2, "Baja": 3}
ICONOS = {"Crítica": "🔴", "Alta": "🟠", "Media": "⬜", "Baja": "🟢"}
CLAVES_PRIORIDAD = {"Baja": "prioridad_baja", "Media": "prioridad_media", "Alta": "prioridad_alta",
                    "Crítica": "prioridad_critica"}
TODOS = "TODOS"            # filtro «Ver los de: Todos» (None es «Sin asignar»)
MANTENER = object()        # al editar o reasignar: deja el valor que tenía
PROPUESTA = ordenes.PROPUESTA   # al crear: la fecha límite según la prioridad


def hay_foto(descripcion, carpeta_fotos):
    """True si la foto de antes (o, si no está, la de después) de [descripcion] existe en [carpeta_fotos]."""
    for marca in (r"\[FOTO:\s*(.*?)\]", r"\[FOTO_DESPUES:\s*(.*?)\]"):
        m = re.search(marca, descripcion or "")
        if m:
            nombre = m.group(1).split("]")[0].strip()
            if nombre and carpeta_fotos and os.path.exists(os.path.join(carpeta_fotos, nombre)):
                return True
    return False


def detalles_visibles(descripcion):
    """La descripción sin las marcas de fotos ni la referencia del móvil."""
    texto = re.sub(r"\[FOTO.*?:.*?\]", "", descripcion or "")
    return re.sub(r"\[REF:.*?\]", "", texto).strip()


def visibles(filas, usuario):
    """Las filas de obtener_pendientes que ve [usuario] (la misma regla que los avisos: admin todo; técnico lo suyo y
    lo sin asignar de sus especialidades o sin especialidad; almacén y operario, ninguno; ver
    usuarios.asignacion_visible). Un operario ve los suyos con avisados_por."""
    return [f for f in filas if usuarios.asignacion_visible(usuario, f[3], f[6])]


def lista(db, sede=None, asignado=TODOS, carpeta_fotos=None, usuario=None, estado=None):
    """Pendientes de [sede] (id, lista de ids o None = todas) ordenados por prioridad, como los enseña el PC.
    [asignado]: TODOS, None (sin asignar) o el id de un usuario. [usuario]: si se pasa, solo los que ve (ver
    visibles); el PC y la API del móvil lo pasan siempre. Cada uno es un dict con id, titulo, detalles
    (sin marcas), descripcion (con ellas), asignado_id, asignado_nombre, prioridad, especialidad_id, tiene_foto,
    lista (nombre de su lista de comprobación o None), a_medias ((hechos, total) o None), borrador (True si es un
    trabajo empezado en el móvil), maquina_id y maquina (su ruta, «Padre > Hija», o ""), estado, espera_motivo,
    estado_desde, fecha_limite y vencido. [estado]: None (todos), uno de ordenes.ESTADOS o «vencidos».
    Orden: borradores, vencidos y prioridad."""
    if estado and estado != ordenes.VENCIDOS and estado not in ordenes.ESTADOS:
        raise ValueError("estado_no_valido")
    filas = db.obtener_pendientes(sede=sede)
    if usuario is not None:
        filas = visibles(filas, usuario)
    if asignado != TODOS:
        filas = [f for f in filas if f[3] == asignado]
    borradores = ids_con_borrador()
    con = sedes._conn()
    try:
        orden = ordenes.datos_pendientes(con)
    finally:
        con.close()
    sin_datos = {"estado": "sin_empezar", "espera_motivo": None, "estado_desde": None, "fecha_limite": None}
    vencidos = {i for i, d in orden.items() if ordenes.vencido(d["fecha_limite"])}
    if estado == ordenes.VENCIDOS:
        filas = [f for f in filas if f[0] in vencidos]
    elif estado:
        filas = [f for f in filas if orden.get(f[0], sin_datos)["estado"] == estado]
    filas = sorted(filas, key=lambda f: (f[0] not in borradores, f[0] not in vencidos, _ORDEN.get(f[5], 2)))
    con_lista = checklists.checklists_de("pendiente")
    a_medias = checklists.resumen_borradores("pendiente")
    plantillas = {pl["id"]: pl["nombre"] for pl in checklists.listar_plantillas()}
    con = sedes._conn()
    try:
        con_maquina = dict(con.execute("SELECT id, maquina_id FROM pendientes WHERE maquina_id IS NOT NULL").fetchall())
    finally:
        con.close()
    rutas = maquinas.mapa_rutas_completas() if con_maquina else {}
    resultado = []
    for pid, titulo, desc, asig_id, asig_nombre, prioridad, especialidad_id in filas:
        nombre_lista = plantillas.get(con_lista.get(pid))
        resultado.append({"id": pid, "titulo": titulo, "detalles": detalles_visibles(desc), "descripcion": desc or "",
                          "asignado_id": asig_id, "asignado_nombre": asig_nombre or "", "prioridad": prioridad,
                          "especialidad_id": especialidad_id, "tiene_foto": hay_foto(desc, carpeta_fotos),
                          "lista": nombre_lista, "a_medias": a_medias.get(pid) if nombre_lista else None,
                          "borrador": pid in borradores, "maquina_id": con_maquina.get(pid),
                          "maquina": rutas.get(con_maquina.get(pid), ""), "vencido": pid in vencidos,
                          **orden.get(pid, sin_datos)})
    return resultado


def avisados_por(db, usuario):
    """Los pendientes que ha avisado [usuario] y siguen sin hacer (lo único que ve un operario), los más nuevos
    primero: dicts con id, titulo, detalles (sin marcas), prioridad, especialidad (nombre o "") y estado."""
    if not usuario:
        return []
    especialidades = {e["id"]: e["nombre"] for e in usuarios.listar_especialidades()}
    con = db.conectar()
    try:
        filas = con.execute("SELECT id, titulo, detalles, COALESCE(prioridad, 'Media'), especialidad_id, estado FROM pendientes "
                            "WHERE creado_por = ? ORDER BY id DESC", (usuario["id"],)).fetchall()
    finally:
        con.close()
    return [{"id": f[0], "titulo": f[1] or "", "detalles": detalles_visibles(f[2]), "prioridad": f[3],
             "especialidad": especialidades.get(f[4], ""), "estado": ordenes.estado_valido(f[5])} for f in filas]


# Estados y motivos fijos (nucleo/ordenes.py) -> clave de su texto
CLAVES_ESTADO = {"sin_empezar": "estado_sin_empezar", "en_curso": "estado_en_curso", "en_espera": "estado_en_espera"}
CLAVES_MOTIVO = {m: f"motivo_espera_{m}" for m in ordenes.MOTIVOS}
_ICONOS_ESTADO = {"en_curso": "▶️", "en_espera": "⏸️"}


def texto_motivo(motivo):
    """El motivo de espera tal como se enseña: el fijo, en el idioma activo; el propio, tal cual."""
    if motivo in CLAVES_MOTIVO:
        return idiomas.t(CLAVES_MOTIVO[motivo])
    return (motivo or "").removeprefix(ordenes.PREFIJO_PROPIO)


def opciones_motivo(actuales=()):
    """[(valor, texto)] del desplegable «Motivo de espera»: los fijos, los propios de la empresa y los [actuales] que
    ya se hayan quitado de la lista (para no perderlos)."""
    valores = list(ordenes.MOTIVOS) + [ordenes.PREFIJO_PROPIO + x for x in ordenes.motivos_propios()]
    valores += [m for m in dict.fromkeys(actuales) if m and m not in valores]
    return [(v, texto_motivo(v)) for v in valores]


def texto_estado(fila, con_motivo=True):
    """«▶️ En curso» o «⏸️ En espera · Esperando repuesto»; "" si está sin empezar."""
    estado = fila.get("estado")
    if estado not in _ICONOS_ESTADO:
        return ""
    linea = f"{_ICONOS_ESTADO[estado]} {idiomas.t(CLAVES_ESTADO[estado])}"
    if con_motivo and estado == "en_espera" and fila.get("espera_motivo"):
        linea += f" · {texto_motivo(fila['espera_motivo'])}"
    return linea


def texto_limite(fila):
    """«📅 Fecha límite: …» o «⏰ Vencido: …»; "" sin fecha límite."""
    fecha = fila.get("fecha_limite")
    if not fecha:
        return ""
    clave = "ord_linea_vencido" if fila.get("vencido") else "ord_linea_limite"
    return idiomas.t(clave).format(fecha=idiomas.formato_fecha_localizada(fecha))


def texto(fila):
    """El texto de un pendiente en la lista del PC (varias líneas), en el idioma activo."""
    t = idiomas.t
    linea = f"{ICONOS.get(fila['prioridad'], '⬜')} {fila['titulo']}"
    if fila.get("borrador"):             # trabajo empezado en el móvil, por terminar (no es la lista a medias ☑️)
        linea += "  " + t("lbl_borrador_trabajo")
    if fila["prioridad"] in ("Crítica", "Alta"):
        linea += f"  [{t(CLAVES_PRIORIDAD[fila['prioridad']])}]"
    if fila["detalles"]:
        linea += f"\n   ↳ {fila['detalles']}"
    if fila["tiene_foto"]:
        linea += "  (📸 Foto)"
    for extra in (texto_estado(fila), texto_limite(fila)):
        if extra:
            linea += f"\n   {extra}"
    if fila.get("maquina"):
        linea += f"\n   🛠️ {fila['maquina']}"
    if fila["asignado_nombre"]:
        linea += f"\n   👤 {fila['asignado_nombre']}"
    if fila["lista"]:
        linea += f"\n   ☑️ {fila['lista']}"
        if fila["a_medias"]:
            linea += "  " + t("chk_borrador_lista").format(hechos=f"{fila['a_medias'][0]}/{fila['a_medias'][1]}")
    return linea


# ---------------------------------------------------------------- comprobaciones

def _usuario_asignable(usuario_id):
    """(id, nombre) de un usuario activo, o (None, None) para «Sin asignar». El nombre sale de la base."""
    if usuario_id is None:
        return None, None
    u = next((x for x in usuarios.listar_usuarios(incluir_inactivos=False) if x["id"] == usuario_id), None)
    if u is None:
        raise ValueError("usuario_no_existe")
    return u["id"], u["nombre"]


def _especialidad(especialidad_id):
    if especialidad_id is not None and especialidad_id not in {e["id"] for e in usuarios.listar_especialidades()}:
        raise ValueError("especialidad_no_existe")
    return especialidad_id


def _lista(checklist_id):
    if checklist_id and checklist_id not in {pl["id"] for pl in checklists.listar_plantillas()}:
        raise ValueError("lista_no_existe")
    return checklist_id or None


def _prioridad(prioridad):
    if prioridad not in PRIORIDADES:
        raise ValueError("prioridad_no_valida")
    return prioridad


def _accesibles(db, usuario, ids, estricto=True):
    """Las filas de [ids] si [usuario] puede verlas todas (las de las sedes que ve y, si es técnico, las suyas o
    sin asignar de sus especialidades); si no, ValueError("no_encontrado"). Sin el rol de técnico o administrador,
    ValueError("sin_permiso"). [estricto]=False (cola del móvil): aquí no se mira la asignación
    (editar la comprueba la API y completar, completar)."""
    if not usuarios.puede_hacer_trabajos(usuario):
        raise ValueError("sin_permiso")
    vistas = {f[0]: f for f in db.obtener_pendientes(sede=sedes.permitidas(usuario))}
    if estricto:
        vistas = {i: f for i, f in vistas.items() if usuarios.asignacion_visible(usuario, f[3], f[6])}
    if not ids or any(i not in vistas for i in ids):
        raise ValueError("no_encontrado")
    return [vistas[i] for i in ids]


# ---------------------------------------------------------------- borradores de trabajo

def _tiene_uuid(con, tabla):
    return "uuid" in {f[1] for f in con.execute(f"PRAGMA table_info({tabla})")}


def _numero_o_none(valor):
    try:
        n = consumos.numero(valor)
    except Exception:
        return None
    return n if n is not None and 0 < n < 1e9 else None


def _entero(valor):
    return valor if isinstance(valor, int) and not isinstance(valor, bool) else None


def normalizar_borrador(datos):
    """Los datos de un trabajo a medias, limpios: {"materiales": [{material_id, nombre, cantidad, unidad, material_uuid}],
    "minutos_trabajo": int|None, "personas": int>=1, "tags": str}, más, solo si el móvil la marcó, la contrata que
    hizo el trabajo ("contrata_id": int|None, "contrata_uuid": str, "contrata_nombre": str). Tolerante: lo que llega de la cola de un móvil
    nunca se rechaza (se quedaría reintentándose para siempre); la basura se descarta. [datos]: dict o texto JSON.
    Devuelve None si no hay nada que guardar."""
    if isinstance(datos, (str, bytes)):
        if not datos.strip():
            return None
        try:
            datos = json.loads(datos)
        except ValueError:
            return None
    if not isinstance(datos, dict):
        return None
    minutos = datos.get("minutos_trabajo")
    minutos = minutos if _entero(minutos) is not None and 0 < minutos <= MAX_MINUTOS else None
    personas = datos.get("personas")
    personas = min(max(personas, 1), MAX_PERSONAS) if _entero(personas) is not None else 1
    tags = datos.get("tags")
    tags = tags.strip() if isinstance(tags, str) else ""
    materiales = []
    for m in datos.get("materiales") if isinstance(datos.get("materiales"), list) else []:
        if not isinstance(m, dict):
            continue
        cantidad = _numero_o_none(m.get("cantidad"))
        material_id = m.get("material_id")
        material_id = material_id if _entero(material_id) is not None else None
        uuid_m = str(m.get("material_uuid") or m.get("material_id_uuid") or "").strip().lower()
        nombre = m.get("nombre")
        nombre = nombre.strip() if isinstance(nombre, str) else ""
        if cantidad is None or (material_id is None and not uuid_m):
            continue
        unidad = m.get("unidad")
        unidad = unidad.strip()[:20] if isinstance(unidad, str) else ""
        materiales.append({"material_id": material_id, "nombre": nombre, "cantidad": cantidad,
                           "unidad": unidad, "material_uuid": uuid_m})
    resultado = {"materiales": materiales, "minutos_trabajo": minutos, "personas": personas, "tags": tags}
    contrata_id = datos.get("contrata_id")
    contrata_id = contrata_id if _entero(contrata_id) is not None else None
    uuid_c = datos.get("contrata_uuid") or datos.get("contrata_id_uuid")
    uuid_c = uuid_c.strip().lower() if isinstance(uuid_c, str) else ""
    if contrata_id is not None or uuid_c:
        nombre_c = datos.get("contrata_nombre")
        resultado.update({"contrata_id": contrata_id, "contrata_uuid": uuid_c,
                          "contrata_nombre": nombre_c.strip()[:200] if isinstance(nombre_c, str) else ""})
    return resultado


def guardar_borrador(pendiente_id, datos, momento=None):
    """Guarda en el pendiente los datos del trabajo empezado (ver normalizar_borrador), añadiendo a cada
    material su uuid (el mismo en el PC y en la nube) para encontrarlo aunque su id local sea otro. Los
    materiales NO se descuentan del stock: eso solo ocurre al completar. [datos] None o vacío: no toca nada.
    Devuelve True si guardó algo.
    Un pendiente sin empezar pasa a «en_curso». Con [momento] (cuándo se guardó en el móvil) solo si no es anterior al
    del último cambio de estado, y ese es el momento que queda; sin él (apps ya publicadas) no se toca estado_desde,
    para que gane cualquier cambio posterior de su cola."""
    limpio = normalizar_borrador(datos)
    if limpio is None:
        return False
    con_alma = almacen._conn()
    try:
        con_uuid = _tiene_uuid(con_alma, "materiales")
        for m in limpio["materiales"]:
            if not m["material_uuid"] and m["material_id"] is not None and con_uuid:
                f = con_alma.execute("SELECT uuid FROM materiales WHERE id = ?", (m["material_id"],)).fetchone()
                m["material_uuid"] = (f[0] or "").lower() if f else ""
        if "contrata_id" in limpio and not limpio["contrata_uuid"] and limpio["contrata_id"] is not None \
                and _tiene_uuid(con_alma, "proveedores"):
            f = con_alma.execute("SELECT uuid FROM proveedores WHERE id = ?", (limpio["contrata_id"],)).fetchone()
            limpio["contrata_uuid"] = (f[0] or "").lower() if f else ""
    finally:
        con_alma.close()
    con = sedes._conn()
    try:
        con.execute("BEGIN IMMEDIATE")
        cur = con.execute("UPDATE pendientes SET borrador = ? WHERE id = ?",
                          (json.dumps(limpio, ensure_ascii=False), pendiente_id))
        f = con.execute("SELECT estado, estado_desde FROM pendientes WHERE id = ?", (pendiente_id,)).fetchone()
        if f and ordenes.estado_valido(f[0]) == "sin_empezar":
            desde = f[1]
            if momento:
                cuando, anterior = ordenes.momento_efectivo(momento), ordenes.interpretar_momento(desde)
                empieza = anterior is None or ordenes.interpretar_momento(cuando) >= anterior
                desde = cuando
            else:
                empieza = True
            if empieza:
                con.execute("UPDATE pendientes SET estado = 'en_curso', espera_motivo = NULL, estado_desde = ? "
                            "WHERE id = ?", (desde, pendiente_id))
        con.commit()
        return cur.rowcount > 0
    finally:
        con.close()


def resolver_borrador(texto):
    """Los datos de un borrador (texto JSON guardado) con cada material resuelto a su id LOCAL: por
    material_uuid y, si no hay uuid o no se encuentra, por el material_id guardado; si no existe de ninguna
    forma, conserva nombre y cantidad con material_id None. None si [texto] no es un borrador."""
    limpio = normalizar_borrador(texto)
    if limpio is None:
        return None
    con_alma = almacen._conn()
    try:
        con_uuid = _tiene_uuid(con_alma, "materiales")
        for m in limpio["materiales"]:
            local = None
            if m["material_uuid"] and con_uuid:
                f = con_alma.execute("SELECT id FROM materiales WHERE lower(uuid) = ?", (m["material_uuid"],)).fetchone()
                local = f[0] if f else None
            # el material_id solo vale sin uuid: con uuid desconocido aquí podría ser el de OTRO artículo
            if local is None and m["material_id"] is not None and not m["material_uuid"]:
                f = con_alma.execute("SELECT id FROM materiales WHERE id = ?", (m["material_id"],)).fetchone()
                local = f[0] if f else None
            m["material_id"] = local
            m.pop("material_uuid", None)
            if local is not None and not m["nombre"]:
                f = con_alma.execute("SELECT nombre FROM materiales WHERE id = ?", (local,)).fetchone()
                m["nombre"] = f[0] if f else ""
        if "contrata_id" in limpio:
            # la contrata se busca por uuid (o por id si no hay uuid) y debe seguir siendo una contrata: si no, se
            # descarta sin error (el trabajo se completa sin ella)
            uuid_c, local = limpio.pop("contrata_uuid"), None
            if uuid_c and _tiene_uuid(con_alma, "proveedores"):
                f = con_alma.execute("SELECT id, nombre, es_contrata FROM proveedores WHERE lower(uuid) = ?", (uuid_c,)).fetchone()
            elif not uuid_c and limpio["contrata_id"] is not None:
                f = con_alma.execute("SELECT id, nombre, es_contrata FROM proveedores WHERE id = ?", (limpio["contrata_id"],)).fetchone()
            else:
                f = None
            if f and f[2]:
                limpio["contrata_id"], limpio["contrata_nombre"] = f[0], f[1]
            else:
                limpio.pop("contrata_id"); limpio.pop("contrata_nombre")
    finally:
        con_alma.close()
    return limpio


def datos_borrador(pendiente_id):
    """El borrador del pendiente (dict resuelto, ver resolver_borrador) o None si es un pendiente normal."""
    con = sedes._conn()
    try:
        f = con.execute("SELECT borrador FROM pendientes WHERE id = ?", (pendiente_id,)).fetchone()
    finally:
        con.close()
    return resolver_borrador(f[0]) if f and f[0] else None


def ids_con_borrador():
    """Conjunto de ids de pendientes que son borrador (uno con el JSON corrupto no cuenta)."""
    con = sedes._conn()
    try:
        filas = con.execute("SELECT id, borrador FROM pendientes WHERE borrador IS NOT NULL AND TRIM(borrador) <> ''").fetchall()
    finally:
        con.close()
    return {f[0] for f in filas if normalizar_borrador(f[1]) is not None}


def borradores_de(ids):
    """{id: borrador resuelto} de los [ids] que son borrador, con una sola consulta (el resto no aparece)."""
    ids = list(ids)
    if not ids:
        return {}
    con = sedes._conn()
    try:
        filas = []
        for k in range(0, len(ids), 500):
            lote = ids[k:k + 500]
            filas += con.execute(f"SELECT id, borrador FROM pendientes WHERE borrador IS NOT NULL AND id IN ({','.join('?' * len(lote))})",
                                 lote).fetchall()
    finally:
        con.close()
    return {f[0]: d for f in filas if (d := resolver_borrador(f[1])) is not None}


def maquina_de(pendiente_id):
    """La máquina guardada en el pendiente (borrador de un trabajo) o None."""
    con = sedes._conn()
    try:
        f = con.execute("SELECT maquina_id FROM pendientes WHERE id = ?", (pendiente_id,)).fetchone()
    finally:
        con.close()
    return f[0] if f else None


def _fecha_limite_de(pendiente_id):
    con = sedes._conn()
    try:
        f = con.execute("SELECT fecha_limite FROM pendientes WHERE id = ?", (pendiente_id,)).fetchone()
    finally:
        con.close()
    return f[0] if f else None


def _uuid_de(pendiente_id):
    """El uuid del pendiente, o None si la base no está preparada para sincronizar."""
    con = sedes._conn()
    try:
        if "uuid" not in {c[1] for c in con.execute("PRAGMA table_info(pendientes)")}:
            return None
        f = con.execute("SELECT uuid FROM pendientes WHERE id = ?", (pendiente_id,)).fetchone()
    finally:
        con.close()
    return f[0] if f else None


# ---------------------------------------------------------------- escribir

def crear(db, usuario, titulo, detalles, asignado_id=None, prioridad="Media", especialidad_id=None,
          checklist_id=None, sede=None, fotos=(), maquina_id=None, conservar_ref=False, fecha_limite=PROPUESTA):
    """Da de alta un pendiente y devuelve su id. [conservar_ref]: deja la marca [REF:...] del texto (la API del móvil,
    que la usa para no duplicar); el resto de marcas de foto que el usuario no ve se quitan siempre. [sede]: la elegida en el selector (id, lista o None); el
    pendiente va a esa sede o, con varias, a la principal si el usuario la ve (como en el PC). Se apunta quién
    lo avisa. Un operario solo avisa: no asigna técnico ni lista de comprobación (los pone después un admin). Un
    usuario solo de almacén no puede crear pendientes (ValueError «sin_permiso»). [maquina_id]: su máquina (debe
    existir y ser de una sede que el usuario ve, si no «maquina_no_existe»); el pendiente pasa a la sede de la máquina.
    [fecha_limite]: PROPUESTA (la de su prioridad, si hay plazos), None (sin fecha) o AAAA-MM-DD; la de un operario es
    siempre la propuesta."""
    titulo = _fotos.limpiar_marcas(db, usuario, titulo, conservar_ref).strip()
    if not titulo:
        raise ValueError("titulo_obligatorio")
    if usuario and not usuarios.puede_avisar_pendientes(usuario):
        raise ValueError("sin_permiso")            # p. ej. un usuario solo de almacén: solo usa el almacén
    if usuarios.es_operario(usuario):
        asignado_id, checklist_id, maquina_id = None, None, None     # los pone después un admin
        fecha_limite = PROPUESTA
    asignado_id, asignado_nombre = _usuario_asignable(asignado_id)
    prioridad, especialidad_id = _prioridad(prioridad), _especialidad(especialidad_id)
    checklist_id = _lista(checklist_id)
    fecha_limite = ordenes.fecha_propuesta(prioridad) if fecha_limite is PROPUESTA \
        else ordenes.fecha_limite_valida(fecha_limite)
    permitidas = sedes.permitidas(usuario)
    if isinstance(sede, int) and permitidas is not None and sede not in permitidas:
        raise ValueError("sede_no_permitida")
    if maquina_id is not None:
        if maquina_id not in {m for m, _, _ in maquinas.para_elegir(permitidas)}:
            raise ValueError("maquina_no_existe")
        sede_nuevo = sedes.sede_de_maquina(maquina_id)     # como al registrar un trabajo: la sede de la máquina
    else:
        sede_nuevo = sedes.para_nuevo(sede if sede is not None else permitidas, usuario)
    detalles = _fotos.limpiar_marcas(db, usuario, detalles, conservar_ref).strip()
    if fotos:                                              # la colección de fotos
        detalles = _fotos.con_fotos_galeria(detalles, list(fotos))
    # Guarda final: lo que se escribe no nombra fotos que el usuario no ve (ni se forman marcas al juntar trozos)
    titulo = _fotos.guardar_descripcion_segura(db, usuario, titulo, extra=fotos,
                                               refs=_fotos.refs_en(titulo) if conservar_ref else ())
    detalles = _fotos.guardar_descripcion_segura(db, usuario, detalles, extra=fotos,
                                                 refs=_fotos.refs_en(detalles) if conservar_ref else ())
    nuevo = db.agregar_pendiente(titulo, detalles, asignado_id, asignado_nombre, prioridad,
                                 especialidad_id, sede_id=sede_nuevo,
                                 creado_por=usuario["id"] if usuario else None, maquina_id=maquina_id,
                                 fecha_limite=fecha_limite)
    if not nuevo:
        raise ValueError("no_guardado")
    if checklist_id:
        checklists.asignar("pendiente", nuevo, checklist_id)
    return nuevo


def descripcion_editada(original, detalles, foto=MANTENER, fotos=MANTENER, carpeta_fotos=None):
    """La descripción nueva de un pendiente editado: el texto escrito más las marcas que no se ven, que se
    conservan (la referencia del móvil, la foto de después). [foto]: MANTENER (la que tenía, si el fichero existe),
    None (quitarla) o el nombre de la nueva. [fotos]: MANTENER o la lista de la colección."""
    original = original or ""
    texto_final = (detalles or "").strip()
    m_ref = _fotos._RE_REF_MOVIL.search(original)          # la del móvil: letras, números, «_» y «-»
    if m_ref:
        texto_final += f" {m_ref.group(0)}"
    if foto is MANTENER:
        m = re.search(r"\[FOTO:\s*(.*?)\]", original)
        nombre = m.group(1).split("]")[0].strip() if m else ""
        foto = nombre if nombre and (carpeta_fotos is None or os.path.exists(os.path.join(carpeta_fotos, nombre))) else None
    if foto:
        texto_final += f"\n[FOTO: {foto}]"
    m_d = re.search(r"\[FOTO_DESPUES:\s*(.*?)\]", original)
    if m_d:
        texto_final += f"\n[FOTO_DESPUES: {m_d.group(1).strip()}]"
    return _fotos.con_fotos_galeria(texto_final, _fotos.fotos_galeria(original) if fotos is MANTENER else fotos)


def editar(db, usuario, pendiente_id, titulo, detalles, prioridad="Media", asignado_id=MANTENER,
           especialidad_id=MANTENER, checklist_id=MANTENER, sede_id=None, foto=MANTENER, fotos=MANTENER,
           carpeta_fotos=None, maquina_id=MANTENER, en_papelera=None, fecha_limite=MANTENER):
    """Guarda los cambios de un pendiente. Las fotos que se quitan van a la papelera; sus ids se añaden a la lista
    [en_papelera]. [maquina_id]: MANTENER no la toca, None la quita y un id la pone (debe
    existir y ser de una sede que el usuario ve; si cambia, el pendiente pasa a la sede de la máquina y eso
    prevalece sobre [sede_id]; si no cambia pero [sede_id] manda el pendiente a otra sede, la máquina se quita). La asignación y la especialidad de un pendiente que ya existe solo
    las cambia un administrador (un técnico las fija al crearlo). [sede_id]: la sede nueva (None = no cambia).
    [fecha_limite]: solo la cambia un administrador (de otro se ignora); None o vacía la quita."""
    fila = _accesibles(db, usuario, [pendiente_id])[0]
    titulo = _fotos.limpiar_marcas(db, usuario, titulo).strip()
    detalles = _fotos.limpiar_marcas(db, usuario, detalles)
    if not titulo:
        raise ValueError("titulo_obligatorio")
    prioridad = _prioridad(prioridad)
    admin = usuarios.es_admin(usuario)
    if not admin or especialidad_id is MANTENER:
        especialidad_id = fila[6]
    especialidad_id = _especialidad(especialidad_id)
    asignar = admin and asignado_id is not MANTENER
    if asignar:
        asignado_id, asignado_nombre = _usuario_asignable(asignado_id)
    if checklist_id is not MANTENER:
        checklist_id = _lista(checklist_id)
    if sede_id is not None and sede_id not in {s["id"] for s in sedes.visibles(usuario)}:
        raise ValueError("sede_no_permitida")
    actual = maquina_de(pendiente_id)
    cambia_maquina = maquina_id is not MANTENER and maquina_id != actual
    if cambia_maquina and maquina_id is not None:
        if maquina_id not in {m for m, _, _ in maquinas.para_elegir(sedes.permitidas(usuario))}:
            raise ValueError("maquina_no_existe")
        sede_id = sedes.sede_de_maquina(maquina_id)
    elif not cambia_maquina and actual is not None and sede_id is not None:
        # La máquina se conserva (no llega o llega la misma), pero el pendiente se va a otra sede que no es la
        # suya: esa máquina ya no le corresponde y se quita.
        if sede_id != sedes.efectiva(sedes.sede_de("pendientes", pendiente_id)) and sede_id != sedes.sede_de_maquina(actual):
            maquina_id = None
    descripcion = descripcion_editada(fila[2], detalles, foto, fotos, carpeta_fotos)
    nuevas = ([foto] if isinstance(foto, str) else []) + (list(fotos) if isinstance(fotos, (list, tuple)) else [])
    permitido = _fotos.nombres_canonicos(fila[2]) + nuevas                  # lo que ya tenía y lo que sube esta edición
    descripcion = _fotos.guardar_descripcion_segura(db, usuario, descripcion, extra=permitido,
                                                    refs=_fotos.refs_en(fila[2]))
    titulo = _fotos.guardar_descripcion_segura(db, usuario, titulo)
    extra = {"maquina_id": maquina_id} if maquina_id is not MANTENER else {}
    if admin and fecha_limite is not MANTENER:
        extra["fecha_limite"] = ordenes.fecha_limite_valida(fecha_limite)
    fotos_quitadas = papelera.apuntar_fotos(usuario, "pendiente", pendiente_id, fila[2] or "", descripcion)
    if not db.actualizar_pendiente(pendiente_id, titulo, descripcion, prioridad, especialidad_id, **extra):
        for pid in fotos_quitadas:
            papelera.descartar(pid)
        raise ValueError("no_guardado")
    if en_papelera is not None:
        en_papelera.extend(fotos_quitadas)
    if checklist_id is not MANTENER:
        checklists.asignar("pendiente", pendiente_id, checklist_id)
    if sede_id is not None:
        sedes.poner_sede("pendientes", pendiente_id, sede_id)
    if asignar:
        db.asignar_pendiente(pendiente_id, asignado_id, asignado_nombre)
    return True


def borrar(db, usuario, ids):
    """Borra los pendientes [ids] (todos o ninguno, si alguno no lo ve). Devuelve cuántos. Van antes a la papelera."""
    return borrar_con_papelera(db, usuario, ids)[0]


def borrar_con_papelera(db, usuario, ids):
    """Como `borrar`, pero devuelve (cuántos, ids de la papelera creados): el «Deshacer» del PC los usa."""
    ids = list(ids)
    _accesibles(db, usuario, ids)
    for i in ids:               # con adjuntos solo los borra un administrador (antes de tocar nada)
        adjuntos.exigir_admin_si_tiene(usuario, "pendiente", i)
    n, en_papelera = 0, []
    for i in ids:
        pid = papelera.guardar(db, usuario, "pendiente", i)
        if db.borrar_pendiente(i):
            adjuntos.borrar_de("pendiente", [i], conservar_ficheros=True)      # los ficheros siguen en la papelera
            n += 1
            if pid:
                en_papelera.append(pid)
        elif pid:
            papelera.descartar(pid)
    return n, en_papelera


def reasignar(db, usuario, ids, asignado_id=MANTENER, especialidad_id=MANTENER):
    """Cambia el técnico y/o la especialidad de varios pendientes (solo administradores). Lo que se deja en
    MANTENER no se toca. Devuelve cuántos."""
    if not usuarios.es_admin(usuario):
        raise ValueError("solo_admin")
    _accesibles(db, usuario, list(ids))
    if asignado_id is not MANTENER:
        asignado_id, asignado_nombre = _usuario_asignable(asignado_id)
    if especialidad_id is not MANTENER:
        especialidad_id = _especialidad(especialidad_id)
    for i in ids:
        if asignado_id is not MANTENER:
            db.asignar_pendiente(i, asignado_id, asignado_nombre)
        if especialidad_id is not MANTENER:
            db.asignar_especialidad_pendiente(i, especialidad_id)
    return len(ids)


# ---------------------------------------------------------------- completar

# Etiquetas rápidas al completar: (lo que se guarda, clave del texto), en el orden en que se guardan
ETIQUETAS_RAPIDAS = (("Urgente", "tag_urgente"), ("Eléctrico", "tag_electrico"),
                     ("Mecánico", "tag_mecanico"), ("Preventivo", "tag_preventivo"))
# Al registrar un trabajo también se puede marcar «Avería» (con sus horas de parada), siempre la última
ETIQUETAS_REGISTRAR = ETIQUETAS_RAPIDAS + (("Avería", "tag_averia"),)
MAX_PERSONAS = 50                 # como el campo de personas del PC
MAX_MINUTOS = 60 * 24 * 366
# Topes de los textos que llegan por la API: lo que se pasa se recorta, no se rechaza
MAX_TITULO = 200
MAX_DETALLES = 20000
MAX_TAGS = 500
_RE_MARCA_TEXTO = re.compile(r"\[(?:REF:[0-9A-Za-z_-]{1,40}|FOTO(?:_DESPUES|S)?:[^\[\]]{1,5000})\]")


def recortar_texto(texto, maximo):
    """[texto] recortado a [maximo] caracteres, sin perder las marcas de referencia y de fotos (van detrás del texto
    recortado). None o un texto que cabe se quedan como estaban."""
    if texto is None or len(texto) <= maximo:
        return texto
    marcas = list(dict.fromkeys(_RE_MARCA_TEXTO.findall(texto)))[:20]
    return "\n".join([_RE_MARCA_TEXTO.sub("", texto)[:maximo].rstrip(), *marcas])


def etiquetas(rapidas=(), otras="", opciones=ETIQUETAS_RAPIDAS):
    """El texto de etiquetas de un trabajo: las rápidas marcadas (de [opciones]), en su orden de siempre, y las
    escritas a mano."""
    marcadas = set(rapidas or ())
    lista = [valor for valor, _ in opciones if valor in marcadas]
    otras = (otras or "").strip()
    if otras:
        lista.append(otras)
    return ", ".join(lista)


def partir_etiquetas(tags, opciones=ETIQUETAS_RAPIDAS):
    """Inversa de etiquetas(): de un texto de etiquetas («Urgente, Eléctrico, otra») saca (las rápidas marcadas,
    el resto escrito a mano). Sirve para precargar el formulario de completar con las de un borrador."""
    rapidas, otras = [], []
    validas = {valor for valor, _ in opciones}
    for parte in (tags or "").split(","):
        parte = parte.strip()
        if not parte:
            continue
        (rapidas if parte in validas else otras).append(parte)
    return rapidas, ", ".join(otras)


def _fecha(fecha):
    try:
        dia = datetime.strptime((fecha or "").strip(), "%Y-%m-%d")
    except ValueError:
        raise ValueError("fecha_no_valida") from None
    if not 2000 <= dia.year <= 2100:
        raise ValueError("fecha_no_valida")
    return dia.strftime("%Y-%m-%d")


def fecha_o_hoy(fecha):
    """[fecha] (AAAA-MM-DD) si vale; si no, la de hoy."""
    try:
        return _fecha(fecha)
    except ValueError:
        return datetime.now().strftime("%Y-%m-%d")


def _repuestos(repuestos, usuario):
    """Los repuestos usados, comprobados: artículos de los almacenes que ve el usuario y cantidades mayores que cero."""
    items = [r for r in (repuestos or []) if r.get("material_id") is not None]
    if not items:
        return []
    elegibles = {m["id"] for m in consumos.materiales_elegibles(sedes.permitidas(usuario))}
    limpios = []
    for r in items:
        if r["material_id"] not in elegibles:
            raise ValueError("material_no_existe")
        cantidad = consumos.numero(r.get("cantidad"))
        if cantidad is None or not 0 < cantidad < 1e9:
            raise ValueError("cantidad_no_valida")
        limpios.append({"material_id": r["material_id"], "cantidad": cantidad})
    return limpios


def lista_pendiente(pendiente_id):
    """La plantilla de la lista de comprobación que hay que rellenar al completar el pendiente, o None."""
    plantilla_id = checklists.checklist_de("pendiente", pendiente_id)
    plantilla = checklists.obtener_plantilla(plantilla_id) if plantilla_id else None
    return plantilla if plantilla and plantilla["puntos"] else None


def repuestos_tolerantes(repuestos, usuario, ya=()):
    """Los repuestos que llegan de la cola de un móvil, sin rechazar nada (se atascaría reintentándose para siempre):
    se quitan en silencio los artículos de almacenes que [usuario] no ve, salvo los que el trabajo ya tenía ([ya], al
    editar), los que no traen un id numérico y los de cantidad no válida (≤ 0, inf, nan o desde 1e9)."""
    items = [r for r in (repuestos or []) if isinstance(r, dict) and r.get("material_id") is not None]
    if not items:
        return []
    elegibles = {m["id"] for m in consumos.materiales_elegibles(sedes.permitidas(usuario))} | set(ya)
    limpios = []
    for r in items:
        mid = r["material_id"]
        if isinstance(mid, bool) or not isinstance(mid, (int, float)) or mid not in elegibles:
            continue                                    # lista/objeto/texto (unhashable o ajeno): fuera, sin excepción
        cantidad = consumos.numero(r.get("cantidad"))
        if cantidad is None or not 0 < cantidad < 1e9:  # inf, nan, ≤ 0: fuera (un «inf» dejaba el stock en −inf)
            continue
        limpios.append(r)
    return limpios


def fijar_ajenos(tarea_id, items, usuario, estricto=True):
    """M20: los repuestos que el trabajo [tarea_id] ya tenía de almacenes que [usuario] no ve se quedan como estaban
    (moverlos tocaría el stock de un almacén ajeno). Estricto (PC y web): si [items] cambia su cantidad,
    ValueError("material_no_existe"); tolerante (cola del móvil): lo que mande de ellos se ignora. En los dos casos,
    si no vienen, se conservan. Devuelve la lista de repuestos que hay que dejar en el trabajo."""
    elegibles = {m["id"] for m in consumos.materiales_elegibles(sedes.permitidas(usuario))}
    ajenos = {}
    for m in consumos.materiales_de_trabajo(tarea_id):
        if m["material_id"] is not None and m["material_id"] not in elegibles:
            ajenos[m["material_id"]] = ajenos.get(m["material_id"], 0) + m["cantidad"]
    if not ajenos:
        return list(items)
    pedidos = {}
    for r in items:
        if r.get("material_id") in ajenos:
            pedidos[r["material_id"]] = pedidos.get(r["material_id"], 0) + (consumos.numero(r.get("cantidad")) or 0)
    if estricto and any(abs(pedidos[m] - ajenos[m]) > 1e-9 for m in pedidos):
        raise ValueError("material_no_existe")
    return [r for r in items if r.get("material_id") not in ajenos] + \
        [{"material_id": m, "cantidad": c} for m, c in ajenos.items()]


def _tolerante(fecha, minutos, personas, repuestos, usuario):
    """Lo que llega de la cola de un móvil no se rechaza (se quedaría atascado reintentándose para siempre):
    una fecha que no vale es hoy, el tiempo y las personas se recortan y de los repuestos se quitan los de almacenes
    que el usuario no ve (registrar_consumo se salta además los artículos que ya no existen)."""
    fecha = fecha_o_hoy(fecha)
    if isinstance(minutos, bool) or not isinstance(minutos, int) or not 0 < minutos <= MAX_MINUTOS:
        minutos = None
    personas = personas if isinstance(personas, int) and not isinstance(personas, bool) else 1
    personas = min(max(personas, 1), MAX_PERSONAS)
    return fecha, minutos, personas, repuestos_tolerantes(repuestos, usuario)


def completar(db, usuario, pendiente_id, fecha, tags="", repuestos=(), minutos=None, personas=1, lista=None,
              foto=None, fotos=MANTENER, foto_despues=None, texto=None, estricto=True, maquina_id=MANTENER,
              firma=None, firma_nombre="", firma_motivo="", contrata_id=MANTENER, contrata_importe=MANTENER,
              contrata_factura=MANTENER, conservar_ref=False, sin_autor=False):
    """Pasa un pendiente al historial (lo que hace «✅ Completar» en el PC, en MantPro Web y en la app MantPro)
    y devuelve el id del trabajo nuevo.
    [fecha]: AAAA-MM-DD. [repuestos]: [{material_id, cantidad}], que se descuentan del stock. [minutos] y
    [personas]: tiempo trabajado (None = sin tiempo). [lista]: (items, nombre de la plantilla) de la lista de
    comprobación rellenada; obligatoria si el pendiente tiene una. [foto] y [foto_despues]: nombres de fotos nuevas,
    que sustituyen a las que tenía (None = las de siempre). [fotos]: la colección (MANTENER = la que traía).
    [texto]: (título, detalles) escritos al completar (la app deja cambiarlos; los detalles ya traen la referencia
    y la colección); None = los del pendiente. [maquina_id]: la del trabajo (MANTENER = la guardada en el pendiente;
    None = sin máquina). Si cambia, tiene que poder elegirla el usuario (si es estricto) y el trabajo pasa a la sede
    de la máquina, igual que al editar el pendiente.
    [firma], [firma_nombre], [firma_motivo]: la firma del cliente (nombre del PNG ya guardado) o el motivo de no
    haberla; si la sede la pide y es estricto, hace falta una de las dos cosas (ver firmas.py).
    [contrata_id]: la contrata externa que hizo el trabajo (None o MANTENER = ninguna); [contrata_importe] y
    [contrata_factura]: solo los guarda un administrador (ver contratas.preparar). Con [estricto]=False una contrata o
    un importe que no valen se ignoran (la cola de un móvil no se rechaza).
    [estricto]=False: lo que llega de la cola de un móvil (ver
    _tolerante; la lista tampoco es obligatoria).
    Las marcas de foto de [texto] que el usuario no ve se quitan; la referencia [REF:...] también salvo con
    [conservar_ref] (la API del móvil), pero la del pendiente original se vuelve a poner si el texto no la trae.
    [sin_autor]: el trabajo (y su consumo) queda sin autor (usuario_id NULL) con el nombre genérico «usuario anterior del
    móvil»; los permisos se comprueban igual con [usuario]."""
    fila = _accesibles(db, usuario, [pendiente_id], estricto)[0]
    # Ni el de otro técnico ni el libre de otra especialidad, tampoco desde la cola del móvil (estricto=False)
    if not usuarios.asignacion_visible(usuario, fila[3], fila[6]):
        raise ValueError("pendiente_de_otro")
    sede_trabajo = sedes.sede_de("pendientes", pendiente_id)
    actual = maquina_de(pendiente_id)
    if maquina_id is MANTENER:
        maquina_id = actual
    elif maquina_id is not None and maquina_id != actual:
        if estricto and maquina_id not in {m for m, _, _ in maquinas.para_elegir(sedes.permitidas(usuario))}:
            raise ValueError("maquina_no_existe")
        sede_trabajo = sedes.sede_de_maquina(maquina_id) or sede_trabajo
    firma, firma_nombre, firma_motivo = _firmas.comprobar(sede_trabajo, firma,
                                                          firma_nombre, firma_motivo, estricto=estricto)
    if estricto:
        fecha = _fecha(fecha)
        if minutos is not None and (isinstance(minutos, bool) or not isinstance(minutos, int) or not 0 <= minutos <= MAX_MINUTOS):
            raise ValueError("tiempo_no_valido")
        if isinstance(personas, bool) or not isinstance(personas, int) or not 1 <= personas <= MAX_PERSONAS:
            raise ValueError("personas_no_validas")
        items = _repuestos(repuestos, usuario)
        if lista_pendiente(pendiente_id) is not None and not (lista and lista[0]):
            raise ValueError("lista_sin_rellenar")
    else:
        fecha, minutos, personas, items = _tolerante(fecha, minutos, personas, repuestos, usuario)
    try:
        de_contrata = contratas.preparar(usuario, {}, None if contrata_id is MANTENER else contrata_id,
                                         None if contrata_importe is MANTENER else contrata_importe,
                                         None if contrata_factura is MANTENER else contrata_factura, MANTENER)
    except ValueError:
        if estricto:
            raise
        # Desde la cola del móvil no se rechaza: si la contrata vale pero el importe o la factura no, se conserva la
        # contrata y se ignoran esos dos
        try:
            de_contrata = contratas.preparar(usuario, {}, None if contrata_id is MANTENER else contrata_id,
                                             MANTENER, MANTENER, MANTENER)
        except ValueError:
            de_contrata = None
    if texto is None:
        titulo, detalles = fila[1], fila[2] or ""
        if foto:            # la foto nueva sustituye a la anterior (con su salto de línea)
            detalles = re.sub(r"\n?\[FOTO:.*?\]", "", detalles).strip()
        if foto_despues:
            detalles = re.sub(r"\n?\[FOTO_DESPUES:.*?\]", "", detalles).strip()
    else:
        titulo = _fotos.limpiar_marcas(db, usuario, texto[0], conservar_ref) or fila[1]
        detalles = _fotos.limpiar_marcas(db, usuario, texto[1], conservar_ref)
        m_ref = _fotos._RE_REF_MOVIL.search(fila[2] or "")
        if m_ref and m_ref.group(0) not in titulo + detalles:     # la referencia del móvil no se pierde
            detalles += f" {m_ref.group(0)}" if detalles else m_ref.group(0)
    descripcion = (titulo + (f"\n{detalles}" if detalles else "") + (f"\n[FOTO: {foto}]" if foto else "")
                   + (f"\n[FOTO_DESPUES: {foto_despues}]" if foto_despues else ""))
    descripcion = _fotos.con_fotos_galeria(descripcion, _fotos.fotos_galeria(detalles) if fotos is MANTENER else fotos)
    # Guarda final: pueden salir las fotos del original y las que sube esta operación; el resto, solo si las ve el usuario
    nuevas = [n for n in (foto, foto_despues) if n] + (list(fotos) if isinstance(fotos, (list, tuple)) else [])
    refs = _fotos.refs_en(fila[2]) + (_fotos.refs_en((texto[0] or "") + "\n" + (texto[1] or "")) if texto and conservar_ref else [])
    descripcion = _fotos.guardar_descripcion_segura(db, usuario, descripcion, extra=_fotos.nombres_canonicos(fila[2]) + nuevas,
                                                    refs=refs)
    if sin_autor:
        usuario_id, usuario_nombre = None, idiomas.t("autor_movil_anterior")
    else:
        usuario_id = usuario["id"] if usuario else usuarios.id_actual()
        usuario_nombre = usuario["nombre"] if usuario else usuarios.nombre_actual()
    tarea_id = db.agregar_tarea(fecha, descripcion, tags or "", usuario_id, usuario_nombre,
                                sede_id=sede_trabajo, maquina_id=maquina_id, fecha_limite=_fecha_limite_de(pendiente_id),
                                pendiente_uuid=_uuid_de(pendiente_id),
                                firma=firma, firma_nombre=firma_nombre, firma_motivo=firma_motivo, sin_autor=sin_autor)
    if not tarea_id:
        raise ValueError("no_guardado")
    consumos.registrar_consumo(tarea_id, items, usuario_id, usuario_nombre, titulo, fecha)
    mano_obra.fijar_tiempo(tarea_id, minutos, personas, registrar=False)
    contratas.aplicar(tarea_id, de_contrata, registrar=False)
    detalle = ""
    if lista and lista[0]:
        checklists.guardar_resultado(tarea_id, lista[0], lista[1])
        detalle = f"Lista de comprobación: {lista[1]} — " + ", ".join(
            f"{v} {k}" for k, v in checklists.recuento(checklists.normalizar_items(lista[0])).items() if v)
    checklists.borrar_borrador(checklists.clave_borrador("pendiente", pendiente_id))   # ya no hay lista a medias
    papelera.mover_fotos("pendiente", pendiente_id, "trabajo", tarea_id)     # las fotos de la papelera, con él
    adjuntos.pasar_a_trabajo(pendiente_id, tarea_id)        # sus adjuntos, al trabajo (antes de borrar el pendiente)
    db.borrar_pendiente(pendiente_id, motivo="completar", detalle=detalle)
    return tarea_id
