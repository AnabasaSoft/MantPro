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

"""Mini encuesta anónima y opcional que sale al abrir MantPro de escritorio.

Una encuesta POR INSTALACIÓN (no por usuario de MantPro ni del sistema): el
estado vive en encuesta.json, en la carpeta de datos del programa (como
config_copias.json). No usa QSettings (es por usuario del SO) ni la base de
datos (podría sincronizarse).

Qué se envía, y solo eso: un id aleatorio de la instalación, el estado, las
cinco respuestas (códigos), el texto libre (máx. 1000 caracteres), el idioma, la
versión y el sistema operativo. Sin token ni cabecera de autenticación aunque el
PC esté vinculado a MantPro Cloud; nada de la empresa, los usuarios ni la BD.

Patrón sin conexión: la acción se aplica en local, la carga se encola en
encuesta.json y enviar_pendientes() (bloqueante, para llamarla desde un hilo) la
envía cuando puede. Como mucho queda una carga en la cola."""

import json
import os
import re
import sys
import threading
import uuid

import requests

from . import nube
from .rutas import DATA_DIR
from .seguridad import escribir_atomico
from .. import version

RUTA_ESTADO = os.path.join(DATA_DIR, "encuesta.json")      # las pruebas lo redirigen

ARRANQUE_PRIMERA_VEZ = 3        # sale en este arranque (si no se ha contestado ni rechazado)
ARRANQUES_TRAS_POSPONER = 3     # «Ahora no»: vuelve a salir a los 3 arranques
MAX_VECES_MOSTRADA = 3          # como mucho 3 veces en total que se muestre
MAX_TEXTO = 1000
TIMEOUT_ENVIO = 10

ESTADO_CONTESTADA = "contestada"
ESTADO_RECHAZADA = "rechazada"
ESTADO_POSPUESTA = "pospuesta"
ESTADOS = (ESTADO_CONTESTADA, ESTADO_RECHAZADA, ESTADO_POSPUESTA)

# Preguntas y códigos válidos de cada una (el orden es el del cuadro)
OPCIONES = {
    "sector": ("taller", "industria", "edificios", "hosteleria", "autonomo", "otro"),
    "personas": ("1", "2-5", "6-20", "mas20"),
    "antes": ("papel", "excel", "otro_programa", "nada"),
    "conocio": ("google", "recomendacion", "sourceforge_github", "otro"),
    "nube": ("si", "quiza", "no"),
}

_cerrojo = threading.RLock()
_enviando = threading.Lock()  # un solo envío a la vez (ver enviar_pendientes)
_arranque_registrado = False


def _estado_inicial():
    return {"id": str(uuid.uuid4()), "arranques": 0, "estado": None, "veces_pospuesta": 0,
            "proximo_arranque": 0, "envios_pendientes": []}


def _entero(valor):
    return valor if isinstance(valor, int) and not isinstance(valor, bool) and valor >= 0 else 0


def cargar_estado():
    """Lee encuesta.json. Si no existe o está corrupto, empieza de cero (sin romper el arranque)."""
    estado = _estado_inicial()
    try:
        with open(RUTA_ESTADO, encoding="utf-8") as f:
            leido = json.load(f)
        if not isinstance(leido, dict):
            raise ValueError("no es un objeto")
    except (OSError, ValueError):
        return estado
    if isinstance(leido.get("id"), str) and re.fullmatch(r"[0-9a-f-]{36}", leido["id"]):
        estado["id"] = leido["id"]
    for campo in ("arranques", "veces_pospuesta", "proximo_arranque"):
        estado[campo] = _entero(leido.get(campo))
    estado["estado"] = leido.get("estado") if leido.get("estado") in ESTADOS else None
    pendientes = leido.get("envios_pendientes")
    estado["envios_pendientes"] = [c for c in pendientes if isinstance(c, dict)][-1:] if isinstance(pendientes, list) else []
    return estado


def guardar_estado(estado):
    try:
        os.makedirs(os.path.dirname(os.path.abspath(RUTA_ESTADO)), exist_ok=True)
        escribir_atomico(RUTA_ESTADO, json.dumps(estado, ensure_ascii=False, indent=1))
        return True
    except OSError:
        return False        # la encuesta nunca debe romper nada


def registrar_arranque():
    """Suma 1 a los arranques, una sola vez por proceso. Devuelve el estado."""
    global _arranque_registrado
    with _cerrojo:
        estado = cargar_estado()
        if not _arranque_registrado:
            _arranque_registrado = True
            estado["arranques"] += 1
        guardar_estado(estado)     # también deja creado el id la primera vez
        return estado


def debe_mostrarse(estado=None):
    estado = estado or cargar_estado()
    if estado["estado"] is None:
        return estado["arranques"] >= ARRANQUE_PRIMERA_VEZ
    if estado["estado"] == ESTADO_POSPUESTA:
        return estado["veces_pospuesta"] < MAX_VECES_MOSTRADA and estado["arranques"] >= estado["proximo_arranque"]
    return False


def so_actual():
    if sys.platform.startswith("win"):
        return "windows"
    if sys.platform.startswith("linux"):
        return "linux"
    if sys.platform == "darwin":
        return "macos"
    return "otro"


def construir_carga(estado_id, estado, respuestas=None, texto="", idioma="es"):
    """La carga exacta que se envía. Lanza ValueError si algo no es válido."""
    if estado not in ESTADOS:
        raise ValueError(f"estado no válido: {estado!r}")
    if not isinstance(idioma, str) or not re.fullmatch(r"[a-z]{2,3}", idioma):
        raise ValueError(f"idioma no válido: {idioma!r}")
    if estado != ESTADO_CONTESTADA:
        respuestas, texto = {}, ""
    else:
        respuestas = respuestas or {}
        if not isinstance(respuestas, dict) or set(respuestas) - set(OPCIONES):
            raise ValueError("respuestas no válidas")
        for pregunta, valor in respuestas.items():
            if valor is not None and valor not in OPCIONES[pregunta]:
                raise ValueError(f"valor no válido en {pregunta}: {valor!r}")
        respuestas = {p: respuestas.get(p) for p in OPCIONES}
        if not isinstance(texto, str):
            raise ValueError("texto no válido")
        texto = texto.strip()[:MAX_TEXTO]
        if not texto and all(v is None for v in respuestas.values()):
            raise ValueError("encuesta vacía")
    return {"id": estado_id, "estado": estado, "respuestas": respuestas, "texto": texto, "idioma": idioma,
            "version": version_para_enviar(), "so": so_actual()}


def version_para_enviar():
    """La versión tal como la acepta el servidor ([0-9A-Za-z.+-], máx. 20).

    Desde el código fuente vale «Dev Version»: con el espacio el servidor
    devolvería 400 y la encuesta se perdería sin avisar."""
    limpia = re.sub(r"[^0-9A-Za-z.+-]+", "-", str(version.APP_VERSION)).strip("-")[:20]
    return limpia or "desconocida"


def _encolar(estado, carga):
    """Una sola carga por instalación: la última sustituye a la anterior, salvo que una
    «pospuesta»/«rechazada» nunca sustituye a una «contestada»."""
    previa = estado["envios_pendientes"][-1] if estado["envios_pendientes"] else None
    if previa and previa.get("estado") == ESTADO_CONTESTADA and carga["estado"] != ESTADO_CONTESTADA:
        return
    estado["envios_pendientes"] = [carga]


def _registrar(nuevo_estado, respuestas, texto, idioma, posponer=False):
    with _cerrojo:
        estado = cargar_estado()
        carga = construir_carga(estado["id"], nuevo_estado, respuestas, texto, idioma)
        estado["estado"] = nuevo_estado
        if posponer:
            estado["veces_pospuesta"] += 1
            estado["proximo_arranque"] = estado["arranques"] + ARRANQUES_TRAS_POSPONER
        _encolar(estado, carga)
        guardar_estado(estado)
        return carga


def contestar(respuestas, texto, idioma):
    return _registrar(ESTADO_CONTESTADA, respuestas, texto, idioma)


def rechazar(idioma):
    return _registrar(ESTADO_RECHAZADA, None, "", idioma)


def posponer(idioma):
    return _registrar(ESTADO_POSPUESTA, None, "", idioma, posponer=True)


def envio_permitido():
    """Desde el código fuente (APP_VERSION «Dev Version») no se envía a MantPro Cloud de producción, para no
    ensuciar los resultados: solo si se apunta a otro servidor con MANTPRO_CLOUD_URL (pruebas)."""
    return version.APP_VERSION != "Dev Version" or bool(os.environ.get("MANTPRO_CLOUD_URL"))


def enviar_pendientes():
    """Bloqueante: para llamarla desde un hilo. POST sin token a {url_base}/encuesta. 2xx o 400 retiran la
    carga de la cola (400 = carga inválida, no se reintenta); red, 5xx o 429 la dejan para el siguiente arranque.
    Solo un envío a la vez: si ya hay otro en marcha se sale, y ese vuelve a mirar la cola al terminar (así una
    carga encolada mientras tanto sale en esa misma vuelta y nada se envía dos veces).
    Devuelve cuántas cargas se han retirado."""
    if not envio_permitido() or not _enviando.acquire(blocking=False):
        return 0
    try:
        intentadas = []
        retiradas = 0
        while True:
            with _cerrojo:
                pendientes = [c for c in cargar_estado()["envios_pendientes"] if c not in intentadas]
            if not pendientes:
                return retiradas
            for carga in pendientes:
                intentadas.append(carga)
                try:
                    r = requests.post(nube.url_base() + "/encuesta", json=carga, timeout=TIMEOUT_ENVIO)
                except (requests.RequestException, OSError):
                    continue
                if 200 <= r.status_code < 300 or r.status_code == 400:
                    with _cerrojo:
                        estado = cargar_estado()
                        estado["envios_pendientes"] = [c for c in estado["envios_pendientes"] if c != carga]
                        guardar_estado(estado)
                    retiradas += 1
    finally:
        _enviando.release()


def enviar_en_segundo_plano(espera=0):
    """Lanza enviar_pendientes() en un hilo daemon (tras [espera] segundos); nunca bloquea la interfaz."""
    def tarea():
        try:
            enviar_pendientes()
        except Exception:
            pass
    temporizador = threading.Timer(espera, tarea) if espera else threading.Thread(target=tarea)
    temporizador.daemon = True
    temporizador.start()
    return temporizador
