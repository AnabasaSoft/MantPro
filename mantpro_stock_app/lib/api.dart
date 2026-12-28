// -*- coding: utf-8 -*-
// SPDX-License-Identifier: AGPL-3.0-or-later
//
// MantPro Stock - Gestión de almacén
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

import 'conexion_segura.dart';
import 'rutas_servidor.dart';
import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:math';
import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart';
import 'package:device_info_plus/device_info_plus.dart';
import 'package:http/http.dart' as http;
import 'package:path/path.dart' as path;
import 'package:path_provider/path_provider.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'modelos.dart';
import 'i18n/strings.dart';
import 'sincronizador.dart';
import 'almacenes.dart';
import 'identidad_datos.dart';

/// true = hay sesión iniciada. AuthGate lo escucha para mostrar login o app.
final ValueNotifier<bool> sesionNotifier = ValueNotifier(false);

/// Se incrementa cada vez que se refrescan los roles del usuario desde el PC
/// (ver AuthService.refrescarRoles). Las pantallas que muestran u ocultan
/// botones según el rol lo escuchan para actualizarse solas, sin necesidad
/// de cerrar y volver a abrir sesión cuando cambian los permisos en el PC.
final ValueNotifier<int> rolesActualizadosNotifier = ValueNotifier(0);

/// Se incrementa cada vez que cambian los datos de stock que ven las
/// pantallas: al terminar de verdad una sincronización con el PC (no cuando se
/// salta por falta de conexión) y al guardar en el móvil un alta, edición,
/// borrado o movimiento (ver [avisarCambioLocal]). Las pantallas lo escuchan
/// para refrescarse desde la caché local.
final ValueNotifier<int> datosSincronizadosNotifier = ValueNotifier(0);

/// Avisa a las pantallas de que se acaba de guardar un cambio en el móvil,
/// para que las listas (almacén, bajo mínimo...) lo reflejen al momento sin
/// esperar a sincronizar con el PC.
void avisarCambioLocal() => datosSincronizadosNotifier.value++;

/// Sabe si el PC está accesible ahora mismo, para no hacer esperar al usuario
/// en cada lectura o escritura cuando trabaja sin conexión: un sondeo rápido
/// de 1,5 s (abrir el socket del servidor) decide, y el resultado se recuerda
/// unos segundos. Sin esto, cada llamada esperaba su propio timeout (4–20 s)
/// antes de caer a la caché, y la sincronización periódica volvía a refrescar
/// las pantallas aunque no hubiera conexión, repitiendo todas esas esperas.
class ConexionPC {
  static bool? _accesible;
  static DateTime _comprobadoEn = DateTime.fromMillisecondsSinceEpoch(0);
  static Future<bool>? _sondeoEnCurso;
  static const _validez = Duration(seconds: 20);

  /// Estado de la conexión para la interfaz (icono de usuario en verde o en
  /// rojo): null mientras no se ha comprobado aún.
  static final ValueNotifier<bool?> estado = ValueNotifier(null);

  static bool get sinConexion => _accesible == false;

  /// Error de red en una petición ya lanzada: con el PC vivo (contestó hace poco, sin estar en la nube) está
  /// ocupado, no caído, y no se marca fallo; se reintentará en la siguiente pasada.
  static void alErrorDeRed(Object e) {
    if (!esErrorDeRed(e)) return;
    if (!RutasServidor.enNube.value && RutasServidor.pcVivo()) return;
    marcarFallo();
  }

  static void marcarFallo() {
    _accesible = false;
    _comprobadoEn = DateTime.now();
    estado.value = false;
    // Con ruta de nube, se vuelve a decidir entre el PC y la nube (sin ella no hace nada).
    unawaited(RutasServidor.alFallar());
  }

  /// Olvida lo recordado (p. ej. «sin conexión», válido 20 s): al cambiar de ruta hay que volver a probar.
  static void olvidarEstado() {
    _accesible = null;
    _comprobadoEn = DateTime.fromMillisecondsSinceEpoch(0);
  }

  static void marcarExito() {
    _accesible = true;
    _comprobadoEn = DateTime.now();
    estado.value = true;
  }

  /// true si el error es de red (PC apagado, otra wifi, sin cobertura...), y
  /// no un error del servidor ya conectado.
  static bool esErrorDeRed(Object e) =>
      e is SocketException || e is TimeoutException || e is http.ClientException || e is HandshakeException;

  /// [forzar] ignora el resultado recordado (la sincronización periódica lo
  /// usa para detectar en cuanto vuelve la conexión).
  static Future<bool> accesible(String ip, {bool forzar = false}) {
    if (!forzar && _accesible != null && DateTime.now().difference(_comprobadoEn) < _validez) {
      return Future.value(_accesible!);
    }
    return _sondeoEnCurso ??= _sondear(ip).whenComplete(() => _sondeoEnCurso = null);
  }

  static Future<bool> _sondear(String ip) async {
    try {
      final uri = Uri.parse(ip.contains('://') ? ip : '$esquemaPC://$ip');
      final socket = await Socket.connect(uri.host, uri.hasPort ? uri.port : (uri.scheme == 'https' ? 443 : 80),
          timeout: const Duration(milliseconds: 1500));
      socket.destroy();
      marcarExito();
      return true;
    } catch (_) {
      marcarFallo();
      return false;
    }
  }
}

/// Se lanza en las lecturas cuando el PC no está accesible, para ir directos
/// a la caché sin intentar la petición.
class _SinConexionPC implements Exception {}

/// Lista de descripciones de cambios pendientes que el PC ha rechazado por
/// falta de permisos (p. ej. el admin le ha quitado el rol de almacén al
/// usuario después de que dejara algo en la cola offline). main.dart escucha
/// este notificador para avisar al usuario con un diálogo, ya que si no se
/// notifica el cambio se pierde en silencio.
final ValueNotifier<List<String>> permisoDenegadoNotifier = ValueNotifier([]);

/// Cambia cada vez que se guarda un aviso de la cola (revisión descartada o alta en otro almacén);
/// main.dart lo escucha para mostrarlo en cuanto la app esté en primer plano.
final ValueNotifier<int> avisosColaNotifier = ValueNotifier(0);

/// t() con texto por defecto, por si la clave aún no está en i18n/strings.dart.
String tt(String clave, String defecto) {
  final v = t(clave);
  return v == clave ? defecto : v;
}

/// Modelo del móvil (p.ej. "Samsung SM-G991B"), para distinguir sesiones en
/// "Sesiones de dispositivos" cuando hay varios móviles con la misma app.
Future<String> _nombreDispositivo() async {
  try {
    final infoPlugin = DeviceInfoPlugin();
    if (Platform.isAndroid) {
      final info = await infoPlugin.androidInfo;
      return '${info.manufacturer} ${info.model}'.trim();
    }
    if (Platform.isIOS) {
      final info = await infoPlugin.iosInfo;
      return info.name.isNotEmpty ? info.name : info.utsname.machine;
    }
  } catch (_) {}
  return 'Android';
}

const _canalMovil = MethodChannel('mantpro/movil');

/// Identificador del móvil, el mismo para MantPro y MantPro Stock (ANDROID_ID,
/// por canal nativo): así el PC sabe que las dos apps están en el mismo móvil
/// y puede adjudicárselo a un técnico. Si no hay forma de leerlo, se genera
/// uno aleatorio y se guarda para esta instalación.
Future<String> _idMovil() async {
  try {
    final id = await _canalMovil.invokeMethod<String>('idMovil');
    if (id != null && id.isNotEmpty) return id;
  } catch (_) {}
  final prefs = await SharedPreferences.getInstance();
  var propio = prefs.getString('movil_id_propio');
  if (propio == null) {
    final azar = Random.secure();
    propio = 'i-${List.generate(16, (_) => azar.nextInt(16).toRadixString(16)).join()}';
    await prefs.setString('movil_id_propio', propio);
  }
  return propio;
}

class AuthService {
  static String? token;
  static String? nombre;
  static String? login;
  static String? rol;
  static List<String> roles = [];
  static int? usuarioId;

  static bool get autenticado => token != null && token!.isNotEmpty;

  /// Solo admin y almacén pueden dar de alta/editar artículos y registrar movimientos de stock.
  /// Un usuario puede tener varios roles a la vez (p.ej. técnico y almacén).
  static bool get puedeGestionarAlmacen => roles.contains('admin') || roles.contains('almacen');
  /// Los precios de los artículos solo los cambia un administrador.
  static bool get esAdmin => roles.contains('admin');

  // El token de sesión va en el almacenamiento seguro del sistema (Keystore
  // de Android), no en SharedPreferences en claro, para que no se pueda leer
  // copiando los datos de la app. El resto de la sesión (nombre, roles) no
  // es secreto y sigue en SharedPreferences.
  static const _almacenSeguro = FlutterSecureStorage();

  /// Token guardado. Si viene de una versión anterior (en SharedPreferences),
  /// lo pasa al almacenamiento seguro y lo borra de donde estaba.
  static Future<String?> _leerToken(SharedPreferences prefs) async {
    try {
      final seguro = await _almacenSeguro.read(key: 'auth_token');
      if (seguro != null && seguro.isNotEmpty) return seguro;
      final antiguo = prefs.getString('auth_token');
      if (antiguo != null && antiguo.isNotEmpty) {
        await _almacenSeguro.write(key: 'auth_token', value: antiguo);
        await prefs.remove('auth_token');
      }
      return antiguo;
    } catch (_) {
      // Si el almacén seguro falla (raro: p. ej. tras restaurar el móvil),
      // se sigue con lo que haya, y el usuario vuelve a iniciar sesión.
      return prefs.getString('auth_token');
    }
  }

  static Future<void> cargar() async {
    final prefs = await SharedPreferences.getInstance();
    token = await _leerToken(prefs);
    nombre = prefs.getString('auth_nombre');
    login = prefs.getString('auth_login');
    rol = prefs.getString('auth_rol');
    roles = prefs.getStringList('auth_roles') ?? (rol != null ? [rol!] : []);
    usuarioId = prefs.getInt('auth_id');
  }

  static Map<String, String> cabeceras() =>
      token != null ? {'Authorization': 'Bearer $token'} : {};

  /// Técnico al que el administrador ha adjudicado este móvil ({login, nombre}), o null.
  static Map<String, String>? movilAdjudicado;

  static Future<void> _guardarAdjudicado(SharedPreferences prefs, dynamic datos) async {
    if (datos is Map && datos['login'] != null) {
      movilAdjudicado = {'login': '${datos['login']}', 'nombre': '${datos['nombre'] ?? datos['login']}'};
      await prefs.setString('movil_adj_login', movilAdjudicado!['login']!);
      await prefs.setString('movil_adj_nombre', movilAdjudicado!['nombre']!);
    } else {
      movilAdjudicado = null;
      await prefs.remove('movil_adj_login');
      await prefs.remove('movil_adj_nombre');
    }
  }

  /// Lee lo último que se supo del técnico de este móvil (vale sin conexión).
  static Future<void> cargarAdjudicado() async {
    final prefs = await SharedPreferences.getInstance();
    final l = prefs.getString('movil_adj_login');
    movilAdjudicado = l == null ? null : {'login': l, 'nombre': prefs.getString('movil_adj_nombre') ?? l};
  }

  /// Pregunta al PC, sin sesión, a quién está adjudicado el móvil. Sin conexión
  /// se queda lo guardado.
  static Future<void> consultarAdjudicado(String ip) async {
    try {
      final res = await http.post(
        Uri.parse('$esquemaPC://$ip/api/movil/adjudicado'),
        headers: {'Content-Type': 'application/json'},
        body: json.encode(conAlta({'dispositivo_id': await _idMovil()}, await altaPendiente())),
      ).timeout(const Duration(seconds: 4));
      await alRecibirRespuestaAlta(res.body);
      final datos = json.decode(res.body) as Map<String, dynamic>;
      if (res.statusCode == 200 && datos['status'] == 'ok') {
        await _guardarAdjudicado(await SharedPreferences.getInstance(), datos['movil_adjudicado']);
      }
    } catch (_) {}
  }

  static Future<String?> iniciarSesion(String ip, String usuario, String password) async {
    empezarIntentoPC();
    try {
      // Con ruta de nube: el PC si responde y, si no, la nube (sin ella no cambia nada).
      await RutasServidor.resolver();
      ip = (await SharedPreferences.getInstance()).getString(RutasServidor.claveActiva) ?? ip;
      final res = await http.post(
        Uri.parse('$esquemaPC://$ip/api/login'),
        headers: {'Content-Type': 'application/json'},
        body: json.encode(conAlta({
          'login': usuario,
          'password': password,
          'dispositivo': '${await _nombreDispositivo()} (Stock)',
          'dispositivo_id': await _idMovil(),
        }, await altaPendiente())),
      ).timeout(const Duration(seconds: 10));
      await alRecibirRespuestaAlta(res.body);

      final datos = json.decode(res.body) as Map<String, dynamic>;
      if (res.statusCode == 200 && datos['status'] == 'ok') {
        // Un operario (solo avisa de pendientes, desde MantPro) no usa el almacén: se cierra esa sesión y se avisa
        final rolesRecibidos = (datos['usuario']['roles'] as List?)?.map((r) => r.toString()).toList() ?? [];
        if (rolesRecibidos.contains('operario') &&
            !rolesRecibidos.any((r) => r == 'admin' || r == 'tecnico' || r == 'almacen')) {
          try {
            await http.post(Uri.parse('$esquemaPC://$ip/api/logout'),
                headers: {'Authorization': 'Bearer ${datos['token']}'}).timeout(const Duration(seconds: 5));
          } catch (_) {}
          return tt('login_operario_sin_stock',
              'Tu usuario es de operario: solo puede avisar de trabajos pendientes desde la app MantPro.');
        }
        final prefs = await SharedPreferences.getInstance();
        token = datos['token'];
        nombre = datos['usuario']['nombre'];
        login = datos['usuario']['login'];
        rol = datos['usuario']['rol'];
        roles = (datos['usuario']['roles'] as List?)?.map((r) => r.toString()).toList() ??
            [rol ?? 'tecnico'];
        usuarioId = datos['usuario']['id'];
        await prefs.setInt('auth_id', usuarioId ?? 0);
        await _almacenSeguro.write(key: 'auth_token', value: token!);
        await prefs.setString('auth_nombre', nombre ?? '');
        await prefs.setString('auth_login', login ?? '');
        await prefs.setString('auth_rol', rol ?? 'tecnico');
        await prefs.setStringList('auth_roles', roles);
        // Si hay cambios sin enviar hechos con otros datos, su identidad no se toca y MainScreen pregunta.
        await liberarRetenidos(prefs);
        await anotarIdentidad(prefs, datos['identidad_datos'] as String?, hayPendientes: hayCambiosSinEnviar(prefs));
        await _guardarAdjudicado(prefs, datos['movil_adjudicado']);
        await RutasServidor.marcarInicioSesion();
        sesionNotifier.value = true;
        return null;
      }
      if (datos['error'] == 'bloqueado') {
        return tt('login_bloqueado', 'Demasiados intentos fallidos. Espera {min} minutos y vuelve a probar.')
            .replaceAll('{min}', '${datos['minutos'] ?? 15}');
      }
      if (datos['error'] == 'movil_adjudicado') {
        return tt('login_movil_adjudicado', 'Este móvil está adjudicado a {nombre}.')
            .replaceAll('{nombre}', '${datos['tecnico'] ?? ''}');
      }
      if (datos['error'] == 'movil_no_dado_de_alta') {
        return tt('login_movil_no_dado_de_alta',
            'Este móvil no está dado de alta en MantPro. Pide al responsable un QR de alta en Sesiones de dispositivos y escanéalo.');
      }
      if (datos['error'] == 'limite_moviles') {
        return tt('login_limite_moviles', 'Se ha alcanzado el máximo de móviles del plan de MantPro Cloud.');
      }
      // Empresa suspendida en la nube: con el PC a mano se entra por él.
      if (await RutasServidor.siSuspendida(res.statusCode, res.body)) return await iniciarSesion(ip, usuario, password);
      if (res.statusCode == 402 || res.statusCode >= 500) {
        return tt('login_nube_no_disponible', 'MantPro Cloud no está disponible ahora. Conéctate a la WiFi del PC.');
      }
      if (datos['error'] == 'credenciales') return tt('login_error', 'Usuario o contraseña incorrectos.');
      return datos['message'] ?? tt('login_error', 'Usuario o contraseña incorrectos.');
    } catch (e) {
      if (certificadoCambiado.value != null) return kErrorCertificadoCambiado;
      if (await RutasServidor.hayNube()) {
        return tt('login_sin_conexion_nube',
            'No se pudo conectar con el PC ni con MantPro Cloud. Comprueba la WiFi o la conexión a internet.');
      }
      return tt('login_sin_conexion',
          'No se pudo conectar con el PC. Comprueba la WiFi y que MantPro esté abierto.');
    }
  }

  static Future<void> cerrarSesion({String? ip}) async {
    if (ip != null && token != null) {
      try {
        await http.post(Uri.parse('$esquemaPC://$ip/api/logout'), headers: cabeceras())
            .timeout(const Duration(seconds: 5));
      } catch (_) {}
    }
    final prefs = await SharedPreferences.getInstance();
    await prefs.remove('auth_token');
    try { await _almacenSeguro.delete(key: 'auth_token'); } catch (_) {}
    await prefs.remove('auth_nombre');
    await prefs.remove('auth_login');
    await prefs.remove('auth_rol');
    await prefs.remove('auth_roles');
    await prefs.remove('auth_id');
    token = null; nombre = null; login = null; rol = null; roles = []; usuarioId = null;
    sesionNotifier.value = false;
  }

  /// Vuelve a preguntar al PC quién soy (roles incluidos) sin necesidad de
  /// reintroducir la contraseña. Si el PC cambia el rol de este usuario (por
  /// ejemplo le añade "almacén"), el móvil lo detecta solo la próxima vez que
  /// se llame a esto, sin tener que cerrar y volver a abrir sesión.
  static Future<void> refrescarRoles() async {
    if (!autenticado) return;
    try {
      final prefs = await SharedPreferences.getInstance();
      final ip = prefs.getString('pc_ip_url');
      if (ip == null) return;
      final res = await httpGetAuth(Uri.parse('$esquemaPC://$ip/api/yo')).timeout(const Duration(seconds: 8));
      if (res.statusCode != 200) return;
      final datos = json.decode(res.body);
      if (datos['status'] != 'ok') return;
      final nuevosRoles = ((datos['usuario']['roles'] as List?) ?? [])
          .map((r) => r.toString())
          .toList();
      if (nuevosRoles.isEmpty) return;
      nuevosRoles.sort();
      final actuales = List<String>.from(roles)..sort();
      if (listEquals(nuevosRoles, actuales)) return;
      roles = ((datos['usuario']['roles'] as List?) ?? []).map((r) => r.toString()).toList();
      rol = datos['usuario']['rol'];
      await prefs.setStringList('auth_roles', roles);
      await prefs.setString('auth_rol', rol ?? 'tecnico');
      rolesActualizadosNotifier.value++;
    } catch (_) {
      // Sin conexión con el PC: se sigue trabajando con los roles conocidos.
    }
  }
}

/// Si el PC responde 401, el token ya no vale: cerramos sesión y volvemos al login.
Future<void> comprobar401(int codigo) async {
  // Licencia de la nube caducada o suspendida, servidor caído...: se vuelve a decidir entre el PC y la nube.
  if (RutasServidor.esFalloDeRuta(codigo)) unawaited(RutasServidor.alFallar());
  if (codigo == 401) {
    // El PC y la nube se pasan las sesiones con retraso: un 401 de la otra ruta justo después de entrar no es real.
    if (await RutasServidor.sesionEnGracia()) {
      unawaited(RutasServidor.resolver());       // esa ruta aún no me conoce: se usa la otra
      return;
    }
    await AuthService.cerrarSesion();
  }
}

/// true si [url] apunta al host del PC vinculado (no a la nube ni a otro sitio): solo esas respuestas son latido del PC.
bool urlEsDelPc(Uri url) => esHostDelPC(url.host, hostPC);

/// Latido del PC: llamar al recibir cualquier respuesta HTTP de [url]; solo cuenta si es la ruta del PC.
void marcarLatidoSiEsDelPc(Uri url, int codigo) {
  if (urlEsDelPc(url)) RutasServidor.marcarRespuestaPc(exito: codigo < 500);
}

Future<http.Response> httpGetAuth(Uri url) async {
  final res = await http.get(url, headers: AuthService.cabeceras());
  marcarLatidoSiEsDelPc(url, res.statusCode);
  ConexionPC.marcarExito();
  if (res.statusCode < 500) alRecibirRespuestaDelPC();
  await anotarRespuestaIdentidad(res.headers);
  unawaited(RutasServidor.siSuspendida(res.statusCode, res.body));
  await comprobar401(res.statusCode);
  return res;
}

/// Latido ligero cada pocos segundos mientras la app está abierta: le dice al
/// PC que sigue conectada (columna "Conexión" de "Sesiones de dispositivos")
/// y actualiza al momento el icono de usuario verde/rojo. No sincroniza datos.
bool _latidoEnCurso = false;

Future<void> latidoPC() async {
  if (!AuthService.autenticado || _latidoEnCurso) return;   // sin solapes: el PC ocupado tarda en contestar
  _latidoEnCurso = true;
  try {
    await _latidoPC();
  } finally {
    _latidoEnCurso = false;
  }
}

Future<void> _latidoPC() async {
  await RutasServidor.tictac();         // con la nube activa, vuelve a probar el PC cada minuto
  final ip = (await SharedPreferences.getInstance()).getString('pc_ip_url');
  if (ip == null) return;
  try {
    await httpGetAuth(Uri.parse('$esquemaPC://$ip/api/yo')).timeout(const Duration(seconds: 10));
  } catch (e) {
    ConexionPC.alErrorDeRed(e);
  }
}

/// Avisa al PC de que la app pasa a segundo plano o se cierra, para que en
/// "Sesiones de dispositivos" salga "Sin conexión" al momento. Si no llega (sin
/// red), el PC lo deduce igualmente al dejar de recibir latidos.
Future<void> avisarDesconexionPC() async {
  if (!AuthService.autenticado) return;
  final ip = (await SharedPreferences.getInstance()).getString('pc_ip_url');
  if (ip == null) return;
  try {
    await http.post(Uri.parse('$esquemaPC://$ip/api/desconectar'), headers: AuthService.cabeceras())
        .timeout(const Duration(seconds: 2));
  } catch (_) {}
}

class ApiException implements Exception {
  final String mensaje;
  ApiException(this.mensaje);
  @override
  String toString() => mensaje;
}

// Claves de SharedPreferences para la caché de lectura y las colas de
// escrituras pendientes de sincronizar con el PC (igual que en la app de
// trabajos: se guarda todo como JSON y SincronizadorStock lo va vaciando).
// Las del almacén van por almacén (sufijo del elegido, ver almacenes.dart).
String get kStockCacheEstructura => 'stock_cache_estructura${sufijoAlmacen()}';
String get kStockCacheZonas => 'stock_cache_zonas${sufijoAlmacen()}';
String get kStockCacheMateriales => 'stock_cache_materiales${sufijoAlmacen()}';
String get kStockCacheBajoMinimo => 'stock_cache_bajo_minimo${sufijoAlmacen()}';
const String kStockCacheRepuestos = 'stock_cache_repuestos';
/// Identificador único de una operación de la cola, creado al meterla en ella. Viaja en la cabecera
/// X-MantPro-Op y el PC la aplica una sola vez aunque el móvil la mande varias (se perdió la respuesta,
/// o la cola se vació por dos sitios a la vez: el envío inmediato y la sincronización en segundo plano).
String nuevaOperacion() {
  final r = Random.secure();
  final azar = List.generate(4, (_) => r.nextInt(1 << 16).toRadixString(36).padLeft(4, '0')).join();
  return 'st-${DateTime.now().microsecondsSinceEpoch.toRadixString(36)}-$azar';
}

/// Cabecera con el identificador de [item] (vacía para lo que se metió en la cola antes de existir esto).
Map<String, String> cabeceraOperacion(Map item) {
  final op = item['op'];
  return op is String && op.isNotEmpty ? {'X-MantPro-Op': op} : const {};
}

const String kStockColaNuevos = 'stock_cola_nuevos';
const String kStockColaEdiciones = 'stock_cola_ediciones';
const String kStockColaMovimientos = 'stock_cola_movimientos';
const String kStockColaBorrados = 'stock_cola_borrados';
/// uuid de los artículos de la cola de borrados (que solo guarda ids): {id: uuid}
const String kStockUuidsBorrados = 'stock_cola_borrados_uuid';
// Revisión diaria del almacén (los 5 artículos al azar): la cola lleva una
// entrada por revisión (clave 'uid'); 'stock_revision_hoy' guarda la de hoy
// para poder seguirla si se sale y se vuelve a entrar el mismo día.
const String kStockColaRevisiones = 'stock_cola_revisiones';
const String kStockRevisionHoy = 'stock_revision_hoy';
// Avisos pendientes de mostrar sobre lo que el PC hizo con algo de la cola porque su almacén se borró:
// {tipo: 'revision' (descartada; almacen, fecha) | 'alta' (guardado en otro; articulo, almacen, destino)}. Persisten hasta que el usuario los ve con la app en primer plano.
const String kStockAvisosCola = 'stock_avisos_revision_descartada';

/// uuid (el mismo en el PC y en la nube: el id es de cada base) del registro [id] de una respuesta
/// guardada en el móvil en [clave], bajando por las listas de [camino] (p. ej. estanterías > baldas).
/// Se guarda con cada cambio al crearlo, de la misma lista de la que se eligió el id, para que el PC
/// o la nube lo apliquen al registro correcto aunque se envíe por la otra ruta.
String? uuidEnCache(SharedPreferences prefs, String clave, List<String> camino, int? id) {
  if (id == null) return null;
  dynamic raiz;
  try { raiz = json.decode(prefs.getString(clave) ?? 'null'); } catch (_) { return null; }
  var nivel = <dynamic>[raiz];
  for (final k in camino) {
    nivel = [for (final n in nivel) if (n is Map && n[k] is List) ...(n[k] as List)];
  }
  for (final e in nivel) {
    if (e is Map && e['id'] == id && e['uuid'] is String) return e['uuid'] as String;
  }
  return null;
}

String? uuidDeMaterial(SharedPreferences prefs, int? id) =>
    uuidEnCache(prefs, kStockCacheMateriales, const ['materiales'], id) ??
    uuidEnCache(prefs, kStockCacheBajoMinimo, const ['materiales'], id);

/// Los uuid de la ubicación elegida (sección o balda) y del almacén, para un alta o una edición.
Map<String, String> uuidsUbicacion(SharedPreferences prefs, Map<String, String> campos, {bool conAlmacen = false}) {
  final sec = uuidEnCache(prefs, kStockCacheEstructura, const ['estanterias', 'baldas', 'secciones'], int.tryParse(campos['seccion_id'] ?? ''));
  final bal = uuidEnCache(prefs, kStockCacheEstructura, const ['estanterias', 'baldas'], int.tryParse(campos['balda_id'] ?? ''));
  final alm = conAlmacen ? AlmacenesCache.uuid(almacenElegidoNotifier.value) : null;
  return {
    if (sec != null) 'seccion_id_uuid': sec,
    if (bal != null) 'balda_id_uuid': bal,
    if (alm != null) 'almacen_id_uuid': alm,
  };
}

List<Map<String, dynamic>> leerColaMapas(SharedPreferences prefs, String key) {
  final s = prefs.getString(key);
  if (s == null) return [];
  return List<Map<String, dynamic>>.from(json.decode(s) as List);
}

List<int> leerColaIds(SharedPreferences prefs, String key) {
  final s = prefs.getString(key);
  if (s == null) return [];
  return List<int>.from(json.decode(s) as List);
}

// ---------------------------------------------------------------- datos distintos en el servidor (identidad_datos.dart)

const List<String> _colasStock = [
  kStockColaNuevos, kStockColaEdiciones, kStockColaMovimientos, kStockColaBorrados, kStockColaRevisiones,
];

/// Cambios que el PC rechazó por permisos al «Enviar igualmente»: se quedan en sus colas, marcados («cola|valor»)
/// para no reintentarlos, con la identidad con la que se hicieron.
const String kStockRetenidos = 'datos_retenidos';
const String kStockRetenidosIdentidad = 'datos_retenidos_identidad';
/// Mientras dura «Enviar igualmente»: la identidad de antes, para recuperarla si algo se queda sin enviar.
const String kStockEnvioIdentidad = 'datos_envio_identidad';

String _marca(String cola, Object? e) => '$cola|${json.encode(e)}';

bool estaRetenido(SharedPreferences prefs, String cola, Object? elemento) =>
    prefs.getStringList(kStockRetenidos)?.contains(_marca(cola, elemento)) ?? false;

Future<void> retener(SharedPreferences prefs, String cola, Object? elemento) async {
  await prefs.setStringList(kStockRetenidos, [...?prefs.getStringList(kStockRetenidos), _marca(cola, elemento)]);
  final identidad = prefs.getString(kStockEnvioIdentidad);
  if (identidad != null) await prefs.setString(kStockRetenidosIdentidad, identidad);
}

/// Al entrar un usuario: lo retenido vuelve a contar, con su identidad de antes, y se volverá a preguntar.
Future<void> liberarRetenidos(SharedPreferences prefs) async {
  if (prefs.getStringList(kStockRetenidos) == null) return;
  final identidad = prefs.getString(kStockRetenidosIdentidad);
  if (identidad != null) await prefs.setString(kClaveIdentidad, identidad);
  await prefs.remove(kStockRetenidos);
  await prefs.remove(kStockRetenidosIdentidad);
}

/// Cuántos cambios sin enviar hay en las colas (sin los retenidos).
int contarCambiosSinEnviar(SharedPreferences prefs) {
  var n = 0;
  for (final c in _colasStock) {
    try {
      n += (json.decode(prefs.getString(c) ?? '[]') as List).where((e) => !estaRetenido(prefs, c, e)).length;
    } catch (_) {
      n += 1;   // algo ilegible: cuenta como contenido
    }
  }
  return n;
}

bool hayCambiosSinEnviar(SharedPreferences prefs) => contarCambiosSinEnviar(prefs) > 0;

/// Sube cuando un envío descubre que el servidor tiene otros datos que los de los cambios sin enviar.
final ValueNotifier<int> datosDistintosNotifier = ValueNotifier(0);

/// Anota la identidad de los datos de una respuesta; con [avisar] (envíos) pregunta si no es la de los cambios.
Future<void> anotarRespuestaIdentidad(Map<String, String> cabeceras, {bool avisar = false}) async {
  final identidad = identidadDeRespuesta(cabeceras);
  if (identidad == null) return;
  final prefs = await SharedPreferences.getInstance();
  final distinta = await anotarIdentidad(prefs, identidad, hayPendientes: hayCambiosSinEnviar(prefs));
  if (distinta && avisar) datosDistintosNotifier.value++;
}

/// Cabeceras de un envío de la cola: la sesión y con qué datos se hizo el cambio.
Future<Map<String, String>> cabecerasEnvio() async =>
    {...AuthService.cabeceras(), ...cabeceraDatos(await SharedPreferences.getInstance())};

/// Descarta los cambios sin enviar (solo tras confirmarlo el usuario).
Future<void> descartarCambiosSinEnviar() async {
  final prefs = await SharedPreferences.getInstance();
  final claves = prefs.getKeys().where((k) => k.startsWith(kStockRevisionHoy)).toList();
  for (final c in claves) {
    await prefs.remove(c);
  }
  for (final c in _colasStock) {
    List<dynamic> quedan = const [];
    try {
      quedan = (json.decode(prefs.getString(c) ?? '[]') as List).where((e) => estaRetenido(prefs, c, e)).toList();
    } catch (_) {}
    if (quedan.isEmpty) {
      await prefs.remove(c);
    } else {
      await prefs.setString(c, json.encode(quedan));
    }
  }
  if (prefs.getStringList(kStockRetenidos) == null) await prefs.remove(kStockUuidsBorrados);
  await aceptarIdentidadServidor(prefs);
  avisarCambioLocal();
}

/// Todas las llamadas al backend de stock del PC (comparte servidor y login con MantPro).
class StockApi {
  static Future<String> _ip() async {
    final prefs = await SharedPreferences.getInstance();
    final ip = prefs.getString('pc_ip_url');
    if (ip == null) throw ApiException(tt('msg_sin_conexion_pc', 'Sin conexión con el PC'));
    return ip;
  }

  static Future<List<Estanteria>> obtenerEstructura() async {
    try {
      final ip = await _ip();
      if (!await ConexionPC.accesible(ip)) throw _SinConexionPC();
      final res = await httpGetAuth(Uri.parse('$esquemaPC://$ip/api/stock/estructura').replace(queryParameters: paramsAlmacen()))
          .timeout(const Duration(seconds: 4));
      final datos = json.decode(res.body);
      if (res.statusCode != 200 || datos['status'] != 'ok') {
        throw ApiException(datos['message'] ?? t('msg_error_cargar_estructura'));
      }
      final prefs = await SharedPreferences.getInstance();
      await prefs.setString(kStockCacheEstructura, res.body);
      return (datos['estanterias'] as List).map((e) => Estanteria.fromJson(e)).toList();
    } on ApiException {
      rethrow;
    } catch (e) {
      if (ConexionPC.esErrorDeRed(e)) ConexionPC.marcarFallo();
      final cache = await _cacheEstructura();
      if (cache != null) return cache;
      throw ApiException(tt('msg_sin_conexion_pc', 'Sin conexión con el PC'));
    }
  }

  static Future<List<Estanteria>?> _cacheEstructura() async {
    final prefs = await SharedPreferences.getInstance();
    final s = prefs.getString(kStockCacheEstructura);
    if (s == null) return null;
    final datos = json.decode(s);
    return (datos['estanterias'] as List).map((e) => Estanteria.fromJson(e)).toList();
  }

  static Future<List<Zona>> obtenerZonas() async {
    try {
      final ip = await _ip();
      if (!await ConexionPC.accesible(ip)) throw _SinConexionPC();
      final res = await httpGetAuth(Uri.parse('$esquemaPC://$ip/api/stock/zonas').replace(queryParameters: paramsAlmacen()))
          .timeout(const Duration(seconds: 4));
      final datos = json.decode(res.body);
      if (res.statusCode != 200 || datos['status'] != 'ok') {
        throw ApiException(datos['message'] ?? t('msg_error_cargar_zonas'));
      }
      final prefs = await SharedPreferences.getInstance();
      await prefs.setString(kStockCacheZonas, res.body);
      return (datos['zonas'] as List).map((z) => Zona.fromJson(z)).toList();
    } on ApiException {
      rethrow;
    } catch (e) {
      if (ConexionPC.esErrorDeRed(e)) ConexionPC.marcarFallo();
      final cache = await _cacheZonas();
      if (cache != null) return cache;
      throw ApiException(tt('msg_sin_conexion_pc', 'Sin conexión con el PC'));
    }
  }

  static Future<List<Zona>?> _cacheZonas() async {
    final prefs = await SharedPreferences.getInstance();
    final s = prefs.getString(kStockCacheZonas);
    if (s == null) return null;
    final datos = json.decode(s);
    return (datos['zonas'] as List).map((z) => Zona.fromJson(z)).toList();
  }

  static Future<List<Articulo>?> _cacheMateriales() async {
    final prefs = await SharedPreferences.getInstance();
    final s = prefs.getString(kStockCacheMateriales);
    if (s == null) return null;
    final datos = json.decode(s);
    return (datos['materiales'] as List).map((m) => Articulo.fromJson(m)).toList();
  }

  /// Aplica sobre [base] las escrituras que aún no se han podido enviar al PC:
  /// ediciones y movimientos de artículos existentes, y artículos nuevos
  /// (con id negativo temporal) que todavía no tienen id real del servidor.
  static Future<List<Articulo>> _conPendientes(List<Articulo> base) async {
    final prefs = await SharedPreferences.getInstance();
    final ediciones = leerColaMapas(prefs, kStockColaEdiciones);
    final movimientos = leerColaMapas(prefs, kStockColaMovimientos);
    final nuevos = leerColaMapas(prefs, kStockColaNuevos);
    final borrados = leerColaIds(prefs, kStockColaBorrados);
    // Los artículos borrados en el móvil desaparecen al momento aunque el PC
    // todavía no haya confirmado el borrado (se retira de la cola en cuanto
    // haya conexión).
    var lista = List<Articulo>.from(base)..removeWhere((a) => borrados.contains(a.id));

    for (final e in ediciones) {
      final idx = lista.indexWhere((a) => a.id == e['id']);
      if (idx == -1) continue;
      final a = lista[idx];
      final borraFoto = e['borrarFoto'] == true;
      // Si la edición movió el artículo a una balda sin elegir sección, el PC
      // todavía no le ha dado sección: hasta entonces se ubica por la balda
      // (como un alta sin conexión), en vez de seguir mostrando la antigua.
      final seccionNueva = int.tryParse('${e['seccion_id']}');
      final baldaNueva = seccionNueva == null ? int.tryParse('${e['balda_id']}') : null;
      lista[idx] = Articulo(
        id: a.id,
        codigo: e['codigo'] ?? a.codigo,
        nombre: e['nombre'] ?? a.nombre,
        descripcion: e['descripcion'] ?? a.descripcion,
        unidad: e['unidad'] ?? a.unidad,
        stockActual: a.stockActual,
        stockMinimo: double.tryParse('${e['stock_minimo']}') ?? a.stockMinimo,
        seccionId: seccionNueva ?? (baldaNueva != null ? null : a.seccionId),
        baldaIdPendiente: baldaNueva ?? a.baldaIdPendiente,
        // Mientras la edición esté pendiente de enviar, el nombre de foto del
        // servidor puede no reflejar todavía un cambio de foto hecho sin
        // conexión (o un borrado pedido sin conexión): se refleja aparte en
        // fotoLocal, que la pantalla muestra con prioridad si existe.
        foto: borraFoto ? null : a.foto,
        ubicacion: a.ubicacion,
        precio: e.containsKey('precio') ? double.tryParse('${e['precio']}'.replaceAll(',', '.')) : a.precio,
        fotoLocal: borraFoto ? null : (e['fotoPath'] as String?),
      );
    }

    for (final m in movimientos) {
      final idx = lista.indexWhere((a) => a.id == m['materialId']);
      if (idx == -1) continue;
      final cantidad = double.tryParse('${m['cantidad']}') ?? 0;
      final delta = m['tipo'] == 'salida' ? -cantidad : cantidad;
      lista[idx] = lista[idx].conStockAjustado(delta);
    }

    for (final n in nuevos) {
      final localId = n['localId'] as int;
      final seccionId = int.tryParse('${n['seccion_id']}');
      lista.add(Articulo(
        // Id temporal estable (basado en el localId de la cola, no en la
        // posición en la lista) para poder editarlo o borrarlo mientras
        // sigue pendiente de enviar al PC.
        id: -localId,
        codigo: n['codigo'] ?? '',
        nombre: n['nombre'] ?? '',
        descripcion: n['descripcion'] ?? '',
        unidad: n['unidad'] ?? '',
        stockActual: double.tryParse('${n['stock_inicial']}') ?? 0,
        stockMinimo: double.tryParse('${n['stock_minimo']}') ?? 0,
        seccionId: seccionId,
        foto: null,
        ubicacion: '',
        precio: double.tryParse('${n['precio'] ?? ''}'.replaceAll(',', '.')),
        // Si no se eligió sección se guardó la balda: como sin conexión no
        // existe todavía ninguna sección (ni implícita) donde colgarlo, el
        // árbol lo tiene que ubicar por balda en vez de por sección.
        baldaIdPendiente: seccionId == null ? int.tryParse('${n['balda_id']}') : null,
        fotoLocal: n['fotoPath'] as String?,
      ));
    }
    return lista;
  }

  /// Artículos que el móvil ya tiene guardados (con lo pendiente de enviar),
  /// sin preguntar al PC: para comprobaciones que no deben esperar a la red.
  static Future<List<Articulo>> materialesLocales() async =>
      _conPendientes(await _cacheMateriales() ?? []);

  /// Máquinas que llevan este artículo como repuesto ({maquina, cantidad,
  /// notas}), de la caché que se descarga al sincronizar: funciona sin conexión.
  static Future<List<Map<String, dynamic>>> maquinasDeArticulo(int materialId) async {
    final prefs = await SharedPreferences.getInstance();
    try {
      final datos = json.decode(prefs.getString(kStockCacheRepuestos) ?? '{}');
      final lista = ((datos is Map ? datos['repuestos'] : null) as List? ?? [])
          .map((e) => Map<String, dynamic>.from(e))
          .where((r) => r['material_id'] == materialId)
          .toList();
      lista.sort((a, b) => '${a['maquina']}'.toLowerCase().compareTo('${b['maquina']}'.toLowerCase()));
      return lista;
    } catch (_) {
      return [];
    }
  }

  static Future<List<Articulo>> obtenerMateriales({String? q}) async {
    try {
      final ip = await _ip();
      if (!await ConexionPC.accesible(ip)) throw _SinConexionPC();
      final uri = Uri.parse('$esquemaPC://$ip/api/stock/materiales')
          .replace(queryParameters: {...paramsAlmacen(), if (q != null && q.isNotEmpty) 'q': q});
      final res = await httpGetAuth(uri).timeout(const Duration(seconds: 4));
      final datos = json.decode(res.body);
      if (res.statusCode != 200 || datos['status'] != 'ok') {
        throw ApiException(datos['message'] ?? t('msg_error_cargar_materiales'));
      }
      final lista = (datos['materiales'] as List).map((m) => Articulo.fromJson(m)).toList();
      if (q == null || q.isEmpty) {
        final prefs = await SharedPreferences.getInstance();
        await prefs.setString(kStockCacheMateriales, res.body);
        return await _conPendientes(lista);
      }
      return lista;
    } on ApiException {
      rethrow;
    } catch (e) {
      if (ConexionPC.esErrorDeRed(e)) ConexionPC.marcarFallo();
      final cache = await _cacheMateriales();
      if (cache == null) throw ApiException(tt('msg_sin_conexion_pc', 'Sin conexión con el PC'));
      final conPendientes = await _conPendientes(cache);
      if (q == null || q.isEmpty) return conPendientes;
      final ql = q.toLowerCase();
      return conPendientes
          .where((m) => m.nombre.toLowerCase().contains(ql) || m.codigo.toLowerCase().contains(ql))
          .toList();
    }
  }

  static Future<List<Articulo>> materialesBajoMinimo() async {
    try {
      final ip = await _ip();
      if (!await ConexionPC.accesible(ip)) throw _SinConexionPC();
      final res = await httpGetAuth(Uri.parse('$esquemaPC://$ip/api/stock/bajo_minimo').replace(queryParameters: paramsAlmacen()))
          .timeout(const Duration(seconds: 4));
      final datos = json.decode(res.body);
      if (res.statusCode != 200 || datos['status'] != 'ok') {
        throw ApiException(datos['message'] ?? t('msg_error_cargar_bajo_minimo'));
      }
      final prefs = await SharedPreferences.getInstance();
      await prefs.setString(kStockCacheBajoMinimo, res.body);
      return (datos['materiales'] as List).map((m) => Articulo.fromJson(m)).toList();
    } on ApiException {
      rethrow;
    } catch (e) {
      if (ConexionPC.esErrorDeRed(e)) ConexionPC.marcarFallo();
      // Sin conexión: recalculamos el bajo mínimo a partir de la caché de
      // materiales (ya con las escrituras pendientes aplicadas).
      final cache = await _cacheMateriales();
      if (cache == null) throw ApiException(tt('msg_sin_conexion_pc', 'Sin conexión con el PC'));
      final conPendientes = await _conPendientes(cache);
      return conPendientes.where((m) => m.bajoMinimo).toList();
    }
  }

  static Future<(Articulo, List<Movimiento>)> obtenerMaterial(int id) async {
    try {
      final ip = await _ip();
      if (!await ConexionPC.accesible(ip)) throw _SinConexionPC();
      final res = await httpGetAuth(Uri.parse('$esquemaPC://$ip/api/stock/material/$id'))
          .timeout(const Duration(seconds: 4));
      final datos = json.decode(res.body);
      if (res.statusCode != 200 || datos['status'] != 'ok') {
        throw ApiException(datos['message'] ?? t('msg_articulo_no_encontrado'));
      }
      final m = Articulo.fromJson(datos['material']);
      final movs = ((datos['material']['movimientos'] as List?) ?? [])
          .map((x) => Movimiento.fromJson(x))
          .toList();
      // Aunque haya conexión con el PC, hay que aplicar encima las ediciones,
      // movimientos y borrados de fotos que todavía estén pendientes de
      // enviar: si no, al reabrir el artículo se vería la versión antigua del
      // servidor (p. ej. sin la foto recién hecha) hasta que se sincronice.
      final conPendientes = await _conPendientes([m]);
      return (conPendientes.isNotEmpty ? conPendientes.first : m, movs);
    } on ApiException {
      rethrow;
    } catch (e) {
      if (ConexionPC.esErrorDeRed(e)) ConexionPC.marcarFallo();
      final cache = await _cacheMateriales();
      if (cache != null) {
        final conPendientes = await _conPendientes(cache);
        final encontrado = conPendientes.where((a) => a.id == id);
        if (encontrado.isNotEmpty) return (encontrado.first, <Movimiento>[]);
      }
      throw ApiException(tt('msg_sin_conexion_pc', 'Sin conexión con el PC'));
    }
  }

  static String urlFoto(String ip, String foto) => '$esquemaPC://$ip/api/foto/$foto';

  static Future<String> ipActual() => _ip();

  /// Ruta donde se cachea localmente la foto de un material una vez
  /// descargada del PC, o copiada tras subirla desde este móvil: así, igual
  /// que en la app de trabajos, una foto que ya tenemos en el dispositivo no
  /// hace falta volver a descargarla cada vez que se abre el artículo.
  static Future<String> _rutaFotoCache(String nombreFoto) async {
    final dir = await getApplicationDocumentsDirectory();
    return path.join(dir.path, 'stock_foto_$nombreFoto');
  }

  /// Copia local ya existente de [nombreFoto], o null si todavía hay que
  /// pedírsela al PC.
  static Future<File?> fotoCacheada(String nombreFoto) async {
    final f = File(await _rutaFotoCache(nombreFoto));
    return f.existsSync() ? f : null;
  }

  /// Deja en la caché local, bajo el nombre que le ha asignado el servidor,
  /// una foto que ya tenemos en el móvil (p. ej. la que se acaba de subir),
  /// para no tener que descargarla de vuelta del PC más adelante.
  static Future<void> guardarFotoEnCache(String nombreFoto, String origenPath) async {
    final destino = await _rutaFotoCache(nombreFoto);
    if (path.equals(origenPath, destino)) return;
    try {
      await File(origenPath).copy(destino);
    } catch (_) {}
  }

  /// Descarga del PC la foto [nombreFoto] y la deja cacheada en local.
  static Future<File?> _descargarYCachearFoto(String ip, String nombreFoto) async {
    if (!await ConexionPC.accesible(ip)) return null;
    try {
      final res = await httpGetAuth(Uri.parse(urlFoto(ip, nombreFoto))).timeout(const Duration(seconds: 8));
      if (res.statusCode != 200) return null;
      final f = File(await _rutaFotoCache(nombreFoto));
      await f.writeAsBytes(res.bodyBytes);
      return f;
    } catch (e) {
      if (ConexionPC.esErrorDeRed(e)) ConexionPC.marcarFallo();
      return null;
    }
  }

  /// Foto de un material lista para mostrar sin esperar red: la copia local
  /// ya cacheada si existe, o si no la descarga del PC una sola vez.
  static Future<File?> fotoParaMostrar(String ip, String nombreFoto) async {
    final cache = await fotoCacheada(nombreFoto);
    if (cache != null) return cache;
    return _descargarYCachearFoto(ip, nombreFoto);
  }

  /// Crea o edita un artículo. Si [id] es null, crea uno nuevo.
  ///
  /// El cambio se guarda primero en el móvil (como en la app de trabajos) y
  /// se intenta enviar al PC en el acto; si no hay conexión se queda en la
  /// cola y se reintentará solo en la siguiente sincronización. Devuelve
  /// `true` si ya se ha confirmado en el PC, `false` si ha quedado pendiente.
  static Future<bool> guardarMaterial({
    int? id,
    required String codigo,
    required String nombre,
    required String descripcion,
    required String unidad,
    required double stockMinimo,
    int? seccionId,
    int? baldaId,
    double stockInicial = 0,
    File? foto,
    bool borrarFoto = false,
    double? precio,
  }) async {
    final esNuevo = id == null;
    // Los artículos dados de alta sin conexión tienen un id temporal negativo
    // hasta que el PC confirma el alta: editarlos no requiere avisar al
    // servidor todavía, basta con actualizar los datos que están pendientes
    // de enviar en la propia cola de altas.
    final esTemporalExistente = id != null && id < 0;
    final campos = <String, String>{
      'codigo': codigo,
      'nombre': nombre,
      'descripcion': descripcion,
      'unidad': unidad,
      'stock_minimo': stockMinimo.toString(),
      // Solo un administrador cambia precios: los demás no lo mandan y el
      // PC lo deja como estaba (vacío = sin precio). El PC lo comprueba también.
      if (AuthService.esAdmin) 'precio': precio?.toString() ?? '',
      // Si no se ha elegido sección todavía se manda la balda (o el hueco de
      // suelo) y el servidor resuelve o crea una sección por defecto: así no
      // hace falta tener secciones creadas de antemano para dar de alta.
      if (seccionId != null) 'seccion_id': seccionId.toString(),
      if (seccionId == null && baldaId != null) 'balda_id': baldaId.toString(),
    };
    if (esNuevo) campos['stock_inicial'] = stockInicial.toString();
    if (borrarFoto) campos['borrar_foto'] = '1';

    final prefs = await SharedPreferences.getInstance();

    if (esTemporalExistente) {
      final localId = -id;
      final cola = leerColaMapas(prefs, kStockColaNuevos);
      final idx = cola.indexWhere((e) => e['localId'] == localId);
      if (idx == -1) {
        throw ApiException(tt('msg_articulo_no_encontrado', 'Artículo no encontrado'));
      }
      cola[idx] = {
        ...cola[idx],
        ...campos,
        ...uuidsUbicacion(prefs, campos),
        'fotoPath': borrarFoto ? null : (foto?.path ?? cola[idx]['fotoPath']),
      };
      await prefs.setString(kStockColaNuevos, json.encode(cola));
      avisarCambioLocal();
      final ip = await _ip();
      bool sincronizado = false;
      try {
        sincronizado = await StockSincronizador.intentarEnviarInmediato(ip, kStockColaNuevos, localId);
      } catch (_) {}
      // ignore: unawaited_futures
      StockSincronizador.sincronizarTodo(ip, silencioso: true);
      return sincronizado;
    }

    final ip = await _ip();
    final localId = DateTime.now().microsecondsSinceEpoch;
    final colaKey = esNuevo ? kStockColaNuevos : kStockColaEdiciones;
    if (esNuevo) {
      final cola = leerColaMapas(prefs, kStockColaNuevos);
      cola.add({'localId': localId, 'op': nuevaOperacion(), ...campos, ...uuidsUbicacion(prefs, campos, conAlmacen: true), 'fotoPath': foto?.path,
                if (almacenElegidoNotifier.value != null) 'almacen_id': '${almacenElegidoNotifier.value}',
                if (almacenElegidoNotifier.value != null)
                  'almacen_nombre': AlmacenesCache.lista.where((a) => a['id'] == almacenElegidoNotifier.value).firstOrNull?['nombre'] ?? ''});
      await prefs.setString(kStockColaNuevos, json.encode(cola));
      avisarCambioLocal();
    } else {
      final cola = leerColaMapas(prefs, kStockColaEdiciones);
      // Si ya había una edición pendiente de este artículo con una foto sin
      // enviar todavía, y esta vez no se ha tocado la foto, no hay que
      // perderla: se conserva la que estaba en cola.
      final anteriores = cola.where((e) => e['id'] == id);
      final fotoPathAnterior = anteriores.isEmpty ? null : anteriores.first['fotoPath'] as String?;
      cola.removeWhere((e) => e['id'] == id);
      cola.add({
        'localId': localId,
        'op': nuevaOperacion(),
        'id': id,
        if (uuidDeMaterial(prefs, id) != null) 'uuid': uuidDeMaterial(prefs, id),
        ...campos,
        ...uuidsUbicacion(prefs, campos),
        'fotoPath': borrarFoto ? null : (foto?.path ?? fotoPathAnterior),
        'borrarFoto': borrarFoto,
      });
      await prefs.setString(kStockColaEdiciones, json.encode(cola));
      avisarCambioLocal();
    }

    // Intento inmediato y acotado en el tiempo, para poder avisar al usuario
    // sin dejarle esperando: el resto de la cola y las cachés se reconcilian
    // aparte, en segundo plano, sin bloquear esta pantalla.
    bool sincronizado = false;
    try {
      sincronizado = await StockSincronizador.intentarEnviarInmediato(ip, colaKey, localId);
    } catch (_) {}
    // ignore: unawaited_futures
    StockSincronizador.sincronizarTodo(ip, silencioso: true);
    return sincronizado;
  }

  /// Registra una entrada o salida de stock. Igual que [guardarMaterial]: se
  /// guarda en el móvil y se intenta sincronizar en el acto; si no hay
  /// conexión queda pendiente y se reintenta más tarde.
  static Future<bool> registrarMovimiento({
    required int materialId,
    required String tipo,
    required double cantidad,
    String motivo = '',
  }) async {
    final prefs = await SharedPreferences.getInstance();
    if (materialId < 0) {
      // El artículo todavía no existe en el PC: se ajusta directamente la
      // cantidad inicial pendiente de enviar, sin cola de movimientos.
      final localId = -materialId;
      final cola = leerColaMapas(prefs, kStockColaNuevos);
      final idx = cola.indexWhere((e) => e['localId'] == localId);
      if (idx == -1) {
        throw ApiException(tt('msg_articulo_no_encontrado', 'Artículo no encontrado'));
      }
      final actual = double.tryParse('${cola[idx]['stock_inicial']}') ?? 0;
      final delta = tipo == 'salida' ? -cantidad : cantidad;
      cola[idx] = {...cola[idx], 'stock_inicial': (actual + delta).toString()};
      await prefs.setString(kStockColaNuevos, json.encode(cola));
      avisarCambioLocal();
      return true;
    }
    final ip = await _ip();
    final localId = DateTime.now().microsecondsSinceEpoch;
    final cola = leerColaMapas(prefs, kStockColaMovimientos);
    final uuid = uuidDeMaterial(prefs, materialId);
    cola.add({'localId': localId, 'op': nuevaOperacion(), 'materialId': materialId, if (uuid != null) 'uuid': uuid,
              'tipo': tipo, 'cantidad': cantidad, 'motivo': motivo});
    await prefs.setString(kStockColaMovimientos, json.encode(cola));
    avisarCambioLocal();

    bool sincronizado = false;
    try {
      sincronizado = await StockSincronizador.intentarEnviarInmediato(ip, kStockColaMovimientos, localId);
    } catch (_) {}
    // ignore: unawaited_futures
    StockSincronizador.sincronizarTodo(ip, silencioso: true);
    return sincronizado;
  }

  /// Clave local de la revisión en curso de un almacén (una por almacén).
  static String _claveRevision(int? almacenId) => almacenId == null ? kStockRevisionHoy : '${kStockRevisionHoy}_alm$almacenId';

  /// Revisión de esta persona en el periodo actual del almacén elegido (hoy, esta
  /// semana o este mes, según su ciclo), si ya se había empezado (null si no).
  static Future<Map<String, dynamic>?> revisionActual() async {
    final prefs = await SharedPreferences.getInstance();
    final almacenId = almacenElegidoNotifier.value;
    final texto = prefs.getString(_claveRevision(almacenId)) ??
        (almacenId == null ? null : prefs.getString(kStockRevisionHoy));   // guardada antes de haber varios
    if (texto == null) return null;
    try {
      final r = Map<String, dynamic>.from(json.decode(texto) as Map);
      final periodo = r['periodo'] ?? r['fecha'];   // las antiguas solo tenían la fecha (eran diarias)
      if (periodo != RevisionAlmacen.delElegido().periodoActual() || r['usuario'] != (AuthService.login ?? '')) return null;
      if (r['almacen_id'] != null && r['almacen_id'] != almacenId) return null;
      return r;
    } catch (_) {
      return null;
    }
  }

  /// Guarda la revisión diaria del almacén (quién la hace y cuáles de los
  /// artículos propuestos lleva revisados). Igual que el resto de escrituras:
  /// queda al momento en el móvil, en la cola, y se intenta enviar al PC en el
  /// acto; sin conexión se reintenta al sincronizar. Se manda entera cada vez
  /// (el PC la identifica por su 'uid', así que reenviarla no la duplica).
  static Future<bool> guardarRevision(Map<String, dynamic> revision) async {
    final prefs = await SharedPreferences.getInstance();
    final ahora = DateTime.now();
    String dos(int n) => n.toString().padLeft(2, '0');
    revision['actualizada'] =
        '${ahora.year}-${dos(ahora.month)}-${dos(ahora.day)} ${dos(ahora.hour)}:${dos(ahora.minute)}:${dos(ahora.second)}';
    revision['usuario'] = AuthService.login ?? '';
    revision['dispositivo'] = await _nombreDispositivo();
    await prefs.setString(_claveRevision(revision['almacen_id'] as int?), json.encode(revision));
    final cola = leerColaMapas(prefs, kStockColaRevisiones);
    cola.removeWhere((e) => e['uid'] == revision['uid']);
    cola.add(Map<String, dynamic>.from(revision));
    await prefs.setString(kStockColaRevisiones, json.encode(cola));
    avisarCambioLocal();

    final ip = await _ip();
    bool sincronizado = false;
    try {
      sincronizado = await StockSincronizador.intentarEnviarRevision(ip, revision['uid'] as String);
    } catch (_) {}
    // ignore: unawaited_futures
    StockSincronizador.sincronizarTodo(ip, silencioso: true);
    return sincronizado;
  }

  /// Elimina un artículo. Igual que las demás escrituras: desaparece de
  /// inmediato en el móvil (ver [_conPendientes]) y se confirma en el PC en
  /// el acto si hay conexión, o se queda en la cola para el siguiente intento.
  static Future<bool> borrarMaterial(int id) async {
    final prefs = await SharedPreferences.getInstance();
    if (id < 0) {
      // El artículo se dio de alta sin conexión y todavía no se ha enviado
      // al PC: basta con quitarlo de la cola de altas, no hay nada que borrar
      // en el servidor.
      final localId = -id;
      final cola = leerColaMapas(prefs, kStockColaNuevos);
      cola.removeWhere((e) => e['localId'] == localId);
      await prefs.setString(kStockColaNuevos, json.encode(cola));
      avisarCambioLocal();
      return true;
    }
    final ip = await _ip();
    final cola = leerColaIds(prefs, kStockColaBorrados);
    if (!cola.contains(id)) cola.add(id);
    final uuid = uuidDeMaterial(prefs, id);
    if (uuid != null) {
      Map<String, dynamic> uuids = {};
      try { uuids = Map<String, dynamic>.from(json.decode(prefs.getString(kStockUuidsBorrados) ?? '{}')); } catch (_) {}
      uuids['$id'] = uuid;
      await prefs.setString(kStockUuidsBorrados, json.encode(uuids));
    }
    await prefs.setString(kStockColaBorrados, json.encode(cola));
    avisarCambioLocal();

    bool sincronizado = false;
    try {
      sincronizado = await StockSincronizador.intentarBorrarInmediato(ip, id);
    } catch (_) {}
    // ignore: unawaited_futures
    StockSincronizador.sincronizarTodo(ip, silencioso: true);
    return sincronizado;
  }
}
