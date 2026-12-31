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

"""Servidor de sincronización con las apps móviles (Flask en un hilo de Qt)."""

import html
import json
import os
import socket
import re
import secrets
import logging
import threading
import time
from datetime import datetime, timedelta
from flask import Flask, Response, request, jsonify, make_response, g
from werkzeug.datastructures import ImmutableMultiDict, MultiDict
try:
    from PyQt6.QtCore import pyqtSignal, QThread
except ImportError:      # servidor de MantPro Cloud: sin escritorio ni Qt, solo se usa `app`
    from ..nucleo.sin_qt import pyqtSignal, QThread

from .. import idiomas
from ..nucleo import operaciones_movil, frecuencias, ids_movil, identidad_datos
from ..nucleo import certificado, usuarios, almacen, almacenes, sedes, maquinas, seguridad, checklists, consumos, mano_obra, contadores, revisiones_almacen, proveedores, compras, firmas, documentos, ficha_stock, papelera
from ..nucleo.basedatos import get_db_connection, LectorBD, foto_tarea, foto_pendiente, ETIQ_TAREA, ETIQ_PENDIENTE
from ..nucleo.fotos import con_fotos_galeria, fotos_galeria
from ..nucleo import fotos as fotos_nucleo
from ..nucleo import avisos as avisos_nucleo
from ..nucleo import pendientes as pendientes_nucleo
from ..nucleo import subidas_temporales
from ..nucleo import nube
from ..nucleo import cifrado_ficheros
from ..nucleo import trabajos as trabajos_nucleo
from ..nucleo import contratas, criticidad, ordenes

PUERTO_POR_DEFECTO = 5000
# Cada cuánto, como mucho, pide el PC los anuncios a MantPro Cloud cuando un móvil sincroniza (GET /api/anuncios)
SEGUNDOS_REFRESCAR_ANUNCIOS = 30


def puerto_libre(puerto):
    """True si el servidor de sincronización podría escuchar en [puerto]
    (mismas opciones de socket que usa Werkzeug)."""
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        if os.name != "nt":
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        s.bind(("0.0.0.0", puerto))
        return True
    except OSError:
        return False
    finally:
        s.close()


def primer_puerto_libre(desde):
    for p in range(desde, min(desde + 200, 65536)):
        if puerto_libre(p): return p
    return desde


# Datos de compras (precio, proveedor habitual, objetivo y múltiplo de pedido): solo los ve un
# administrador. Al resto, la API se los quita de los artículos.
_CAMPOS_DE_COMPRAS = ("precio", "proveedor_id", "proveedor_nombre", "stock_objetivo", "multiplo_pedido")


def enviar_en_claro(carpeta, nombre, mimetype=None):
    """Respuesta Flask con el fichero [nombre] de [carpeta] EN CLARO, esté o no cifrado en disco (como
    send_from_directory: 404 si no existe o el nombre se sale de la carpeta). El streaming, Range, ETag, etc.
    los resuelve cifrado_ficheros.respuesta_http (compartido con la nube)."""
    from werkzeug.exceptions import NotFound
    from werkzeug.utils import safe_join
    ruta = safe_join(carpeta, nombre)
    if ruta is None:
        raise NotFound()
    return cifrado_ficheros.respuesta_http(ruta, mimetype=mimetype)


def _quitar_datos_de_compras(material):
    for campo in _CAMPOS_DE_COMPRAS:
        material.pop(campo, None)



# Lo único de la API que puede usar un operario (usuarios.es_operario): entrar y salir, su sesión, las sedes y
# especialidades (para el formulario), avisar de un pendiente y ver los que ha avisado él.
RUTAS_OPERARIO = frozenset(("/api/logout", "/api/yo", "/api/desconectar", "/api/tls", "/api/ping", "/api/sedes",
                            "/api/especialidades", "/api/pendientes", "/api/agregar_pendiente",
                            "/api/anuncios", "/api/anuncios/visto", "/api/novedades"))

# Lista blanca de un usuario solo de almacén (usuarios.es_solo_almacen): su sesión, las sedes (para elegir almacén)
# y el stock. Todo lo demás, 403. Se compara con la regla de la ruta (no con la dirección pedida); una ruta nueva
# queda cerrada para él hasta que se añada aquí. Las fotos (/api/foto) las filtra fotos.visible_para.
RUTAS_ALMACEN = frozenset(("/api/logout", "/api/yo", "/api/desconectar", "/api/tls", "/api/ping", "/api/sedes",
                           "/api/anuncios", "/api/anuncios/visto",
                           "/api/stock/almacenes", "/api/stock/estructura", "/api/stock/zonas", "/api/stock/materiales",
                           "/api/stock/bajo_minimo", "/api/stock/material", "/api/stock/material/<int:material_id>",
                           "/api/stock/material/<int:material_id>/movimiento", "/api/stock/revision"))

# Campos de la API con el id de un registro que comprueban los permisos (requiere_sede, *_es_suyo)
CAMPOS_ID_API = ("id", "material_id")
# Rutas de la API que se usan sin sesión (B-b: las demás no leen el cuerpo hasta comprobar la sesión)
RUTAS_SIN_SESION = frozenset(("/api/login", "/api/movil/adjudicado", "/api/tls", "/api/ping"))
_log = logging.getLogger(__name__)
_RE_ID_CANONICO = re.compile(r"-?[0-9]{1,18}")      # 18 cifras: cabe en el INTEGER de SQLite


MAX_RESTAURAR = 100                  # entradas de la papelera por petición
_RE_REF_PAPELERA = re.compile(r"id:[0-9]{1,18}|[0-9A-Za-z-]{8,64}")


def id_canonico(valor):
    """True si [valor] es un id que int() y SQLite leen igual: vacío/ausente, un int (no bool ni float) o texto con
    solo dígitos ASCII y, como mucho, un «-» delante. «17.0», «17e0», « 17», «+17» o dígitos no ASCII, no."""
    if valor is None or valor == "":
        return True
    if isinstance(valor, bool):
        return False
    if isinstance(valor, int):
        return True
    return isinstance(valor, str) and _RE_ID_CANONICO.fullmatch(valor) is not None


def _cuerpo_dict():
    """El cuerpo JSON de la petición si es un objeto; si no (lista, número, texto, sin JSON…), {}."""
    cuerpo = request.get_json(silent=True)
    return cuerpo if isinstance(cuerpo, dict) else {}


def _texto(datos, clave):
    """El campo [clave] de un cuerpo JSON o de un formulario si es texto; si es otra cosa (número, lista, objeto…) o
    falta, "" (así {"login": 1} o {"dispositivo": ["a"]} dan un 400 o se ignoran en vez de un error del servidor)."""
    valor = datos.get(clave)
    return valor if isinstance(valor, str) else ""


def _error_interno(clave="message"):
    """500 sin detalles (el texto de la excepción puede llevar rutas o SQL): se registra aquí, dentro del `except`.
    [clave]: «message» (con «status») o «error», según el formato que ya devolvía la ruta."""
    _log.exception("Fallo en %s %s", request.method, request.path)
    if clave == "error":
        return jsonify({"error": "error_interno"}), 500
    # Las apps enseñan «message» tal cual: va traducido al idioma de la petición
    return jsonify({"status": "error", "message": idiomas.t("api_error_interno")}), 500


_RE_REF_SUELTA = re.compile(r"[ \n]?\[REF:.*?\]")       # una [REF:...] con el espacio o salto que la precede
_IDIOMA_EN_AGENTE = re.compile(r"\bidioma/([a-z]{2,3})\b")


def idioma_de_peticion(cabeceras):
    """Código de idioma que pide el móvil (cabecera X-MantPro-Idioma o «idioma/xx» en el
    User-Agent), si es uno de los de la app; si no, None."""
    codigo = (cabeceras.get("X-MantPro-Idioma") or "").strip().lower()
    if not codigo:
        m = _IDIOMA_EN_AGENTE.search(cabeceras.get("User-Agent") or "")
        codigo = m.group(1) if m else ""
    return codigo if codigo in idiomas.TRADUCCIONES else None

# Icono de MantPro (el mismo favicon de 32 px de la web) incrustado en las páginas que sirve el PC al móvil,
# para no depender de que el empaquetado lleve un fichero más
_FAVICON = ('<link rel="icon" type="image/png" sizes="32x32" href="data:image/png;base64,'
            "iVBORw0KGgoAAAANSUhEUgAAACAAAAAgCAYAAABzenr0AAAK5UlEQVR4nK2XaXhVxRnH35mz3j03ewghCRCIIYjsCBWSKlJR1KJB"
            "Le7WIlgVsWql0psIFrVqkQo+slihouWmFlyiSNCbsARMggRICCQhJCRwc7PcLfeee9aZfsBUkUU+9P8858uZc+b/m/edeWcG4NJC"
            "Lkqxx+Nh3W7K/LRx26FTcSc6e2841dVzu6epY/BP291uN+PxeFhKKQZK0SVNLgNwnjZs32vLGZIwOineMtYpsMPtAmdRVDVEAFEz"
            "xyRIOtGDCu2M6Xp1vxSumZqf7//x/5RShBCiVwzgoZT1lX87wcyjSXYzn+swcxaB50MdYdXr8UF/qQ/b2sCUJ1oEa5oZ1c+xy30L"
            "swRZ1tQRhmEMNXQSZRl8lGGZPR1Nx2pnz56t/GwEBih3VFZnRGLK+xYTc1JS9LaqDqX3X0fC5jMRlMMnxo1TLdZ8a1qyNcEqQNgw"
            "wJyWDoH2k8ukh4evONDYMr67q6M9NTEtGzN4olkQp5gEfohB1N8Pz8hocBUDKilBZMCT/TFAcTEgAKDhqJKJqNZy0wv7ayE55R4A"
            "YzRYbYk33DEFRlw9GMo+P0TjeVn99bRU6qnrY/bvr25umtC+NlGSDoSkmBDr6pg4aXRuTd2xY6G8YUPWtnWe/RvP8DmAUH0xpbik"
            "5AfP8wAAigEAQDOIauUgii3sfMFhnpGdm0i9zWcNxFI9yAM786YxjMhjXnaAwbMsI2+tWJDx3MLHgTNN9vb2Ti4sLNQ7/P4xSkzZ"
            "6qZ0FNPVZWAEBACg9CcpwOdHoJgCACi6GuM4lieBQHvKkDgSf91E4+rfzEKyySzUbPqK2bWprO3r7Xu9dXU9jJ2TN+68t/dkZ0jL"
            "1AkxFFW/qpf22is9VTNrDx4eXgSIxORoS7i/vwcAoOh7j4sCDCgmG0EWIw5ERvIdOY67WzqNs34F1727uaV5/UeFbS+XjGpcPHfE"
            "/i3lU1/JoRFHwUNK2a7KcFiSGcwwG1uPdjWmpSX/NdIfLkcIqID1gEkLnfp+lOcBnJeCgWVyOKz2jRxkZeMTzT0RSaJSUGL8VQej"
            "UumSXwCA79yE9VoiEXFlb1ha19QX1trbOx7+xwdb9XFjRrO6rg2KKbxn4rVFi10eytrYA3NB7DtwscGyP33hohSXICTdXbFHvf7W"
            "aWiX34YCMmHB2/mdr8f30hl//yeKXzrYLzn2hKRIfXZ6+oc79xz46KwjztHc0gynW5u+zBt51fL5k96fIPLBz7KdSVvU8NzehKOr"
            "vT8e5CVTUFBRgQEABEH0jUsRxP5orI1QBnSVkEg0xsU7E8vSs9PrIlLMlpHyeFGH11uoasbdFpGHsWOuefet11be/NhvH9gvRo88"
            "xJ45lIO6IoU4dkJG846plLovqKgXAPT09FAAAJnhvxsXh+L0T+tG8KB8qWXkjh2WNflNQwmtUChO7Tjtm0upG8KR2OqEeAekJqVv"
            "WTB9/qv6ifj6/n0J61lvOKBVQb/K5op8d0U9AABUrLmg8F0AMG/ePAIAgKP+byyikPnUsilD1WDIBnEpApqztHzYnL/sPlFXO3Py"
            "+Lz9DS1tTwHm8jHiqu68Zda9kSY8gQ0F8kzeQIJapbFBmFojop74/vJDZQAIoKDS+FkAAKAej4ctLCyMcAzsm5IIT8cCSiYb8flw"
            "SgaLR12385Y1x593uWsmnWpvX1pzqLFjSGDpW+qnWhn48CTYi0HfTSxteNwH9ilX55GavbvS3kDd1EVZhOCCveCiy7CgoMCglCJv"
            "RFmTF8dfc102fjoJBSZajchzyJwAiOOP5Iu++1rbvQnHw5Y7Uus+nst5yWz2mJQu7yfBXsg+lLX0xrug6iv7oVUBF6UEFQOQi3ld"
            "UgNbsKfmyBMHDh75AgAgdZH7RXzXxoOr12+Z5HpzHV3yp5I/AgAEFnC7tQdB77zN8oz33dHv6H1zGunabHpqBjwIgIAWwQWT74rk"
            "8XhYAIBdVd99vHNf7WoAAJfbY33kD8tPPLjY5T73FQONNwkl3iWmzbGq1M/osSSJrnDQ5mth7ZWYX/Y8QClFpaWluKGhAU29YXal"
            "xWIuW7D4z+V5eSM3PHTr9Ekff/xhxtLET2el2KTbTQnkemwn6PQuHrrq4KPJ3ynz6TyEoRQIggtzf0UAAxAAAOvWrWOH5I79j6pr"
            "WtmX3zzbdPzY8jis3vMG/RoGi0FQklDtns7E1FgPLbuzqmehCyFUDEAvZ35FAAMQAxVsx+7qP1tM4qwTLa3b/73mzcxn5Nr0QGZO"
            "eyvnHJqkdn/+yLZj6yg91+/PmQMAIJfLhSsKinFlARiAEAVKkQuAAQBSgn44OHwfCYQQIuUV1WNTM1KforqKt27/TJB7zgQz5ZNr"
            "n3x72+F6dxEvD22l48cPJQiVErgCiEvKRSkuopQp+n5FuCll6uvr+YH2HRV7C19//a2pl+uDuosYSl343AOIemaw1AOs213EAACg"
            "hw+HRnKJ4nRTKPT5qq1Jvlfv7rVEk+13k6B6YMUw29Gfg/R627LT0rJOAQBE2p+/n8d+JzYUTtL5k/Zh6z+BH0XxAjgKiG3uDMzk"
            "nZl/N4WYt6EEPdEwN1xsj+eXaB3hZ584HLLwNvbqOESaXsyyVe5ubp9pYSDmsJhGYkM7EesPcKJJ/Pps1+lXgt11n5rCKzdRhjlJ"
            "DGi1isGZobrpL8lH79jH8XKMkRWtWZvWcpV5+72socb7lcFlCO36Fg3deHSxJsa9bLfgzqFOstCv8hs4uyVZiIWWDo8X0jVOnCDw"
            "/CROiqycZdEftYsCZ9alEINwFo2FNibEWRcRQ2tSQsc3ZLXNcSk696j5lqhb/wQaFDZe5uLwcOBUpMXEUgap+RjHRhoSOcNyQm4I"
            "RkxDzpf3rdAJvdFktzcgs+MBk9r3tGF2LBF4splF2MabBdGZ6Cy0aJHamSnslKCkLp/c+kUZn3/9GUYOz3YI+LNTwVGZd05D3epm"
            "IUb61SgAI1PVEOQ4fpmNU14LRmCWV4BTo6zglSnkmOZBi/Ie+BUqvsbGWjud1CB2R+agdwIdPWOmWE5v2qlkrTJbmBlYtF5nZ9Xl"
            "wbOhZBNWTOaAkAGUsDem56a0ByXOpkZ5yoJopbWvH9q2rJRtXCkGVNMKkSMVPtV5EmEj3iETW6/fIkXysRQ+EgJFRS92LEHtkUbD"
            "KfFaNSsqyg5KSEtnyYzq4fP/WfDJlofCtse2vRwKMztEk/RLXRRSkEBWyVSrC9Pwwb6ovLcp7O0K2Qa/WkMCnmsF6yKnI25qP7HI"
            "Zzv1lwJRfWP+JugCkKHrEaBeE7w6SA96R94H4ZOLoIjV2IW6ZmRFMdyf+57xDUIAQCig24o3pAl2OxqZkWB94eacSGO3YRvvZHQQ"
            "RQQCYiSJs5jNJlmSZGtEBiY53h7yh8P2eLs9AgAkqgIX5kExfH0OLXSGlw2kRahNPjM0K8BUVogBXwv6oDuvr7xrahSGgA5Pgvq7"
            "BQtYlFfk4k1Ok2lwWgq64ZrsDLtF0CkjYgvHMIKIBExYAggbVjMoPINNdjMnc4ThIqpKrTxChBAWsayfAXCisA8bglkzDCam67qo"
            "aRrQSDcrMyIJhSTJkP1WPRKLVFfv6QNiECE5p/+8UlxedfBXLMMAL3IawzAUERrGLOPEBDE6gZDIQ7LI8X5CDLOiG8Bg0kUNlMwh"
            "rtlAymDDMGw8zxPdMPyUkDjDMBBCSKca8iEEVozBxvNMd25u7pGL1YUrvin/H/Q/r/8C/U11B1cOFTEAAAAASUVORK5CYII="
            '">')


class _LimiteTablet(seguridad.LimiteIntentos):
    """Los fallos de todos los operarios de una tablet: un acierto NO borra los anteriores (con un PIN conocido se
    pondría la cuenta a cero), solo devuelve la reserva de ese intento."""

    def devolver(self, clave, bloqueaba):
        """Deshace un `reservar` cuya contraseña era buena; [bloqueaba]: el segundo valor que devolvió."""
        with self._cerrojo:
            if bloqueaba:
                self._hasta.pop(clave, None)
                self._fallos[clave] = [time.monotonic()] * (self.maximo - 1)
            elif self._fallos.get(clave):
                self._fallos[clave].pop()


# Intentos de la tablet de MantPro Operarios, con contadores PROPIOS (no los del login: detrás de la misma IP está
# toda la fábrica). Claves con la huella del token de la tablet: por operario, por tablet (todos sus operarios) y
# para cerrarla. 15 minutos de ventana y de bloqueo.
QUIOSCO_USUARIO = seguridad.LimiteIntentos(maximo=5)
QUIOSCO_TABLET = _LimiteTablet(maximo=20)
QUIOSCO_CERRAR = seguridad.LimiteIntentos(maximo=5)


class ServidorSincronizacion(QThread):
    registro_recibido = pyqtSignal(str, str, str, str, str)
    pendiente_actualizado = pyqtSignal()
    stock_actualizado = pyqtSignal()
    # Un móvil empieza (True) o termina (False) de enviar algo que afecta a
    # estas pestañas: "historial", "pendientes", "avisos", "stock". La ventana
    # lo marca subrayando el título de la pestaña con una barra de progreso.
    actividad_movil = pyqtSignal(list, bool)
    # Llega una foto por la página de subida del quiosco (ventana de avisos): (token, nombre del fichero)
    foto_subida_temporal = pyqtSignal(str, str)

    error_arranque = pyqtSignal(str)

    @staticmethod
    def _descartar_fotos(ids, conn=None):
        """La edición no se ha llegado a guardar: fuera las entradas de la papelera que apuntó (ver `apuntar_fotos`).
        Antes se suelta [conn], que puede tener la base cogida."""
        if not ids:
            return
        try:
            if conn is not None:
                try:
                    conn.close()          # cerrar deshace lo que no se ha guardado
                except Exception as e:      # noqa: BLE001
                    print(f"Error cerrando la base tras una edición fallida: {e}")
            for pid in ids:
                papelera.descartar(pid)
        except Exception as e:      # noqa: BLE001  (se responde con el error original)
            print(f"Error descartando fotos de la papelera: {e}")

    def __init__(self, carpeta_destino, db_path, puerto=None, carpeta_documentos=None):
        super().__init__()
        self.carpeta_destino = carpeta_destino
        # Manuales y planos de las máquinas: carpeta propia, hermana de la de fotos (el móvil solo los lee)
        self.almacen_documentos = documentos.AlmacenLocal(carpeta_documentos or documentos.carpeta_hermana(carpeta_destino))
        documentos.configurar_almacen(self.almacen_documentos)
        papelera.fijar_carpeta_fotos(carpeta_destino)
        self.db_path = db_path
        # Anuncios del operador de MantPro Cloud para las apps móviles (GET /api/anuncios). En el PC salen de lo último
        # que trajo la comprobación de la licencia; el trabajador de la nube (MantPro-Cloud/servidor/movil_trabajador.py)
        # los cambia por los de su control.db. anuncio_visto_movil(id, login) devuelve "ok", "no_encontrado" o
        # "sin_conexion" (el móvil lo deja en su cola y lo reintenta).
        self._anuncios_refrescados = None           # cuándo se pidieron por última vez a la nube (time.monotonic)
        self._cerrojo_anuncios = threading.Lock()
        self.anuncios_movil = self._anuncios_pc
        self.anuncio_visto_movil = self._anuncio_visto_pc
        self.app = Flask(__name__)
        # Tamaño máximo de cada envío (un trabajo con su colección de fotos);
        # lo que pase de ahí se rechaza antes de leerlo entero.
        self.app.config['MAX_CONTENT_LENGTH'] = seguridad.TAMANO_MAXIMO_PETICION
        # Mientras se sustituyen los datos («Importar todo») no se atiende a los móviles: ver pausar()
        self.en_pausa = False
        self.prefijos_sin_pausa = ()           # rutas que no son de los móviles (MantPro Web, que se para por su lado)
        self._peticiones = threading.Condition()
        self._en_curso = 0

        # Idioma del móvil (cabecera X-MantPro-Idioma o «MantPro idioma/eu» en el User-Agent):
        # sus mensajes salen en él, solo en el hilo de esta petición (el PC sigue en el suyo).
        # Sin él (apps antiguas), el idioma del PC.
        @self.app.before_request
        def _idioma_del_movil():
            codigo = idioma_de_peticion(request.headers)
            if codigo:
                idiomas.fijar_idioma_peticion(codigo)

        # En pausa, 503 a todo salvo el saludo: las apps lo dejan en su cola y lo reintentan. /api/ping sigue
        # contestando para que den el PC por vivo y no salten a la nube.
        @self.app.before_request
        def _en_mantenimiento():
            if request.path in ("/api/ping", "/api/tls") or request.path.startswith(self.prefijos_sin_pausa):
                return None
            with self._peticiones:
                if self.en_pausa:
                    return jsonify({"status": "error", "error": "ocupado", "message": idiomas.t("api_ocupado")}), 503
                self._en_curso += 1
                g.peticion_contada = True
            return None

        @self.app.before_request
        def _limitar_tamano():
            # Antes de leer el envío: así no lo captura el «except» de cada
            # ruta y el móvil recibe un 413 claro en vez de un error genérico.
            if (request.content_length or 0) > seguridad.TAMANO_MAXIMO_PETICION:
                return jsonify({"status": "error", "error": "demasiado_grande",
                                "message": idiomas.t("api_envio_grande")}), 413

        # Qué pestañas del PC toca cada envío del móvil (para el aviso visual)
        def _pestanas_de(ruta, metodo):
            if metodo not in ("POST", "PUT", "DELETE"):
                return []
            if ruta.startswith("/api/stock/"):
                return ["stock"]
            return {
                "/api/upload": ["historial"],
                "/api/editar_historial": ["historial"],
                "/api/restaurar_foto": ["historial"],
                "/api/revertir_pendiente": ["historial", "pendientes"],
                "/api/completar_pendiente": ["pendientes", "historial"],
                "/api/agregar_pendiente": ["pendientes"],
                "/api/editar_pendiente": ["pendientes"],
                "/api/eliminar_pendiente": ["pendientes"],
                "/api/estado_pendiente": ["pendientes"],
                "/api/completar_aviso": ["avisos", "historial"],
                "/api/descompletar_aviso": ["avisos", "historial"],
            }.get(ruta, [])

        # Se avisa en cuanto llega la cabecera del envío (antes de leer las
        # fotos), así la barra se ve también mientras se suben.
        @self.app.before_request
        def _avisar_inicio():
            pestanas = _pestanas_de(request.path, request.method)
            if pestanas:
                g.pestanas_actividad = pestanas
                self.actividad_movil.emit(pestanas, True)

        @self.app.teardown_request
        def _olvidar_actor(_exc=None):
            if g and g.pop("peticion_contada", False):
                with self._peticiones:
                    self._en_curso -= 1
                    self._peticiones.notify_all()
            usuarios.limpiar_actor_peticion()
            idiomas.limpiar_idioma_peticion()
            pestanas = g.pop("pestanas_actividad", None) if g else None
            if pestanas:
                self.actividad_movil.emit(pestanas, False)

        # Conexión sin cifrar desactivada (Herramientas → Sesiones de
        # dispositivos): por HTTP solo se responde a /api/tls, para que un
        # móvil con la app ya actualizada pero vinculado con el QR antiguo
        # pueda pasar a HTTPS. Si el HTTPS no ha podido arrancar, HTTP sigue
        # funcionando igual, para no dejar a nadie sin sincronizar.
        @self.app.before_request
        def _solo_https():
            if request.is_secure or not self.huella or not usuarios.http_desactivado():
                return None
            if request.path == '/api/tls':
                return None
            # Página de subida de fotos de la ventana de avisos (quiosco): el navegador del móvil no confía en
            # el certificado autofirmado del PC; la página solo vale con un token temporal de un solo aviso y
            # no da acceso a datos.
            if request.path.startswith('/subir/'):
                return None
            return jsonify({"status": "error", "error": "https_obligatorio",
                            "message": idiomas.t("api_solo_https")}), 426

        # B-b: la sesión se comprueba ANTES de leer el cuerpo. Los ganchos de abajo leen el formulario o el JSON (hasta
        # TAMANO_MAXIMO_PETICION) y, sin esto, cualquiera de la red local hacía al PC leer y guardar en disco un envío
        # enorme sin sesión, que la ruta rechazaba después con 401. Solo las rutas sin sesión pasan sin ella.
        @self.app.before_request
        def _sesion_antes_del_cuerpo():
            if not request.path.startswith("/api/") or request.path in RUTAS_SIN_SESION:
                return None
            con_cuerpo = (request.content_length or 0) > 0 \
                or "chunked" in request.headers.get("Transfer-Encoding", "").lower()
            if con_cuerpo and _usuario_peticion(contacto=False) is None:
                return jsonify({"status": "error", "error": "token_invalido",
                                "message": idiomas.t("api_sesion_no_valida")}), 401
            return None

        # Ids con forma de entero canónico o nada. Las comprobaciones de permisos hacen int(id) y, si falla, dejan
        # pasar; pero SQLite compara «17.0» o «17e0» con una columna INTEGER como 17, así que la ruta encontraba
        # el registro igual: un técnico tocaba trabajos ajenos o de otra sede. Mejor cortarlo aquí, para todas.
        @self.app.before_request
        def _ids_canonicos():
            if not request.path.startswith("/api/"):
                return None
            cuerpo = request.get_json(silent=True) if request.is_json else None
            for campo in CAMPOS_ID_API:
                valores = request.args.getlist(campo) + request.form.getlist(campo)
                if isinstance(cuerpo, dict) and campo in cuerpo:
                    valores.append(cuerpo[campo])
                if not all(id_canonico(v) for v in valores):
                    return jsonify({"status": "error", "error": "id_no_valido",
                                    "message": idiomas.t("api_registro_no_encontrado")}), 400
            return None

        # Ids del móvil con su uuid (ver nucleo/ids_movil.py): se cambian por los de esta base
        # ANTES de la ruta y de sus comprobaciones de permisos, que leen request.form. Así un
        # cambio apuntado con las listas del PC y enviado a la nube (o al revés) va al registro
        # correcto, no al que tenga aquí el mismo número.
        @self.app.before_request
        def _traducir_ids_movil():
            if request.method not in ("POST", "DELETE") or not request.path.startswith("/api/"):
                return None
            regla = request.url_rule.rule if request.url_rule else request.path
            campos = request.form.to_dict() if request.method == "POST" else {}
            uuid_ruta = (campos.get("uuid") or request.args.get("uuid")) if regla in ids_movil.EN_RUTA else None
            cuerpo = request.get_json(silent=True) if regla in ids_movil.JSON_RUTAS else None
            hay_json = isinstance(cuerpo, dict) and ("almacen_id_uuid" in cuerpo or "material_id_uuid" in json.dumps(cuerpo.get("lineas") or []))
            if not (uuid_ruta or hay_json or ids_movil.necesita(regla, campos)):
                return None
            con_mant, con_alma = self._conn(), almacen._conn()
            cons = {"mant": con_mant, "alma": con_alma}
            try:
                if uuid_ruta and request.view_args is not None:
                    ids_movil.traducir_en_ruta(regla, request.view_args, uuid_ruta, cons)
                if hay_json:
                    nuevo = ids_movil.traducir_json(cuerpo, cons)
                    request._cached_json = (nuevo, nuevo)        # lo que leerá request.get_json()
                if campos and ids_movil.necesita(regla, campos):
                    nuevos = ids_movil.traducir(regla, campos, cons)
                    form = MultiDict(request.form)
                    for clave, valor in nuevos.items():
                        if campos.get(clave) != valor:
                            form.setlist(clave, [valor])
                    request.form = ImmutableMultiDict(form)
            finally:
                con_mant.close(); con_alma.close()
            return None

        # Y a la vuelta: las listas que guarda el móvil llevan el uuid de cada elemento («uuid»)
        # y de lo que referencian («maquina_id_uuid», «material_id_uuid»…), para mandarlos con
        # sus cambios. Solo con MantPro Cloud (sin ella las tablas no tienen uuid y no se toca nada).
        @self.app.after_request
        def _anadir_uuids_movil(respuesta):
            regla = request.url_rule.rule if request.url_rule else request.path
            if request.method != "GET" or regla not in ids_movil.LISTAS or respuesta.status_code != 200 \
                    or not respuesta.is_json:
                return respuesta
            try:
                datos = respuesta.get_json()
                con_mant, con_alma = self._conn(), almacen._conn()
                try:
                    if ids_movil.anadir_uuids(regla, datos, {"mant": con_mant, "alma": con_alma}):
                        respuesta.set_data(json.dumps(datos))
                finally:
                    con_mant.close(); con_alma.close()
            except Exception as e:                 # nunca romper la lista por esto
                print(f"uuids del móvil: {e}")
            return respuesta
        # De qué datos son los cambios sin enviar de los móviles (nucleo/identidad_datos.py): en todas las
        # respuestas de la API. En pausa (503) no se toca la base, que se está sustituyendo.
        @self.app.after_request
        def _anadir_identidad(respuesta):
            # Solo a quien ha entrado (token válido o login correcto): ni ping, ni 401, ni login fallido
            if g.get("mantpro_identificado") and respuesta.status_code != 503:
                identidad = identidad_datos.vigente(self.db_path)
                if identidad:
                    respuesta.headers[identidad_datos.CABECERA] = identidad
            return respuesta

        self.server_port = puerto or PUERTO_POR_DEFECTO
        self.puerto_https = self.server_port + 1
        self.huella = None   # huella del certificado, cuando HTTPS está en marcha
        usuarios.configurar_db(db_path)
        identidad_datos.obtener(db_path)         # se crea si falta (PC y trabajador de la nube)
        try:
            operaciones_movil.purgar(db_path)    # las operaciones del móvil ya hechas se olvidan a los 45 días
        except Exception:
            pass

        # Reutilizamos get_db_connection (timeout=20 + modo WAL) para que
        # este hilo (servidor Flask para las apps móviles) no lance
        # "database is locked" al chocar con la GUI, igual que ya se hacía
        # en un par de rutas de esta misma clase.
        self._conn = lambda: get_db_connection(self.db_path)
        # Para el registro de cambios: estado antes y después de cada cambio
        self._lector = LectorBD(self.db_path)
        # Alta de pendientes desde el móvil: comprobar «¿ya lo tengo?» y crearlo va bajo este candado, para que
        # dos envíos simultáneos del mismo pendiente (p. ej. la cola vaciada por dos sitios a la vez, o un
        # reintento por la otra ruta tras perderse la respuesta) no creen dos.
        self._cerrojo_alta_pendiente = threading.Lock()

        def _raw_desc_para_bd(raw_desc, ruta_local):
            # La columna `raw_desc` solo se escribe (nada la lee): con foto guardaba la RUTA ABSOLUTA del fichero
            # en el equipo que la recibió, y esa ruta viaja a otros PCs por MantPro Cloud. Se guarda solo el nombre.
            return os.path.basename(ruta_local) if ruta_local else raw_desc

        # --- AUTENTICACIÓN POR TOKEN ---------------------------------------
        def _token_peticion():
            cabecera = request.headers.get('Authorization', '')
            if cabecera.startswith('Bearer '):
                return cabecera[7:].strip()
            return request.headers.get('X-MantPro-Token', '')

        def _usuario_peticion(contacto=True):
            """Devuelve el usuario del token, o None si no es válido. De paso
            anota el contacto, para ver en "Sesiones de dispositivos" qué
            móviles están en línea (salvo con contacto=False: ni anota el
            contacto ni renueva la caducidad de la sesión)."""
            token = _token_peticion()
            u = usuarios.usuario_por_token(token)
            if u is not None and contacto:
                usuarios.registrar_contacto(token, cifrada=request.is_secure)
            return u

        def requiere_token(func):
            return _proteger(func, True)

        def requiere_token_sin_contacto(func):
            """Igual que requiere_token, pero la petición no cuenta como contacto del móvil: la usa la consulta
            periódica en segundo plano de los avisos (un móvil olvidado en un cajón no debe verse «en línea» ni
            mantener viva su sesión). El token se valida igual (401 si caducó o no vale)."""
            return _proteger(func, False)

        def _proteger(func, contacto):
            from functools import wraps

            @wraps(func)
            def envoltorio(*args, **kwargs):
                u = _usuario_peticion(contacto)
                if u is None:
                    return jsonify({
                        "status": "error",
                        "error": "token_invalido",
                        "message": idiomas.t("api_sesion_no_valida")
                    }), 401
                g.mantpro_identificado = True
                # Cambios hechos con otros datos (se ha importado otra empresa o una copia distinta): no se
                # aplica nada y el móvil pregunta. Antes de los permisos: ese número de usuario puede ser ya otra
                # persona, y un 403 haría que la app tirase el cambio. Sin cabecera (apps antiguas), como siempre.
                enviada = request.headers.get(identidad_datos.CABECERA, "")
                if enviada and request.method in ("POST", "PUT", "DELETE"):
                    actual = identidad_datos.vigente(self.db_path)
                    if actual and enviada != actual:
                        return jsonify({"status": "error", "error": "datos_distintos",
                                        "message": idiomas.t("api_datos_distintos")}), 409
                g.usuario_mantpro = u
                # M6: una sesión de MantPro Web obligada a cambiar la contraseña (entró con una de menos de 8) no se
                # puede usar contra esta API para no cambiarla nunca (las de los móviles nunca llevan esa marca)
                if usuarios.politica_nube_activa() and usuarios.sesion_exige_cambio_clave(_token_peticion()):
                    return jsonify({"status": "error", "error": "clave_corta_nube",
                                    "message": idiomas.t("api_clave_corta_nube")}), 403
                # Un operario solo avisa de pendientes y ve los suyos: lo demás de la API no es para él
                if usuarios.es_operario(u) and request.path not in RUTAS_OPERARIO:
                    return jsonify({"status": "error", "error": "sin_permiso",
                                    "message": idiomas.t("api_solo_avisar")}), 403
                # Un usuario solo de almacén solo añade, consulta y quita artículos
                if usuarios.es_solo_almacen(u) and (request.url_rule is None or request.url_rule.rule not in RUTAS_ALMACEN):
                    return jsonify({"status": "error", "error": "sin_permiso",
                                    "message": idiomas.t("api_sin_permiso_trabajos")}), 403
                # Para el registro de cambios: lo que se haga en esta petición
                # lo ha hecho este usuario desde este móvil.
                usuarios.fijar_actor_peticion(u, usuarios.dispositivo_de_token(_token_peticion()))
                return _una_sola_vez(u, func, args, kwargs)
            return envoltorio

        def _una_sola_vez(u, func, args, kwargs):
            """Una operación que el móvil manda con su identificador (cabecera X-MantPro-Op, ver
            nucleo/operaciones_movil.py) se aplica una sola vez: si vuelve a llegar (se perdió la
            respuesta, o la cola se vació por dos sitios) se devuelve la respuesta que ya se dio.
            Sin la cabecera (apps antiguas, lecturas) todo sigue como siempre."""
            op = request.headers.get(operaciones_movil.CABECERA, "")
            if request.method not in ("POST", "PUT", "DELETE") or not operaciones_movil.op_valida(op):
                return func(*args, **kwargs)
            estado, guardada = operaciones_movil.reclamar(self.db_path, u["id"], op, request.path)
            if estado == operaciones_movil.HECHA:
                codigo, cuerpo, tipo = guardada
                resp = Response(cuerpo, status=codigo, content_type=tipo)
                resp.headers["X-MantPro-Op-Repetida"] = "1"
                return resp
            if estado == operaciones_movil.EN_CURSO:
                # La primera aún se está aplicando: el móvil la deja en su cola y la reintenta luego
                return jsonify({"status": "error", "error": "en_curso",
                                "message": idiomas.t("api_op_en_curso")}), 409
            try:
                resp = make_response(func(*args, **kwargs))
            except BaseException:
                operaciones_movil.soltar(self.db_path, u["id"], op)
                raise
            # Un pendiente que aún no ha llegado tampoco se memoriza: el reintento, con la misma operación, debe aplicarse
            sin_llegar = resp.status_code == 404 and resp.is_json \
                and (resp.get_json() or {}).get("error") == "pendiente_no_llegado"
            if resp.status_code >= 500 or resp.is_streamed or sin_llegar:
                operaciones_movil.soltar(self.db_path, u["id"], op)     # no se aplicó: el reintento debe aplicarla
            else:
                operaciones_movil.terminar(self.db_path, u["id"], op, resp.status_code, resp.get_data(), resp.content_type)
            return resp

        self._usuario_peticion = _usuario_peticion

        # --- API DE TRABAJOS (app MantPro) ----------------------------------
        # Lectura: cualquier usuario autenticado. Alta/edición/completar/borrar
        # trabajos y avisos: solo admin o rol "técnico" (usuarios.puede_hacer_trabajos).
        def requiere_avisar(func):
            """Dar de alta pendientes: administradores, técnicos y operarios."""
            from functools import wraps

            @wraps(func)
            def envoltorio(*args, **kwargs):
                if not usuarios.puede_avisar_pendientes(g.usuario_mantpro):
                    return jsonify({
                        "status": "error", "error": "sin_permiso",
                        "message": idiomas.t("api_sin_permiso_trabajos")
                    }), 403
                return func(*args, **kwargs)
            return envoltorio

        def _autor_generico():
            """El móvil que cambió de usuario con cambios sin enviar los manda con autor_generico=1: el trabajo creado
            queda sin autor («usuario anterior del móvil»). Los permisos se comprueban igual con el usuario del token."""
            return (request.form.get('autor_generico') or "").strip().lower() in ("1", "true")

        def _auditar_autor_generico(titulo, tarea_id):
            """Apunta en el registro de cambios que el trabajo se envió con autor genérico (el actor es el usuario real
            del token)."""
            usuarios.auditar("trabajos", "crear", (titulo or "").split("\n")[0], detalle="Enviado con autor genérico",
                             objeto_id=tarea_id)

        def requiere_tecnico(func):
            from functools import wraps

            @wraps(func)
            def envoltorio(*args, **kwargs):
                if not usuarios.puede_hacer_trabajos(g.usuario_mantpro):
                    return jsonify({
                        "status": "error", "error": "sin_permiso",
                        "message": idiomas.t("api_sin_permiso_trabajos")
                    }), 403
                return func(*args, **kwargs)
            return envoltorio

        # --- SEDES (nucleo/sedes.py) ------------------------------------------
        # Cada técnico solo recibe y toca lo de sus sedes (sin ninguna marcada, o
        # administrador: todas). 403 = «sin permiso»: el móvil lo quita de su cola.
        def _filtro_sede():
            """Sedes con las que filtrar esta petición: las del técnico (None = todas) o, con
            ?sede=<id> de una de ellas, solo esa."""
            permitidas = sedes.permitidas(g.usuario_mantpro)
            try:
                pedida = int(request.args.get('sede') or 0) or None
            except (TypeError, ValueError):
                pedida = None
            if pedida is not None and (permitidas is None or pedida in permitidas):
                return [pedida]
            return permitidas

        def _sede_no_permitida():
            return jsonify({"status": "error", "error": "sede_no_permitida",
                            "message": idiomas.t("api_sede_no_visible")}), 403

        def _almacenes_permitidos():
            return {a["id"] for a in almacenes.listar(sedes.permitidas(g.usuario_mantpro))}

        def _existe_pendiente(id_p):
            conn = self._conn()
            try:
                return conn.execute("SELECT 1 FROM pendientes WHERE id=?", (id_p,)).fetchone() is not None
            finally:
                conn.close()

        def requiere_sede(tabla, campo="id"):
            """El registro [tabla].[campo] (de la URL o del formulario) tiene que ser de una sede
            del técnico. Para «materiales», de un almacén que ve."""
            from functools import wraps

            def decorador(func):
                @wraps(func)
                def envoltorio(*args, **kwargs):
                    permitidas = sedes.permitidas(g.usuario_mantpro)
                    if permitidas is not None:
                        valor = kwargs.get(campo) or request.form.get(campo) or \
                            _cuerpo_dict().get(campo)
                        if not id_canonico(valor):              # «17.0»: no saltarse la comprobación
                            return _sede_no_permitida()
                        registro_id = int(valor) if valor else None
                        if registro_id is not None and tabla == "pendientes" and not _existe_pendiente(registro_id):
                            registro_id = None      # completado o borrado: la ruta lo dice (404), no «otra sede»
                        if registro_id is not None:
                            if tabla == "materiales":
                                m = almacen.obtener_material(registro_id)
                                if m and almacenes.efectivo(m["almacen_id"]) not in _almacenes_permitidos():
                                    return _sede_no_permitida()
                            elif not sedes.de_la_sede(sedes.sede_de(tabla, registro_id), permitidas):
                                return _sede_no_permitida()
                    return func(*args, **kwargs)
                return envoltorio
            return decorador

        def _like_ref(ref):
            """El patrón LIKE de la marca [REF:ref] con \\, % y _ escapados (usar con ESCAPE '\\')."""
            seguro = ref.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            return f"%[REF:{seguro}]%"

        def _sin_marcas(texto, usuario=None):
            """[texto] que escribe el usuario sin las marcas de foto que no puede poner (las de fotos de sedes que no
            ve); la referencia [REF:...] del móvil se conserva. None se queda como None."""
            if texto is None:
                return None
            return fotos_nucleo.limpiar_marcas(self._lector, usuario or g.usuario_mantpro, texto, conservar_ref=True)

        def _segura(texto, extra=(), refs=()):
            """Guarda final de lo que se va a escribir en pendientes.detalles o tareas.descripcion (ver
            fotos.guardar_descripcion_segura). None se queda como None."""
            if texto is None:
                return None
            return fotos_nucleo.guardar_descripcion_segura(self._lector, g.usuario_mantpro, texto, extra=extra, refs=refs)

        def _codigo_sin_pendiente(ref):
            """Qué le pasó al pendiente de la referencia [ref] que no está: «pendiente_no_existe» si está en el
            historial (se completó) o en la papelera (se borró); si no se puede saber, «pendiente_no_llegado»."""
            patron = _like_ref(ref)
            conn = self._conn()
            try:
                hecho = conn.execute("SELECT 1 FROM tareas WHERE descripcion LIKE ? ESCAPE '\\'", (patron,)).fetchone() \
                    or conn.execute("SELECT 1 FROM papelera WHERE tipo IN ('pendiente', 'trabajo') AND datos LIKE ? "
                                    "ESCAPE '\\'", (patron,)).fetchone()
            finally:
                conn.close()
            return "pendiente_no_existe" if hecho else "pendiente_no_llegado"

        def _uuid_borrado(uuid):
            """True si consta que el pendiente de ese uuid se ha completado o borrado (historial, papelera o marca de
            borrado sin subir)."""
            if not re.fullmatch(r"[0-9A-Za-z_-]{1,64}", uuid):
                return False
            conn = self._conn()
            try:
                if conn.execute("SELECT 1 FROM tareas WHERE pendiente_uuid = ?", (uuid,)).fetchone():
                    return True
                if conn.execute("SELECT 1 FROM papelera WHERE (tipo = 'pendiente' AND instr(datos, ?) > 0) "
                                "OR (tipo = 'trabajo' AND instr(datos, ?) > 0)",
                                (f'"uuid_original":"{uuid}"', f'"pendiente_uuid":"{uuid}"')).fetchone():
                    return True
                if not conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'cambios'").fetchone():
                    return False
                return conn.execute("SELECT 1 FROM cambios WHERE tabla = 'pendientes' AND uuid = ? AND op = 'd'",
                                    (uuid,)).fetchone() is not None
            finally:
                conn.close()

        def _uuid_sin_llegar():
            """True si la petición nombra por uuid un pendiente que aún puede llegar y su app sabe entenderlo. Las ya
            publicadas solo descartan con «pendiente_no_existe»: sin «entiende_no_llegado» no se les dice otra cosa.
            /api/estado_pendiente es posterior y siempre distingue."""
            uuid = (request.form.get('uuid') or '').strip().lower()
            return bool(uuid) and request.form.get('id') == ids_movil.ID_INEXISTENTE \
                and (request.path == '/api/estado_pendiente' or request.form.get('entiende_no_llegado') == '1') \
                and not _uuid_borrado(uuid)

        def _sin_pendiente(mensaje="api_pendiente_ya_no_existe"):
            """404 de un pendiente que no se encuentra: «pendiente_no_llegado» (el móvil reintenta) si ni su uuid ni
            su referencia constan aquí; «pendiente_no_existe» si se completó o se borró, o si llega solo el id."""
            ref = (request.form.get('ref') or '').strip()
            uuid = (request.form.get('uuid') or '').strip().lower()
            id_p = request.form.get('id') or ''
            numero = int(id_p) if id_canonico(id_p) and id_p else 0
            codigo = "pendiente_no_existe"
            if numero <= 0 and re.fullmatch(r"[0-9A-Za-z_-]{1,40}", ref):
                codigo, mensaje = _codigo_sin_pendiente(ref), "api_pendiente_ya_no_existe"
                if uuid and _uuid_borrado(uuid):
                    codigo = "pendiente_no_existe"
            elif _uuid_sin_llegar():
                codigo = "pendiente_no_llegado"
            if codigo == "pendiente_no_llegado":
                mensaje = "api_pendiente_no_llegado"
            return jsonify({"status": "error", "error": codigo, "message": idiomas.t(mensaje)}), 404

        def resuelve_ref_pendiente(estricto=False):
            """Un pendiente creado SIN conexión en el móvil tiene un id temporal (<= 0) hasta que se sincroniza;
            si al completarlo, editarlo o borrarlo llega su referencia («ref», la marca [REF:…] de sus detalles),
            se busca el pendiente de este usuario con esa referencia (igual que el reenvío de agregar_pendiente) y
            su id real sustituye al temporal en el formulario. Va ANTES de requiere_sede, que así comprueba la sede
            del id real. Sin ref no toca nada. Sin coincidencia: con [estricto] responde 404 (el móvil lo deja en
            su cola y reintenta); si no, sigue como antes (ya_completado si ya está en el historial, si no 404)."""
            from functools import wraps

            def decorador(func):
                @wraps(func)
                def envoltorio(*args, **kwargs):
                    ref = (request.form.get('ref') or '').strip()
                    try:
                        id_form = int(request.form.get('id') or 0)
                    except (TypeError, ValueError):
                        id_form = 0
                    if id_form <= 0 and re.fullmatch(r"[0-9A-Za-z_-]{1,40}", ref):
                        uid = g.usuario_mantpro['id']
                        conn = self._conn()
                        try:
                            fila = conn.execute(
                                "SELECT id FROM pendientes WHERE (asignado_a = ? OR creado_por = ?) AND detalles LIKE ? ESCAPE '\\' "
                                "ORDER BY id DESC LIMIT 1", (uid, uid, _like_ref(ref))).fetchone()
                        finally:
                            conn.close()
                        if fila:
                            form = MultiDict(request.form)
                            form.setlist('id', [str(fila[0])])
                            request.form = ImmutableMultiDict(form)
                        else:
                            # Entre los demás, solo si hay exactamente uno que este usuario puede ver (y de su sede)
                            conn = self._conn()
                            try:
                                otros = conn.execute("SELECT 1 FROM pendientes WHERE detalles LIKE ? ESCAPE '\\'",
                                                     (_like_ref(ref),)).fetchone()
                                visibles = [f[0] for f in conn.execute(
                                    "SELECT id, asignado_a, especialidad_id FROM pendientes WHERE detalles LIKE ? ESCAPE '\\' "
                                    "AND " + sedes.condicion(sedes.permitidas(g.usuario_mantpro)), (_like_ref(ref),))
                                    if usuarios.asignacion_visible(g.usuario_mantpro, f[1], f[2])]
                            finally:
                                conn.close()
                            if len(visibles) == 1:
                                form = MultiDict(request.form)
                                form.setlist('id', [str(visibles[0])])
                                request.form = ImmutableMultiDict(form)
                            elif otros:                # está, pero no lo puede ver (o hay varios): sin ningún dato
                                return _pendiente_de_otro()
                            elif estricto:
                                return _sin_pendiente()
                    return func(*args, **kwargs)
                return envoltorio
            return decorador

        def _sede_pedida_viva(pedida):
            """[pedida] si es una sede que existe y está activa; si no (la borraron o desactivaron en el PC
            mientras el móvil tenía cosas en cola sin conexión), None y un aviso en el log: se trata como si
            el móvil no hubiera mandado sede, para no guardar un sede_id colgando ni atascar la cola."""
            if pedida is None:
                return None
            s_ = sedes.obtener(pedida)
            if s_ and s_.get("activa"):
                return pedida
            logging.getLogger(__name__).warning(
                "El móvil mandó la sede %s, que ya no existe o está desactivada: se usa la que toque", pedida)
            return None

        def _sede_para_alta():
            """(sede_id para guardar, None) de algo nuevo sin máquina: la que manda el móvil
            (sede_id) si existe, está activa y el técnico la ve; si no manda (o ya no existe), la principal
            o la primera de las suyas. (None, respuesta 403) si manda una activa que no ve."""
            permitidas = sedes.permitidas(g.usuario_mantpro)
            try:
                pedida = int(request.form.get('sede_id') or 0) or None
            except (TypeError, ValueError):
                pedida = None
            pedida = _sede_pedida_viva(pedida)
            if pedida is not None:
                if permitidas is not None and pedida not in permitidas:
                    return None, _sede_no_permitida()
                return sedes.guardable(pedida), None
            return sedes.guardable(sedes.para_nuevo(permitidas)), None

        @self.app.route('/api/sedes', methods=['GET'])
        @requiere_token
        def api_sedes():
            """Sedes que ve este técnico (para el selector de la app) y si está limitado a ellas."""
            lista = [{"id": s_["id"], "nombre": s_["nombre"], "tipo": s_["tipo"], "principal": bool(s_["principal"]),
                      "uuid": s_.get("uuid") or None, "firma_trabajos": bool(s_.get("firma_trabajos"))}
                     for s_ in sedes.visibles(g.usuario_mantpro)]
            return jsonify({"status": "ok", "sedes": lista,
                            "limitado": sedes.permitidas(g.usuario_mantpro) is not None})

        def _aplicar_alta(datos, dispositivo_id, modelo):
            """Aplica el código de alta («alta») que mande el móvil, si lo manda. Devuelve los campos que se añaden a
            la respuesta: {"alta_aplicada": True} si se aplicó (o ya estaba aplicada a ese mismo móvil),
            {"alta_no_valida": True} si se miró el código y no vale, o {} si no venía o no se pudo mirar. Los códigos no válidos cuentan contra
            la IP (seguridad.ALTA_MOVIL_IP): bloqueada, no se mira el código."""
            bruto = datos.get('alta')
            if bruto is None or bruto == '':
                return {}
            codigo = usuarios.limpiar_codigo_alta(bruto)
            if codigo is None:
                return {}      # no cumple el formato: se ignora
            ip = seguridad.bloque_ip(request.remote_addr or "?")      # IPv6: su /64
            # Sin dispositivo_id o con la IP bloqueada NO se ha mirado el código: no se dice «no válida» (la app
            # lo tomaría como definitivo y borraría un código bueno; en la nube varios móviles comparten IP).
            if not dispositivo_id or seguridad.ALTA_MOVIL_IP.segundos_bloqueo(ip):
                return {}
            if usuarios.aplicar_alta_movil(codigo, dispositivo_id, modelo) is not None:
                seguridad.ALTA_MOVIL_IP.acierto(ip)
                return {"alta_aplicada": True}
            seguridad.ALTA_MOVIL_IP.fallo(ip)
            return {"alta_no_valida": True}

        @self.app.route('/api/login', methods=['POST'])
        def api_login():
            datos = _cuerpo_dict() or request.form
            login_usuario = _texto(datos, 'login').strip()
            password = _texto(datos, 'password')
            dispositivo = _texto(datos, 'dispositivo')[:120]
            if not login_usuario or not password:
                return jsonify({"status": "error", "message": idiomas.t("api_faltan_datos")}), 400
            # Límite de intentos: por usuario DESDE cada IP (así nadie bloquea la cuenta de otro fallando a propósito
            # desde su casa) y por IP (ver nucleo/seguridad.py).
            clave_ip = seguridad.bloque_ip(request.remote_addr or "?")      # IPv6: su /64
            clave_usuario = f"{login_usuario.lower()}|{clave_ip}"
            # El intento se reserva ANTES de comprobar la contraseña (B31): varias peticiones a la vez no se saltan el límite
            espera, bloquea_u, bloquea_ip = seguridad.reservar_login_red(clave_usuario, clave_ip)
            if espera:
                return jsonify({"status": "error", "error": "bloqueado", "minutos": (espera + 59) // 60,
                                "message": idiomas.t("api_demasiados_intentos")}), 429
            usuario = usuarios.autenticar(login_usuario, password)
            if usuario is None:
                if bloquea_u or bloquea_ip:
                    # Posible intento de adivinar contraseñas: al registro de cambios
                    usuarios.registrar_auditoria(
                        0, None, "bloquear",
                        (f"Usuario «{login_usuario}» bloqueado {seguridad.LOGIN_RED_USUARIO.bloqueo // 60} minutos desde la dirección {clave_ip} por intentos fallidos"
                         if bloquea_u else "") + ("\n" if bloquea_u and bloquea_ip else "") +
                        (f"Dirección {clave_ip} bloqueada {seguridad.LOGIN_RED_IP.bloqueo // 60} minutos por intentos fallidos"
                         if bloquea_ip else ""),
                        "seguridad", objeto=f"Inicio de sesión de «{login_usuario}»", origen=f"📱 {clave_ip}")
                return jsonify({"status": "error", "error": "credenciales",
                                "message": idiomas.t("api_login_incorrecto")}), 401
            seguridad.acierto_login_red(clave_usuario, clave_ip)
            dispositivo_id = usuarios.limpiar_dispositivo_id(datos.get('dispositivo_id'))
            # Alta previa por QR: se aplica ANTES de comprobar el móvil
            extra_alta = _aplicar_alta(datos, dispositivo_id, dispositivo)
            # Contraseña por debajo del mínimo de la nube (8; a un operario le vale un PIN): solo se dice DESPUÉS de autenticar (a quien no la sabe
            # no se le revela nada) y sin crear sesión; el código de alta ya se ha aplicado arriba.
            if usuarios.politica_nube_activa() and usuarios.clave_corta(password, usuarios.roles_de(usuario)):
                return jsonify({"status": "error", "error": "clave_corta_nube",
                                "message": idiomas.t("api_clave_corta_nube"), **extra_alta}), 403
            usuarios.anotar_clave_nube(usuario["id"])     # B19: su contraseña cumple el mínimo (solo en la nube)
            # Móvil adjudicado a un técnico: solo entra él (o un administrador)
            permitido, adjudicado = usuarios.movil_permite_a(usuario, dispositivo_id)
            if not permitido and adjudicado is None:
                return jsonify({"status": "error", "error": "movil_no_dado_de_alta",
                                "message": idiomas.t("api_movil_no_alta"), **extra_alta}), 403
            if not permitido:
                return jsonify({"status": "error", "error": "movil_adjudicado",
                                "tecnico": adjudicado["nombre"], "login": adjudicado["login"],
                                "message": idiomas.t("api_movil_adjudicado").format(nombre=adjudicado['nombre']), **extra_alta}), 403
            token = usuarios.crear_token(usuario['id'], dispositivo, dispositivo_id)
            g.mantpro_identificado = True
            return jsonify({"status": "ok", "token": token,
                "identidad_datos": identidad_datos.vigente(self.db_path), "usuario": {
                "id": usuario['id'], "login": usuario['login'],
                "nombre": usuario['nombre'], "rol": usuario['rol'],
                "roles": usuario['roles']},
                "movil_adjudicado": usuarios.movil_adjudicado(dispositivo_id), **extra_alta})

        @self.app.route('/api/movil/adjudicado', methods=['POST'])
        def api_movil_adjudicado():
            # Sin sesión: la pantalla de acceso de la app pregunta a quién está
            # adjudicado el móvil para rellenar el usuario. Solo devuelve el
            # nombre y el usuario del técnico, y solo si se conoce el móvil.
            datos = _cuerpo_dict()
            # Un código de alta (el QR es la credencial) se aplica aquí aunque no haya sesión
            extra_alta = _aplicar_alta(datos, usuarios.limpiar_dispositivo_id(datos.get('dispositivo_id')),
                                       _texto(datos, 'dispositivo')[:120])
            return jsonify({"status": "ok",
                            "movil_adjudicado": usuarios.movil_adjudicado(datos.get('dispositivo_id')), **extra_alta})

        @self.app.route('/api/logout', methods=['POST'])
        @requiere_token
        def api_logout():
            usuarios.revocar_token(_token_peticion())
            return jsonify({"status": "ok"})

        @self.app.route('/api/yo', methods=['GET'])
        @requiere_token
        def api_yo():
            return jsonify({"status": "ok", "usuario": g.usuario_mantpro,
                            "movil_adjudicado": usuarios.movil_adjudicado(
                                usuarios.dispositivo_id_de_token(_token_peticion()))})

        # --- ANUNCIOS DEL OPERADOR DE MANTPRO CLOUD (los ve cualquier usuario, también el operario) ---
        @self.app.route('/api/anuncios', methods=['GET'])
        @requiere_token
        def api_anuncios():
            return jsonify({"status": "ok", "anuncios": self.anuncios_movil(g.usuario_mantpro.get("login"))})

        @self.app.route('/api/anuncios/visto', methods=['POST'])
        @requiere_token
        def api_anuncio_visto():
            datos = _cuerpo_dict()
            try:
                anuncio_id = int(datos.get("id"))
            except (TypeError, ValueError):
                return jsonify({"status": "error", "error": "id_no_valido"}), 400
            resultado = self.anuncio_visto_movil(anuncio_id, g.usuario_mantpro.get("login"))
            if resultado == "ok":
                return jsonify({"status": "ok"})
            if resultado == "no_encontrado":           # ya acabó o no es para esta empresa: el móvil lo olvida
                return jsonify({"status": "error", "error": "no_encontrado"}), 404
            return jsonify({"status": "error", "error": "sin_conexion"}), 503

        @self.app.route('/api/desconectar', methods=['POST'])
        @requiere_token
        def api_desconectar():
            # La app se cierra o pasa a segundo plano: en "Sesiones de
            # dispositivos" sale "Sin conexión" al momento.
            usuarios.registrar_desconexion(_token_peticion())
            return jsonify({"status": "ok"})

        @self.app.route('/api/tls', methods=['GET'])
        def api_tls():
            # Para que un móvil ya vinculado por HTTP pase solo a HTTPS: le
            # dice el puerto y la huella del certificado, que luego comprueba
            # en cada conexión. Un móvil vinculado con el QR nuevo ya la trae.
            if not self.huella:
                return jsonify({"status": "error", "message": idiomas.t("api_https_no_disponible")}), 404
            return jsonify({"status": "ok", "puerto": self.puerto_https, "huella": self.huella})

        @self.app.route('/api/ping', methods=['GET'])
        def api_ping():
            # Sin token: sirve para comprobar conectividad y si el PC ya pide login
            return jsonify({"status": "ok", "auth": True, "version_api": 2})
        # -------------------------------------------------------------------

        # --- SUBIDA DE FOTOS DE LA VENTANA DE AVISOS (quiosco): sin token de usuario, con token temporal ---
        @self.app.route('/subir/<token>', methods=['GET'])
        def subir_pagina(token):
            if not subidas_temporales.valido(token):
                resp = make_response(self._pagina_subida_caducada(), 404)
            else:
                resp = make_response(self._pagina_subida(), 200)
            resp.headers['Content-Type'] = 'text/html; charset=utf-8'
            resp.headers['Cache-Control'] = 'no-store'
            return resp

        @self.app.route('/subir/<token>', methods=['POST'])
        def subir_foto(token):
            if not subidas_temporales.admite_otra(token):
                motivo = "lleno" if subidas_temporales.valido(token) else "token_invalido"
                return jsonify({"status": "error", "error": motivo}), 403
            file = request.files.get('foto')
            if not file or file.filename == '':
                return jsonify({"status": "error", "error": "foto_no_valida"}), 400
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            nombre = self._guardar_foto_recibida(file, f"quiosco_{timestamp}_{secrets.token_hex(8)}_{file.filename}", solo_imagen=True,
                                                 preparar=True, solo_jpeg=True)      # desde un navegador (entrada remota), como la web
            if not nombre:
                return jsonify({"status": "error", "error": "foto_no_valida"}), 400
            if not subidas_temporales.apuntar(token, nombre):
                try:
                    os.remove(os.path.join(self.carpeta_destino, nombre))
                except OSError:
                    pass
                return jsonify({"status": "error", "error": "token_invalido"}), 403
            self.foto_subida_temporal.emit(token, nombre)
            return jsonify({"status": "ok", "nombre": nombre})
        # -------------------------------------------------------------------

        # --- RUTAS EXISTENTES ---
        @self.app.route('/api/upload', methods=['POST'])
        @requiere_token
        @requiere_tecnico
        def api_upload():
            try:
                usuario = g.usuario_mantpro
                titulo = pendientes_nucleo.recortar_texto(_sin_marcas(request.form.get('titulo', 'Sin Título')),
                                                          pendientes_nucleo.MAX_TITULO)
                detalles = pendientes_nucleo.recortar_texto(_sin_marcas(request.form.get('detalles', '')),
                                                            pendientes_nucleo.MAX_DETALLES)
                tags = pendientes_nucleo.recortar_texto(request.form.get('tags', 'General'), pendientes_nucleo.MAX_TAGS)

                # --- LEER FECHA DEL MÓVIL ---
                # Sin fecha, o si no es una fecha válida, la de hoy (como el núcleo con la cola del móvil)
                fecha_final = pendientes_nucleo.fecha_o_hoy(request.form.get('fecha'))
                # -----------------------------

                filename, ruta_local = self._procesar_foto(request, 'foto')
                filename_d, _ = self._procesar_foto(request, 'foto_despues')
                raw_desc = ruta_local if ruta_local else detalles
                firma_f, firma_n, firma_m = self._procesar_firma(request)

                # --- Máquina vinculada (opcional, enviada por la app móvil) ---
                maquina_id_raw = request.form.get('maquina_id')
                try:
                    maquina_id = int(maquina_id_raw) if maquina_id_raw else None
                except (TypeError, ValueError):
                    maquina_id = None
                # Con máquina, la sede es la suya (y tiene que ser de las del técnico); sin ella, la elegida
                permitidas = sedes.permitidas(usuario)
                if maquina_id and permitidas is not None and not sedes.de_la_sede(
                        (maquinas.obtener_maquina(maquina_id) or {}).get("sede_id"), permitidas):
                    return _sede_no_permitida()
                sede_alta, error_sede = (None, None) if maquina_id else _sede_para_alta()
                if error_sede is not None:
                    return error_sede

                # --- FIX: CREAR LA DESCRIPCIÓN COMPLETA CON TÍTULO Y FOTO ---
                desc_final = titulo
                if detalles:
                    desc_final += f"\n{detalles}"
                if filename:
                    desc_final += f"\n[FOTO: {filename}]"
                if filename_d:
                    desc_final += f"\n[FOTO_DESPUES: {filename_d}]"
                # Colección de fotos extra: las que ya traían los detalles (marca
                # [FOTOS:], p. ej. de un pendiente que venía de revertir un
                # trabajo) más las nuevas recibidas como ficheros.
                nuevas_galeria = self._procesar_galeria(request)
                desc_final = con_fotos_galeria(desc_final, fotos_galeria(desc_final) + nuevas_galeria)
                desc_final = _segura(desc_final, extra=[filename, filename_d, *nuevas_galeria],
                                     refs=fotos_nucleo.refs_en(f"{titulo}\n{detalles}"))

                # Usamos el bloque with para asegurar el guardado
                # Firma del cliente: tolerante (la app pudo cachear una configuración vieja de la sede, nunca se
                # rechaza) y en el mismo INSERT, para que el trabajo nunca quede a medias
                firma_f, firma_n, firma_m = firmas.comprobar(sede_alta, firma_f, firma_n, firma_m, estricto=False)
                sin_autor = _autor_generico()
                with get_db_connection(self.db_path) as conn:
                    cursor = conn.cursor()
                    cursor.execute('INSERT INTO tareas (fecha, descripcion, tags, raw_desc, foto, usuario_id, usuario_nombre, maquina_id, sede_id, firma, firma_nombre, firma_motivo) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)',
                                   (fecha_final, desc_final, tags, _raw_desc_para_bd(raw_desc, ruta_local), filename,
                                    None if sin_autor else usuario['id'],
                                    idiomas.t("autor_movil_anterior") if sin_autor else usuario['nombre'], maquina_id, sede_alta,
                                    firma_f or None, firma_n or None, firma_m or None))
                    nueva_tarea = cursor.lastrowid
                    conn.commit()
                self._descontar_materiales_trabajo(request, usuario, titulo, nueva_tarea, fecha_final, sin_autor=sin_autor)
                if sin_autor:
                    _auditar_autor_generico(titulo, nueva_tarea)
                self._tiempo_trabajo(request, nueva_tarea)
                _aplicar_contrata_movil(nueva_tarea, _contrata_pedida(), registrar=False)

                # Emitimos la señal pasando el título correcto para la notificación
                self.registro_recibido.emit(titulo, detalles, tags, raw_desc if raw_desc else "", filename if filename else "")
                return jsonify({"status": "ok"})
            except Exception as e:
                print(f"Error api_upload: {e}")
                return _error_interno()

        @self.app.route('/api/maquinas', methods=['GET'])
        @requiere_token
        def api_maquinas():
            try:
                # Con sus contadores (horas, ciclos, km) y la última lectura,
                # para apuntar lecturas desde la ficha de la máquina sin conexión
                por_maquina = contadores.por_maquina()
                # y la evolución de las lecturas de sus listas de comprobación (las últimas de
                # cada punto), para verla en la ficha de la máquina sin conexión
                lecturas = checklists.lecturas_por_maquina()
                fichas = maquinas.fichas_por_maquina()     # la ficha técnica (solo las filas con valor)
                clases = criticidad.efectivas()            # clase ABC, también la heredada (para proponer la prioridad)
                filtro = _filtro_sede()   # solo las de las sedes del técnico (con su sede, para filtrar en el móvil)
                return jsonify([{**m, "sede_id": sedes.efectiva(m.get("sede_id")), "contadores": por_maquina.get(m["id"], []),
                                 "lecturas": lecturas.get(m["id"], []), "ficha": fichas.get(m["id"], []),
                                 "clase_efectiva": clases.get(m["id"], ("",))[0]}
                                for m in maquinas.listar_maquinas() if sedes.de_la_sede(m.get("sede_id"), filtro)])
            except Exception:
                return _error_interno("error")

        @self.app.route('/api/lectura', methods=['POST'])
        @requiere_token
        @requiere_tecnico
        def api_lectura():
            """Lectura de un contador apuntada en la ficha de la máquina del
            móvil (quizá días antes, sin conexión). [uid] evita duplicarla si
            el móvil la reenvía. Si el contador ya no existe, se responde ok
            para que el móvil la quite de su cola."""
            try:
                contador_id = int(request.form.get('contador_id') or 0)
                valor = contadores.numero_api(request.form.get('valor'))
                if valor is None:
                    return jsonify({"status": "error", "message": "valor"}), 400
                # Solo contadores de máquinas de sus sedes. Si no, «ignorado» (como un contador que ya no existe):
                # el móvil la quita de su cola en vez de reintentarla para siempre
                permitidas = sedes.permitidas(g.usuario_mantpro)
                if permitidas is not None:
                    con_c = contadores._conn()
                    try:
                        fila_c = con_c.execute("SELECT maquina_id FROM contadores WHERE id=?", (contador_id,)).fetchone()
                    finally:
                        con_c.close()
                    if fila_c and not sedes.de_la_sede(sedes.sede_de_maquina(fila_c[0]), permitidas):
                        return jsonify({"status": "ignorado"})
                nuevo = contadores.registrar_lectura(contador_id, valor, fecha=request.form.get('fecha'),
                                                     usuario=g.usuario_mantpro, origen="movil",
                                                     uid=request.form.get('uid') or None)
                if nuevo:
                    self.pendiente_actualizado.emit()
                return jsonify({"status": "ok" if nuevo else "ignorado"})
            except Exception:
                return _error_interno()

        @self.app.route('/api/repuestos', methods=['GET'])
        @requiere_token
        def api_repuestos():
            """Repuestos de todas las máquinas (vínculo máquina ↔ artículo con la
            cantidad que lleva), con los datos del artículo y el nombre completo
            de la máquina, para que los móviles los guarden y los consulten sin
            conexión: MantPro en la ficha de la máquina y MantPro Stock en el
            artículo («Se usa en…»)."""
            try:
                rutas = maquinas.mapa_rutas_completas()
                # Solo las máquinas de las sedes del técnico
                permitidas = sedes.permitidas(g.usuario_mantpro)
                if permitidas is not None:
                    rutas = {m["id"]: rutas.get(m["id"], m["nombre"]) for m in maquinas.listar_maquinas()
                             if sedes.de_la_sede(m.get("sede_id"), permitidas)}
                materiales = {m["id"]: m for m in almacen.listar_materiales()}
                ubicaciones = {}
                resultado = []
                for r in almacen.listar_repuestos():
                    m = materiales.get(r["material_id"])
                    if m is None or r["maquina_id"] not in rutas:
                        continue
                    if m["seccion_id"] not in ubicaciones:
                        ubicaciones[m["seccion_id"]] = almacen.obtener_ubicacion_texto(m["seccion_id"])
                    resultado.append({**r, "maquina": rutas[r["maquina_id"]], "codigo": m.get("codigo") or "",
                                      "nombre": m["nombre"], "unidad": m.get("unidad") or "",
                                      "stock_actual": m["stock_actual"], "stock_minimo": m["stock_minimo"],
                                      "ubicacion": ubicaciones[m["seccion_id"]]})
                return jsonify({"status": "ok", "repuestos": resultado})
            except Exception:
                return _error_interno()

        def _visibilidad_pendientes(u, solo_mios=False):
            """(condición SQL, parámetros) con los pendientes que el usuario [u] puede ver, o ("", ()) si ve todos (condición vacía).
            Lo comparten /api/pendientes y /api/novedades; la sede se filtra aparte (_filtro_sede)."""
            if usuarios.es_operario(u):
                # Un operario solo ve los que ha avisado él
                return "creado_por = ?", (u['id'],)
            if not usuarios.puede_hacer_trabajos(u):
                return "0", ()           # p. ej. un usuario solo de almacén: no ve ningún pendiente
            if solo_mios:
                return "asignado_a = ?", (u['id'],)
            if usuarios.es_admin(u):
                return "", ()
            # Igual que en los avisos: cada técnico ve los suyos más los
            # que no están asignados a nadie y coinciden con alguna de
            # sus especialidades (o no tienen ninguna); no ve los
            # asignados a otro técnico ni los restringidos a una
            # especialidad que no tiene.
            especialidades_u = u.get('especialidad_ids') or []
            interrogantes = ", ".join("?" * len(especialidades_u))
            condicion_especialidad = (
                f"especialidad_id IS NULL OR especialidad_id IN ({interrogantes})"
                if especialidades_u else "especialidad_id IS NULL")
            return ("asignado_a = ? OR (asignado_a IS NULL AND "
                    f"({condicion_especialidad}))", (u['id'], *especialidades_u))

        def _pendiente_es_suyo(id_p):
            """False si el pendiente [id_p] existe pero no es de los que ve el usuario de la petición (asignado a otro
            técnico o de una especialidad que no tiene). Si no existe, True (lo resuelve cada ruta como siempre)."""
            if not id_canonico(id_p):
                return False                    # «17.0» lo encontraría SQLite: no se da por inexistente
            try:
                id_p = int(id_p)
            except (TypeError, ValueError):
                return True
            conn = self._conn()
            try:
                f = conn.execute("SELECT asignado_a, especialidad_id FROM pendientes WHERE id=?", (id_p,)).fetchone()
            finally:
                conn.close()
            return f is None or usuarios.asignacion_visible(g.usuario_mantpro, f[0], f[1])

        def _pendiente_de_otro():
            """403 = el móvil lo quita de su cola y avisa, no se queda reintentando."""
            return jsonify({"status": "error", "error": "pendiente_de_otro",
                            "message": idiomas.t("api_pendiente_reasignado")}), 403

        @self.app.route('/api/pendientes', methods=['GET'])
        @requiere_token
        def api_get_pendientes():
            try:
                conn = self._conn()
                c = conn.cursor()
                u = g.usuario_mantpro
                solo_mios = request.args.get('solo_mios', '') in ('1', 'true', 'True')
                columnas = ("SELECT id, titulo, detalles, asignado_a, COALESCE(asignado_nombre,''), "
                            "COALESCE(prioridad,'Media'), especialidad_id, maquina_id FROM pendientes")
                condicion, parametros = _visibilidad_pendientes(u, solo_mios)
                c.execute(columnas + (f" WHERE {condicion}" if condicion else "") + " ORDER BY id DESC", parametros)
                filas = c.fetchall()
                # Solo los de las sedes del técnico; cada uno lleva su sede
                sede_de_pendiente = dict(c.execute("SELECT id, sede_id FROM pendientes").fetchall())
                filtro = _filtro_sede()
                filas = [r for r in filas if sedes.de_la_sede(sede_de_pendiente.get(r[0]), filtro)]
                orden = ordenes.datos_pendientes(conn)
                conn.close()
                especialidades_por_id = {e['id']: e['nombre'] for e in usuarios.listar_especialidades()}
                con_lista = checklists.checklists_de("pendiente")
                con_borrador = pendientes_nucleo.borradores_de([r[0] for r in filas])   # una consulta para todos
                datos = [{"id": r[0], "titulo": r[1], "detalles": r[2],
                          "asignado_a": r[3], "asignado": r[4], "prioridad": r[5],
                          "especialidad_id": r[6], "especialidad": especialidades_por_id.get(r[6]),
                          "checklist_id": con_lista.get(r[0]),
                          "maquina_id": r[7], "borrador": con_borrador.get(r[0]),
                          "sede_id": sedes.efectiva(sede_de_pendiente.get(r[0])), **orden.get(r[0], {})} for r in filas]
                return jsonify(datos)
            except Exception: return _error_interno("error")

        @self.app.route('/api/novedades', methods=['GET'])
        @requiere_token_sin_contacto
        def api_novedades():
            # Para la consulta periódica en segundo plano de la app MantPro (avisos con la app cerrada): los
            # pendientes abiertos asignados al usuario y los urgentes (Alta/Crítica) que puede ver, con las mismas
            # reglas que /api/pendientes. Una consulta por lista. No cuenta como contacto del móvil.
            try:
                u = g.usuario_mantpro
                condicion, parametros = _visibilidad_pendientes(u)
                visible = f"({condicion})" if condicion else "1"
                conn = self._conn()
                try:
                    consulta = ("SELECT id, titulo, COALESCE(prioridad,'Media'), sede_id, "
                                "COALESCE((SELECT nombre FROM maquinas WHERE maquinas.id = pendientes.maquina_id), '') "
                                f"FROM pendientes WHERE {visible} AND " + "{extra} ORDER BY id DESC")
                    asignados = conn.execute(consulta.format(extra="asignado_a = ?"), (*parametros, u['id'])).fetchall()
                    urgentes = conn.execute(consulta.format(extra="COALESCE(prioridad,'Media') IN ('Alta','Crítica')"),
                                            parametros).fetchall()
                    # Vencidos: los asignados al usuario o, si es administrador, todos los que ve
                    con_fecha = conn.execute(
                        consulta.format(extra="1" if usuarios.es_admin(u) else "asignado_a = ?"),
                        parametros if usuarios.es_admin(u) else (*parametros, u['id'])).fetchall()
                    orden = ordenes.datos_pendientes(conn)
                finally:
                    conn.close()
                filtro = _filtro_sede()
                vencidos = [f for f in con_fecha if ordenes.vencido(orden.get(f[0], {}).get("fecha_limite"))]
                ids = {f[0] for f in asignados} | {f[0] for f in urgentes}
                borradores = pendientes_nucleo.borradores_de(ids)

                def _lista(filas, excluidos=borradores):
                    return [{"id": f[0], "titulo": f[1], "prioridad": f[2], "maquina": f[4]} for f in filas
                            if f[0] not in excluidos and sedes.de_la_sede(f[3], filtro)]
                # un trabajo empezado también vence: los borradores no se quitan de «vencidos»
                return jsonify({"asignados": _lista(asignados), "urgentes": _lista(urgentes),
                                "vencidos": _lista(vencidos, ())})
            except Exception:
                return _error_interno("error")

        @self.app.route('/api/ordenes/ajustes', methods=['GET'])
        @requiere_token
        def api_ordenes_ajustes():
            # Motivos de espera propios y plazos por prioridad, para que la app los guarde y trabaje sin conexión
            try:
                return jsonify({"motivos": ordenes.motivos_propios(), "plazos": ordenes.plazos()})
            except Exception:
                return _error_interno("error")

        @self.app.route('/api/checklists', methods=['GET'])
        @requiere_token
        def api_checklists():
            # Plantillas de listas de comprobación, para que el móvil las
            # guarde y pueda rellenarlas sin conexión.
            try:
                return jsonify({"status": "ok", "plantillas": checklists.listar_plantillas()})
            except Exception:
                return _error_interno()

        @self.app.route('/api/especialidades', methods=['GET'])
        @requiere_token
        def api_get_especialidades():
            try:
                return jsonify(usuarios.listar_especialidades())
            except Exception:
                return _error_interno("error")

        @self.app.route('/api/contratas', methods=['GET'])
        @requiere_token
        @requiere_tecnico
        def api_get_contratas():
            """Las contratas para el desplegable «Hecho por contrata» del móvil: solo id, uuid, nombre, especialidad y
            si tiene documentos caducados. Nunca contacto, notas, documentos ni importes."""
            try:
                return jsonify(proveedores.contratas_para_elegir())
            except Exception:
                return _error_interno("error")

        def _contrata_pedida():
            """La contrata que manda el móvil en el formulario (ya traducida por uuid): MANTENER si no viene (o no se
            entiende), None si viene vacía («quitarla») y el id si viene uno. Un uuid que aquí no existe (la contrata se
            borró) deja el id vacío tras la traducción: eso NO es «quitarla», se mantiene lo que había."""
            if 'contrata_id' not in request.form:
                return pendientes_nucleo.MANTENER
            crudo = (request.form.get('contrata_id') or '').strip()
            if not crudo:
                if (request.form.get('contrata_id_uuid') or '').strip():
                    return pendientes_nucleo.MANTENER
                return None
            try:
                return int(crudo)
            except ValueError:
                return pendientes_nucleo.MANTENER

        def _aplicar_contrata_movil(tarea_id, contrata_id, registrar):
            """Fija la contrata de un trabajo que viene del móvil (solo la contrata: el importe, la factura y los
            adjuntos no se tocan desde aquí NUNCA, sea quien sea el usuario). Si el trabajo ya tiene datos de contrata
            (importe, factura o adjuntos), no se cambia ni se quita la contrata desde el móvil, ni siquiera un
            administrador (sin confirmación se perderían esos datos): eso solo se hace desde el PC o la web. Una contrata
            que no vale se ignora sin error (la cola no se atasca)."""
            if contrata_id is pendientes_nucleo.MANTENER:
                return
            if contratas.tiene_datos(tarea_id):
                return
            try:
                valores = contratas.preparar(g.usuario_mantpro, contratas.de_tarea(tarea_id), contrata_id,
                                             pendientes_nucleo.MANTENER, pendientes_nucleo.MANTENER,
                                             pendientes_nucleo.MANTENER, tarea_id=tarea_id, estricto=False)
            except ValueError:
                return
            contratas.aplicar(tarea_id, valores, registrar=registrar)

        @self.app.route('/api/completar_pendiente', methods=['POST'])
        @requiere_token
        @resuelve_ref_pendiente()
        @requiere_sede("pendientes")
        @requiere_tecnico
        def api_completar_pendiente():
            try:
                usuario = g.usuario_mantpro
                id_pend = request.form.get('id')
                titulo = pendientes_nucleo.recortar_texto(_sin_marcas(request.form.get('titulo') or "Sin Título"),
                                                          pendientes_nucleo.MAX_TITULO)
                detalles = pendientes_nucleo.recortar_texto(_sin_marcas(request.form.get('detalles', '')),
                                                            pendientes_nucleo.MAX_DETALLES)
                tags = pendientes_nucleo.recortar_texto(request.form.get('tags', ''), pendientes_nucleo.MAX_TAGS)

                # --- LEER FECHA DEL MÓVIL ---
                fecha_movil = request.form.get('fecha')
                fecha_final = fecha_movil if fecha_movil else datetime.now().strftime("%Y-%m-%d")
                # ----------------------------

                # Reintento de un envío que ya se procesó (la respuesta no le llegó
                # al móvil, o dos sincronizaciones mandaron la misma cola a la vez):
                # si el pendiente ya no existe pero este mismo trabajo ya está en el
                # historial, respondemos OK sin duplicar nada. Si devolviéramos 404,
                # el móvil lo dejaría para siempre como "listo para sincronizar".
                desc_sin_fotos = con_fotos_galeria(titulo + (f"\n{detalles}" if detalles else ""), [])
                with get_db_connection(self.db_path) as conn:
                    c = conn.cursor()
                    c.execute('SELECT 1 FROM pendientes WHERE id=?', (id_pend,))
                    if c.fetchone() is None:
                        c.execute('SELECT descripcion FROM tareas WHERE fecha=? AND usuario_id=?',
                                  (fecha_final, usuario['id']))
                        # Se compara sin las [REF:] (el núcleo puede reponer la del pendiente original)
                        sin_ref = lambda t: _RE_REF_SUELTA.sub("", t or "").rstrip()          # noqa: E731
                        base = sin_ref(desc_sin_fotos)
                        if any(sin_ref(d) == base or sin_ref(d).startswith(base + "\n[FOTO")
                               for (d,) in c.fetchall()):
                            return jsonify({"status": "ok", "ya_completado": True})

                # De otro técnico o libre de otra especialidad (p. ej. reasignado con el móvil sin conexión): no lo
                # completa. Se mira antes de guardar fotos y firma
                if not _pendiente_es_suyo(id_pend):
                    return _pendiente_de_otro()
                # Sin pendiente no se guarda ningún fichero
                if not (id_pend and id_canonico(id_pend) and _existe_pendiente(int(id_pend))):
                    return _sin_pendiente("api_pendiente_no_existe")

                filename, _ = self._procesar_foto(request, 'foto')
                filename_d, _ = self._procesar_foto(request, 'foto_despues')
                firma_f, firma_n, firma_m = self._procesar_firma(request)
                # Colección de fotos extra: las que ya traían los detalles (marca [FOTOS:], p. ej. de un pendiente
                # que venía de revertir un trabajo) más las nuevas recibidas como ficheros.
                # Las del texto del usuario solo valen si las ve (visible_para) o ya eran del pendiente original
                con_o = self._conn()
                try:
                    fila_o = con_o.execute("SELECT detalles FROM pendientes WHERE id=?", (id_pend,)).fetchone()
                finally:
                    con_o.close()
                del_original = fotos_nucleo.nombres_canonicos((fila_o[0] if fila_o else "") or "")
                galeria = [n for n in fotos_galeria(detalles)
                           if n in del_original or fotos_nucleo.visible_para(self._lector, usuario, n)] + self._procesar_galeria(request)
                try:
                    materiales = json.loads(request.form.get('materiales') or "[]")
                except (ValueError, TypeError):
                    materiales = []
                minutos_txt = (request.form.get('minutos_trabajo') or "").strip()
                try:
                    personas = int(request.form.get('personas') or 1)
                except ValueError:
                    personas = 1
                lista = checklists.normalizar_items(request.form.get('checklist', ''))
                # Máquina opcional del móvil (ya traducida por uuid): sustituye a la del pendiente si existe aquí
                con_maq = self._conn()
                try:
                    maquina_completar = _maquina_valida(con_maq, request.form.get('maquina_id'))
                finally:
                    con_maq.close()
                if _maquina_de_otra_sede(maquina_completar):
                    maquina_completar = None          # tolerante: se conserva la del pendiente (la cola no se atasca)
                # Contrata externa que hizo el trabajo (solo su id: importe, factura y adjuntos no vienen del móvil)
                contrata_completar = _contrata_pedida()
                # Lo hace el núcleo, igual que el PC y MantPro Web (en modo tolerante: lo que llega de la cola
                # del móvil no se puede quedar atascado). Se queda en la sede del pendiente.
                sin_autor = _autor_generico()
                try:
                    tarea_nueva = pendientes_nucleo.completar(
                        self._lector, usuario, int(id_pend), fecha_final, tags,
                        repuestos=materiales if isinstance(materiales, list) else [],
                        minutos=self._leer_minutos(minutos_txt),
                        personas=personas, lista=(lista, request.form.get('checklist_plantilla', '')) if lista else None,
                        foto=filename or None, foto_despues=filename_d or None, fotos=galeria,
                        texto=(titulo, detalles), estricto=False, conservar_ref=True,
                        maquina_id=maquina_completar or pendientes_nucleo.MANTENER,
                        contrata_id=contrata_completar,
                        firma=firma_f or None, firma_nombre=firma_n, firma_motivo=firma_m, sin_autor=sin_autor)
                except (ValueError, TypeError) as e:
                    # El pendiente no existe (id inválido, ya completado o aún no sincronizado desde el móvil)
                    # o no es de una sede del técnico: no se crea nada en el historial, para no duplicar.
                    print(f"completar_pendiente rechazado: {e}")
                    if not (id_pend and id_canonico(id_pend) and _existe_pendiente(int(id_pend))):
                        return _sin_pendiente("api_pendiente_no_existe")
                    return jsonify({"status": "error", "message": idiomas.t("api_pendiente_no_existe")}), 404
                if sin_autor:
                    _auditar_autor_generico(titulo, tarea_nueva)
                if materiales:
                    self.stock_actualizado.emit()

                self.pendiente_actualizado.emit()
                return jsonify({"status": "ok"})
            except Exception as e:
                print(f"Error completar_pendiente: {e}")
                return _error_interno()

        @self.app.route('/api/agregar_pendiente', methods=['POST'])
        @requiere_token
        @requiere_avisar
        def api_agregar_pendiente():
            print(">>> PETICIÓN: AGREGAR PENDIENTE")
            with self._cerrojo_alta_pendiente:
                return _agregar_pendiente_unico()

        def _maquina_valida(conn, valor):
            """El id de máquina del formulario si es un entero y existe en esta base; si no, None."""
            try:
                mid = int(valor)
                return mid if conn.execute("SELECT 1 FROM maquinas WHERE id = ?", (mid,)).fetchone() else None
            except (TypeError, ValueError, OverflowError):
                return None

        def _maquina_de_otra_sede(maquina_id):
            """True si [maquina_id] es de una sede que el técnico no ve (como en /api/upload)."""
            permitidas = sedes.permitidas(g.usuario_mantpro)
            return bool(maquina_id and permitidas is not None and not sedes.de_la_sede(
                (maquinas.obtener_maquina(maquina_id) or {}).get("sede_id"), permitidas))

        def _agregar_pendiente_unico():
            try:
                titulo = pendientes_nucleo.recortar_texto(_sin_marcas(request.form.get('titulo')),
                                                          pendientes_nucleo.MAX_TITULO)
                detalles = pendientes_nucleo.recortar_texto(_sin_marcas(request.form.get('detalles')),
                                                            pendientes_nucleo.MAX_DETALLES)
                prioridad = request.form.get('prioridad')
                if prioridad not in pendientes_nucleo.PRIORIDADES:
                    prioridad = 'Media'
                especialidad_id = request.form.get('especialidad_id') or None
                if especialidad_id is not None:
                    especialidad_id = int(especialidad_id)
                # El móvil marca cada pendiente con una referencia única «[REF:…]» en los detalles. Si este
                # usuario ya tiene uno con la misma, es un reenvío: se responde «ok» sin crear otro.
                ref = re.search(r"\[REF:([0-9A-Za-z_-]{1,40})\]", detalles or "")
                if ref:
                    conn = self._conn()
                    repetido = conn.execute(
                        "SELECT id FROM pendientes WHERE (asignado_a = ? OR creado_por = ?) AND detalles LIKE ? ESCAPE '\\'",
                        (g.usuario_mantpro['id'], g.usuario_mantpro['id'], _like_ref(ref.group(1)))).fetchone()
                    conn.close()
                    if repetido:
                        # El reenvío puede traer el estado que se le puso después sin conexión
                        if request.form.get('estado') and not usuarios.es_operario(g.usuario_mantpro):
                            try:
                                if ordenes.cambiar_estado(self._lector, g.usuario_mantpro, repetido[0],
                                                          request.form.get('estado'), request.form.get('motivo'),
                                                          request.form.get('momento'), estricto=False):
                                    self.pendiente_actualizado.emit()
                            except ValueError:
                                pass            # reasignado o estado no válido: la cola no se atasca
                        return jsonify({"status": "ok", "duplicado": True})
                filename, ruta_foto = self._procesar_foto(request, 'foto')
                filename_d, _ = self._procesar_foto(request, 'foto_despues')
                if filename: detalles += f"\n[FOTO: {filename}]"
                if filename_d: detalles += f"\n[FOTO_DESPUES: {filename_d}]"
                nuevas_galeria = self._procesar_galeria(request)
                detalles = con_fotos_galeria(detalles, fotos_galeria(detalles) + nuevas_galeria)
                nuevas = [filename, filename_d, *nuevas_galeria]
                titulo = _segura(titulo, refs=fotos_nucleo.refs_en(titulo))
                detalles = _segura(detalles, extra=nuevas, refs=fotos_nucleo.refs_en(detalles))

                conn = self._conn()
                c = conn.cursor()
                # Un pendiente creado desde el móvil queda asignado a quien lo crea; el de un operario, sin
                # asignar (lo asigna después un administrador). Siempre se apunta quién lo avisó.
                usuario = g.usuario_mantpro
                operario = usuarios.es_operario(usuario)
                sede_alta, error_sede = _sede_para_alta()
                if error_sede is not None:
                    conn.close()
                    return error_sede
                # Máquina del trabajo en borrador (ya traducida por uuid en before_request); solo si existe aquí
                maquina_id = _maquina_valida(conn, request.form.get('maquina_id'))
                if _maquina_de_otra_sede(maquina_id):
                    conn.close()
                    return _sede_no_permitida()
                # Fecha límite y estado (un pendiente creado sin conexión y ya empezado). Sin el campo (apps
                # antiguas), con uno no válido o de un operario: la fecha propuesta y sin empezar; vacía: sin fecha.
                limite, estado, motivo, desde = ordenes.fecha_propuesta(prioridad), 'sin_empezar', None, None
                if not operario:
                    if 'fecha_limite' in request.form:
                        try:
                            limite = ordenes.fecha_limite_valida(request.form.get('fecha_limite'))
                        except ValueError:
                            pass
                    estado = ordenes.estado_valido(request.form.get('estado'))
                    if estado != 'sin_empezar':
                        desde = ordenes.momento_efectivo(request.form.get('momento'))
                    if estado == 'en_espera':
                        motivo = ordenes.motivo_guardable(request.form.get('motivo'))
                c.execute('INSERT INTO pendientes (titulo, detalles, asignado_a, asignado_nombre, prioridad, especialidad_id, sede_id, '
                          'creado_por, maquina_id, fecha_limite, estado, espera_motivo, estado_desde) '
                          'VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)',
                          (titulo, detalles, None if operario else usuario['id'], None if operario else usuario['nombre'],
                           prioridad, especialidad_id, sede_alta, usuario['id'], maquina_id, limite, estado, motivo, desde))
                nuevo_id = c.lastrowid
                conn.commit()
                conn.close()
                # Trabajo empezado en el móvil (borrador): un operario solo avisa, no lo guarda
                if not operario and (request.form.get('borrador') or '').strip():
                    pendientes_nucleo.guardar_borrador(nuevo_id, request.form.get('borrador'), request.form.get('momento'))
                usuarios.auditar("pendientes", "crear", titulo,
                                 cambios=usuarios.diferencias({}, foto_pendiente(self._lector, nuevo_id), ETIQ_PENDIENTE))

                print("✅ Pendiente guardado OK")
                self.pendiente_actualizado.emit()
                return jsonify({"status": "ok"})
            except Exception as e:
                print(f"!!! ERROR AGREGAR PENDIENTE: {e}")
                return _error_interno()

        # --- MANTPRO OPERARIOS (tablet de avisos, el quiosco del PC y de la web en una tablet) ---------------
        # La vincula y la abre un administrador (su token) y siempre está conectada: baja la lista de operarios (sin
        # contraseñas ni hashes), aquí se comprueba lo que se teclea y cada aviso va a nombre de quien lo puso.
        def _solo_admin():
            return jsonify({"status": "error", "error": "solo_admin",
                            "message": idiomas.t("api_solo_admin_tablet")}), 403

        @self.app.route('/api/quiosco/usuarios', methods=['GET'])
        @requiere_token
        def api_quiosco_usuarios():
            if not usuarios.es_admin(g.usuario_mantpro):
                return _solo_admin()
            return jsonify({"status": "ok", "usuarios": usuarios.usuarios_para_quiosco()})

        @self.app.route('/api/quiosco/comprobar', methods=['POST'])
        @requiere_token
        def api_quiosco_comprobar():
            """El PIN de un operario (para=avisar) o la contraseña de un administrador (para=cerrar) tecleados en la
            tablet. No crea sesión. Ni la contraseña ni el hash van a ningún registro."""
            if not usuarios.es_admin(g.usuario_mantpro):
                return _solo_admin()
            datos = _cuerpo_dict() or request.form
            para = _texto(datos, 'para')
            contrasena = _texto(datos, 'contrasena')
            try:
                usuario_id = int(datos.get('usuario_id') or 0)
            except (TypeError, ValueError):
                usuario_id = 0
            if para not in ('avisar', 'cerrar') or not contrasena:
                return jsonify({"status": "error", "message": idiomas.t("api_faltan_datos")}), 400
            login = _texto(datos, 'login').strip()
            candidatos = usuarios.candidatos_quiosco(para, usuario_id, login)
            # Límites propios de la tablet (no los del login), reservando el intento ANTES de comprobar (B31) y
            # antes de decir si quien se pide vale: así preguntar por usuarios cuesta intentos.
            tablet = usuarios.huella_token(_token_peticion())
            quien = ", ".join(u["login"] for u in candidatos) or login or str(usuario_id)

            def bloqueado(alcance, espera):
                return (jsonify({"status": "error", "ok": False, "error": "demasiados_intentos", "alcance": alcance,
                                 "message": idiomas.t("api_demasiados_intentos")}), 429,
                        {"Retry-After": str(espera)})
            bloquea_tablet = False
            if para == 'cerrar':
                limite, clave, alcance = QUIOSCO_CERRAR, tablet, "cerrar"      # uno, aunque haya varios admins
                espera, bloquea = limite.reservar(clave)
                if espera:
                    return bloqueado(alcance, espera)
            else:
                limite, alcance = QUIOSCO_USUARIO, "usuario"
                clave = f"{(candidatos[0]['login'] if candidatos else quien).lower()}|{tablet}"
                for a, lim, c in (("tablet", QUIOSCO_TABLET, tablet), (alcance, limite, clave)):
                    espera = lim.segundos_bloqueo(c)
                    if espera:
                        return bloqueado(a, espera)
                espera, bloquea = limite.reservar(clave)
                if espera:
                    return bloqueado(alcance, espera)
                espera, bloquea_tablet = QUIOSCO_TABLET.reservar(tablet)
                if espera:
                    return bloqueado("tablet", espera)
            conocido = None
            for u in candidatos:
                conocido = usuarios.autenticar(u["login"], contrasena)     # la misma comprobación que el login
                if conocido is not None:
                    break
            if not candidatos:
                usuarios.autenticar("", contrasena)     # hash falso: tarda lo mismo que un intento fallido
            if conocido is None:
                if bloquea or bloquea_tablet:
                    origen = seguridad.bloque_ip(request.remote_addr or "?")      # IPv6: su /64
                    usuarios.registrar_auditoria(
                        0, None, "bloquear",
                        (f"Usuario «{quien}» bloqueado {limite.bloqueo // 60} minutos desde la dirección {origen} por intentos fallidos"
                         if bloquea else "") + ("\n" if bloquea and bloquea_tablet else "") +
                        (f"Dirección {origen} bloqueada {QUIOSCO_TABLET.bloqueo // 60} minutos por intentos fallidos"
                         if bloquea_tablet else ""),
                        "seguridad", objeto=f"Inicio de sesión de «{quien}»", origen=f"📱 {origen}")
                if not candidatos:
                    return jsonify({"status": "error", "ok": False, "error": "sin_permiso",
                                    "message": idiomas.t("api_usuario_no_avisa" if para == 'avisar'
                                                         else "api_solo_admin_tablet")}), 403
                return jsonify({"status": "error", "ok": False, "error": "clave_incorrecta",
                                "message": idiomas.t("api_login_incorrecto")}), 401
            limite.acierto(clave)
            if para == 'avisar':
                QUIOSCO_TABLET.devolver(tablet, bloquea_tablet)
            # Como el login: en la nube, una contraseña de administrador más corta que el mínimo no vale
            if para == 'cerrar' and usuarios.politica_nube_activa() \
                    and usuarios.clave_corta(contrasena, usuarios.roles_de(conocido)):
                return jsonify({"status": "error", "ok": False, "error": "clave_corta_nube",
                                "message": idiomas.t("api_clave_corta_nube")}), 403
            return jsonify({"status": "ok", "ok": True, "usuario_id": conocido["id"], "nombre": conocido["nombre"]})

        @self.app.route('/api/quiosco/aviso', methods=['POST'])
        @requiere_token
        def api_quiosco_aviso():
            admin = g.usuario_mantpro
            if not usuarios.es_admin(admin):
                return _solo_admin()
            try:
                usuario_id = int(request.form.get('usuario_id') or 0)
            except (TypeError, ValueError):
                usuario_id = 0
            if usuario_id <= 0 and (request.form.get('usuario_id_uuid') or '').strip():
                # Quien avisa aún no ha llegado a esta base (usuario nuevo en el PC que todavía no ha subido a la
                # nube, o al revés): la tablet lo deja en su cola y lo reintenta, no lo descarta.
                return jsonify({"status": "error", "error": "usuario_no_sincronizado",
                                "message": idiomas.t("api_usuario_no_llegado")}), 409
            # Quien avisa tiene que seguir siendo un operario activo (pudo cambiar desde que la tablet bajó la
            # lista): si no, 403 y la tablet descarta el aviso, como las otras apps.
            trabajador = next(iter(usuarios.candidatos_quiosco("avisar", usuario_id)), None) if usuario_id > 0 else None
            if trabajador is None:
                return jsonify({"status": "error", "error": "sin_permiso",
                                "message": idiomas.t("api_usuario_no_avisa")}), 403
            titulo = pendientes_nucleo.recortar_texto(
                _sin_marcas(request.form.get('titulo') or '', trabajador).strip(), pendientes_nucleo.MAX_TITULO)
            if not titulo:
                return jsonify({"status": "error", "error": "titulo_obligatorio",
                                "message": idiomas.t("api_falta_titulo")}), 400
            detalles = pendientes_nucleo.recortar_texto(
                _sin_marcas(request.form.get('detalles') or '', trabajador), pendientes_nucleo.MAX_DETALLES)
            prioridad = request.form.get('prioridad')
            if prioridad not in pendientes_nucleo.PRIORIDADES:
                prioridad = 'Media'
            try:
                especialidad_id = int(request.form.get('especialidad_id') or 0) or None
                sede = int(request.form.get('sede_id') or 0) or None
                sede = _sede_pedida_viva(sede)
            except (TypeError, ValueError):
                especialidad_id, sede = None, None
            with self._cerrojo_alta_pendiente:
                # La tablet marca cada aviso con «[REF:…]» en los detalles. X-MantPro-Op solo evita repetirlo en
                # la misma base; si el PC lo aplicó, se perdió la respuesta y el reintento va por la nube (o al
                # revés), esta marca, que viaja con el pendiente, evita el duplicado (como /api/agregar_pendiente).
                ref = re.search(r"\[REF:([0-9A-Za-z_-]{1,40})\]", detalles)
                if ref:
                    conn = self._conn()
                    repetido = conn.execute(
                        "SELECT id FROM pendientes WHERE creado_por = ? AND detalles LIKE ? ESCAPE '\\'",
                        (trabajador["id"], _like_ref(ref.group(1)))).fetchone()
                    conn.close()
                    if repetido:
                        return jsonify({"status": "ok", "duplicado": True, "id": repetido[0]})
                fotos = self._procesar_galeria(request)
                usuarios.fijar_actor_peticion(trabajador, usuarios.dispositivo_de_token(_token_peticion()))
                try:
                    try:
                        nuevo = pendientes_nucleo.crear(self._lector, trabajador, titulo, detalles, None, prioridad,
                                                        especialidad_id, None, sede=sede, fotos=fotos,
                                                        conservar_ref=True)
                    except ValueError as e:
                        if str(e) != "sede_no_permitida":
                            raise
                        # La sede de la tablet no la ve quien avisa: a la suya (como MantPro Web)
                        nuevo = pendientes_nucleo.crear(self._lector, trabajador, titulo, detalles, None, prioridad,
                                                        especialidad_id, None, sede=None, fotos=fotos,
                                                        conservar_ref=True)
                except BaseException as e:
                    for nombre in fotos:                  # sin pendiente, sus fotos no deben quedarse huérfanas
                        try:
                            os.remove(os.path.join(self.carpeta_destino, nombre))
                        except OSError:
                            pass
                    if isinstance(e, ValueError):
                        return jsonify({"status": "error", "error": str(e), "message": str(e)}), 400
                    raise
                finally:
                    usuarios.fijar_actor_peticion(admin, usuarios.dispositivo_de_token(_token_peticion()))
            self.pendiente_actualizado.emit()
            return jsonify({"status": "ok", "id": nuevo})

        @self.app.route('/api/editar_pendiente', methods=['POST'])
        @requiere_token
        @resuelve_ref_pendiente(estricto=True)
        @requiere_sede("pendientes")
        @requiere_tecnico
        def api_editar_pendiente():
            en_papelera, conn = [], None
            try:
                id_p = request.form.get('id')
                if not _pendiente_es_suyo(id_p):
                    # asignado a otro técnico o de una especialidad que no tiene (p. ej. reasignado mientras el móvil
                    # estaba sin conexión): 403 = el móvil lo quita de su cola y avisa, no se queda reintentando
                    return _pendiente_de_otro()
                existe = None
                if id_p and id_canonico(id_p):          # sin id no hay pendiente que editar
                    con_e = self._conn()
                    try:
                        existe = con_e.execute("SELECT 1 FROM pendientes WHERE id=?", (int(id_p),)).fetchone()
                    finally:
                        con_e.close()
                if not existe:
                    # Ya se completó o se borró (p. ej. la edición esperaba en el móvil por ser demasiado grande
                    # para la nube): antes daba 200 sin guardar nada y el texto se perdía sin aviso. Con este
                    # código el móvil la quita de su cola y le enseña al técnico lo que no se ha guardado.
                    return _sin_pendiente()
                titulo = pendientes_nucleo.recortar_texto(_sin_marcas(request.form.get('titulo')),
                                                          pendientes_nucleo.MAX_TITULO)
                detalles = pendientes_nucleo.recortar_texto(_sin_marcas(request.form.get('detalles')),
                                                            pendientes_nucleo.MAX_DETALLES)
                prioridad = request.form.get('prioridad')
                if prioridad not in pendientes_nucleo.PRIORIDADES:
                    prioridad = None            # no se toca la que tenía

                # Gestión de foto nueva si la hubiera
                filename, ruta = self._procesar_foto(request, 'foto')
                filename_d, _ = self._procesar_foto(request, 'foto_despues')
                if filename:
                    detalles += f"\n[FOTO: {filename}]"
                if filename_d:
                    detalles += f"\n[FOTO_DESPUES: {filename_d}]"
                # Colección: las que ya tenía (vienen en los detalles) + las nuevas
                nuevas_galeria = self._procesar_galeria(request)
                detalles = con_fotos_galeria(detalles, fotos_galeria(detalles) + nuevas_galeria)
                con_o = self._conn()
                try:
                    fila_o = con_o.execute("SELECT detalles FROM pendientes WHERE id=?", (id_p,)).fetchone()
                finally:
                    con_o.close()
                original = (fila_o[0] if fila_o else "") or ""
                detalles = _segura(detalles, extra=[filename, filename_d, *nuevas_galeria, *fotos_nucleo.nombres_canonicos(original)],
                                   refs=fotos_nucleo.refs_en(original) + fotos_nucleo.refs_en(detalles))
                titulo = _segura(titulo, refs=fotos_nucleo.refs_en(titulo))

                antes = foto_pendiente(self._lector, id_p)
                conn = self._conn()
                c = conn.cursor()
                # Las fotos que la edición quita, a la papelera (antes de escribir nada en esta conexión)
                en_papelera = papelera.apuntar_fotos(g.usuario_mantpro, "pendiente", id_p, original, detalles)
                # Actualizamos título y detalles (y prioridad si el móvil la ha enviado)
                if prioridad:
                    c.execute('UPDATE pendientes SET titulo=?, detalles=?, prioridad=? WHERE id=?', (titulo, detalles, prioridad, id_p))
                else:
                    c.execute('UPDATE pendientes SET titulo=?, detalles=? WHERE id=?', (titulo, detalles, id_p))
                # Máquina del pendiente: se cambia si llega una que existe aquí y se quita si el
                # campo llega VACÍO («Sin máquina» en el móvil). Sin el campo (apps antiguas) o con
                # un id que no existe aquí, se deja la que tenía.
                maquina_raw = request.form.get('maquina_id')
                maquina_id = _maquina_valida(conn, maquina_raw)
                if _maquina_de_otra_sede(maquina_id):
                    conn.rollback(); conn.close()
                    self._descartar_fotos(en_papelera)
                    return _sede_no_permitida()
                if maquina_id is not None:
                    c.execute('UPDATE pendientes SET maquina_id=? WHERE id=?', (maquina_id, id_p))
                elif maquina_raw is not None and not maquina_raw.strip():
                    c.execute('UPDATE pendientes SET maquina_id=NULL WHERE id=?', (id_p,))
                # Fecha límite: solo la cambia un administrador (de otro se ignora). Sin el campo o con una no
                # válida no se toca; vacía la quita.
                if 'fecha_limite' in request.form and usuarios.es_admin(g.usuario_mantpro):
                    try:
                        limite = ordenes.fecha_limite_valida(request.form.get('fecha_limite'))
                        c.execute('UPDATE pendientes SET fecha_limite=? WHERE id=?', (limite, id_p))
                    except ValueError:
                        pass
                conn.commit()
                en_papelera = []          # guardado: ya no hay que deshacer nada
                conn.close()
                # Datos del trabajo empezado (materiales, tiempo...): el borrador nuevo sustituye al anterior
                if (request.form.get('borrador') or '').strip() \
                        and pendientes_nucleo.guardar_borrador(id_p, request.form.get('borrador'),
                                                              request.form.get('momento')):
                    # Al dejarlo en borrador, un pendiente sin asignar pasa a quien lo empezó (uno ya asignado, no)
                    con_asig = self._conn()
                    try:
                        con_asig.execute("UPDATE pendientes SET asignado_a=?, asignado_nombre=? WHERE id=? AND asignado_a IS NULL",
                                         (g.usuario_mantpro['id'], g.usuario_mantpro['nombre'], id_p))
                        con_asig.commit()
                    finally:
                        con_asig.close()
                usuarios.auditar("pendientes", "editar", titulo,
                                 cambios=usuarios.diferencias(antes, foto_pendiente(self._lector, id_p), ETIQ_PENDIENTE))

                self.pendiente_actualizado.emit()
                return jsonify({"status": "ok"})
            except Exception:
                self._descartar_fotos(en_papelera, conn)
                return _error_interno()

        @self.app.route('/api/estado_pendiente', methods=['POST'])
        @requiere_token
        @resuelve_ref_pendiente(estricto=True)
        @requiere_sede("pendientes")
        @requiere_tecnico
        def api_estado_pendiente():
            try:
                id_p = request.form.get('id')
                if not _pendiente_es_suyo(id_p):
                    return _pendiente_de_otro()

                if not id_p or not id_canonico(id_p):
                    return _sin_pendiente()
                try:
                    # la cola de un móvil: el motivo nunca se rechaza y gana el cambio más reciente
                    aplicado = ordenes.cambiar_estado(self._lector, g.usuario_mantpro, int(id_p),
                                                      request.form.get('estado'), request.form.get('motivo'),
                                                      request.form.get('momento'), estricto=False)
                except ValueError as e:
                    if str(e) == "estado_no_valido":
                        return jsonify({"status": "error", "error": "estado_no_valido",
                                        "message": idiomas.t("api_datos_no_validos")}), 400
                    if str(e) == "pendiente_de_otro":
                        return _pendiente_de_otro()
                    if str(e) == "no_encontrado":
                        return _sin_pendiente()
                    raise
                if not aplicado:
                    return jsonify({"status": "ok", "ignorado": True})
                self.pendiente_actualizado.emit()
                return jsonify({"status": "ok"})
            except Exception:
                return _error_interno()

        @self.app.route('/api/eliminar_pendiente', methods=['POST'])
        @requiere_token
        @resuelve_ref_pendiente(estricto=True)
        @requiere_sede("pendientes")
        @requiere_tecnico
        def api_eliminar_pendiente():
            # El borrado lo hace el núcleo (con el registro de cambios y la papelera, de donde se puede recuperar)
            try:
                try:
                    id_p = int(request.form.get('id'))
                except (TypeError, ValueError):
                    id_p = None
                conn = self._conn()
                try:
                    existe = id_p is not None and conn.execute("SELECT 1 FROM pendientes WHERE id=?", (id_p,)).fetchone()
                finally:
                    conn.close()
                if not existe and _uuid_sin_llegar():
                    return _sin_pendiente()
                if existe:           # ya borrado (un reintento de la cola del móvil): sigue siendo «ok», como antes
                    if not _pendiente_es_suyo(id_p):      # de otro técnico (p. ej. reasignado con el móvil sin conexión)
                        return _pendiente_de_otro()
                    try:
                        pendientes_nucleo.borrar(self._lector, g.usuario_mantpro, [id_p])
                    except ValueError as e:
                        if str(e) == "contrata_solo_admin":       # 403: el móvil lo quita de su cola, no lo reintenta
                            return jsonify({"status": "error", "error": "contrata_solo_admin",
                                            "message": idiomas.t("contrata_err_solo_admin_datos")}), 403
                        return _sede_no_permitida()
                self.pendiente_actualizado.emit()
                return jsonify({"status": "ok"})
            except Exception: return _error_interno()

        # --- PAPELERA (nucleo/papelera.py) ----------------------------------
        # El administrador ve y restaura todo; un técnico, lo que borró él. Almacén y operario, 403 (además de que
        # sus listas blancas no incluyen estas rutas). Eliminar, vaciar y los días, solo en el PC y la web.
        @self.app.route('/api/papelera', methods=['GET'])
        @requiere_token
        @requiere_tecnico
        def api_papelera():
            try:
                # «?fotos=1»: la app que sabe enseñar las fotos sueltas; las ya publicadas no las reciben
                return jsonify(papelera.listar_movil(self._lector, g.usuario_mantpro, request.args.get("fotos") == "1"))
            except Exception:
                return _error_interno("error")

        @self.app.route('/api/papelera/restaurar', methods=['POST'])
        @requiere_token
        @requiere_tecnico
        def api_papelera_restaurar():
            """{"uuids": [uuid o «id:N», ...]} -> {"resultados": [...]}. El resultado de cada uno no es un error HTTP
            (así la cola del móvil nunca se atasca)."""
            cuerpo = _cuerpo_dict()
            uuids, huellas = cuerpo.get("uuids"), cuerpo.get("huellas", {})
            if not isinstance(uuids, list) or not 0 < len(uuids) <= MAX_RESTAURAR \
                    or not all(isinstance(u, str) and _RE_REF_PAPELERA.fullmatch(u) for u in uuids) \
                    or not isinstance(huellas, dict):
                return jsonify({"status": "error", "error": "cuerpo_no_valido",
                                "message": idiomas.t("api_datos_no_validos")}), 400
            try:
                resultados = [{"uuid": u, **papelera.restaurar_uno(self._lector, g.usuario_mantpro, u, huellas.get(u))} for u in uuids]
            except Exception:
                return _error_interno()
            if any(r["resultado"] == "restaurado" for r in resultados):
                self.pendiente_actualizado.emit()
            return jsonify({"status": "ok", "resultados": resultados})

        # ==========================================
        # --- NUEVAS RUTAS PARA EL MÓVIL ---
        # ==========================================

        @self.app.route('/api/dashboard', methods=['GET'])
        @requiere_token
        def api_dashboard():
            try:
                conn = self._conn()
                c = conn.cursor()
                u = g.usuario_mantpro
                donde_sede = sedes.condicion(_filtro_sede())
                # 1. Pendientes y 3. avisos: los que ve el usuario (igual que las listas); almacén, ninguno
                n_pendientes = len(pendientes_nucleo.visibles(self._lector.obtener_pendientes(sede=_filtro_sede()), u))
                n_avisos_total = len(avisos_nucleo.visibles(self._lector.obtener_avisos(sede=_filtro_sede()), u))

                # 2. Registros del mes actual: un técnico cuenta solo los suyos; almacén, ninguno
                mes_actual = datetime.now().strftime("%Y-%m")
                filtro_autor, params_autor = _filtro_autor()
                if usuarios.puede_hacer_trabajos(u):
                    c.execute("SELECT COUNT(*) FROM tareas WHERE fecha LIKE ? AND " + donde_sede + filtro_autor,
                              (f"{mes_actual}%", *params_autor))
                    n_mes = c.fetchone()[0]
                else:
                    n_mes = 0

                conn.close()
                return jsonify({
                    "pendientes": n_pendientes,
                    "registros_mes": n_mes,
                    "avisos_total": n_avisos_total
                })
            except Exception: return _error_interno("error")

        def _filtro_autor(maquina_id=None):
            """(texto SQL, parámetros) para limitar una consulta de «tareas» a lo que el usuario ve en el Historial:
            nada para un administrador; sus trabajos para un técnico (y, en solo lectura, todos los de la máquina
            [maquina_id], la ficha de la máquina del móvil). Los antiguos sin autor son solo del administrador."""
            quien = trabajos_nucleo.solo_de(g.usuario_mantpro)
            if quien is None:
                return "", []
            if maquina_id is not None:
                return " AND (usuario_id = ? OR maquina_id = ?)", [quien, maquina_id]
            return " AND usuario_id = ?", [quien]

        def _trabajo_es_suyo(id_t):
            """False si el trabajo [id_t] existe pero el usuario de la petición no puede modificarlo (un técnico solo
            toca los suyos). Si no existe, True (lo resuelve cada ruta como siempre)."""
            if not id_canonico(id_t):
                return False                    # «17.0» lo encontraría SQLite: no se da por inexistente
            try:
                fila = self._lector.obtener_tarea_por_id(int(id_t))
            except (TypeError, ValueError):
                return True
            return fila is None or trabajos_nucleo.puede_modificar(g.usuario_mantpro, fila)

        def _sin_permiso_trabajo():
            return jsonify({"status": "error", "error": "sin_permiso",
                            "message": idiomas.t("api_solo_tus_trabajos")}), 403

        @self.app.route('/api/historial', methods=['GET'])
        @requiere_token
        @requiere_tecnico
        def api_historial():
            try:
                query = request.args.get('q', '').lower()
                # Paginación: 'page' empieza en 0, 'limit' registros por página (por defecto 50)
                try:
                    page = max(0, int(request.args.get('page', 0)))
                except (TypeError, ValueError):
                    page = 0
                try:
                    limit = int(request.args.get('limit', 50))
                except (TypeError, ValueError):
                    limit = 50
                limit = max(1, min(limit, 200))
                offset = page * limit

                conn = self._conn()
                c = conn.cursor()

                mes = request.args.get('mes', '')
                # Solo los de las sedes del técnico (o la pedida con ?sede=)
                sql = ("SELECT id, fecha, descripcion, tags, COALESCE(usuario_nombre,''), maquina_id, sede_id FROM tareas WHERE "
                       + sedes.condicion(_filtro_sede()))
                params = []
                # Un técnico solo ve sus trabajos; con ?maquina=<id>, todos los de esa máquina (solo lectura)
                try:
                    de_maquina = int(request.args.get('maquina') or 0) or None
                except (TypeError, ValueError):
                    de_maquina = None
                if de_maquina is not None:
                    sql += " AND maquina_id = ?"
                    params.append(de_maquina)
                # ?con_maquina=1: todos los trabajos con máquina de las sedes del usuario, sin filtro de autor
                # (mismo criterio de solo lectura que ?maquina=<id>, para todas las máquinas). Manda ?maquina.
                con_maquina = de_maquina is None and request.args.get('con_maquina') == '1'
                if con_maquina:
                    sql += " AND maquina_id IS NOT NULL"
                else:
                    filtro_autor, params_autor = _filtro_autor(de_maquina)
                    sql += filtro_autor
                    params.extend(params_autor)

                if query:
                    sql += " AND (descripcion LIKE ? OR tags LIKE ?)"
                    p_query = f"%{query}%"
                    params.extend([p_query, p_query])

                if mes:
                    sql += " AND fecha LIKE ?"
                    params.append(f"{mes}%")

                sql += " ORDER BY fecha DESC, id DESC LIMIT ? OFFSET ?"
                params.extend([limit + 1, offset])

                c.execute(sql, params)
                filas = c.fetchall()
                hay_mas = len(filas) > limit
                filas = filas[:limit]
                nombres_maquinas = {m["id"]: m["nombre"] for m in maquinas.listar_maquinas()}
                listas = checklists.resultados_de([r[0] for r in filas])
                usados = consumos.materiales_de_trabajos([r[0] for r in filas])
                tiempos = mano_obra.tiempos_de([r[0] for r in filas])
                de_firmas = firmas.de_trabajos(self._lector, [r[0] for r in filas])
                de_contrata = contratas.de_tareas([r[0] for r in filas])
                # Procesamos para extraer nombre de foto si existe
                resultados = []
                for r in filas:
                    partes = fotos_nucleo.partes_movil(r[2])     # nombres de sus fotos y texto limpio para el móvil

                    maquina_id = r[5] if len(r) > 5 else None
                    sin_datos_contrata = contratas.quitar_datos_de_contrata(de_contrata.get(r[0]) or {})
                    resultados.append({
                        "sede_id": sedes.efectiva(r[6]),
                        "id": r[0],
                        "fecha": r[1],
                        **partes,          # «raw_desc» hace falta para editar
                        "tags": r[3],
                        "usuario": r[4] if len(r) > 4 else "",
                        "maquina_id": maquina_id,
                        "maquina_nombre": nombres_maquinas.get(maquina_id, "") if maquina_id else "",
                        # Solo la contrata (id y nombre): el importe y la factura nunca salen hacia el móvil
                        "contrata_id": sin_datos_contrata.get("contrata_id"),
                        "contrata_nombre": sin_datos_contrata.get("contrata_nombre") or "",
                        "checklist": listas.get(r[0]),
                        "materiales": [{"material_id": m["material_id"], "codigo": m["codigo"], "nombre": m["nombre"],
                                        "unidad": m["unidad"], "cantidad": m["cantidad"]} for m in usados.get(r[0], [])],
                        "minutos_trabajo": (tiempos.get(r[0]) or {}).get("minutos"),
                        "personas": (tiempos.get(r[0]) or {}).get("personas", 1),
                        "firma": (de_firmas.get(r[0]) or {}).get("firma"),
                        "firma_nombre": (de_firmas.get(r[0]) or {}).get("nombre", ""),
                        "firma_motivo": (de_firmas.get(r[0]) or {}).get("motivo", "")
                    })
                conn.close()
                return jsonify({"items": resultados, "has_more": hay_mas, "page": page,
                                **({"con_maquina": True} if con_maquina else {})})
            except Exception: return _error_interno("error")

        # ---------------------------------------------------------
        # 1. API AVISOS (Lógica corregida: Acepta retrasos)
        # ---------------------------------------------------------
        @self.app.route('/api/avisos', methods=['GET'])
        @requiere_token
        def api_avisos():
            try:
                conn = self._conn()
                c = conn.cursor()
                u = g.usuario_mantpro
                # Cada trabajador ve sus avisos asignados más los que todavía
                # no están asignados a nadie y, de esos, solo los que no
                # tienen especialidad o coinciden con la suya. Los asignados
                # a otro técnico, o restringidos a otra especialidad, no se
                # le muestran. El admin los ve todos.
                if usuarios.es_admin(u):
                    c.execute("SELECT id, titulo, fecha_inicio, frecuencia, duracion_dias, ultima_completada, "
                              "asignado_a, COALESCE(asignado_nombre,''), especialidad_id FROM avisos_recurrentes")
                    raw_avisos = c.fetchall()
                elif not usuarios.puede_hacer_trabajos(u):
                    raw_avisos = []            # p. ej. un usuario solo de almacén: no ve ningún aviso
                else:
                    especialidades_u = u.get('especialidad_ids') or []
                    interrogantes = ", ".join("?" * len(especialidades_u))
                    condicion_especialidad = (
                        f"especialidad_id IS NULL OR especialidad_id IN ({interrogantes})"
                        if especialidades_u else "especialidad_id IS NULL")
                    c.execute("SELECT id, titulo, fecha_inicio, frecuencia, duracion_dias, ultima_completada, "
                              "asignado_a, COALESCE(asignado_nombre,''), especialidad_id FROM avisos_recurrentes "
                              f"WHERE asignado_a = ? OR (asignado_a IS NULL AND ({condicion_especialidad}))",
                              (u['id'], *especialidades_u))
                    raw_avisos = c.fetchall()
                # Solo los de las sedes del técnico; cada uno lleva su sede
                sede_de_aviso = dict(c.execute("SELECT id, sede_id FROM avisos_recurrentes").fetchall())
                maquina_de_aviso = dict(c.execute("SELECT id, maquina_id FROM avisos_recurrentes "
                                                  "WHERE maquina_id IS NOT NULL").fetchall())
                filtro = _filtro_sede()
                raw_avisos = [a for a in raw_avisos if sedes.de_la_sede(sede_de_aviso.get(a[0]), filtro)]
                conn.close()

                rutas_maquinas = maquinas.mapa_rutas_completas() if maquina_de_aviso else {}
                lista_procesada = []
                con_lista = checklists.checklists_de("aviso")
                por_contador = contadores.estados_avisos()
                habituales = avisos_nucleo.contratas_habituales()      # solo id y nombre: nunca importes
                for aid, tit, finicio, freq, dur, ult, asignado_a, asignado_nombre, especialidad_id in raw_avisos:
                    ciclo = avisos_nucleo.ciclo_movil(finicio, freq, dur, ult)
                    if ciclo is None: continue
                    estado, color_code, rango = ciclo["estado"], ciclo["color"], ciclo["rango"]
                    # Preventivo por contador: toca lo que antes llegue (o solo
                    # el contador, si no tiene límite por fecha)
                    info_contador = por_contador.get(aid)
                    if info_contador:
                        if estado != "OK":
                            estado = info_contador["estado"] if info_contador["solo_contador"] else contadores.peor(estado, info_contador["estado"])
                            color_code = {"ATRASADO": "red", "PENDIENTE": "orange"}.get(estado, "blue")
                        texto_c = contadores.texto_proximo(info_contador, idiomas.t("lbl_ahora"), idiomas.t("lbl_sin_lecturas"))
                        rango = texto_c if info_contador["solo_contador"] else f"{texto_c} · {rango}"

                    lista_procesada.append({
                        "id": aid,
                        "titulo": tit,
                        "frecuencia": ciclo["frecuencia"],
                        "rango": rango,
                        "estado": estado,
                        "color": color_code,
                        "raw_inicio": ciclo["raw_inicio"],
                        "raw_fin": ciclo["raw_fin"],
                        # Datos "crudos" del aviso (fecha de inicio original, duración y última
                        # completada) para que el móvil pueda recalcular el ciclo por su cuenta
                        # con la fecha del propio teléfono, aunque lleve meses sin sincronizar.
                        "fecha_inicio_raw": ciclo["fecha_inicio_raw"],
                        "sede_id": sedes.efectiva(sede_de_aviso.get(aid)),
                        # Máquina del aviso (campos nuevos: las apps antiguas los ignoran) y su ruta «Padre > Hija»
                        "maquina_id": maquina_de_aviso.get(aid),
                        "maquina": rutas_maquinas.get(maquina_de_aviso.get(aid), ""),
                        # Contrata habitual («A cargo de»): sale elegida al completarlo en el móvil
                        "contrata_id": habituales.get(aid, {}).get("id"),
                        "contrata_nombre": habituales.get(aid, {}).get("nombre", ""),
                        "duracion_dias": dur,
                        "ultima_completada": ciclo["ultima_completada"],
                        "asignado_a": asignado_a,
                        "asignado": asignado_nombre or "",
                        "checklist_id": con_lista.get(aid),
                        # Preventivo por contador: lo justo para que el móvil
                        # lo recalcule con las lecturas que apunte sin conexión
                        "contador": ({k: info_contador[k] for k in (
                            "contador_id", "contador", "unidad", "maquina_id", "maquina", "cada", "antelacion",
                            "solo_contador", "actual", "fecha_actual", "proximo", "estimada")}
                            if info_contador else None),
                    })

                return jsonify(lista_procesada)
            except Exception: return _error_interno("error")

        # ---------------------------------------------------------
        # 2. API COMPLETAR (Anti-Duplicados)
        # ---------------------------------------------------------
        @self.app.route('/api/completar_aviso', methods=['POST'])
        @requiere_token
        @requiere_sede("avisos_recurrentes")
        @requiere_tecnico
        def api_completar_aviso():
            # Lo hace el núcleo, igual que el PC y MantPro Web, en modo tolerante (lo que llega de la cola del móvil
            # no se puede quedar atascado). Anti-duplicados: si el preventivo de ese día ya está en el historial (un
            # reintento), no se repite ni se vuelven a descontar los repuestos.
            try:
                try:
                    id_aviso = int(request.form.get('id') or "")
                except ValueError:
                    return jsonify({"status": "error", "message": idiomas.t("api_falta_id")}), 400
                try:
                    materiales = json.loads(request.form.get('materiales') or "[]")
                except (ValueError, TypeError):
                    materiales = []
                materiales = materiales if isinstance(materiales, list) else []
                minutos_txt = (request.form.get('minutos_trabajo') or "").strip()
                try:
                    personas = int(request.form.get('personas') or 1)
                except ValueError:
                    personas = 1
                lista = checklists.normalizar_items(request.form.get('checklist', ''))
                lectura = request.form.get('lectura')
                # De otro técnico o libre de otra especialidad: no lo completa (antes de guardar la firma)
                if avisos_nucleo.fuera_de_su_bolsa(self._lector, g.usuario_mantpro, id_aviso,
                                                 request.form.get('fecha_custom'), _autor_generico()):
                    return _pendiente_de_otro()
                firma_f, firma_n, firma_m = self._procesar_firma(request)
                sin_autor = _autor_generico()
                ultima_antes = 0
                if sin_autor:
                    con_ult = self._conn()
                    try:
                        ultima_antes = con_ult.execute("SELECT COALESCE(MAX(id), 0) FROM tareas").fetchone()[0]
                    finally:
                        con_ult.close()
                # El título, con el mismo tope y sin marcas de foto, como en las demás rutas de los móviles
                titulo = pendientes_nucleo.recortar_texto(_sin_marcas(request.form.get('titulo') or "Sin Título"),
                                                          pendientes_nucleo.MAX_TITULO)
                tarea_nueva = avisos_nucleo.completar(
                    self._lector, g.usuario_mantpro, id_aviso, fecha=request.form.get('fecha_custom') or None,
                    lista=(lista, request.form.get('checklist_plantilla', '')) if lista else None,
                    valor_lectura=contadores.numero_api(lectura) if lectura else None,
                    repuestos=materiales,
                    minutos=self._leer_minutos(minutos_txt), personas=personas,
                    titulo=titulo, lectura_fecha=request.form.get('lectura_fecha') or None,
                    lectura_uid=request.form.get('lectura_uid') or None, origen="movil", estricto=False,
                    # Contrata externa que lo hizo (solo su id: importe, factura y adjuntos no vienen del móvil)
                    contrata_id=_contrata_pedida(),
                    firma=firma_f or None, firma_nombre=firma_n, firma_motivo=firma_m, sin_autor=sin_autor)
                if sin_autor and tarea_nueva > ultima_antes:      # un reintento reutiliza el trabajo ya creado: no se vuelve a apuntar
                    _auditar_autor_generico(titulo, tarea_nueva)
                if materiales:
                    self.stock_actualizado.emit()
                self.pendiente_actualizado.emit()
                return jsonify({"status": "ok"})
            except Exception as e:
                print(f"Error completar_aviso: {e}")
                return _error_interno()

        @self.app.route('/api/foto/<path:filename>')
        def serve_foto(filename):
            # Por HTTPS hace falta el token, como en el resto de la API. Por
            # HTTP se sigue sirviendo sin él para las versiones anteriores de
            # las apps (que piden algunas fotos sin token) hasta quitar HTTP.
            # Con un usuario válido (también por HTTP) solo se sirven las fotos que ve.
            usuario = _usuario_peticion(request.is_secure)
            # Un token que llega y no vale es 401 también por HTTP; sin token por HTTP (apps antiguas en la red local) se sirve
            if usuario is None and (request.is_secure or _token_peticion()):
                return jsonify({"status": "error", "error": "token_invalido"}), 401
            try:
                # Con sesión, solo las fotos que ve el usuario; si no, 404 igual que un fichero que no existe
                if usuario is not None and not fotos_nucleo.visible_para(self._lector, usuario, filename):
                    raise FileNotFoundError(filename)
                return enviar_en_claro(self.carpeta_destino, filename)
            except Exception as e:
                print(f"Foto no servida ({filename}): {e}")
                return "No encontrado", 404

        @self.app.route('/api/documentos', methods=['GET'])
        @requiere_token
        def api_documentos():
            """Los manuales y planos de las máquinas que ve el usuario (solo los datos: el fichero, en
            /api/documento/<fichero>). El móvil no sube documentos."""
            try:
                docs = documentos.todos(self.db_path, sedes.permitidas(g.usuario_mantpro))
                return jsonify({"documentos": [
                    {"uuid": d["uuid"], "maquina_id": d["maquina_id"], "titulo": d["titulo"], "fichero": d["fichero"],
                     "tipo": d["tipo"], "tamano": d["tamano"], "sha256": d["sha256"], "creado": d["creado"]} for d in docs]})
            except Exception:
                return _error_interno("error")

        @self.app.route('/api/documento/<fichero>', methods=['GET'])
        @requiere_token
        def api_documento(fichero):
            """El fichero de un documento: siempre con token (también por HTTP), 404 si no existe o el nombre no es
            de un documento, 403 si es de una máquina de una sede que el usuario no ve."""
            if not documentos.AlmacenLocal.nombre_valido(fichero):
                return jsonify({"status": "error", "error": "no_encontrado"}), 404
            doc = documentos.por_fichero(self.db_path, fichero)
            if doc is None or not self.almacen_documentos.existe(fichero):
                return jsonify({"status": "error", "error": "no_encontrado"}), 404
            if not documentos.visible_para(doc, sedes.permitidas(g.usuario_mantpro)):
                return jsonify({"status": "error", "error": "sin_permiso",
                                "message": idiomas.t("api_sin_permiso_trabajos")}), 403
            tipo = "application/pdf" if doc["tipo"] == "pdf" else {
                ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"}[os.path.splitext(fichero)[1]]
            respuesta = enviar_en_claro(self.almacen_documentos.carpeta, fichero, mimetype=tipo)
            respuesta.headers["X-Content-Type-Options"] = "nosniff"     # que el navegador no «adivine» otro tipo
            return respuesta

        @self.app.route('/api/historial_todo', methods=['GET'])
        @requiere_token
        @requiere_tecnico
        def api_historial_todo():
            # Versión ligera y SIN LIMIT, usada solo por la herramienta de "reenviar fotos"
            # del móvil para poder revisar TODO el histórico, no solo los últimos 50.
            try:
                conn = self._conn()
                c = conn.cursor()
                filtro_autor, params_autor = _filtro_autor()
                c.execute("SELECT id, descripcion FROM tareas WHERE " + sedes.condicion(sedes.permitidas(g.usuario_mantpro))
                          + filtro_autor + " ORDER BY fecha DESC, id DESC", params_autor)
                resultados = []
                for id_t, desc in c.fetchall():
                    foto = None
                    m = re.search(r"\[FOTO:\s*(.*?)\]", desc)
                    if m: foto = m.group(1).split("]")[0].strip()
                    foto_d = None
                    m_d = re.search(r"\[FOTO_DESPUES:\s*(.*?)\]", desc)
                    if m_d: foto_d = m_d.group(1).split("]")[0].strip()
                    resultados.append({"id": id_t, "foto": foto, "foto_d": foto_d, "fotos": fotos_galeria(desc)})
                conn.close()
                return jsonify(resultados)
            except Exception: return _error_interno("error")

        @self.app.route('/api/editar_historial', methods=['POST'])
        @requiere_token
        @requiere_sede("tareas")
        @requiere_tecnico
        def api_editar_historial():
            en_papelera, conn = [], None
            try:
                id_t = request.form.get('id')
                if not _trabajo_es_suyo(id_t):
                    return _sin_permiso_trabajo()        # 403: el móvil lo quita de su cola y avisa
                # Ya viene formateada desde el móvil (sin tags FOTO), con el título en la primera línea: caben los dos topes
                desc_final = pendientes_nucleo.recortar_texto(
                    _sin_marcas(request.form.get('detalles')),
                    pendientes_nucleo.MAX_TITULO + 1 + pendientes_nucleo.MAX_DETALLES)
                tags = pendientes_nucleo.recortar_texto(request.form.get('tags'), pendientes_nucleo.MAX_TAGS)
                antes_auditoria = foto_tarea(self._lector, id_t)

                conn = self._conn()
                c = conn.cursor()

                # Recuperamos la descripción actual para no perder fotos que no se reenvían en esta edición
                c.execute("SELECT descripcion FROM tareas WHERE id=?", (id_t,))
                row = c.fetchone()
                desc_actual = row[0] if row else ""

                m_actual = re.search(r"\[FOTO:\s*(.*?)\]", desc_actual)
                foto_actual = m_actual.group(1).strip() if m_actual else None
                m_actual_d = re.search(r"\[FOTO_DESPUES:\s*(.*?)\]", desc_actual)
                foto_actual_d = m_actual_d.group(1).strip() if m_actual_d else None

                # Si envían foto nueva, procesarla; si no, mantenemos la que ya había en BD
                filename, ruta = self._procesar_foto(request, 'foto')
                filename_d, _ = self._procesar_foto(request, 'foto_despues')

                foto_final = filename if filename else foto_actual
                foto_final_d = filename_d if filename_d else foto_actual_d

                if foto_final:
                    desc_final += f"\n[FOTO: {foto_final}]"
                if foto_final_d:
                    desc_final += f"\n[FOTO_DESPUES: {foto_final_d}]"

                # Colección: el móvil manda qué fotos ya existentes conserva (en
                # su orden) y las nuevas como ficheros. Una app antigua que no
                # mande la lista conserva todas las que ya había.
                galeria_actual = fotos_galeria(desc_actual)
                if 'fotos_extra_mantener' in request.form:
                    pedidas = [n.strip() for n in request.form.get('fotos_extra_mantener', '').split(',') if n.strip()]
                    mantener = [n for n in pedidas if n in galeria_actual]
                else:
                    mantener = galeria_actual
                nuevas_galeria = self._procesar_galeria(request)
                desc_final = con_fotos_galeria(desc_final, mantener + nuevas_galeria)
                desc_final = _segura(desc_final, extra=[filename, filename_d, *nuevas_galeria, *fotos_nucleo.nombres_canonicos(desc_actual)],
                                     refs=fotos_nucleo.refs_en(desc_actual) + fotos_nucleo.refs_en(request.form.get('detalles') or ""))

                en_papelera = papelera.apuntar_fotos(g.usuario_mantpro, "trabajo", id_t, desc_actual, desc_final)
                # Máquina: vacía la quita; una que no existe o de una sede que no ve se ignora (el resto se aplica)
                maquina_raw = request.form.get('maquina_id')
                maquina_id = _maquina_valida(conn, maquina_raw)
                if maquina_raw == "" or (maquina_id is not None and not _maquina_de_otra_sede(maquina_id)):
                    c.execute("UPDATE tareas SET descripcion=?, tags=?, maquina_id=? WHERE id=?", (desc_final, tags, maquina_id, id_t))
                else:
                    c.execute("UPDATE tareas SET descripcion=?, tags=? WHERE id=?", (desc_final, tags, id_t))
                conn.commit()
                en_papelera = []          # guardado: ya no hay que deshacer nada
                # Repuestos usados corregidos en el móvil: el stock se ajusta por la diferencia
                if 'materiales' in request.form:
                    try:
                        nuevos = json.loads(request.form.get('materiales') or '[]')
                    except (ValueError, TypeError):
                        nuevos = None
                    if isinstance(nuevos, list):
                        # Los nuevos, solo de almacenes que ve; los que el trabajo ya tenía se pueden corregir (como
                        # trabajos.editar en el núcleo)
                        ya = {m["material_id"] for m in consumos.materiales_de_trabajo(int(id_t))}
                        nuevos = pendientes_nucleo.repuestos_tolerantes(nuevos, g.usuario_mantpro, ya)
                        # M20: los de un almacén que no ve se quedan como estaban (sin rechazar: es la cola del móvil)
                        nuevos = pendientes_nucleo.fijar_ajenos(int(id_t), nuevos, g.usuario_mantpro, estricto=False)
                    if isinstance(nuevos, list) and consumos.corregir_consumo(
                            int(id_t), nuevos, g.usuario_mantpro['id'], g.usuario_mantpro['nombre'],
                            (desc_final or "").split("\n")[0]):
                        self.stock_actualizado.emit()
                self._tiempo_trabajo(request, int(id_t), registrar=True)
                _aplicar_contrata_movil(int(id_t), _contrata_pedida(), registrar=True)
                despues = foto_tarea(self._lector, id_t)
                usuarios.auditar("trabajos", "editar", (despues.get("descripcion") or "").split("\n")[0],
                                 cambios=usuarios.diferencias(antes_auditoria, despues, ETIQ_TAREA), objeto_id=int(id_t))
                conn.close()

                self.pendiente_actualizado.emit() # Para refrescar la UI de escritorio
                return jsonify({"status": "ok"})
            except Exception:
                self._descartar_fotos(en_papelera, conn)
                return _error_interno()

        @self.app.route('/api/restaurar_foto', methods=['POST'])
        @requiere_token
        @requiere_sede("tareas")      # un trabajo suyo de una sede a la que ya no tiene acceso tampoco vale
        @requiere_tecnico
        def api_restaurar_foto():
            en_papelera, conn = [], None
            # Endpoint de reparación manual: sube una foto (antes o después) para un registro
            # existente SIN tocar el resto de la descripción ni la otra foto.
            try:
                id_t = request.form.get('id')
                if not _trabajo_es_suyo(id_t):
                    return _sin_permiso_trabajo()
                tipo = request.form.get('tipo')  # 'antes', 'despues' o 'galeria'
                key = {'antes': 'foto', 'galeria': 'foto_galeria'}.get(tipo, 'foto_despues')

                filename, ruta = self._procesar_foto(request, key, solo_imagen=(tipo != 'galeria'))
                if not filename:
                    return jsonify({"status": "error", "message": idiomas.t("api_sin_archivo")}), 400

                conn = self._conn()
                c = conn.cursor()
                c.execute("SELECT descripcion FROM tareas WHERE id=?", (id_t,))
                row = c.fetchone()
                if not row:
                    conn.close()
                    return jsonify({"status": "error", "message": idiomas.t("api_registro_no_encontrado")}), 404
                desc = anterior = row[0]

                if tipo == 'galeria':
                    # 'nombre' es el fichero que falta en el PC: se sustituye
                    # en la colección por el que se acaba de recibir.
                    original = (request.form.get('nombre') or '').strip()
                    galeria = fotos_galeria(desc)
                    galeria = [filename if n == original else n for n in galeria] if original in galeria else galeria + [filename]
                    desc = con_fotos_galeria(desc, galeria)
                elif tipo == 'antes':
                    if re.search(r"\[FOTO:\s*.*?\]", desc):
                        desc = re.sub(r"\[FOTO:\s*.*?\]", f"[FOTO: {filename}]", desc, count=1)
                    else:
                        desc += f"\n[FOTO: {filename}]"
                else:
                    if re.search(r"\[FOTO_DESPUES:\s*.*?\]", desc):
                        desc = re.sub(r"\[FOTO_DESPUES:\s*.*?\]", f"[FOTO_DESPUES: {filename}]", desc, count=1)
                    else:
                        desc += f"\n[FOTO_DESPUES: {filename}]"

                # Se llega aquí porque falta una foto: solo va a la papelera la que sí esté en la carpeta
                en_papelera = papelera.apuntar_fotos(
                    g.usuario_mantpro, "trabajo", id_t, anterior, desc,
                    solo=lambda n: os.path.isfile(os.path.join(self.carpeta_destino, n)))
                c.execute("UPDATE tareas SET descripcion=? WHERE id=?", (desc, id_t))
                conn.commit()
                en_papelera = []          # guardado: ya no hay que deshacer nada
                conn.close()

                self.pendiente_actualizado.emit()
                return jsonify({"status": "ok", "filename": filename})
            except Exception:
                self._descartar_fotos(en_papelera, conn)
                return _error_interno()

        @self.app.route('/api/descompletar_aviso', methods=['POST'])
        @requiere_token
        @requiere_sede("avisos_recurrentes")
        @requiere_tecnico
        def api_descompletar_aviso():
            # Lo hace el núcleo, igual que desmarcar la casilla en el PC y en MantPro Web
            try:
                try:
                    avisos_nucleo.descompletar(self._lector, g.usuario_mantpro, int(request.form.get('id') or ""),
                                               estricto=False)
                except ValueError as e:
                    # Con datos de contrata (importe, factura o adjuntos) solo lo deshace un administrador: 403, que
                    # el móvil da por terminado (avisa y lo quita de su cola) en vez de creer que se ha deshecho
                    if str(e) == "contrata_solo_admin":
                        return jsonify({"status": "error", "error": "contrata_solo_admin",
                                        "message": idiomas.t("contrata_err_solo_admin_datos")}), 403
                    if str(e) == "solo_tus_trabajos":      # el trabajo lo hizo otro: 403, el móvil lo quita de su cola y avisa
                        return _sin_permiso_trabajo()
                    # cualquier otro: ya no existe, no hay nada que deshacer
                self.pendiente_actualizado.emit()
                return jsonify({"status": "ok"})
            except Exception:
                return _error_interno()

        @self.app.route('/api/revertir_pendiente', methods=['POST'])
        @requiere_token
        @requiere_sede("tareas")
        @requiere_tecnico
        def api_revertir_pendiente():
            # Deshace la finalización de un trabajo: lo saca del historial y lo
            # vuelve a poner en Pendientes. Mismo comportamiento que el PC.
            try:
                usuario = g.usuario_mantpro
                id_t = request.form.get('id')
                # Lo hace el núcleo, igual que el PC y MantPro Web
                try:
                    trabajos_nucleo.revertir(self._lector, usuario, int(id_t))
                except (TypeError, ValueError) as e:
                    if str(e) == "solo_tus_trabajos":
                        return jsonify({"status": "error", "error": "sin_permiso",
                                        "message": idiomas.t("api_solo_tus_trabajos")}), 403
                    if str(e) == "contrata_solo_admin":       # 403: el móvil lo quita de su cola, no lo reintenta
                        return jsonify({"status": "error", "error": "contrata_solo_admin",
                                        "message": idiomas.t("contrata_err_solo_admin_datos")}), 403
                    if str(e) == "no_guardado":
                        return jsonify({"status": "error", "message": idiomas.t("api_no_revertir")}), 500
                    return jsonify({"status": "error", "message": idiomas.t("api_registro_no_encontrado")}), 404

                self.pendiente_actualizado.emit()
                return jsonify({"status": "ok"})
            except Exception:
                return _error_interno()

        # --- API DE STOCK (app MantPro Stock) ------------------------------
        # Lectura: cualquier usuario autenticado. Alta/edición/movimientos:
        # solo admin o rol "almacen" (usuarios.puede_gestionar_almacen).
        def requiere_almacen(func):
            from functools import wraps

            @wraps(func)
            def envoltorio(*args, **kwargs):
                if not usuarios.puede_gestionar_almacen(g.usuario_mantpro):
                    return jsonify({
                        "status": "error", "error": "sin_permiso",
                        "message": idiomas.t("api_sin_permiso_almacen")
                    }), 403
                return func(*args, **kwargs)
            return envoltorio

        def _almacen_peticion():
            """[almacén] pedido con ?almacen=<id> (o el campo almacen_id del formulario). Sin él, el
            principal: una app que aún no sabe de almacenes ve lo de siempre y nunca los mezcla.
            Si el técnico no ve ese almacén (no es de sus sedes), [] (nada)."""
            valor = request.args.get('almacen') or request.form.get('almacen_id')
            if valor == "todos":   # los de todos los almacenes que ve (repuestos usados en la app MantPro)
                return sorted(_almacenes_permitidos())
            try:
                elegido = almacenes.efectivo(int(valor)) if valor else almacenes.principal_id()
            except (TypeError, ValueError):
                elegido = almacenes.principal_id()
            return [elegido] if elegido in _almacenes_permitidos() else []

        def _seccion_pedida(datos, almacen_id):
            """La sección pedida (seccion_id o, sin ella, la implícita de balda_id) si está en el almacén de destino
            [almacen_id], que ya es uno de los que ve el usuario; si no, None: se ignora sin rechazar la petición (la
            cola del móvil no se atasca) y no se crea ninguna sección en una balda de otro almacén."""
            try:
                seccion_id = datos.get('seccion_id')
                if seccion_id:
                    seccion_id = int(seccion_id)
                    return seccion_id if almacen.almacen_de_seccion(seccion_id) == almacen_id else None
                balda_id = datos.get('balda_id')
                if balda_id and almacen.almacen_de_balda(int(balda_id)) == almacen_id:
                    return almacen.seccion_para_balda(int(balda_id))
            except (TypeError, ValueError, OverflowError):      # no es un id
                pass
            return None

        @self.app.route('/api/stock/almacenes', methods=['GET'])
        @requiere_token
        def api_stock_almacenes():
            """Almacenes activos (para elegir en MantPro Stock), con el nombre de su sede."""
            from ..nucleo import sedes
            nombres_sedes = sedes.nombres()

            def revision(a):
                # Lo que necesita el móvil para saber, sin conexión, si le toca revisar
                ciclo, dia, articulos = almacenes.revision(a)
                return {"activa": sedes.revision_activa(a["sede_id"]), "ciclo": ciclo, "dia": dia,
                        "articulos": articulos, "ultima": revisiones_almacen.ultima_revision(a["id"])}

            lista = [{"id": a["id"], "nombre": a["nombre"], "comun": bool(a["comun"]), "principal": bool(a["principal"]),
                      "sede_id": sedes.efectiva(a["sede_id"]),
                      "sede": "" if a["comun"] else nombres_sedes.get(sedes.efectiva(a["sede_id"]), ""),
                      "revision": revision(a)}
                     for a in almacenes.listar(sedes.permitidas(g.usuario_mantpro))]
            return jsonify({"status": "ok", "almacenes": lista, "principal": almacenes.principal_id()})

        @self.app.route('/api/stock/estructura', methods=['GET'])
        @requiere_token
        def api_stock_estructura():
            return jsonify({"status": "ok", "estanterias": almacen.listar_estructura(almacen_ids=_almacen_peticion())})

        @self.app.route('/api/stock/zonas', methods=['GET'])
        @requiere_token
        def api_stock_zonas():
            return jsonify({"status": "ok", "zonas": almacen.listar_zonas(_almacen_peticion())})

        @self.app.route('/api/stock/materiales', methods=['GET'])
        @requiere_token
        def api_stock_materiales():
            filtro = request.args.get('q') or None
            materiales = almacen.listar_materiales(filtro, almacen_ids=_almacen_peticion())
            admin = usuarios.es_admin(g.usuario_mantpro)
            nombres_alm = almacenes.nombres()
            for m in materiales:
                m["ubicacion"] = almacen.obtener_ubicacion_texto(m.get("seccion_id"))
                m["almacen_id"] = almacenes.efectivo(m.get("almacen_id"))
                m["almacen"] = nombres_alm.get(m["almacen_id"], "")
                if not admin:
                    _quitar_datos_de_compras(m)
            return jsonify({"status": "ok", "materiales": materiales})

        @self.app.route('/api/stock/bajo_minimo', methods=['GET'])
        @requiere_token
        def api_stock_bajo_minimo():
            materiales = almacen.materiales_bajo_minimo(almacen_ids=_almacen_peticion())
            admin = usuarios.es_admin(g.usuario_mantpro)
            for m in materiales:
                m["ubicacion"] = almacen.obtener_ubicacion_texto(m.get("seccion_id"))
                if not admin:
                    _quitar_datos_de_compras(m)
            return jsonify({"status": "ok", "materiales": materiales})

        @self.app.route('/api/stock/material/<int:material_id>', methods=['GET'])
        @requiere_token
        @requiere_sede("materiales", "material_id")
        def api_stock_material(material_id):
            material = almacen.obtener_material(material_id)
            if material is None:
                return jsonify({"status": "error", "message": idiomas.t("api_material_no_encontrado")}), 404
            material["ubicacion"] = almacen.obtener_ubicacion_texto(material.get("seccion_id"))
            material["movimientos"] = [{**mv, "motivo": ficha_stock.motivo_para(g.usuario_mantpro, mv.get("motivo"))}
                                       for mv in almacen.obtener_movimientos(material_id, limite=20)]
            # Proveedores, precios por proveedor y datos de pedido: solo para administradores
            if usuarios.es_admin(g.usuario_mantpro):
                habitual = proveedores.proveedor_habitual(material_id)
                material["proveedor_nombre"] = habitual["nombre"] if habitual else None
                material["precios_proveedores"] = proveedores.resumen_precios(material_id)
                from ..nucleo import tarifas
                material["referencias_proveedores"] = tarifas.proveedores_de_articulo(material_id)
            else:
                _quitar_datos_de_compras(material)
            return jsonify({"status": "ok", "material": material})

        @self.app.route('/api/stock/proveedores', methods=['GET'])
        @requiere_token
        def api_stock_proveedores():
            """Catálogo de proveedores, solo para administradores (se gestiona
            en el PC). Cada artículo trae su `proveedor_id`."""
            if not usuarios.es_admin(g.usuario_mantpro):
                return jsonify({"status": "error", "error": "solo_admin",
                                "message": idiomas.t("api_solo_admin_proveedores")}), 403
            return jsonify({"status": "ok", "proveedores": proveedores.listar_proveedores()})

        @self.app.route('/api/compras/tarifa', methods=['POST'])
        @requiere_token
        def api_compras_tarifa():
            """Tarifa de un proveedor (Excel/CSV), solo administradores. Formulario: proveedor_id,
            fichero, y opcionales hoja, fila_cabecera, mapeo (JSON {campo: índice}; sin él, el
            guardado del proveedor o el automático), descuento (% general; se guarda en el
            proveedor), enlaces (JSON {referencia: material_id}), cambiar_precio (JSON [material_id]),
            crear (JSON [referencia]) y aplicar=1. Sin aplicar devuelve el análisis (vista previa)."""
            import tempfile
            from ..nucleo import tarifas, importar as _importar
            if not usuarios.es_admin(g.usuario_mantpro):
                return jsonify({"status": "error", "error": "solo_admin",
                                "message": idiomas.t("api_solo_admin_tarifas")}), 403
            fichero = request.files.get('fichero')
            try:
                proveedor_id = int(request.form.get('proveedor_id') or 0)
            except ValueError:
                proveedor_id = 0
            if proveedores.obtener_proveedor_de_compras(proveedor_id) is None:
                return jsonify({"status": "error", "message": "no_existe"}), 404
            if fichero is None or not fichero.filename:
                return jsonify({"status": "error", "message": "fichero"}), 400
            extension = os.path.splitext(fichero.filename)[1].lower()
            if extension not in (".xlsx", ".csv", ".txt"):
                return jsonify({"status": "error", "message": "formato"}), 400

            def json_form(nombre, defecto):
                try:
                    valor = json.loads(request.form.get(nombre) or "null")
                except ValueError:
                    valor = None
                return defecto if valor is None else valor

            temporal = tempfile.NamedTemporaryFile(suffix=extension, delete=False)
            try:
                fichero.save(temporal)
                temporal.close()
                fila = request.form.get('fila_cabecera')
                cabeceras, filas, fila_cab = tarifas.leer(temporal.name, request.form.get('hoja') or None,
                                                          int(fila) if fila and fila.isdigit() else None)
                ajustes = tarifas.ajustes(proveedor_id)
                mapeo = json_form('mapeo', None)
                if isinstance(mapeo, dict):
                    mapeo = {c: int(j) for c, j in mapeo.items() if c in dict(tarifas.CAMPOS) and str(j).lstrip('-').isdigit()}
                else:
                    mapeo = tarifas.mapeo_guardado(cabeceras, ajustes["mapeo"])
                faltan = [c for c, oblig in tarifas.CAMPOS if oblig and c not in mapeo]
                if faltan:
                    return jsonify({"status": "error", "message": "faltan_columnas", "faltan": faltan,
                                    "cabeceras": cabeceras, "fila_cabecera": fila_cab, "mapeo": mapeo}), 400
                descuento = request.form.get('descuento')
                tarifas.guardar_ajustes(proveedor_id, ajustes["descuento"] if descuento is None else descuento,
                                        tarifas.mapeo_a_guardar(cabeceras, mapeo, fila_cab), usuario=g.usuario_mantpro)
                enlaces = json_form('enlaces', {})
                if request.form.get('aplicar') == '1':
                    resultado = tarifas.aplicar(proveedor_id, filas, mapeo, cambiar_precio=json_form('cambiar_precio', []),
                                                enlaces=enlaces, crear=json_form('crear', []), fichero=fichero.filename,
                                                usuario_id=g.usuario_mantpro.get('id'),
                                                usuario_nombre=g.usuario_mantpro.get('nombre', ''),
                                                usuario=g.usuario_mantpro)
                    self.stock_actualizado.emit()
                    return jsonify({"status": "ok", "resultado": resultado})
                return jsonify({"status": "ok", "cabeceras": cabeceras, "fila_cabecera": fila_cab, "mapeo": mapeo,
                                "analisis": tarifas.analizar(proveedor_id, filas, mapeo, enlaces)})
            except (_importar.ErrorLectura, ValueError) as e:
                return jsonify({"status": "error", "message": str(e)}), 400
            finally:
                try:
                    os.unlink(temporal.name)
                except OSError:
                    pass

        @self.app.route('/api/stock/material', methods=['POST'])
        @requiere_token
        @requiere_almacen
        def api_stock_crear_material():
            try:
                usuario = g.usuario_mantpro
                datos = request.form
                # Un almacén borrado en el PC (o desactivado) no es «de otra sede»: el artículo
                # pendiente del móvil no se pierde, se guarda en el principal (o, si el técnico no
                # lo ve, en el primero de sus almacenes) y se le dice al móvil para que avise.
                almacen_cambiado = None
                pedido = (datos.get('almacen_id') or '').strip()
                pedido_uuid = (datos.get('almacen_id_uuid') or '').strip()
                fila_pedida = None
                if pedido.lstrip('-').isdigit():
                    fila_pedida = almacenes.obtener(int(pedido))
                no_existe = (pedido.lstrip('-').isdigit() and (fila_pedida is None or not fila_pedida.get("activo"))) \
                    or (not pedido and bool(pedido_uuid))        # uuid que aquí no corresponde a ningún almacén
                if no_existe:
                    visibles = almacenes.listar(sedes.permitidas(g.usuario_mantpro))
                    ids_visibles = [a["id"] for a in visibles]
                    destino = almacenes.principal_id()
                    if destino not in ids_visibles:
                        destino = ids_visibles[0] if ids_visibles else None
                    if destino is None:
                        return _sede_no_permitida()
                    almacen_destino = next(a for a in visibles if a["id"] == destino)
                    almacen_cambiado = {"pedido": pedido_uuid or int(pedido), "guardado_en": destino,
                                        "nombre": almacen_destino["nombre"]}
                    almacen_ids = [destino]
                else:
                    almacen_ids = _almacen_peticion()
                    if not almacen_ids:   # un almacén que el técnico no ve (de otra sede)
                        return _sede_no_permitida()
                nombre = (datos.get('nombre') or '').strip()
                if not nombre:
                    return jsonify({"status": "error", "message": idiomas.t("api_material_sin_nombre")}), 400
                # Si el almacén ha cambiado, su ubicación era del que ya no está
                seccion_id = None if almacen_cambiado else _seccion_pedida(datos, almacen_ids[0])
                filename, _ = self._procesar_foto(request, 'foto')
                material_id = almacen.crear_material(
                    datos.get('codigo', ''), nombre, datos.get('descripcion', ''),
                    datos.get('unidad', ''), float(datos.get('stock_minimo') or 0),
                    seccion_id, filename or None, float(datos.get('stock_inicial') or 0),
                    usuario['id'], usuario['nombre'],
                    # Los precios solo los pone un administrador
                    precio=consumos.numero(datos.get('precio')) if usuarios.es_admin(usuario) else None,
                    almacen_id=almacen_ids[0])
                if datos.get('proveedor_id') and usuarios.es_admin(usuario):
                    proveedores.fijar_proveedor_habitual(material_id, datos.get('proveedor_id'))
                self.stock_actualizado.emit()
                respuesta = {"status": "ok", "id": material_id, "foto": filename or None}
                if almacen_cambiado:
                    respuesta["almacen_cambiado"] = almacen_cambiado
                return jsonify(respuesta)
            except Exception:
                return _error_interno()

        @self.app.route('/api/stock/material/<int:material_id>', methods=['POST'])
        @requiere_token
        @requiere_sede("materiales", "material_id")
        @requiere_almacen
        def api_stock_editar_material(material_id):
            try:
                material = almacen.obtener_material(material_id)
                if material is None:
                    return jsonify({"status": "error", "message": idiomas.t("api_material_no_encontrado")}), 404
                datos = request.form
                nombre = (datos.get('nombre') or '').strip()
                if not nombre:
                    return jsonify({"status": "error", "message": idiomas.t("api_material_sin_nombre")}), 400
                seccion_id = _seccion_pedida(datos, almacenes.efectivo(material.get('almacen_id')))
                # La app manda el formulario entero: sin seccion_id ni balda_id, se quita la ubicación; si llega una
                # que no vale, se conserva la que tenía
                if seccion_id is None and (datos.get('seccion_id') or datos.get('balda_id')):
                    seccion_id = material.get('seccion_id')

                foto_final = material.get('foto')
                filename, _ = self._procesar_foto(request, 'foto')
                if filename:
                    foto_final = filename
                elif datos.get('borrar_foto') == '1':
                    foto_final = None

                usuario = g.usuario_mantpro
                almacen.actualizar_material(
                    material_id, datos.get('codigo', ''), nombre, datos.get('descripcion', ''),
                    datos.get('unidad', ''), float(datos.get('stock_minimo') or 0),
                    seccion_id, foto_final, usuario['id'], usuario['nombre'],
                    # Solo si la app manda el precio (las versiones anteriores no lo conocen)
                    precio=consumos.numero(datos.get('precio')),
                    cambiar_precio='precio' in datos and usuarios.es_admin(usuario))
                # Solo si la app manda el proveedor habitual (las anteriores no lo conocen)
                if 'proveedor_id' in datos and usuarios.es_admin(usuario):
                    ok, error = proveedores.fijar_proveedor_habitual(material_id, datos.get('proveedor_id') or None)
                    if not ok:
                        return jsonify({"status": "error", "error": error, "message": idiomas.t("api_proveedor_no_valido")}), 400
                self.stock_actualizado.emit()
                return jsonify({"status": "ok", "foto": foto_final})
            except Exception:
                return _error_interno()

        @self.app.route('/api/stock/material/<int:material_id>', methods=['DELETE'])
        @requiere_token
        @requiere_sede("materiales", "material_id")
        @requiere_almacen
        def api_stock_borrar_material(material_id):
            try:
                material = almacen.obtener_material(material_id)
                if material is None:
                    return jsonify({"status": "error", "message": idiomas.t("api_material_no_encontrado")}), 404
                almacen.borrar_material(material_id)
                self.stock_actualizado.emit()
                return jsonify({"status": "ok"})
            except Exception:
                return _error_interno()

        @self.app.route('/api/stock/material/<int:material_id>/movimiento', methods=['POST'])
        @requiere_token
        @requiere_sede("materiales", "material_id")
        @requiere_almacen
        def api_stock_movimiento(material_id):
            try:
                usuario = g.usuario_mantpro
                datos = request.form
                tipo = datos.get('tipo')
                if tipo not in ('entrada', 'salida'):
                    return jsonify({"status": "error", "message": idiomas.t("api_tipo_movimiento_no_valido")}), 400
                try:
                    cantidad = float(datos.get('cantidad') or 0)
                except ValueError:
                    cantidad = 0
                if cantidad <= 0:
                    return jsonify({"status": "error", "message": idiomas.t("api_cantidad_positiva")}), 400
                ok, error = almacen.registrar_movimiento(
                    material_id, tipo, cantidad, usuario['id'], usuario['nombre'],
                    datos.get('motivo', ''))
                if not ok:
                    mensaje = (idiomas.t("api_stock_insuficiente")
                               if error == "stock_insuficiente" else idiomas.t("api_material_no_encontrado"))
                    return jsonify({"status": "error", "error": error, "message": mensaje}), 400
                # Entrada con proveedor (y precio): queda en el historial de precios. Solo
                # para administradores (un no admin que lo mande se ignora). El movimiento
                # ya está hecho, así que un proveedor que ya no existe no lo deshace: solo
                # se avisa en la respuesta.
                compra = None
                diferencias = []
                if tipo == 'entrada':
                    # Lo que llega descuenta lo pendiente de los pedidos (venga de quien venga la
                    # entrada); el proveedor, para dar preferencia a sus pedidos, solo se tiene
                    # en cuenta si lo manda un administrador.
                    prov_entrada = None
                    if usuarios.es_admin(usuario):
                        try:
                            prov_entrada = int(datos.get('proveedor_id')) if datos.get('proveedor_id') else None
                        except ValueError:
                            prov_entrada = None
                    # El precio real de la entrada (y su diferencia con el del pedido): igual, solo de un administrador
                    precio_real = consumos.numero(datos.get('precio')) if prov_entrada is not None else None
                    diferencias = compras.recibir(material_id, cantidad, prov_entrada, precio_real)["diferencias"]
                if tipo == 'entrada' and datos.get('proveedor_id') and usuarios.es_admin(usuario):
                    precio = consumos.numero(datos.get('precio'))
                    compra, error_compra = proveedores.registrar_precio(
                        material_id, datos.get('proveedor_id'), precio, cantidad, datos.get('fecha'),
                        datos.get('referencia', ''), '', usuario['nombre'])
                    if compra and precio is not None and datos.get('actualizar_precio') == '1':
                        proveedores.fijar_precio_articulo(material_id, precio, usuario['id'], usuario['nombre'])
                self.stock_actualizado.emit()
                return jsonify({"status": "ok", "compra_registrada": bool(compra), "diferencias_precio": diferencias})
            except Exception:
                return _error_interno()

        @self.app.route('/api/stock/revision', methods=['POST'])
        @requiere_token
        @requiere_almacen
        def api_stock_revision():
            """Revisión diaria del almacén (los 5 artículos al azar): la manda
            el móvil entera cada vez que avanza; se identifica por su `uid`,
            así que reenviarla no la duplica. Queda a nombre de quien tiene la
            sesión, diga lo que diga el móvil."""
            try:
                usuario = g.usuario_mantpro
                datos = request.get_json(silent=True)
                if not isinstance(datos, dict):
                    return jsonify({"status": "error", "message": idiomas.t("api_datos_no_validos")}), 400
                datos.setdefault("dispositivo", (usuario.get("dispositivo") or "") if isinstance(usuario, dict) else "")
                # Solo de un almacén (y con artículos) de las sedes de quien la manda.
                # Sin almacén (apps antiguas): el principal.
                try:
                    alm = int(datos.get("almacen_id")) if datos.get("almacen_id") not in (None, "") else None
                except (TypeError, ValueError):
                    alm = None
                datos["almacen_id"] = alm
                # Un almacén borrado en el PC (o desactivado) no es «de otra sede»: la revisión
                # pendiente del móvil ya no tiene a dónde ir. 410 (desaparecido para siempre, a
                # diferencia de un 404, que también darían un proxy o una ruta mal escrita) con un
                # código estable: el móvil la descarta y avisa en vez de reintentarla eternamente.
                if alm is not None:
                    fila_almacen = almacenes.obtener(alm)
                    if fila_almacen is None or not fila_almacen.get("activo"):
                        return jsonify({"status": "error", "error": "almacen_no_existe",
                                        "message": idiomas.t("api_almacen_no_existe")}), 410
                permitidos = _almacenes_permitidos()
                if almacenes.efectivo(alm) not in permitidos:
                    return _sede_no_permitida()
                lineas = datos.get("lineas")
                if not isinstance(lineas, list) or not all(isinstance(x, dict) for x in lineas):
                    return jsonify({"status": "error", "error": "lineas_no_validas",
                                    "message": idiomas.t("api_revision_no_valida")}), 400
                for linea in lineas:
                    mid = linea.get("material_id")
                    # Solo un entero canónico: un 17.0 o true se saltaría la comprobación de sede y el núcleo lo guardaría
                    if mid is not None and (type(mid) is not int or not id_canonico(str(mid))):
                        return jsonify({"status": "error", "error": "id_no_valido",
                                        "message": idiomas.t("api_registro_no_encontrado")}), 400
                    m = almacen.obtener_material(mid) if mid is not None and mid > 0 else None
                    if m is not None and almacenes.efectivo(m.get("almacen_id")) not in permitidos:
                        return _sede_no_permitida()
                ok, resultado = revisiones_almacen.guardar_revision(datos, usuario['id'], usuario['nombre'])
                if not ok:
                    estado = 403 if resultado == "revision_de_otro_usuario" else 400
                    return jsonify({"status": "error", "error": resultado, "message": idiomas.t("api_revision_no_valida")}), estado
                return jsonify({"status": "ok", "id": resultado})
            except Exception:
                return _error_interno()
        # -------------------------------------------------------------------

    def _guardar_foto_recibida(self, file, filename, solo_imagen=False, preparar=False, solo_jpeg=False):
        """Guarda una foto (o un vídeo de la colección) llegada del móvil, con un
        nombre ya saneado, y la comprueba (extensión, tamaño y que sea de verdad
        lo que dice; ver nucleo/seguridad.py). Con [solo_imagen] (fotos de antes
        y después) un vídeo no vale. Si no vale, la borra y devuelve None. Lo hace
        el núcleo (nucleo/fotos.guardar_recibida), igual que para MantPro Web."""
        guardado = fotos_nucleo.guardar_recibida(file, self.carpeta_destino, filename, solo_imagen=solo_imagen,
                                                 preparar=preparar, solo_jpeg=solo_jpeg)
        if guardado is None:
            print(f"Foto rechazada (no es una imagen válida, es demasiado grande o es un vídeo como foto): {filename}")
        return guardado

    @staticmethod
    def _pagina_subida_caducada():
        t = idiomas.t
        return ("<!DOCTYPE html><html><head><meta charset=\"utf-8\">"
                "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">"
                f"<title>MantPro</title>{_FAVICON}</head><body style=\"font-family:sans-serif;padding:24px;text-align:center\">"
                f"<p style=\"font-size:1.2em\">{html.escape(t('quiosco_web_caducado'))}</p></body></html>")

    @staticmethod
    def _pagina_subida():
        """Página autocontenida (sin recursos externos) para elegir o hacer fotos con el móvil y enviarlas una a
        una a la misma dirección. Los textos salen del idioma actual del PC."""
        t = idiomas.t
        textos = {"enviando": t("quiosco_web_enviando"), "enviadas": t("quiosco_web_enviadas"),
                  "error": t("quiosco_web_error")}
        # «</» dentro de un <script> cerraría la etiqueta antes de tiempo
        textos_js = json.dumps(textos, ensure_ascii=False).replace("</", "<\\/")
        return """<!DOCTYPE html>
<html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>__TITULO__</title>
__FAVICON__
<style>
body{font-family:sans-serif;margin:0;padding:24px;text-align:center;background:#f4f6f8;color:#222}
h1{font-size:1.4em;margin:8px 0 24px}
button{font-size:1.3em;padding:22px 16px;width:100%;border:0;border-radius:14px;background:#2980b9;color:#fff}
button:disabled{background:#95a5a6}
#estado{margin-top:24px;font-size:1.15em;line-height:1.4;word-wrap:break-word}
.mal{color:#c0392b}.bien{color:#27ae60}
</style></head><body>
<h1>__TITULO__</h1>
<input type="file" id="fichero" accept="image/*" multiple hidden>
<button id="elegir" type="button">__ELEGIR__</button>
<div id="estado"></div>
<script>
var T=__TEXTOS__;
var inp=document.getElementById('fichero'),btn=document.getElementById('elegir'),est=document.getElementById('estado');
btn.onclick=function(){inp.click();};
function f(s,v){for(var k in v){s=s.split('{'+k+'}').join(v[k]);}return s;}
inp.onchange=async function(){
  var fich=Array.prototype.slice.call(inp.files);
  if(!fich.length){return;}
  btn.disabled=true;est.className='';
  var ok=0,fallo='';
  for(var i=0;i<fich.length;i++){
    est.textContent=f(T.enviando,{x:i+1,n:fich.length});
    var fd=new FormData();fd.append('foto',fich[i]);
    try{
      var r=await fetch(location.href,{method:'POST',body:fd});
      if(r.ok){ok++;}else{fallo=T.error;}
    }catch(e){fallo=T.error;}
  }
  inp.value='';btn.disabled=false;
  est.textContent=f(T.enviadas,{n:ok})+(fallo?' '+fallo:'');
  est.className=fallo?'mal':'bien';
};
</script></body></html>""".replace("__TITULO__", html.escape(t("quiosco_web_titulo"))).replace("__FAVICON__", _FAVICON) \
            .replace("__ELEGIR__", html.escape(t("quiosco_web_elegir"))).replace("__TEXTOS__", textos_js)

    def _procesar_foto(self, req, key='foto', solo_imagen=True):
        if key in req.files:
            file = req.files[key]
            if file and file.filename != '':
                timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                filename = self._guardar_foto_recibida(file, f"app_{timestamp}_{secrets.token_hex(8)}_{file.filename}", solo_imagen=solo_imagen)
                if filename:
                    return filename, os.path.join(self.carpeta_destino, filename)
        return "", ""

    def _procesar_firma(self, req):
        """(firma, nombre, motivo) que manda la app al terminar un trabajo: el PNG de la firma (campo 'firma', con
        nombre único: dos firmas de la cola no pueden pisarse), `firma_nombre` y `firma_motivo`. Sin firma, ("", ...)."""
        nombre_fichero = ""
        if 'firma' in req.files:
            file = req.files['firma']
            if file and file.filename != '':
                nombre_fichero = self._guardar_foto_recibida(file, firmas.nombre_unico(), solo_imagen=True) or ""
                if not nombre_fichero:
                    print("Firma rechazada (no es una imagen PNG válida): se conserva el nombre y el trabajo se guarda igual")
        return nombre_fichero, req.form.get('firma_nombre', ''), req.form.get('firma_motivo', '')

    def _procesar_galeria(self, req, key='fotos_extra'):
        """Guarda todas las fotos y vídeos enviados en el campo [key] (puede repetirse)
        y devuelve sus nombres de fichero en el orden recibido."""
        nombres = []
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        for i, file in enumerate(req.files.getlist(key)):
            if not file or file.filename == '':
                continue
            filename = self._guardar_foto_recibida(file, f"app_{timestamp}_g{i}_{secrets.token_hex(8)}_{file.filename}")
            if filename:
                nombres.append(filename)
        return nombres

    @staticmethod
    def _leer_minutos(texto):
        """Los minutos del campo 'minutos_trabajo' del móvil, con el tope del núcleo; None si no hay o no se entiende."""
        try:
            minutos = mano_obra.leer_duracion(texto + " min") if texto else None
        except OverflowError:       # cientos de cifras: infinito
            return pendientes_nucleo.MAX_MINUTOS
        return None if minutos is None else min(minutos, pendientes_nucleo.MAX_MINUTOS)

    def _tiempo_trabajo(self, req, tarea_id, registrar=False):
        """Campos 'minutos_trabajo' y 'personas' del móvil (tiempo trabajado,
        apuntado después, sin cronómetro). Solo si la app los envía."""
        if tarea_id is None or 'minutos_trabajo' not in req.form:
            return
        try:
            personas = int(req.form.get('personas') or 1)
        except ValueError:
            personas = 1
        personas = min(max(personas, 1), pendientes_nucleo.MAX_PERSONAS)
        minutos = self._leer_minutos((req.form.get('minutos_trabajo') or "").strip())
        mano_obra.fijar_tiempo(tarea_id, minutos, personas, registrar=registrar)

    def _descontar_materiales_trabajo(self, req, usuario, referencia, tarea_id=None, fecha=None, sin_autor=False):
        """Lee el campo 'materiales' (JSON: [{"material_id":.., "cantidad":..}, ...])
        del formulario de un trabajo, lo descuenta del almacén y lo guarda con el
        trabajo [tarea_id] y su precio (ver nucleo/consumos.py). El material ya
        se ha usado en la realidad, así que el descuento se aplica aunque deje el
        stock en negativo: eso dispara el aviso de bajo mínimo. [sin_autor]: el consumo queda sin autor, con el nombre
        genérico «usuario anterior del móvil»."""
        materiales_raw = req.form.get('materiales')
        if not materiales_raw:
            return
        try:
            materiales = json.loads(materiales_raw)
        except (ValueError, TypeError):
            return
        # Solo artículos de almacenes que ve quien envía (el del token, también con sin_autor); los demás, fuera sin
        # rechazar el trabajo (la cola del móvil no se atasca)
        materiales = pendientes_nucleo.repuestos_tolerantes(materiales if isinstance(materiales, list) else [], usuario)
        autor = (None, idiomas.t("autor_movil_anterior")) if sin_autor else (usuario['id'], usuario['nombre'])
        if consumos.registrar_consumo(tarea_id, materiales, autor[0], autor[1], referencia, fecha):
            self.stock_actualizado.emit()

    def obtener_ip_local(self):
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.connect(("8.8.8.8", 80))
            ip = s.getsockname()[0]; s.close()
            return ip
        except: return "127.0.0.1"

    def _anuncios_pc(self, login):
        """Anuncios para un móvil sincronizado con este PC. Si hace más de SEGUNDOS_REFRESCAR_ANUNCIOS que no se piden
        a la nube, se piden ahora (timeout corto); si no, o si falla, sale lo guardado en la sesión."""
        datos = None
        with self._cerrojo_anuncios:
            ahora = time.monotonic()
            if self._anuncios_refrescados is None or ahora - self._anuncios_refrescados >= SEGUNDOS_REFRESCAR_ANUNCIOS:
                self._anuncios_refrescados = ahora
                datos = nube.refrescar_anuncios()
        return nube.anuncios_para_movil(datos if datos is not None else nube.sesion(), login)

    @staticmethod
    def _anuncio_visto_pc(anuncio_id, login):
        """«Entendido» de un móvil sincronizado con este PC: el PC se lo pasa a MantPro Cloud con su sesión."""
        if not any(a["id"] == anuncio_id for a in nube.anuncios_para_movil(nube.sesion(), login)):
            return "no_encontrado"
        return "ok" if nube.marcar_anuncio_visto(anuncio_id, login) else "sin_conexion"

    def pausar(self):
        """Desde ya, las peticiones nuevas reciben un 503 (las que estaban en marcha terminan)."""
        with self._peticiones:
            self.en_pausa = True

    def reanudar(self):
        with self._peticiones:
            self.en_pausa = False

    def esperar_libre(self, segundos):
        """Espera a que terminen las peticiones en marcha. False si no lo han hecho en [segundos]."""
        with self._peticiones:
            return self._peticiones.wait_for(lambda: self._en_curso == 0, segundos)

    def run(self):
        # Silencia el log de peticiones HTTP de Werkzeug (una línea por cada
        # sincronización del móvil): con la app ya probada no aporta nada y
        # solo llena la consola.
        logging.getLogger('werkzeug').setLevel(logging.ERROR)
        # Werkzeug llama a sys.exit() si no puede abrir el puerto: dentro de
        # este hilo eso acababa tumbando la ventana principal. Se captura y se
        # avisa a la interfaz por señal.
        #
        # Se sirven dos puertos a la vez: HTTPS en el siguiente al configurado
        # (el que usan las apps actuales, con el certificado fijado por la
        # huella del QR) y HTTP en el configurado, para que los móviles con
        # versiones anteriores sigan sincronizando hasta que se actualicen.
        try:
            from werkzeug.serving import make_server
            servidor_http = make_server('0.0.0.0', self.server_port, self.app, threaded=True)
        except BaseException as e:
            self.error_arranque.emit(str(e) or type(e).__name__)
            return
        try:
            cert, clave = certificado.asegurar_certificado()
            servidor_https = make_server('0.0.0.0', self.puerto_https, self.app, threaded=True,
                                         ssl_context=(cert, clave))
            self.huella = certificado.huella_certificado(cert)
            threading.Thread(target=servidor_https.serve_forever, daemon=True).start()
        except BaseException as e:
            # Sin HTTPS los móviles siguen pudiendo sincronizar por HTTP.
            self.huella = None
            print(f"No se pudo arrancar HTTPS en el puerto {self.puerto_https}: {e}")
        try:
            servidor_http.serve_forever()
        except BaseException as e:
            self.error_arranque.emit(str(e) or type(e).__name__)
