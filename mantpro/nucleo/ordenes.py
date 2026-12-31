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

"""Estados de la orden y fecha límite de los pendientes (sin Qt).

Un pendiente abierto está «sin_empezar», «en_curso» o «en_espera» (esta última con un motivo: uno fijo, que se guarda
por su clave y se traduce al mostrarlo, o uno propio de la empresa, guardado como «p:<texto>»). Lo cambia el
administrador en todos los que ve y el técnico en los que puede completar. La fecha límite es opcional: se propone
según la prioridad si la empresa ha activado los plazos y, una vez creado el pendiente, solo la cambia un
administrador. Los errores son códigos (ValueError), nunca texto."""

import json
from datetime import date, datetime, timedelta, timezone

from . import sedes, usuarios

ESTADOS = ("sin_empezar", "en_curso", "en_espera")
MOTIVOS = ("repuesto", "contrata", "parada", "otro")
PREFIJO_PROPIO = "p:"
MAX_MOTIVOS = 30
MAX_LARGO_MOTIVO = 60
MAX_PLAZO = 3650
CLAVE_MOTIVOS = "motivos_espera"
CLAVE_PLAZOS = "plazos_prioridad"
VENCIDOS = "vencidos"          # filtro de la lista, además de los estados
PROPUESTA = object()           # al crear: la fecha límite propuesta según la prioridad
_FORMATO_MOMENTO = "%Y-%m-%dT%H:%M:%SZ"       # siempre UTC; a hora local solo al mostrar


def estado_valido(valor):
    """El estado tal como se lee: [valor] si es uno de ESTADOS; si no (NULL o algo raro), «sin_empezar»."""
    return valor if valor in ESTADOS else "sin_empezar"


# ---------------------------------------------------------------- ajustes de la empresa

def _leer_config(clave):
    """El JSON del ajuste [clave], o None si no está o no se entiende."""
    try:
        con = usuarios._conn()
        try:
            f = con.execute("SELECT valor FROM config WHERE clave = ?", (clave,)).fetchone()
        finally:
            con.close()
        return json.loads(f[0]) if f and f[0] else None
    except Exception:
        return None


def _guardar_config(clave, valor):
    con = usuarios._conn()
    try:
        con.execute("INSERT OR REPLACE INTO config (clave, valor) VALUES (?, ?)",
                    (clave, json.dumps(valor, ensure_ascii=False)))
        con.commit()
    finally:
        con.close()


def _limpiar_motivos(textos):
    """Sin vacíos ni repetidos (sin distinguir mayúsculas), recortados a 60 caracteres y 30 como máximo."""
    limpios, vistos = [], set()
    for texto in textos if isinstance(textos, (list, tuple)) else ():
        if not isinstance(texto, str):
            continue
        texto = texto.strip()[:MAX_LARGO_MOTIVO].strip()
        if texto and texto.casefold() not in vistos:
            vistos.add(texto.casefold())
            limpios.append(texto)
    return limpios[:MAX_MOTIVOS]


def motivos_propios():
    """Los motivos de espera propios de la empresa (textos)."""
    return _limpiar_motivos(_leer_config(CLAVE_MOTIVOS))


def guardar_motivos(usuario, textos):
    """Guarda los motivos propios (solo administradores) y devuelve cómo han quedado."""
    usuarios.exigir_admin(usuario)
    antes, limpios = motivos_propios(), _limpiar_motivos(textos)
    _guardar_config(CLAVE_MOTIVOS, limpios)
    if antes != limpios:
        usuarios.auditar("configuracion", "configurar", "Motivos de espera",
                         cambios=[{"campo": "Motivos de espera", "antes": ", ".join(antes), "despues": ", ".join(limpios)}])
    return limpios


def _dias_plazo(valor):
    if isinstance(valor, str) and valor.strip().isdigit():
        valor = int(valor.strip())
    if isinstance(valor, bool) or not isinstance(valor, int) or not 0 <= valor <= MAX_PLAZO:
        return None
    return valor


def plazos():
    """{prioridad: días} de los plazos activados; {} = desactivados."""
    from .pendientes import PRIORIDADES
    datos = _leer_config(CLAVE_PLAZOS)
    if not isinstance(datos, dict):
        return {}
    return {p: d for p in PRIORIDADES if (d := _dias_plazo(datos.get(p))) is not None}


def guardar_plazos(usuario, datos):
    """Guarda los plazos por prioridad (solo administradores; {} = desactivar). Una prioridad sin número no propone
    fecha. Códigos: solo_admin, prioridad_no_valida, plazo_no_valido."""
    from .pendientes import PRIORIDADES
    usuarios.exigir_admin(usuario)
    if not isinstance(datos, dict):
        raise ValueError("plazo_no_valido")
    limpio = {}
    for prioridad, dias in datos.items():
        if prioridad not in PRIORIDADES:
            raise ValueError("prioridad_no_valida")
        if dias is None or (isinstance(dias, str) and not dias.strip()):
            continue
        dias = _dias_plazo(dias)
        if dias is None:
            raise ValueError("plazo_no_valido")
        limpio[prioridad] = dias
    antes = plazos()
    _guardar_config(CLAVE_PLAZOS, limpio)
    if antes != limpio:
        def _texto(d):
            return ", ".join(f"{p}: {d[p]}" for p in PRIORIDADES if p in d)
        usuarios.auditar("configuracion", "configurar", "Plazos por prioridad",
                         cambios=[{"campo": "Plazos por prioridad", "antes": _texto(antes), "despues": _texto(limpio)}])
    return limpio


# ---------------------------------------------------------------- fecha límite

def _fecha(texto):
    """La fecha de «AAAA-MM-DD», o None si no lo es."""
    try:
        dia = datetime.strptime(str(texto or "").strip(), "%Y-%m-%d").date()
    except ValueError:
        return None
    return dia if 2000 <= dia.year <= 2100 else None


def fecha_propuesta(prioridad, hoy=None):
    """«AAAA-MM-DD»: hoy más los días de la prioridad; None si no hay plazo para ella."""
    dias = plazos().get(prioridad)
    if dias is None:
        return None
    return ((hoy or date.today()) + timedelta(days=dias)).isoformat()


def fecha_limite_valida(texto):
    """La fecha normalizada; vacío = None. ValueError «fecha_no_valida» si no es una fecha."""
    if texto is None or (isinstance(texto, str) and not texto.strip()):
        return None
    dia = _fecha(texto)
    if dia is None:
        raise ValueError("fecha_no_valida")
    return dia.isoformat()


def dias_para(fecha_limite, hoy=None):
    """Días que faltan (negativo si ya pasó); None sin fecha límite."""
    dia = _fecha(fecha_limite)
    return None if dia is None else (dia - (hoy or date.today())).days


def vencido(fecha_limite, hoy=None):
    """True si la fecha límite es anterior a hoy (en cualquier estado)."""
    dias = dias_para(fecha_limite, hoy)
    return dias is not None and dias < 0


# ---------------------------------------------------------------- estado

def interpretar_momento(texto):
    """La fecha y hora (en UTC) de un momento escrito con zona («Z» o «+01:00»); None si no la lleva o es ilegible."""
    try:
        texto = str(texto or "").strip()
        dado = datetime.fromisoformat(texto[:-1] + "+00:00" if texto.endswith(("Z", "z")) else texto)
        return None if dado.tzinfo is None else dado.astimezone(timezone.utc).replace(microsecond=0)
    except (ValueError, OverflowError):
        return None


def momento_efectivo(momento=None):
    """El momento de un cambio tal como se guarda («AAAA-MM-DDTHH:MM:SSZ», en UTC): [momento], salvo que no lleve
    zona, sea ilegible o futuro, que es ahora."""
    ahora = datetime.now(timezone.utc).replace(microsecond=0)
    dado = interpretar_momento(momento)
    return (ahora if dado is None else min(dado, ahora)).strftime(_FORMATO_MOMENTO)


def motivo_guardable(motivo, estricto=False, actual=None):
    """Lo que se guarda como motivo de espera. [estricto]: ValueError «motivo_obligatorio» o «motivo_no_valido»
    (vale además [actual], el que ya tiene, aunque se haya quitado de la lista). Sin [estricto] no se rechaza nada:
    sin motivo o desconocido es «otro», y un propio que ya no está en la lista se conserva, recortado."""
    motivo = motivo.strip() if isinstance(motivo, str) else ""
    if motivo in MOTIVOS:
        return motivo
    texto = motivo[len(PREFIJO_PROPIO):].strip() if motivo.startswith(PREFIJO_PROPIO) else ""
    if texto:
        for propio in motivos_propios():
            if propio.casefold() == texto.casefold():
                return PREFIJO_PROPIO + propio
        if not estricto:
            return PREFIJO_PROPIO + texto[:MAX_LARGO_MOTIVO].strip()
        if motivo == actual:
            return motivo
    if not estricto:
        return "otro"
    raise ValueError("motivo_no_valido" if motivo else "motivo_obligatorio")


def datos_pendientes(con):
    """{id: {estado, espera_motivo, estado_desde, fecha_limite}} de todos los pendientes, ya normalizados."""
    filas = con.execute("SELECT id, estado, espera_motivo, estado_desde, fecha_limite FROM pendientes").fetchall()
    resultado = {}
    for pid, estado, motivo, desde, limite in filas:
        estado = estado_valido(estado)
        resultado[pid] = {"estado": estado, "espera_motivo": (motivo or None) if estado == "en_espera" else None,
                          "estado_desde": desde or None, "fecha_limite": limite or None}
    return resultado


def cambiar_estado(db, usuario, pendiente_id, estado, motivo=None, momento=None, estricto=True):
    """Cambia el estado de un pendiente. Devuelve True, o False si era un cambio de la cola del móvil
    ([estricto]=False) anterior al que ya hay (gana el más reciente). Un técnico que pone «en_curso» uno sin asignar
    se lo queda. Códigos: sin_permiso, no_encontrado, pendiente_de_otro, estado_no_valido, motivo_obligatorio,
    motivo_no_valido."""
    from . import basedatos
    if usuario is None:
        usuario = usuarios.SESION_ACTUAL     # el PC; un usuario vacío no es «el de la sesión»: se niega
    if not usuario or not usuarios.puede_hacer_trabajos(usuario):
        raise ValueError("sin_permiso")
    fila = next((f for f in db.obtener_pendientes(sede=sedes.permitidas(usuario)) if f[0] == pendiente_id), None)
    if fila is None:
        raise ValueError("no_encontrado")
    if not usuarios.asignacion_visible(usuario, fila[3], fila[6]):
        raise ValueError("pendiente_de_otro")
    if estado not in ESTADOS:
        raise ValueError("estado_no_valido")
    admin = usuarios.es_admin(usuario)
    antes = basedatos.foto_pendiente(db, pendiente_id)
    con = db.conectar()
    try:
        con.execute("BEGIN IMMEDIATE")       # leer y escribir sin que nadie cambie nada entre medias
        f = con.execute("SELECT estado, espera_motivo, estado_desde, asignado_a FROM pendientes WHERE id = ?",
                        (pendiente_id,)).fetchone()
        if f is None:
            raise ValueError("no_encontrado")
        actual, motivo_actual, desde, asignado = f
        if not admin and asignado is not None and asignado != usuario["id"]:
            raise ValueError("pendiente_de_otro")
        nuevo_motivo = motivo_guardable(motivo, estricto, motivo_actual) if estado == "en_espera" else None
        cuando = momento_efectivo(momento)
        anterior = interpretar_momento(desde)
        if not estricto and anterior and interpretar_momento(cuando) < anterior:
            con.rollback()
            return False
        if estado != estado_valido(actual) or nuevo_motivo != (motivo_actual or None):
            con.execute("UPDATE pendientes SET estado = ?, espera_motivo = ?, estado_desde = ? WHERE id = ?",
                        (estado, nuevo_motivo, cuando, pendiente_id))
        if estado == "en_curso" and not admin:
            con.execute("UPDATE pendientes SET asignado_a = ?, asignado_nombre = ? WHERE id = ? AND asignado_a IS NULL",
                        (usuario["id"], usuario["nombre"], pendiente_id))
        con.commit()
    finally:
        con.close()                          # sin commit, se deshace
    despues = basedatos.foto_pendiente(db, pendiente_id)
    usuarios.auditar("pendientes", "editar", despues.get("titulo", ""),
                     cambios=usuarios.diferencias(antes, despues, basedatos.ETIQ_PENDIENTE))
    return True
