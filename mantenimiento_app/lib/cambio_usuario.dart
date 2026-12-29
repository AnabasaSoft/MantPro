// -*- coding: utf-8 -*-
// SPDX-License-Identifier: AGPL-3.0-or-later
//
// MantPro - Sistema de Mantenimiento Preventivo (cambio de usuario en el mismo móvil)
// Copyright (C) 2026 Daniel Serrano Armenta (AnabasaSoft) <anabasasoft@gmail.com>
// https://github.com/AnabasaSoft/MantPro
//
// Este programa es software libre: puedes redistribuirlo y/o modificarlo bajo
// los términos de la Licencia Pública General Affero de GNU publicada por la
// Free Software Foundation, ya sea la versión 3 de la Licencia o (a tu
// elección) cualquier versión posterior.
//
// Este programa se distribuye con la esperanza de que sea útil, pero SIN
// NINGUNA GARANTÍA; ni siquiera la garantía implícita de COMERCIABILIDAD o
// IDONEIDAD PARA UN PROPÓSITO PARTICULAR. Consulta la Licencia Pública
// General Affero de GNU para más detalles.
//
// Deberías haber recibido una copia de la Licencia Pública General Affero de
// GNU junto con este programa. Si no, consulta <https://www.gnu.org/licenses/>.

/// Cambio de usuario en el mismo móvil (lógica pura, sin pantallas).
///
/// Regla: los cambios sin enviar del usuario anterior nunca se pierden ni se suben a nombre de otro.
/// Aquí vive la clasificación de las claves de SharedPreferences en tres grupos:
///  - COLAS: cambios sin enviar al servidor (son de un usuario concreto).
///  - CACHÉS DE USUARIO: lo que el servidor devolvió a ese usuario (se borran al cambiar de usuario).
///  - DEL DISPOSITIVO: todo lo demás (dirección del PC, idioma, alta, certificado, ajustes...): no se toca.
/// Las claves `aparte_<id>_<clave>` guardan las colas de un usuario que ya no está en el móvil.
library;

import 'dart:async';
import 'dart:convert';
import 'package:shared_preferences/shared_preferences.dart';
import 'identidad_datos.dart';

/// Colas de LISTA con cambios sin enviar. Si alguna tiene algo, hay cambios sin enviar.
const List<String> clavesColas = [
  'registros_pendientes',      // trabajos nuevos (POST /api/upload)
  'cola_nuevos',               // altas de pendientes
  'cola_ediciones',            // ediciones de pendientes
  'cola_salida',               // pendientes completados
  'cola_borrados',             // borrados de pendientes (por id)
  'cola_borrados_ref',         // borrados de pendientes creados sin conexión (por ref)
  'cola_revertir',             // reversiones de trabajos del historial
  'historial_cola_ediciones',  // ediciones de trabajos del historial
  'avisos_cola_completados',   // avisos completados
  'avisos_cola_restaurar',     // avisos completados que se deshacen
  'cola_lecturas',             // lecturas de contadores
  'cola_papelera_restaurar',   // restauraciones de la papelera (van antes que las demás)
];

/// Datos que acompañan a las colas (mapas de identificadores): van y vuelven con ellas, pero no cuentan
/// como «cambio sin enviar» por sí solos.
const List<String> clavesColasAuxiliares = [
  'avisos_cola_restaurar_ops',
  'uuids_cola_borrados',
  'uuids_avisos_cola_restaurar',
  'checklist_borradores',      // listas de comprobación a medias del usuario
  'papelera_local',            // copias de lo borrado en este móvil (con su borrado en cola_borrados*)
  'papelera_mapa',             // id temporal -> id real de lo restaurado
];

/// Todo lo que se aparta/recupera con las colas de un usuario.
List<String> get clavesColasCompletas => [...clavesColas, ...clavesColasAuxiliares];

/// Lo que el usuario VE de sus cambios sin enviar: las cachés sobre las que se pintan sus ediciones, avisos
/// completados y pendientes creados sin conexión, y los mapas de fotos/etiquetas locales de la cola. Si se
/// apartan sus colas se aparta también esto, para que al volver (aunque sea sin conexión) lo vea igual que antes.
/// Siguen siendo cachés de usuario: se borran al cambiar de usuario (después de apartarlas).
const List<String> clavesVistaDeColas = [
  'trabajos_pc',
  'avisos_cache',
  'historial_cache',
  'fotos_locales_map',
  'fotos_despues_locales_map',
  'galeria_locales_map',
  'tags_locales_map',
  'papelera_cache',
];

/// Todo lo que se recupera al volver un usuario con cosas apartadas.
List<String> get clavesApartables => [...clavesColasCompletas, ...clavesVistaDeColas];

/// Cachés de datos del usuario (lo que el servidor le devolvió). Se borran al cambiar de usuario.
const List<String> clavesCachesUsuario = [
  'historial_cache',
  'trabajos_pc',
  'avisos_cache',
  'dashboard_cache',
  'checklists_cache',
  'maquinas_cache',
  'maquinas_cache_nube',
  'repuestos_cache',
  'especialidades_cache',
  'contratas_cache',
  'sedes_cache',
  'sede_elegida',
  'sede_elegida_uuid',
  'documentos_cache',
  'papelera_cache',
  'historial_maquinas_marca',   // cuándo se bajaron por última vez los trabajos de todas las máquinas
  'stock_materiales_cache_busqueda',
  // Mapas ref -> fotos/etiquetas locales de los trabajos pendientes
  'fotos_locales_map',
  'fotos_despues_locales_map',
  'galeria_locales_map',
  'tags_locales_map',
];

/// Prefijos de cachés de usuario (una clave por máquina, etc.).
const List<String> prefijosCachesUsuario = ['historial_maquina_'];

/// Claves del dispositivo que NO se tocan nunca (documentación; ni las colas ni las cachés las incluyen):
/// pc_ip_url, pc_huella, ruta_*, movil_id_propio, movil_adj_*, alta_movil_codigo, is_dark_mode, idioma,
/// update_*, pendientes_solo_mios, anuncios_*, cola_anuncios_vistos, documentos_huellas, datos_usuario_*, auth_*.
const String prefijoAparte = 'aparte_';

String claveAparte(int usuarioId, String clave) => '$prefijoAparte${usuarioId}_$clave';

bool _vacio(String? crudo) {
  if (crudo == null || crudo.isEmpty) return true;
  try {
    final v = json.decode(crudo);
    if (v is List) return v.isEmpty;
    if (v is Map) return v.isEmpty;
    return v == null;
  } catch (_) {
    return false;   // algo ilegible: se trata como contenido, no se pierde
  }
}

/// La copia de lo borrado: no es una cola, pero sus «recuperar» pendientes son cambios sin enviar.
const String _claveBorrado = 'papelera_local';

int _porRecuperar(SharedPreferences prefs) {
  try {
    final v = json.decode(prefs.getString(_claveBorrado) ?? '[]');
    return v is List ? v.where((e) => e is Map && e['recuperar'] == true).length : 0;
  } catch (_) {
    return 0;
  }
}

/// true si alguna cola tiene cambios sin enviar (o queda algo por recuperar de la papelera).
bool hayCambiosSinEnviar(SharedPreferences prefs) =>
    clavesColas.any((c) => !_vacio(prefs.getString(c))) || _porRecuperar(prefs) > 0;

/// Borra las cachés del usuario y vacía sus colas. No toca las claves del dispositivo ni `aparte_*`.
Future<void> borrarDatosDeUsuario(SharedPreferences prefs) async {
  for (final c in [...clavesCachesUsuario, ...clavesColasCompletas, kClaveIdentidad, kClaveDuenoColas, kClaveHeredados]) {
    if (prefs.containsKey(c)) await prefs.remove(c);
  }
  for (final k in prefs.getKeys().toList()) {
    if (k.startsWith(prefijoAparte)) continue;
    if (prefijosCachesUsuario.any(k.startsWith)) await prefs.remove(k);
  }
}

/// Une dos contenidos JSON de una cola: listas (sin repetir elementos iguales, primero los de [a]) o mapas
/// (gana [b] en las claves repetidas). Si alguno es ilegible o de otro tipo, se queda con [b] sin perder [a]
/// cuando se pueda.
String? _fusionar(String? a, String? b) {
  if (_vacio(a)) return _vacio(b) ? null : b;
  if (_vacio(b)) return a;
  try {
    final x = json.decode(a!), y = json.decode(b!);
    if (x is List && y is List) {
      final vistos = <String>{};
      final unida = [];
      for (final e in [...x, ...y]) {
        if (vistos.add(json.encode(e))) unida.add(e);
      }
      return json.encode(unida);
    }
    if (x is Map && y is Map) return json.encode({...x, ...y});
  } catch (_) {}
  return b;
}

/// Mueve las [claves] (por defecto todas las colas) del usuario [usuarioId] a `aparte_<id>_<clave>`,
/// fusionando con lo que ya hubiera apartado. Las colas quedan vacías.
Future<void> apartarColas(SharedPreferences prefs, int usuarioId, [Iterable<String>? claves]) async {
  for (final c in claves ?? clavesColasCompletas) {
    final actual = prefs.getString(c);
    if (actual == null) continue;
    final destino = claveAparte(usuarioId, c);
    if (!_vacio(actual)) {
      final fusion = _fusionar(prefs.getString(destino), actual);
      if (fusion != null) await prefs.setString(destino, fusion);
    }
    await prefs.remove(c);
  }
}

/// Aparta TODO lo del usuario [usuarioId] que le hace falta para seguir con sus cambios sin enviar: colas,
/// auxiliares y, si había cambios sin enviar, también lo que ve de ellos ([clavesVistaDeColas]). Nada se envía.
Future<void> apartarDatosDeUsuario(SharedPreferences prefs, int usuarioId) async {
  final habia = hayCambiosSinEnviar(prefs);
  await apartarColas(prefs, usuarioId);
  if (habia) {
    // Sus colas se llevan la identidad de los datos con los que se hicieron (ver identidad_datos.dart).
    final identidad = prefs.getString(kClaveIdentidad);
    if (identidad != null) await prefs.setString(claveAparte(usuarioId, kClaveIdentidad), identidad);
    // La vista se COPIA (no se mueve): las cachés las borra después borrarDatosDeUsuario.
    for (final c in clavesVistaDeColas) {
      final v = prefs.getString(c);
      if (v != null) await prefs.setString(claveAparte(usuarioId, c), v);
    }
  }
}

/// Devuelve a sus colas lo apartado para [usuarioId], fusionándolo con lo que haya en ellas (lo apartado,
/// que es más antiguo, va primero). Quita las claves `aparte_<id>_*`. true si recuperó algo.
Future<bool> recuperarColasApartadas(SharedPreferences prefs, int usuarioId) async {
  var algo = false;
  for (final c in clavesApartables) {
    final origen = claveAparte(usuarioId, c);
    final apartado = prefs.getString(origen);
    if (apartado == null) continue;
    final fusion = _fusionar(apartado, prefs.getString(c));
    if (fusion != null) { await prefs.setString(c, fusion); algo = true; }
    await prefs.remove(origen);
  }
  final identidad = prefs.getString(claveAparte(usuarioId, kClaveIdentidad));
  if (identidad != null) {
    if (algo) await prefs.setString(kClaveIdentidad, identidad);
    await prefs.remove(claveAparte(usuarioId, kClaveIdentidad));
  }
  return algo;
}

// ---------------------------------------------------------------- datos distintos en el servidor

/// Dueño de las colas que se quedaron sin decidir al entrar con otros datos en el servidor.
const String kClaveDuenoColas = 'datos_dueno_colas';

/// Cambios que ya estaban en las colas en ese momento (los «heredados»): el `op` de cada entrada o, en las que
/// no lo tienen (ids sueltos y entradas antiguas), su contenido (ver [claveRechazo]). No se tocan las entradas.
const String kClaveHeredados = 'datos_heredados';

/// Mientras dura «Enviar igualmente»: la identidad con la que se hicieron los cambios, para recuperarla si la
/// app se cierra a medias.
const String kClaveEnvioEnCurso = 'datos_envio_identidad';

/// Lo del usuario actual que se aparta un momento mientras se envía lo heredado.
const String _prefijoMios = 'datos_mios_';
const String _claveBorradores = 'checklist_borradores';

/// Cuántos cambios sin enviar hay en las colas.
int contarCambiosSinEnviar(SharedPreferences prefs) {
  var n = _porRecuperar(prefs);
  for (final c in clavesColas) {
    final crudo = prefs.getString(c);
    if (_vacio(crudo)) continue;
    try {
      final v = json.decode(crudo!);
      n += v is List ? v.length : 1;
    } catch (_) {
      n += 1;
    }
  }
  return n;
}

String _marca(String cola, Object? e) {
  // Lo de la papelera cambia de estado al sincronizar: se reconoce por su id.
  if (cola == _claveBorrado && e is Map) return '$cola|${e['id']}';
  final op = e is Map ? e['op'] : null;
  return op is String && op.isNotEmpty ? op : claveRechazo(cola, e);
}

/// Apunta como heredado todo lo que hay en las colas. El dueño que queda es el primero que se apuntó.
Future<void> marcarHeredados(SharedPreferences prefs, int dueno) async {
  final marcas = <String>{...?prefs.getStringList(kClaveHeredados)};
  for (final c in [...clavesColas, _claveBorrado]) {
    try {
      final v = json.decode(prefs.getString(c) ?? '[]');
      if (v is List) marcas.addAll(v.map((e) => _marca(c, e)));
    } catch (_) {}
  }
  await prefs.setStringList(kClaveHeredados, marcas.toList());
  if (!prefs.containsKey(kClaveDuenoColas)) await prefs.setInt(kClaveDuenoColas, dueno);
}

/// Devuelve a sus colas lo apartado un momento por [enviarHeredados] (también si la app se cerró a medias).
Future<void> devolverMios(SharedPreferences prefs) async {
  final vieja = prefs.getString(kClaveEnvioEnCurso);
  if (vieja != null) {
    await prefs.setString(kClaveIdentidad, vieja);
    await prefs.remove(kClaveEnvioEnCurso);
  }
  for (final c in [...clavesColas, _claveBorrado, _claveBorradores]) {
    final mio = prefs.getString('$_prefijoMios$c');
    if (mio == null) continue;
    final fusion = _fusionar(prefs.getString(c), mio);
    if (fusion != null) await prefs.setString(c, fusion);
    await prefs.remove('$_prefijoMios$c');
  }
}

/// «Enviar igualmente»: manda los cambios como los de un cambio de usuario en modo rescate (autor genérico en
/// trabajos nuevos y completados; un 403 no descarta nada). Lo que el servidor rechace se aparta para su dueño,
/// con la identidad con la que se hizo. Si algo se queda sin respuesta (red), no cambia nada y se volverá a
/// preguntar. Lo que el usuario [actual] haya apuntado después de heredar las colas no entra en el envío.
/// [enviar] recorre las colas (main.dart). true si no queda nada por decidir.
Future<bool> enviarHeredados(SharedPreferences prefs, {required int actual, required Future<void> Function() enviar}) async {
  await devolverMios(prefs);
  final dueno = prefs.getInt(kClaveDuenoColas) ?? prefs.getInt('datos_usuario_id') ?? actual;
  final vieja = prefs.getString(kClaveIdentidad);
  final heredados = prefs.getStringList(kClaveHeredados)?.toSet() ?? <String>{};
  if (vieja != null) await prefs.setString(kClaveEnvioEnCurso, vieja);
  final borradores = prefs.getString(_claveBorradores);
  if (borradores != null) {
    await prefs.setString('$_prefijoMios$_claveBorradores', borradores);
    await prefs.remove(_claveBorradores);
  }
  if (dueno != actual) {
    for (final c in [...clavesColas, _claveBorrado]) {
      try {
        final v = json.decode(prefs.getString(c) ?? '[]');
        if (v is! List) continue;
        final mios = v.where((e) => !heredados.contains(_marca(c, e))).toList();
        if (mios.isEmpty) continue;
        await prefs.setString('$_prefijoMios$c', json.encode(mios));
        await prefs.setString(c, json.encode(v.where((e) => heredados.contains(_marca(c, e))).toList()));
      } catch (_) {}
    }
  }
  try {
    await aceptarIdentidadServidor(prefs);
    EstadoEnvio.reiniciar();
    EstadoEnvio.modo = ModoEnvio.rescate;
    await enviar();
    if (quedanSinRespuesta(prefs, EstadoEnvio.conRespuesta)) return false;
    if (hayCambiosSinEnviar(prefs)) {
      if (vieja != null) await prefs.setString(kClaveIdentidad, vieja);
      await apartarDatosDeUsuario(prefs, dueno);
      await aceptarIdentidadServidor(prefs);
    }
    for (final c in [kClaveEnvioEnCurso, kClaveDuenoColas, kClaveHeredados]) {
      await prefs.remove(c);
    }
    return true;
  } finally {
    EstadoEnvio.modo = ModoEnvio.normal;
    await devolverMios(prefs);
  }
}

/// «Descartar»: quita lo que cuenta el diálogo (las colas) y lo que se ve de ello. Las listas de comprobación
/// a medias no cuentan y se quedan.
Future<void> descartarCambiosSinEnviar(SharedPreferences prefs) async {
  await devolverMios(prefs);
  final borradores = prefs.getString(_claveBorradores);
  await borrarDatosDeUsuario(prefs);
  if (borradores != null) await prefs.setString(_claveBorradores, borradores);
}

/// true si hay algo apartado para [usuarioId].
bool hayColasApartadas(SharedPreferences prefs, int usuarioId) =>
    clavesApartables.any((c) => prefs.containsKey(claveAparte(usuarioId, c)));

/// `message` del cuerpo JSON de una respuesta del servidor, o null si no es JSON o no lo trae.
String? motivoDeRespuesta(String? cuerpo) {
  if (cuerpo == null || cuerpo.isEmpty) return null;
  try {
    final v = json.decode(cuerpo);
    if (v is Map) {
      final m = v['message'];
      if (m is String && m.trim().isNotEmpty) return m.trim();
    }
  } catch (_) {}
  return null;
}

/// Texto de la lista de cambios rechazados: «descripción: motivo» (o solo la descripción).
String descripcionConMotivo(String descripcion, [String? motivo]) =>
    (motivo == null || motivo.isEmpty) ? descripcion : '$descripcion: $motivo';

/// Descripción de un trabajo nuevo para el aviso de rechazo: su título o, si no tiene, el principio de los
/// detalles (60 caracteres).
String descripcionDeTrabajo(String? titulo, String? detalles) {
  final t = (titulo ?? '').trim();
  if (t.isNotEmpty) return t;
  final d = (detalles ?? '').trim();
  return d.length > 60 ? d.substring(0, 60) : d;
}

// ---------------------------------------------------------------- modo de envío

/// Cómo se está enviando la cola: normal; con la sesión del usuario anterior en memoria (un 401 no cierra
/// sesión, solo marca su token como no válido); o en modo rescate (token del usuario nuevo: los trabajos
/// nuevos y los completados salen con autor genérico y un 403 deja el cambio en la cola para apartarlo).
enum ModoEnvio { normal, anterior, rescate }

/// ¿Qué hacer con un 403 según el modo? En «anterior» y «rescate» nunca se descarta ni se avisa: el cambio
/// se queda en la cola y se aparta para su dueño. Solo en modo normal el 403 es un rechazo definitivo.
bool apartarEn403(ModoEnvio modo) => modo != ModoEnvio.normal;

/// ¿Cuenta una respuesta como «el servidor respondió» a ese cambio? En los modos del cambio de usuario, sí
/// salvo el 401 (sesión no válida: es como no haber podido enviarlo).
bool cuentaComoRespuesta(ModoEnvio modo, int codigo) => modo != ModoEnvio.normal && codigo != 401;

/// Espera máxima de una petición mientras se envían los cambios de otro usuario: 60 s más 1 s por cada 256 KB
/// del cuerpo (ficheros incluidos), con un máximo de 15 minutos.
Duration esperaEnvio(int bytesDelCuerpo) {
  final extra = bytesDelCuerpo <= 0 ? 0 : bytesDelCuerpo ~/ (256 * 1024);
  final seg = 60 + extra;
  return Duration(seconds: seg > 900 ? 900 : seg);
}

/// Una petición de una época anterior (la sesión cambió mientras se enviaba) debe abortar.
bool epocaVigente(Object? epocaDeLaPeticion, int epocaActual) =>
    epocaDeLaPeticion is! int || epocaDeLaPeticion == epocaActual;

/// Lanzada por las peticiones de una sincronización de otra época: el cambio se queda en la cola.
class EpocaCambiada implements Exception {
  @override
  String toString() => 'EpocaCambiada';
}

/// Cerrojo: ejecuta una a una (en orden de llegada) las funciones que se le pasan.
class CerrojoEnvio {
  Future<void> _ultimo = Future<void>.value();

  Future<T> ejecutar<T>(Future<T> Function() f) => ejecutarLiberable((_) => f());

  /// Como [ejecutar], pero [f] recibe una función para soltar el cerrojo antes de terminar (p. ej. al acabar
  /// la fase de envío y empezar la descarga). Soltarlo dos veces no hace nada.
  Future<T> ejecutarLiberable<T>(Future<T> Function(void Function() liberar) f) {
    final anterior = _ultimo;
    final libre = Completer<void>();
    _ultimo = libre.future;
    void liberar() {
      if (!libre.isCompleted) libre.complete();
    }
    return () async {
      try { await anterior; } catch (_) {}
      try {
        return await f(liberar);
      } finally {
        liberar();
      }
    }();
  }
}

class EstadoEnvio {
  static ModoEnvio modo = ModoEnvio.normal;
  /// Se incrementa al cerrar sesión y al instalar una sesión: cada envío la comprueba antes de cada petición.
  static int epoca = 0;
  static void nuevaEpoca() => epoca++;
  /// Serializa las sincronizaciones y la entrada de un usuario con cambios de otro.
  static final CerrojoEnvio cerrojo = CerrojoEnvio();
  static bool tokenAnteriorNoValido = false;
  /// Cambios que han recibido alguna respuesta HTTP del servidor (sea la que sea) en los modos «anterior» y
  /// «rescate» (ver [claveRechazo]). Un cambio que sigue en la cola y NO está aquí no tuvo respuesta (red, timeout).
  static final Set<String> conRespuesta = {};

  static void reiniciar() {
    modo = ModoEnvio.normal;
    tokenAnteriorNoValido = false;
    conRespuesta.clear();
  }
}

/// Identificador estable de un elemento de una cola (las lecturas, por su `uid`).
String claveRechazo(String cola, Object? elemento) =>
    '$cola|${elemento is Map && elemento['uid'] != null ? 'uid:${elemento['uid']}' : json.encode(elemento)}';

/// true si alguna cola de lista conserva algún elemento que NO está en [conRespuesta]: es decir, algo que
/// no tuvo respuesta del servidor (red, timeout). Lo que quedó con respuesta de error (400, 403, 409, 500...)
/// no cuenta: no bloquea el cambio de usuario, se aparta.
bool quedanSinRespuesta(SharedPreferences prefs, Set<String> conRespuesta) {
  for (final c in clavesColas) {
    final crudo = prefs.getString(c);
    if (_vacio(crudo)) continue;
    try {
      final v = json.decode(crudo!);
      if (v is List) {
        if (v.any((e) => !conRespuesta.contains(claveRechazo(c, e)))) return true;
      } else {
        return true;
      }
    } catch (_) {
      return true;
    }
  }
  return false;
}

// ---------------------------------------------------------------- historial de la API

List<String> _textos(dynamic v) =>
    v is List ? v.where((e) => e != null && e.toString().isNotEmpty).map((e) => e.toString()).toList() : <String>[];

/// Convierte un elemento de /api/historial en el mapa que se guarda en `historial_cache` (y en
/// `historial_maquina_<id>`).
Map<String, dynamic> mapaHistorialDeApi(Map<dynamic, dynamic> i) => <String, dynamic>{
      'id': i['id'], 'titulo': "${i['fecha']}", 'detalles': i['descripcion'],
      'tags': i['tags'], 'serverImageName': i['foto'], 'serverImageNameDespues': i['foto_d'],
      'serverFotosExtra': _textos(i['fotos']), 'imagePath': i['raw_desc'], 'maquinaId': i['maquina_id'],
      'maquinaNombre': i['maquina_nombre'], 'checklist': i['checklist'], 'materiales': i['materiales'] ?? [],
      'minutosTrabajo': i['minutos_trabajo'], 'personas': i['personas'] ?? 1, 'sedeId': i['sede_id'],
      'uuid': i['uuid'], 'maquinaUuid': i['maquina_id_uuid'], 'contrataId': i['contrata_id'],
      'contrataNombre': i['contrata_nombre'], 'contrataUuid': i['contrata_id_uuid'], 'serverFirma': i['firma'],
      'firmaNombre': i['firma_nombre'], 'firmaMotivo': i['firma_motivo'], 'usuario': i['usuario'],
    };

/// Une dos listas de trabajos del historial sin repetir por `id`: primero [a], y de [b] solo los que no estén.
List<Map<String, dynamic>> unirPorId(Iterable<Map<String, dynamic>> a, Iterable<Map<String, dynamic>> b) {
  final vistos = <String>{};
  final r = <Map<String, dynamic>>[];
  for (final m in [...a, ...b]) {
    if (vistos.add('${m['id']}')) r.add(m);
  }
  return r;
}

/// Valida la respuesta de `/api/historial?con_maquina=1` y devuelve sus items, o null si no hay que fiarse: un
/// servidor viejo ignora el parámetro (y no trae `con_maquina: true`) y devolvería solo los trabajos propios, lo
/// que borraría cachés buenas. También es null si algún item no trae `maquina_id`.
List<Map<String, dynamic>>? itemsConMaquinaValidos(dynamic body) {
  if (body is! Map || body['con_maquina'] != true || body['items'] is! List) return null;
  final r = <Map<String, dynamic>>[];
  for (final i in body['items'] as List) {
    if (i is! Map || i['maquina_id'] == null) return null;
    r.add(Map<String, dynamic>.from(i));
  }
  return r;
}

/// Agrupa los trabajos de `/api/historial?con_maquina=1` por máquina, ya convertidos con [mapaHistorialDeApi].
/// Conserva el orden de [items] (más recientes primero), quita los repetidos por `id`, deja como mucho
/// [maxPorMaquina] por máquina e ignora los que no traen máquina.
Map<int, List<Map<String, dynamic>>> agruparTrabajosPorMaquina(List<Map<String, dynamic>> items,
    {int maxPorMaquina = 200}) {
  final r = <int, List<Map<String, dynamic>>>{};
  final vistos = <String>{};
  for (final i in items) {
    final m = mapaHistorialDeApi(i);
    final id = m['maquinaId'];
    if (id is! int) continue;
    if (m['id'] != null && !vistos.add('${m['id']}')) continue;
    final lista = r.putIfAbsent(id, () => <Map<String, dynamic>>[]);
    if (lista.length < maxPorMaquina) lista.add(m);
  }
  return r;
}
