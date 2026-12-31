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

"""Cliente de MantPro Cloud: inicio de sesión, licencia y cierre de sesión.

MantPro sigue funcionando entero sin la nube (modo local). Iniciar sesión solo
vincula este PC con una cuenta de MantPro Cloud para sincronizar. El servidor
únicamente INFORMA del estado de la licencia; lo que se hace con él lo decide
este cliente (ver estado_efectivo). Nunca se bloquean ni se retienen los datos
locales.

Qué se guarda en este PC:
- El token de la sesión, en el llavero del sistema (o, si no hay, en un fichero
  de la carpeta de datos que solo puede leer el usuario).
- Los datos de la cuenta y la última licencia conocida, en nube.json.
- La contraseña NO se guarda nunca: solo viaja al iniciar sesión.

Los errores se devuelven como CÓDIGOS (segundo valor de la tupla), nunca como
texto: la interfaz los traduce a cada idioma."""

import hashlib
import json
import re
import os
import socket
from datetime import date, datetime, timedelta, timezone
from urllib.parse import urlparse

import requests

from .rutas import DATA_DIR
from .seguridad import escribir_atomico
from . import conexion_bd

URL_POR_DEFECTO = "https://mantpro-cloud.com/api/v1"
URL_WEB = "https://www.mantpro-cloud.com"     # web de MantPro Cloud (se abre en el navegador)
IDIOMAS_WEB = ("es", "en", "eu", "ca", "gl", "pt", "fr", "de", "ru", "zh", "it", "pl")   # idiomas de la web (el castellano, en la raíz)


def url_registro(idioma):
    """Página de alta de MantPro Cloud en la web, en el idioma dado (castellano si la web no lo tiene)."""
    idioma = idioma if idioma in IDIOMAS_WEB else "es"
    return "https://mantpro-cloud.com/" + ("" if idioma == "es" else idioma + "/") + "registro/"


def url_cuenta(idioma, seccion=""):
    """«Mi cuenta» de la web (pagar o recontratar, portal de Stripe, comprar espacio).
    [seccion]: "espacio" para ir directamente a comprar más espacio."""
    idioma = idioma if idioma in IDIOMAS_WEB else "es"
    url = "https://mantpro-cloud.com/" + ("" if idioma == "es" else idioma + "/") + "cuenta/"
    return url + ("#" + seccion if seccion else "")


def url_renovar(idioma):
    """«Mi cuenta» de la web avisando de la suspensión por impago: adonde se lleva a pagar."""
    return url_cuenta(idioma) + "?suspendida=1"


def url_recuperar(idioma):
    """Página de la web para recuperar la contraseña de MantPro Cloud (te llega un enlace por correo), en el idioma dado."""
    idioma = idioma if idioma in IDIOMAS_WEB else "es"
    return "https://mantpro-cloud.com/" + ("" if idioma == "es" else idioma + "/") + "recuperar/"
TIMEOUT = 10                       # segundos por petición
SERVICIO_LLAVERO = "MantPro Cloud"
GRACIA_POR_DEFECTO = 7             # si el servidor no dice otra cosa

# Códigos de error que devuelve este módulo. Los que manda el servidor se pasan tal cual.
SIN_CONEXION = "sin_conexion"
RESPUESTA_NO_VALIDA = "respuesta_no_valida"
SESION_CADUCADA = "sesion_caducada"
SIN_SESION = "sin_sesion"
URL_NO_VALIDA = "url_no_valida"


def url_base():
    """Dirección de la API. Solo se cambia con MANTPRO_CLOUD_URL (pruebas o
    servidor propio); debe ser HTTPS, salvo en esta misma máquina."""
    return (os.environ.get("MANTPRO_CLOUD_URL") or URL_POR_DEFECTO).rstrip("/")


def parametros_qr(carpeta=None):
    """Lo que el QR de vinculación de los móviles añade cuando este PC tiene sesión de MantPro Cloud:
    «&n=dominio&e=uuid-de-la-empresa». Con eso la app puede sincronizar directamente con la nube (en
    `https://dominio/m/uuid`) cuando el PC no responde. Sin sesión o sin dirección HTTPS devuelve "" y el
    QR queda como siempre (solo el PC). Con la cuenta suspendida también se añade: las apps pasan al PC
    en cuanto la nube les dice que está suspendida, y así al pagar o levantar la suspensión vuelven a
    usar la nube solas, sin tener que escanear otra vez. Las apps antiguas ignoran estos parámetros."""
    ses = sesion(carpeta) or {}
    empresa = str((ses.get("empresa") or {}).get("uuid") or "")
    if not re.fullmatch(r"[0-9a-f]{32}", empresa):
        return ""
    p = urlparse(url_base())
    if p.scheme != "https" or not p.netloc or not re.fullmatch(r"[A-Za-z0-9.:-]+", p.netloc):
        return ""
    return f"&n={p.netloc}&e={empresa}"


def _url_valida(url):
    p = urlparse(url)
    if p.scheme == "https" and p.hostname:
        return True
    return p.scheme == "http" and p.hostname in ("localhost", "127.0.0.1", "::1")


def _carpeta(carpeta):
    return carpeta or DATA_DIR


def _ruta_datos(carpeta=None):
    return os.path.join(_carpeta(carpeta), "nube.json")


def _ruta_token(carpeta=None):
    return os.path.join(_carpeta(carpeta), "nube_token.json")


def _usuario_llavero(carpeta=None):
    return "nube-" + conexion_bd._usuario_llavero(_carpeta(carpeta))


# ---------------------------------------------------------------- estado guardado

def sesion(carpeta=None):
    """Datos guardados de la sesión (cuenta, empresa, licencia, comprobada), o
    None si este PC no tiene sesión de MantPro Cloud. No incluye el token."""
    try:
        with open(_ruta_datos(carpeta), encoding="utf-8") as f:
            datos = json.load(f)
        return datos if isinstance(datos, dict) and datos.get("cuenta") else None
    except (OSError, ValueError):
        return None


def _guardar_sesion(datos, carpeta=None):
    ruta = _ruta_datos(carpeta)
    escribir_atomico(ruta, json.dumps(datos, ensure_ascii=False, indent=1))
    try:
        os.chmod(ruta, 0o600)
    except OSError:
        pass


def token(carpeta=None):
    """Token de la sesión (llavero o fichero de respaldo), o None."""
    llavero = conexion_bd._llavero()
    if llavero is not None:
        try:
            valor = llavero.get_password(SERVICIO_LLAVERO, _usuario_llavero(carpeta))
            if valor:
                return valor
        except Exception:
            pass
    try:
        with open(_ruta_token(carpeta), encoding="utf-8") as f:
            return json.load(f)["token"]
    except (OSError, ValueError, KeyError, TypeError):
        return None


def _guardar_token(valor, carpeta=None):
    """Guarda el token en el llavero; si no hay, en un fichero que solo lee el usuario."""
    llavero = conexion_bd._llavero()
    if llavero is not None:
        try:
            llavero.set_password(SERVICIO_LLAVERO, _usuario_llavero(carpeta), valor)
            if llavero.get_password(SERVICIO_LLAVERO, _usuario_llavero(carpeta)) == valor:
                try:
                    os.remove(_ruta_token(carpeta))
                except OSError:
                    pass
                return "llavero"
        except Exception:
            pass
    ruta = _ruta_token(carpeta)
    escribir_atomico(ruta, json.dumps({"token": valor}))
    try:
        os.chmod(ruta, 0o600)
    except OSError:
        pass
    return "fichero"


def _borrar_token(carpeta=None):
    llavero = conexion_bd._llavero()
    if llavero is not None:
        try:
            llavero.delete_password(SERVICIO_LLAVERO, _usuario_llavero(carpeta))
        except Exception:
            pass
    try:
        os.remove(_ruta_token(carpeta))
    except OSError:
        pass


# ---------------------------------------------------------------- red

def _ahora_iso(ahora=None):
    ahora = ahora or datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0)
    return ahora.strftime("%Y-%m-%dT%H:%M:%S")


def _peticion(metodo, ruta, json_cuerpo=None, token_=None, timeout=None, detalle=None):
    """Una petición a la API. Devuelve (datos, None) o (None, código).
    [timeout]: segundos (por defecto TIMEOUT; la sincronización pide más).
    [detalle]: diccionario donde dejar el cuerpo entero de una respuesta de error."""
    base = url_base()
    if not _url_valida(base):
        return None, URL_NO_VALIDA
    cabeceras = {"Accept": "application/json"}
    if token_:
        cabeceras["Authorization"] = "Bearer " + token_
    try:
        r = requests.request(metodo, base + ruta, json=json_cuerpo, headers=cabeceras, timeout=timeout or TIMEOUT)
    except (requests.RequestException, socket.error, OSError):
        return None, SIN_CONEXION
    if detalle is not None and r.status_code == 429:
        detalle["estado_http"] = 429          # aunque el cuerpo no sea JSON (nginx): la sincronización reintenta
    try:
        cuerpo = r.json()
    except ValueError:
        return None, RESPUESTA_NO_VALIDA
    if not isinstance(cuerpo, dict):
        return None, RESPUESTA_NO_VALIDA
    if r.status_code >= 400:
        if detalle is not None:
            detalle.update(cuerpo)
        codigo = cuerpo.get("error")
        return None, codigo if isinstance(codigo, str) and codigo else RESPUESTA_NO_VALIDA
    return cuerpo, None


def iniciar_sesion(correo, password, dispositivo=None, carpeta=None, ahora=None):
    """Inicia sesión en MantPro Cloud y la guarda en este PC.
    Devuelve (datos de la sesión, None) o (None, código de error). Con la cuenta suspendida no se
    guarda nada: "licencia_suspendida" (a mano) o "licencia_suspendida_impago" (se arregla pagando)."""
    correo = (correo or "").strip()
    if not correo or not password:
        return None, "datos_incompletos"
    cuerpo = {"correo": correo, "password": password}
    if dispositivo:
        cuerpo["dispositivo"] = dispositivo
    detalle = {}
    res, error = _peticion("POST", "/login", cuerpo, detalle=detalle)
    if error:
        if error == "licencia_suspendida" and detalle.get("motivo") == "impago":
            error = "licencia_suspendida_impago"
        return None, error
    try:
        datos = {"cuenta": res["cuenta"], "empresa": res["empresa"], "licencia": res["licencia"],
                 "expira": res.get("expira"), "comprobada": _ahora_iso(ahora)}
        nuevo_token = res["token"]
        if not isinstance(nuevo_token, str) or not nuevo_token:
            raise ValueError
    except (KeyError, ValueError, TypeError):
        return None, RESPUESTA_NO_VALIDA
    _guardar_token(nuevo_token, carpeta)
    _guardar_sesion(datos, carpeta)
    return datos, None


def comprobar_licencia(carpeta=None, ahora=None):
    """Pregunta al servidor la licencia y la guarda. Devuelve (datos de la sesión,
    None) o (None, código). Si el servidor dice que la sesión ya no vale
    (SESION_CADUCADA), se borra la sesión de este PC; si no hay conexión se
    conserva la última licencia conocida (el cliente aplica el margen de gracia)."""
    actual = sesion(carpeta)
    tk = token(carpeta)
    if not actual or not tk:
        return None, SIN_SESION
    res, error = _peticion("GET", "/licencia", token_=tk)
    if error == "no_autorizado":
        cerrar_sesion(carpeta, avisar=False)
        return None, SESION_CADUCADA
    if error:
        return None, error
    if not isinstance(res.get("licencia"), dict):
        return None, RESPUESTA_NO_VALIDA
    actual["licencia"] = res["licencia"]
    for clave in ("cuenta", "empresa"):
        if isinstance(res.get(clave), dict):
            actual[clave] = res[clave]
    actual["comprobada"] = _ahora_iso(ahora)
    # Espacio usado (GET /cuenta): si falla (servidor antiguo, sin conexión) se queda el último conocido
    cuenta, error_cuenta = _peticion("GET", "/cuenta", token_=tk)
    if not error_cuenta and isinstance(cuenta.get("uso_mb"), (int, float)):
        actual["espacio"] = {"uso_mb": float(cuenta["uso_mb"]), "comprobado": actual["comprobada"]}
    # Anuncios del operador activos (si el servidor es antiguo y no los trae, se queda lo último que hubiera)
    if not error_cuenta and isinstance(cuenta.get("anuncios"), list):
        actual["anuncios"] = [a for a in cuenta["anuncios"] if isinstance(a, dict)]
    # Prueba de restauración de la copia en la nube de esta empresa (si el servidor es antiguo y no la trae, se queda la última)
    if not error_cuenta and "copia_comprobada" in cuenta:
        actual["copia_comprobada"] = copia_comprobada_valida(cuenta["copia_comprobada"])
    _guardar_sesion(actual, carpeta)
    return actual, None


def copia_comprobada_valida(valor):
    """{"fecha": "AAAA-MM-DD...", "ok": bool} tal cual lo manda el servidor, o None si no hay prueba o no es de fiar."""
    if (isinstance(valor, dict) and isinstance(valor.get("fecha"), str) and len(valor["fecha"]) >= 10
            and isinstance(valor.get("ok"), bool)):
        return {"fecha": valor["fecha"], "ok": valor["ok"]}
    return None


def refrescar_anuncios(carpeta=None, timeout=3):
    """Trae solo los anuncios activos (GET /cuenta) y los guarda en la sesión, para el GET /api/anuncios de los
    móviles: comprobar_licencia va cada pocas horas y un anuncio nuevo tardaría eso en llegarles. Timeout corto porque
    el móvil espera la respuesta. Devuelve la sesión: la nueva o, si falla (sin conexión, servidor antiguo), la de
    antes. Nunca cierra la sesión: de eso se ocupa comprobar_licencia."""
    actual = sesion(carpeta)
    tk = token(carpeta)
    if not actual or not tk:
        return actual
    cuenta, error = _peticion("GET", "/cuenta", token_=tk, timeout=timeout)
    if error or not isinstance(cuenta.get("anuncios"), list):
        return actual
    actual["anuncios"] = [a for a in cuenta["anuncios"] if isinstance(a, dict)]
    _guardar_sesion(actual, carpeta)
    return actual


def cerrar_sesion(carpeta=None, avisar=True):
    """Cierra la sesión en este PC (siempre) y, si hay conexión, en el servidor
    (para que el token deje de valer). Nunca toca los datos de mantenimiento."""
    tk = token(carpeta)
    if avisar and tk:
        _peticion("POST", "/logout", token_=tk)       # si falla, da igual: el token caduca solo
    _borrar_token(carpeta)
    try:
        os.remove(_ruta_datos(carpeta))
    except OSError:
        pass


# ---------------------------------------------------------------- anuncios del operador

_FMT_ANUNCIO = "%Y-%m-%dT%H:%M:%SZ"


def huella_usuario(login):
    """Huella de un usuario para decirle al servidor que ha entendido un anuncio sin darle su nombre. IDÉNTICA a la
    del servidor (MantPro Cloud, servidor/anuncios.py, huella): si una cambia, la otra también."""
    return hashlib.sha256(("mantpro-anuncio:" + (login or "").strip().casefold()).encode("utf-8")).hexdigest()


def _texto_anuncio(textos, idioma):
    """(título, texto) del anuncio en [idioma] o, si ese idioma no tiene nada, en español."""
    par = (textos or {}).get(idioma) if isinstance(textos, dict) else None
    if not (isinstance(par, dict) and (par.get("titulo") or par.get("texto"))):
        par = (textos or {}).get("es") if isinstance(textos, dict) else None
    par = par if isinstance(par, dict) else {}
    return str(par.get("titulo") or ""), str(par.get("texto") or "")


def anuncios_pendientes(datos, login, idioma, ahora=None, vistos_locales=()):
    """Los anuncios del operador (los últimos guardados por comprobar_licencia) que ese usuario aún no ha entendido,
    como [{id, nivel, titulo, texto}], por fecha de inicio. Se descartan los que ya han acabado (o aún no empiezan)
    según el reloj de este PC, los que el servidor dice que ese usuario ya vio (por su huella) y los de
    [vistos_locales] (ids que este PC ya mostró, por si el aviso al servidor no llegó). [ahora]: datetime UTC sin zona."""
    if not isinstance(datos, dict) or not isinstance(datos.get("anuncios"), list) or not (login or "").strip():
        return []
    ahora = ahora or datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0)
    mia, locales = huella_usuario(login), {i for i in vistos_locales}
    salida = []
    for a in datos["anuncios"]:
        try:
            desde = datetime.strptime(a["desde"], _FMT_ANUNCIO)
            hasta = datetime.strptime(a["hasta"], _FMT_ANUNCIO)
            ident = int(a["id"])
        except (KeyError, ValueError, TypeError):
            continue
        if not (desde <= ahora < hasta) or ident in locales:
            continue
        if mia in (a.get("vistos") if isinstance(a.get("vistos"), list) else []):
            continue
        titulo, texto = _texto_anuncio(a.get("textos"), idioma)
        if not (titulo or texto):
            continue
        salida.append({"id": ident, "nivel": "importante" if a.get("nivel") == "importante" else "info",
                       "titulo": titulo, "texto": texto, "_desde": a["desde"]})
    salida.sort(key=lambda x: (x["_desde"], x["id"]))
    for x in salida:
        del x["_desde"]
    return salida


def textos_anuncio_validos(textos):
    """Solo los idiomas con título o texto, como {idioma: {titulo, texto}} de cadenas (lo que se manda al móvil)."""
    salida = {}
    for idioma, par in (textos.items() if isinstance(textos, dict) else ()):
        if isinstance(idioma, str) and isinstance(par, dict) and (par.get("titulo") or par.get("texto")):
            salida[idioma] = {"titulo": str(par.get("titulo") or ""), "texto": str(par.get("texto") or "")}
    return salida


def anuncios_para_movil(datos, login, ahora=None):
    """Los anuncios del operador que [login] aún no ha entendido, para las apps móviles (GET /api/anuncios del PC):
    [{id, nivel, textos, hasta}] con los textos en todos los idiomas, porque el móvil los enseña sin conexión y en el
    idioma que tenga puesto en ese momento; con `hasta` deja de enseñarlos él solo cuando acaban. Salen de lo último
    que guardó comprobar_licencia ([datos]); misma criba que anuncios_pendientes."""
    if not isinstance(datos, dict) or not isinstance(datos.get("anuncios"), list) or not (login or "").strip():
        return []
    ahora = ahora or datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0)
    mia = huella_usuario(login)
    salida = []
    for a in datos["anuncios"]:
        try:
            desde = datetime.strptime(a["desde"], _FMT_ANUNCIO)
            hasta = datetime.strptime(a["hasta"], _FMT_ANUNCIO)
            ident = int(a["id"])
        except (KeyError, ValueError, TypeError):
            continue
        if not (desde <= ahora < hasta) or mia in (a.get("vistos") if isinstance(a.get("vistos"), list) else []):
            continue
        textos = textos_anuncio_validos(a.get("textos"))
        if textos:
            salida.append({"id": ident, "nivel": "importante" if a.get("nivel") == "importante" else "info",
                           "textos": textos, "hasta": a["hasta"], "_desde": a["desde"]})
    salida.sort(key=lambda x: (x["_desde"], x["id"]))
    for x in salida:
        del x["_desde"]
    return salida


def marcar_anuncio_visto(anuncio_id, login, carpeta=None):
    """Le dice al servidor que [login] ha entendido el anuncio. Si falla (sin conexión, sesión...), da igual: no
    bloquea y el PC ya se acuerda de haberlo enseñado. Devuelve True si el servidor lo apuntó."""
    tk = token(carpeta)
    if not tk:
        return False
    _, error = _peticion("POST", f"/anuncios/{int(anuncio_id)}/visto", {"huella": huella_usuario(login)}, token_=tk)
    return error is None


# ---------------------------------------------------------------- licencia

def estado_efectivo(licencia, hoy=None):
    """Qué le toca hacer a este PC con la licencia que conoce:

    - "activa":     vigente.
    - "gracia":     ya pasó la fecha, pero dentro del margen de gracia (se sigue
                    sincronizando y se avisa).
    - "vencida":    pasado el margen. Sin sincronizar con la nube; MantPro sigue
                    funcionando en local y se puede exportar todo.
    - "suspendida": la empresa está suspendida (sin margen).
    - "desconocida": no hay licencia guardada."""
    if not isinstance(licencia, dict):
        return "desconocida"
    if licencia.get("estado") == "suspendida":
        return "suspendida"
    hasta = licencia.get("valida_hasta")
    if not hasta:
        return "vencida"
    hoy = hoy or date.today()
    try:
        limite = date.fromisoformat(hasta)
    except (TypeError, ValueError):
        return "desconocida"
    if hoy <= limite:
        return "activa"
    gracia = licencia.get("gracia_dias")
    gracia = gracia if isinstance(gracia, int) and gracia >= 0 else GRACIA_POR_DEFECTO
    return "gracia" if hoy <= limite + timedelta(days=gracia) else "vencida"


def suspendida(carpeta=None):
    """True si la sesión de este PC es de una cuenta suspendida: no se sincroniza hasta que se pague
    (lo detecta comprobar_licencia) o se cierre la sesión. MantPro sigue funcionando en local."""
    return estado_efectivo((sesion(carpeta) or {}).get("licencia")) == "suspendida"


UMBRAL_POCO_ESPACIO = 0.9   # a partir del 90 % usado se avisa de que queda poco


def espacio(datos):
    """Espacio de la nube según la última comprobación: {uso_mb, maximo_mb, fraccion,
    estado: "ok" | "poco" | "lleno"}, o None si no se sabe (sin sesión o servidor antiguo)."""
    if not isinstance(datos, dict):
        return None
    uso = (datos.get("espacio") or {}).get("uso_mb")
    maximo = ((datos.get("licencia") or {}).get("limites") or {}).get("almacenamiento_mb")
    if not isinstance(uso, (int, float)) or not isinstance(maximo, (int, float)) or maximo <= 0:
        return None
    fraccion = uso / maximo
    estado = "lleno" if fraccion >= 1 else "poco" if fraccion >= UMBRAL_POCO_ESPACIO else "ok"
    return {"uso_mb": float(uso), "maximo_mb": float(maximo), "fraccion": fraccion, "estado": estado}


def avisos(datos, hoy=None):
    """Qué hay que avisar al administrador de la cuenta en la nube (lista de códigos):
    "licencia_gracia", "licencia_vencida", "licencia_suspendida" (hay que pagar),
    "licencia_suspendida_manual" (la suspendió el operador: pagar no la levanta) y
    "espacio_poco", "espacio_lleno" (hay que comprar espacio). Vacía si todo va bien."""
    if not isinstance(datos, dict):
        return []
    lista = []
    estado = estado_efectivo(datos.get("licencia"), hoy)
    if estado in ("gracia", "vencida", "suspendida"):
        manual = estado == "suspendida" and datos["licencia"].get("motivo") == "manual"
        lista.append("licencia_" + estado + ("_manual" if manual else ""))
    esp = espacio(datos)
    if esp and esp["estado"] != "ok":
        lista.append("espacio_" + esp["estado"])
    return lista


def dias_restantes(licencia, hoy=None):
    """Días hasta el fin de la licencia (negativo si ya pasó), o None."""
    try:
        return (date.fromisoformat(licencia["valida_hasta"]) - (hoy or date.today())).days
    except (KeyError, TypeError, ValueError):
        return None
