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

"""
identidad_datos.py — De qué datos son los cambios que un móvil tiene sin enviar.

Ajuste compartido `identidad_datos` (uuid en hexadecimal) de la tabla `config`: viaja a MantPro Cloud y en la
exportación completa. El servidor lo da a las apps (login y cabecera `X-MantPro-Datos`); las apps lo devuelven al
enviar sus colas y, si no coincide (se ha importado otra empresa o una copia distinta), no se aplica nada.

Si falta se crea: al azar en un PC sin MantPro Cloud; vinculado a la nube (también el trabajador de la nube) se
deriva de la empresa, para que todos lleguen al mismo valor sin tener que esperar unos a otros, y se guarda sin
anotarlo como cambio (nunca pisa el que ya haya en la nube). Python puro.
"""

import os
import time
import uuid

from . import nube, sincro_nube, sincronizacion
from .conexion_bd import conectar

CLAVE = "identidad_datos"
CABECERA = "X-MantPro-Datos"

# En memoria para no abrir la base en cada petición: se olvida al importar o restaurar ([invalidar]) y, por si
# cambia desde otro proceso, a los pocos segundos.
CADUCA = 5.0
_cache = {}


def invalidar():
    _cache.clear()


def vigente(db_path):
    """Como [obtener], con caché."""
    valor, cuando = _cache.get(db_path, (None, 0.0))
    if valor and time.monotonic() - cuando < CADUCA:
        return valor
    valor = obtener(db_path)
    if valor:
        _cache[db_path] = (valor, time.monotonic())
    return valor


def nueva():
    return uuid.uuid4().hex


def leer(con):
    fila = con.execute("SELECT valor FROM config WHERE clave = ?", (CLAVE,)).fetchone()
    return fila[0] if fila and fila[0] else None


def guardar_si_falta(con, valor):
    """Sin commit: lo hace quien llama."""
    con.execute("DELETE FROM config WHERE clave = ? AND (valor IS NULL OR valor = '')", (CLAVE,))
    con.execute("INSERT OR IGNORE INTO config (clave, valor) VALUES (?, ?)", (CLAVE, valor))


def _empresa_vinculada(carpeta):
    try:
        estado = sincro_nube.estado(carpeta)
        if estado:
            return estado["empresa_uuid"]
        return ((nube.sesion(carpeta) or {}).get("empresa") or {}).get("uuid")
    except Exception:           # noqa: BLE001
        return None


def obtener(db_path):
    """La identidad de los datos de [db_path] (mantenimiento.db), creándola si falta. None si no se puede leer."""
    try:
        con = conectar(db_path, timeout=20)
        try:
            valor = leer(con)
            if valor:
                return valor
            empresa = _empresa_vinculada(os.path.dirname(os.path.abspath(db_path)))
            if not empresa:
                guardar_si_falta(con, nueva())
                con.commit()
                return leer(con)
            derivada = uuid.uuid5(uuid.NAMESPACE_URL, f"mantpro:datos:{empresa}").hex
            try:
                with sincronizacion.silenciar(con):
                    guardar_si_falta(con, derivada)
                con.commit()
            except Exception as e:      # noqa: BLE001  (sin registro de cambios todavía: se guardará luego)
                con.rollback()
                print(f"identidad de los datos: {e}")
                return derivada
            return leer(con)
        finally:
            con.close()
    except Exception as e:              # noqa: BLE001  (también los de SQLCipher)
        print(f"identidad de los datos: {e}")
        return None


def leer_de(db_path):
    """La guardada en [db_path], sin crearla. None si no hay o no se puede leer."""
    try:
        con = conectar(db_path, timeout=20)
        try:
            return leer(con)
        finally:
            con.close()
    except Exception:               # noqa: BLE001
        return None


def conservar_al_restaurar(db_path, anterior):
    """Tras restaurar una copia: si no trae identidad (es de antes de existir), se queda la que tenía el PC,
    [anterior], para que los móviles sigan enviando lo suyo sin preguntar. La de la copia, si la trae, manda."""
    invalidar()
    if not anterior:
        return
    try:
        con = conectar(db_path, timeout=20)
        try:
            guardar_si_falta(con, anterior)
            con.commit()
        finally:
            con.close()
    except Exception as e:          # noqa: BLE001
        print(f"identidad de los datos: {e}")
