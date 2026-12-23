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

"""
cifrado_ficheros.py — Cifrado transparente de fotos y documentos en disco.

Los ficheros conservan su nombre. Uno cifrado empieza por la magia b"MPCF"; si
no la tiene se lee tal cual (fotos antiguas), así conviven ficheros cifrados y
en claro y una conversión interrumpida no rompe nada. Por la red viaja siempre
el contenido en claro: todo tamaño o sha256 que se compare con otro equipo es
el del claro (ver tamano_claro).

Formato v1: cabecera de 32 bytes (MAGIA 4 + versión 1 + 3 ceros + id_clave 8 +
sal 16) y el cuerpo en bloques de TAM_BLOQUE bytes de claro, cada uno con
AES-GCM (clave por fichero derivada con HKDF de la clave y la sal; nonce =
contador de 11 bytes + 1 byte que vale 1 en el último bloque; la cabecera va
como datos autenticados). Hay P // TAM_BLOQUE + 1 bloques (el último, de 0 a
TAM_BLOQUE-1 bytes), así que bloques cambiados, reordenados, truncados o
añadidos se detectan. Tamaño en disco: 32 + P + 16 * (P // TAM_BLOQUE + 1).

Python puro, sin Qt: lo reutiliza también la nube. Sin clave configurada todo
funciona como siempre (los ficheros se escriben en claro).
"""

import atexit
import errno
import hashlib
import io
import os
import secrets
import shutil
import stat

try:                     # solo en Linux/macOS; en Windows no existe (ni O_NONBLOCK ni O_NOFOLLOW)
    import fcntl
except ImportError:
    fcntl = None
import tempfile
import threading
import time

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

MAGIA = b"MPCF"
VERSION = 1
TAM_CABECERA = 32
TAM_BLOQUE = 65536
TAM_ETIQUETA = 16
_TROZO_LECTURA = 1024 * 1024
_PREFIJO_TEMPORAL_CLARO = "mantpro-claro-"

PREFIJOS_TEMPORALES = (".tmp", ".bajando-")      # temporales que dejan escribir() y ruta_temporal_clara()
SUFIJO_ILEGIBLE = ".ilegible"                    # ficheros que no se pueden descifrar, apartados al desactivar el cifrado

_clave = None            # clave de ficheros (32 bytes) en uso o None
_modo_fichero = 0o600    # permisos de los ficheros y carpetas que se escriben (ver configurar_permisos)
_modo_carpeta = 0o700
# Serializa el último paso de toda escritura (comprobar que nada ha cambiado + os.replace): la conversión en
# segundo plano y las escrituras normales (subidas del móvil, importaciones) no se pisan. Solo cubre ese paso,
# no la lectura ni el cifrado, para que una subida lenta no bloquee a las demás.
_cerrojo = threading.RLock()
_POR_DEFECTO = object()  # «la clave configurada» en los parámetros opcionales


class ErrorCifrado(Exception):
    """Fallo de cifrado. [codigo]: "sin_clave", "clave_incorrecta" o "danado"."""

    def __init__(self, codigo, detalle=""):
        super().__init__(f"{codigo}: {detalle}" if detalle else codigo)
        self.codigo = codigo


# ------------------------------------------------------------------ claves

def derivar_clave(material, contexto):
    """Clave de ficheros (32 bytes) derivada de [material] (p. ej. la clave de
    la base de datos) para un [contexto] ("pc", "nube"...)."""
    return HKDF(algorithm=hashes.SHA256(), length=32, salt=None,
                info=b"mantpro-ficheros-v1|" + contexto.encode("utf-8")).derive(bytes(material))


def configurar(clave):
    """Fija la clave con la que se cifran y leen los ficheros (None: sin cifrado)."""
    global _clave
    _clave = bytes(clave) if clave else None


def clave_actual():
    return _clave


def configurar_permisos(fichero=0o600, carpeta=0o700):
    """Fija los permisos de los ficheros y carpetas de fotos y documentos que escribe este módulo (el PC usa
    0o600/0o700; un servidor compartido puede usar 0o640/0o750). Las copias temporales en claro siguen siempre
    en 0o600/0o700."""
    global _modo_fichero, _modo_carpeta
    _modo_fichero, _modo_carpeta = fichero, carpeta


def modo_fichero():
    return _modo_fichero


def modo_carpeta():
    return _modo_carpeta


def es_temporal(nombre):
    """True si [nombre] (de un fichero de una carpeta de fotos o documentos) es un temporal de escritura o un
    fichero apartado por ilegible: no es una foto ni un documento (ni se copia, ni se cuenta, ni se convierte)."""
    return nombre.startswith(PREFIJOS_TEMPORALES) or nombre.endswith(SUFIJO_ILEGIBLE)


def activo():
    """True si hay clave configurada (los ficheros nuevos se cifran)."""
    return _clave is not None


def _id_clave(clave):
    return hashlib.sha256(b"mantpro-id-clave" + clave).digest()[:8]


def _clave_fichero(clave, sal):
    return HKDF(algorithm=hashes.SHA256(), length=32, salt=sal, info=b"mantpro-fichero-v1").derive(clave)


def _nonce(indice, ultimo):
    return indice.to_bytes(11, "big") + (b"\x01" if ultimo else b"\x00")


def _resolver(clave):
    return _clave if clave is _POR_DEFECTO else clave


# ------------------------------------------------- aperturas seguras (ficheros que controla otro proceso)

_estricto = False        # True en la nube (servidor/cifrado_bd.py): además, nunca se sigue un enlace simbólico


def configurar_estricto(valor=True):
    """Modo estricto: [abrir_lectura] no sigue enlaces simbólicos y exige que lo abierto sea el mismo fichero que ve `lstat`.
    Lo activa MantPro Cloud, donde dentro de las carpetas de cada empresa manda el trabajador de esa empresa (M8). El PC no
    lo activa y sigue comportándose como siempre con ficheros normales."""
    global _estricto
    _estricto = bool(valor)


def abrir_lectura(ruta):
    """Abre [ruta] para leer en binario de forma segura ante lo que otro proceso haya dejado en su lugar: con O_NONBLOCK (un
    FIFO sin escritor no bloquea el proceso), comprueba con `fstat` que es un fichero REGULAR (si no, OSError) y después quita
    O_NONBLOCK. En modo estricto, además O_NOFOLLOW y mismo dispositivo/inodo que `lstat`. Devuelve el objeto de fichero."""
    if fcntl is None:        # Windows (solo el PC): no hay FIFOs ni enlaces que temer aquí; apertura normal
        return open(ruta, "rb")
    banderas = os.O_RDONLY | os.O_NONBLOCK | os.O_CLOEXEC | (os.O_NOFOLLOW if _estricto else 0)
    fd = os.open(ruta, banderas)
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            raise OSError(errno.EINVAL, "no es un fichero regular", os.fspath(ruta))
        if _estricto:
            antes = os.lstat(ruta)
            if (antes.st_dev, antes.st_ino) != (st.st_dev, st.st_ino):
                raise OSError(errno.ELOOP, "el fichero ha cambiado de sitio", os.fspath(ruta))
        fcntl.fcntl(fd, fcntl.F_SETFL, fcntl.fcntl(fd, fcntl.F_GETFL) & ~os.O_NONBLOCK)
        return os.fdopen(fd, "rb")
    except BaseException:
        os.close(fd)
        raise


# ---------------------------------------------------------------- formato

def esta_cifrado(ruta):
    """True si [ruta] es un fichero cifrado por este módulo (empieza por la magia)."""
    try:
        with abrir_lectura(ruta) as f:
            return f.read(len(MAGIA)) == MAGIA
    except OSError:
        return False


def _bloques_de(tam_disco):
    """Nº de bloques y tamaño del claro de un fichero cifrado de [tam_disco] bytes."""
    if tam_disco < TAM_CABECERA + TAM_ETIQUETA:
        raise ErrorCifrado("danado", "tamaño imposible")
    n = -(-(tam_disco - TAM_CABECERA) // (TAM_BLOQUE + TAM_ETIQUETA))
    claro = tam_disco - TAM_CABECERA - TAM_ETIQUETA * n
    if claro < 0 or claro // TAM_BLOQUE + 1 != n:
        raise ErrorCifrado("danado", "tamaño imposible")
    return n, claro


def _leer_cabecera(f):
    cab = f.read(TAM_CABECERA)
    if len(cab) < TAM_CABECERA or cab[:4] != MAGIA or cab[4] != VERSION or cab[5:8] != b"\0\0\0":
        raise ErrorCifrado("danado", "cabecera no válida")
    return cab


def tamano_claro_fichero(f):
    """Como tamano_claro() pero sobre un fichero ya abierto en binario (decide sobre ese mismo descriptor)."""
    f.seek(0)
    cabecera4 = f.read(len(MAGIA))
    tam = os.fstat(f.fileno()).st_size
    if cabecera4 != MAGIA:
        return tam
    f.seek(0)
    _leer_cabecera(f)
    return _bloques_de(tam)[1]


def tamano_claro(ruta):
    """Tamaño del contenido en claro de [ruta] SIN descifrar (un fichero en
    claro: su tamaño en disco)."""
    with abrir_lectura(ruta) as f:
        return tamano_claro_fichero(f)


def iterar_fichero(f, desde=0, clave=_POR_DEFECTO):
    """Como iterar() pero sobre un fichero ya abierto en binario (con seek), sin cerrarlo: quien lo abre decide
    sobre ese mismo descriptor si es cifrado y no hay carrera con otro proceso que lo sustituya."""
    clave = _resolver(clave)
    f.seek(0)
    inicio = f.read(len(MAGIA))
    f.seek(0)
    if inicio != MAGIA:                 # en claro
        f.seek(max(0, desde))
        while True:
            trozo = f.read(TAM_BLOQUE)
            if not trozo:
                return
            yield trozo
    tam = os.fstat(f.fileno()).st_size
    cab = _leer_cabecera(f)
    n, claro = _bloques_de(tam)
    if clave is None:
        raise ErrorCifrado("sin_clave")
    if cab[8:16] != _id_clave(clave):
        raise ErrorCifrado("clave_incorrecta")
    aes = AESGCM(_clave_fichero(clave, cab[16:32]))
    primero = max(0, desde) // TAM_BLOQUE
    f.seek(TAM_CABECERA + primero * (TAM_BLOQUE + TAM_ETIQUETA))
    for i in range(primero, n):
        ultimo = i == n - 1
        esperado = (claro - (n - 1) * TAM_BLOQUE if ultimo else TAM_BLOQUE) + TAM_ETIQUETA
        datos = f.read(esperado)
        if len(datos) != esperado:
            raise ErrorCifrado("danado", "fichero truncado")
        try:
            bloque = aes.decrypt(_nonce(i, ultimo), datos, cab)
        except InvalidTag:
            raise ErrorCifrado("danado", "bloque no válido") from None
        if i == primero:
            bloque = bloque[max(0, desde) - i * TAM_BLOQUE:]
        if bloque:
            yield bloque


def iterar(ruta, desde=0, clave=_POR_DEFECTO):
    """Generador de trozos en claro de [ruta] (de TAM_BLOQUE bytes como mucho),
    empezando en el byte [desde] del claro. No carga el fichero en memoria. Un
    bloque se entrega solo después de verificarlo: si falla, lanza ErrorCifrado."""
    with abrir_lectura(ruta) as f:
        yield from iterar_fichero(f, desde, clave)


class Verificador:
    """Destino de escritura («.write(datos)» y «.cerrar()») que comprueba al vuelo, sin guardar nada, que lo que
    se le escribe es un fichero cifrado válido (o uno en claro, que siempre vale). Sirve para verificar un
    fichero que llega en flujo (una entrada de un ZIP) sin extraerlo a disco. Con clave descifra todos los
    bloques; sin clave basta con que cabecera y tamaño cuadren. [cifrado] dice si era un fichero cifrado."""

    def __init__(self, clave=_POR_DEFECTO):
        self._clave = _resolver(clave)
        self._buf = bytearray()
        self._cab = None
        self._aes = None
        self._indice = 0
        self._total = 0
        self.cifrado = None            # None hasta saber si empieza por la magia

    def write(self, datos):
        datos = bytes(datos)
        if self.cifrado is False:
            return len(datos)
        self._total += len(datos)
        self._buf += datos
        if self.cifrado is None:
            if len(self._buf) < len(MAGIA):
                return len(datos)
            self.cifrado = bytes(self._buf[:len(MAGIA)]) == MAGIA
            if not self.cifrado:
                self._buf.clear()
                return len(datos)
        if self._cab is None:
            if len(self._buf) < TAM_CABECERA:
                return len(datos)
            self._cab = bytes(self._buf[:TAM_CABECERA])
            del self._buf[:TAM_CABECERA]
            _leer_cabecera(io.BytesIO(self._cab))
            if self._clave is not None:
                if self._cab[8:16] != _id_clave(self._clave):
                    raise ErrorCifrado("clave_incorrecta")
                self._aes = AESGCM(_clave_fichero(self._clave, self._cab[16:32]))
        if self._aes is None:
            self._buf.clear()          # sin clave solo se cuenta el tamaño: no se guarda nada
        else:
            # Un bloque que no es el último: hay datos detrás de él
            while len(self._buf) > TAM_BLOQUE + TAM_ETIQUETA:
                self._descifrar(bytes(self._buf[:TAM_BLOQUE + TAM_ETIQUETA]), False)
                del self._buf[:TAM_BLOQUE + TAM_ETIQUETA]
        return len(datos)

    def _descifrar(self, datos, ultimo):
        try:
            self._aes.decrypt(_nonce(self._indice, ultimo), datos, self._cab)
        except InvalidTag:
            raise ErrorCifrado("danado", "bloque no válido") from None
        self._indice += 1

    def cerrar(self):
        """Fin de los datos: lanza ErrorCifrado si el fichero cifrado no es válido."""
        if self.cifrado is None:
            self.cifrado = False       # menos de 4 bytes: un fichero en claro
        if not self.cifrado:
            return
        if self._cab is None:
            raise ErrorCifrado("danado", "cabecera no válida")
        _bloques_de(self._total)       # tamaño imposible
        if self._aes is not None:
            if len(self._buf) < TAM_ETIQUETA:
                raise ErrorCifrado("danado", "fichero truncado")
            self._descifrar(bytes(self._buf), True)
            self._buf.clear()

    def flush(self):
        pass


def verificar(origen, clave=_POR_DEFECTO):
    """Comprueba que [origen] (ruta o fichero abierto en binario) se puede leer: un fichero cifrado se descifra
    entero con la clave (sin clave basta con que cabecera y tamaño cuadren). Lanza ErrorCifrado si no. Un
    fichero en claro siempre vale. Para un fichero abierto lee en flujo desde la posición actual."""
    if hasattr(origen, "read"):
        v = Verificador(clave)
        while True:
            trozo = origen.read(_TROZO_LECTURA)
            if not trozo:
                break
            v.write(trozo)
        v.cerrar()
        return
    if not esta_cifrado(origen):
        return
    if _resolver(clave) is None:
        tamano_claro(origen)
        return
    for _ in iterar(origen, 0, clave):
        pass


def leer(ruta, clave=_POR_DEFECTO):
    """Contenido en claro de [ruta] (transparente: un fichero en claro se lee tal cual)."""
    return b"".join(iterar(ruta, 0, clave))


def huella_claro(ruta, clave=_POR_DEFECTO):
    """sha256 (hex) del contenido en claro de [ruta], en streaming (sin cargarlo entero en memoria)."""
    h = hashlib.sha256()
    for trozo in iterar(ruta, 0, clave):
        h.update(trozo)
    return h.hexdigest()


class LectorEnClaro:
    """Objeto tipo fichero de SOLO LECTURA sobre el contenido en claro de [ruta] (cifrado o no), que tira de
    iterar() por bloques sin cargar el fichero entero (salvo read() sin tamaño). len() da el tamaño del claro.
    A propósito NO define tell() ni seek(): así requests no intenta rebobinarlo ni medirlo por su cuenta."""

    def __init__(self, ruta, clave=_POR_DEFECTO):
        self._f = abrir_lectura(ruta)
        try:
            self._longitud = tamano_claro_fichero(self._f)
            self._trozos = iterar_fichero(self._f, 0, clave)
        except BaseException:
            self._f.close()
            raise
        self._resto = b""

    def __len__(self):
        return self._longitud

    def read(self, n=-1):
        if n is None or n < 0:
            datos = [self._resto]
            self._resto = b""
            datos.extend(self._trozos)
            return b"".join(datos)
        while len(self._resto) < n:
            trozo = next(self._trozos, None)
            if trozo is None:
                break
            self._resto += trozo
        datos, self._resto = self._resto[:n], self._resto[n:]
        return datos

    def close(self):
        try:
            self._trozos.close()
        finally:
            self._f.close()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()


class _CuerpoDeFichero:
    """Cuerpo de una respuesta en streaming que cierra el fichero abierto al terminar (o si no se llega a leer)."""

    def __init__(self, f, trozos):
        self._f, self._trozos = f, trozos

    def __iter__(self):
        return self._trozos

    def close(self):
        try:
            self._trozos.close()
        finally:
            self._f.close()


def _trozos_en_claro(primero, resto, longitud):
    """Los primeros [longitud] bytes de [primero] (ya leído) seguido de [resto]. Un fallo de descifrado a mitad
    (cuando ya se ha empezado a contestar) se anota en stderr, sin nombre de fichero, y se vuelve a lanzar: la
    respuesta queda cortada."""
    faltan = longitud
    try:
        if primero and faltan > 0:
            primero = primero[:faltan]
            faltan -= len(primero)
            yield primero
        for trozo in resto:
            if faltan <= 0:
                return
            trozo = trozo[:faltan]
            faltan -= len(trozo)
            yield trozo
    except ErrorCifrado as ex:
        import sys
        print(f"Descifrado interrumpido a mitad de una respuesta: {ex.codigo}", file=sys.stderr)
        raise


def _trozos_de_claro_sin_cifrar(f, desde):
    f.seek(desde)
    while True:
        trozo = f.read(TAM_BLOQUE)
        if not trozo:
            return
        yield trozo


def _error_de_descifrado(ex):
    import sys
    from flask import Response
    print(f"No se puede descifrar un fichero: {ex.codigo}", file=sys.stderr)
    return Response("error", status=500, mimetype="text/plain", headers={"X-Error": ex.codigo})


def respuesta_http(ruta, clave=_POR_DEFECTO, mimetype=None, nombre_descarga=None, adjunto=False):
    """Respuesta Flask con el fichero [ruta] EN CLARO, esté o no cifrado en disco. 404 si no existe o no es un
    fichero regular. El fichero se abre UNA vez y se decide sobre ese mismo descriptor si está cifrado (así, si
    otro proceso lo cifra o lo sustituye mientras tanto, nunca se sirven bytes cifrados como si fueran el claro).
    Siempre en streaming, con Content-Length del tramo, ETag y Last-Modified (304 con If-None-Match /
    If-Modified-Since, 412 con If-Match) y Range (206, Content-Range, Accept-Ranges, 416; If-Range): los
    navegadores e iOS lo piden para reproducir vídeos. Un fallo al descifrar antes de contestar da 500 "error"
    con la cabecera X-Error; si falla a mitad, la respuesta se corta. Los imports de Flask van dentro para que
    el módulo se pueda importar sin Flask."""
    import mimetypes
    import stat
    from datetime import datetime, timezone
    from zlib import adler32
    from flask import Response, request
    from werkzeug.exceptions import NotFound
    from werkzeug.http import http_date, is_resource_modified, parse_etags, parse_range_header
    try:
        f = abrir_lectura(ruta)
    except OSError:
        raise NotFound()
    try:
        st = os.fstat(f.fileno())
        if not stat.S_ISREG(st.st_mode):
            raise NotFound()
        cifrado = f.read(len(MAGIA)) == MAGIA
        longitud = tamano_claro_fichero(f)
    except ErrorCifrado as ex:
        f.close()
        return _error_de_descifrado(ex)
    except BaseException:
        f.close()
        raise
    entorno = request.environ
    etag = f"{st.st_mtime_ns}-{st.st_size}-{adler32(str(ruta).encode()) & 0xFFFFFFFF}"
    modificado = datetime.fromtimestamp(int(st.st_mtime), timezone.utc)
    cabeceras = {"ETag": f'"{etag}"', "Last-Modified": http_date(modificado), "Cache-Control": "no-cache",
                 "Accept-Ranges": "bytes"}
    desde, cuantos, estado = 0, longitud, 200
    if entorno.get("REQUEST_METHOD") in ("GET", "HEAD"):
        # ¿Rango? Solo si el If-Range (si lo hay) sigue valiendo
        procesable = "HTTP_RANGE" in entorno and ("HTTP_IF_RANGE" not in entorno or not is_resource_modified(
            entorno, etag, None, modificado, ignore_if_range=False))
        if procesable and longitud > 0:
            pedido = parse_range_header(entorno.get("HTTP_RANGE"))
            tramo = pedido.range_for_length(longitud) if pedido else None
            cabecera_rango = pedido.to_content_range_header(longitud) if pedido else None
            if tramo is None or cabecera_rango is None:
                f.close()
                return Response(status=416, headers={"Content-Range": f"bytes */{longitud}"})
            desde, cuantos, estado = tramo[0], tramo[1] - tramo[0], 206
            cabeceras["Content-Range"] = str(cabecera_rango)
        elif not is_resource_modified(entorno, etag, None, modificado):
            f.close()
            respuesta = Response(status=412 if parse_etags(entorno.get("HTTP_IF_MATCH")) else 304)
            for clave_c, valor in cabeceras.items():
                respuesta.headers[clave_c] = valor
            return respuesta
    nombre_base = os.path.basename(str(ruta))
    tipo = mimetype or mimetypes.guess_type(nombre_base)[0] or "application/octet-stream"
    try:
        if cifrado:
            trozos = iterar_fichero(f, desde, clave)
            primero = next(trozos, b"")         # comprueba ya la clave y el primer bloque, antes de contestar
            cuerpo = _trozos_en_claro(primero, trozos, cuantos)
        else:
            cuerpo = _trozos_en_claro(b"", _trozos_de_claro_sin_cifrar(f, desde), cuantos)
    except ErrorCifrado as ex:
        f.close()
        return _error_de_descifrado(ex)
    except BaseException:
        f.close()
        raise
    respuesta = Response(_CuerpoDeFichero(f, cuerpo), status=estado, mimetype=tipo)
    for clave_c, valor in cabeceras.items():
        respuesta.headers[clave_c] = valor
    disposicion = "attachment" if adjunto else "inline"
    nombre_cabecera = nombre_descarga or nombre_base
    try:
        nombre_cabecera.encode("ascii")
        respuesta.headers.set("Content-Disposition", disposicion, filename=nombre_cabecera)
    except UnicodeEncodeError:
        from urllib.parse import quote
        respaldo = nombre_cabecera.encode("ascii", "replace").decode().replace("?", "_")
        respuesta.headers.set("Content-Disposition", disposicion, filename=respaldo,
                              **{"filename*": f"UTF-8''{quote(nombre_cabecera)}"})
    respuesta.headers["Content-Length"] = str(cuantos)
    return respuesta


# --------------------------------------------------------------- escritura

def _trozos_de(origen):
    """Trozos de bytes de [origen]: una ruta, un objeto con .read() o un iterable de bytes."""
    if isinstance(origen, (str, bytes, os.PathLike)):
        ruta = os.fsdecode(origen)
        if esta_cifrado(ruta):
            yield from iterar(ruta)          # un fichero de la carpeta: se importa su claro
            return
        with abrir_lectura(ruta) as f:
            yield from _trozos_de(f)
    elif hasattr(origen, "read"):
        while True:
            trozo = origen.read(_TROZO_LECTURA)
            if not trozo:
                return
            yield trozo
    else:
        yield from origen


def _bloques(trozos):
    """Parte [trozos] en bloques de TAM_BLOQUE: (bloque, es_ultimo). Siempre hay
    un último bloque, vacío si el tamaño es múltiplo exacto."""
    buf = bytearray()
    for trozo in trozos:
        buf += trozo
        while len(buf) > TAM_BLOQUE:
            yield bytes(buf[:TAM_BLOQUE]), False
            del buf[:TAM_BLOQUE]
    if len(buf) == TAM_BLOQUE:
        yield bytes(buf), False
        yield b"", True
    else:
        yield bytes(buf), True


def _cifrar_trozos(trozos, clave):
    """Los bytes de disco (cabecera y bloques cifrados) de [trozos] cifrados con [clave], por trozos."""
    cab = (MAGIA + bytes([VERSION]) + b"\0\0\0" + _id_clave(clave) + secrets.token_bytes(16))
    aes = AESGCM(_clave_fichero(clave, cab[16:32]))
    yield cab
    for i, (bloque, ultimo) in enumerate(_bloques(trozos)):
        yield aes.encrypt(_nonce(i, ultimo), bloque, cab)


def cifrar_a_flujo(origen, destino, clave):
    """Cifra con [clave] lo que se lee de [origen] (objeto con .read()) y lo escribe en [destino] (objeto con
    .write()): los mismos bytes que dejaría escribir() en disco."""
    for trozo in _cifrar_trozos(_trozos_de(origen), clave):
        destino.write(trozo)


def id_de_cabecera(datos):
    """El id de la clave (8 bytes) de los primeros bytes de un fichero cifrado, o None si no empiezan por la
    cabecera (no es un fichero cifrado o está truncado)."""
    if len(datos) < 16 or datos[:len(MAGIA)] != MAGIA:
        return None
    return bytes(datos[8:16])


def id_de_clave(clave):
    """El id de [clave] tal y como va en la cabecera de los ficheros que cifra."""
    return _id_clave(clave)


def _escribir_trozos(ruta, trozos, clave, modo=None, antes_de_reemplazar=None):
    """Escribe [trozos] en [ruta] de forma atómica (temporal en la misma carpeta, fsync y os.replace), cifrados
    si hay [clave]. El fichero queda con [modo] (por defecto, el de configurar_permisos). Justo antes del
    os.replace, y con el cerrojo del módulo, se llama a [antes_de_reemplazar]() si se ha pasado: si devuelve
    False no se toca nada (se borra el temporal) y la función devuelve False; si no, True."""
    carpeta = os.path.dirname(os.path.abspath(ruta))
    fd, temporal = tempfile.mkstemp(prefix=".tmp-", dir=carpeta)
    try:
        with os.fdopen(fd, "wb") as f:
            if clave is None:
                for trozo in trozos:
                    f.write(trozo)
            else:
                for trozo in _cifrar_trozos(trozos, clave):
                    f.write(trozo)
            f.flush()
            os.fsync(f.fileno())
        try:
            os.chmod(temporal, _modo_fichero if modo is None else modo)
        except OSError:
            pass
        with _cerrojo:
            if antes_de_reemplazar is not None and not antes_de_reemplazar():
                os.remove(temporal)
                return False
            os.replace(temporal, ruta)
        return True
    except BaseException:
        try:
            os.remove(temporal)
        except OSError:
            pass
        raise


def escribir(ruta, datos, clave=_POR_DEFECTO):
    """Escribe [datos] en [ruta] de forma atómica; cifra si hay clave (la
    configurada, salvo que se pase otra o None para escribir en claro)."""
    _escribir_trozos(ruta, [bytes(datos)], _resolver(clave))


def escribir_desde(ruta, origen, clave=_POR_DEFECTO):
    """Como escribir() pero leyendo por trozos de [origen] (ruta de un fichero
    o un objeto con .read()), sin cargarlo entero en memoria."""
    _escribir_trozos(ruta, _trozos_de(origen), _resolver(clave))


def importar(origen, destino):
    """Sustituto de shutil.copy2 para meter un fichero externo en la carpeta de
    fotos o documentos: lo cifra si toca. Un [origen] ya cifrado (de la misma
    carpeta) se copia descifrándolo. Conserva la fecha de modificación."""
    escribir_desde(destino, origen)
    if isinstance(origen, (str, os.PathLike)):
        try:
            shutil.copystat(origen, destino)
            os.chmod(destino, _modo_fichero)
        except OSError:
            pass


def cifrar_en_sitio(ruta, clave):
    """Cifra [ruta] con [clave] (atómico e idempotente). True si ha cambiado.
    Si ya está cifrado con otra clave, ErrorCifrado("clave_incorrecta"). El fichero se abre UNA vez: se decide
    si está cifrado y se lee sobre ese mismo descriptor, y justo antes de reemplazarlo se comprueba que nadie
    lo ha cambiado o sustituido mientras tanto (si es así, no se toca nada y devuelve False)."""
    with abrir_lectura(ruta) as f:
        huella = _huella_fd(f)
        if f.read(len(MAGIA)) == MAGIA:
            f.seek(0)
            if _leer_cabecera(f)[8:16] != _id_clave(clave):
                raise ErrorCifrado("clave_incorrecta")
            return False
        f.seek(0)
        st = os.fstat(f.fileno())
        fechas = (st.st_atime_ns, st.st_mtime_ns)
        hecho = _escribir_trozos(ruta, _trozos_de(f), clave,
                                 antes_de_reemplazar=lambda: _huella(ruta) == huella)
    if not hecho:
        return False
    _poner_fechas(ruta, fechas)
    return True


def _huella_fd(f):
    st = os.fstat(f.fileno())
    return st.st_ino, st.st_mtime_ns, st.st_size


def _huella(ruta):
    """(inodo, fecha de modificación, tamaño) de [ruta], o None si no existe: sirve para saber si alguien la
    ha cambiado o sustituido entre que se leyó y que se reemplaza."""
    try:
        st = os.stat(ruta)
    except OSError:
        return None
    return st.st_ino, st.st_mtime_ns, st.st_size


def _poner_fechas(ruta, fechas):
    """Devuelve a [ruta] su fecha de modificación (las copias y la limpieza se guían por ella)."""
    if fechas:
        try:
            os.utime(ruta, ns=fechas)
        except OSError:
            pass


def descifrar_en_sitio(ruta, clave):
    """Descifra [ruta] con [clave] (atómico e idempotente). True si ha cambiado. Igual que cifrar_en_sitio, abre
    el fichero una vez y no pisa lo que alguien cambie mientras tanto (entonces devuelve False)."""
    with abrir_lectura(ruta) as f:
        huella = _huella_fd(f)
        if f.read(len(MAGIA)) != MAGIA:
            return False
        st = os.fstat(f.fileno())
        fechas = (st.st_atime_ns, st.st_mtime_ns)
        hecho = _escribir_trozos(ruta, iterar_fichero(f, 0, clave), None,
                                 antes_de_reemplazar=lambda: _huella(ruta) == huella)
    if not hecho:
        return False
    _poner_fechas(ruta, fechas)
    return True


def ruta_temporal_clara(destino):
    """Ruta de un temporal EN CLARO junto a [destino] (misma carpeta y extensión) donde dejar un fichero para
    validarlo antes de publicarlo con publicar(). El prefijo ".bajando-" hace que las conversiones y la
    sincronización lo ignoren."""
    carpeta = os.path.dirname(os.path.abspath(destino))
    extension = os.path.splitext(destino)[1].lower()
    return os.path.join(carpeta, f".bajando-{os.getpid()}-{secrets.token_hex(4)}{extension}")


def publicar(temporal, destino):
    """Pone [temporal] (en claro, ya validado) como [destino]: lo cifra si hay clave, le da los permisos
    configurados y lo renombra de golpe. Si algo falla, el temporal no se borra (lo hace quien llama)."""
    if _clave is not None:
        cifrar_en_sitio(temporal, _clave)
    try:
        os.chmod(temporal, _modo_fichero)
    except OSError:
        pass
    with _cerrojo:
        os.replace(temporal, destino)


def apartar_ilegible(ruta):
    """Renombra [ruta] a «<nombre>.ilegible» (no se borra nada). Devuelve el nombre nuevo."""
    destino = ruta + SUFIJO_ILEGIBLE
    n = 1
    while os.path.exists(destino):
        n += 1
        destino = f"{ruta}.{n}{SUFIJO_ILEGIBLE}"
    os.replace(ruta, destino)
    return os.path.basename(destino)


def convertir_carpeta(carpeta, accion, clave, progreso=None, ilegibles=None):
    """Cifra o descifra ("cifrar"/"descifrar") los ficheros de [carpeta] (no
    las subcarpetas ni los temporales). Un fallo en un fichero no para los
    demás. [progreso](hechos, total, nombre) se llama tras cada fichero.
    Devuelve (nº de ficheros cambiados, lista de nombres que han fallado).
    Si se pasa una lista en [ilegibles] y la acción es "descifrar", los ficheros que no se pueden descifrar
    (dañados o cifrados con otra clave) no cuentan como fallo: se apartan renombrándolos a «<nombre>.ilegible»
    y su nombre original se añade a esa lista."""
    if accion not in ("cifrar", "descifrar"):
        raise ValueError(accion)
    try:
        nombres = sorted(n for n in os.listdir(carpeta)
                         if not es_temporal(n) and os.path.isfile(os.path.join(carpeta, n)))
    except OSError:
        return 0, []
    hechos, fallidos = 0, []
    for i, nombre in enumerate(nombres, 1):
        ruta = os.path.join(carpeta, nombre)
        try:
            cambiado = (cifrar_en_sitio if accion == "cifrar" else descifrar_en_sitio)(ruta, clave)
            hechos += 1 if cambiado else 0
            if cambiado:
                try:
                    os.chmod(ruta, _modo_fichero)
                except OSError:
                    pass
        except ErrorCifrado:
            if ilegibles is not None and accion == "descifrar":
                try:
                    apartar_ilegible(ruta)
                    ilegibles.append(nombre)
                except OSError:
                    fallidos.append(nombre)
            else:
                fallidos.append(nombre)
        except OSError:
            fallidos.append(nombre)
        if progreso:
            progreso(i, len(nombres), nombre)
    return hechos, fallidos


# ------------------------------------------------- copias temporales en claro

_temporales_propios = []


def _borrar_temporales_propios():
    for carpeta in _temporales_propios:
        shutil.rmtree(carpeta, ignore_errors=True)
    _temporales_propios.clear()


atexit.register(_borrar_temporales_propios)


def carpeta_temporal_privada():
    """Carpeta temporal nueva y privada (0o700) para dejar ficheros EN CLARO (un dibujo, una copia para abrirla
    con otro programa). Se borra al salir y limpiar_temporales_antiguos() quita las de sesiones anteriores."""
    carpeta = tempfile.mkdtemp(prefix=f"{_PREFIJO_TEMPORAL_CLARO}{os.getpid()}-")
    _temporales_propios.append(carpeta)
    return carpeta


def copia_temporal_clara(ruta):
    """Ruta de una copia descifrada de [ruta] en una carpeta temporal privada
    (0o700), con el mismo nombre, para abrirla con un programa externo. Se
    borra al salir (y limpiar_temporales_antiguos() quita las de sesiones
    anteriores). Un fichero en claro se devuelve tal cual."""
    if not esta_cifrado(ruta):
        return ruta
    carpeta = carpeta_temporal_privada()
    destino = os.path.join(carpeta, os.path.basename(ruta))
    _escribir_trozos(destino, iterar(ruta), None, modo=0o600)
    return destino


def _proceso_vivo(pid):
    """True si hay un proceso vivo con ese [pid]; None si no se puede comprobar (Windows sin ctypes)."""
    if os.name == "nt":
        try:
            import ctypes
            kernel32 = ctypes.windll.kernel32
            kernel32.OpenProcess.restype = ctypes.c_void_p
            PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
            STILL_ACTIVE = 259
            manejador = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid))
            if not manejador:
                return False if ctypes.GetLastError() == 87 else None   # 87: el pid no existe
            try:
                codigo = ctypes.c_ulong()
                if not kernel32.GetExitCodeProcess(ctypes.c_void_p(manejador), ctypes.byref(codigo)):
                    return None
                return codigo.value == STILL_ACTIVE
            finally:
                kernel32.CloseHandle(ctypes.c_void_p(manejador))
        except Exception:
            return None
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except OSError:
        return True
    return True


def limpiar_temporales_antiguos():
    """Borra las carpetas de copias en claro que dejaron sesiones anteriores
    (mismo prefijo y mismo usuario, sin proceso vivo detrás)."""
    base = tempfile.gettempdir()
    try:
        nombres = os.listdir(base)
    except OSError:
        return
    for nombre in nombres:
        if not nombre.startswith(_PREFIJO_TEMPORAL_CLARO):
            continue
        ruta = os.path.join(base, nombre)
        try:
            if os.path.islink(ruta) or not os.path.isdir(ruta):
                continue
            if hasattr(os, "getuid") and os.stat(ruta).st_uid != os.getuid():
                continue
            pid = nombre[len(_PREFIJO_TEMPORAL_CLARO):].split("-")[0]
            if pid.isdigit():
                if int(pid) == os.getpid():
                    continue
                vivo = _proceso_vivo(int(pid))
                if vivo:
                    continue
                if vivo is None and time.time() - os.stat(ruta).st_mtime < 24 * 3600:
                    continue    # no se puede saber si esa instancia sigue viva: solo se borran las de más de 24 h
            shutil.rmtree(ruta, ignore_errors=True)
        except OSError:
            pass


# ------------------------------------------------------------ al arrancar

def _borrar_viejos(casos, segundos=24 * 3600):
    """Borra los ficheros de más de [segundos] de cada (carpeta, prefijo, sufijo) de [casos] (temporales que
    dejó un proceso interrumpido). Los errores se ignoran."""
    ahora = time.time()
    for carpeta, prefijo, sufijo in casos:
        try:
            nombres = os.listdir(carpeta)
        except OSError:
            continue
        for nombre in nombres:
            if not (nombre.startswith(prefijo) and nombre.endswith(sufijo)):
                continue
            ruta = os.path.join(carpeta, nombre)
            try:
                if os.path.isfile(ruta) and not os.path.islink(ruta) and ahora - os.stat(ruta).st_mtime > segundos:
                    os.remove(ruta)
            except OSError:
                pass


def preparar_carpetas(carpetas, en_segundo_plano=True, carpetas_copias=None):
    """Al arrancar: corrige los permisos de las [carpetas] (fotos, documentos), borra las copias en claro de
    sesiones anteriores y, en un hilo, cifra lo que haya quedado en claro si hay clave (conversiones
    interrumpidas, copias antiguas restauradas, ficheros que llegaron por caminos no cubiertos). Sin clave no toca
    nada: si hay ficheros cifrados lo anota en el log. [carpetas_copias] son las carpetas locales de copias cuyos
    ZIP se reescriben cifrados (las que usa la ventana; sin ellas, las de la carpeta de datos de [carpetas][0]).
    Borra también los `*.zip.tmp` de las copias y los `.bajando-*` de las [carpetas] con más de un día.
    Devuelve el hilo (None si no lo hay)."""
    limpiar_temporales_antiguos()
    _borrar_viejos([(c, ".bajando-", "") for c in carpetas]
                   + [(c, "", ".zip.tmp") for c in (carpetas_copias or [])])
    carpetas = [c for c in carpetas if os.path.isdir(c)]
    for carpeta in carpetas:
        asegurar_permisos(carpeta)
    clave = _clave

    def trabajo():
        for carpeta in carpetas:
            if clave is not None:
                hechos, fallidos = convertir_carpeta(carpeta, "cifrar", clave)
                if hechos or fallidos:
                    print(f"Cifrado de {carpeta}: {hechos} ficheros cifrados, {len(fallidos)} con error")
            else:
                try:
                    cifrados = sum(1 for n in os.listdir(carpeta) if esta_cifrado(os.path.join(carpeta, n)))
                except OSError:
                    continue
                if cifrados:
                    print(f"{carpeta}: hay {cifrados} ficheros cifrados y no se conoce la clave: no se tocan")
        if clave is not None and carpetas:
            # Los ZIP de copias hechos con las fotos en claro se reescriben cifrados (con marcas: ver copias)
            try:
                from . import copias
                if carpetas_copias is not None:
                    locales, destinos = list(carpetas_copias), copias.carpetas_de_copias()[1]
                else:
                    locales, destinos = copias.carpetas_de_copias(os.path.dirname(os.path.abspath(carpetas[0])))
                copias.cifrar_ficheros_en_copias(locales, clave, destinos, log=print)
            except Exception as ex:
                print(f"Copias: no se han podido cifrar los ZIP de fotos y documentos: {ex}")
    if not en_segundo_plano:
        trabajo()
        return None
    import threading
    hilo = threading.Thread(target=trabajo, name="cifrado-ficheros", daemon=True)
    hilo.start()
    return hilo


# ------------------------------------------------------------------ permisos

def carpeta_privada(carpeta):
    """Crea [carpeta] (si no existe) con los permisos de carpeta configurados (0o700)."""
    os.makedirs(carpeta, exist_ok=True)
    try:
        os.chmod(carpeta, _modo_carpeta)
    except OSError:
        pass


def asegurar_permisos(carpeta):
    """Permisos configurados (0o700 y 0o600) a la carpeta y sus ficheros (los errores, p. ej. en Windows, se ignoran)."""
    try:
        os.chmod(carpeta, _modo_carpeta)
        nombres = os.listdir(carpeta)
    except OSError:
        return
    for nombre in nombres:
        ruta = os.path.join(carpeta, nombre)
        try:
            if os.path.isfile(ruta) and not os.path.islink(ruta):
                os.chmod(ruta, _modo_fichero)
        except OSError:
            pass
