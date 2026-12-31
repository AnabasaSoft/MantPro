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

"""Exportar e importar TODOS los datos de una empresa en un fichero `.mantpro` (motor, sin Qt).

El fichero es un ZIP con `manifiesto.json` en claro (formato, versiones, fecha y sal) y todo lo demás cifrado
con la contraseña (nucleo/cifrado_copias.py): `contenido.json` (recuentos y sha256 de cada entrada), un JSON
por tabla (`datos/<base>/<tabla>.json`) y los ficheros (`ficheros/fotos/…`, `ficheros/documentos/…`,
`ficheros/Logo.jpg`), que dentro van en claro respecto al cifrado de disco del equipo de origen.

Importar SUSTITUYE todo lo del destino (con copia previa obligatoria): filas con sus ids y uuid, fotos,
documentos y logo (si el fichero no trae logo, se conserva el del destino). Las sesiones, los móviles y las altas de móvil no viajan y se vacían en el destino. El
registro de cambios no se silencia: un PC vinculado a la nube sube los borrados y las altas como cambios
normales.

Un fichero que NO es de una versión más nueva (`version_app` del manifiesto) puede traer columnas o tablas que
aquí no existen (restos de versiones anteriores, columnas que se crean tarde): se crean sin tipo para no perder
datos. Si es más nuevo, se rechaza con "version_nueva".

Donde no se pueden renombrar carpetas (el trabajador de MantPro Web, encerrado con Landlock), importar() admite
`carpeta_temporales`: los temporales van ahí y las carpetas de destino se conservan, cambiando su contenido
fichero a fichero.

Las filas se leen y escriben en streaming (una tabla grande no se carga entera en memoria); el JSON en claro de
cada tabla pasa por un temporal anónimo en la carpeta de datos. Las carpetas de fotos y documentos y el logo se
pueden pasar aparte (MantPro Web no los tiene dentro de la carpeta de las bases).

No hay textos visibles: los errores son ErrorExportacion con un código estable. La auditoría usa las acciones
«exportar_todo» e «importar_todo» (etiquetas previstas: `aud_acc_exportar_todo` y `aud_acc_importar_todo`)."""

import base64
import contextlib
import errno
import hashlib
import io
import json
import os
import re
import shutil
import tempfile
import time
import zipfile
import zlib
from datetime import datetime

from ..version import APP_VERSION
from . import (cifrado_copias, cifrado_ficheros, conexion_bd, identidad_datos, operaciones_movil, rutas, sincro_nube,
               sincronizacion, usuarios)

EXTENSION = ".mantpro"
FORMATO = "mantpro-exportacion"
VERSION_FORMATO = 1
BASES = ("mant", "alma")
NOMBRE_LOGO = "Logo.jpg"
_MANIFIESTO = "manifiesto.json"
_CONTENIDO = "contenido.json"
_PREFIJO_TEMPORAL = ".importando-"
_CONFIRMADO = "confirmado"             # marca: los dos commits fueron bien, lo apartado ya no hace falta
_COPIA_MANT = "mant_anterior.db"       # mantenimiento.db de antes, por si falla el commit de almacen.db
_EDAD_RESTOS = 24 * 3600
_TROZO = 65536

# Tablas de sincronizacion.TABLAS que no viajan (en el destino se vacían al importar)
EXCLUIDAS = {
    "mant": {
        "sesiones": "credenciales de los móviles del equipo de origen: se vuelve a iniciar sesión",
        "moviles": "los móviles se revinculan con el equipo de destino",
        "altas_movil": "códigos QR de un solo uso pendientes: no valen en otro equipo",
    },
    "alma": {},
}
# Tablas locales que no están en sincronizacion.TABLAS_LOCALES y tampoco se exportan
LOCALES_NO_EXPORTADAS = {"mant": {}, "alma": {}}
# Tablas locales (no van a la nube) que SÍ viajan en la exportación, y al importar se sustituyen.
# operaciones_movil: las operaciones de móvil ya aplicadas van a juego con los datos; lo que no esté en el fichero
# se volverá a aplicar cuando el móvil lo reenvíe, y lo que esté no se duplica.
LOCALES_EXPORTADAS = {"mant": {"operaciones_movil": operaciones_movil}, "alma": {}}


class ErrorExportacion(Exception):
    """[codigo]: "no_es_mantpro", "contrasena", "version_nueva", "incompatible" (fichero antiguo al que le falta
    un dato obligatorio aquí), "danado", "copia_previa", "sin_espacio" o "es_e" (error de lectura o escritura)."""

    def __init__(self, codigo, detalle=""):
        super().__init__(f"{codigo}: {detalle}" if detalle else codigo)
        self.codigo = codigo
        self.detalle = detalle


@contextlib.contextmanager
def _errores():
    """Convierte cualquier fallo en ErrorExportacion con su código."""
    try:
        yield
    except ErrorExportacion:
        raise
    except OSError as e:
        codigo = "sin_espacio" if e.errno in (errno.ENOSPC, errno.EDQUOT) else "es_e"
        raise ErrorExportacion(codigo, str(e)) from e
    except (conexion_bd.sqlite3.IntegrityError, conexion_bd.sqlite3.InterfaceError) as e:
        raise ErrorExportacion("danado", str(e)) from e
    except conexion_bd.sqlite3.Error as e:
        raise ErrorExportacion("sin_espacio" if "disk is full" in str(e) else "es_e", str(e)) from e
    except (zipfile.BadZipFile, zlib.error, cifrado_copias.ErrorCifrado, cifrado_copias.ContrasenaNecesaria,
            ValueError, KeyError, TypeError, AttributeError, EOFError, RuntimeError, NotImplementedError,
            OverflowError) as e:
        raise ErrorExportacion("danado", f"{type(e).__name__}: {e}") from e


# ---------------------------------------------------------------- comunes

def _numeros_version(version):
    m = re.match(r"\s*v?(\d+(?:\.\d+)*)", str(version or ""))
    if not m:
        return None
    numeros = [int(n) for n in m.group(1).split(".")]
    while numeros and not numeros[-1]:
        numeros.pop()                   # «3.10» y «3.10.0» son la misma
    return numeros


def _es_mas_nueva(del_fichero):
    """True si la versión de MantPro que hizo el fichero es posterior a esta. Si no se puede comparar (p. ej.
    ejecutando desde el código fuente), no lo es."""
    a, b = _numeros_version(del_fichero), _numeros_version(APP_VERSION)
    return a is not None and b is not None and a > b


def _comillas(nombre):
    """Identificador SQL entrecomillado (validado: viene de un fichero)."""
    return f'"{sincronizacion._nombre(nombre)}"'


def _es_reservada(base, tabla):
    """Tablas propias de cada equipo (o de SQLite) que un fichero nunca puede crear ni escribir."""
    nombre = tabla.lower()          # SQLite no distingue mayúsculas en los nombres
    reservadas = (set(EXCLUIDAS[base]) | set(sincronizacion.TABLAS_LOCALES[base]) | set(LOCALES_NO_EXPORTADAS[base]))
    return nombre.startswith("sqlite_") or nombre in reservadas \
        or (nombre != tabla and nombre in sincronizacion.TABLAS[base])

def _tablas_exportables(base):
    return [t for t in sincronizacion.TABLAS[base] if t not in EXCLUIDAS[base]] + list(LOCALES_EXPORTADAS[base])


def _existentes(con):
    return {f[0] for f in con.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}


def _info(con, tabla):
    return list(con.execute(f"PRAGMA table_info({sincronizacion._nombre(tabla)})"))


def _donde(base, tabla):
    """Condición SQL (con WHERE) de las filas de [tabla] que entran en la exportación: de `config`, solo las
    compartidas."""
    espec = sincronizacion.TABLAS[base].get(tabla, {})
    if espec.get("tipo") == "clave" and espec.get("solo_si"):
        return f" WHERE {espec['solo_si'].format(r=sincronizacion._nombre(tabla))}"
    return ""


def _rutas(carpeta, carpeta_fotos=None, carpeta_documentos=None, ruta_logo=None):
    """(fotos, documentos, logo): lo que no se pase se calcula a partir de [carpeta]. Se calculan una vez por
    operación: la regla de la carpeta actual depende de que exista."""
    logo = ruta_logo or os.path.join(os.path.dirname(sincro_nube.rutas_bd(carpeta)["mant"]), NOMBRE_LOGO)
    return tuple(os.path.abspath(r) for r in (carpeta_fotos or rutas.carpeta_fotos(carpeta),
                                              carpeta_documentos or rutas.carpeta_documentos(carpeta), logo))


def _listar(carpeta):
    """[(ruta relativa con «/», ruta completa)] de los ficheros de [carpeta] (recursivo, sin temporales)."""
    def fallo(e):
        if not isinstance(e, FileNotFoundError):
            raise e

    salida = []
    for directorio, dirs, nombres in os.walk(carpeta, onerror=fallo):
        dirs[:] = sorted(d for d in dirs
                         if not cifrado_ficheros.es_temporal(d) and not d.startswith(_PREFIJO_TEMPORAL))
        for nombre in sorted(nombres):
            ruta = os.path.join(directorio, nombre)
            if cifrado_ficheros.es_temporal(nombre) or os.path.islink(ruta) or not os.path.isfile(ruta):
                continue
            salida.append((os.path.relpath(ruta, carpeta).replace(os.sep, "/"), ruta))
    return salida


def _ficheros_de(fotos, documentos, logo):
    """[(nombre dentro del ZIP, ruta)] de todo lo que se exporta además de las bases."""
    salida = [(f"ficheros/fotos/{rel}", ruta) for rel, ruta in _listar(fotos)]
    salida += [(f"ficheros/documentos/{rel}", ruta) for rel, ruta in _listar(documentos)]
    if os.path.isfile(logo):
        salida.append((f"ficheros/{NOMBRE_LOGO}", logo))
    return salida


def _nombre_de_fichero_valido(nombre):
    """Ruta relativa que se puede guardar en el ZIP y que no se sale de su carpeta (zip-slip). Vale cualquier
    carácter de un nombre de Linux, incluidos «:» y «\\»."""
    try:
        nombre.encode("utf-8")          # un nombre con bytes que no son UTF-8 no cabe en el ZIP
    except UnicodeEncodeError:
        return False
    if nombre == f"ficheros/{NOMBRE_LOGO}":
        return True
    for prefijo in ("ficheros/fotos/", "ficheros/documentos/"):
        if nombre.startswith(prefijo):
            resto = nombre[len(prefijo):]
            return ("\0" not in resto and all(p not in ("", ".", "..") for p in resto.split("/"))
                    and ".." not in resto.replace("\\", "/").split("/"))
    return False


def _se_puede_crear(nombre):
    """Windows no admite algunos caracteres que Linux sí."""
    return os.name != "nt" or not any(c in '<>:"\\|?*' for c in nombre)


class _ConHuella:
    """Lee de [origen] apuntando el tamaño y el sha256 de lo leído."""

    def __init__(self, origen):
        self.origen = origen
        self.hash = hashlib.sha256()
        self.tam = 0

    def read(self, n=-1):
        datos = self.origen.read(n)
        self.hash.update(datos)
        self.tam += len(datos)
        return datos


class _Sumidero(_ConHuella):
    """Destino de escritura que solo calcula tamaño y sha256."""

    def __init__(self):
        super().__init__(None)

    def write(self, datos):
        self.hash.update(datos)
        self.tam += len(datos)
        return len(datos)


def _a_json(valor):
    return {"$b64": base64.b64encode(valor).decode("ascii")} if isinstance(valor, (bytes, memoryview)) else valor


def _de_json(valor):
    if isinstance(valor, dict):
        if set(valor) != {"$b64"}:
            raise ErrorExportacion("danado", "valor no válido")
        return base64.b64decode(valor["$b64"], validate=True)
    if valor is None or isinstance(valor, (int, float, str)):
        return valor
    raise ErrorExportacion("danado", "valor no válido")


def _actor(con):
    """Quién hace la operación, leído ANTES de cambiar los usuarios: (nombre, uuid, login, id, origen)."""
    uid, origen = usuarios._actor_actual()
    if not uid or "usuarios" not in _existentes(con):
        return "", None, None, None, origen
    columnas = {f[1] for f in _info(con, "usuarios")}
    extra = "uuid" if "uuid" in columnas else "NULL"
    fila = con.execute(f"SELECT nombre, {extra}, login FROM usuarios WHERE id = ?", (uid,)).fetchone()
    return (fila[0], fila[1], fila[2], uid, origen) if fila else ("", None, None, None, origen)


def _auditar(con, actor, accion, objeto, detalle=""):
    """Apunta en la auditoría de ESA base (la de [carpeta], no la configurada en nucleo/usuarios). El usuario se
    enlaza por uuid o login: tras importar, los ids pueden ser de otra persona."""
    nombre, uuid, login, _id, origen = actor
    if "auditoria" not in _existentes(con):
        return
    columnas = {f[1] for f in _info(con, "usuarios")}
    uid = None
    if uuid and "uuid" in columnas:
        fila = con.execute("SELECT id FROM usuarios WHERE uuid = ?", (uuid,)).fetchone()
        uid = fila[0] if fila else None
    if uid is None and login:
        fila = con.execute("SELECT id FROM usuarios WHERE login = ?", (login,)).fetchone()
        uid = fila[0] if fila else None
    con.execute("INSERT INTO auditoria (fecha, usuario_id, usuario_nombre, tarea_id, accion, detalle, "
                "categoria, objeto, cambios, origen) VALUES (?, ?, ?, NULL, ?, ?, 'copias', ?, NULL, ?)",
                (datetime.now().isoformat(timespec="seconds"), uid, nombre, accion, detalle[:2000],
                 objeto[:300], origen))


# ---------------------------------------------------------------- exportar

def _volcar_tabla(con, base, tabla, salida):
    """Escribe en [salida] (binario) el JSON de la tabla, fila a fila. Devuelve (nº de filas, sha256)."""
    ignorar = set(sincronizacion.TABLAS[base].get(tabla, {}).get("ignorar", ()))
    columnas = [f[1] for f in _info(con, tabla) if f[1] not in ignorar]
    t = sincronizacion._nombre(tabla)
    sql = f"SELECT {', '.join(_comillas(c) for c in columnas)} FROM {t}{_donde(base, tabla)} ORDER BY rowid"
    huella = hashlib.sha256()

    def escribir(texto):
        datos = texto.encode("utf-8")
        huella.update(datos)
        salida.write(datos)

    escribir(f'{{"columnas": {json.dumps(columnas)}, "filas": [')
    n = 0
    for fila in con.execute(sql):
        escribir((",\n" if n else "\n") + json.dumps([_a_json(v) for v in fila], ensure_ascii=False))
        n += 1
    escribir("\n]}")
    return n, huella.hexdigest()


def _omitido(nombre):
    """Ruta relativa de un fichero que no se ha podido exportar o crear, apta para enseñarla."""
    return nombre[len("ficheros/"):].encode("utf-8", "backslashreplace").decode("utf-8")


def _exportar_fichero(zf, nombre, ruta, clave, dir_temporal):
    """Añade el fichero al ZIP. Se descifra entero ANTES de escribir la entrada: uno ilegible se salta (None)
    sin dejar una entrada a medias."""
    with tempfile.SpooledTemporaryFile(max_size=8 * 1024 * 1024, dir=dir_temporal) as claro:
        try:
            for trozo in cifrado_ficheros.iterar(ruta):
                claro.write(trozo)
        except cifrado_ficheros.ErrorCifrado:
            return None
        except OSError as e:
            if e.errno in (errno.ENOSPC, errno.EDQUOT):
                raise
            return None
        claro.seek(0)
        lector = _ConHuella(claro)
        cifrado_copias.escribir_entrada(zf, lector, nombre, clave)
    return {"nombre": nombre, "tamano": lector.tam, "sha256": lector.hash.hexdigest()}


def exportar(destino, contrasena, carpeta=None, progreso=None, carpeta_fotos=None, carpeta_documentos=None,
             ruta_logo=None, usuario=None):
    """Exporta todos los datos de [carpeta] al fichero [destino] cifrado con [contrasena]. Devuelve el resumen
    {"recuentos": {"base.tabla": n}, "ficheros": n, "omitidos": [rutas que no se han podido leer o guardar],
    "bytes": tamaño del fichero}."""
    usuarios.exigir_admin(usuario)
    if not contrasena:
        raise ErrorExportacion("contrasena", "vacía")
    parcial = destino + ".parcial"
    with _errores():
        try:
            clave = cifrado_copias.Clave.desde_contrasena(contrasena)
            identidad_datos.obtener(sincro_nube.rutas_bd(carpeta)["mant"])      # viaja en `config`: que exista
            dir_temporal = os.path.dirname(os.path.abspath(sincro_nube.rutas_bd(carpeta)["mant"]))
            ficheros, omitidos = [], []
            for nombre, ruta in _ficheros_de(*_rutas(carpeta, carpeta_fotos, carpeta_documentos, ruta_logo)):
                if _nombre_de_fichero_valido(nombre):
                    ficheros.append((nombre, ruta))
                else:
                    omitidos.append(_omitido(nombre))
            recuentos, tablas, lista = {}, {}, []
            empresa = None
            with zipfile.ZipFile(parcial, "w", zipfile.ZIP_DEFLATED, allowZip64=True) as zf:
                zf.writestr(_MANIFIESTO, json.dumps({
                    "formato": FORMATO, "version_formato": VERSION_FORMATO, "version_app": APP_VERSION,
                    "creado": datetime.now().isoformat(timespec="seconds"),
                    "sal": base64.b64encode(clave.sal).decode("ascii")}))
                with sincro_nube._conexiones(carpeta) as cons:
                    total = sum(len(_tablas_exportables(b)) for b in BASES) + len(ficheros)
                    hechos = 0
                    for base in BASES:
                        con = cons[base]
                        con.isolation_level = None
                        con.execute("BEGIN")             # lectura consistente: la foto de cada base se fija
                        con.execute("SELECT COUNT(*) FROM sqlite_master").fetchone()     # al leer, no en el BEGIN
                    for base in BASES:
                        con = cons[base]
                        existentes = _existentes(con)
                        for tabla in _tablas_exportables(base):
                            if tabla in existentes:
                                nombre = f"datos/{base}/{tabla}.json"
                                with tempfile.TemporaryFile(dir=dir_temporal) as claro:
                                    recuentos[f"{base}.{tabla}"], tablas[nombre] = _volcar_tabla(con, base, tabla, claro)
                                    claro.seek(0)
                                    cifrado_copias.escribir_entrada(zf, claro, nombre, clave)
                            hechos += 1
                            if progreso:
                                progreso(hechos, total)
                    if "config" in _existentes(cons["mant"]):
                        fila = cons["mant"].execute("SELECT valor FROM config WHERE clave = 'nombre_empresa'").fetchone()
                        empresa = fila[0] if fila else None
                    for base in BASES:
                        cons[base].execute("ROLLBACK")

                for nombre, ruta in ficheros:
                    entrada = _exportar_fichero(zf, nombre, ruta, clave, dir_temporal)
                    if entrada:
                        lista.append(entrada)
                    else:
                        omitidos.append(_omitido(nombre))
                    hechos += 1
                    if progreso:
                        progreso(hechos, total)

                contenido = {"empresa": empresa, "recuentos": recuentos, "tablas": tablas, "ficheros": lista}
                cifrado_copias.escribir_entrada(
                    zf, io.BytesIO(json.dumps(contenido, ensure_ascii=False).encode("utf-8")), _CONTENIDO, clave)
            tam = os.path.getsize(parcial)
            os.replace(parcial, destino)
        except BaseException:
            with contextlib.suppress(OSError):
                os.remove(parcial)
            raise
    try:            # el fichero ya está hecho: un fallo al apuntarlo no lo invalida
        with sincro_nube._conexiones(carpeta) as cons:
            _auditar(cons["mant"], _actor(cons["mant"]), "exportar_todo", os.path.basename(destino))
            cons["mant"].commit()
    except Exception as e:      # noqa: BLE001
        print(f"Exportación: no se pudo apuntar en la auditoría: {e}")
    return {"recuentos": recuentos, "ficheros": len(lista), "omitidos": omitidos, "bytes": tam}


# ---------------------------------------------------------------- leer y comprobar

def leer_manifiesto(ruta):
    """Manifiesto (en claro) de un fichero .mantpro. Error "no_es_mantpro" si no lo es."""
    with _errores():
        try:
            with zipfile.ZipFile(ruta) as zf:
                if zf.getinfo(_MANIFIESTO).file_size > 65536:
                    raise ValueError("manifiesto demasiado grande")
                with zf.open(_MANIFIESTO) as f:
                    m = json.loads(f.read().decode("utf-8"))
            if not isinstance(m, dict) or m.get("formato") != FORMATO or not m.get("sal") \
                    or type(m.get("version_formato")) is not int or m["version_formato"] < 1:
                raise ValueError("manifiesto no válido")
        except OSError:
            raise
        except Exception as e:
            raise ErrorExportacion("no_es_mantpro", str(e)) from e
    return m


def _leer_bytes(zf, nombre, claves):
    destino = io.BytesIO()
    cifrado_copias.leer_entrada(zf, nombre + cifrado_copias.EXTENSION, destino, claves)
    return destino.getvalue()


def _abrir(zf, contrasena, manifiesto):
    """Comprueba la contraseña y devuelve (claves, contenido)."""
    if manifiesto["version_formato"] > VERSION_FORMATO:
        raise ErrorExportacion("version_nueva", f"formato {manifiesto['version_formato']}")
    sal = base64.b64decode(manifiesto["sal"], validate=True)
    datos = cifrado_copias.datos_cifrado(zf, _CONTENIDO + cifrado_copias.EXTENSION)
    if datos is None or datos[0] != sal:
        raise ErrorExportacion("danado", "cabecera no válida")
    clave = cifrado_copias.Clave.desde_contrasena(contrasena or "", sal)
    if clave.comprobacion != datos[1]:
        raise ErrorExportacion("contrasena")
    claves = {sal: clave}
    contenido = json.loads(_leer_bytes(zf, _CONTENIDO, claves).decode("utf-8"))
    return claves, contenido


class _LectorJSON:
    """Lee un JSON de tabla valor a valor (cadenas y listas) sin cargarlo entero."""

    def __init__(self, f):
        self.f = f
        self.buf = ""
        self.pos = 0
        self.decodificador = json.JSONDecoder()

    def _llenar(self, n=_TROZO):
        trozo = self.f.read(n)
        self.buf = self.buf[self.pos:] + trozo
        self.pos = 0
        return bool(trozo)

    def mirar(self):
        """El siguiente carácter que no es un espacio ("" al final)."""
        while True:
            while self.pos < len(self.buf) and self.buf[self.pos] in " \t\r\n":
                self.pos += 1
            if self.pos < len(self.buf):
                return self.buf[self.pos]
            if not self._llenar():
                return ""

    def pasar(self, simbolo):
        if self.mirar() != simbolo:
            raise ValueError(f"se esperaba {simbolo!r}")
        self.pos += 1

    def valor(self):
        if self.mirar() not in ('"', "["):
            raise ValueError("valor no esperado")
        n = _TROZO
        while True:
            try:
                valor, self.pos = self.decodificador.raw_decode(self.buf, self.pos)
                return valor
            except json.JSONDecodeError:
                if not self._llenar(n):
                    raise
                n *= 2              # una fila enorme no se relee trozo a trozo


def _leer_json_tabla(claro):
    """(columnas, generador de filas ya decodificadas) del JSON de tabla [claro] (binario, con seek). Cada llamada
    empieza desde el principio."""
    claro.seek(0)
    texto = io.TextIOWrapper(claro, encoding="utf-8", newline="")
    lector = _LectorJSON(texto)
    lector.pasar("{")
    if lector.valor() != "columnas":
        raise ValueError("faltan las columnas")
    lector.pasar(":")
    columnas = lector.valor()
    lector.pasar(",")
    if lector.valor() != "filas":
        raise ValueError("faltan las filas")
    lector.pasar(":")
    lector.pasar("[")

    def filas():
        try:
            while lector.mirar() != "]":
                fila = lector.valor()
                if not isinstance(fila, list) or len(fila) != len(columnas):
                    raise ValueError("fila no válida")
                yield [_de_json(v) for v in fila]
                if lector.mirar() != "]":
                    lector.pasar(",")
            lector.pasar("]")
            lector.pasar("}")
            if lector.mirar():
                raise ValueError("sobra contenido")
        finally:
            if not texto.closed:
                texto.detach()          # el fichero lo cierra quien lo abrió

    return columnas, filas()


def _obligatorias(con, tabla):
    """Columnas NOT NULL sin valor por defecto (la clave entera única es el rowid y se rellena sola)."""
    info = _info(con, tabla)
    claves = sum(bool(f[5]) for f in info)
    return {f[1] for f in info if f[3] and f[4] is None
            and not (f[5] and claves == 1 and (f[2] or "").upper() == "INTEGER")}


class _Tabla:
    """Una tabla ya validada: su JSON en claro (temporal anónimo) y qué columnas traen algún valor."""

    def __init__(self, claro):
        self.claro = claro
        self.columnas = []
        self.con_valor = set()
        self.crear = False          # no existe en el destino: se crea con las columnas del fichero
        self.anadir = []            # columnas del fichero que hay que añadir en el destino


def _validar(zf, claves, contenido, cons, dir_temporal, abiertos, mas_nueva, progreso=None, con_ficheros=True):
    """Valida el fichero contra las bases de destino, sin tocar nada. Devuelve {base: {tabla: _Tabla}}; los
    temporales que abre van a [abiertos] (los cierra quien llama). Con [con_ficheros]=False no descifra los
    ficheros (importar los verifica al prepararlos)."""
    tablas, ficheros = contenido["tablas"], contenido["ficheros"]
    nombres = [f["nombre"] for f in ficheros]
    for nombre in nombres:
        if not _nombre_de_fichero_valido(nombre):
            raise ErrorExportacion("danado", f"nombre no admitido: {nombre}")
    esperadas = {_MANIFIESTO} | {n + cifrado_copias.EXTENSION for n in [_CONTENIDO, *tablas, *nombres]}
    reales = zf.namelist()
    if len(reales) != len(set(reales)) or set(reales) != esperadas or len(nombres) != len(set(nombres)):
        raise ErrorExportacion("danado", "las entradas no coinciden con el contenido")

    total, hechos = len(tablas) + (len(ficheros) if con_ficheros else 0), 0
    datos = {b: {} for b in BASES}
    for nombre, huella in tablas.items():
        partes = nombre.split("/")
        if len(partes) != 3 or partes[0] != "datos" or partes[1] not in BASES or not partes[2].endswith(".json"):
            raise ErrorExportacion("danado", f"nombre no admitido: {nombre}")
        base, tabla = partes[1], partes[2][:-len(".json")]
        claro = tempfile.TemporaryFile(dir=dir_temporal)
        abiertos.append(claro)
        cifrado_copias.leer_entrada(zf, nombre + cifrado_copias.EXTENSION, claro, claves)
        claro.seek(0)
        real = hashlib.sha256()
        for trozo in iter(lambda: claro.read(_TROZO), b""):
            real.update(trozo)
        if real.hexdigest() != huella:
            raise ErrorExportacion("danado", nombre)
        sincronizacion._nombre(tabla)
        if _es_reservada(base, tabla):
            raise ErrorExportacion("danado", f"tabla no admitida: {base}.{tabla}")
        existe = tabla in _existentes(cons[base])
        local = LOCALES_EXPORTADAS[base].get(tabla)         # se crea con su esquema al importar
        if mas_nueva and (tabla not in _tablas_exportables(base) or not (existe or local)):
            raise ErrorExportacion("version_nueva", f"tabla {base}.{tabla}")
        leida = _Tabla(claro)
        columnas, filas = _leer_json_tabla(claro)
        if not all(isinstance(c, str) for c in columnas) or len(set(columnas)) != len(columnas):
            raise ErrorExportacion("danado", nombre)
        leida.columnas = columnas
        n = 0
        for fila in filas:
            n += 1
            leida.con_valor.update(c for c, v in zip(columnas, fila) if v is not None)
        if contenido["recuentos"][f"{base}.{tabla}"] != n:
            raise ErrorExportacion("danado", nombre)
        if existe or local:
            conocidas = {f[1] for f in _info(cons[base], tabla)} if existe else set(local.COLUMNAS)
            espec = sincronizacion.TABLAS[base].get(tabla)
            if espec and espec["tipo"] != "clave":
                conocidas.add("uuid")   # un equipo que nunca se sincronizó no la tiene: se crea al importar
            for columna in columnas:
                if columna not in conocidas and columna in leida.con_valor:
                    if mas_nueva:
                        raise ErrorExportacion("version_nueva", f"columna {base}.{tabla}.{columna}")
                    sincronizacion._nombre(columna)
                    leida.anadir.append(columna)
        elif columnas:
            leida.crear = True
            leida.anadir = [sincronizacion._nombre(c) for c in columnas]
        faltan = _obligatorias(cons[base], tabla) - set(columnas) if existe else set()
        if n and faltan:
            raise ErrorExportacion("incompatible", f"falta {base}.{tabla}.{sorted(faltan)[0]}")
        datos[base][tabla] = leida
        hechos += 1
        if progreso:
            progreso(hechos, total)

    for f in ficheros if con_ficheros else ():
        destino = _Sumidero()
        cifrado_copias.leer_entrada(zf, f["nombre"] + cifrado_copias.EXTENSION, destino, claves)
        if destino.tam != f["tamano"] or destino.hash.hexdigest() != f["sha256"]:
            raise ErrorExportacion("danado", f["nombre"])
        hechos += 1
        if progreso:
            progreso(hechos, total)
    return datos


def _recuentos_actuales(cons):
    salida = {}
    for base in BASES:
        existentes = _existentes(cons[base])
        for tabla in _tablas_exportables(base):
            if tabla in existentes:
                t = sincronizacion._nombre(tabla)
                salida[f"{base}.{tabla}"] = cons[base].execute(
                    f"SELECT COUNT(*) FROM {t}{_donde(base, tabla)}").fetchone()[0]
    return salida


def comprobar(ruta, contrasena, carpeta=None, carpeta_fotos=None, carpeta_documentos=None, ruta_logo=None):
    """Descifra y valida TODO el fichero sin tocar nada. Devuelve los recuentos del fichero y los actuales del
    destino (para preguntar «vas a sustituir X por Y»)."""
    manifiesto = leer_manifiesto(ruta)
    with _errores():
        dir_temporal = os.path.dirname(os.path.abspath(sincro_nube.rutas_bd(carpeta)["mant"]))
        abiertos = []
        try:
            with zipfile.ZipFile(ruta) as zf:
                claves, contenido = _abrir(zf, contrasena, manifiesto)
                with sincro_nube._conexiones(carpeta) as cons:
                    _validar(zf, claves, contenido, cons, dir_temporal, abiertos,
                             _es_mas_nueva(manifiesto.get("version_app")))
                    actuales = _recuentos_actuales(cons)
        finally:
            for f in abiertos:
                f.close()
        return {"manifiesto": manifiesto, "empresa": contenido.get("empresa"),
                "recuentos": contenido["recuentos"], "ficheros": len(contenido["ficheros"]),
                "actuales": actuales,
                "ficheros_actuales": len(_ficheros_de(*_rutas(carpeta, carpeta_fotos, carpeta_documentos, ruta_logo)))}


# ---------------------------------------------------------------- importar

def _hacer_copia_previa(copia_previa):
    """Llama a [copia_previa] y exige que haya salido bien. Valen como «hecha»: no devolver nada (None: lo que
    hace la de MantPro Web cuando va bien), True, la ruta de un fichero que existe o un dict con "ok", sin "error"
    y sin "hecha" a False. Cualquier otra cosa (p. ej. el código de error que devuelve la web) es un fallo, igual
    que lanzar una excepción. Devuelve la ruta de la copia o ""."""
    if copia_previa is None:
        raise ErrorExportacion("copia_previa", "falta la copia previa")
    try:
        r = copia_previa()
    except Exception as e:
        raise ErrorExportacion("copia_previa", str(e)) from e
    if r is None or r is True:
        return ""
    if isinstance(r, (str, os.PathLike)) and os.path.isfile(r):
        return os.fspath(r)
    if isinstance(r, dict) and r.get("ok") and not r.get("error") and r.get("hecha") is not False:
        return ""
    raise ErrorExportacion("copia_previa", str(r))


# ----------------------------------------------- temporales de la importación

def _tiene_datos_de_antes(temporal):
    """True si dentro queda lo que había y no está confirmado que sobre (un fallo al deshacer o un apagón)."""
    try:
        nombres = os.listdir(temporal)
    except OSError:
        return False
    return _CONFIRMADO not in nombres and any(n.startswith("anterior_") or n == _COPIA_MANT for n in nombres)


def _borrar_restos(carpetas):
    """Quita los temporales de importaciones antiguas (de más de un día) que no guarden datos sin confirmar."""
    for carpeta in carpetas:
        try:
            nombres = os.listdir(carpeta)
        except OSError:
            continue
        for nombre in nombres:
            ruta = os.path.join(carpeta, nombre)
            try:
                viejo = nombre.startswith(_PREFIJO_TEMPORAL) and time.time() - os.path.getmtime(ruta) > _EDAD_RESTOS
            except OSError:
                continue
            if viejo and not _tiene_datos_de_antes(ruta):
                shutil.rmtree(ruta, ignore_errors=True)


class _Temporales:
    """Un temporal `.importando-*` junto a cada destino (mismo sistema de ficheros: se cambia renombrando), o
    todos dentro de [base] si no se puede escribir junto a los destinos."""

    def __init__(self, base=None):
        self.carpetas = {}
        self.base = base

    def para(self, destino):
        padre = self.base or os.path.dirname(destino)
        if padre not in self.carpetas:
            os.makedirs(padre, exist_ok=True)
            self.carpetas[padre] = tempfile.mkdtemp(prefix=_PREFIJO_TEMPORAL, dir=padre)
        return self.carpetas[padre]

    def confirmar(self):
        for temporal in self.carpetas.values():
            with contextlib.suppress(OSError):
                open(os.path.join(temporal, _CONFIRMADO), "w").close()

    def limpiar(self):
        """Borra los temporales salvo los que aún guarden lo de antes. Devuelve los que quedan en disco."""
        for temporal in self.carpetas.values():
            if not _tiene_datos_de_antes(temporal):
                shutil.rmtree(temporal, ignore_errors=True)
        return [t for t in self.carpetas.values() if os.path.exists(t)]


def _preparar_ficheros(zf, claves, ficheros, parejas, avanzar):
    """Deja en los temporales las carpetas nuevas ya cifradas con la clave de este equipo (y el logo, en claro:
    los informes PDF lo leen directamente), verificando el sha256 de cada fichero. [parejas] = {"fotos":
    (nuevo, actual), "documentos": …, "logo": …}. Devuelve los que este sistema no puede crear."""
    for que in ("fotos", "documentos"):
        cifrado_ficheros.carpeta_privada(parejas[que][0])
    omitidos = []
    for f in ficheros:
        nombre = f["nombre"]
        es_logo = nombre == f"ficheros/{NOMBRE_LOGO}"
        if es_logo:
            destino = parejas["logo"][0]
        else:
            que, relativa = nombre[len("ficheros/"):].split("/", 1)
            destino = os.path.join(parejas[que][0], *relativa.split("/"))
        if not es_logo and not _se_puede_crear(relativa):
            omitidos.append(_omitido(nombre))
            avanzar()
            continue
        os.makedirs(os.path.dirname(destino), mode=cifrado_ficheros.modo_carpeta(), exist_ok=True)
        claro = cifrado_ficheros.ruta_temporal_clara(destino)
        sumidero = _Sumidero()
        with open(claro, "wb") as salida:
            class _Doble:
                def write(self, datos):
                    sumidero.write(datos)
                    return salida.write(datos)
            cifrado_copias.leer_entrada(zf, nombre + cifrado_copias.EXTENSION, _Doble(), claves)
        if sumidero.tam != f["tamano"] or sumidero.hash.hexdigest() != f["sha256"]:
            raise ErrorExportacion("danado", nombre)
        if es_logo:
            os.replace(claro, destino)
        else:
            cifrado_ficheros.publicar(claro, destino)
        avanzar()
    return omitidos


def _mover(origen, destino):
    """Renombra; si el sistema no deja hacerlo entre esas dos carpetas (otro disco, o Landlock sin permiso para
    ello), copia junto al destino, lo pone de golpe y borra el origen."""
    try:
        os.replace(origen, destino)
        return
    except OSError as e:
        if e.errno != errno.EXDEV:
            raise
    temporal = cifrado_ficheros.ruta_temporal_clara(destino)      # el nombre de temporal que todos ignoran
    try:
        shutil.copy(origen, temporal)          # con sus permisos
        os.replace(temporal, destino)
    finally:
        with contextlib.suppress(OSError):
            os.remove(temporal)
    os.remove(origen)


def _mover_contenido(origen, destino, hechos):
    """Mueve el fichero [origen], o uno a uno los de la carpeta [origen], a [destino], sin mover las carpetas."""
    if os.path.isdir(origen):
        parejas = [(ruta, os.path.join(destino, *rel.split("/"))) for rel, ruta in _listar(origen)]
    else:
        parejas = [(origen, destino)] if os.path.lexists(origen) else []
    for de, a in parejas:
        os.makedirs(os.path.dirname(a), mode=cifrado_ficheros.modo_carpeta(), exist_ok=True)
        _mover(de, a)
        hechos.append((de, a))


def _cambiar_ficheros(parejas, temporales, hechos):
    """Para cada (nuevo, actual): aparta lo actual en su temporal y pone lo nuevo en su sitio. Cada paso se
    apunta en [hechos] para poder deshacerlo."""
    for que, (nuevo, actual) in parejas.items():
        viejo = os.path.join(temporales.para(actual), f"anterior_{que}")
        if temporales.base:
            _mover_contenido(actual, viejo, hechos)
            _mover_contenido(nuevo, actual, hechos)
            continue
        if os.path.lexists(actual):
            os.replace(actual, viejo)
            hechos.append((actual, viejo))
        if os.path.lexists(nuevo):
            os.replace(nuevo, actual)
            hechos.append((nuevo, actual))


def _deshacer_ficheros(hechos):
    for origen, destino in reversed(hechos):
        try:
            _mover(destino, origen)
        except OSError as e:         # lo que había se queda en su temporal (no se borra)
            print(f"Importación: no se ha podido deshacer el cambio de {destino}: {e}")


def _confirmar(con, base):
    con.execute("COMMIT")


def _sustituir_base(con, base, datos):
    """Borra las tablas sincronizables de [base] e inserta las filas del fichero (dentro de la transacción ya
    abierta). Los disparadores de la sincronización se quedan (lo anotan todo); el resto se quitan mientras
    tanto para que no retoquen las filas (p. ej. el que copia la sede de la máquina)."""
    disparadores = [(f[0], f[1]) for f in con.execute("SELECT name, sql FROM sqlite_master WHERE type = 'trigger'")
                    if not f[0].startswith("sync_") and f[1]]
    for nombre, _ in disparadores:
        con.execute(f"DROP TRIGGER {sincronizacion._nombre(nombre)}")
    for modulo in LOCALES_EXPORTADAS[base].values():
        for sentencia in modulo.ESQUEMA:
            con.execute(sentencia)
    existentes = _existentes(con)
    for tabla in LOCALES_EXPORTADAS[base]:          # sustituidas por las del fichero (o vacías si no las trae)
        con.execute(f"DELETE FROM {sincronizacion._nombre(tabla)}")
    for tabla in reversed(list(sincronizacion.TABLAS[base])):
        if tabla in existentes:
            con.execute(f"DELETE FROM {sincronizacion._nombre(tabla)}{_donde(base, tabla)}")
    if base == "mant" and "claves_nube" in existentes:     # contraseñas comprobadas de los usuarios de antes
        con.execute("DELETE FROM claves_nube")
    if base == "mant" and "sync_aplazados" in existentes:  # bajado de la nube y sin aplicar: ya no vale
        con.execute("DELETE FROM sync_aplazados")
    if base == "mant":      # el relleno de columnas nuevas ya no vale: traería de la nube lo que el fichero no trae
        for tabla in ("sync_relleno", "sync_refs_relleno"):
            if tabla in existentes:
                con.execute(f"DELETE FROM {tabla}")
        if "sync_columnas" in existentes:
            con.execute("UPDATE sync_columnas SET por_bajar = 0")
    exportables = _tablas_exportables(base)
    for tabla in exportables + [t for t in datos if t not in exportables]:
        if tabla not in datos:
            continue
        leida = datos[tabla]
        columnas, filas = _leer_json_tabla(leida.claro)
        t = sincronizacion._nombre(tabla)
        espec = sincronizacion.TABLAS[base].get(tabla, {"tipo": "suelta"})     # «suelta»: ya no es de MantPro
        if leida.crear:
            definiciones = ('"id" INTEGER PRIMARY KEY' if c == "id" else _comillas(c) for c in leida.anadir)
            con.execute(f"CREATE TABLE {_comillas(tabla)} ({', '.join(definiciones)})")
        else:
            if tabla not in exportables and tabla in existentes:
                con.execute(f"DELETE FROM {_comillas(tabla)}")
            for columna in leida.anadir:
                con.execute(f"ALTER TABLE {_comillas(tabla)} ADD COLUMN {_comillas(columna)}")
        if tabla not in existentes and not leida.crear:
            continue            # tabla desconocida sin columnas: no hay nada que crear
        destino = {f[1] for f in _info(con, tabla)}
        if espec["tipo"] in ("entidad", "inmutable", "enlace") and "uuid" in leida.con_valor and "uuid" not in destino:
            con.execute(f"ALTER TABLE {t} ADD COLUMN uuid TEXT")
            con.execute(f"CREATE UNIQUE INDEX IF NOT EXISTS idx_{t}_uuid ON {t}(uuid)")
            destino.add("uuid")
        comunes = [(i, c) for i, c in enumerate(columnas) if c in destino and c not in espec.get("ignorar", ())]
        if tabla == "config":           # los ajustes de este equipo (idioma, puerto…) no se tocan
            clave = columnas.index("clave")
            filas = (f for f in filas if f[clave] in sincronizacion.CONFIG_COMPARTIDA)
        if comunes:
            sql = (f"INSERT INTO {_comillas(tabla)} ({', '.join(_comillas(c) for _, c in comunes)}) "
                   f"VALUES ({', '.join('?' * len(comunes))})")
            con.executemany(sql, ([f[i] for i, _ in comunes] for f in filas))
    for _, sql in disparadores:
        con.execute(sql)


def _volcar_en_las_bases(cons, ruta_mant, datos, parejas, temporales, ruta, ruta_copia, huerfanos, avanzar):
    """Sustituye las dos bases y los ficheros de una vez: los ficheros se cambian con las dos transacciones aún
    abiertas y, si algo falla, se deshace todo. Entre los dos commits no hay transacción común (WAL): por si
    fallara el de almacen.db se guarda antes una copia de mantenimiento.db y se repone."""
    copia_mant = os.path.join(temporales.para(ruta_mant), _COPIA_MANT)
    actor = _actor(cons["mant"])
    hechos, mant_confirmada = [], False
    try:
        for base in BASES:
            cons[base].isolation_level = None
            cons[base].execute("PRAGMA foreign_keys = OFF")
        for base in BASES:
            cons[base].execute("BEGIN IMMEDIATE")
        resultado = conexion_bd.copiar_sin_cifrar(ruta_mant, copia_mant)
        if resultado != "ok":
            raise ErrorExportacion("es_e", f"copia de mantenimiento.db: {resultado}")
        for base in BASES:
            _sustituir_base(cons[base], base, datos[base])
            if base == "mant" and "config" in _existentes(cons[base]):     # fichero sin identidad: una nueva
                identidad_datos.guardar_si_falta(cons[base], identidad_datos.nueva())
            for f in cons[base].execute("PRAGMA foreign_key_check"):
                nombre = f"{base}.{f[0]}"
                huerfanos[nombre] = huerfanos.get(nombre, 0) + 1
            avanzar()
        _auditar(cons["mant"], actor, "importar_todo", os.path.basename(ruta),
                 f"Copia previa: {ruta_copia}" if ruta_copia else "")
        _cambiar_ficheros(parejas, temporales, hechos)
        _confirmar(cons["mant"], "mant")
        mant_confirmada = True
        _confirmar(cons["alma"], "alma")
    except BaseException:
        _deshacer_ficheros(hechos)
        for base in BASES:
            if cons[base].in_transaction:
                cons[base].execute("ROLLBACK")
        if mant_confirmada:
            try:
                conexion_bd.restaurar_desde_plano(copia_mant, ruta_mant)
            except Exception as e:      # noqa: BLE001  (la copia se queda en su temporal)
                print(f"Importación: no se ha podido reponer mantenimiento.db: {e}")
                raise
        with contextlib.suppress(OSError):
            os.remove(copia_mant)
        raise
    temporales.confirmar()
    with contextlib.suppress(OSError):
        os.remove(copia_mant)


def importar(ruta, contrasena, carpeta=None, copia_previa=None, progreso=None, carpeta_fotos=None,
             carpeta_documentos=None, ruta_logo=None, carpeta_temporales=None, usuario=None):
    """SUSTITUYE todos los datos de [carpeta] por los de [ruta]. [copia_previa] es obligatorio: si falla no se
    toca nada. Vale como «hecha» que no devuelva nada (None), True, la ruta de la copia o un dict con "ok" (sin
    "error" ni "hecha" a False); ver _hacer_copia_previa. Devuelve el resumen {"recuentos", "ficheros",
    "omitidos": [ficheros que este sistema no puede crear], "huerfanos": {"base.tabla": n},
    "columnas_anadidas": ["base.tabla.columna" que no existían aquí],
    "copia_previa": ruta o ""}. No hace falta llamar antes a comprobar(), aunque la interfaz lo hará para
    preguntar. Si quedan temporales en disco tras un error, sus rutas van en el detalle. [carpeta_temporales]:
    ver la cabecera del módulo."""
    usuarios.exigir_admin(usuario)
    manifiesto = leer_manifiesto(ruta)
    temporales, abiertos = _Temporales(carpeta_temporales and os.path.abspath(carpeta_temporales)), []
    try:
        with _errores():
            actuales = dict(zip(("fotos", "documentos", "logo"),
                                _rutas(carpeta, carpeta_fotos, carpeta_documentos, ruta_logo)))
            ruta_mant = os.path.abspath(sincro_nube.rutas_bd(carpeta)["mant"])
            _borrar_restos({temporales.base} if temporales.base else
                           {os.path.dirname(r) for r in [ruta_mant, *actuales.values()]})
            with zipfile.ZipFile(ruta) as zf:
                claves, contenido = _abrir(zf, contrasena, manifiesto)
                ficheros = contenido["ficheros"]
                total, hechos = len(ficheros) + len(BASES), [0]

                def avanzar():
                    hechos[0] += 1
                    if progreso:
                        progreso(hechos[0], total)

                with sincro_nube._conexiones(carpeta) as cons:
                    datos = _validar(zf, claves, contenido, cons, os.path.dirname(ruta_mant), abiertos,
                                     _es_mas_nueva(manifiesto.get("version_app")), con_ficheros=False)
                trae_logo = any(f["nombre"] == f"ficheros/{NOMBRE_LOGO}" for f in ficheros)
                parejas = {que: (os.path.join(temporales.para(actual), f"nuevo_{que}"), actual)
                           for que, actual in actuales.items() if que != "logo" or trae_logo}
                omitidos = _preparar_ficheros(zf, claves, ficheros, parejas, avanzar)

            ruta_copia = _hacer_copia_previa(copia_previa)

            huerfanos = {}
            with sincro_nube._conexiones(carpeta) as cons:
                _volcar_en_las_bases(cons, ruta_mant, datos, parejas, temporales, ruta, ruta_copia, huerfanos,
                                     avanzar)
            identidad_datos.invalidar()
    except ErrorExportacion as e:
        restos = temporales.limpiar()
        if restos:
            raise ErrorExportacion(e.codigo, " ".join([e.detalle, *restos]).strip()) from e
        raise
    finally:
        for f in abiertos:
            f.close()
        temporales.limpiar()
    return {"recuentos": contenido["recuentos"], "ficheros": len(ficheros) - len(omitidos), "omitidos": omitidos,
            "huerfanos": huerfanos, "copia_previa": ruta_copia,
            "columnas_anadidas": [f"{b}.{t}.{c}" for b in BASES for t, leida in datos[b].items()
                                  for c in leida.anadir]}
