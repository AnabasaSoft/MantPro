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

"""Avisos recurrentes (sin Qt): qué avisos ve cada usuario, cuáles tocan hoy, la tabla de la pestaña y crear,
editar, borrar y reasignar.

Lo usan la pestaña Avisos y el Dashboard del PC y MantPro Web, para que todos cuenten y hagan igual. En el PC los
desplegables solo ofrecen lo que existe; en la web llega lo que mande el navegador: aquí se comprueba todo y los
errores son códigos (ValueError), nunca texto.
Cada aviso es una fila de GestorBaseDatos.obtener_avisos:
(id, titulo, fecha_inicio, frecuencia, duracion_dias, ultima_completada, asignado_a, asignado_nombre, especialidad_id)."""

import math
from datetime import date, datetime, timedelta

from .. import idiomas
from . import (checklists, consumos, contadores, contratas, firmas as _firmas, fotos as _fotos, frecuencias, mano_obra, maquinas,
               papelera, pendientes, proveedores, sedes, usuarios)


def visibles(avisos, usuario):
    """Igual que en el móvil: el administrador ve todos los avisos; el técnico ve los suyos más los que no están
    asignados a nadie (y, si no lo están, coinciden con alguna de sus especialidades o no tienen ninguna), pero no
    los asignados a otro técnico ni los de una especialidad que no tiene; el resto de roles (almacén, operario),
    ninguno. [usuario]: dict de sesión (el del PC o el de la petición web)."""
    return [a for a in avisos if usuarios.asignacion_visible(usuario, a[6], a[8])]


def pendientes_hoy(avisos, por_contador, hoy=None):
    """Cuántos de [avisos] tocan hoy y no están hechos (la tarjeta «Avisos pendientes» del Dashboard).
    [por_contador]: contadores.estados_avisos(). Un aviso por contador cuenta si toca por contador (y no se ha
    hecho hoy); si además tiene fecha, también si toca por fecha. Por fecha: la ocurrencia de hoy y los días de
    margen siguientes, salvo los diarios, que no usan margen (el de ayer no cuenta como hecho hoy)."""
    hoy = hoy or date.today()
    hoy_iso = hoy.isoformat()
    total = 0
    for aid, _titulo, finicio, freq, dur, ult, *_ in avisos:
        info = por_contador.get(aid)
        if info and ult != hoy_iso and info["estado"] in ("PENDIENTE", "ATRASADO"):
            total += 1
            continue
        if info and info["solo_contador"]:
            continue
        if not finicio:
            continue
        try:
            ocurrencia = date.fromisoformat(finicio)
        except (TypeError, ValueError):
            continue
        freq = idiomas.normalizar_frecuencia(freq or "Anual")
        margen = timedelta(days=0 if freq == "Diario" else int(dur or 0))
        while ocurrencia + margen < hoy:
            siguiente = frecuencias.avanzar(ocurrencia, freq)
            if siguiente <= ocurrencia:           # frecuencia desconocida: no avanza
                break
            ocurrencia = siguiente
        if ocurrencia <= hoy <= ocurrencia + margen and ult != ocurrencia.isoformat():
            total += 1
    return total


# ---------------------------------------------------------------- la tabla de la pestaña

# Al editar o reasignar, «deja el valor que tenía»; al completar, «sin tocar la contrata». Es el de los pendientes: la API
# y los frontales pasan la contrata igual a los dos.
MANTENER = pendientes.MANTENER
# Estado -> (clave del texto, color, orden: lo más urgente primero)
ESTADOS = {"ATRASADO": ("estado_atrasado", "#cb4335", 0), "PENDIENTE": ("estado_pendiente", "#e67e22", 1),
           "FUTURO": ("estado_futuro", "#2e86c1", 2), "OK": ("estado_ok", "#27ae60", 3)}
MARGEN_MAXIMO = 365


def _iso(texto, por_defecto):
    try:
        return date.fromisoformat(texto)
    except (TypeError, ValueError):
        return por_defecto


def filas(avisos, por_contador, hoy=None):
    """Las filas de la tabla de la pestaña Avisos (PC y MantPro Web), ya ordenadas: atrasados, pendientes, futuros y
    hechos hoy; dentro de cada grupo, por fecha. [avisos]: filas de obtener_avisos (ya filtradas con visibles);
    [por_contador]: contadores.estados_avisos().

    La próxima vez se cuenta desde la ÚLTIMA VEZ QUE SE HIZO DE VERDAD, no desde el calendario fijo: si te retrasas,
    el aviso sigue «Pendiente» hasta que lo haces, y el siguiente se cuenta desde ese día. Está «Pendiente» dentro
    del margen y «Atrasado» pasado el margen; un diario no tiene margen. Solo cuenta como hecho («OK») si se hizo hoy.
    Por contador: toca lo que antes llegue (fecha o contador), o solo el contador si no tiene límite por fecha.

    Cada fila: id, titulo, frecuencia (canónica), ocurrencia y fin (date: la ventana por fecha), orden (date para
    ordenar), estado (clave de ESTADOS), completado, activo (se puede marcar), texto_frecuencia, rango (texto),
    consejo (texto del contador, o ""), contador (info o None), asignado_a, asignado_nombre, especialidad_id."""
    hoy = hoy or date.today()
    hoy_iso = hoy.isoformat()
    fmt = idiomas.formato_fecha_corta_py()
    resultado = []
    for aid, titulo, finicio, freq, dur, ult, asignado_a, asignado_nombre, especialidad_id in avisos:
        freq = idiomas.normalizar_frecuencia(freq or "Anual")
        inicio = _iso(finicio, date(hoy.year, 1, 1))
        ventana = timedelta(days=0 if freq == frecuencias.DIARIO else int(dur or 0))
        if ult:
            fecha_ult = _iso(ult, None)
            ocurrencia = frecuencias.avanzar(fecha_ult, freq) if fecha_ult else inicio
        else:
            ocurrencia = inicio
        fin = ocurrencia + ventana
        completado = ult == hoy_iso
        activo = hoy >= ocurrencia
        estado = "ATRASADO" if hoy > fin else ("PENDIENTE" if activo else "FUTURO")
        orden = ocurrencia
        rango = f"{ocurrencia.strftime(fmt)} - {fin.strftime(fmt)}"
        texto_frecuencia, consejo = frecuencias.texto(freq), ""
        info = por_contador.get(aid)
        if info:
            if info["solo_contador"]:
                estado = info["estado"]
                if estado == "FUTURO":
                    orden = _iso(info["estimada"], None) or frecuencias.avanzar(hoy, "Cada 5 años")
                else:
                    orden = hoy
            else:
                estado = contadores.peor(estado, info["estado"])
            activo = estado in ("PENDIENTE", "ATRASADO")
            texto_cada = contadores.texto_cada(info, idiomas.t("lbl_cada_corto"))
            texto_frecuencia = texto_cada if info["solo_contador"] else f"{texto_cada} · {frecuencias.texto(freq)}"
            texto_c = contadores.texto_proximo(info, idiomas.t("lbl_ahora"), idiomas.t("lbl_sin_lecturas"))
            rango = texto_c if info["solo_contador"] else f"{texto_c} · {rango}"
            consejo = f"📟 {info['contador']} — {info['maquina']}"
            if info["estimada"]:
                consejo += "\n" + idiomas.t("lbl_estimada").format(fecha=_iso(info["estimada"], hoy).strftime(fmt))
        if completado:
            estado = "OK"
        resultado.append({"id": aid, "titulo": titulo, "frecuencia": freq, "ocurrencia": ocurrencia, "fin": fin,
                          "orden": orden, "estado": estado, "completado": completado, "activo": activo,
                          "texto_frecuencia": texto_frecuencia, "rango": rango, "consejo": consejo, "contador": info,
                          "asignado_a": asignado_a, "asignado_nombre": asignado_nombre or "",
                          "especialidad_id": especialidad_id})
    resultado.sort(key=lambda f: (ESTADOS[f["estado"]][2], f["orden"]))
    return resultado


def lista(db, usuario, sede=None, hoy=None):
    """Los avisos que ve [usuario] en [sede] (id, lista o None = todas), como filas() más la lista de comprobación:
    lista_id, lista (nombre de la plantilla), a_medias ((hechos, total) si está empezada, o None), maquina_id (o None),
    maquina (su ruta, «Padre > Hija», o ""), contrata_id (su contrata habitual, o None) y contrata (su nombre, o "")."""
    con_lista = checklists.checklists_de("aviso")
    a_medias = checklists.resumen_borradores("aviso")
    plantillas = {pl["id"]: pl["nombre"] for pl in checklists.listar_plantillas()}
    res = filas(visibles(db.obtener_avisos(sede=sede), usuario), contadores.estados_avisos(), hoy)
    de_maquina_ = _maquinas_de_avisos()
    rutas = maquinas.mapa_rutas_completas() if de_maquina_ else {}
    habituales = contratas_habituales()
    for f in res:
        habitual = habituales.get(f["id"]) or {}
        f["contrata_id"] = habitual.get("id")
        f["contrata"] = habitual.get("nombre", "")
        f["maquina_id"] = de_maquina_.get(f["id"])
        f["maquina"] = rutas.get(f["maquina_id"], "")
        f["lista_id"] = con_lista.get(f["id"])
        f["lista"] = plantillas.get(f["lista_id"], "") if f["lista_id"] else ""
        f["a_medias"] = tuple(a_medias[f["id"]][:2]) if f["lista_id"] and f["id"] in a_medias else None
    return res


def _maquinas_de_avisos():
    """{id del aviso: id de su máquina} de los avisos que tienen máquina."""
    con = sedes._conn()
    try:
        return dict(con.execute("SELECT id, maquina_id FROM avisos_recurrentes WHERE maquina_id IS NOT NULL").fetchall())
    finally:
        con.close()


def contratas_habituales():
    """{id del aviso: {id, uuid, nombre}} de los avisos con contrata habitual (solo si sigue siendo una contrata). Sin
    importes ni nada más: es lo que puede ver un técnico."""
    con = sedes._conn()
    try:
        filas_ = con.execute("SELECT id, contrata_id FROM avisos_recurrentes WHERE contrata_id IS NOT NULL").fetchall()
    finally:
        con.close()
    if not filas_:
        return {}
    por_id = contratas_por_id()
    return {aviso: por_id[contrata] for aviso, contrata in filas_ if contrata in por_id}


def ciclo_movil(finicio, frecuencia, duracion, ultima, hoy=None):
    """El ciclo de un aviso tal como lo recibe el móvil (/api/avisos y la papelera): frecuencia, rango, estado, color
    y las fechas. None si no tiene una fecha de inicio válida."""
    if not finicio:
        return None
    try:
        fi = datetime.strptime(finicio, "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return None
    hoy = hoy or datetime.now().date()
    freq = idiomas.normalizar_frecuencia(frecuencia or "Anual")
    # Un aviso "Diario" no necesita ventana: un margen de varios días daría un "rango" confuso.
    dur_ventana = 0 if freq == "Diario" else duracion
    # La próxima vez se cuenta desde la ÚLTIMA VEZ QUE SE HIZO DE VERDAD, no desde el calendario fijo original: con
    # retraso, el aviso se queda en "Pendiente" hasta completarlo y el siguiente se cuenta desde ese día.
    ocurrencia = fi
    if ultima:
        try:
            ocurrencia = frecuencias.avanzar(datetime.strptime(ultima, "%Y-%m-%d").date(), freq)
        except Exception:      # noqa: BLE001  (un aviso raro no tumba /api/avisos)
            ocurrencia = fi
    fin = ocurrencia + timedelta(days=dur_ventana)
    if ultima == hoy.strftime("%Y-%m-%d"):       # completado "para hoy" solo si se hizo justo hoy
        estado, color = "OK", "green"
    elif hoy > fin:                              # se ha pasado el margen sin hacerlo
        estado, color = "ATRASADO", "red"
    elif hoy >= ocurrencia:
        estado, color = "PENDIENTE", "orange"
    else:
        estado, color = "FUTURO", "blue"
    # Las frecuencias de varios años no las conocen las apps antiguas (avanzar les devuelve la misma fecha y el aviso
    # saldría atrasado al día siguiente de hacerlo). Se les manda ya calculada: como inicio, la próxima vez que toca
    # y, sin última completada (salvo si fue hoy, para verlo en verde).
    inicio_movil, ultima_movil = finicio, ultima or ""
    if freq in frecuencias.NUEVAS:
        inicio_movil = ocurrencia.strftime("%Y-%m-%d")
        ultima_movil = ultima if ultima == hoy.strftime("%Y-%m-%d") else ""
    fmt = idiomas.formato_fecha_corta_py()
    return {"frecuencia": freq, "rango": f"{ocurrencia.strftime(fmt)} - {fin.strftime(fmt)}", "estado": estado,
            "color": color, "raw_inicio": ocurrencia.strftime("%Y-%m-%d"), "raw_fin": fin.strftime("%Y-%m-%d"),
            "fecha_inicio_raw": inicio_movil, "ultima_completada": ultima_movil}


def contratas_por_id():
    """{id: {id, uuid, nombre}} de las contratas: lo que puede ver un técnico."""
    return {c["id"]: {"id": c["id"], "uuid": c["uuid"], "nombre": c["nombre"]} for c in proveedores.contratas_para_elegir()}


def contrata_de(aviso_id):
    """El id de la contrata habitual de un aviso, o None (sin ella, o el aviso no existe)."""
    con = sedes._conn()
    try:
        fila = con.execute("SELECT contrata_id FROM avisos_recurrentes WHERE id=?", (aviso_id,)).fetchone()
    finally:
        con.close()
    return fila[0] if fila else None


def maquina_de(aviso_id):
    """El id de la máquina de un aviso, o None (sin máquina, o el aviso no existe)."""
    con = sedes._conn()
    try:
        fila = con.execute("SELECT maquina_id FROM avisos_recurrentes WHERE id=?", (aviso_id,)).fetchone()
    finally:
        con.close()
    return fila[0] if fila else None


def de_maquina(db, maquina_id, usuario, sede=None, hoy=None):
    """Los avisos preventivos de UNA máquina (solo los suyos, sin sus submáquinas; incluye los de contador, que son
    de la máquina de su contador): lo que enseña la pestaña de la máquina. Son las filas de lista() (las que ve
    [usuario]; [sede] = id, lista o None = las que ve el usuario) con «proxima» (date: la fecha de la próxima vez
    por fecha o, si va solo por contador, la estimada o hoy si ya toca), ordenadas como la tabla de Avisos. La
    máquina tiene que existir y ser de una sede que el usuario ve, si no ValueError("maquina_no_existe")."""
    permitidas = sedes.permitidas(usuario)
    if isinstance(maquina_id, bool) or not isinstance(maquina_id, int) \
            or maquina_id not in {m for m, _, _ in maquinas.para_elegir(permitidas)}:
        raise ValueError("maquina_no_existe")
    resultado = [f for f in lista(db, usuario, sede=sede if sede is not None else permitidas, hoy=hoy)
                 if f["maquina_id"] == maquina_id]
    for f in resultado:
        f["proxima"] = f["orden"]
    return resultado


def titulo_en_tabla(fila):
    """El título como sale en la tabla: «☑️ » si tiene lista y «📝 hechos/total» si está a medias."""
    texto = ("☑️ " if fila["lista_id"] else "") + fila["titulo"]
    if fila["a_medias"]:
        texto += f"  📝 {fila['a_medias'][0]}/{fila['a_medias'][1]}"
    return texto


def texto_maquina(fila):
    """«🛠️ Padre > Hija» (la máquina del aviso, para una línea o columna aparte de la tabla), o "" si no tiene."""
    return f"🛠️ {fila['maquina']}" if fila.get("maquina") else ""


def texto_contrata(fila):
    """«A cargo de: X» (la contrata habitual del aviso, para una línea aparte de la tabla), o "" si no tiene."""
    return idiomas.t("aviso_a_cargo_de").format(x=fila["contrata"]) if fila.get("contrata") else ""


# ---------------------------------------------------------------- comprobaciones

def _solo_admin(usuario):
    if not usuarios.es_admin(usuario):
        raise ValueError("solo_admin")


def _contrata_habitual(valor):
    """La contrata habitual elegida: None (ninguna) o el id de una contrata, si no ValueError("contrata_habitual_no_valida")."""
    if valor is None:
        return None
    if isinstance(valor, bool) or not isinstance(valor, int) or not proveedores.es_contrata(valor):
        raise ValueError("contrata_habitual_no_valida")
    return valor


def _fecha(valor):
    try:
        return date.fromisoformat((valor or "").strip()).isoformat()
    except (AttributeError, ValueError):
        raise ValueError("fecha_no_valida") from None


def _frecuencia(valor):
    if not valor or not frecuencias.conocida(valor):
        raise ValueError("frecuencia_no_valida")
    return frecuencias.canonica(valor)


def _margen(valor):
    if isinstance(valor, bool) or not isinstance(valor, int) or not 1 <= valor <= MARGEN_MAXIMO:
        raise ValueError("margen_no_valido")
    return valor


def contador_config(contador_id, cada, antelacion="", primera="", con_fecha=True):
    """La configuración de un preventivo por contador a partir de lo escrito en el formulario (lo que hace el grupo
    «📟 Por contador» del PC): «Cada» es obligatorio y mayor que cero; «Avisar antes» y «Primera vez a», números si
    se escriben. Sin «Primera vez a»: la lectura actual del contador más «Cada». ValueError con el código si no vale."""
    contador = next((c for c in contadores.listar_contadores() if c["id"] == contador_id), None) \
        if contador_id is not None else None
    if contador is None:
        raise ValueError("contador_no_existe")
    n_cada = contadores.numero(cada)
    if n_cada is None or n_cada <= 0:
        raise ValueError("cada_no_valido")
    for texto in (antelacion, primera):
        if (texto or "").strip() and contadores.numero(texto) is None:
            raise ValueError("lectura_no_valida")
    n_primera = contadores.numero(primera)
    if n_primera is None:
        n_primera = (contador["actual"] or 0) + n_cada
    return {"contador_id": contador["id"], "cada": n_cada, "antelacion": contadores.numero(antelacion) or 0,
            "primera": n_primera, "solo_contador": not con_fecha}


def _contador(config):
    """Una configuración de contador ya hecha (la del PC): que el contador exista y «Cada» sea mayor que cero."""
    if not config:
        return None
    if config.get("contador_id") not in {c["id"] for c in contadores.listar_contadores()}:
        raise ValueError("contador_no_existe")
    if (contadores.numero(config.get("cada")) or 0) <= 0:
        raise ValueError("cada_no_valido")
    return config


def _maquina_valida(usuario, maquina_id, validas=None):
    """La máquina elegida: None (sin máquina) o una que existe y es de una sede que [usuario] ve, si no
    ValueError("maquina_no_existe") (como en pendientes). [validas]: el conjunto de ids ya calculado."""
    if maquina_id is None:
        return None
    if validas is None:
        validas = {m for m, _, _ in maquinas.para_elegir(sedes.permitidas(usuario))}
    if isinstance(maquina_id, bool) or not isinstance(maquina_id, int) or maquina_id not in validas:
        raise ValueError("maquina_no_existe")
    return maquina_id


def _maquina_del_contador(contador):
    """La máquina del contador de una configuración (ver contador_config), o None si no hay contador."""
    if not contador:
        return None
    return next((c["maquina_id"] for c in contadores.listar_contadores() if c["id"] == contador["contador_id"]), None)


def _maquina_con_contador(maquina_id, maquina_contador):
    """Con contador, el aviso es SIEMPRE de la máquina de su contador: sin máquina (o la misma) se toma la del
    contador; otra distinta es un error, ValueError("maquina_distinta_contador"), para no ocultar un formulario mal
    montado (el PC y la web bloquean ese campo)."""
    if maquina_contador is None:
        return maquina_id
    if maquina_id is not None and maquina_id != maquina_contador:
        raise ValueError("maquina_distinta_contador")
    return maquina_contador


def _accesibles(db, usuario, ids):
    """Las filas de [ids] si [usuario] puede verlas todas (las de las sedes que ve y, si es técnico, las suyas o sin
    asignar de sus especialidades); si no, ValueError("no_encontrado")."""
    vistos = {a[0]: a for a in visibles(db.obtener_avisos(sede=sedes.permitidas(usuario)), usuario)}
    if not ids or any(i not in vistos for i in ids):
        raise ValueError("no_encontrado")
    return [vistos[i] for i in ids]


# ---------------------------------------------------------------- escribir (solo administradores)

def _preparar_alta(db, usuario, titulo, inicio, frecuencia, margen, asignado_id, especialidad_id, checklist_id, contador,
                   sede, maquinas_, contrata_id=None):
    """Comprueba todo lo de un alta y devuelve (datos comunes, [(maquina_id, sede_id)] uno por aviso). Nada se
    escribe: así crear_varios puede fallar entero antes de tocar la base de datos."""
    _solo_admin(usuario)
    titulo = _fotos.limpiar_marcas(db, usuario, titulo).strip()   # va a la descripción de sus trabajos
    if not titulo:
        raise ValueError("titulo_obligatorio")
    inicio, frecuencia, margen = _fecha(inicio), _frecuencia(frecuencia), _margen(margen)
    asignado_id, asignado_nombre = pendientes._usuario_asignable(asignado_id)
    especialidad_id = pendientes._especialidad(especialidad_id)
    checklist_id = pendientes._lista(checklist_id)
    contrata_id = _contrata_habitual(contrata_id)
    contador = _contador(contador)
    permitidas = sedes.permitidas(usuario)
    if isinstance(sede, int) and permitidas is not None and sede not in permitidas:
        raise ValueError("sede_no_permitida")
    maquina_contador = _maquina_del_contador(contador)
    destinos, vistas = [], set()
    validas = {m for m, _, _ in maquinas.para_elegir(permitidas)}      # una sola vez para toda la lista
    for m in (list(maquinas_) or [None]):
        m = _maquina_con_contador(_maquina_valida(usuario, m, validas), maquina_contador)
        if m in vistas:
            continue                                   # la misma máquina dos veces: un solo aviso
        vistas.add(m)
        # con máquina, la sede es la de la máquina (como los trabajos y pendientes); sin ella, la elegida
        destinos.append((m, sedes.sede_de_maquina(m) if m is not None
                         else sedes.para_nuevo(sede if sede is not None else permitidas, usuario)))
    datos = {"titulo": titulo, "inicio": inicio, "frecuencia": frecuencia, "margen": margen,
             "asignado": (asignado_id, asignado_nombre), "especialidad_id": especialidad_id,
             "checklist_id": checklist_id, "contador": contador, "contrata_id": contrata_id}
    return datos, destinos


def _alta(db, datos, maquina_id, sede_id):
    nuevo = db.agregar_aviso(datos["titulo"], datos["inicio"], datos["frecuencia"], datos["margen"], *datos["asignado"],
                             datos["especialidad_id"], contador=datos["contador"], sede_id=sede_id,
                             maquina_id=maquina_id, contrata_id=datos["contrata_id"])
    if not nuevo:
        raise ValueError("no_guardado")
    if datos["checklist_id"]:
        checklists.asignar("aviso", nuevo, datos["checklist_id"])
    return nuevo


def crear(db, usuario, titulo, inicio, frecuencia, margen, asignado_id=None, especialidad_id=None, checklist_id=None,
          contador=None, sede=None, maquina_id=None, contrata_id=None):
    """Da de alta un aviso recurrente y devuelve su id. [contador]: configuración del preventivo por contador (ver
    contador_config) o None. [sede]: la elegida en el selector (id, lista o None); con varias, la principal si se
    ve (como en el PC). [maquina_id]: su máquina (opcional; tiene que existir y ser de una sede que el usuario ve,
    si no «maquina_no_existe»); el aviso pasa a la sede de la máquina. Con contador la máquina es la de este: si se
    pasa otra, «maquina_distinta_contador». [contrata_id]: su contrata habitual (opcional; si no es una contrata,
    «contrata_habitual_no_valida»)."""
    datos, destinos = _preparar_alta(db, usuario, titulo, inicio, frecuencia, margen, asignado_id, especialidad_id,
                                     checklist_id, contador, sede, [maquina_id], contrata_id)
    return _alta(db, datos, *destinos[0])


def crear_varios(db, usuario, maquinas_, titulo, inicio, frecuencia, margen, asignado_id=None, especialidad_id=None,
                 checklist_id=None, contador=None, sede=None, contrata_id=None):
    """Da de alta un aviso INDEPENDIENTE por cada máquina de [maquinas_] (los mismos datos; cada uno se edita y se
    completa por su cuenta) y devuelve la lista de ids, en el orden de las máquinas (sin repetidas). Con la lista
    vacía o [None], un solo aviso sin máquina. Todos o ninguno: se comprueba todo antes de escribir y, si aun así
    falla un alta, se deshacen las ya hechas (ValueError con el código; el mismo que crear). Cada alta se apunta en
    el registro de cambios como una normal. Con contador, las máquinas solo pueden ser la del contador (o None)."""
    datos, destinos = _preparar_alta(db, usuario, titulo, inicio, frecuencia, margen, asignado_id, especialidad_id,
                                     checklist_id, contador, sede, maquinas_ or [], contrata_id)
    hechos = []
    try:
        for maquina_id, sede_id in destinos:
            hechos.append(_alta(db, datos, maquina_id, sede_id))
    except Exception:
        _deshacer_altas(db, hechos)
        raise
    return hechos


def _deshacer_altas(db, ids):
    """Quita los avisos de un alta múltiple que ha fallado a medias. Se borran con db.borrar_aviso, así el registro
    de cambios conserva el rastro honesto (un «crear» y su «borrar») en vez de dejar altas que ya no existen."""
    for i in ids:
        checklists._asignar_sin_registro("aviso", i, None)
        db.borrar_aviso(i)


def editar(db, usuario, aviso_id, titulo, inicio, frecuencia, margen, asignado_id=None, especialidad_id=None,
           checklist_id=MANTENER, contador=MANTENER, sede_id=None, maquina_id=MANTENER, contrata_id=MANTENER):
    """Guarda los cambios de un aviso (el diálogo «Editar» del PC). [contador]: MANTENER, None (solo por fecha) o
    la configuración nueva. [sede_id]: la sede nueva (None = no cambia). [maquina_id]: MANTENER, None (sin máquina)
    o la nueva (existente y de una sede que el usuario ve, si no «maquina_no_existe»); el aviso pasa a la sede de
    la máquina. Si el aviso queda con contador, su máquina es la del contador: None o la misma valen, otra distinta
    es «maquina_distinta_contador» (quitar el contador no quita la máquina). Si se cambia a una sede que no es la
    de su máquina y no se cambia la máquina, el aviso pierde la máquina (como los pendientes), salvo con contador.
    [contrata_id]: su contrata habitual: MANTENER, None (ninguna) o la nueva."""
    _solo_admin(usuario)
    _accesibles(db, usuario, [aviso_id])
    titulo = _fotos.limpiar_marcas(db, usuario, titulo).strip()
    if not titulo:
        raise ValueError("titulo_obligatorio")
    inicio, frecuencia, margen = _fecha(inicio), _frecuencia(frecuencia), _margen(margen)
    asignado_id, asignado_nombre = pendientes._usuario_asignable(asignado_id)
    especialidad_id = pendientes._especialidad(especialidad_id)
    if checklist_id is not MANTENER:
        checklist_id = pendientes._lista(checklist_id)
    contador = False if contador is MANTENER else _contador(contador)
    if contrata_id is not MANTENER and contrata_id != contrata_de(aviso_id):
        contrata_id = _contrata_habitual(contrata_id)
    else:
        contrata_id = MANTENER
    if sede_id is not None and sede_id not in {s["id"] for s in sedes.visibles(usuario)}:
        raise ValueError("sede_no_permitida")
    actual = maquina_de(aviso_id)
    if contador is False:                     # sigue con el contador que tenía (si tenía)
        actual_contador = contadores.estados_avisos().get(aviso_id)
        maquina_contador = actual_contador["maquina_id"] if actual_contador else None
    else:
        maquina_contador = _maquina_del_contador(contador)
    cambia = maquina_id is not MANTENER and maquina_id != actual
    if cambia:
        _maquina_valida(usuario, maquina_id)
    if maquina_contador is not None:          # con contador, la máquina es la suya
        maquina_id = maquina_contador if maquina_id is MANTENER else _maquina_con_contador(maquina_id, maquina_contador)
        cambia = maquina_id != actual
        if cambia or sede_id is not None:
            sede_id = sedes.sede_de_maquina(maquina_id)
    elif cambia and maquina_id is not None:
        sede_id = sedes.sede_de_maquina(maquina_id)     # como al registrar un trabajo: la sede de la máquina
    elif not cambia and actual is not None and sede_id is not None:
        # Si la sede pedida es la que ya tiene el aviso, no se toca la máquina (y se recoloca la sede a la de la
        # máquina si había incoherencia). Si se va a otra sede que no es la de su máquina, ya no le corresponde.
        if sede_id == sedes.efectiva(sedes.sede_de("avisos_recurrentes", aviso_id)):
            sede_id = sedes.sede_de_maquina(actual)
        elif sede_id != sedes.sede_de_maquina(actual):
            maquina_id = None
            cambia = True
    extra = {"maquina_id": maquina_id} if cambia else {}
    if contrata_id is not MANTENER:
        extra["contrata_id"] = contrata_id
    if not db.actualizar_aviso(aviso_id, titulo, inicio, frecuencia, margen, asignado_id, asignado_nombre,
                               especialidad_id, contador=contador, **extra):
        raise ValueError("no_guardado")
    if checklist_id is not MANTENER:
        checklists.asignar("aviso", aviso_id, checklist_id)
    if sede_id is not None:
        sedes.poner_sede("avisos_recurrentes", aviso_id, sede_id)
    return True


def borrar(db, usuario, ids):
    """Borra los avisos [ids] (todos o ninguno, si alguno no lo ve). Devuelve cuántos. Van antes a la papelera."""
    return borrar_con_papelera(db, usuario, ids)[0]


def borrar_con_papelera(db, usuario, ids):
    """Como `borrar`, pero devuelve (cuántos, ids de la papelera creados): el «Deshacer» del PC los usa."""
    _solo_admin(usuario)
    ids = list(ids)
    _accesibles(db, usuario, ids)
    n, en_papelera = 0, []
    for i in ids:
        pid = papelera.guardar(db, usuario, "aviso", i)
        if db.borrar_aviso(i):
            n += 1
            if pid:
                en_papelera.append(pid)
        elif pid:
            papelera.descartar(pid)
    return n, en_papelera


def reasignar(db, usuario, ids, asignado_id=MANTENER, especialidad_id=MANTENER):
    """Cambia el técnico y/o la especialidad de varios avisos (el «👤 Asignar a...» del botón derecho). Lo que se
    deja en MANTENER no se toca. Devuelve cuántos."""
    _solo_admin(usuario)
    _accesibles(db, usuario, list(ids))
    if asignado_id is not MANTENER:
        asignado_id, asignado_nombre = pendientes._usuario_asignable(asignado_id)
    if especialidad_id is not MANTENER:
        especialidad_id = pendientes._especialidad(especialidad_id)
    for i in ids:
        if asignado_id is not MANTENER:
            db.asignar_aviso(i, asignado_id, asignado_nombre)
        if especialidad_id is not MANTENER:
            db.asignar_especialidad_aviso(i, especialidad_id)
    return len(ids)


# ---------------------------------------------------------------- completar y deshacer (la casilla de la tabla)

PREFIJO = "Mantenimiento Preventivo: "               # descripción del trabajo que apunta el preventivo hecho
ETIQUETAS = "Preventivo, Aviso Recurrente"


def descripcion(titulo):
    return PREFIJO + (titulo or "")


def lista_aviso(aviso_id):
    """La plantilla de la lista de comprobación que hay que rellenar al completar el aviso, o None."""
    plantilla_id = checklists.checklist_de("aviso", aviso_id)
    plantilla = checklists.obtener_plantilla(plantilla_id) if plantilla_id else None
    return plantilla if plantilla and plantilla["puntos"] else None


def lectura(texto):
    """La lectura del contador escrita al completar: None si se deja en blanco; si no, un número no negativo
    (ValueError("lectura_no_valida") si no lo es)."""
    if texto is None or (isinstance(texto, str) and not texto.strip()):
        return None
    valor = texto if isinstance(texto, (int, float)) and not isinstance(texto, bool) else contadores.numero(texto)
    if valor is None or not math.isfinite(valor) or valor < 0:   # «nan» o «inf» también se rechazan
        raise ValueError("lectura_no_valida")
    return valor


def _del_usuario(db, usuario, aviso_id, estricto):
    """La fila de un aviso que el usuario puede marcar. Estricto (PC y web): uno de los que ve. Si no (lo que llega
    de la cola de un móvil, que no se puede quedar atascado): basta con que exista y que el usuario sea técnico (la
    sede la comprueba la API); aquí no se mira la asignación (completar la comprueba con fuera_de_su_bolsa)."""
    if estricto:
        return _accesibles(db, usuario, [aviso_id])[0]
    if not usuarios.puede_hacer_trabajos(usuario):
        raise ValueError("sin_permiso")
    return next((a for a in db.obtener_avisos() if a[0] == aviso_id), None)


def fuera_de_su_bolsa(db, usuario, aviso_id, fecha, sin_autor=False):
    """¿Está el aviso asignado a otro técnico, o libre pero de una especialidad que [usuario] no tiene, de modo que no
    puede completarlo (usuarios.asignacion_visible)? No, si él ya apuntó ese preventivo en [fecha]: es el reintento de
    un envío que ya se hizo antes de que lo reasignaran (con [sin_autor], el trabajo se apuntó sin autor)."""
    fila = next((a for a in db.obtener_avisos() if a[0] == aviso_id), None)
    if fila is None or usuarios.asignacion_visible(usuario, fila[6], fila[8]):
        return False
    con = db.conectar()
    try:
        autor = None if sin_autor else (usuario or usuarios.SESION_ACTUAL)["id"]
        return con.execute("SELECT 1 FROM tareas WHERE aviso_id=? AND fecha=? AND usuario_id IS ?",
                           (aviso_id, pendientes.fecha_o_hoy(fecha), autor)).fetchone() is None
    finally:
        con.close()


def _ids_trabajos(con, aviso_id, fecha, desc, maquina_id):
    """Los trabajos del preventivo [aviso_id] de ese día: los enlazados a él (tareas.aviso_id). Solo si no hay
    ninguno, y para los trabajos antiguos (sin enlace), los que tienen la misma fecha y descripción y son de su
    máquina o no tienen (nunca uno enlazado a otro aviso ni de otra máquina: varios avisos pueden compartir título)."""
    if aviso_id is not None:
        ids = [f[0] for f in con.execute("SELECT id FROM tareas WHERE aviso_id=? AND fecha=?", (aviso_id, fecha))]
        if ids:
            return ids
    return [f[0] for f in con.execute(
        "SELECT id FROM tareas WHERE aviso_id IS NULL AND fecha=? AND descripcion=? "
        "AND (maquina_id IS NULL OR maquina_id IS ?)", (fecha, desc, maquina_id))]


def _ultima_vez(con, aviso_id, desc, maquina_id):
    """La fecha del último trabajo apuntado de un aviso (el suyo enlazado o, si no hay, uno antiguo igual), o None."""
    if aviso_id is not None:
        fecha = con.execute("SELECT MAX(fecha) FROM tareas WHERE aviso_id=?", (aviso_id,)).fetchone()[0]
        if fecha:
            return fecha
    return con.execute("SELECT MAX(fecha) FROM tareas WHERE aviso_id IS NULL AND descripcion=? "
                       "AND (maquina_id IS NULL OR maquina_id IS ?)", (desc, maquina_id)).fetchone()[0]


def completar(db, usuario, aviso_id, fecha=None, lista=None, valor_lectura=None, repuestos=(), minutos=None, personas=1,
              titulo=None, lectura_fecha=None, lectura_uid=None, origen="pc", estricto=True,
              firma=None, firma_nombre="", firma_motivo="", sin_autor=False, contrata_id=MANTENER,
              contrata_importe=MANTENER, contrata_factura=MANTENER):
    """Marca un aviso como hecho (la casilla de la tabla en el PC y en MantPro Web, y «completar» en la app MantPro)
    y devuelve el id del trabajo que lo apunta en el historial («Mantenimiento Preventivo: <título>»).

    [fecha]: AAAA-MM-DD (None = hoy). [lista]: (items, nombre de la plantilla) de la lista rellenada; obligatoria si el
    aviso tiene una. [valor_lectura]: la lectura del contador en ese momento (None = sin lectura): desde ella se cuenta
    el siguiente. [repuestos], [minutos], [personas]: los de la app (se descuentan y apuntan como al completar un
    pendiente). Si el preventivo de ese día ya está en el historial (un reintento), no se repite: se devuelve el mismo
    trabajo. Estricto (PC y web): solo un aviso que se ve y que toca (o atrasado), con todo comprobado. Si no (cola del
    móvil): tolerante; si el aviso ya no existe se apunta igual con [titulo]. [firma], [firma_nombre], [firma_motivo]:
    la firma del cliente o el motivo de no haberla (obligatorio uno si la sede del aviso la pide y es estricto).
    [sin_autor]: el trabajo (y su consumo) queda sin autor (usuario_id NULL) con el nombre genérico «usuario anterior del
    móvil»; los permisos se comprueban igual con [usuario].
    [contrata_id], [contrata_importe], [contrata_factura]: como en pendientes.completar (la contrata habitual del aviso
    no se aplica sola: quien llama la ofrece elegida y manda lo que quede). En un reintento no se toca la contrata del
    trabajo ya creado."""
    fila = _del_usuario(db, usuario, aviso_id, estricto)
    if fila and fuera_de_su_bolsa(db, usuario, aviso_id, fecha, sin_autor):    # tampoco desde la cola del móvil
        raise ValueError("pendiente_de_otro")
    firma, firma_nombre, firma_motivo = _firmas.comprobar(sedes.sede_de("avisos_recurrentes", aviso_id) if fila else None,
                                                          firma, firma_nombre, firma_motivo, estricto=estricto)
    hoy = date.today().isoformat()
    if estricto:
        fecha = pendientes._fecha(fecha or hoy)
        estado = next((f for f in filas([fila], contadores.estados_avisos()) if f["id"] == aviso_id), None)
        if not estado or not estado["activo"] or estado["completado"]:
            raise ValueError("aviso_no_toca")
        if lista_aviso(aviso_id) is not None and not (lista and lista[0]):
            raise ValueError("lista_sin_rellenar")
        valor_lectura = lectura(valor_lectura)
        if minutos is not None and (isinstance(minutos, bool) or not isinstance(minutos, int)
                                    or not 0 <= minutos <= pendientes.MAX_MINUTOS):
            raise ValueError("tiempo_no_valido")
        if isinstance(personas, bool) or not isinstance(personas, int) or not 1 <= personas <= pendientes.MAX_PERSONAS:
            raise ValueError("personas_no_validas")
        items = pendientes._repuestos(repuestos, usuario)
    else:
        fecha, minutos, personas, items = pendientes._tolerante(fecha, minutos, personas, repuestos, usuario)
        try:
            valor_lectura = lectura(valor_lectura)
        except ValueError:
            valor_lectura = None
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
    titulo_aviso = fila[1] if fila else _fotos.limpiar_marcas(db, usuario, titulo)
    desc = _fotos.guardar_descripcion_segura(db, usuario, descripcion(titulo_aviso))      # el que se guarda (y se compara)
    detalle = ""
    if lista and lista[0]:
        detalle = f"Lista de comprobación: {lista[1]} — " + ", ".join(
            f"{v} {k}" for k, v in checklists.recuento(checklists.normalizar_items(lista[0])).items() if v)
    if fila:
        db.marcar_aviso_completado(aviso_id, fecha, True, detalle=detalle)
    maquina_id = maquina_de(aviso_id) if fila else None      # el trabajo sale con la máquina del aviso
    con = db.conectar()
    try:
        ya = _ids_trabajos(con, aviso_id if fila else None, fecha, desc, maquina_id)
    finally:
        con.close()
    usuario_id = usuario["id"] if usuario else None
    usuario_nombre = usuario["nombre"] if usuario else None
    if sin_autor:
        usuario_id, usuario_nombre = None, idiomas.t("autor_movil_anterior")
    if ya:
        tarea_id = ya[0]                       # reintento: ni otro trabajo ni otro descuento de repuestos
        if fila:                               # un trabajo antiguo reutilizado queda enlazado; sin máquina, la recibe
            con = db.conectar()
            try:
                con.execute("UPDATE tareas SET aviso_id=? WHERE id=? AND aviso_id IS NULL", (aviso_id, tarea_id))
                if maquina_id is not None:
                    con.execute("UPDATE tareas SET maquina_id=? WHERE id=? AND maquina_id IS NULL", (maquina_id, tarea_id))
                con.commit()
            finally:
                con.close()
    else:
        tarea_id = db.agregar_tarea(fecha, desc, ETIQUETAS, usuario_id, usuario_nombre, maquina_id=maquina_id,
                                    aviso_id=aviso_id if fila else None,
                                    sede_id=sedes.sede_de("avisos_recurrentes", aviso_id) if fila else None,
                                    firma=firma, firma_nombre=firma_nombre, firma_motivo=firma_motivo, sin_autor=sin_autor)
        if not tarea_id:
            raise ValueError("no_guardado")
    if lista and lista[0]:
        checklists.guardar_resultado(tarea_id, lista[0], lista[1])
    if fila:
        checklists.borrar_borrador(checklists.clave_borrador("aviso", aviso_id))    # ya no hay lista a medias
    if not ya:
        consumos.registrar_consumo(tarea_id, items, usuario_id if usuario else usuarios.id_actual(),
                                   usuario_nombre if usuario else usuarios.nombre_actual(), desc, fecha)
        if minutos is not None:
            mano_obra.fijar_tiempo(tarea_id, minutos or None, personas, registrar=False)
        contratas.aplicar(tarea_id, de_contrata, registrar=False)
        if fila:
            contadores.registrar_completado(aviso_id, valor_lectura, fecha=lectura_fecha or fecha, usuario=usuario,
                                            origen=origen, tarea_id=tarea_id, uid=lectura_uid)
    return tarea_id


def descompletar(db, usuario, aviso_id, estricto=True):
    """Deshace el último completado (desmarcar la casilla, o «deshacer» en la app): borra del historial el preventivo
    de ese día (con su lista y sus repuestos, que dejan de contar en los costes) y la «última vez» vuelve a la
    anterior que haya en el historial (o a ninguna). La lectura que se apuntó se queda, pero ya no cuenta como inicio
    del ciclo. Estricto (PC y web): solo un aviso que se ve y que está hecho hoy. Devuelve la fecha que queda."""
    fila = _del_usuario(db, usuario, aviso_id, estricto)
    if fila is None:
        raise ValueError("no_encontrado")
    if estricto and fila[5] != date.today().isoformat():
        raise ValueError("aviso_no_hecho_hoy")
    titulo, ultima = fila[1], fila[5]
    desc = _fotos.guardar_descripcion_segura(db, usuario, descripcion(titulo))      # igual que al completar
    maquina_id = maquina_de(aviso_id)
    con = db.conectar()
    try:
        if ultima:
            ids = _ids_trabajos(con, aviso_id, ultima, desc, maquina_id)
            from . import adjuntos, trabajos
            for tarea_id in ids:       # un técnico solo borra del historial lo que hizo él (no lo de otro ni lo «Histórico»)
                if not trabajos.puede_modificar(usuario, db.obtener_tarea_por_id(tarea_id)):
                    raise ValueError("solo_tus_trabajos")
            for tarea_id in ids:       # con datos de contrata (importe, factura, adjuntos) solo un administrador lo deshace
                contratas.exigir_admin_si_tiene_datos(usuario, tarea_id)
                adjuntos.exigir_admin_si_tiene(usuario, "trabajo", tarea_id)
            for tarea_id in ids:
                consumos.olvidar_trabajo(tarea_id)
            con.executemany("DELETE FROM checklist_resultados WHERE tarea_id=?", [(i,) for i in ids])
            con.executemany("DELETE FROM tareas WHERE id=?", [(i,) for i in ids])
            con.commit()
        anterior = _ultima_vez(con, aviso_id, desc, maquina_id)
    finally:
        con.close()
    if ultima and ids:
        contratas.borrar_de_trabajos(ids)      # sus adjuntos de contrata (filas y ficheros)
        from . import adjuntos
        adjuntos.borrar_de("trabajo", ids)     # y los demás adjuntos
    db.marcar_aviso_completado(aviso_id, anterior, anterior is not None, deshacer=True,
                               detalle="Se borra del historial el preventivo apuntado")
    contadores.deshacer_completado(aviso_id)
    return anterior
