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
seguridad.py — Utilidades de seguridad y de escritura segura de ficheros:

- Límite de intentos de inicio de sesión, contra ataques de fuerza bruta.
- Comprobación de las fotos que llegan desde los móviles.
- Escritura atómica de ficheros (un corte de luz a mitad no deja el fichero
  a medias) y copia consistente de las bases de datos SQLite.
"""

import re
import os
import tempfile
import threading
import time

# ---------------------------------------------------------------- inicio de sesión

class LimiteIntentos:
    """Cuenta los inicios de sesión fallidos por clave (usuario, IP…) y
    bloquea esa clave un rato cuando pasan de [maximo] en [ventana] segundos.
    Vive en memoria: al reiniciar MantPro se olvida, que es suficiente para
    frenar a quien prueba contraseñas a ciegas."""

    def __init__(self, maximo, ventana=15 * 60, bloqueo=15 * 60):
        self.maximo, self.ventana, self.bloqueo = maximo, ventana, bloqueo
        self._fallos = {}      # clave -> [instantes de los fallos recientes]
        self._hasta = {}       # clave -> instante en que termina el bloqueo
        self._cerrojo = threading.Lock()

    def segundos_bloqueo(self, clave):
        """Segundos que le quedan de bloqueo a [clave] (0 si no lo está)."""
        with self._cerrojo:
            restante = self._hasta.get(clave, 0) - time.monotonic()
            if restante <= 0:
                self._hasta.pop(clave, None)
                return 0
            return int(restante) + 1

    def fallo(self, clave):
        """Apunta un intento fallido. Devuelve True si con este se bloquea."""
        ahora = time.monotonic()
        bloquea = False
        with self._cerrojo:
            recientes = [t for t in self._fallos.get(clave, []) if ahora - t < self.ventana] + [ahora]
            if len(recientes) >= self.maximo:
                self._hasta[clave] = ahora + self.bloqueo
                recientes = []
                bloquea = True
            self._fallos[clave] = recientes
        return bloquea

    def intentar(self, clave):
        """Para un intento que aún hay que comprobar: si [clave] está bloqueada, devuelve los segundos que le quedan
        (y no apunta nada); si no, apunta el intento como fallo y devuelve 0. Todo bajo el mismo cerrojo y ANTES de
        comprobar la contraseña (que tarda: PBKDF2), así varias peticiones a la vez no pasan todas el límite mientras
        se comprueban. Si la contraseña era buena, `acierto` borra lo apuntado."""
        return self.reservar(clave)[0]

    def reservar(self, clave):
        """Como `intentar`, pero devuelve (segundos de bloqueo, bloquea): [bloquea] es True si este intento es el que
        llega al máximo (si la contraseña resulta mala, es el momento de apuntarlo en el registro)."""
        ahora = time.monotonic()
        with self._cerrojo:
            restante = self._hasta.get(clave, 0) - ahora
            if restante > 0:
                return int(restante) + 1, False
            self._hasta.pop(clave, None)
            recientes = [t for t in self._fallos.get(clave, []) if ahora - t < self.ventana] + [ahora]
            bloquea = len(recientes) >= self.maximo
            if bloquea:
                self._hasta[clave] = ahora + self.bloqueo
                recientes = []
            self._fallos[clave] = recientes
            return 0, bloquea

    def acierto(self, clave):
        with self._cerrojo:
            self._fallos.pop(clave, None)
            self._hasta.pop(clave, None)


# Desde los móviles (por la red): 5 fallos seguidos bloquean ese usuario 15
# minutos, y 20 desde una misma IP la bloquean (prueba varios usuarios).
def bloque_ip(ip):
    """La dirección con la que cuentan los límites de intentos: una IPv4 tal cual y una IPv6 por su bloque /64 (cada
    conexión doméstica tiene un /64 entero: contando la dirección exacta, bastaría cambiarla para seguir probando
    contraseñas sin límite). Lo que no sea una IP se devuelve igual."""
    import ipaddress
    try:
        direccion = ipaddress.ip_address((ip or "").strip())
    except ValueError:
        return ip
    if direccion.version == 6:
        if direccion.ipv4_mapped is not None:          # ::ffff:1.2.3.4 es la IPv4 1.2.3.4
            return str(direccion.ipv4_mapped)
        return str(ipaddress.ip_network(f"{direccion}/64", strict=False))
    return str(direccion)


LOGIN_RED_USUARIO = LimiteIntentos(maximo=5)
LOGIN_RED_IP = LimiteIntentos(maximo=20)


def reservar_login_red(clave_usuario, clave_ip):
    """Antes de comprobar una contraseña que llega por la red: reserva el intento en LOGIN_RED_USUARIO y LOGIN_RED_IP
    (ver `LimiteIntentos.reservar`). Devuelve (segundos de bloqueo, bloquea_usuario, bloquea_ip): con segundos > 0 no
    se comprueba nada; si la contraseña resulta buena, `acierto_login_red` borra lo reservado."""
    espera = max(LOGIN_RED_USUARIO.segundos_bloqueo(clave_usuario), LOGIN_RED_IP.segundos_bloqueo(clave_ip))
    if espera:
        return espera, False, False
    espera_u, bloquea_u = LOGIN_RED_USUARIO.reservar(clave_usuario)
    espera_ip, bloquea_ip = LOGIN_RED_IP.reservar(clave_ip)
    return max(espera_u, espera_ip), bloquea_u, bloquea_ip


def acierto_login_red(clave_usuario, clave_ip):
    LOGIN_RED_USUARIO.acierto(clave_usuario)
    LOGIN_RED_IP.acierto(clave_ip)
# En la ventana del PC se lleva aparte, para que un ataque desde la red no
# deje sin poder entrar a quien está sentado delante del ordenador.
LOGIN_LOCAL = LimiteIntentos(maximo=5, bloqueo=60)
# Códigos de alta de móvil no válidos desde una IP: 10 en 15 minutos bloquean los intentos de alta de esa IP
# (el código tiene 144 bits, esto solo frena el ruido). Ver servidor.py, _aplicar_alta.
ALTA_MOVIL_IP = LimiteIntentos(maximo=10)


# ---------------------------------------------------------------- claves triviales

# Las más usadas en español e inglés y las relacionadas con el producto. Solo cuentan con la política de la nube
# (usuarios.activar_politica_nube); se compara en minúsculas.
_CLAVES_COMUNES = frozenset("""
admin administrador administrator root usuario user test prueba demo password barcelona realmadrid madrid sevilla valencia athletic welcome letmein football futbol superman batman pokemon princesa iloveyou teamo pruebas trabajo empresa taller passw0rd p4ssword password1 password12 password123 password1234 pass1234 passw0rd1 contrasena contrasena1
contrasena12 contrasena123 contraseña contraseña1 contraseña123 clave123 clave1234 miclave miclave123
12345678 123456789 1234567890 12345678910 123123123 1q2w3e4r 1q2w3e4r5t 1qaz2wsx q1w2e3r4 qwerty123 qwertyui
qwertyuiop qwerty12 qwerty1234 qwertyui1 asdfghjk asdfghjkl asdf1234 zxcvbnm1 abcd1234 abc12345 abcdefgh
abcdefg1 iloveyou iloveyou1 iloveyou123 teamo123 tequiero tequiero1 letmein1 letmein123 welcome1 welcome123
bienvenido bienvenido1 admin123 admin1234 administrador administrador1 admin2024 admin2025 admin2026 administrator
mantpro mantpro1 mantpro12 mantpro123 mantpro1234 mantpro2024 mantpro2025 mantpro2026 mantprocloud mantpro.cloud
mantenimiento mantenimiento1 mantenimiento123 taller123 fabrica123 empresa123 usuario123 tecnico123 almacen123
operario123 11111111 00000000 88888888 99999999 11223344 12341234 12121212 12345678a a1234567 a12345678 1234qwer
qwer1234 football1 baseball1 dragon123 monkey123 master123 sunshine1 princess1 superman1 michael123 shadow123
trustno1 changeme changeme1 default123 test1234 test12345 prueba123 prueba1234 pruebas123 secreto123 futbol123
barcelona1 realmadrid1 123456a 123456aa
""".split())

_SECUENCIAS = (
    "0123456789", "abcdefghijklmnopqrstuvwxyz",
    "qwertyuiop", "asdfghjkl", "zxcvbnm", "qwertzuiop", "azertyuiop",
    "1234567890",
)


def clave_trivial(password, login=""):
    """True si [password] es demasiado fácil de adivinar: todos sus caracteres iguales, una secuencia (de dígitos,
    letras o de una fila del teclado, ascendente o descendente, o un trozo de ellas), el propio usuario (o una clave que
    lo contiene, si el usuario tiene 4 o más caracteres) o una de las más usadas. Solo se aplica con la política de la nube
    activa (usuarios.minimo_clave)."""
    clave = (password or "").strip().lower()
    if not clave:
        return True
    usuario = "".join((login or "").strip().lower().split())
    # (contenerlo solo cuenta con un usuario de 4 o más caracteres: «tec» está dentro de media lengua)
    if usuario and len(usuario) >= 4 and usuario in "".join(clave.split()):
        return True
    # Con 1, 123, ! o un año al final no deja de ser la misma clave: se mira también sin esa cola
    candidatas = {clave}
    for cola in ("1", "12", "123", "1234", "!", "1!", "123!", "."):
        if clave.endswith(cola) and len(clave) > len(cola):
            candidatas.add(clave[:-len(cola)])
    con_anio = re.fullmatch(r"(.+?)(?:19|20)[0-9]{2}[!.]?", clave)
    if con_anio:
        candidatas.add(con_anio.group(1))
    for base in candidatas:
        sin_espacios = "".join(base.split())
        if base in _CLAVES_COMUNES or sin_espacios == usuario:
            return True
        if len(base) < 4 and base != clave:
            continue                    # lo que queda al quitar la cola es demasiado corto para juzgarlo
        if len(set(base)) == 1 or any(base in seq or base in seq[::-1] for seq in _SECUENCIAS):
            return True
    # B19: hecha solo de trozos fáciles («abcd12345», «Ana.2026» para «ana», «Taller-2024») o la repetición de uno
    # («20242024», «ana2026ana2026»)
    return _solo_trozos_faciles(clave, usuario)


def _trozo_facil(trozo, usuario):
    if not trozo.isalnum():
        return True                                  # separadores: «.», «-», «_», espacios…
    if trozo == usuario or trozo in _CLAVES_COMUNES:
        return True
    if len(trozo) < 3:
        return False                                 # «zx», «9»: cualquier cosa corta está dentro de una secuencia
    if len(set(trozo)) == 1:
        return True
    if any(trozo in seq or trozo in seq[::-1] for seq in _SECUENCIAS):
        return True
    unidad = _repeticion(trozo)                      # «1212», «abab», «20242024»
    if unidad is not None and (len(unidad) <= 4 or _trozo_facil(unidad, usuario)):
        return True
    return bool(re.fullmatch(r"(?:19|20)[0-9]{2}", trozo))


def _repeticion(clave):
    """El trozo que repetido da [clave] («2024» para «20242024»), o None."""
    for largo in range(1, len(clave) // 2 + 1):
        if len(clave) % largo == 0 and clave[:largo] * (len(clave) // largo) == clave:
            return clave[:largo]
    return None


def _solo_trozos_faciles(clave, usuario, nivel=0):
    unidad = _repeticion(clave)
    if unidad is not None and nivel < 2:
        return unidad in _CLAVES_COMUNES or unidad == usuario or _solo_trozos_faciles(unidad, usuario, nivel + 1) \
            or bool(re.fullmatch(r"[0-9]{1,4}|[^\W\d_]{1,4}", unidad))
    # Trozos: letras seguidas, cifras seguidas y lo demás; con un solo trozo ya lo ha juzgado clave_trivial
    trozos = re.findall(r"[^\W\d_]+|[0-9]+|[\W_]+", clave)
    return len(trozos) > 1 and all(_trozo_facil(t, usuario) for t in trozos)


# ---------------------------------------------------------------- fotos recibidas

# Vídeos de la colección de un trabajo (los graba el móvil). Viajan, se guardan y se
# sincronizan exactamente igual que las fotos, así que sus extensiones van también en
# EXTENSIONES_FOTO; donde haga falta distinguirlos (para enseñarlos), es_video().
EXTENSIONES_VIDEO = {".mp4", ".m4v", ".mov", ".3gp", ".webm"}
EXTENSIONES_FOTO = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp", ".heic", ".heif"} | EXTENSIONES_VIDEO
# Formatos que Pillow sabe abrir, por extensión; HEIC/HEIF no, y se comprueban por su cabecera (_heif_valido).
# Se abre SIEMPRE con `formats=` el de la extensión: Pillow reconoce el formato por el contenido y un «.jpg» que sea
# PostScript acabaría ejecutando Ghostscript al cargarlo.
FORMATOS_PILLOW = {".jpg": "JPEG", ".jpeg": "JPEG", ".png": "PNG", ".webp": "WEBP", ".gif": "GIF", ".bmp": "BMP"}
TAMANO_MAXIMO_FOTO = 30 * 1024 * 1024      # 30 MB por foto
TAMANO_MAXIMO_VIDEO = 100 * 1024 * 1024    # 100 MB por vídeo (el móvil graba como mucho 30 s)
# Por envío: una colección con varios vídeos y fotos. Flask guarda en disco lo que recibe,
# así que esto no se queda entero en memoria.
TAMANO_MAXIMO_PETICION = 1024 * 1024 * 1024
# Tope de píxeles de una foto: el umbral de aviso por defecto de Pillow (Image.MAX_IMAGE_PIXELS), fijo aquí para que
# no cambie con su versión. El tamaño en bytes no basta: una imagen muy comprimible (un PNG de un color) cabe de
# sobra en 30 MB y luego se descomprime a cientos de MB al hacer el PDF del historial.
MAXIMO_PIXELES_FOTO = 89_478_485
# Marcas principales de la caja «ftyp» de HEIC/HEIF (también las usa MantPro Cloud, servidor/fotos.py)
MARCAS_HEIF = {b"heic", b"heix", b"hevc", b"hevx", b"heim", b"heis", b"hevm", b"hevs", b"mif1", b"msf1"}


def es_video(nombre):
    """True si [nombre] (nombre o ruta) es un vídeo por su extensión."""
    return os.path.splitext(str(nombre or ""))[1].lower() in EXTENSIONES_VIDEO


def tamano_maximo(nombre):
    """Tamaño máximo admitido para [nombre]: el de los vídeos o el de las fotos."""
    return TAMANO_MAXIMO_VIDEO if es_video(nombre) else TAMANO_MAXIMO_FOTO


def _video_valido(extension, cabecera):
    """Comprobación ligera de que el contenido es de verdad un vídeo del formato de su
    extensión: MP4/MOV/3GP llevan la caja «ftyp» en los bytes 4-8; WebM empieza por la
    cabecera EBML."""
    if extension == ".webm":
        return cabecera[:4] == b"\x1a\x45\xdf\xa3"
    return cabecera[4:8] == b"ftyp"


def _heif_valido(cabecera):
    """Comprobación ligera de HEIC/HEIF: caja «ftyp» en los bytes 4-8 con una marca principal (8-12) de HEIF."""
    return cabecera[4:8] == b"ftyp" and cabecera[8:12] in MARCAS_HEIF


# Cabecera de un JPEG (lo que va antes del primer escaneo). Pillow la lee en Python y junta los APP1 «Exif» con coste
# cuadrático, así que se acota ANTES de dársela. Una foto real (EXIF, ICC, XMP extendido, MPF) queda muy por debajo;
# las imágenes añadidas de MPF/Ultra HDR van tras el final de la primera y no cuentan.
MAXIMO_CABECERA_JPEG = 4 * 1024 * 1024
MAXIMO_SEGMENTOS_JPEG = 1000
# Tope aparte, siempre (también con la cabecera amplia), para lo que a Pillow le cuesta procesar, sumado: APP1 «Exif»
# (los concatena, cuadrático), DQT (cuadrático dentro del segmento) y SOF y APP13 (bucles en Python)
MAXIMO_COSTOSOS_JPEG = 4 * 1024 * 1024
# Para lo que llega de las apps y de la sincronización (y el informe que lo enseña): las fotos «Lens Blur» guardan más
# de 4 MB de XMP extendido, en trozos de ~64 KB (~250 segmentos en 16 MB)
MAXIMO_CABECERA_JPEG_AMPLIA = 16 * 1024 * 1024
# Siguiente marcador con longitud (o desconocido). El relleno (FF FF), los FF00 y los que Pillow toma sin longitud
# (C8, D0-D9, F0-FD) se saltan aquí, en C
_RE_MARCADOR_JPEG = re.compile(rb"\xff[^\x00\xc8\xd0-\xd9\xf0-\xfd\xff]")


def cabecera_jpeg(flujo, bloque=1 << 16, tope_bytes=MAXIMO_CABECERA_JPEG, tope_segmentos=MAXIMO_SEGMENTOS_JPEG):
    """Recorre los marcadores del JPEG de [flujo] desde el SOI hasta el primer SOS, como Pillow, por bloques y sin leer
    el contenido de los segmentos; no mira nada más allá del SOS. Devuelve:
    - «excesiva»: antes del SOS hay más de [tope_bytes] bytes o de [tope_segmentos] segmentos,
      o más de MAXIMO_COSTOSOS_JPEG bytes de segmentos costosos (ver arriba);
    - «sin_escaneo»: no es un JPEG o no se llega a un SOS;
    - «por_filas»: secuencial (SOF0/SOF1) y el primer escaneo lleva todos los componentes: libjpeg lo decodifica por
      filas. Lo decide al leer ese SOS; un segundo escaneo sería un error, no un búfer con la imagen entera;
    - «entera»: cualquier otro: libjpeg guarda los coeficientes de la imagen entera, aunque se pida reducida."""
    flujo.seek(0)
    if flujo.read(3) != b"\xff\xd8\xff":
        return "sin_escaneo"
    flujo.seek(2)                                # tras el SOI
    datos, pos, base = b"", 0, 2                 # base: posición de datos[0] en el fichero

    def hay(cuantos):
        nonlocal datos, pos, base
        while len(datos) - pos < cuantos:
            mas = flujo.read(bloque)
            if not mas:
                return False
            base += pos
            datos, pos = datos[pos:] + mas, 0
        return True

    marcos, secuencial, componentes, segmentos, costosos = 0, False, None, 0, 0
    while True:
        marcador = _RE_MARCADOR_JPEG.search(datos, pos)
        if marcador is None:
            pos = max(pos, len(datos) - 1)       # el último byte puede ser el FF del siguiente
            if base + pos > tope_bytes:
                return "excesiva"
            if not hay(len(datos) - pos + 1):
                return "sin_escaneo"
            continue
        pos = marcador.start()
        if base + pos > tope_bytes:
            return "excesiva"
        codigo = datos[pos + 1]
        if codigo < 0xC0 or not hay(4):          # con un marcador desconocido Pillow también se para
            return "sin_escaneo"
        if codigo == 0xDA:                       # SOS
            if marcos == 1 and secuencial and hay(5) and datos[pos + 4] == componentes:
                return "por_filas"
            return "entera"
        segmentos += 1
        largo = 2 + max(2, int.from_bytes(datos[pos + 2:pos + 4], "big"))      # con el marcador
        if segmentos > tope_segmentos:
            return "excesiva"
        sof = 0xC0 <= codigo <= 0xCF and codigo not in (0xC4, 0xCC) or codigo == 0xDE
        # De un APP1 solo se miran sus 6 primeros bytes
        if sof or codigo in (0xDB, 0xED) or codigo == 0xE1 and hay(10) and datos[pos + 4:pos + 10] == b"Exif\0\0":
            costosos += largo
            if costosos > MAXIMO_COSTOSOS_JPEG:
                return "excesiva"
        if sof:
            marcos += 1
            secuencial = codigo in (0xC0, 0xC1)
            componentes = datos[pos + 9] if hay(10) else None
        if len(datos) - pos >= largo:
            pos += largo
        else:
            salto = largo - (len(datos) - pos)
            flujo.seek(salto, 1)
            base += len(datos) + salto
            datos, pos = b"", 0


# Cabecera de un GIF (lo que va antes de la primera imagen). Al abrirlo, Pillow concatena los sub-bloques de comentario
# con coste cuadrático. Los fotogramas siguientes solo los lee si se le piden (seek), y aquí no se le piden.
MAXIMO_CABECERA_GIF = 1024 * 1024
MAXIMO_BLOQUES_GIF = 1000                    # extensiones y sub-bloques juntos


def cabecera_gif(flujo):
    """Recorre el GIF de [flujo] hasta el primer descriptor de imagen, leyendo como Pillow al abrirlo y saltando el
    contenido de los sub-bloques. Devuelve «bien»; «excesiva» (antes de la primera imagen, las extensiones pasan de
    MAXIMO_CABECERA_GIF bytes o de MAXIMO_BLOQUES_GIF bloques) o «sin_imagen» (no es un GIF, está cortado o no tiene).
    Cada vuelta consume al menos un byte: termina siempre."""
    flujo.seek(0)
    pantalla = flujo.read(13)
    if len(pantalla) < 13 or pantalla[:6] not in (b"GIF87a", b"GIF89a"):
        return "sin_imagen"
    if pantalla[10] & 128:                       # paleta global
        flujo.seek(3 << ((pantalla[10] & 7) + 1), 1)
    total, bloques = 0, 0

    def sub_bloque():
        """El tamaño del sub-bloque saltado; 0 si es el terminador o el fichero se acaba."""
        nonlocal total, bloques
        tamano = flujo.read(1)
        if not tamano or not tamano[0]:
            return 0
        total += tamano[0] + 1
        bloques += 1
        flujo.seek(tamano[0], 1)
        return tamano[0]

    while total <= MAXIMO_CABECERA_GIF and bloques <= MAXIMO_BLOQUES_GIF:
        marca = flujo.read(1)
        if marca == b",":
            return "bien"
        if not marca or marca == b";":
            return "sin_imagen"
        if marca != b"!":                        # byte suelto: Pillow también lo salta, de uno en uno
            total += 1
            continue
        bloques += 1
        etiqueta = flujo.read(1)
        if not etiqueta:
            return "sin_imagen"
        if etiqueta == b"\xff":                  # aplicación: la de NETSCAPE lleva un sub-bloque más antes del resto
            inicio = flujo.tell()
            netscape = flujo.read(12)[1:] == b"NETSCAPE2.0"
            flujo.seek(inicio)
            if sub_bloque() and netscape:
                sub_bloque()
        elif not sub_bloque() and etiqueta == b"\xfe":
            continue                             # comentario vacío: ahí acaba
        # fuera de los comentarios Pillow sigue leyendo aunque el primero fuera ya el terminador
        while sub_bloque() and total <= MAXIMO_CABECERA_GIF and bloques <= MAXIMO_BLOQUES_GIF:
            pass
    return "excesiva"


def foto_valida(ruta, cabecera_amplia=False):
    """True si el fichero tiene extensión de imagen o de vídeo, no pasa del tamaño
    máximo de su tipo y es de verdad lo que dice su extensión (las imágenes que
    Pillow conoce, abriéndolas y sin pasar de MAXIMO_PIXELES_FOTO; los vídeos y
    HEIC/HEIF, por su cabecera). [cabecera_amplia]: admite la cabecera de un JPEG hasta
    MAXIMO_CABECERA_JPEG_AMPLIA (lo que mandan las apps y la sincronización)."""
    extension = os.path.splitext(ruta)[1].lower()
    if extension not in EXTENSIONES_FOTO:
        return False
    try:
        tamano = os.path.getsize(ruta)
        if tamano == 0 or tamano > tamano_maximo(ruta):
            return False
    except OSError:
        return False
    if extension in EXTENSIONES_VIDEO:
        try:
            with open(ruta, "rb") as f:
                return _video_valido(extension, f.read(16))
        except OSError:
            return False
    if extension not in FORMATOS_PILLOW:          # solo quedan .heic y .heif
        try:
            with open(ruta, "rb") as f:
                return _heif_valido(f.read(16))
        except OSError:
            return False
    try:
        from PIL import Image
        if FORMATOS_PILLOW[extension] == "JPEG":      # antes de Pillow; si no llega a un SOS, que decida él
            with open(ruta, "rb") as f:
                tope = MAXIMO_CABECERA_JPEG_AMPLIA if cabecera_amplia else MAXIMO_CABECERA_JPEG
                if cabecera_jpeg(f, tope_bytes=tope) == "excesiva":
                    return False
        elif FORMATOS_PILLOW[extension] == "GIF":
            with open(ruta, "rb") as f:
                if cabecera_gif(f) != "bien":
                    return False
        with Image.open(ruta, formats=[FORMATOS_PILLOW[extension]]) as imagen:
            ancho, alto = imagen.size
            if ancho * alto > MAXIMO_PIXELES_FOTO:
                return False
            imagen.verify()
        return True
    except Exception:
        return False


# ---------------------------------------------------------------- documentos de máquinas

# Manuales, planos y esquemas de una máquina: PDF o imagen. Va aparte de las fotos (no cambia lo que éstas aceptan).
EXTENSIONES_DOCUMENTO = {".pdf", ".jpg", ".jpeg", ".png", ".webp"}
TAMANO_MAXIMO_DOCUMENTO = 100 * 1024 * 1024    # 100 MB por documento (manuales escaneados)


_FORMATO_DE_EXTENSION = {".jpg": "JPEG", ".jpeg": "JPEG", ".png": "PNG", ".webp": "WEBP"}


def tipo_documento(nombre):
    """'pdf' o 'imagen' según la extensión de [nombre]; None si no es un tipo de documento admitido."""
    extension = os.path.splitext(str(nombre or ""))[1].lower()
    if extension not in EXTENSIONES_DOCUMENTO:
        return None
    return "pdf" if extension == ".pdf" else "imagen"


def comprobar_documento(ruta, nombre=None):
    """None si el fichero [ruta] vale como documento de máquina; si no, el código del motivo: «tipo_no_permitido»,
    «documento_vacio», «documento_demasiado_grande» o «documento_no_valido» (el contenido no es lo que dice su
    extensión: un PDF debe empezar por «%PDF-» y una imagen debe abrirse como tal). [nombre]: el nombre original,
    si [ruta] es un temporal sin su extensión."""
    extension = os.path.splitext(str(nombre or ruta))[1].lower()
    if extension not in EXTENSIONES_DOCUMENTO:
        return "tipo_no_permitido"
    try:
        if not os.path.isfile(ruta):
            return "documento_no_valido"
        tamano = os.path.getsize(ruta)
        if tamano == 0:
            return "documento_vacio"
        if tamano > TAMANO_MAXIMO_DOCUMENTO:
            return "documento_demasiado_grande"
        if extension == ".pdf":
            with open(ruta, "rb") as f:
                return None if f.read(5) == b"%PDF-" else "documento_no_valido"
    except OSError:
        return "documento_no_valido"
    # Imagen: se abre con Pillow y su formato real debe ser el de la extensión (como comprueba la nube con la
    # cabecera): un PNG llamado .jpg se rechaza aquí, con un mensaje claro, y no se queda bloqueado al subirlo.
    try:
        from PIL import Image
        if _FORMATO_DE_EXTENSION[extension] == "JPEG":
            with open(ruta, "rb") as f:
                if cabecera_jpeg(f) == "excesiva":
                    return "documento_no_valido"
        with Image.open(ruta, formats=[_FORMATO_DE_EXTENSION[extension]]) as imagen:
            if imagen.format != _FORMATO_DE_EXTENSION[extension]:
                return "documento_no_valido"
            imagen.verify()
        return None
    except Exception:
        return "documento_no_valido"


def documento_valido(ruta, nombre=None):
    """True si [ruta] es un documento de máquina admitido (ver comprobar_documento)."""
    return comprobar_documento(ruta, nombre) is None


# ---------------------------------------------------------------- escritura segura

def escribir_atomico(ruta, contenido, modo="w", encoding="utf-8"):
    """Escribe [contenido] en un temporal de la misma carpeta y lo renombra
    sobre [ruta]: o queda el fichero nuevo entero o el anterior intacto."""
    carpeta = os.path.dirname(os.path.abspath(ruta))
    fd, temporal = tempfile.mkstemp(dir=carpeta, prefix=".tmp_", suffix=os.path.basename(ruta))
    try:
        with os.fdopen(fd, modo, **({} if "b" in modo else {"encoding": encoding})) as f:
            f.write(contenido)
            f.flush()
            os.fsync(f.fileno())
        os.replace(temporal, ruta)
    except BaseException:
        try: os.remove(temporal)
        except OSError: pass
        raise


def copia_consistente_sqlite(origen, destino):
    """Copia la base de datos [origen] en [destino], sin cifrar y en un solo
    fichero, de forma consistente: incluye lo que todavía está en el fichero
    -wal (copiar el .db a mano lo perdería si hay conexiones abiertas) y sirve
    también si la base de datos está cifrada (ver conexion_bd). Devuelve el
    resultado de comprobar la integridad de la copia: "ok" si está bien."""
    from .conexion_bd import copiar_sin_cifrar
    return copiar_sin_cifrar(origen, destino)


def anadir_bd_a_zip(zipf, ruta_bd, clave=None):
    """Añade al ZIP abierto [zipf] una copia consistente de [ruta_bd], con
    su mismo nombre (cifrada si se da [clave], ver cifrado_copias). Devuelve
    el resultado de la comprobación de integridad ("ok" si está bien) o None
    si la base de datos no existe."""
    if not ruta_bd or not os.path.exists(ruta_bd):
        return None
    fd, temporal = tempfile.mkstemp(suffix=".db"); os.close(fd)
    try:
        integridad = copia_consistente_sqlite(ruta_bd, temporal)
        if clave is None:
            zipf.write(temporal, arcname=os.path.basename(ruta_bd))
        else:
            from .cifrado_copias import escribir_entrada
            escribir_entrada(zipf, temporal, os.path.basename(ruta_bd), clave)
    finally:
        try: os.remove(temporal)
        except OSError: pass
    return integridad
