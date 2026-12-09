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

"""Firma del cliente al terminar un trabajo (sin Qt).

Cada sede puede pedir que, al terminar un trabajo, firme el cliente o responsable: la imagen de la firma (un PNG
en la carpeta de fotos) y su nombre. Si no puede firmar nadie, se termina sin firma escribiendo un motivo. Las tres
cosas se guardan en columnas de `tareas` (`firma`, `firma_nombre`, `firma_motivo`) y salen en el historial y en los
PDF. Lo usan el PC, la API del móvil y MantPro Web."""

import os
import uuid

from . import sedes as _sedes
from . import usuarios as _usuarios

COLUMNAS = ("firma", "firma_nombre", "firma_motivo")


def _t(clave):
    from .. import idiomas
    return idiomas.t(clave)


def _conn():
    return _usuarios._conn()


def inicializar():
    """Añade a `tareas` las columnas de la firma si faltan (idempotente)."""
    con = _conn()
    columnas = {f[1] for f in con.execute("PRAGMA table_info(tareas)")}
    for columna in COLUMNAS:
        if columna not in columnas:
            con.execute(f"ALTER TABLE tareas ADD COLUMN {columna} TEXT")
    con.commit()
    con.close()


def requerida(sede_id):
    """Si los trabajos de la sede (None = la principal) piden firma al terminarse."""
    return _sedes.firma_activa(sede_id)


def nombre_unico():
    """Nombre de fichero (PNG) nuevo y único para una firma."""
    return f"firma_{uuid.uuid4().hex}.png"


def guardar_png(datos, carpeta):
    """Guarda los bytes de una firma (PNG) en [carpeta] con nombre único y devuelve ese nombre (None si no es una
    imagen válida: entonces no deja nada)."""
    from . import cifrado_ficheros, seguridad
    nombre = nombre_unico()
    ruta = os.path.join(carpeta, nombre)
    temporal = cifrado_ficheros.ruta_temporal_clara(ruta)      # se valida en claro y luego se publica (cifrado si toca)
    try:
        with open(temporal, "wb") as f:
            f.write(datos)
        if not seguridad.foto_valida(temporal):
            return None
        cifrado_ficheros.publicar(temporal, ruta)
    except (OSError, cifrado_ficheros.ErrorCifrado):
        return None
    finally:
        try:
            os.remove(temporal)
        except OSError:
            pass
    return nombre


def validar(firma, nombre, motivo, estricto=False):
    """(firma, nombre, motivo) normalizado (sin espacios sobrantes; sin firma = None). ValueError con la clave de
    error: «firma_sin_nombre» (hay firma pero no quién firma). Con [estricto], también «firma_o_motivo» (ni firma ni
    motivo). Con firma y motivo a la vez, se descarta el motivo."""
    firma = (str(firma).strip() if firma else "") or None
    nombre = (nombre or "").strip()
    motivo = (motivo or "").strip()
    if firma and not nombre:
        raise ValueError("firma_sin_nombre")
    if firma:
        motivo = ""
    elif estricto and not motivo:
        raise ValueError("firma_o_motivo")
    if not firma:
        nombre = ""
    return firma, nombre, motivo


def comprobar(sede_id, firma, nombre, motivo, estricto=True):
    """Lo que hay que guardar al terminar un trabajo de la sede: (firma, nombre, motivo). Estricto (PC y web): si la
    sede la pide, exige firma con nombre o un motivo. No estricto (la cola del móvil, que trabaja sin conexión y
    puede llevar una configuración vieja): nunca rechaza, guarda lo que llegue."""
    if estricto and requerida(sede_id):
        return validar(firma, nombre, motivo, estricto=True)
    # Tolerante: se guarda lo que llegue y no se pierde nada (una firma sin nombre, o un nombre cuyo PNG no llegó,
    # se conservan). Si la sede la exige y no llegó ni firma ni motivo, queda anotado que la firma no se recibió.
    firma = (str(firma).strip() if firma else "") or None
    nombre = (nombre or "").strip()
    motivo = (motivo or "").strip()
    if firma:
        motivo = ""
    elif not motivo and requerida(sede_id):
        motivo = _t("firma_no_recibida")
    return firma, nombre, motivo


def guardar(db, tarea_id, firma, nombre, motivo):
    """Apunta la firma (o el motivo de no haberla) en el trabajo [tarea_id]. Sin nada que apuntar, no toca nada."""
    if not (firma or nombre or motivo):
        return
    con = db.conectar()
    try:
        con.execute("UPDATE tareas SET firma = ?, firma_nombre = ?, firma_motivo = ? WHERE id = ?",
                    (firma or None, nombre or None, motivo or None, tarea_id))
        con.commit()
    finally:
        con.close()


def de_trabajos(db, ids):
    """{id: {"firma", "nombre", "motivo"}} de los trabajos [ids] que llevan algo de firma. [db]: None = la base de
    trabajos de MantPro (para los informes, que no tienen gestor)."""
    ids = list(ids)
    if not ids:
        return {}
    marcas = ",".join("?" * len(ids))
    con = db.conectar() if db is not None else _conn()
    try:
        filas = con.execute(f"SELECT id, firma, firma_nombre, firma_motivo FROM tareas WHERE id IN ({marcas})",
                            ids).fetchall()
    finally:
        con.close()
    return {f[0]: {"firma": f[1] or None, "nombre": f[2] or "", "motivo": f[3] or ""}
            for f in filas if f[1] or f[2] or f[3]}


def texto(tarea):
    """«Firmado por X» / «Sin firma: motivo» / "" para los informes. [tarea]: dict con `firma`, `firma_nombre` (o
    `nombre`) y `firma_motivo` (o `motivo`)."""
    if not tarea:
        return ""
    nombre = (tarea.get("firma_nombre") or tarea.get("nombre") or "").strip()
    motivo = (tarea.get("firma_motivo") or tarea.get("motivo") or "").strip()
    if tarea.get("firma"):
        return _t("firma_firmado_por").format(nombre=nombre) if nombre else _t("firma_firmado")
    if motivo:
        return _t("firma_sin_firma").format(motivo=motivo)
    return ""
