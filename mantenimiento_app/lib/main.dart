// -*- coding: utf-8 -*-
// SPDX-License-Identifier: AGPL-3.0-or-later
//
// MantPro - Sistema de Mantenimiento Preventivo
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

import 'dart:io';
import 'dart:async';
import 'dart:convert';
import 'dart:math';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:image_picker/image_picker.dart';
import 'package:video_player/video_player.dart';
import 'package:http/http.dart' as http;
import 'package:mobile_scanner/mobile_scanner.dart';
import 'package:device_info_plus/device_info_plus.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:image_painter/image_painter.dart';
import 'package:path_provider/path_provider.dart';
import 'package:path/path.dart' as path;
import 'package:flutter_local_notifications/flutter_local_notifications.dart';
import 'package:timezone/data/latest_all.dart' as tz;
import 'package:timezone/timezone.dart' as tz;
import 'package:flutter_timezone/flutter_timezone.dart';
import 'i18n/strings.dart';
import 'pantalla_elegir_idioma.dart';
import 'actualizador.dart';
import 'servicio_conexion.dart';
import 'conexion_segura.dart';
import 'rutas_servidor.dart';
import 'checklists.dart';
import 'contadores.dart';
import 'lecturas.dart';
import 'sedes.dart';
import 'anuncios.dart';
import 'aviso_certificado.dart';
import 'colas_pendientes.dart';
import 'cambio_usuario.dart';
import 'avisos_fondo.dart';
import 'firma_trabajo.dart';
import 'documentos_maquina.dart';
import 'fotos_comprimidas.dart';
import 'nfc.dart';
import 'papelera_movil.dart';
import 'pantalla_papelera.dart';
import 'topes_envio.dart';
import 'identidad_datos.dart';
export 'topes_envio.dart';


// ==========================================================================
// SESIÓN DE USUARIO (login contra el PC, token persistente)
// ==========================================================================

/// true = hay sesión iniciada. AuthGate lo escucha para mostrar login o app.
final ValueNotifier<bool> sesionNotifier = ValueNotifier(false);

/// Se incrementa cada vez que termina una sincronización completa con el PC.
/// Cada pestaña lo escucha para recargar su caché sin que el usuario haga nada.
final ValueNotifier<int> datosSincronizadosNotifier = ValueNotifier(0);

/// Aviso que la ficha de una máquina pide completar: MainScreen cambia a la
/// pestaña Avisos y TabAvisos (que es la dueña de la cola de completados)
/// lo atiende con su propio flujo y lo pone a null.
final ValueNotifier<AvisoPC?> abrirAvisoNotifier = ValueNotifier(null);

/// Descripciones de cambios pendientes que el PC ha rechazado por falta de
/// permisos (p. ej. el admin le ha quitado el rol de técnico al usuario
/// después de que dejara algo en la cola offline). main.dart escucha este
/// notificador para avisar con un diálogo, ya que si no se notifica el
/// cambio se pierde en silencio al quitarse de la cola.
final ValueNotifier<List<String>> permisoDenegadoNotifier = ValueNotifier([]);

/// Añade [descripcion] a [permisoDenegadoNotifier]. Se llama cuando el PC
/// responde 403 al intentar sincronizar un cambio pendiente de trabajos.
/// Con [motivo] (el `message` que mandó el servidor) se guarda «descripción: motivo».
void avisarSinPermisoTrabajos(String descripcion, [String? motivo]) {
  permisoDenegadoNotifier.value = [...permisoDenegadoNotifier.value, descripcionConMotivo(descripcion, motivo)];
}

/// Avisa de que la edición [t] de un pendiente se ha quitado de la cola porque el pendiente ya no existe (se
/// completó o se borró mientras esperaba), con el texto que no se ha guardado. [mensajePc]: el que mandó el PC.
void avisarEdicionPerdida(Map<String, dynamic> t, [String? mensajePc]) {
  avisarSinPermisoTrabajos(
      descripcionDeTrabajo(t['titulo']?.toString(), t['detalles']?.toString()),
      motivoEdicionPerdida(
          mensajePc ?? tt('msg_pendiente_ya_no_existe', 'Este pendiente ya no existe (se completó o se borró); el cambio no se ha guardado.'),
          t['detalles']?.toString()));
}

/// Apunta que el cambio [elemento] de [cola] ha recibido respuesta HTTP [codigo] del servidor. Solo cuenta
/// en los modos del cambio de usuario: lo que quede en la cola sin respuesta es un fallo de red y aborta la
/// entrada. Un 401 (sesión no válida) no cuenta como respuesta.
void marcarRespuesta(String cola, Object? elemento, int codigo) {
  if (cuentaComoRespuesta(EstadoEnvio.modo, codigo)) EstadoEnvio.conRespuesta.add(claveRechazo(cola, elemento));
}

/// En los modos del cambio de usuario («anterior» y «rescate») un 403 nunca descarta el cambio ni sale en el
/// diálogo de rechazados: se queda en su cola y luego se aparta para su dueño. Devuelve true si ha pasado eso
/// (el llamador no debe avisar ni quitarlo de la cola).
bool rechazoRescate(String cola, Object? elemento) {
  if (!apartarEn403(EstadoEnvio.modo)) return false;
  EstadoEnvio.conRespuesta.add(claveRechazo(cola, elemento));
  return true;
}

/// Clave de la zona con la época de sesión en la que se lanzó un envío.
const Symbol _claveEpocaEnvio = #epocaEnvio;

bool _epocaDeEnvioVigente() => epocaVigente(Zone.current[_claveEpocaEnvio], EstadoEnvio.epoca);

/// true si el envío en marcha sigue siendo de la sesión actual (para no escribir en prefs datos de otra sesión).
bool envioVigente() => _epocaDeEnvioVigente();

/// Lanza [EpocaCambiada] si la sesión cambió desde que empezó este envío (cierre de sesión o entrada de otro
/// usuario): el cambio se queda en su cola y no se manda con la sesión equivocada.
void comprobarEpocaDeEnvio() {
  if (!_epocaDeEnvioVigente()) throw EpocaCambiada();
}

/// Ejecuta [f] cuando no haya otro envío en marcha (los envíos y la entrada de un usuario con cambios de otro
/// van de uno en uno) y con la época de sesión de ESTE momento: si cambia mientras tanto, las peticiones de
/// [f] abortan.
Future<T> serializarEnvio<T>(Future<T> Function() f) => serializarEnvioLiberable((_) => f());

/// Como [serializarEnvio], pero [f] puede soltar el cerrojo antes de acabar (la descarga de datos y fotos de
/// una sincronización va fuera de él). Si ya se tiene el cerrojo (se está dentro de un envío serializado), [f]
/// se ejecuta directamente: no hay reentrada ni bloqueo.
Future<T> serializarEnvioLiberable<T>(Future<T> Function(void Function() liberar) f) {
  if (Zone.current[_claveEpocaEnvio] != null) return f(() {});
  final epoca = EstadoEnvio.epoca;
  return EstadoEnvio.cerrojo.ejecutarLiberable((liberar) => runZoned(() => f(liberar), zoneValues: {_claveEpocaEnvio: epoca}));
}

/// Como [serializarEnvio] para las sincronizaciones sin resultado: una época cambiada no es un error.
Future<void> serializarEnvioSinError(Future<void> Function() f) async {
  try {
    await serializarEnvio(f);
  } on EpocaCambiada {
    // La sesión cambió: lo que no se envió sigue en su cola.
  }
}

/// Bytes del cuerpo de una petición POST (campos o texto) para calcular su espera.
int _bytesDelCuerpo(Object? body) {
  if (body is String) return utf8.encode(body).length;
  if (body is List<int>) return body.length;
  if (body is Map) return body.entries.fold<int>(0, (a, e) => a + utf8.encode('${e.key}${e.value}').length);
  return 0;
}

/// true si [url] apunta al host del PC vinculado (no a la nube ni a otro sitio): solo esas respuestas son latido del PC.
bool urlEsDelPc(Uri url) => esHostDelPC(url.host, hostPC);

/// Envía una petición multipart con la sesión actual (comprueba la época y, en el cambio de usuario, limita la espera).
Future<http.StreamedResponse> enviarAuth(http.BaseRequest req) async {
  comprobarEpocaDeEnvio();
  final prefs = await SharedPreferences.getInstance();
  // Con qué datos se hizo el cambio: si el servidor tiene otros, no lo aplica (ver identidad_datos.dart).
  req.headers.addAll(cabeceraDatos(prefs));
  final alPc = urlEsDelPc(req.url);   // la ruta con la que sale la petición
  // Por la nube: lo que ya se sabe que no cabe no se vuelve a mandar (se queda en su cola hasta conectar con
  // el PC). Se contesta con el mismo 413 que daría el servidor.
  final claveGrande = !alPc && req is http.MultipartRequest ? claveEnvioGrande(req) : null;
  if (claveGrande != null && ((req.contentLength ?? 0) > kLimiteNube || await esEnvioGrande(claveGrande))) {
    await _apuntarEnvioGrande(claveGrande);
    return http.StreamedResponse(Stream.value(utf8.encode('{"status":"error","error":"demasiado_grande"}')), 413, request: req);
  }
  final f = req.send();
  final res = EstadoEnvio.modo == ModoEnvio.normal
      ? await f
      : await f.timeout(esperaEnvio(req is http.MultipartRequest ? req.contentLength : 0));
  if (alPc) RutasServidor.marcarRespuestaPc(exito: res.statusCode < 500);
  await anotarRespuestaIdentidad(res.headers, avisar: true);
  if (claveGrande != null && decidirAnte413(res.statusCode, porNube: true) == DecisionEnvio.esperarPc) {
    await _apuntarEnvioGrande(claveGrande);
  }
  if (res.statusCode == 402) {
    // Empresa suspendida en la nube: se prueba el PC ya. El cuerpo se lee para saberlo y se devuelve entero.
    final cuerpo = await res.stream.toBytes();
    unawaited(RutasServidor.siSuspendida(402, utf8.decode(cuerpo, allowMalformed: true)));
    return http.StreamedResponse(Stream.value(cuerpo), 402, headers: res.headers, request: req);
  }
  return res;
}

/// Sube cada vez que un envío queda marcado como «demasiado grande para la nube» (una sola vez por envío):
/// main.dart avisa con un diálogo.
final ValueNotifier<int> envioGrandeNotifier = ValueNotifier(0);

Future<void> _apuntarEnvioGrande(String clave) async {
  if (await marcarEnvioGrande(clave)) envioGrandeNotifier.value++;
}

/// true si la respuesta es un rechazo definitivo: 403 (sin permiso) o, contra el PC, 413 (ni él lo admite).
/// Un 413 de la nube no lo es: el elemento se queda en su cola.
bool rechazoDefinitivo(int codigo, Uri url) =>
    codigo == 403 || decidirAnte413(codigo, porNube: !urlEsDelPc(url)) == DecisionEnvio.apartar;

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
  static bool get esAdmin => roles.contains('admin');
  /// Solo operario: avisa de trabajos pendientes y ve los que ha avisado él (nada más). Con otro rol, cuenta el otro.
  static bool get esOperario =>
      roles.contains('operario') && !roles.any((r) => r == 'admin' || r == 'tecnico');
  /// Puede registrar y gestionar trabajos (admin o técnico).
  static bool get puedeHacerTrabajos => roles.any((r) => r == 'admin' || r == 'tecnico');
  /// Ni administra, ni es técnico, ni operario (p. ej. solo almacén): en esta app no tiene nada que hacer,
  /// el almacén se lleva con MantPro Stock.
  static bool get esSoloAlmacen =>
      !roles.any((r) => r == 'admin' || r == 'tecnico' || r == 'operario');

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

  /// Carga la sesión guardada (llamar también en tareas de segundo plano).
  static Future<void> cargar() async {
    final prefs = await SharedPreferences.getInstance();
    token = await _leerToken(prefs);
    nombre = prefs.getString('auth_nombre');
    login = prefs.getString('auth_login');
    rol = prefs.getString('auth_rol');
    roles = prefs.getStringList('auth_roles') ?? (rol != null ? [rol!] : []);
    usuarioId = prefs.getInt('auth_id');
  }

  /// Solo Authorization: NO fijamos Content-Type para no romper los
  /// envíos multipart ni los form-urlencoded que ya usa la app.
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

  static Future<String?> iniciarSesion(String ip, String usuario, String password, {bool apartarCambios = false}) async {
    cambiosPendientesDe = null;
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
          'dispositivo': await _nombreDispositivo(),
          'dispositivo_id': await _idMovil(),
        }, await altaPendiente())),
      ).timeout(const Duration(seconds: 10));
      await alRecibirRespuestaAlta(res.body);

      final datos = json.decode(res.body) as Map<String, dynamic>;
      if (res.statusCode == 200 && datos['status'] == 'ok') {
        return await _alEntrar(ip, datos, apartarSinEnviar: apartarCambios);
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
      if (await RutasServidor.siSuspendida(res.statusCode, res.body)) {
        return await iniciarSesion(ip, usuario, password, apartarCambios: apartarCambios);
      }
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

  /// Texto de progreso de la pantalla de entrada mientras se envían los cambios del usuario anterior
  /// (null = nada que contar; «Conectando…» lo pone la propia pantalla).
  static final ValueNotifier<String?> progresoEntrada = ValueNotifier(null);

  /// Guarda la sesión de [datos] (respuesta de /api/login) en memoria y en el móvil y entra en la app.
  static Future<void> _instalarSesion(SharedPreferences prefs, Map<String, dynamic> datos) async {
    EstadoEnvio.nuevaEpoca();   // los envíos en marcha de la sesión anterior abortan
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
    // Dueño de las colas y cachés que hay en el móvil (ver cambio_usuario.dart)
    await prefs.setInt('datos_usuario_id', usuarioId ?? 0);
    await prefs.setString('datos_usuario_nombre', (nombre ?? '').isNotEmpty ? nombre! : (login ?? ''));
    await _guardarAdjudicado(prefs, datos['movil_adjudicado']);
    await RutasServidor.marcarInicioSesion();
    // Si hay cambios sin enviar hechos con otros datos, su identidad no se toca y MainScreen pregunta.
    await anotarIdentidad(prefs, datos['identidad_datos'] as String?, hayPendientes: hayCambiosSinEnviar(prefs));
    sesionNotifier.value = true;
    if (!esSoloAlmacen) await programarAvisosFondo();   // avisos con la app cerrada
  }

  static Future<String?> _leerTokenAnterior() async {
    try {
      final v = await _almacenSeguro.read(key: 'auth_token_anterior');
      return (v != null && v.isNotEmpty) ? v : null;
    } catch (_) {
      return null;
    }
  }

  /// Olvida la sesión que se dejó guardada al cerrar sesión con cambios sin enviar: si su token sigue sin
  /// revocar, lo revoca en el servidor (sin bloquear la entrada si no hay red) y lo borra del móvil.
  static Future<void> _olvidarSesionAnterior(String ip, SharedPreferences prefs) async {
    final tok = await _leerTokenAnterior();
    // Sin respuesta del servidor el token se queda guardado: se intentará revocar en la siguiente ocasión.
    if (tok != null && !await _revocarToken(ip, tok)) return;
    try { await _almacenSeguro.delete(key: 'auth_token_anterior'); } catch (_) {}
    await prefs.remove('auth_id_anterior');
    await prefs.remove('auth_login_anterior');
  }

  /// Revoca [tok] en el servidor (si no hay conexión, se queda como estaba).
  /// true si el servidor respondió (con el código que sea); false si no hubo respuesta.
  static Future<bool> _revocarToken(String ip, String tok) async {
    try {
      await http.post(Uri.parse('$esquemaPC://$ip/api/logout'), headers: {'Authorization': 'Bearer $tok'})
          .timeout(const Duration(seconds: 5));
      return true;
    } catch (_) {
      return false;
    }
  }

  /// Nombre del usuario anterior cuando no se han podido enviar sus cambios al entrar otro: la pantalla de
  /// entrada ofrece «Entrar y guardar aparte los cambios de {nombre}». null = nada pendiente.
  static String? cambiosPendientesDe;

  static String _textoSinRed(String nombre) => tt('login_cambios_anterior_sin_red',
          'No se han podido enviar los cambios de {nombre}. Conéctate e inténtalo otra vez.')
      .replaceAll('{nombre}', nombre);

  /// Entrada de un usuario con el login ya correcto (el token de [datos] es el suyo). Si en el móvil quedan
  /// colas o cachés de OTRO usuario, antes de instalar la sesión se envían sus cambios (con su sesión si
  /// se guardó y vale; si no, con la del nuevo y autor genérico) y se borran sus datos. Con [apartarSinEnviar]
  /// no se envía nada: todo lo del anterior se aparta tal cual. Devuelve el error a mostrar, o null si ha entrado.
  static Future<String?> _alEntrar(String ip, Map<String, dynamic> datos, {bool apartarSinEnviar = false}) =>
      serializarEnvio(() => _alEntrarEnSerie(ip, datos, apartarSinEnviar));

  static Future<String?> _alEntrarEnSerie(String ip, Map<String, dynamic> datos, bool apartarSinEnviar) async {
    final prefs = await SharedPreferences.getInstance();
    final tokenNuevo = datos['token'] as String;
    final idNuevo = (datos['usuario']['id'] as num?)?.toInt() ?? 0;
    await devolverMios(prefs);
    final dueno = prefs.getInt('datos_usuario_id');
    // Otros datos en el servidor: el mismo número de usuario ya no dice que sea el mismo.
    final otrosDatos = identidadDistinta(prefs.getString(kClaveIdentidad), datos['identidad_datos'] as String?);
    if (otrosDatos && hayCambiosSinEnviar(prefs)) {
      // Ni se envían ni se apartan: se quedan en sus colas hasta que se decida (ver _alDatosDistintos).
      if (dueno != idNuevo || !prefs.containsKey(kClaveDuenoColas)) await marcarHeredados(prefs, dueno ?? idNuevo);
      await _olvidarSesionAnterior(ip, prefs);
      await _instalarSesion(prefs, datos);
      return null;
    }
    if (dueno == null || (dueno == idNuevo && !otrosDatos)) {
      // Vuelve el mismo usuario (o no se sabía de quién eran los datos): sus colas siguen siendo suyas.
      await _olvidarSesionAnterior(ip, prefs);
      await recuperarColasApartadas(prefs, idNuevo);
      await _instalarSesion(prefs, datos);
      return null;
    }
    final nombreAnterior = prefs.getString('datos_usuario_nombre') ?? prefs.getString('auth_login_anterior') ?? '';
    progresoEntrada.value = tt('msg_enviando_cambios_anterior', 'Enviando los cambios de {nombre}…')
        .replaceAll('{nombre}', nombreAnterior);
    try {
      if (apartarSinEnviar) {
        await apartarDatosDeUsuario(prefs, dueno);
      } else {
        String? error;
        try {
          error = await _enviarCambiosDelAnterior(ip, prefs, dueno, nombreAnterior, tokenNuevo, idNuevo);
        } catch (_) {
          error = _textoSinRed(nombreAnterior);   // cualquier fallo inesperado = como sin red: nada se toca
        }
        if (error != null) {
          await _revocarToken(ip, tokenNuevo);
          cambiosPendientesDe = nombreAnterior;
          return error;
        }
      }
    } finally {
      progresoEntrada.value = null;
      EstadoEnvio.reiniciar();
      token = null; nombre = null; login = null; rol = null; roles = []; usuarioId = null;
    }
    cambiosPendientesDe = null;
    // Lo auxiliar (borradores de listas de comprobación...) es trabajo a medias del anterior: se aparta, no se borra.
    await apartarColas(prefs, dueno, clavesColasAuxiliares);
    await borrarDatosDeUsuario(prefs);
    // El móvil pasa a ser del nuevo usuario ANTES de devolverle lo que tuviera apartado.
    await prefs.setInt('datos_usuario_id', idNuevo);
    final nombreNuevo = '${datos['usuario']['nombre'] ?? ''}';
    await prefs.setString('datos_usuario_nombre', nombreNuevo.isNotEmpty ? nombreNuevo : '${datos['usuario']['login'] ?? ''}');
    await _olvidarSesionAnterior(ip, prefs);
    await recuperarColasApartadas(prefs, idNuevo);
    await SedesCache.cargar();   // la lista y la sede elegida del usuario anterior ya no están
    await _instalarSesion(prefs, datos);
    return null;
  }

  /// Envía lo que dejó sin enviar el usuario [idAnterior]. Devuelve null si ya no queda nada suyo en las
  /// colas (enviado o apartado), o el mensaje de error si algún envío no tuvo respuesta (red, timeout): entonces
  /// no se toca nada. Un cambio con respuesta de error (400, 403, 409, 500...) no bloquea: se aparta.
  static Future<String?> _enviarCambiosDelAnterior(String ip, SharedPreferences prefs, int idAnterior,
      String nombreAnterior, String tokenNuevo, int idNuevo) async {
    if (!hayCambiosSinEnviar(prefs)) return null;
    final sinRed = _textoSinRed(nombreAnterior);
    EstadoEnvio.reiniciar();
    // a. Con la sesión del usuario anterior (si se guardó al cerrarla): los cambios salen a su nombre.
    // Solo vale si es de ese usuario (uno que no se pudo revocar en su día podría ser de otro).
    final tokenAnterior = prefs.getInt('auth_id_anterior') == idAnterior ? await _leerTokenAnterior() : null;
    if (tokenAnterior != null) {
      token = tokenAnterior;
      usuarioId = idAnterior;
      nombre = nombreAnterior;
      login = prefs.getString('auth_login_anterior');
      roles = [];
      EstadoEnvio.modo = ModoEnvio.anterior;
      try {
        await SincronizadorGlobal._sincronizarEnSerie(ip, soloEnviar: true);
      } finally {
        token = null; nombre = null; login = null; roles = []; usuarioId = null;
      }
      if (!EstadoEnvio.tokenAnteriorNoValido) {
        // Algo sin respuesta del servidor (red, timeout): nada cambia y no entra el nuevo usuario.
        if (quedanSinRespuesta(prefs, EstadoEnvio.conRespuesta)) return sinRed;
        // Lo que quedó con respuesta de error (400, 409, 500...) no se pierde: se aparta para su dueño.
        if (hayCambiosSinEnviar(prefs)) await apartarDatosDeUsuario(prefs, idAnterior);
        return null;   // su token se revoca al olvidar la sesión anterior
      }
    }
    // b. Su sesión ya no vale (o no se guardó): modo rescate con la sesión del usuario nuevo. Los trabajos
    // nuevos y los completados salen con autor genérico; lo demás, con sus permisos, y lo que rechace se aparta.
    EstadoEnvio.reiniciar();
    EstadoEnvio.modo = ModoEnvio.rescate;
    token = tokenNuevo;
    usuarioId = idNuevo;
    await RutasServidor.marcarInicioSesion();   // un 401 justo tras el login no es real: cubre el token nuevo
    try {
      await SincronizadorGlobal._sincronizarEnSerie(ip, soloEnviar: true);
    } finally {
      token = null; usuarioId = null;
    }
    if (quedanSinRespuesta(prefs, EstadoEnvio.conRespuesta)) return sinRed;
    if (hayCambiosSinEnviar(prefs)) await apartarDatosDeUsuario(prefs, idAnterior);
    return null;
  }

  /// Borra la sesión local. NO borra los registros pendientes de enviar. Si los hay, NO se revoca el token
  /// (se guarda aparte, sin ser la sesión activa) para poder enviarlos a nombre de este usuario después, aunque
  /// entre otro en el mismo móvil.
  static Future<void> cerrarSesion({String? ip}) async {
    EstadoEnvio.nuevaEpoca();   // los envíos en marcha de esta sesión abortan (lo no enviado sigue en su cola)
    final prefs = await SharedPreferences.getInstance();
    final guardarParaEnviar = ip != null && token != null && hayCambiosSinEnviar(prefs);
    if (guardarParaEnviar) {
      try { await _almacenSeguro.write(key: 'auth_token_anterior', value: token!); } catch (_) {}
      await prefs.setInt('auth_id_anterior', usuarioId ?? 0);
      await prefs.setString('auth_login_anterior', login ?? '');
    } else if (ip != null && token != null) {
      try {
        await http.post(Uri.parse('$esquemaPC://$ip/api/logout'), headers: cabeceras())
            .timeout(const Duration(seconds: 5));
      } catch (_) {}
    }
    await prefs.remove('auth_token');
    try { await _almacenSeguro.delete(key: 'auth_token'); } catch (_) {}
    await prefs.remove('auth_nombre');
    await prefs.remove('auth_login');
    await prefs.remove('auth_rol');
    await prefs.remove('auth_roles');
    await prefs.remove('auth_id');
    token = null; nombre = null; login = null; rol = null; roles = []; usuarioId = null;
    await cancelarAvisosFondo();
    sesionNotifier.value = false;
  }
}

/// Envía las lecturas de contadores apuntadas sin conexión (ver contadores.dart).
Future<void> sincronizarLecturas(String ip) async {
  await enviarColaLecturas((campos) async {
    try {
      final r = await httpPostAuth(Uri.parse("$esquemaPC://$ip/api/lectura"), body: campos).timeout(const Duration(seconds: 5));
      marcarRespuesta('cola_lecturas', campos, r.statusCode);
      if (r.statusCode == 403 && !rechazoRescate('cola_lecturas', campos)) {
        avisarSinPermisoTrabajos(tt('lbl_apuntar_lectura', 'Apuntar lectura'), motivoDeRespuesta(r.body));
      }
      return r.statusCode;
    } catch (_) {
      return null;
    }
  });
}

/// Estado de la conexión con el servidor (PC o nube) para el icono y el menú del usuario: null mientras
/// no se ha comprobado aún.
final ValueNotifier<bool?> conexionNotifier = ValueNotifier(null);

/// Abre el escáner de vinculación desde el aviso «El PC ha cambiado»: guarda el PC del QR nuevo (que limpia el
/// aviso) y vuelve a sincronizar.
Future<void> reescanearVinculacion(BuildContext context) async {
  final leido = await Navigator.push<String>(context, MaterialPageRoute(builder: (_) => const QRScanScreen()));
  final ip = await guardarVinculacion(leido);
  if (ip == null) return;
  final prefs = await SharedPreferences.getInstance();
  await prefs.setString('pc_ip_url', ip);
  unawaited(SincronizadorGlobal.sincronizarTodo(ip));
}

/// Si el PC responde 401, el token ya no vale: cerramos sesión y volvemos al login.
Future<void> comprobar401(int codigo) async {
  // La respuesta es de un envío de una sesión anterior (se cerró o entró otro usuario mientras tanto): no vale.
  if (!_epocaDeEnvioVigente()) return;
  // Licencia de la nube caducada o suspendida, servidor caído...: se vuelve a decidir entre el PC y la nube.
  if (RutasServidor.esFalloDeRuta(codigo)) unawaited(RutasServidor.alFallar());
  if (codigo == 401) {
    // El PC y la nube se pasan las sesiones con retraso: un 401 de la otra ruta justo después de entrar no es real.
    if (await RutasServidor.sesionEnGracia()) {
      unawaited(RutasServidor.resolver());       // esa ruta aún no me conoce: se usa la otra
      return;
    }
    // Enviando los cambios del usuario anterior con su sesión guardada: no se cierra nada, solo se apunta
    // que ese token ya no vale (luego se envía con el del usuario nuevo y autor genérico).
    if (EstadoEnvio.modo == ModoEnvio.anterior) { EstadoEnvio.tokenAnteriorNoValido = true; return; }
    // En rescate (token del usuario nuevo) un 401 cuenta como «sin respuesta»: no se cierra la sesión que aún no es.
    if (EstadoEnvio.modo == ModoEnvio.rescate) return;
    await AuthService.cerrarSesion();
  }
}

/// Con la primera respuesta correcta (del PC o de la nube) el icono de conexión pasa a verde al momento, sin
/// esperar a que acabe la primera sincronización completa (que con muchas fotos tarda).
void _marcarConectado(int codigo) {
  if (codigo == 200 && conexionNotifier.value != true) conexionNotifier.value = true;
}

/// GET autenticado contra el PC.
Future<http.Response> httpGetAuth(Uri url, {Map<String, String>? headers}) async {
  comprobarEpocaDeEnvio();
  final alPc = urlEsDelPc(url);   // la ruta con la que sale la petición
  final f = http.get(url, headers: {...AuthService.cabeceras(), ...?headers});
  final res = EstadoEnvio.modo == ModoEnvio.normal ? await f : await f.timeout(esperaEnvio(0));
  comprobarEpocaDeEnvio();   // la respuesta es de otra sesión: no se usa
  if (alPc) RutasServidor.marcarRespuestaPc(exito: res.statusCode < 500);
  if (res.statusCode < 500) alRecibirRespuestaDelPC();
  _marcarConectado(res.statusCode);
  await anotarRespuestaIdentidad(res.headers);
  unawaited(RutasServidor.siSuspendida(res.statusCode, res.body));
  await comprobar401(res.statusCode);
  return res;
}

/// POST autenticado contra el PC (mantiene el body form-urlencoded existente). Solo lo usan los envíos de las
/// colas, por eso lleva siempre la identidad de los datos (un POST que no sea de una cola no debe usar esto).
Future<http.Response> httpPostAuth(Uri url, {Object? body, Map<String, String>? headers}) async {
  comprobarEpocaDeEnvio();
  final alPc = urlEsDelPc(url);   // la ruta con la que sale la petición
  final identidad = cabeceraDatos(await SharedPreferences.getInstance());
  final f = http.post(url, body: body, headers: {...AuthService.cabeceras(), ...identidad, ...?headers});
  final res = EstadoEnvio.modo == ModoEnvio.normal ? await f : await f.timeout(esperaEnvio(_bytesDelCuerpo(body)));
  comprobarEpocaDeEnvio();   // la respuesta es de otra sesión: no se usa
  if (alPc) RutasServidor.marcarRespuestaPc(exito: res.statusCode < 500);
  if (res.statusCode < 500) alRecibirRespuestaDelPC();
  _marcarConectado(res.statusCode);
  await anotarRespuestaIdentidad(res.headers, avisar: true);
  unawaited(RutasServidor.siSuspendida(res.statusCode, res.body));
  await comprobar401(res.statusCode);
  return res;
}

/// Identificador único de una operación de las colas, creado al meterla en la cola. Viaja en la
/// cabecera X-MantPro-Op y el PC la aplica una sola vez aunque el móvil la mande varias (se perdió la
/// respuesta, o la cola se vació por dos sitios a la vez: la pestaña y la sincronización general).
String nuevaOperacion() {
  final r = Random.secure();
  final azar = List.generate(4, (_) => r.nextInt(1 << 16).toRadixString(36).padLeft(4, '0')).join();
  return 'mp-${DateTime.now().microsecondsSinceEpoch.toRadixString(36)}-$azar';
}

/// Cabecera con el identificador [op] (vacía para lo que se metió en la cola antes de existir esto).
Map<String, String> cabeceraOperacion(Object? op) =>
    op is String && op.isNotEmpty ? {'X-MantPro-Op': op} : const {};

/// La cola «deshacer aviso completado» solo guarda ids de aviso: sus identificadores de operación van
/// en este mapa aparte (id del aviso -> operación). Importa: repetir un «deshacer» en el PC borraría
/// también el preventivo de la vez anterior.
const String _claveOpsRestaurar = 'avisos_cola_restaurar_ops';

/// {id del aviso: {'op': identificador, 't': milisegundos}}. No se borran al enviar (la otra
/// sincronización puede estar a punto de mandar el mismo «deshacer» y lo mandaría sin identificador):
/// se olvidan pasados 30 días.
Future<Map<String, dynamic>> _opsRestaurar(SharedPreferences prefs) async {
  try {
    return Map<String, dynamic>.from(json.decode(prefs.getString(_claveOpsRestaurar) ?? '{}') as Map);
  } catch (_) {
    return {};
  }
}

Future<void> guardarOpRestaurar(String idAviso, String op) async {
  final prefs = await SharedPreferences.getInstance();
  final ahora = DateTime.now().millisecondsSinceEpoch;
  final ops = await _opsRestaurar(prefs)
    ..removeWhere((_, v) => v is! Map || ahora - ((v['t'] as num?) ?? 0) > const Duration(days: 30).inMilliseconds)
    ..[idAviso] = {'op': op, 't': ahora};
  await prefs.setString(_claveOpsRestaurar, json.encode(ops));
}

Future<String?> opRestaurar(String idAviso) async {
  final v = (await _opsRestaurar(await SharedPreferences.getInstance()))[idAviso];
  return v is Map ? v['op'] as String? : null;
}

/// Quita de la cola guardada [clave] los elementos ya enviados, volviendo a leerla en ese momento:
/// mientras se enviaba se ha podido añadir algo (otro guardado, la otra sincronización), y guardar la
/// copia leída al empezar lo pisaría. Compara cada elemento entero (mapas, ids o textos).
Future<void> quitarDeColaGuardada(SharedPreferences prefs, String clave, Iterable<Object?> enviados) async {
  final quitar = enviados.map(json.encode).toSet();
  if (quitar.isEmpty) return;
  List<dynamic> cola = [];
  try { cola = json.decode(prefs.getString(clave) ?? '[]') as List<dynamic>; } catch (_) { return; }
  cola.removeWhere((e) => quitar.contains(json.encode(e)));
  await prefs.setString(clave, json.encode(cola));
}

/// Avisa de lo que no se ha podido restaurar.
void avisarFallosPapelera(Iterable<FalloRestaurar> fallos) {
  for (final f in fallos) {
    avisarSinPermisoTrabajos('${t('papelera_titulo')}: ${f.titulo}', f.motivo ?? t('papelera_err_${f.resultado}'));
  }
}

/// Antes de leer una cola para enviarla: traduce los ids temporales ya resueltos que se hayan vuelto a guardar.
Future<void> traducirColasDePapelera(SharedPreferences prefs) async {
  avisarFallosPapelera([for (final titulo in await aplicarMapa(prefs)) FalloRestaurar(titulo, 'descartados')]);
}

/// Envía las restauraciones de la papelera (van ANTES que cualquier otra cola) y pone los ids reales en lo que
/// esperaba. Lo llaman todos los envíos, ya dentro del cerrojo de envío.
/// Devuelve true si había algo restaurado (las pestañas releen entonces sus colas).
Future<bool> enviarPapelera(String ip) async {
  final prefs = await SharedPreferences.getInstance();
  if (prefs.getString(kColaRestaurarPapelera) == null && prefs.getString(kPapeleraMapa) == null &&
      prefs.getString(kPapeleraLocal) == null) {
    return false;
  }
  var sinRed = false;
  final fallos = await enviarRestauraciones(prefs, apartar: (r) => rechazoRescate(kColaRestaurarPapelera, r), enviar: (r) async {
    try {
      final url = Uri.parse("$esquemaPC://$ip/api/papelera/restaurar");
      final alPc = urlEsDelPc(url);   // la ruta con la que sale la petición
      final res = await httpPostAuth(url,
          body: json.encode(cuerpoRestaurar(r)),
          headers: {'Content-Type': 'application/json', ...cabeceraOperacion(r['op'])}).timeout(const Duration(seconds: 10));
      marcarRespuesta(kColaRestaurarPapelera, r, res.statusCode);
      // Un 404/405 solo significa «PC sin papelera» si ha contestado el PC: por la nube se reintenta como un 5xx.
      final sinRuta = res.statusCode == 404 || res.statusCode == 405;
      return (codigo: sinRuta && !alPc ? 503 : res.statusCode, cuerpo: res.body);
    } catch (_) {
      sinRed = true;
      return null;
    }
  });
  avisarFallosPapelera(fallos);
  // Cambio de usuario: lo que espera a una restauración ya contestada no es un fallo de red (se aparta).
  if (EstadoEnvio.modo != ModoEnvio.normal && !sinRed) {
    for (final (cola, elemento) in entradasRetenidas(prefs)) {
      marcarRespuesta(cola, elemento, 200);
    }
  }
  return prefs.getString(kColaRestaurarPapelera) != null || prefs.getString(kPapeleraMapa) != null;
}

/// Lo que se guarda de un trabajo a medias («Dejar en borrador»): materiales (sin descontar del
/// almacén hasta completarlo), tiempo, personas y tags. Es el campo `borrador` del pendiente.
Map<String, dynamic> borradorDeRegistro(Registro r) => {
      'materiales': r.materiales.map((m) => <String, dynamic>{'material_id': m['material_id'], 'nombre': m['nombre'], 'cantidad': m['cantidad'], if (m['unidad'] != null) 'unidad': m['unidad']}).toList(),
      'minutos_trabajo': r.minutosTrabajo,
      'personas': r.personas,
      'tags': r.tags,
      // La contrata elegida (solo su id, uuid y nombre) también se guarda a medias, como los materiales y el tiempo.
      ...camposContrataCola(r.contrataId, r.contrataUuid, r.contrataNombre),
    };

/// Los borradores primero (manteniendo el orden relativo del resto).
List<PendientePC> borradoresPrimero(Iterable<PendientePC> lista) =>
    [...lista.where((p) => p.esBorrador), ...lista.where((p) => !p.esBorrador)];

/// Manejador de la pestaña de pendientes mientras está montada (null si no lo está): añade el borrador
/// nuevo a lo que la pestaña tiene en memoria y lo guarda ella, para que su siguiente guardado no lo pise.
Future<void> Function(Map<String, dynamic> entrada, PendientePC pendiente, String ref)? manejadorNuevoBorrador;

/// Deja un trabajo NUEVO (registrado desde la ficha de una máquina o desde «Mis registros») como
/// borrador: se apunta al momento como pendiente local y en la cola `cola_nuevos` (mismo formato que
/// el alta de un pendiente), sin pasar por registros_pendientes ni /api/upload. Con la pestaña de
/// pendientes montada la añade ella (manejadorNuevoBorrador); si no, se escribe en SharedPreferences
/// con lectura-modificación-escritura inmediata (sin esperas entre leer y guardar).
Future<void> dejarTrabajoNuevoEnBorrador(Registro r) async {
  final ahora = DateTime.now().millisecondsSinceEpoch;
  final ru = ahora.toString();
  final d = "${r.detalles} [REF:$ru]";
  final maquinaUuid = await uuidDeMaquina(r.maquinaId);
  final especialidadUuid = await uuidDeEspecialidad(r.especialidadId);
  // La sede es la de la máquina si la hay; si no, la elegida.
  final sedeNueva = sedeDeMaquinaOr(await MaquinasCache.obtener(), r.maquinaId, sedeElegidaNotifier.value);
  final sedeUuid = SedesCache.uuid(sedeNueva);
  final borrador = borradorDeRegistro(r);
  final entrada = <String, dynamic>{
    if (sedeUuid != null) 'sede_id_uuid': sedeUuid,
    if (especialidadUuid != null) 'especialidad_id_uuid': especialidadUuid,
    ...camposMaquinaCola(r.maquinaId, maquinaUuid),
    'op': nuevaOperacion(), 'titulo': r.titulo, 'detalles': d, 'tags': r.tags, 'imagePath': r.imagePath,
    if (r.imagePathDespues != null) 'imagePathDespues': r.imagePathDespues,
    'prioridad': r.prioridad, 'especialidad_id': r.especialidadId, 'fotosExtra': r.fotosExtra,
    'galeriaClave': ru, 'sede_id': sedeNueva, 'borrador': borrador,
  };
  final pendiente = PendientePC(id: -ahora, titulo: r.titulo, detalles: d, prioridad: r.prioridad, especialidadId: r.especialidadId,
      sedeId: sedeNueva, asignadoA: AuthService.usuarioId, asignado: AuthService.nombre, maquinaId: r.maquinaId, borrador: borrador);
  final manejador = manejadorNuevoBorrador;
  if (manejador != null) {
    await manejador(entrada, pendiente, ru);
    return;
  }
  final prefs = await SharedPreferences.getInstance();
  List<dynamic> leerLista(String clave) {
    try { return json.decode(prefs.getString(clave) ?? '[]') as List<dynamic>; } catch (_) { return []; }
  }
  Map<String, dynamic> leerMapa(String clave) {
    try { return Map<String, dynamic>.from(json.decode(prefs.getString(clave) ?? '{}') as Map); } catch (_) { return {}; }
  }
  // Cada clave se lee y se guarda de una vez, sin esperas intermedias.
  await prefs.setString('cola_nuevos', json.encode(leerLista('cola_nuevos')..add(entrada)));
  await prefs.setString('trabajos_pc', json.encode(leerLista('trabajos_pc')..insert(0, pendiente.toJson())));
  if (r.tags.isNotEmpty) await prefs.setString('tags_locales_map', json.encode(leerMapa('tags_locales_map')..[ru] = r.tags));
  if (r.imagePath != null) await prefs.setString('fotos_locales_map', json.encode(leerMapa('fotos_locales_map')..[ru] = r.imagePath));
  if (r.imagePathDespues != null) await prefs.setString('fotos_despues_locales_map', json.encode(leerMapa('fotos_despues_locales_map')..[ru] = r.imagePathDespues));
  if (r.fotosExtra.isNotEmpty) await prefs.setString('galeria_locales_map', json.encode(leerMapa('galeria_locales_map')..[ru] = r.fotosExtra));
  datosSincronizadosNotifier.value++;
}

/// Avisa al PC de que la app pasa a segundo plano o se cierra, para que en
/// "Sesiones de dispositivos" salga "Sin conexión" al momento. Si no llega (sin
/// red), el PC lo deduce igualmente al dejar de recibir las comprobaciones.
Future<void> avisarDesconexionPC() async {
  if (!AuthService.autenticado) return;
  final ip = (await SharedPreferences.getInstance()).getString('pc_ip_url');
  if (ip == null) return;
  try {
    await http.post(Uri.parse("$esquemaPC://$ip/api/desconectar"), headers: AuthService.cabeceras())
        .timeout(const Duration(seconds: 2));
  } catch (_) {}
}

/// Descarga a disco (si falta) las fotos "antes"/"después" de una lista de
/// entradas de historial (mapas con 'serverImageName'/'serverImageNameDespues').
/// Reutilizada por todos los sitios que traen una página de /api/historial en
/// segundo plano (al subir algo, al marcar un aviso, al sincronizar todo...):
/// sin esto, esas entradas solo quedaban con la referencia al nombre de
/// fichero del servidor, y la foto solo se veía mientras había conexión
/// (streaming en vivo vía Image.network); en cuanto se perdía la conexión -o
/// se reiniciaba la app- volvía a verse "sin foto", aunque el usuario ya la
/// hubiera visto antes. Hace exactamente lo mismo que ya hacía
/// TabHistorial._descargarPagina(), pero reutilizable desde fuera de esa pestaña.
/// Progreso de la sincronización completa (SincronizadorGlobal), para la
/// barra bajo la barra superior: null cuando no hay ninguna en marcha.
final ValueNotifier<ProgresoSincronizacion?> progresoSincronizacion = ValueNotifier(null);

class ProgresoSincronizacion {
  final String texto;
  /// 0..1, o null mientras no se sabe cuánto queda (barra "indeterminada").
  final double? fraccion;
  const ProgresoSincronizacion(this.texto, [this.fraccion]);
}

/// Descarga a disco las fotos que falten de esas entradas de historial, de 4
/// en 4 y con un tiempo máximo por foto (antes iban de una en una y una foto
/// atascada paraba todas las demás). [alAvanzar] recibe (hechas, total).
Future<void> cachearFotosHistorial(String ip, List<Map<String, dynamic>> items,
    {void Function(int hechas, int total)? alAvanzar}) async {
  final dir = await getApplicationDocumentsDirectory();
  final pendientes = <String>[];
  for (var item in items) {
    for (final nombre in <String?>[item['serverImageName'], item['serverImageNameDespues'], ...listaTextos(item['serverFotosExtra'])]) {
      // Los vídeos (hasta 100 MB) no se bajan solos: se descargan al abrirlos en el visor.
      if (nombre == null || esVideoNombre(nombre) || pendientes.contains(nombre)) continue;
      if (!File(path.join(dir.path, nombre)).existsSync()) pendientes.add(nombre);
    }
  }
  if (pendientes.isEmpty) return;
  var hechas = 0, siguiente = 0;
  alAvanzar?.call(0, pendientes.length);
  Future<void> trabajador() async {
    while (siguiente < pendientes.length) {
      final nombre = pendientes[siguiente++];
      try {
        final r = await httpGetAuth(Uri.parse("$esquemaPC://$ip/api/foto/$nombre")).timeout(const Duration(seconds: 30));
        if (r.statusCode == 200) await File(path.join(dir.path, nombre)).writeAsBytes(r.bodyBytes);
      } catch (_) {}
      alAvanzar?.call(++hechas, pendientes.length);
    }
  }
  await Future.wait(List.generate(4, (_) => trabajador()));
}

// ==========================================================================
// PANTALLAS DE ACCESO
// ==========================================================================

/// Decide qué mostrar: vinculación con el PC, login, o la app.
class AuthGate extends StatefulWidget {
  const AuthGate({super.key});
  @override
  State<AuthGate> createState() => _AuthGateState();
}

class _AuthGateState extends State<AuthGate> {
  bool _cargando = true;
  String? _ip;
  // Sube con cada QR escaneado: reconstruye el login para que vuelva a preguntar al PC quién es el técnico del móvil.
  int _vinculaciones = 0;

  @override
  void initState() {
    super.initState();
    _preparar();
  }

  Future<void> _preparar() async {
    final prefs = await SharedPreferences.getInstance();
    await AuthService.cargar();
    // Sesión de antes de existir `datos_usuario_id`: las colas y cachés que hay son de este usuario.
    if (AuthService.autenticado && !prefs.containsKey('datos_usuario_id')) {
      await prefs.setInt('datos_usuario_id', AuthService.usuarioId ?? 0);
      await prefs.setString('datos_usuario_nombre', (AuthService.nombre ?? '').isNotEmpty ? AuthService.nombre! : (AuthService.login ?? ''));
    }
    if (!mounted) return;
    setState(() {
      _ip = prefs.getString('pc_ip_url');
      _cargando = false;
    });
    sesionNotifier.value = AuthService.autenticado;
  }

  Future<void> _vincular() async {
    final leido = await Navigator.push<String>(
        context, MaterialPageRoute(builder: (_) => const QRScanScreen()));
    final c = await guardarVinculacion(leido);
    if (c != null) {
      final prefs = await SharedPreferences.getInstance();
      await prefs.setString('pc_ip_url', c);
      if (mounted) setState(() { _ip = c; _vinculaciones++; });
    }
  }

  @override
  Widget build(BuildContext context) {
    if (_cargando) {
      return const Scaffold(body: Center(child: CircularProgressIndicator()));
    }
    return ValueListenableBuilder<bool>(
      valueListenable: sesionNotifier,
      builder: (context, haySesion, _) {
        if (haySesion) {
          if (AuthService.esSoloAlmacen) return const PantallaSoloAlmacen();
          return ValueListenableBuilder<int?>(
            valueListenable: pantallasNotifier,
            builder: (context, n, child) => n == null
                ? const Scaffold(body: Center(child: CircularProgressIndicator()))
                : MainScreen(key: ValueKey(n)),
          );
        }
        return LoginScreen(
          key: ValueKey(_vinculaciones),
          ip: _ip,
          onVincular: _vincular,
        );
      },
    );
  }
}

/// Pantalla de un usuario que solo es de almacén: en esta app no tiene nada que hacer (el servidor ya no le
/// manda datos de trabajos), así que se le dice que use MantPro Stock y se le deja cerrar sesión. Ni
/// sincronización, ni QR/NFC, ni avisos de fondo.
class PantallaSoloAlmacen extends StatelessWidget {
  const PantallaSoloAlmacen({super.key});

  Future<void> _salir() async {
    final prefs = await SharedPreferences.getInstance();
    await AuthService.cerrarSesion(ip: prefs.getString('pc_ip_url'));
  }

  @override
  Widget build(BuildContext context) {
    final tema = Theme.of(context);
    final nombre = (AuthService.nombre ?? '').isNotEmpty ? AuthService.nombre! : (AuthService.login ?? '');
    return Scaffold(
      body: SafeArea(
        child: Center(
          child: Padding(
            padding: const EdgeInsets.all(24),
            child: Column(
              mainAxisSize: MainAxisSize.min,
              children: [
                Icon(Icons.warehouse_outlined, size: 88, color: tema.colorScheme.primary),
                const SizedBox(height: 16),
                Text(nombre, style: tema.textTheme.headlineSmall, textAlign: TextAlign.center),
                const SizedBox(height: 16),
                Text(tt('msg_usuario_almacen', 'Tu usuario es de almacén. Para el stock usa la app MantPro Stock.'),
                    style: tema.textTheme.bodyLarge, textAlign: TextAlign.center),
                const SizedBox(height: 32),
                SizedBox(
                  width: double.infinity,
                  height: 48,
                  child: ElevatedButton.icon(
                    onPressed: _salir,
                    icon: const Icon(Icons.logout),
                    label: Text(tt('btn_cerrar_sesion', 'Cerrar sesión')),
                  ),
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}

class LoginScreen extends StatefulWidget {
  final String? ip;
  final VoidCallback onVincular;
  const LoginScreen({super.key, required this.ip, required this.onVincular});
  @override
  State<LoginScreen> createState() => _LoginScreenState();
}

class _LoginScreenState extends State<LoginScreen> {
  final _usuario = TextEditingController();
  final _password = TextEditingController();
  bool _cargando = false;
  bool _oculta = true;
  String? _error;

  String? _usuarioRelleno;

  @override
  void initState() {
    super.initState();
    _cargarAdjudicado();
  }

  /// Si el móvil está adjudicado a un técnico, le deja puesto su usuario:
  /// primero lo guardado (sin conexión) y luego lo que diga el PC.
  Future<void> _cargarAdjudicado() async {
    await AuthService.cargarAdjudicado();
    if (mounted) _rellenarUsuario();
    if (widget.ip != null) {
      await AuthService.consultarAdjudicado(widget.ip!);
      if (mounted) _rellenarUsuario();
    }
  }

  void _rellenarUsuario() {
    final adj = AuthService.movilAdjudicado;
    setState(() {
      if (_usuario.text.isEmpty || _usuario.text == _usuarioRelleno) {
        _usuario.text = adj?['login'] ?? '';
      }
      _usuarioRelleno = adj?['login'];
    });
  }

  @override
  void dispose() {
    _usuario.dispose();
    _password.dispose();
    super.dispose();
  }

  Future<void> _entrar({bool apartarCambios = false}) async {
    if (widget.ip == null) {
      setState(() => _error = tt('login_sin_pc',
          'Primero vincula el móvil con el PC escaneando el QR.'));
      return;
    }
    if (_usuario.text.trim().isEmpty || _password.text.isEmpty) {
      setState(() => _error = tt('login_vacio', 'Introduce usuario y contraseña.'));
      return;
    }
    setState(() { _cargando = true; _error = null; });
    final error = await AuthService.iniciarSesion(
        widget.ip!, _usuario.text.trim(), _password.text, apartarCambios: apartarCambios);
    if (!mounted) return;
    setState(() { _cargando = false; _error = error == kErrorCertificadoCambiado ? null : error; });
    if (error == kErrorCertificadoCambiado) {
      await mostrarAvisoCertificado(context, () async => widget.onVincular());
    }
  }

  /// Tras confirmar, entra sin enviar nada: los cambios sin enviar del usuario anterior se guardan aparte.
  Future<void> _entrarApartando() async {
    final nombre = AuthService.cambiosPendientesDe ?? '';
    final ok = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        content: Text(tt('msg_entrar_apartando',
            'Los cambios sin enviar de {nombre} se guardarán aparte en este móvil y se enviarán cuando esa persona vuelva a entrar. ¿Continuar?')
            .replaceAll('{nombre}', nombre)),
        actions: [
          TextButton(onPressed: () => Navigator.pop(ctx, false), child: Text(t('btn_no'))),
          TextButton(onPressed: () => Navigator.pop(ctx, true), child: Text(t('btn_si'))),
        ],
      ),
    );
    if (ok == true) await _entrar(apartarCambios: true);
  }

  @override
  Widget build(BuildContext context) {
    final tema = Theme.of(context);
    return Scaffold(
      body: SafeArea(
        child: Center(
          child: SingleChildScrollView(
            padding: const EdgeInsets.all(24),
            child: Column(
              mainAxisSize: MainAxisSize.min,
              children: [
                Icon(Icons.build_circle, size: 88, color: tema.colorScheme.primary),
                const SizedBox(height: 16),
                Text('MantPro', style: tema.textTheme.headlineSmall),
                const SizedBox(height: 4),
                Text(
                  tt('login_subtitulo', 'Identifícate para registrar tus trabajos'),
                  style: tema.textTheme.bodySmall,
                  textAlign: TextAlign.center,
                ),
                if (AuthService.movilAdjudicado != null) ...[
                  const SizedBox(height: 8),
                  Text(
                    tt('login_movil_de', 'Móvil adjudicado a {nombre}')
                        .replaceAll('{nombre}', AuthService.movilAdjudicado!['nombre']!),
                    style: tema.textTheme.bodyMedium?.copyWith(color: tema.colorScheme.primary),
                    textAlign: TextAlign.center,
                  ),
                ],
                const SizedBox(height: 28),
                TextField(
                  controller: _usuario,
                  autocorrect: false,
                  textInputAction: TextInputAction.next,
                  decoration: InputDecoration(
                    labelText: tt('login_usuario', 'Usuario'),
                    prefixIcon: const Icon(Icons.person_outline),
                    border: const OutlineInputBorder(),
                  ),
                ),
                const SizedBox(height: 16),
                TextField(
                  controller: _password,
                  obscureText: _oculta,
                  onSubmitted: (_) => _entrar(),
                  decoration: InputDecoration(
                    labelText: tt('login_password', 'Contraseña'),
                    prefixIcon: const Icon(Icons.lock_outline),
                    border: const OutlineInputBorder(),
                    suffixIcon: IconButton(
                      icon: Icon(_oculta ? Icons.visibility : Icons.visibility_off),
                      onPressed: () => setState(() => _oculta = !_oculta),
                    ),
                  ),
                ),
                const SizedBox(height: 12),
                AvisoCertificadoTarjeta(escanear: () async => widget.onVincular()),
                if (_cargando) ValueListenableBuilder<String?>(
                  valueListenable: AuthService.progresoEntrada,
                  builder: (_, progreso, __) => Padding(
                    padding: const EdgeInsets.only(top: 12),
                    child: Text(progreso ?? tt('login_conectando', 'Conectando…'), textAlign: TextAlign.center, style: tema.textTheme.bodyMedium),
                  ),
                ),
                if (_error != null) ...[
                  const SizedBox(height: 12),
                  Text(_error!,
                      style: TextStyle(color: tema.colorScheme.error),
                      textAlign: TextAlign.center),
                ],
                // Salida cuando no se pueden enviar los cambios del usuario anterior: entrar guardándolos aparte
                // (no se pierde nada; los recupera y envía cuando ese usuario vuelva a entrar).
                if (_error != null && AuthService.cambiosPendientesDe != null) ...[
                  const SizedBox(height: 12),
                  OutlinedButton(
                    onPressed: _cargando ? null : _entrarApartando,
                    child: Text(tt('btn_entrar_apartando', 'Entrar y guardar aparte los cambios de {nombre}')
                        .replaceAll('{nombre}', AuthService.cambiosPendientesDe!), textAlign: TextAlign.center),
                  ),
                ],
                const SizedBox(height: 24),
                SizedBox(
                  width: double.infinity,
                  height: 48,
                  child: ElevatedButton(
                    onPressed: _cargando ? null : _entrar,
                    child: _cargando
                        ? const SizedBox(width: 20, height: 20,
                            child: CircularProgressIndicator(strokeWidth: 2))
                        : Text(tt('login_entrar', 'ENTRAR')),
                  ),
                ),
                const SizedBox(height: 12),
                TextButton.icon(
                  onPressed: _cargando ? null : widget.onVincular,
                  icon: const Icon(Icons.qr_code_scanner),
                  label: Text(widget.ip == null
                      ? tt('btn_vincular_pc', 'Vincular PC')
                      : tt('btn_vincular_otro_pc', 'Vincular otro PC')),
                ),
                Text(
                  widget.ip == null
                      ? tt('login_pc_no_vinculado', 'Sin PC vinculado')
                      : 'PC: ${widget.ip}',
                  style: tema.textTheme.bodySmall?.copyWith(color: Colors.grey),
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}

// --- GESTOR DE TEMA GLOBAL ---
final ValueNotifier<ThemeMode> themeNotifier = ValueNotifier(ThemeMode.dark);
// Tamaño de página usado en los refrescos de historial en segundo plano (fuera de la pestaña Historial)
const int _historialPorPagina = 50;

final FlutterLocalNotificationsPlugin pluginNotificaciones = FlutterLocalNotificationsPlugin();

// --- EVALUADOR DIARIO DE NOTIFICACIONES ---
Future<void> evaluarNotificacionesAvisos() async {
  final prefs = await SharedPreferences.getInstance();
  bool hayPendientes = false;

  if (prefs.getString('avisos_cache') != null) {
    try {
      final List<dynamic> d = json.decode(prefs.getString('avisos_cache')!);
      final hoy = DateTime.now();
      final locales = await lecturasLocales();

      String? strComp = prefs.getString('avisos_cola_completados');
      List<dynamic> colaComp = strComp != null ? json.decode(strComp) : [];

      String? strRest = prefs.getString('avisos_cola_restaurar');
      List<String> colaRest = strRest != null ? List<String>.from(json.decode(strRest)) : [];

      for (var i in d) {
        final a = AvisoPC.fromJson(i);
        // Recalculamos con la fecha de hoy del propio móvil (no la del último
        // sincronizado), así el aviso sigue siendo correcto aunque lleve
        // meses sin conectar con el PC.
        recalcularAviso(a, hoy, locales);

        String idStr = a.id.toString();
        bool marcadoListo = colaComp.any((x) => x['id'] == idStr);
        bool marcadoRestaurar = colaRest.contains(idStr);

        if ((a.estado == "PENDIENTE" || marcadoRestaurar) && !marcadoListo) {
          hayPendientes = true;
          break;
        }
      }
    } catch (_) {}
  }

  if (hayPendientes) {
    final AndroidNotificationDetails androidDetails = AndroidNotificationDetails(
      'canal_avisos', t('notif_canal_avisos_nombre'),
      channelDescription: t('notif_canal_avisos_desc'),
      importance: Importance.max, priority: Priority.high, icon: '@mipmap/ic_launcher');
    final NotificationDetails platformDetails = NotificationDetails(android: androidDetails);


    // Calcular cuándo son las próximas 8:00 AM
    tz.TZDateTime now = tz.TZDateTime.now(tz.local);
    tz.TZDateTime scheduledDate = tz.TZDateTime(tz.local, now.year, now.month, now.day, 8);
    // Si ya pasaron las 8 de la mañana de hoy, programamos para mañana
    if (scheduledDate.isBefore(now)) {
      scheduledDate = scheduledDate.add(const Duration(days: 1));
    }


    // Programar alarma exacta
    await pluginNotificaciones.zonedSchedule(
      id: 1,
      title: t('notif_titulo'),
      body: t('notif_cuerpo'),
      scheduledDate: scheduledDate,
      notificationDetails: platformDetails,
      androidScheduleMode: AndroidScheduleMode.exactAllowWhileIdle,
      matchDateTimeComponents: DateTimeComponents.time, // Hace que se repita todos los días a esa misma hora
    );
  } else {
        // Si todo está OK, aborta la notificación de las 8:00 AM
    await pluginNotificaciones.cancel(id: 1);
  }
}

// --- COMPROBADOR DE ACTUALIZACIONES (GitHub Releases) ---
// IMPORTANTE: sube este número cada vez que publiques un nuevo release en GitHub (tag vX.Y.Z),
// así la app sabrá que la instalada se ha quedado atrás.
// Al compilar en GitHub se sustituye por la versión del tag; compilada desde el
// código (en local) se queda así, igual que el PC, y no busca actualizaciones.
const String kAppVersion = 'Dev Version';
const String kRepoOwner = 'AnabasaSoft';
const String kRepoName = 'MantPro';

/// Compara dos versiones tipo "1.2.3" (o "v1.2.3"): <0 si a es más antigua que b, 0 si son iguales, >0 si es más nueva.
/// Admite el prefijo "v" y sufijos de versión de pruebas ("3.10.2-dev1",
/// "3.10.2-rc.1"): se compara la parte numérica y, si es igual, la versión
/// final va por delante de sus versiones de pruebas (antes "2-dev1" se leía
/// como 0, y una versión de pruebas creía ser la 3.10.0).
/// Clave ordenable de una versión: parte numérica, luego si es final (va por
/// delante de sus versiones de pruebas) y, entre versiones de pruebas del mismo
/// número, su etiqueta y su número: 3.10.2-dev < 3.10.2-dev.1 < 3.10.2-dev.3 <
/// 3.10.2-beta < 3.10.2-rc.1 < 3.10.2. Igual que clave_version() en el PC.
List<int> _claveVersion(String v) {
  const ordenPruebas = {'dev': 0, 'alpha': 1, 'a': 1, 'beta': 2, 'b': 2, 'rc': 3};
  final limpia = v.trim().replaceFirst(RegExp(r'^[vV]'), '');
  final guion = limpia.indexOf('-');
  final numeros = guion < 0 ? limpia : limpia.substring(0, guion);
  final partes = numeros.split('.').map((s) => int.tryParse(s.trim()) ?? 0).take(3).toList();
  while (partes.length < 3) { partes.add(0); }
  if (guion < 0) return [...partes, 1, 0, 0];
  final sufijo = limpia.substring(guion + 1).toLowerCase();
  final etiqueta = sufijo.replaceAll(RegExp(r'[^a-z]'), '');
  final numero = RegExp(r'\d+').firstMatch(sufijo)?.group(0);
  return [...partes, 0, ordenPruebas[etiqueta] ?? 0, int.tryParse(numero ?? '') ?? 0];
}

int _compararVersiones(String a, String b) {
  final ka = _claveVersion(a), kb = _claveVersion(b);
  for (int i = 0; i < ka.length; i++) {
    if (ka[i] != kb[i]) return ka[i].compareTo(kb[i]);
  }
  return 0;
}

/// Release más nueva de la lista de GitHub. A quien tiene una versión estable
/// solo se le ofrecen estables; a quien ya tiene instalada una versión de
/// pruebas (-dev, -beta, -rc…), también las de pruebas. («releases/latest» de
/// GitHub nunca devuelve pre-releases, por eso se pide la lista.)
Map<String, dynamic>? _releaseMasNueva(List<dynamic> releases) {
  final aceptaPruebas = kAppVersion.contains('-');
  Map<String, dynamic>? mejor;
  for (final r in releases.whereType<Map<String, dynamic>>()) {
    final tag = (r['tag_name'] ?? '').toString();
    if (tag.isEmpty || r['draft'] == true || (r['prerelease'] == true && !aceptaPruebas)) continue;
    if (mejor == null || _compararVersiones(tag, mejor['tag_name'].toString()) > 0) mejor = r;
  }
  return mejor;
}

/// Consulta el último release del repo en GitHub y, si hay una versión más nueva que la instalada,
/// muestra un diálogo para descargarla. Por defecto no molesta más de una vez al día ni repite
/// aviso para una versión que el usuario ya descartó con "Luego" (salvo que 'forzar' sea true).
Future<void> comprobarActualizacionGitHub(BuildContext context, {bool forzar = false}) async {
  // Compilada desde el código (no desde un tag): su versión no es real y
  // siempre parecería desactualizada, así que no se busca nada.
  if (!RegExp(r'^\d').hasMatch(kAppVersion)) {
    if (forzar && context.mounted) {
      ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(t("msg_actualizaciones_codigo_fuente"))));
    }
    return;
  }
  final prefs = await SharedPreferences.getInstance();
  if (!forzar) {
    final ultima = prefs.getInt('update_ultima_comprobacion') ?? 0;
    if (DateTime.now().millisecondsSinceEpoch - ultima < const Duration(hours: 24).inMilliseconds) return;
  }
  try {
    final res = await http.get(
      Uri.parse('https://api.github.com/repos/$kRepoOwner/$kRepoName/releases?per_page=30'),
      headers: {'Accept': 'application/vnd.github+json'},
    ).timeout(const Duration(seconds: 6));
    await prefs.setInt('update_ultima_comprobacion', DateTime.now().millisecondsSinceEpoch);
    if (res.statusCode != 200) { if (forzar && context.mounted) _mostrarSnackSinNovedad(context, error: true); return; }
    final data = _releaseMasNueva(json.decode(res.body) as List<dynamic>) ?? {};
    final String tag = (data['tag_name'] ?? '').toString();
    final String notas = (data['body'] ?? '').toString();
    if (tag.isEmpty) return;
    if (_compararVersiones(tag, kAppVersion) <= 0) { if (forzar && context.mounted) _mostrarSnackSinNovedad(context, error: false); return; }
    final descartada = prefs.getString('update_descartada');
    if (!forzar && descartada == tag) return; // el usuario ya dijo "Luego" para esta versión
    if (!context.mounted) return;
    showDialog(context: context, barrierDismissible: true, builder: (ctx) => AlertDialog(
      title: Text(t("msg_nueva_version_titulo")),
      content: SingleChildScrollView(child: Column(crossAxisAlignment: CrossAxisAlignment.start, mainAxisSize: MainAxisSize.min, children: [
        Text(t("msg_nueva_version_cuerpo").replaceAll('{actual}', kAppVersion).replaceAll('{nueva}', tag)),
        if (notas.trim().isNotEmpty) ...[const SizedBox(height: 10), Text(notas.trim(), style: const TextStyle(fontSize: 12, color: Colors.grey))],
      ])),
      actions: [
        TextButton(onPressed: () async { await prefs.setString('update_descartada', tag); if (ctx.mounted) Navigator.pop(ctx); }, child: Text(t("btn_luego"))),
        // Descarga el APK y abre el instalador de Android (antes llevaba a GitHub).
        ElevatedButton.icon(icon: const Icon(Icons.system_update), label: Text(t("btn_actualizar")), onPressed: () {
          Navigator.pop(ctx);
          descargarEInstalar(context, data, 'MantPro.apk');
        }),
      ],
    ));
  } catch (e) { if (forzar && context.mounted) _mostrarSnackSinNovedad(context, error: true); } // sin conexión o GitHub caído: no molestamos
}

void _mostrarSnackSinNovedad(BuildContext context, {required bool error}) {
  ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(error ? t("msg_sin_actualizaciones_sin_conexion") : t("msg_ya_ultima_version").replaceAll('{version}', kAppVersion))));
}

// Permite mostrar diálogos desde código de sincronización en segundo plano
// (sin depender de la pantalla que esté visible en ese momento).
final GlobalKey<NavigatorState> navigatorKeyApp = GlobalKey<NavigatorState>();

// Avisa con un diálogo cuando la sincronización en segundo plano descubre que
// el PC ha rechazado algún cambio de trabajos pendiente por falta de permisos
// (p. ej. el admin le ha quitado al usuario el rol de técnico). Sin este
// aviso el cambio se perdería en silencio, ya que se descarta de la cola al
// no tener sentido reintentarlo.
void _alDenegarPermisoTrabajos() {
  final mensajes = permisoDenegadoNotifier.value;
  if (mensajes.isEmpty) return;
  final context = navigatorKeyApp.currentState?.overlay?.context;
  if (context == null) return;
  showDialog(
    context: context,
    builder: (_) => AlertDialog(
      title: Text(tt('titulo_sin_permiso', 'Cambios no aplicados')),
      content: Text(
          '${tt('msg_cambios_rechazados', 'El servidor ha rechazado estos cambios y se han quitado de la cola:')}\n\n${mensajes.map((m) => '• $m').join('\n')}'),
      actions: [
        TextButton(
          onPressed: () => Navigator.pop(context),
          child: Text(tt('btn_aceptar', 'Aceptar')),
        ),
      ],
    ),
  );
  permisoDenegadoNotifier.value = [];
}

// Un trabajo que no cabe por MantPro Cloud se queda en su cola hasta conectar con el PC: se avisa una vez.
bool _avisoEnvioGrandeAbierto = false;
void _alEnvioGrande() {
  final context = navigatorKeyApp.currentState?.overlay?.context;
  if (context == null || _avisoEnvioGrandeAbierto) return;
  _avisoEnvioGrandeAbierto = true;
  showDialog(
    context: context,
    builder: (_) => AlertDialog(
      content: Text(textoAvisoEnvioGrande(hostPC)),
      actions: [TextButton(onPressed: () => Navigator.pop(context), child: Text(t('btn_aceptar')))],
    ),
  ).whenComplete(() => _avisoEnvioGrandeAbierto = false);
}

// Cambios sin enviar hechos con otros datos (ver identidad_datos.dart): nunca se envían ni se borran solos.
final ValueNotifier<int> datosDistintosNotifier = ValueNotifier(0);
/// Para reconstruir las pestañas tras enviar o descartar (ver _sinPantallas). null = sin ellas mientras tanto.
final ValueNotifier<int?> pantallasNotifier = ValueNotifier(0);
bool _datosDistintosAbierto = false;
DateTime? _datosDistintosAplazado;   // cerrado sin elegir: no se repite en cada envío

/// Anota la identidad de los datos de una respuesta; con [avisar] (envíos) pregunta si no es la de los cambios.
Future<void> anotarRespuestaIdentidad(Map<String, String> cabeceras, {bool avisar = false}) async {
  final identidad = identidadDeRespuesta(cabeceras);
  if (identidad == null) return;
  final prefs = await SharedPreferences.getInstance();
  final distinta = await anotarIdentidad(prefs, identidad, hayPendientes: hayCambiosSinEnviar(prefs));
  if (distinta && avisar) datosDistintosNotifier.value++;
}

// Fuera de la zona del envío que lo ha detectado: lo que se haga desde el diálogo tiene su propio turno.
void _alDatosDistintos() => Zone.root.run(_preguntarDatosDistintos);

Future<void> _preguntarDatosDistintos() async {
  if (_datosDistintosAbierto || !AuthService.autenticado) return;
  final aplazado = _datosDistintosAplazado;
  if (aplazado != null && DateTime.now().difference(aplazado) < const Duration(minutes: 5)) return;
  final prefs = await SharedPreferences.getInstance();
  if (_datosDistintosAbierto || !datosDistintos(prefs, hayPendientes: hayCambiosSinEnviar(prefs))) return;
  final context = navigatorKeyApp.currentState?.overlay?.context;
  if (context == null || !context.mounted) return;
  _datosDistintosAbierto = true;
  final n = '${contarCambiosSinEnviar(prefs)}';
  try {
    final enviar = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        content: Text(t('datos_distintos_msg').replaceAll('{n}', n)),
        actions: [
          TextButton(onPressed: () => Navigator.pop(ctx), child: Text(t('btn_cancelar'))),
          TextButton(onPressed: () => Navigator.pop(ctx, false), child: Text(t('datos_descartar'))),
          TextButton(onPressed: () => Navigator.pop(ctx, true), child: Text(t('datos_enviar_igualmente'))),
        ],
      ),
    );
    if (enviar == true) {
      await _enviarIgualmente();
      return;
    }
    if (enviar == false && context.mounted) {
      final seguro = await showDialog<bool>(
        context: context,
        builder: (ctx) => AlertDialog(
          content: Text(t('datos_descartar_confirmar').replaceAll('{n}', n)),
          actions: [
            TextButton(onPressed: () => Navigator.pop(ctx, false), child: Text(t('btn_cancelar'))),
            TextButton(onPressed: () => Navigator.pop(ctx, true), child: Text(t('datos_descartar'))),
          ],
        ),
      );
      if (seguro == true) {
        await _descartarCambios();
        return;
      }
    }
    _datosDistintosAplazado = DateTime.now();
  } finally {
    _datosDistintosAbierto = false;
  }
}

/// Las pestañas tienen sus colas en memoria: se quitan mientras se tocan y se vuelven a montar después.
Future<void> _sinPantallas(Future<void> Function() f) async {
  final n = pantallasNotifier.value ?? 0;
  navigatorKeyApp.currentState?.popUntil((r) => r.isFirst);
  pantallasNotifier.value = null;
  try {
    EstadoEnvio.nuevaEpoca();   // los envíos que esperan turno llevan las colas viejas: abortan
    await serializarEnvio(f);
    await SedesCache.cargar();
    await cargarBorradoresChecklist();
  } on EpocaCambiada {
    // La sesión ha cambiado a medias: lo no enviado sigue en el móvil.
  } finally {
    pantallasNotifier.value = n + 1;
  }
}

Future<void> _enviarIgualmente() => _sinPantallas(() async {
      final prefs = await SharedPreferences.getInstance();
      final ip = prefs.getString('pc_ip_url');
      if (ip == null) return;
      await enviarHeredados(prefs, actual: AuthService.usuarioId ?? 0,
          enviar: () => SincronizadorGlobal._sincronizarEnSerie(ip, soloEnviar: true));
    });

Future<void> _descartarCambios() => _sinPantallas(() async {
      final prefs = await SharedPreferences.getInstance();
      await descartarCambiosSinEnviar(prefs);
      await aceptarIdentidadServidor(prefs);
    });

void main() async {
  WidgetsFlutterBinding.ensureInitialized();
  unawaited(Nfc.iniciar());   // etiquetas NFC de máquina (sin NFC no hace nada)
  // Conexión cifrada con el PC (ver conexion_segura.dart): antes de
  // cualquier petición. Si este móvil se vinculó por HTTP con un PC que ya
  // tiene HTTPS, pasa aquí a HTTPS, antes de que ninguna pantalla lea la
  // dirección del PC (sin conexión no espera más de un segundo).
  await iniciarConexionSegura();
  final ipGuardada = (await SharedPreferences.getInstance()).getString('pc_ip_url');
  if (ipGuardada != null && ipGuardada.isNotEmpty) await migrarAHttps(ipGuardada);
  // Rutas del PC y de la nube: se recuerda la activa y se vuelve a decidir sin esperar (la app es offline).
  await RutasServidor.cargar();
  await SedesCache.cargar();   // sedes del técnico y la elegida (sin conexión)
  unawaited(RutasServidor.resolver(forzar: true));

  tz.initializeTimeZones();
  try {
    final currentTimeZone = await FlutterTimezone.getLocalTimezone();
    tz.setLocalLocation(tz.getLocation(currentTimeZone));
  } catch (e) {
    tz.setLocalLocation(tz.getLocation('Europe/Madrid'));
  }

  const AndroidInitializationSettings initSettingsAndroid = AndroidInitializationSettings('@mipmap/ic_launcher');
  const InitializationSettings initSettings = InitializationSettings(android: initSettingsAndroid);
  await pluginNotificaciones.initialize(settings: initSettings);

  final androidImpl = pluginNotificaciones
  .resolvePlatformSpecificImplementation<AndroidFlutterLocalNotificationsPlugin>();
  await androidImpl?.requestNotificationsPermission();
  await androidImpl?.requestExactAlarmsPermission();

  final prefs = await SharedPreferences.getInstance();
  final bool isDark = prefs.getBool('is_dark_mode') ?? true;
  themeNotifier.value = isDark ? ThemeMode.dark : ThemeMode.light;
  await cargarIdiomaGuardado();
  await cargarBorradoresChecklist();   // listas de comprobación a medias (marca 📝 en las tarjetas)
  // Después de cargar el idioma: el nombre del canal de su notificación va traducido.
  ServicioConexion.inicializar();
  // El nombre del canal sigue al idioma (el primero puede ser el provisional)
  idiomaNotifier.addListener(ServicioConexion.retraducir);
  await AuthService.cargar();
  sesionNotifier.value = AuthService.autenticado;
  if (AuthService.autenticado && !AuthService.esSoloAlmacen) unawaited(programarAvisosFondo());
  permisoDenegadoNotifier.addListener(_alDenegarPermisoTrabajos);
  envioGrandeNotifier.addListener(_alEnvioGrande);
  datosDistintosNotifier.addListener(_alDatosDistintos);
  runApp(const MyApp());
}

class MyApp extends StatelessWidget {
  const MyApp({super.key});

  @override
  Widget build(BuildContext context) {
    return ValueListenableBuilder<String>(
      valueListenable: idiomaNotifier,
      builder: (_, idiomaActual, __) {
        return ValueListenableBuilder<ThemeMode>(
          valueListenable: themeNotifier,
          builder: (_, mode, __) {
            return MaterialApp(
              navigatorKey: navigatorKeyApp,
              home: ValueListenableBuilder<bool>(
                valueListenable: idiomaElegidoNotifier,
                builder: (_, elegido, __) => elegido ? const AuthGate() : const PantallaElegirIdioma(),
              ),
              debugShowCheckedModeBanner: false,
              onGenerateTitle: (_) => t('app_titulo'),
              themeMode: mode,
              theme: ThemeData.light().copyWith(
                scaffoldBackgroundColor: const Color(0xFFF5F5F5),
                appBarTheme: const AppBarTheme(backgroundColor: Color(0xFF37474F), foregroundColor: Colors.white),
                cardColor: Colors.white,
                colorScheme: const ColorScheme.light(primary: Color(0xFF37474F), secondary: Colors.orangeAccent),
                bottomNavigationBarTheme: const BottomNavigationBarThemeData(backgroundColor: Color(0xFF37474F), selectedItemColor: Colors.white, unselectedItemColor: Colors.white60),
              ),
              darkTheme: ThemeData.dark().copyWith(
                scaffoldBackgroundColor: const Color(0xFF121212),
                appBarTheme: const AppBarTheme(backgroundColor: Color(0xFF1F1F1F), foregroundColor: Colors.white),
                cardColor: const Color(0xFF2C2C2C),
                dividerColor: Colors.grey[700],
                colorScheme: const ColorScheme.dark(primary: Color(0xFF90CAF9), secondary: Colors.orangeAccent, surface: Color(0xFF2C2C2C)),
                bottomNavigationBarTheme: const BottomNavigationBarThemeData(backgroundColor: Color(0xFF1F1F1F), selectedItemColor: Color(0xFF90CAF9), unselectedItemColor: Colors.grey),
              ),
            );
          },
        );
      },
    );
  }
}

// ==========================================
// 1. MODELOS DE DATOS
// ==========================================
/// Caché local del listado de máquinas del PC, para poder elegir a qué
/// máquina se vincula un trabajo aunque no haya conexión en ese momento.
/// Los uuid guardados en un cambio de la cola («uuid» del propio registro y «<campo>_uuid» de lo que
/// referencia) como campos para mandarlos con él. El PC o la nube cambian así cada id por el suyo
/// (ver nucleo/ids_movil.py): sin esto, un cambio apuntado con las listas de una ruta y enviado por
/// la otra iría al registro que allí tenga el mismo número.
Map<String, String> camposUuid(Map d) => {
  for (final e in d.entries)
    if ((e.key == 'uuid' || e.key.toString().endsWith('_uuid')) && e.value != null && '${e.value}'.isNotEmpty)
      e.key.toString(): '${e.value}'
};

/// uuid de los registros de colas que solo guardan el id (pendientes por borrar, avisos por
/// deshacer): se apuntan aparte, en «uuids_<cola>», al crear el cambio.
Future<void> anotarUuidCola(String cola, String id, String? uuid) async {
  if (uuid == null || uuid.isEmpty) return;
  final p = await SharedPreferences.getInstance();
  Map<String, dynamic> m = {};
  try { m = Map<String, dynamic>.from(json.decode(p.getString('uuids_$cola') ?? '{}')); } catch (_) {}
  m[id] = uuid;
  await p.setString('uuids_$cola', json.encode(m));
}

/// {'uuid': ...} del registro [id] de esa cola, para mandarlo con él (vacío si no se apuntó).
Future<Map<String, String>> uuidDeCola(String cola, String id) async {
  final p = await SharedPreferences.getInstance();
  try {
    final u = Map<String, dynamic>.from(json.decode(p.getString('uuids_$cola') ?? '{}'))[id];
    return u is String && u.isNotEmpty ? {'uuid': u} : {};
  } catch (_) {
    return {};
  }
}

/// uuid de la especialidad [id] en la lista guardada en el móvil.
Future<String?> uuidDeEspecialidad(int? id) async {
  if (id == null) return null;
  for (final e in await EspecialidadesCache.obtener()) {
    if (e['id'] == id) return e['uuid'] as String?;
  }
  return null;
}

/// uuid de la contrata [id] en la lista guardada en el móvil.
Future<String?> uuidDeContrata(int? id) async {
  if (id == null) return null;
  for (final c in await ContratasCache.obtener()) {
    if (c['id'] == id) return c['uuid'] as String?;
  }
  return null;
}

/// uuid de la máquina [id] en la lista guardada en el móvil (la misma de la que se eligió).
Future<String?> uuidDeMaquina(int? id) async {
  if (id == null) return null;
  for (final m in await MaquinasCache.obtener()) {
    if (m['id'] == id) return m['uuid'] as String?;
  }
  return null;
}

/// Etiqueta QR de una máquina: «mantpro:maquina:<uuid>» (las de ahora: el uuid es el
/// mismo en el PC, en MantPro Cloud y en los demás equipos) o «mantpro:maquina:<id>»
/// (las antiguas: el id solo coincide con el móvil conectado directamente al PC).
final _reQrMaquina = RegExp(r'^mantpro:maquina:([0-9A-Za-z-]+)$');

bool esQrDeMaquina(String leido) => _reQrMaquina.hasMatch(leido.trim());

/// Etiqueta antigua, con el id de la máquina en vez del uuid.
bool esQrAntiguo(String leido) {
  final m = _reQrMaquina.firstMatch(leido.trim());
  return m != null && int.tryParse(m.group(1)!) != null;
}

/// Id (en la lista guardada en el móvil) de la máquina de una etiqueta QR, o null si no está.
/// [listaDeNube]: la lista se bajó de MantPro Cloud. Entonces una etiqueta antigua no vale:
/// su id es el del PC, y en la nube puede ser el de OTRA máquina.
int? idMaquinaDeQr(String leido, List<Map<String, dynamic>> lista, {bool listaDeNube = false}) {
  final m = _reQrMaquina.firstMatch(leido.trim());
  if (m == null) return null;
  final codigo = m.group(1)!;
  final porUuid = lista.where((x) => (x['uuid'] as String?)?.toLowerCase() == codigo.toLowerCase());
  if (porUuid.isNotEmpty) return porUuid.first['id'] as int?;
  final id = int.tryParse(codigo);
  if (id != null && !listaDeNube && lista.any((x) => x['id'] == id)) return id;
  return null;
}

/// Filas de la ficha técnica de una máquina (llegan con /api/maquinas y van en su caché), en orden.
/// Un PC antiguo no las manda: lista vacía.
List<({String nombre, String valor})> fichaTecnica(Map<String, dynamic>? maquina) {
  final filas = maquina?['ficha'];
  if (filas is! List) return [];
  return [
    for (final f in filas.whereType<Map>())
      if ('${f['nombre'] ?? ''}'.trim().isNotEmpty && '${f['valor'] ?? ''}'.trim().isNotEmpty)
        (nombre: '${f['nombre']}', valor: '${f['valor']}'),
  ];
}

/// Clase ABC de una máquina («A», «B», «C» o vacío), también la que hereda de su superior: la calcula el PC y va en la
/// caché. Un PC antiguo no la manda: vacío.
String claseMaquina(Map<String, dynamic>? maquina) {
  final clase = '${maquina?['clase_efectiva'] ?? ''}';
  return const ['A', 'B', 'C'].contains(clase) ? clase : '';
}

class MaquinasCache {
  static const _clave = 'maquinas_cache';
  static const _claveNube = 'maquinas_cache_nube';   // la lista se bajó de MantPro Cloud (sus ids no son los del PC)

  static Future<bool> deNube() async => (await SharedPreferences.getInstance()).getBool(_claveNube) ?? false;

  static Future<List<Map<String, dynamic>>> obtener() async {
    final prefs = await SharedPreferences.getInstance();
    final datos = prefs.getString(_clave);
    if (datos == null) return [];
    try {
      return List<Map<String, dynamic>>.from(
          (json.decode(datos) as List).map((e) => Map<String, dynamic>.from(e)));
    } catch (_) {
      return [];
    }
  }

  /// true si la lista se bajó (200) y se guardó.
  static Future<bool> sincronizar(String ip) async {
    try {
      final res = await httpGetAuth(Uri.parse("$esquemaPC://$ip/api/maquinas")).timeout(const Duration(seconds: 5));
      if (res.statusCode == 200) {
        final prefs = await SharedPreferences.getInstance();
        await prefs.setString(_clave, res.body);
        await prefs.setBool(_claveNube, RutasServidor.enNube.value);
        return true;
      }
    } catch (_) {}
    return false;
  }

  /// Construye la lista indentada (nombre visible, id) para un desplegable.
  static List<MapEntry<String, int?>> arbol(List<Map<String, dynamic>> planas) {
    final porPadre = <dynamic, List<Map<String, dynamic>>>{};
    for (var m in planas.where((m) => enSedeElegida(m['sede_id']))) {   // solo las de la sede elegida
      porPadre.putIfAbsent(m['padre_id'], () => []).add(m);
    }
    final resultado = <MapEntry<String, int?>>[MapEntry(t("lbl_sin_maquina"), null)];
    void anadir(dynamic padreId, int nivel) {
      for (var m in (porPadre[padreId] ?? [])) {
        resultado.add(MapEntry(("    " * nivel) + m['nombre'], m['id']));
        anadir(m['id'], nivel + 1);
      }
    }
    anadir(null, 0);
    return resultado;
  }
}

/// Caché local de los repuestos de las máquinas (qué artículos del almacén
/// lleva cada una, cuántos, y su stock en la última sincronización), para
/// consultarlos en la ficha de la máquina sin conexión.
class RepuestosCache {
  static const _clave = 'repuestos_cache';

  static Future<List<Map<String, dynamic>>> deMaquina(int maquinaId) async {
    final prefs = await SharedPreferences.getInstance();
    try {
      final lista = (json.decode(prefs.getString(_clave) ?? '[]') as List)
          .map((e) => Map<String, dynamic>.from(e))
          .where((r) => r['maquina_id'] == maquinaId)
          .toList();
      lista.sort((a, b) => '${a['nombre']}'.toLowerCase().compareTo('${b['nombre']}'.toLowerCase()));
      return lista;
    } catch (_) {
      return [];
    }
  }

  static Future<void> sincronizar(String ip) async {
    try {
      final res = await httpGetAuth(Uri.parse("$esquemaPC://$ip/api/repuestos")).timeout(const Duration(seconds: 5));
      if (res.statusCode != 200) return;
      final datos = json.decode(res.body);
      if (datos is Map && datos['status'] == 'ok') {
        final prefs = await SharedPreferences.getInstance();
        await prefs.setString(_clave, json.encode(datos['repuestos'] ?? []));
      }
    } catch (_) {}
  }
}

/// Caché local del catálogo de especialidades (igual que MaquinasCache), para
/// poder elegir especialidad al crear un trabajo aunque no haya conexión.
class EspecialidadesCache {
  static const _clave = 'especialidades_cache';

  static Future<List<Map<String, dynamic>>> obtener() async {
    final prefs = await SharedPreferences.getInstance();
    final datos = prefs.getString(_clave);
    if (datos == null) return [];
    try {
      return List<Map<String, dynamic>>.from(
          (json.decode(datos) as List).map((e) => Map<String, dynamic>.from(e)));
    } catch (_) {
      return [];
    }
  }

  static Future<void> sincronizar(String ip) async {
    try {
      final res = await httpGetAuth(Uri.parse("$esquemaPC://$ip/api/especialidades")).timeout(const Duration(seconds: 5));
      if (res.statusCode == 200) {
        final prefs = await SharedPreferences.getInstance();
        await prefs.setString(_clave, res.body);
      }
    } catch (_) {}
  }
}

/// Caché local de las contratas externas (igual que EspecialidadesCache), para poder marcar quién hizo un
/// trabajo aunque no haya conexión. Solo id, uuid, nombre, especialidad y si tienen documentos caducados.
class ContratasCache {
  static const _clave = 'contratas_cache';

  static Future<List<Map<String, dynamic>>> obtener() async {
    final prefs = await SharedPreferences.getInstance();
    final datos = prefs.getString(_clave);
    if (datos == null) return [];
    try {
      return List<Map<String, dynamic>>.from(
          (json.decode(datos) as List).map((e) => Map<String, dynamic>.from(e)));
    } catch (_) {
      return [];
    }
  }

  static Future<void> sincronizar(String ip) async {
    try {
      final res = await httpGetAuth(Uri.parse("$esquemaPC://$ip/api/contratas")).timeout(const Duration(seconds: 5));
      if (res.statusCode == 200 && json.decode(res.body) is List) {
        final prefs = await SharedPreferences.getInstance();
        await prefs.setString(_clave, res.body);
      }
    } catch (_) {}
  }
}

/// Pone (o quita) la contrata de [r] en el JSON de un Registro guardado (`Registro.toJson`).
void _ponerContrataEnJson(Map<String, dynamic> json, Registro r) {
  for (final k in const ['contrataId', 'contrataNombre', 'contrataUuid']) { json.remove(k); }
  if (r.contrataId != null) json['contrataId'] = r.contrataId;
  if (r.contrataNombre != null) json['contrataNombre'] = r.contrataNombre;
  if (r.contrataUuid != null) json['contrataUuid'] = r.contrataUuid;
}

/// «Contrata: X» de un trabajo hecho por una contrata externa, o null si no la tiene (también cuando la contrata
/// se borró del PC: el trabajo conserva su nombre).
String? textoContrata(Registro r) {
  final nombre = (r.contrataNombre ?? '').trim();
  return nombre.isEmpty ? null : t("contrata_ver").replaceAll('{nombre}', nombre);
}

/// Convierte un valor JSON (lista o null) en lista de textos no vacíos.
List<String> listaTextos(dynamic v) =>
    v is List ? v.where((e) => e != null && e.toString().isNotEmpty).map((e) => e.toString()).toList() : <String>[];

class Registro {
  int? id;
  String titulo, detalles, tags;
  String? imagePath;
  String? serverImageName;
  String? imagePathDespues;
  String? serverImageNameDespues;
  String? fecha; // Nuevo campo fecha
  int? maquinaId;
  String? maquinaNombre;
  /// Código fijo en español ("Baja", "Media", "Alta", "Crítica").
  String prioridad;
  List<Map<String, dynamic>> materiales; // [{material_id, nombre, cantidad}]
  /// Solo se usa al crear/editar un trabajo pendiente (no aplica al historial).
  int? especialidadId;
  /// Colección de fotos extra del trabajo (además de la de antes y la de
  /// después): [fotosExtra] son rutas locales de fotos hechas en el móvil
  /// pendientes de subir, y [serverFotosExtra] los nombres de las que ya están
  /// en el PC (marca [FOTOS: ...] de la descripción).
  List<String> fotosExtra;
  List<String> serverFotosExtra;
  /// Lista de comprobación: la rellenada al completar un pendiente (se envía
  /// con él) o la que trae del PC un trabajo del historial.
  /// {"plantilla": nombre, "items": [...]}
  Map<String, dynamic>? checklist;
  /// Tiempo trabajado (minutos) y cuántas personas; se apunta después.
  int? minutosTrabajo;
  int personas;
  /// Identificador de la operación al enviarlo al PC (ver [nuevaOperacion]); solo en la cola de envío.
  String? op;
  /// Sede: la elegida al crearlo (se envía si no tiene máquina) o la que trae del PC.
  int? sedeId;
  /// uuid del trabajo y de su máquina: el id es de cada base (PC o nube) y el uuid es el mismo
  /// en todas. Se guardan al crear el cambio y se mandan con él (ver camposUuid).
  String? uuid, maquinaUuid;
  /// Contrata externa que hizo el trabajo: su id y uuid (las de la lista guardada en el móvil) y el nombre que
  /// tiene copiado el trabajo (una contrata borrada del PC no tiene id pero sí nombre). Importe, factura y
  /// adjuntos de la contrata no existen en el móvil.
  int? contrataId;
  String? contrataNombre, contrataUuid;
  /// Firma del cliente (si la sede la pide): PNG local aún sin enviar, nombre del PNG ya en el
  /// servidor, nombre de quien firma y, si no firmó nadie, el motivo.
  String? firmaPath, serverFirma, firmaNombre, firmaMotivo;

  Registro({
    this.id,
    required this.titulo,
    required this.detalles,
    required this.tags,
    this.imagePath,
    this.serverImageName,
    this.imagePathDespues,
    this.serverImageNameDespues,
    this.fecha,
    this.maquinaId,
    this.maquinaNombre,
    this.prioridad = 'Media',
    List<Map<String, dynamic>>? materiales,
    this.especialidadId,
    List<String>? fotosExtra,
    List<String>? serverFotosExtra,
    this.checklist,
    this.minutosTrabajo,
    this.personas = 1,
    this.op,
    this.sedeId,
    this.uuid,
    this.maquinaUuid,
    this.contrataId,
    this.contrataNombre,
    this.contrataUuid,
    this.firmaPath,
    this.serverFirma,
    this.firmaNombre,
    this.firmaMotivo,
  }) : materiales = materiales ?? [],
       fotosExtra = fotosExtra ?? [],
       serverFotosExtra = serverFotosExtra ?? [];

  Map<String, dynamic> toJson() => {
    'id': id,
    'titulo': titulo,
    'detalles': detalles,
    'tags': tags,
    'imagePath': imagePath,
    'serverImageName': serverImageName,
    'imagePathDespues': imagePathDespues,
    'serverImageNameDespues': serverImageNameDespues,
    'fecha': fecha,
    'maquinaId': maquinaId,
    'maquinaNombre': maquinaNombre,
    'prioridad': prioridad,
    'materiales': materiales,
    'especialidadId': especialidadId,
    'fotosExtra': fotosExtra,
    'serverFotosExtra': serverFotosExtra,
    'checklist': checklist,
    'minutosTrabajo': minutosTrabajo,
    'personas': personas,
    if (op != null) 'op': op,
    'sedeId': sedeId,
    if (uuid != null) 'uuid': uuid,
    if (maquinaUuid != null) 'maquinaUuid': maquinaUuid,
    if (contrataId != null) 'contrataId': contrataId,
    if (contrataNombre != null) 'contrataNombre': contrataNombre,
    if (contrataUuid != null) 'contrataUuid': contrataUuid,
    if (firmaPath != null) 'firmaPath': firmaPath,
    if (serverFirma != null) 'serverFirma': serverFirma,
    if (firmaNombre != null) 'firmaNombre': firmaNombre,
    if (firmaMotivo != null) 'firmaMotivo': firmaMotivo,
  };

  factory Registro.fromJson(Map<String, dynamic> json) => Registro(
    id: json['id'],
    titulo: json['titulo'],
    detalles: json['detalles'],
    tags: json['tags'],
    imagePath: json['imagePath'],
    serverImageName: json['serverImageName'],
    imagePathDespues: json['imagePathDespues'],
    serverImageNameDespues: json['serverImageNameDespues'],
    fecha: json['fecha'],
    maquinaId: json['maquinaId'],
    maquinaNombre: json['maquinaNombre'],
    prioridad: (json['prioridad'] as String?) ?? 'Media',
    materiales: json['materiales'] != null
        ? List<Map<String, dynamic>>.from(
            (json['materiales'] as List).map((e) => Map<String, dynamic>.from(e)))
        : [],
    especialidadId: json['especialidadId'],
    fotosExtra: listaTextos(json['fotosExtra']),
    serverFotosExtra: listaTextos(json['serverFotosExtra']),
    checklist: json['checklist'] is Map ? Map<String, dynamic>.from(json['checklist']) : null,
    minutosTrabajo: json['minutosTrabajo'],
    personas: json['personas'] ?? 1,
    op: json['op'] as String?,
    sedeId: json['sedeId'],
    uuid: json['uuid'] as String?,
    maquinaUuid: json['maquinaUuid'] as String?,
    contrataId: json['contrataId'] as int?,
    contrataNombre: json['contrataNombre'] as String?,
    contrataUuid: json['contrataUuid'] as String?,
    firmaPath: json['firmaPath'] as String?,
    serverFirma: json['serverFirma'] as String?,
    firmaNombre: json['firmaNombre'] as String?,
    firmaMotivo: json['firmaMotivo'] as String?,
  );
}

class PendientePC {
  int id;
  String titulo, detalles;
  /// Técnico al que el PC ha asignado este trabajo (null = sin asignar).
  int? asignadoA;
  String? asignado;
  /// Código fijo en español ("Baja", "Media", "Alta", "Crítica"), igual que
  /// en el PC. Se traduce solo al mostrarlo, ver traducirPrioridad().
  String prioridad;
  int? especialidadId;
  String? especialidad;
  /// Plantilla de lista de comprobación asignada en el PC (null = sin lista).
  int? checklistId;
  /// Sede del trabajo (null = desconocida: se ve siempre).
  int? sedeId;
  /// uuid del pendiente (el mismo en el PC y en la nube; null sin MantPro Cloud)
  String? uuid;
  /// Máquina del trabajo (null = sin máquina).
  int? maquinaId;
  /// Datos de un trabajo dejado a medias («Dejar en borrador»), null si no es un borrador:
  /// {"materiales": [{material_id, nombre, cantidad}], "minutos_trabajo": int?, "personas": int, "tags": String}.
  /// Los materiales no se descuentan hasta completarlo.
  Map<String, dynamic>? borrador;
  PendientePC({required this.id, required this.titulo, required this.detalles, this.asignadoA, this.asignado, this.prioridad = 'Media', this.especialidadId, this.especialidad, this.checklistId, this.sedeId, this.uuid, this.maquinaId, this.borrador});
  /// true si es un borrador (trabajo empezado y dejado a medias).
  bool get esBorrador => borrador != null;
  factory PendientePC.fromJson(Map<String, dynamic> json) => PendientePC(
        id: json['id'],
        titulo: json['titulo'],
        detalles: json['detalles'],
        asignadoA: json['asignado_a'],
        asignado: (json['asignado'] as String?)?.isEmpty == true ? null : json['asignado'],
        prioridad: (json['prioridad'] as String?) ?? 'Media',
        especialidadId: json['especialidad_id'],
        especialidad: json['especialidad'],
        checklistId: json['checklist_id'],
        sedeId: json['sede_id'],
        uuid: json['uuid'] as String?,
        maquinaId: json['maquina_id'] as int?,
        borrador: json['borrador'] is Map ? Map<String, dynamic>.from(json['borrador'] as Map) : null,
      );
  Map<String, dynamic> toJson() => {
        'id': id, 'titulo': titulo, 'detalles': detalles, if (uuid != null) 'uuid': uuid,
        'maquina_id': maquinaId, 'borrador': borrador,
        'asignado_a': asignadoA, 'asignado': asignado, 'prioridad': prioridad,
        'especialidad_id': especialidadId, 'especialidad': especialidad,
        'checklist_id': checklistId, 'sede_id': sedeId,
      };
  /// true si el trabajo es del usuario que tiene la sesión abierta.
  bool get esMio => asignadoA != null && asignadoA == AuthService.usuarioId;
}

class AvisoPC {
  int id;
  String titulo, frecuencia, rango, estado, color;
  String? rawInicio, rawFin;
  // Datos "crudos" del ciclo (fecha de inicio original, duración de la ventana
  // y última fecha completada) que permiten recalcular el estado del aviso con
  // la fecha del propio móvil, sin depender de que el PC esté sincronizado.
  String? fechaInicioRaw, ultimaCompletada;
  int duracionDias;
  /// Plantilla de lista de comprobación asignada en el PC (null = sin lista).
  int? checklistId;
  /// Preventivo por contador (horas, ciclos, km): contador_id, contador,
  /// unidad, maquina_id, maquina, cada, antelacion, solo_contador, actual,
  /// fecha_actual, proximo, estimada. null = solo por fecha.
  Map<String, dynamic>? contador;
  /// Sede del aviso (null = desconocida: se ve siempre).
  int? sedeId;
  /// uuid del aviso (el mismo en el PC y en la nube; null sin MantPro Cloud)
  String? uuid;
  /// Máquina del aviso (null/"" = sin máquina, o PC antiguo que no la manda):
  /// id y ruta «Padre > Hija».
  int? maquinaId;
  String? maquina;
  /// Contrata habitual («A cargo de»; null/"" = sin ella, o PC antiguo que no la manda).
  int? contrataId;
  String? contrataNombre, contrataUuid;
  AvisoPC({this.contrataId, this.contrataNombre, this.contrataUuid, this.maquinaId, this.maquina, this.uuid, required this.id, required this.titulo, required this.frecuencia, required this.rango, required this.estado, required this.color, this.rawInicio, this.rawFin, this.fechaInicioRaw, this.ultimaCompletada, this.duracionDias = 0, this.checklistId, this.contador, this.sedeId});
  factory AvisoPC.fromJson(Map<String, dynamic> json) => AvisoPC(id: json['id'], titulo: json['titulo'], frecuencia: json['frecuencia'], rango: json['rango'], estado: json['estado'], color: json['color'], rawInicio: json['raw_inicio'], rawFin: json['raw_fin'], fechaInicioRaw: json['fecha_inicio_raw'], ultimaCompletada: json['ultima_completada'], duracionDias: json['duracion_dias'] ?? 0, checklistId: json['checklist_id'],
      contador: json['contador'] is Map ? Map<String, dynamic>.from(json['contador']) : null, sedeId: json['sede_id'], uuid: json['uuid'] as String?,
      maquinaId: json['maquina_id'] is int ? json['maquina_id'] as int : null,
      maquina: json['maquina'] is String ? json['maquina'] as String : null,
      contrataId: json['contrata_id'] is int ? json['contrata_id'] as int : null,
      contrataNombre: json['contrata_nombre'] is String ? json['contrata_nombre'] as String : null,
      contrataUuid: json['contrata_id_uuid'] is String ? json['contrata_id_uuid'] as String : null);
}

/// Estado y color con que se enseña un aviso: los de su ciclo, o, si está en la
/// cola sin subir (completado o por restaurar), «listo» / «pendiente» (subir).
/// Lo usan la pestaña de avisos y la ficha de la máquina.
({String estado, String color}) estadoAvisoConCola(AvisoPC a, {required bool completado, required bool restaurar}) {
  if (completado) return (estado: t("estado_listo_subir"), color: "green");
  if (restaurar) return (estado: t("estado_pendiente_subir"), color: "red");
  return (estado: traducirEstadoAviso(a.estado), color: a.color);
}

/// Ruta de la máquina de un aviso («Padre > Hija»), o null si no tiene.
String? rutaMaquinaAviso(AvisoPC a) => (a.maquina ?? '').trim().isEmpty ? null : a.maquina!.trim();

/// Subtítulo del aviso con, debajo, la línea de su máquina (mismo estilo que la
/// de los pendientes); sin máquina, el subtítulo tal cual.
Widget conMaquinaAviso(AvisoPC a, Widget subtitulo) {
  final ruta = rutaMaquinaAviso(a);
  if (ruta == null) return subtitulo;
  return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
    subtitulo,
    Padding(padding: const EdgeInsets.only(top: 2), child: Row(children: [
      Icon(Icons.precision_manufacturing, size: 14, color: Colors.blueGrey, semanticLabel: t('lbl_maquina')),
      const SizedBox(width: 4),
      Flexible(child: Text(ruta, style: const TextStyle(fontSize: 12, color: Colors.blueGrey))),
    ])),
  ]);
}

/// «A cargo de: X» (la contrata habitual del aviso), o null si no tiene.
String? textoContrataAviso(AvisoPC a) {
  final nombre = (a.contrataNombre ?? '').trim();
  return nombre.isEmpty ? null : t("aviso_a_cargo_de").replaceAll('{x}', nombre);
}

/// [subtitulo] con, debajo, la línea «A cargo de: X»; sin contrata habitual, tal cual.
Widget conContrataAviso(AvisoPC a, Widget subtitulo) {
  final texto = textoContrataAviso(a);
  if (texto == null) return subtitulo;
  return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
    subtitulo,
    Padding(padding: const EdgeInsets.only(top: 2), child: Row(children: [
      const Icon(Icons.handyman, size: 14, color: Colors.blueGrey),
      const SizedBox(width: 4),
      Flexible(child: Text(texto, style: const TextStyle(fontSize: 12, color: Colors.blueGrey))),
    ])),
  ]);
}

/// Avisos de una máquina: los de su contador y los asociados a ella directamente,
/// sin repetir ninguno (un aviso por contador de la máquina cuenta una sola vez).
bool avisoEsDeMaquina(AvisoPC a, int maquinaId) =>
    a.maquinaId == maquinaId || a.contador?['maquina_id'] == maquinaId;

/// Prioridad para ordenar avisos con los más urgentes primero:
/// 0 = atrasado (rojo), 1 = pendiente (naranja), 2 = futuro (azul), 3 = ya realizado (verde).
int _prioridadAviso(AvisoPC a) {
  switch (a.estado) {
    case "ATRASADO": return 0;
    case "PENDIENTE": return 1;
    case "FUTURO": return 2;
    default: return 3;
  }
}

List<AvisoPC> ordenarAvisosPendientesPrimero(List<AvisoPC> avisos) {
  final lista = List<AvisoPC>.from(avisos);
  lista.sort((a, b) {
    final p = _prioridadAviso(a).compareTo(_prioridadAviso(b));
    if (p != 0) return p;
    return (a.rawInicio ?? '').compareTo(b.rawInicio ?? '');
  });
  return lista;
}

DateTime _parseFechaYMD(String s) {
  final p = s.split('-');
  return DateTime(int.parse(p[0]), int.parse(p[1]), int.parse(p[2]));
}

String _fmtFechaYMD(DateTime d) =>
    "${d.year.toString().padLeft(4, '0')}-${d.month.toString().padLeft(2, '0')}-${d.day.toString().padLeft(2, '0')}";

/// Suma meses a una fecha igual que lo hace el PC (nucleo/frecuencias.py): si el
/// día no existe en el mes de destino (p.ej. 31 de un mes que solo tiene 30, o
/// 29 de febrero), cae en el último día de ese mes, para que el cálculo dé
/// siempre el mismo resultado en el móvil y en el PC.
DateTime _sumarMeses(DateTime d, int meses) {
  final totalMes = d.month - 1 + meses;
  final anio = d.year + totalMes ~/ 12;
  final mes = totalMes % 12 + 1;
  final ultimoDiaMes = DateTime(anio, mes + 1, 0).day;
  final dia = d.day <= ultimoDiaMes ? d.day : ultimoDiaMes;
  return DateTime(anio, mes, dia);
}

/// Recalcula estado/color/rango de un aviso recurrente con la fecha actual
/// del propio teléfono, a partir de sus datos crudos (fecha de inicio,
/// frecuencia, duración y última completada). Así el aviso sigue apareciendo
/// correcto y sigue disparando notificaciones aunque el móvil lleve meses sin
/// sincronizar con el PC. Misma lógica (y mismo arreglo de "Diario") que en
/// el PC.
///
/// Si es por contador, el estado sale además de la lectura más reciente que
/// conozca el móvil ([locales]: las apuntadas sin enviar, ver
/// lecturasLocales): toca lo que antes llegue, o solo el contador.
void recalcularAviso(AvisoPC a, DateTime hoy, [Map<int, Map<String, dynamic>> locales = const {}]) {
  if (a.fechaInicioRaw == null || a.fechaInicioRaw!.isEmpty) return;
  DateTime fechaInicio;
  try { fechaInicio = _parseFechaYMD(a.fechaInicioRaw!); } catch (_) { return; }
  final hoyDia = DateTime(hoy.year, hoy.month, hoy.day);

  // Un aviso "Diario" no necesita ventana: un margen de varios días daría un
  // "rango" confuso para un recordatorio de todos los días.
  final durVentana = a.frecuencia == "Diario" ? 0 : a.duracionDias;

  DateTime avanzar(DateTime d) {
    switch (a.frecuencia) {
      case "Diario": return d.add(const Duration(days: 1));
      case "Semanal": return d.add(const Duration(days: 7));
      case "Mensual": return _sumarMeses(d, 1);
      case "Trimestral": return _sumarMeses(d, 3);
      case "Semestral": return _sumarMeses(d, 6);
      case "Anual": return _sumarMeses(d, 12);
      // Varios años (inspecciones reglamentarias). El servidor ya manda la próxima
      // fecha calculada para que las versiones antiguas de la app, que no las
      // conocen, también acierten.
      case "Cada 2 años": return _sumarMeses(d, 24);
      case "Cada 3 años": return _sumarMeses(d, 36);
      case "Cada 4 años": return _sumarMeses(d, 48);
      case "Cada 5 años": return _sumarMeses(d, 60);
      case "Cada 10 años": return _sumarMeses(d, 120);
      default: return d;
    }
  }

  // La fecha en que toca la próxima vez se cuenta desde la ÚLTIMA VEZ QUE SE
  // HIZO DE VERDAD (ultimaCompletada), no desde el calendario fijo original.
  // Así, si te retrasas, el aviso se queda en "Pendiente" (no salta al ciclo
  // siguiente sin más) hasta que lo completas, y el siguiente se cuenta a
  // partir de ese día real. Misma lógica que en el PC.
  final ult = a.ultimaCompletada;
  DateTime ocurrencia;
  if (ult != null && ult.isNotEmpty) {
    try { ocurrencia = avanzar(_parseFechaYMD(ult)); } catch (_) { ocurrencia = fechaInicio; }
  } else {
    ocurrencia = fechaInicio;
  }
  final finOcurrencia = ocurrencia.add(Duration(days: durVentana));

  // Completado "para hoy" solo si se hizo justo hoy: ahora esa fecha decide
  // cuándo toca el siguiente, no si el ciclo actual ya está hecho.
  final completado = ult == _fmtFechaYMD(hoyDia);
  final activo = !hoyDia.isBefore(ocurrencia);
  // Distinguimos "toca ahora" (dentro del margen configurado) de "se ha
  // pasado ese margen sin hacerlo" (atrasado).
  final atrasado = hoyDia.isAfter(finOcurrencia);

  String estado = "FUTURO"; String color = "blue";
  if (completado) { estado = "OK"; color = "green"; }
  else if (atrasado) { estado = "ATRASADO"; color = "red"; }
  else if (activo) { estado = "PENDIENTE"; color = "orange"; }

  a.rawInicio = _fmtFechaYMD(ocurrencia);
  a.rawFin = _fmtFechaYMD(finOcurrencia);
  a.rango = "${a.rawInicio} - ${a.rawFin}";

  final c = a.contador;
  if (c != null) {
    final actual = (lecturaActual(c, locales)?['valor'] as num?)?.toDouble();
    final porContador = estadoPorContador(c, actual);
    final solo = c['solo_contador'] == true;
    if (!completado) {
      estado = solo ? porContador : peorEstado(estado, porContador);
      color = {'ATRASADO': 'red', 'PENDIENTE': 'orange'}[estado] ?? 'blue';
    }
    final texto = textoProximoContador(c, actual);
    a.rango = solo ? texto : "$texto · ${a.rango}";
    // Para ordenar los solo por contador: los que tocan, delante; los
    // futuros, por la fecha estimada de llegada (si la hay)
    if (solo) a.rawInicio = estado == 'FUTURO' ? (c['estimada'] as String? ?? '9999-12-31') : _fmtFechaYMD(hoyDia);
  }
  a.estado = estado;
  a.color = color;
}

// ==========================================
// 2. PANTALLA PRINCIPAL
// ==========================================
class MainScreen extends StatefulWidget {
  const MainScreen({super.key});
  @override
  State<MainScreen> createState() => _MainScreenState();
}

class _MainScreenState extends State<MainScreen> with WidgetsBindingObserver {
  int _indiceActual = 0;
  /// Si la última comprobación periódica encontró el PC accesible. Se usa
  /// para detectar el momento exacto en que se RECUPERA la conexión (pasa de
  /// false a true) y disparar una sincronización + refresco general.
  bool _conectadoPC = false;
  Timer? _timerConexion;
  void _irAPestana(int index) => setState(() => _indiceActual = index);

  /// La ficha de una máquina pidió completar un aviso: se cierran las pantallas
  /// apiladas y se pasa a la pestaña Avisos (TabAvisos lo atiende al montarse).
  void _alPedirAbrirAviso() {
    if (abrirAvisoNotifier.value == null || !mounted) return;
    if (AuthService.esOperario) { abrirAvisoNotifier.value = null; return; }
    Navigator.of(context).popUntil((r) => r.isFirst);
    _irAPestana(3);
  }

  /// Escanea la etiqueta QR de una máquina (generada en el PC, pestaña
  /// Máquinas > Etiquetas QR) y abre su ficha. Funciona sin conexión: la
  /// lista de máquinas está guardada en el móvil.
  Future<void> _escanearMaquina() async {
    final leido = await Navigator.push<String>(context, MaterialPageRoute(builder: (_) => const QRScanScreen(aceptaNfc: true)));
    if (leido == null || !mounted) return;
    await _abrirMaquinaLeida(leido);
  }

  /// Abre la ficha de la máquina de un texto leído (QR o etiqueta NFC).
  Future<void> _abrirMaquinaLeida(String leido) async {
    if (!esQrDeMaquina(leido)) {
      ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(tt('msg_qr_no_maquina', 'Este QR no es de una máquina de MantPro'))));
      return;
    }
    final lista = await MaquinasCache.obtener();
    final deNube = await MaquinasCache.deNube();
    if (!mounted) return;
    final id = idMaquinaDeQr(leido, lista, listaDeNube: deNube);
    if (id == null && deNube && esQrAntiguo(leido)) {
      ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(tt('msg_qr_maquina_antiguo',
          'Esta etiqueta es antigua y no sirve con MantPro Cloud. Vuelve a imprimirla desde el PC: Máquinas > Etiquetas QR.'))));
      return;
    }
    if (id == null) {
      ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(tt('msg_maquina_no_encontrada', 'No se encuentra esa máquina en el móvil. Sincroniza con el PC y vuelve a probar.'))));
      return;
    }
    Navigator.push(context, MaterialPageRoute(builder: (_) => PantallaMaquina(maquinaId: id)));
  }

  /// Etiqueta NFC leída con la app abierta (o que la abrió): abre la ficha de la máquina.
  void _alLeerEtiquetaNfc() {
    final texto = Nfc.etiquetaPendiente.value;
    if (texto == null || !mounted) return;
    Nfc.etiquetaPendiente.value = null;
    if (AuthService.esOperario) {
      ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(tt('msg_maquina_sin_permiso', 'Tu usuario no puede abrir fichas de máquina'))));
    } else if (!esQrDeMaquina(texto)) {
      ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(tt('msg_nfc_no_maquina', 'Esta etiqueta NFC no es de una máquina de MantPro'))));
    } else {
      _abrirMaquinaLeida(texto);
    }
  }
  late final List<Widget> _pantallas;

  @override
  void initState() {
    super.initState();
    _pantallas = [
      TabDashboard(onNavigate: _irAPestana),
      const TabMisRegistros(),
      const TabPendientesPC(),
      const TabAvisos(),
      const TabHistorial(),
    ];
    // Comprobamos si hay una versión nueva en GitHub (como mucho una vez al día, sin molestar).
    WidgetsBinding.instance.addPostFrameCallback((_) => comprobarActualizacionGitHub(context));
    // Y traemos de una vez los datos de TODAS las pestañas, sin esperar a que
    // el usuario entre en cada una.
    _sincronizarAlArrancar();
    // Comprobamos cada poco tiempo si hay conexión con el PC. En cuanto se
    // detecta que se acaba de recuperar (antes no la había), sincronizamos
    // todo y avisamos a todas las pestañas a la vez con datosSincronizadosNotifier,
    // sin esperar a que el usuario entre manualmente en cada una.
    _programarComprobacion(enPantalla: true);
    WidgetsBinding.instance.addObserver(this);
    Nfc.etiquetaPendiente.addListener(_alLeerEtiquetaNfc);
    abrirAvisoNotifier.addListener(_alPedirAbrirAviso);
    WidgetsBinding.instance.addPostFrameCallback((_) => _alLeerEtiquetaNfc());
    // Cambios sin enviar hechos con otros datos (al entrar o al abrir la app): se pregunta.
    WidgetsBinding.instance.addPostFrameCallback((_) {
      _datosDistintosAplazado = null;
      _alDatosDistintos();
    });
    // En segundo plano la app sigue sincronizando (y el PC la ve "En línea")
    // gracias al servicio en primer plano, con su notificación permanente.
    ServicioConexion.iniciar(conectado: _conectadoPC);
    _notificadoConectado = _conectadoPC;
    ServicioConexion.escucharCerrar(avisarDesconexionPC);
  }

  /// Cada 5 s con la app en pantalla y cada 30 s en segundo plano (para
  /// gastar menos batería; el PC adapta su margen al ritmo de cada móvil).
  void _programarComprobacion({required bool enPantalla}) {
    _timerConexion?.cancel();
    _timerConexion = Timer.periodic(Duration(seconds: enPantalla ? 5 : 30), (_) => _comprobarConexionYSincronizar());
  }

  /// En segundo plano sigue sincronizando, más espaciado; solo al cerrarse
  /// del todo deja de hacerlo y se lo avisa al PC ("Sesiones de dispositivos").
  @override
  void didChangeAppLifecycleState(AppLifecycleState estado) {
    if (estado == AppLifecycleState.paused) {
      _programarComprobacion(enPantalla: false);
    } else if (estado == AppLifecycleState.resumed) {
      _programarComprobacion(enPantalla: true);
      _comprobarConexionYSincronizar();
    } else if (estado == AppLifecycleState.detached) {
      _timerConexion?.cancel();
      avisarDesconexionPC();
      ServicioConexion.detener();
    }
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    Nfc.etiquetaPendiente.removeListener(_alLeerEtiquetaNfc);
    abrirAvisoNotifier.removeListener(_alPedirAbrirAviso);
    _timerConexion?.cancel();
    // Al cerrar sesión desaparece esta pantalla: sin sesión no hay nada que
    // mantener vivo en segundo plano.
    ServicioConexion.dejarDeEscuchar();
    ServicioConexion.detener();
    super.dispose();
  }

  /// Sincronización completa en segundo plano nada más abrir la app.
  /// Si no hay cobertura falla en silencio: se sigue trabajando con la caché.
  Future<void> _sincronizarAlArrancar() async {
    final prefs = await SharedPreferences.getInstance();
    final ip = prefs.getString('pc_ip_url');
    if (ip == null || !AuthService.autenticado) return;

    try {
      await SincronizadorGlobal.sincronizarTodo(ip);
      _conectadoPC = true;
      conexionNotifier.value = true;
    } catch (_) {
      // Sin conexión con el PC: no molestamos, las pestañas usan su caché.
    }
    // Avisamos a las pestañas de que la caché ya está fresca.
    datosSincronizadosNotifier.value++;
    // Anuncios de MantPro Cloud aún no entendidos (de lo guardado: también sin conexión)
    if (mounted) unawaited(Anuncios.mostrarPendientes(context, AuthService.login));
  }

  /// Ruta (PC o nube) en la última comprobación: si cambia, se actualiza el texto de la notificación.
  bool _ultimaEnNube = false;
  /// Estado que muestra ahora la notificación (se inicia con _conectadoPC al arrancar el servicio).
  bool? _notificadoConectado;

  bool _comprobando = false;     // una comprobación lenta no se solapa con la siguiente
  bool _recuperando = false;     // una sincronización de recuperación no se apila sobre otra

  Future<void> _comprobarConexionYSincronizar() async {
    if (_comprobando) return;
    _comprobando = true;
    try {
      await _comprobarConexionEnSerie();
    } finally {
      _comprobando = false;
    }
  }

  /// Al recuperar la conexión: sincroniza lo pendiente y refresca las pestañas, sin esperar la comprobación y
  /// sin lanzar otra mientras la anterior siga. Si hubo una sincronización completa hace menos de 2 min por la
  /// misma ruta (volvemos de un salto a la nube), no se repite la descarga entera: solo se vacían las colas.
  Future<void> _recuperarConexion(String ip) async {
    if (_recuperando) return;
    _recuperando = true;
    try {
      try {
        await SincronizadorGlobal.sincronizarTodo(ip, soloEnviar: SincronizadorGlobal.completaReciente());
      } catch (_) {}
      datosSincronizadosNotifier.value++;
      if (mounted) unawaited(Anuncios.mostrarPendientes(context, AuthService.login));
    } finally {
      _recuperando = false;
    }
  }

  Future<void> _comprobarConexionEnSerie() async {
    await RutasServidor.tictac();         // con la nube activa, vuelve a probar el PC cada minuto
    final prefs = await SharedPreferences.getInstance();
    final ip = prefs.getString('pc_ip_url');
    if (ip == null || !AuthService.autenticado) return;
    bool ok = false;
    try {
      // /api/ping no comprueba la sesión: se sigue con /api/dashboard. 10 s: un PC ocupado no es un PC caído.
      final res = await httpGetAuth(Uri.parse("$esquemaPC://$ip/api/dashboard")).timeout(const Duration(seconds: 10));
      ok = res.statusCode == 200;
    } catch (_) { ok = false; }
    // Un PC que acaba de contestar a otra petición está ocupado, no caído: ni se avisa de «sin conexión» ni se
    // cambia de ruta (alFallar tampoco lo haría).
    if (!ok && !RutasServidor.enNube.value && RutasServidor.pcVivo()) ok = true;
    if (!ok) unawaited(RutasServidor.alFallar());      // las siguientes comprobaciones usan la otra ruta
    final eraConectado = _conectadoPC;
    if (ok && !eraConectado) {
      _conectadoPC = true;       // antes de sincronizar: la siguiente comprobación no la lanza otra vez
      unawaited(_recuperarConexion(ip));
    }
    // Se compara con lo que muestra la notificación, no con _conectadoPC: la sincronización del arranque pone
    // _conectadoPC a true sin tocarla y se quedaba en «Sin conexión con el PC» con la conexión ya hecha.
    if (ok != _notificadoConectado || RutasServidor.enNube.value != _ultimaEnNube) {
      _notificadoConectado = ok;
      ServicioConexion.actualizar(ok);
    }
    _ultimaEnNube = RutasServidor.enNube.value;
    _conectadoPC = ok;
    conexionNotifier.value = ok;
  }

  Future<void> _cerrarSesion() async {
    final confirmar = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: Text(tt('btn_cerrar_sesion', 'Cerrar sesión')),
        content: Text(tt('msg_cerrar_sesion',
            'Los registros que aún no se hayan enviado al PC se conservan en el móvil.')),
        actions: [
          TextButton(onPressed: () => Navigator.pop(ctx, false), child: Text(t('btn_no'))),
          TextButton(onPressed: () => Navigator.pop(ctx, true), child: Text(t('btn_si'))),
        ],
      ),
    );
    if (confirmar != true) return;
    final prefs = await SharedPreferences.getInstance();
    await AuthService.cerrarSesion(ip: prefs.getString('pc_ip_url'));
  }

  void _toggleTheme() async {
    final prefs = await SharedPreferences.getInstance();
    bool nuevoModo = themeNotifier.value != ThemeMode.dark;
    themeNotifier.value = nuevoModo ? ThemeMode.dark : ThemeMode.light;
    await prefs.setBool('is_dark_mode', nuevoModo);
  }

  void _mostrarSelectorIdioma() {
    showDialog(
      context: context,
      builder: (ctx) => SimpleDialog(
        title: Text(t('dlg_idioma_titulo')),
        children: idiomasDisponibles.map((idioma) {
          return SimpleDialogOption(
            onPressed: () {
              cambiarIdioma(idioma['codigo']!);
              Navigator.pop(ctx);
            },
            child: Text(idioma['nombre']!),
          );
        }).toList(),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    bool isDark = Theme.of(context).brightness == Brightness.dark;
    // Un operario solo tiene la pestaña de pendientes (avisar y ver los suyos): sin barra de pestañas ni QR
    final operario = AuthService.esOperario;
    if (operario) _indiceActual = 2;
    return ValueListenableBuilder<String>(
      valueListenable: idiomaNotifier,
      builder: (context, idiomaActual, _) {
        String titulo = [
          t("titulo_dashboard"),
          t("titulo_local"),
          t("titulo_pendientes"),
          t("titulo_avisos"),
          t("titulo_historial"),
        ][_indiceActual];
        return PopScope(
          canPop: _indiceActual == 0 || operario,
          onPopInvoked: (didPop) { if (!didPop) _irAPestana(0); },
          child: Scaffold(
            // Título solo en su línea y los iconos en una fila debajo (no caben al lado en el móvil)
            appBar: AppBar(title: Text(titulo), bottom: PreferredSize(
              preferredSize: const Size.fromHeight(48),
              child: Align(alignment: Alignment.centerRight, child: SingleChildScrollView(
                scrollDirection: Axis.horizontal,
                child: Row(mainAxisSize: MainAxisSize.min, children: [
              const BotonSede(),   // solo con más de una sede
              if (!operario) IconButton(icon: const Icon(Icons.qr_code_scanner), tooltip: tt('tooltip_escanear_maquina', 'Escanear el QR o la etiqueta NFC de una máquina'), onPressed: _escanearMaquina),
              if (!operario) IconButton(icon: const Icon(Icons.menu_book_outlined), tooltip: t('tooltip_documentacion'), onPressed: () => Navigator.push(context, MaterialPageRoute(builder: (_) => const PantallaDocumentacion()))),
              if (AuthService.puedeHacerTrabajos) IconButton(icon: const Icon(Icons.delete_outline), tooltip: t('papelera_titulo'), onPressed: () => Navigator.push(context, MaterialPageRoute(builder: (_) => const PantallaPapelera()))),
              IconButton(icon: const Icon(Icons.language), onPressed: _mostrarSelectorIdioma),
              IconButton(icon: Icon(isDark ? Icons.light_mode : Icons.dark_mode), onPressed: _toggleTheme),
              PopupMenuButton<String>(
                // Verde con conexión (al PC o a la nube), rojo sin ella (también mientras no se ha comprobado).
                icon: ListenableBuilder(
                  listenable: Listenable.merge([conexionNotifier, RutasServidor.enNube, certificadoCambiado]),
                  builder: (_, __) => Icon(Icons.account_circle,
                      color: certificadoCambiado.value != null ? Colors.orange
                          : conexionNotifier.value == true ? Colors.green : Colors.red),
                ),
                tooltip: AuthService.nombre ?? '',
                onSelected: (v) {
                  if (v == 'salir') _cerrarSesion();
                  if (v == 'cert') mostrarAvisoCertificado(context, () => reescanearVinculacion(context));
                },
                itemBuilder: (_) => [
                  PopupMenuItem<String>(
                    enabled: false,
                    child: Text('👤 ${AuthService.nombre ?? ''}',
                        style: const TextStyle(fontWeight: FontWeight.bold)),
                  ),
                  if (certificadoCambiado.value != null && conexionNotifier.value != true)
                    PopupMenuItem<String>(
                      value: 'cert',
                      child: Text('⚠️ ${t('cert_cambiado_titulo')}'),
                    )
                  else
                  PopupMenuItem<String>(
                    enabled: false,
                    child: Text(conexionNotifier.value == true
                        ? (RutasServidor.enNube.value
                            ? tt('lbl_conectado_nube', '🟢 Conectado a la nube')
                            : tt('lbl_conectado_pc', '🟢 Conectado al PC'))
                        : tt('lbl_desconectado_pc', '🔴 Sin conexión con el PC')),
                  ),
                  PopupMenuItem<String>(
                    value: 'salir',
                    child: Text(tt('btn_cerrar_sesion', 'Cerrar sesión')),
                  ),
                ],
              ),
            ]))))),
            body: Column(children: [
              // Progreso de la sincronización con el PC (al abrir la app y al
              // recuperar la conexión): qué se está haciendo y cuánto queda.
              ValueListenableBuilder<ProgresoSincronizacion?>(
                valueListenable: progresoSincronizacion,
                builder: (context, p, _) => p == null
                    ? const SizedBox.shrink()
                    : Material(
                        color: Theme.of(context).colorScheme.surfaceContainerHighest,
                        child: Padding(
                          padding: const EdgeInsets.fromLTRB(12, 6, 12, 6),
                          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                            Row(children: [
                              const Icon(Icons.sync, size: 16),
                              const SizedBox(width: 6),
                              Expanded(child: Text(p.texto, style: const TextStyle(fontSize: 13))),
                              if (p.fraccion != null)
                                Text('${(p.fraccion! * 100).round()} %', style: const TextStyle(fontSize: 13)),
                            ]),
                            const SizedBox(height: 4),
                            LinearProgressIndicator(value: p.fraccion),
                          ]),
                        ),
                      ),
              ),
              Expanded(child: _pantallas[_indiceActual]),
            ]),
            bottomNavigationBar: operario ? null : BottomNavigationBar(
              currentIndex: _indiceActual,
              type: BottomNavigationBarType.fixed,
              onTap: (index) => setState(() => _indiceActual = index),
              items: [
                BottomNavigationBarItem(icon: const Icon(Icons.dashboard), label: t("tab_inicio")),
                BottomNavigationBarItem(icon: const Icon(Icons.edit_note), label: t("tab_local")),
                BottomNavigationBarItem(icon: const Icon(Icons.checklist), label: t("tab_pendientes")),
                BottomNavigationBarItem(icon: const Icon(Icons.warning_amber), label: t("tab_avisos")),
                BottomNavigationBarItem(icon: const Icon(Icons.history), label: t("tab_historial")),
              ],
            ),
          ),
        );
      },
    );
  }
}

// ==========================================
// PESTAÑA 0: DASHBOARD
// ==========================================
class TabDashboard extends StatefulWidget {
  final Function(int) onNavigate;
  const TabDashboard({super.key, required this.onNavigate});
  @override
  State<TabDashboard> createState() => _TabDashboardState();
}

class _TabDashboardState extends State<TabDashboard> {
  Map<String, dynamic> _stats = {"pendientes": 0, "registros_mes": 0, "avisos_total": 0};
  bool _cargando = false;
  String? _urlPC;
  bool _conexionActiva = false;

  void _alCambiarUrlPC() { if (mounted) setState(() => _urlPC = pcUrlNotifier.value); }
  @override
  void initState() {
    super.initState();
    _inicializarDatos();
    datosSincronizadosNotifier.addListener(_alSincronizar); pcUrlNotifier.addListener(_alCambiarUrlPC);
    sedeElegidaNotifier.addListener(_alSincronizar);   // al cambiar de sede, las cifras de esa sede
    conexionNotifier.addListener(_alCambiarConexion);
    RutasServidor.enNube.addListener(_alCambiarConexion);
  }

  void _alSincronizar() { if (mounted) _inicializarDatos(); }

  /// La etiqueta «Online»/«Reconectar» sigue a la comprobación periódica de la conexión (si no, solo se
  /// recalculaba al recargar el dashboard y se quedaba con el último valor al perderse el servidor).
  void _alCambiarConexion() {
    if (!mounted || conexionNotifier.value == null || _cargando) return;
    setState(() => _conexionActiva = conexionNotifier.value == true);
  }

  @override
  void dispose() {
    datosSincronizadosNotifier.removeListener(_alSincronizar); pcUrlNotifier.removeListener(_alCambiarUrlPC);
    sedeElegidaNotifier.removeListener(_alSincronizar);
    conexionNotifier.removeListener(_alCambiarConexion);
    RutasServidor.enNube.removeListener(_alCambiarConexion);
    super.dispose();
  }

  Future<void> _inicializarDatos() async {
    final prefs = await SharedPreferences.getInstance();
    setState(() => _urlPC = prefs.getString('pc_ip_url'));
    // Reevaluar notificaciones cada vez que se carga el dashboard
    evaluarNotificacionesAvisos();
    // Pintamos algo ya mismo: preferimos un cálculo fresco a partir de la caché local
    // (refleja pendientes/registros/avisos aunque estén solo guardados en el móvil, sin subir aún).
    await _actualizarStatsOffline();
    if (_urlPC != null) _cargarStatsOnline();
  }

  // Recalcula las 3 cifras del dashboard a partir de todo lo que hay guardado en el móvil
  // (trabajos del PC en caché + colas de sincronización pendientes + historial local + avisos en caché).
  Future<Map<String, dynamic>> _calcularStatsOffline() async {
    final prefs = await SharedPreferences.getInstance();
    // Solo lo de la sede elegida (cada elemento guarda su sede en «sede_id» o «sedeId»)
    int listLen(String? raw) {
      if (raw == null) return 0;
      try {
        return (json.decode(raw) as List).where((e) => e is! Map || enSedeElegida(e['sede_id'] ?? e['sedeId'])).length;
      } catch (_) { return 0; }
    }

    // Pendientes = trabajos del PC en caché + nuevos creados offline - completados/borrados offline (aún sin subir)
    int nPendientes = listLen(prefs.getString('trabajos_pc'))
        + listLen(prefs.getString('cola_nuevos'))
        - listLen(prefs.getString('cola_borrados'))
        - listLen(prefs.getString('cola_borrados_ref'))
        - listLen(prefs.getString('cola_salida'));
    if (nPendientes < 0) nPendientes = 0;

    // Registros del mes = historial local de este mes + trabajos completados offline (aún sin subir, cuentan como de hoy)
    final mesActual = DateTime.now().toString().substring(0, 7); // YYYY-MM
    int nMes = 0;
    try {
      final h = prefs.getString('historial_cache');
      if (h != null) {
        for (var item in (json.decode(h) as List)) {
          if (item is Map && !enSedeElegida(item['sedeId'] ?? item['sede_id'])) continue;
          // En los registros de historial la fecha viaja en 'titulo' (ver Registro.toJson), no en 'fecha'.
          final fecha = (item['titulo'] ?? item['fecha'] ?? '').toString();
          if (fecha.startsWith(mesActual)) nMes++;
        }
      }
    } catch (_) {}
    nMes += listLen(prefs.getString('registros_pendientes'));
    nMes += listLen(prefs.getString('cola_salida'));

    // Avisos configurados = último listado sincronizado
    int nAvisos = listLen(prefs.getString('avisos_cache'));

    return {"pendientes": nPendientes, "registros_mes": nMes, "avisos_total": nAvisos};
  }

  Future<void> _actualizarStatsOffline() async {
    final offline = await _calcularStatsOffline();
    if (mounted) setState(() => _stats = offline);
  }

  Future<void> _cargarStatsOnline() async {
    if (!mounted) return;
    setState(() { _cargando = true; _conexionActiva = false; });
    try {
      final res = await httpGetAuth(Uri.parse("$esquemaPC://$_urlPC/api/dashboard${sedeElegidaNotifier.value == null ? '' : '?sede=${sedeElegidaNotifier.value}'}")).timeout(const Duration(seconds: 3));
      if (res.statusCode == 200) {
        setState(() { _stats = json.decode(res.body); _conexionActiva = true; });
        final prefs = await SharedPreferences.getInstance();
        await prefs.setString('dashboard_cache', res.body);
      }
    } catch (e) {
      // Sin conexión: no dejamos el último dato tal cual, lo recalculamos con lo que haya en el móvil ahora mismo.
      await _actualizarStatsOffline();
      if (mounted) setState(() => _conexionActiva = false);
    }
    finally { if (mounted) setState(() => _cargando = false); }
  }

  Future<void> _intentarReconexion() async {
    if (_urlPC == null) { _abrirQR(); return; }
    setState(() => _cargando = true);
    // Con ruta de nube se prueban las dos (el PC primero) antes de rendirse y pedir el QR.
    await RutasServidor.resolver(forzar: true);
    final ruta = (await SharedPreferences.getInstance()).getString(RutasServidor.claveActiva);
    if (ruta != null && mounted) setState(() => _urlPC = ruta);
    try {
      final res = await httpGetAuth(Uri.parse("$esquemaPC://$_urlPC/api/dashboard${sedeElegidaNotifier.value == null ? '' : '?sede=${sedeElegidaNotifier.value}'}")).timeout(const Duration(seconds: 3));
      if (res.statusCode == 200) {
        setState(() { _stats = json.decode(res.body); _conexionActiva = true; _cargando = false; });
        ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(t("msg_conexion_recuperada")), duration: const Duration(seconds: 2)));
      } else { throw Exception("Err"); }
    } catch (e) {
      setState(() => _cargando = false);
      _abrirQR();
    }
  }

  Future<void> _abrirQR() async {
    final leido = await Navigator.push<String>(context, MaterialPageRoute(builder: (_) => const QRScanScreen()));
    // El QR trae «https://ip:puerto/?h=huella&p=puertoHttp»: hay que sacar de ahí la
    // dirección y fijar la huella del certificado, no guardar el texto en bruto.
    final ip = await guardarVinculacion(leido);
    if (ip != null) {
      final prefs = await SharedPreferences.getInstance();
      await prefs.setString('pc_ip_url', ip);

      showDialog(context: context, barrierDismissible: false, builder: (ctx) => AlertDialog(content: Row(children: [const CircularProgressIndicator(), const SizedBox(width: 20), Text(t("msg_sincronizando_todo"))])));
      await SincronizadorGlobal.sincronizarTodo(ip);
      if (mounted) Navigator.pop(context);

      _inicializarDatos();
      ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(t("msg_vinculado").replaceAll('{ip}', ip))));
    }
  }

  Widget _buildCard(String title, String count, IconData icon, Color color, {int? targetTabIndex, VoidCallback? customAction}) {
    return Card(
      elevation: 4, shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(12)),
      child: InkWell(
        borderRadius: BorderRadius.circular(12),
        onTap: () { if (customAction != null) customAction(); else if (targetTabIndex != null) widget.onNavigate(targetTabIndex); },
        child: Padding(padding: const EdgeInsets.all(16.0), child: Column(mainAxisAlignment: MainAxisAlignment.center, children: [
          Icon(icon, size: 40, color: color), const SizedBox(height: 10),
          Flexible(child: FittedBox(fit: BoxFit.scaleDown, child: Text(count, style: TextStyle(fontSize: 28, fontWeight: FontWeight.bold, color: color)))),
          const SizedBox(height: 5), Text(title, style: const TextStyle(fontSize: 14, color: Colors.grey), textAlign: TextAlign.center),
        ])),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    // Envuelto en ValueListenableBuilder porque esta pestaña se crea una sola
    // vez y se reutiliza siempre la misma instancia (ver _pantallas en
    // _MainScreenState): sin esto, al cambiar de idioma esta pestaña no se
    // refresca hasta que se sale de ella y se vuelve a entrar.
    return ValueListenableBuilder<String>(
      valueListenable: idiomaNotifier,
      builder: (context, idiomaActual, _) {
        if (_urlPC == null && _stats['pendientes'] == 0) {
          return Center(child: Column(mainAxisAlignment: MainAxisAlignment.center, children: [
            const Icon(Icons.link_off, size: 64, color: Colors.grey), const SizedBox(height: 16),
            Text(t("lbl_pc_no_vinculado")), TextButton(onPressed: _abrirQR, child: Text(t("btn_vincular_ahora")))
          ]));
        }
        String txt = _cargando ? "..." : (_urlPC == null ? t("panel_sin_ip") : (_conexionActiva ? (RutasServidor.enNube.value ? "${t("panel_online")} ☁" : t("panel_online")) : t("panel_reconectar")));
        Color col = _cargando ? Colors.orange : (_urlPC == null ? Colors.grey : (_conexionActiva ? Colors.green : Colors.red));
        return RefreshIndicator(
          onRefresh: _cargarStatsOnline,
          child: ListView(padding: const EdgeInsets.all(16), children: [
            Row(mainAxisAlignment: MainAxisAlignment.spaceBetween, children: [
              Text(t("lbl_estado_planta"), style: Theme.of(context).textTheme.headlineSmall),
              Row(children: [
                IconButton(tooltip: t("tooltip_buscar_actualizaciones"), icon: const Icon(Icons.system_update, size: 20), onPressed: () => comprobarActualizacionGitHub(context, forzar: true)),
                Icon(_conexionActiva ? Icons.cloud_done : Icons.cloud_off, size: 18, color: _conexionActiva ? Colors.green : Colors.red),
              ]),
            ]), const SizedBox(height: 20),
            GridView.count(crossAxisCount: 2, shrinkWrap: true, crossAxisSpacing: 10, mainAxisSpacing: 10, physics: const NeverScrollableScrollPhysics(), children: [
              _buildCard(t("lbl_pendientes"), "${_stats['pendientes']}", Icons.assignment_late, Colors.orange, targetTabIndex: 2),
              _buildCard(t("lbl_registros_mes"), "${_stats['registros_mes']}", Icons.calendar_today, Colors.blue, targetTabIndex: 4),
              _buildCard(t("lbl_avisos_config"), "${_stats['avisos_total']}", Icons.alarm, Colors.purple, targetTabIndex: 3),
              _buildCard(t("lbl_conexion"), txt, Icons.wifi, col, customAction: _intentarReconexion),
            ]),
          ]),
        );
      },
    );
  }
}

// ==========================================
// PESTAÑA 1: MIS REGISTROS
// ==========================================
class TabMisRegistros extends StatefulWidget { const TabMisRegistros({super.key}); @override State<TabMisRegistros> createState() => _TabMisRegistrosState(); }
class _TabMisRegistrosState extends State<TabMisRegistros> {
  List<Registro> _pendientes = []; bool _cargando = false; String? _urlPC;
  void _alCambiarUrlPC() { if (mounted) setState(() => _urlPC = pcUrlNotifier.value); }
  @override void initState() { super.initState(); _inicializar(); datosSincronizadosNotifier.addListener(_alSincronizar); pcUrlNotifier.addListener(_alCambiarUrlPC); }
  void _alSincronizar() { if (mounted) _inicializar(); }
  @override void dispose() { datosSincronizadosNotifier.removeListener(_alSincronizar); pcUrlNotifier.removeListener(_alCambiarUrlPC); super.dispose(); }
  Future<void> _inicializar() async {
    final prefs = await SharedPreferences.getInstance();
    final String? datosJson = prefs.getString('registros_pendientes');
    if (datosJson != null) {
      final List<dynamic> l = json.decode(datosJson);
      setState(() => _pendientes = l.map((item) => Registro.fromJson(item)).toList());
    }
    setState(() => _urlPC = prefs.getString('pc_ip_url'));
    if (_pendientes.isNotEmpty && _urlPC != null) _sincronizar();
  }
  Future<void> _guardarDatos() async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.setString('registros_pendientes', json.encode(_pendientes.map((r) => r.toJson()).toList()));
  }
  Future<void> _addRegistro(Registro r) async { r.op ??= nuevaOperacion(); r.sedeId ??= sedeElegidaNotifier.value; r.maquinaUuid = await uuidDeMaquina(r.maquinaId); if (!mounted) return; setState(() => _pendientes.add(r)); _guardarDatos(); }
  /// «Dejar en borrador»: el trabajo nuevo pasa a ser un pendiente borrador (ver dejarTrabajoNuevoEnBorrador).
  Future<void> _dejarEnBorrador(Registro r) async {
    r.sedeId ??= sedeElegidaNotifier.value;
    await dejarTrabajoNuevoEnBorrador(r);
    if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(t("msg_guardado_borrador"))));
  }
  Future<void> _editarRegistro(int index, Registro r) async { r.maquinaUuid = await uuidDeMaquina(r.maquinaId); if (!mounted) return; setState(() => _pendientes[index] = r); _guardarDatos(); }
  Future<void> _sincronizar([String? nuevaUrl]) => serializarEnvioSinError(() => _sincronizarEnSerie(nuevaUrl));
  Future<void> _sincronizarEnSerie([String? nuevaUrl]) async {
    if (!mounted) return;
    final prefs = await SharedPreferences.getInstance();
    String? urlUsar = nuevaUrl ?? prefs.getString('pc_ip_url');
    if (urlUsar == null) return;
    empezarIntentoPC();
    setState(() => _cargando = true);
    final uri = Uri.parse("$esquemaPC://$urlUsar/api/upload");
    List<Registro> enviados = [];
    for (var item in _pendientes) {
      try {
        var req = http.MultipartRequest('POST', uri);
        req.headers.addAll(AuthService.cabeceras());
        req.headers.addAll(cabeceraOperacion(item.op));
        req.fields['titulo'] = item.titulo;
        req.fields['detalles'] = item.detalles;
        req.fields['tags'] = item.tags;

        // --- ENVÍO FECHA ---
        if (item.fecha != null) req.fields['fecha'] = item.fecha!;
        // ------------------

        if (item.materiales.isNotEmpty) req.fields['materiales'] = json.encode(item.materiales);
        if (item.maquinaId != null) req.fields['maquina_id'] = item.maquinaId.toString();
        if (item.maquinaId != null && item.maquinaUuid != null) req.fields['maquina_id_uuid'] = item.maquinaUuid!;
        req.fields.addAll(camposContrataEnvio(camposContrataCola(item.contrataId, item.contrataUuid)));
        if (item.maquinaId == null && item.sedeId != null) req.fields['sede_id'] = item.sedeId.toString();

        if (item.imagePath != null && File(item.imagePath!).existsSync()) {
          req.files.add(await http.MultipartFile.fromPath('foto', item.imagePath!));
        }
        if (item.imagePathDespues != null && File(item.imagePathDespues!).existsSync()) {
          req.files.add(await http.MultipartFile.fromPath('foto_despues', item.imagePathDespues!));
        }
        for (final fp in item.fotosExtra) {
          if (File(fp).existsSync()) req.files.add(await http.MultipartFile.fromPath('fotos_extra', fp));
        }
        await adjuntarFirma(req, item.firmaPath, item.firmaNombre, item.firmaMotivo);
        final resEnvio = await enviarAuth(req);
        await comprobar401(resEnvio.statusCode);
        if (resEnvio.statusCode == 200) {
          enviados.add(item);
        } else if (rechazoDefinitivo(resEnvio.statusCode, uri)) {
          // Rechazo definitivo (p. ej. sin rol de técnico o sede que ya no ve): fuera de la cola y aviso con el motivo
          avisarSinPermisoTrabajos(descripcionDeTrabajo(item.titulo, item.detalles),
              motivoDeRespuesta(await resEnvio.stream.bytesToString()));
          enviados.add(item);
        }
      } catch (e) { /* Error */ }
    }
    if (mounted && certificadoCambiado.value != null) unawaited(mostrarAvisoCertificado(context, () => reescanearVinculacion(context)));
    if (mounted && envioVigente()) {
      setState(() { _cargando = false; for (var e in enviados) { _pendientes.remove(e); borrarFirmaLocal(e.firmaPath); } });
      _guardarDatos();
      if (enviados.isNotEmpty) {
        // --- NUEVO: Descargar el nuevo historial en segundo plano al subir algo ---
        try {
          final resH = await httpGetAuth(Uri.parse("$esquemaPC://$urlUsar/api/historial?q=&page=0&limit=$_historialPorPagina")).timeout(const Duration(seconds: 5));
          if (resH.statusCode == 200) {
            final body = json.decode(resH.body);
            final List<dynamic> dH = body is Map ? (body['items'] ?? []) : body;
            List<Map<String, dynamic>> nuevosH = dH.map((i) => mapaHistorialDeApi(i as Map)).toList();
            await cachearFotosHistorial(urlUsar, nuevosH);
            final prefs = await SharedPreferences.getInstance();
            List<Map<String, dynamic>> cacheH = [];
            final actual = prefs.getString('historial_cache');
            if (actual != null) { try { cacheH = List<Map<String, dynamic>>.from(json.decode(actual)); } catch (_) {} }
            for (var n in nuevosH) { cacheH.removeWhere((c) => c['id'] == n['id']); }
            cacheH = [...nuevosH, ...cacheH]; // los más recientes primero, sin perder páginas ya cargadas
            await prefs.setString('historial_cache', json.encode(cacheH));
          }
        } catch (_) {}
        // --------------------------------------------------------------------------
        ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(t("msg_enviados").replaceAll('{n}', enviados.length.toString()))));
      }
    }
  }
  @override Widget build(BuildContext context) {
    // Ver comentario del mismo patrón en TabDashboard.build(): esta pestaña
    // también se reutiliza siempre igual, así que necesita su propio listener
    // para refrescarse en cuanto se cambia de idioma, sin salir de ella.
    return ValueListenableBuilder<String>(
      valueListenable: idiomaNotifier,
      builder: (context, idiomaActual, _) => Scaffold(
      body: Column(children: [
        Container(
          padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 4), color: Theme.of(context).appBarTheme.backgroundColor?.withOpacity(0.1),
          child: Row(mainAxisAlignment: MainAxisAlignment.spaceBetween, children: [
            if (_urlPC != null) TextButton.icon(icon: _cargando ? const SizedBox(width:16,height:16,child:CircularProgressIndicator(strokeWidth:2)) : const Icon(Icons.sync), label: Text(t("btn_sincronizar")), onPressed: () => _sincronizar()),
              IconButton(icon: const Icon(Icons.qr_code), onPressed: () async {
                final leido = await Navigator.push<String>(context, MaterialPageRoute(builder: (_) => const QRScanScreen()));
                final ip = await guardarVinculacion(leido);
                if (ip != null) {
                  final prefs = await SharedPreferences.getInstance();
                  await prefs.setString('pc_ip_url', ip);
                  setState(() => _urlPC = ip);

                  showDialog(context: context, barrierDismissible: false, builder: (ctx) => AlertDialog(content: Row(children: [const CircularProgressIndicator(), const SizedBox(width: 20), Text(t("msg_sincronizando_todo"))])));
                  await SincronizadorGlobal.sincronizarTodo(ip, esperarFotos: false);
                  if (mounted) Navigator.pop(context);

                  _inicializar();
                }
              })
          ]),
        ),
        Expanded(child: _pendientes.isEmpty ? Center(child: Text(t("msg_sin_registros_locales"), style: const TextStyle(color: Colors.grey))) : ListView.builder(itemCount: _pendientes.length, itemBuilder: (ctx, i) {
          final item = _pendientes[i]; File? f = item.imagePath != null ? File(item.imagePath!) : null;
          return Card(child: ListTile(
            leading: f != null && f.existsSync() ? Image.file(f, width: 40, height: 40, fit: BoxFit.cover) : const Icon(Icons.build),
            title: Text(item.titulo, style: const TextStyle(fontWeight: FontWeight.bold)), subtitle: Text(item.detalles, maxLines: 1),
            trailing: IconButton(icon: const Icon(Icons.delete, color: Colors.redAccent), onPressed: () { borrarFirmaLocal(_pendientes[i].firmaPath); setState(() => _pendientes.removeAt(i)); _guardarDatos(); }),
            onTap: () => Navigator.push(context, MaterialPageRoute(builder: (_) => FormScreen(urlPC: _urlPC, onSave: (r) => _editarRegistro(i, r), registroExistente: item))),
          ));
        })),
      ]),
      floatingActionButton: FloatingActionButton(child: const Icon(Icons.add), backgroundColor: Colors.blueAccent, onPressed: () => Navigator.push(context, MaterialPageRoute(builder: (_) => FormScreen(urlPC: _urlPC, onSave: _addRegistro, onBorrador: _dejarEnBorrador)))),
      ),
    );
  }
}

// ==========================================
// PESTAÑA 2: PENDIENTES PC
// ==========================================
class TabPendientesPC extends StatefulWidget { const TabPendientesPC({super.key}); @override State<TabPendientesPC> createState() => _TabPendientesPCState(); }
Color _colorPrioridad(String p) {
  switch (p) {
    case 'Crítica': return Colors.red;
    case 'Alta': return Colors.orange;
    case 'Baja': return Colors.green;
    default: return Colors.grey;
  }
}

class _TabPendientesPCState extends State<TabPendientesPC> {
  /// Filtro local: mostrar solo los trabajos asignados a mí en el PC.
  bool _soloMios = false;

  /// Lista visible según el filtro (los de la cola de salida se ven siempre).
  List<PendientePC> get _listaVisible =>
      borradoresPrimero(_listaPC.where((p) => enSedeElegida(p.sedeId) && (!_soloMios || p.esMio)));

  Future<void> _cambiarFiltro(bool valor) async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.setBool('pendientes_solo_mios', valor);
    setState(() => _soloMios = valor);
  }

  List<PendientePC> _listaPC = [];
  List<Map<String, dynamic>> _colaSalida = [];
  List<Map<String, dynamic>> _colaNuevos = [];
  List<Map<String, dynamic>> _colaEdiciones = [];
  List<int> _colaBorrados = [];
  List<Map<String, dynamic>> _colaRevertir = [];
  Map<String, String> _fotosLocales = {};
  /// Tags ("Urgente"/"Eléctrico"/...) seleccionadas al crear o al guardar un
  /// borrador de un pendiente, igual que _fotosLocales pero para las tags:
  /// PendientePC no tiene campo de tags (no existe en el servidor para
  /// pendientes), así que hay que guardarlas aparte para no perderlas cada
  /// vez que se reabre "Gestionar" sobre el mismo pendiente.
  Map<String, String> _tagsLocales = {};
  /// Fotos de la colección hechas al guardar un borrador de un pendiente: se
  /// quedan en el móvil (igual que _fotosLocales) y se suben al completarlo.
  Map<String, List<String>> _galeriaLocales = {};
  /// Foto «después» de un borrador (como _fotosLocales): para mostrarla al reabrirlo y enviarla al completarlo.
  Map<String, String> _fotosDespuesLocales = {};
  /// Borrados de pendientes creados sin conexión (id temporal): llevan su `ref` y se envían tras agregar_pendiente.
  List<Map<String, dynamic>> _colaBorradosRef = [];
  /// Código HTTP de la última petición de _apiPost/_apiMultipart (0 = sin respuesta), para decidir si un 404 retira la entrada.
  int _ultimoEstado = 0;
  bool _cargando = false; String? _urlPC;

  void _alCambiarUrlPC() { if (mounted) setState(() => _urlPC = pcUrlNotifier.value); }
  @override void initState() { super.initState(); manejadorNuevoBorrador = _anadirBorradorNuevo; _cargarCache(); datosSincronizadosNotifier.addListener(_alSincronizar); pcUrlNotifier.addListener(_alCambiarUrlPC); sedeElegidaNotifier.addListener(_alCambiarSede); }
  /// Alta de un borrador desde fuera de esta pestaña (ficha de máquina) mientras está montada: se añade
  /// a lo que tiene en memoria, para que su siguiente guardado no lo pise.
  Future<void> _anadirBorradorNuevo(Map<String, dynamic> entrada, PendientePC pendiente, String ref) async {
    if (!mounted) return;
    setState(() {
      _colaNuevos.add(entrada);
      _listaPC.insert(0, pendiente);
      if ('${entrada['tags'] ?? ''}'.isNotEmpty) _tagsLocales[ref] = entrada['tags'];
      if (entrada['imagePath'] != null) _fotosLocales[ref] = entrada['imagePath'];
      if (entrada['imagePathDespues'] != null) _fotosDespuesLocales[ref] = entrada['imagePathDespues'];
      final g = listaTextos(entrada['fotosExtra']);
      if (g.isNotEmpty) _galeriaLocales[ref] = g;
    });
    await _guardarCache();
    _sincronizarTodo(silencioso: true);
  }
  void _alCambiarSede() { if (mounted) setState(() {}); }
  void _alSincronizar() { if (mounted) _cargarCache(); }
  @override void dispose() { if (manejadorNuevoBorrador == _anadirBorradorNuevo) manejadorNuevoBorrador = null; datosSincronizadosNotifier.removeListener(_alSincronizar); pcUrlNotifier.removeListener(_alCambiarUrlPC); sedeElegidaNotifier.removeListener(_alCambiarSede); super.dispose(); }
  Future<void> _cargarCache() async {
    await _leerPrefs();
    if (mounted && _urlPC != null) _sincronizarTodo(silencioso: true);
  }
  Future<void> _leerPrefs() async {
    final prefs = await SharedPreferences.getInstance();
    if (!mounted) return;
    setState(() {
      _urlPC = prefs.getString('pc_ip_url');
      if (prefs.getString('trabajos_pc') != null) _listaPC = (json.decode(prefs.getString('trabajos_pc')!) as List).map((i) => PendientePC.fromJson(i)).toList();
      if (prefs.getString('cola_salida') != null) _colaSalida = List<Map<String, dynamic>>.from(json.decode(prefs.getString('cola_salida')!));
      if (prefs.getString('cola_nuevos') != null) _colaNuevos = List<Map<String, dynamic>>.from(json.decode(prefs.getString('cola_nuevos')!));
      if (prefs.getString('cola_ediciones') != null) _colaEdiciones = List<Map<String, dynamic>>.from(json.decode(prefs.getString('cola_ediciones')!));
      if (prefs.getString('cola_borrados') != null) _colaBorrados = List<int>.from(json.decode(prefs.getString('cola_borrados')!));
      if (prefs.getString('cola_borrados_ref') != null) _colaBorradosRef = List<Map<String, dynamic>>.from(json.decode(prefs.getString('cola_borrados_ref')!));
      if (prefs.getString('fotos_despues_locales_map') != null) _fotosDespuesLocales = Map<String, String>.from(json.decode(prefs.getString('fotos_despues_locales_map')!));
      if (prefs.getString('cola_revertir') != null) _colaRevertir = List<Map<String, dynamic>>.from(json.decode(prefs.getString('cola_revertir')!));
      _soloMios = prefs.getBool('pendientes_solo_mios') ?? false;
      if (prefs.getString('fotos_locales_map') != null) _fotosLocales = Map<String, String>.from(json.decode(prefs.getString('fotos_locales_map')!));
      if (prefs.getString('tags_locales_map') != null) _tagsLocales = Map<String, String>.from(json.decode(prefs.getString('tags_locales_map')!));
      if (prefs.getString('galeria_locales_map') != null) {
        _galeriaLocales = (json.decode(prefs.getString('galeria_locales_map')!) as Map).map((k, v) => MapEntry(k.toString(), listaTextos(v)));
      }
    });
    _aplicarEdicionesVisuales();
  }
  Future<void> _guardarCache() async {
    final prefs = await SharedPreferences.getInstance();
    // Todas las claves se escriben en el mismo turno: quien relea las colas nunca ve un guardado a medias
    await Future.wait([
      prefs.setString('trabajos_pc', json.encode(_listaPC.map((p) => p.toJson()).toList())),
      prefs.setString('cola_salida', json.encode(_colaSalida)),
      prefs.setString('cola_nuevos', json.encode(_colaNuevos)),
      prefs.setString('cola_ediciones', json.encode(_colaEdiciones)),
      prefs.setString('cola_borrados', json.encode(_colaBorrados)),
      prefs.setString('cola_borrados_ref', json.encode(_colaBorradosRef)),
      prefs.setString('fotos_despues_locales_map', json.encode(_fotosDespuesLocales)),
      prefs.setString('cola_revertir', json.encode(_colaRevertir)),
      prefs.setString('fotos_locales_map', json.encode(_fotosLocales)),
      prefs.setString('tags_locales_map', json.encode(_tagsLocales)),
      prefs.setString('galeria_locales_map', json.encode(_galeriaLocales)),
    ]);
  }
  void _aplicarEdicionesVisuales() {
    for (var edicion in _colaEdiciones) {
      int index = _listaPC.indexWhere((p) => p.id.toString() == '${edicion['id']}' || (edicion['ref'] != null && refDeDetalles(p.detalles) == '${edicion['ref']}'));
      if (index != -1) {
        final o = _listaPC[index];
        _listaPC[index] = PendientePC(
          id: o.id, titulo: edicion['titulo'], detalles: edicion['detalles'],
          asignadoA: o.asignadoA, asignado: o.asignado,
          prioridad: edicion['prioridad'] ?? o.prioridad,
          especialidadId: o.especialidadId, especialidad: o.especialidad, checklistId: o.checklistId, sedeId: o.sedeId, uuid: o.uuid,
          maquinaId: maquinaTrasEdicion(edicion, o.maquinaId),
          borrador: edicion['borrador'] is Map ? Map<String, dynamic>.from(edicion['borrador'] as Map) : o.borrador);
      }
    }
  }
  Future<String?> _descargarYCachearFoto(String nombreFoto) async {
    try {
      final dir = await getApplicationDocumentsDirectory(); final fp = path.join(dir.path, nombreFoto);
      if (File(fp).existsSync()) return fp;
      if (_urlPC != null) {
        final res = await httpGetAuth(Uri.parse("$esquemaPC://$_urlPC/api/foto/$nombreFoto")).timeout(const Duration(seconds: 10));
        if (res.statusCode == 200) { await File(fp).writeAsBytes(res.bodyBytes); return fp; }
      }
    } catch (e) { /* */ } return null;
  }
  Future<void> _sincronizarTodo({bool silencioso = false}) => serializarEnvioSinError(() => _sincronizarTodoEnSerie(silencioso: silencioso));
  Future<void> _sincronizarTodoEnSerie({bool silencioso = false}) async {
    if (!mounted) return;
    final prefs = await SharedPreferences.getInstance();
    String? ip = prefs.getString('pc_ip_url'); // Leer IP fresca
    if (ip != null) _urlPC = ip;
    if (_urlPC == null) return;
    if (!silencioso) setState(() => _cargando = true);

    if (await enviarPapelera(_urlPC!)) await _leerPrefs();     // con los ids reales de lo restaurado
    if (!mounted) return;
    final espera = idsBloqueados(prefs);

    List<int> bo = []; for (var id in _colaBorrados) { if (esperaRestauracion(espera, 'cola_borrados', id)) continue; if (await _apiPost('eliminar_pendiente', {'id': id.toString(), ...await uuidDeCola('cola_borrados', '$id')}, descripcion: tt('lbl_eliminar_trabajo', 'Eliminar trabajo'))) bo.add(id); }
    if (bo.isNotEmpty) setState(() { for (var id in bo) _colaBorrados.remove(id); });

    List<Map<String, dynamic>> no = []; for (var t in _colaNuevos) { if (await _apiMultipart('agregar_pendiente', t)) no.add(t); }
    if (no.isNotEmpty) setState(() { for (var t in no) { _colaNuevos.remove(t); _olvidarGaleriaSubida(t); } });

    List<Map<String, dynamic>> eo = []; for (var t in _colaEdiciones) {
      if (esperaRestauracion(espera, 'cola_ediciones', t)) continue;
      if (await _apiMultipart('editar_pendiente', t)) { eo.add(t); }
      else if (descartarPorNoEncontrado(_ultimoEstado, t['ref']?.toString(), _colaNuevos.map((n) => n['detalles']?.toString()))) { avisarEdicionPerdida(t); eo.add(t); }
    }
    if (eo.isNotEmpty) setState(() { for (var t in eo) { _colaEdiciones.remove(t); _olvidarGaleriaSubida(t); } });

    List<Map<String, dynamic>> so = []; for (var t in _colaSalida) { if (!esperaRestauracion(espera, 'cola_salida', t) && await _apiMultipart('completar_pendiente', t)) so.add(t); }
    if (so.isNotEmpty) setState(() { for (var t in so) { _colaSalida.remove(t); borrarFirmaLocal(t['firmaPath']); } });

    // Borrados de pendientes creados sin conexión: por `ref`, ya con el alta, las ediciones y los completados enviados.
    List<Map<String, dynamic>> bro = []; for (var t in _colaBorradosRef) { if (await _apiPost('eliminar_pendiente', {'ref': '${t['ref']}', ...camposUuid(t)}, descripcion: tt('lbl_eliminar_trabajo', 'Eliminar trabajo')) || descartarPorNoEncontrado(_ultimoEstado, t['ref']?.toString(), _colaNuevos.map((n) => n['detalles']?.toString()))) bro.add(t); }
    if (bro.isNotEmpty) setState(() { for (var t in bro) _colaBorradosRef.remove(t); });

    List<Map<String, dynamic>> rv = []; for (var t in _colaRevertir) { if (esperaRestauracion(espera, 'cola_revertir', t)) continue; if (await _apiPost('revertir_pendiente', {'id': t['id'].toString(), ...camposUuid(t)}, descripcion: tt('lbl_revertir_trabajo', 'Revertir trabajo'), op: t['op'])) rv.add(t); }
    if (rv.isNotEmpty) setState(() { for (var t in rv) _colaRevertir.remove(t); });

    // Lista de documentos de las máquinas: al momento si es manual, con límite si es silenciosa
    final urlDocs = _urlPC;   // puede quedarse a null si se desvincula a mitad de los envíos
    if (urlDocs != null) unawaited(DocumentosCache.sincronizar(urlDocs, forzar: !silencioso));

    if (mounted && envioVigente()) await _guardarCache();
    if (bo.isNotEmpty || bro.isNotEmpty) await PapeleraCache.sincronizar(_urlPC!);

    // --- NUEVO: Descargar el nuevo historial en segundo plano al subir algo ---
    if (bo.isNotEmpty || bro.isNotEmpty || no.isNotEmpty || eo.isNotEmpty || so.isNotEmpty) {
      try {
        final resH = await httpGetAuth(Uri.parse("$esquemaPC://$_urlPC/api/historial?q=&page=0&limit=$_historialPorPagina")).timeout(const Duration(seconds: 5));
        if (resH.statusCode == 200) {
          final body = json.decode(resH.body);
          final List<dynamic> dH = body is Map ? (body['items'] ?? []) : body;
          List<Map<String, dynamic>> nuevosH = dH.map((i) => mapaHistorialDeApi(i as Map)).toList();
          await cachearFotosHistorial(_urlPC!, nuevosH);
          List<Map<String, dynamic>> cacheH = [];
          final actual = prefs.getString('historial_cache');
          if (actual != null) { try { cacheH = List<Map<String, dynamic>>.from(json.decode(actual)); } catch (_) {} }
          for (var n in nuevosH) { cacheH.removeWhere((c) => c['id'] == n['id']); }
          cacheH = [...nuevosH, ...cacheH];
          await prefs.setString('historial_cache', json.encode(cacheH));
        }
      } catch (_) {}
    }
    // --------------------------------------------------------------------------
    try {
      final res = await httpGetAuth(Uri.parse("$esquemaPC://$_urlPC/api/pendientes")).timeout(const Duration(seconds: 5));
      if (res.statusCode == 200) {
        final List<dynamic> d = json.decode(res.body);
        List<PendientePC> nuevos = d.map((i) => PendientePC.fromJson(i)).toList();
        for (var p in nuevos) {
          String? fs = _obtenerFotoServer(p);
          if (fs != null) { String? rl = await _descargarYCachearFoto(fs); if (rl != null) setState(() => _fotosLocales[p.id.toString()] = rl); }
        }
        setState(() => _listaPC = nuevos);
        unawaited(marcarPendientesComoVistos(nuevos));   // lo que ya ha visto no se avisa en segundo plano
        _aplicarEdicionesVisuales();
        if (mounted && envioVigente()) {
          await _guardarCache();
          await superponerRestaurados(prefs);
          await _leerPrefs();
        }
      }
    } catch (e) { /* */ }
    if (!silencioso && mounted) setState(() => _cargando = false);
  }
  // Nota sobre el valor devuelto: true significa "quitar de la cola", que
  // pasa tanto si el PC ha aceptado el cambio (200) como si lo ha rechazado
  // de forma definitiva por falta de permisos (403, ver requiere_tecnico en
  // main.py): en ese caso no tiene sentido reintentarlo, así que se descarta
  // y se avisa al usuario mediante permisoDenegadoNotifier. Cualquier otro
  // fallo (red, servidor caído) devuelve false y el elemento se queda en la
  // cola para el siguiente intento.
  Future<bool> _apiPost(String ep, Map<String, String> b, {String? descripcion, Object? op}) async {
    try {
      _ultimoEstado = 0;
      final res = await httpPostAuth(Uri.parse("$esquemaPC://$_urlPC/api/$ep"), body: b, headers: cabeceraOperacion(op));
      _ultimoEstado = res.statusCode;
      if (res.statusCode == 403) { avisarSinPermisoTrabajos(descripcion ?? ep, motivoDeRespuesta(res.body)); return true; }
      return res.statusCode == 200;
    } catch (e) { return false; }
  }
  Future<bool> _apiMultipart(String ep, Map<String, dynamic> d) async {
    try {
      _ultimoEstado = 0;
      var r = http.MultipartRequest('POST', Uri.parse("$esquemaPC://$_urlPC/api/$ep"));
      r.headers.addAll(AuthService.cabeceras());
      r.headers.addAll(cabeceraOperacion(d['op']));
      if (d.containsKey('id')) r.fields['id'] = d['id'].toString();
      if (d['ref'] != null) r.fields['ref'] = d['ref'].toString();
      r.fields.addAll(camposUuid(d));
      r.fields['titulo'] = d['titulo'];
      r.fields['detalles'] = d['detalles'];
      if (d.containsKey('tags')) r.fields['tags'] = d['tags'];
      if (d.containsKey('prioridad') && d['prioridad'] != null) r.fields['prioridad'] = d['prioridad'];
      if (d.containsKey('especialidad_id') && d['especialidad_id'] != null) r.fields['especialidad_id'] = d['especialidad_id'].toString();
      if (d['sede_id'] != null) r.fields['sede_id'] = d['sede_id'].toString();
      // En una edición la clave va también a null: campo vacío = «Sin máquina» (el servidor la quita).
      if (d.containsKey('maquina_id')) r.fields['maquina_id'] = d['maquina_id']?.toString() ?? '';
      r.fields.addAll(camposContrataEnvio(d));   // contrata: solo si se eligió o cambió (vacío = quitarla); nunca importe ni factura
      if (d['borrador'] != null) r.fields['borrador'] = json.encode(d['borrador']);

      // --- ENVÍO DE FECHA ---
      if (d.containsKey('fecha') && d['fecha'] != null) r.fields['fecha'] = d['fecha'];
      // ---------------------

      if (d['materiales'] != null && (d['materiales'] as List).isNotEmpty) r.fields['materiales'] = json.encode(d['materiales']);
      r.fields.addAll(camposChecklist(d['checklist']));
        if (d['minutos_trabajo'] != null) { r.fields['minutos_trabajo'] = '${d['minutos_trabajo']}'; r.fields['personas'] = '${d['personas'] ?? 1}'; }

      if (d['imagePath'] != null && File(d['imagePath']).existsSync()) {
        r.files.add(await http.MultipartFile.fromPath('foto', d['imagePath']));
      }
      if (d['imagePathDespues'] != null && File(d['imagePathDespues']).existsSync()) {
        r.files.add(await http.MultipartFile.fromPath('foto_despues', d['imagePathDespues']));
      }
      await adjuntarFirma(r, d['firmaPath'], d['firma_nombre'], d['firma_motivo']);
      for (final fp in listaTextos(d['fotosExtra'])) {
        if (File(fp).existsSync()) r.files.add(await http.MultipartFile.fromPath('fotos_extra', fp));
      }
      final res = await enviarAuth(r);
      _ultimoEstado = res.statusCode;
      if (rechazoDefinitivo(res.statusCode, r.url)) { avisarSinPermisoTrabajos(d['titulo']?.toString() ?? ep, motivoDeRespuesta(await res.stream.bytesToString())); return true; }
      if (ep == 'editar_pendiente' && res.statusCode == 404) {
        // El pendiente ya no existe en el PC (se completó o borró mientras la edición esperaba): fuera de la
        // cola, avisando con el texto que no se ha guardado. Un 404 sin el código del PC se reintenta.
        final cuerpo = await res.stream.bytesToString();
        if (edicionSinPendiente(res.statusCode, cuerpo)) {
          avisarEdicionPerdida(d, motivoDeRespuesta(cuerpo));
          return true;
        }
      }
      return res.statusCode == 200;
    } catch (e) { return false; }
  }
  String? _obtenerFotoServer(PendientePC p) { final m = RegExp(r"\[FOTO:\s*(.*?)\]").firstMatch(p.detalles); return m?.group(1)?.trim(); }
  String? _obtenerRutaFoto(PendientePC p) {
    final ref = refDeDetalles(p.detalles);
    final porId = _fotosLocales[p.id.toString()];
    // Sin cambios del móvil por enviar, manda la foto que tiene ahora el PC (puede haberse cambiado o dibujado
    // allí): la bajada la deja con su nombre bajo el id. Con cambios por enviar, la local (la que puso el técnico).
    final fs = _obtenerFotoServer(p);
    if (fs != null && porId != null && path.basename(porId) == fs && !tieneCambiosSinEnviar([_colaNuevos, _colaEdiciones], p.id, ref)) {
      return porId;
    }
    if (ref != null && _fotosLocales.containsKey(ref)) return _fotosLocales[ref];
    return porId;
  }
  void _olvidarGaleriaSubida(Map<String, dynamic> item) {
    final clave = item['galeriaClave']?.toString();
    if (clave == null) return;
    final subidas = listaTextos(item['fotosExtra']);
    final quedan = (_galeriaLocales[clave] ?? []).where((f) => !subidas.contains(f)).toList();
    if (quedan.isEmpty) { _galeriaLocales.remove(clave); } else { _galeriaLocales[clave] = quedan; }
  }
  String? _obtenerTagsPrevias(PendientePC p) {
    String? ref = RegExp(r"\[REF:(\d+)\]").firstMatch(p.detalles)?.group(1);
    if (ref != null && _tagsLocales.containsKey(ref)) return _tagsLocales[ref];
    if (_tagsLocales.containsKey(p.id.toString())) return _tagsLocales[p.id.toString()];
    return null;
  }
  /// Contrata del trabajo original cuando [p] es una reversión de historial aún sin enviar (null si no lo es).
  Map<String, dynamic>? _contrataDeReversion(PendientePC p) {
    final i = _colaRevertir.indexWhere((t) => t['idTemp'] == p.id);
    if (i == -1 || _colaRevertir[i]['registro'] is! Map) return null;
    final reg = _colaRevertir[i]['registro'] as Map;
    return {'id': reg['contrataId'], 'nombre': reg['contrataNombre'], 'uuid': reg['contrataUuid']};
  }
  void _editarColaSalida(int index) {
    var item = _colaSalida[index];
    final int? maquinaInicial = (item['maquina_id'] as int?) ?? (item['maquinaIdPendiente'] as int?);
    Registro reg = Registro(
      titulo: item['titulo'],
      detalles: item['detalles'],
      tags: item['tags'] ?? "General",
      imagePath: item['imagePath'],
      imagePathDespues: item['imagePathDespues'],
      fecha: item['fecha'],
      materiales: item['materiales'] != null ? List<Map<String, dynamic>>.from(item['materiales']) : [],
      fotosExtra: listaTextos(item['fotosExtra']),
      serverFotosExtra: fotosGaleriaDe(item['detalles']),
      firmaPath: item['firmaPath'] as String?, firmaNombre: item['firma_nombre'] as String?, firmaMotivo: item['firma_motivo'] as String?,
      // Lo que el formulario devuelve tal cual si el usuario no lo toca: máquina (la enviada al completar o, si no
      // iba, la del pendiente), tiempo, personas, prioridad y lista de comprobación.
      maquinaId: maquinaInicial,
      prioridad: (item['prioridad'] as String?) ?? 'Media',
      minutosTrabajo: item['minutos_trabajo'] as int?,
      personas: (item['personas'] as int?) ?? 1,
      checklist: item['checklist'] is Map ? Map<String, dynamic>.from(item['checklist'] as Map) : null,
      contrataId: item['contrata_id'] as int?, contrataNombre: item['contrata_nombre'] as String?, contrataUuid: item['contrata_id_uuid'] as String?,
    );
    Navigator.push(context, MaterialPageRoute(builder: (_) => FormScreen(
      registroExistente: reg,
      esHistorial: true,
      urlPC: _urlPC,
      onSave: (r) async {
        final cambiaMaquina = r.maquinaId != maquinaInicial;
        final maquinaUuid = cambiaMaquina ? await uuidDeMaquina(r.maquinaId) : null;
        if (!mounted) return;
        setState(() {
          // Este formulario se abre en modo historial (no añade la marca de la
          // colección a los detalles): las fotos que ya están en el PC se
          // vuelven a marcar aquí para no perderlas al enviarlo.
          final detalles = r.serverFotosExtra.isEmpty ? r.detalles : "${r.detalles}\n[FOTOS: ${r.serverFotosExtra.join(', ')}]";
          // Se parte de la entrada original para conservar lo que el formulario no cambia (op, ref, máquina,
          // tiempo, personas, lista de comprobación, firma...): con la misma `op` el servidor no la duplica.
          final editada = <String, dynamic>{
            ...item,
            'titulo': r.titulo,
            'detalles': detalles,
            'tags': r.tags,
            'imagePath': r.imagePath,
            'imagePathDespues': r.imagePathDespues,
            'fecha': r.fecha,
            'materiales': r.materiales,
            'fotosExtra': r.fotosExtra,
            'minutos_trabajo': r.minutosTrabajo,
            'personas': r.personas,
            if (r.checklist != null) 'checklist': r.checklist,
          };
          if (cambiaMaquina) {          // sin máquina quedan sin las claves (el servidor usa la del pendiente)
            editada.remove('maquina_id');
            editada.remove('maquina_id_uuid');
            editada.addAll(camposMaquinaCola(r.maquinaId, maquinaUuid));
          }
          // La contrata se sustituye entera por la que deja el formulario (sin ella, ninguna clave).
          editada.remove('contrata_id'); editada.remove('contrata_id_uuid'); editada.remove('contrata_nombre');
          editada.addAll(camposContrataCola(r.contrataId, r.contrataUuid, r.contrataNombre));
          _colaSalida[index] = editada;
        });
        _guardarCache();
        _sincronizarTodo(silencioso: true);
        ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(t("msg_foto_anadida"))));
      }
    )));
  }
  /// «Dejar en borrador» sobre un pendiente existente (o creado sin conexión): se queda asignado a
  /// quien lo era (si no tenía a nadie, a quien lo deja) y guarda lo hecho (materiales, tiempo,
  /// personas, fotos). Siempre se encola una edición con el borrador; con id temporal (< 0) lleva
  /// `ref` y no se toca cola_nuevos (puede estar enviándose).
  Future<void> _dejarPendienteEnBorrador(PendientePC p, Registro r) async {
    final k = refDeDetalles(p.detalles) ?? p.id.toString();
    final borrador = borradorDeRegistro(r);
    final maquinaUuid = await uuidDeMaquina(r.maquinaId);
    if (!mounted) return;
    setState(() {
      if (r.imagePath != null) _fotosLocales[k] = r.imagePath!;
      if (r.imagePathDespues != null) { _fotosDespuesLocales[k] = r.imagePathDespues!; } else { _fotosDespuesLocales.remove(k); }
      _tagsLocales[k] = r.tags;
      _galeriaLocales[k] = r.fotosExtra;
      sustituirEdicionEnCola(_colaEdiciones, entradaEdicionPendiente(id: p.id, uuid: p.uuid, detallesOriginales: p.detalles, campos: {
        'op': nuevaOperacion(), 'titulo': r.titulo, 'detalles': r.detalles,
        'tags': r.tags, 'imagePath': r.imagePath, 'imagePathDespues': r.imagePathDespues, 'prioridad': r.prioridad,
        'fotosExtra': r.fotosExtra, 'galeriaClave': k, 'borrador': borrador, ...camposMaquinaSiCambia(p.maquinaId, r.maquinaId, maquinaUuid)}));
      final i = _listaPC.indexWhere((x) => x.id == p.id);
      if (i != -1) _listaPC[i] = PendientePC(id: p.id, titulo: r.titulo, detalles: r.detalles, asignadoA: asignadoTrasBorrador(p.asignadoA, AuthService.usuarioId),
          asignado: p.asignadoA == null ? AuthService.nombre : p.asignado, prioridad: r.prioridad, especialidadId: p.especialidadId, especialidad: p.especialidad,
          checklistId: p.checklistId, sedeId: p.sedeId, uuid: p.uuid, maquinaId: r.maquinaId, borrador: borrador);
    });
    await _guardarCache();
    _sincronizarTodo(silencioso: true);
    if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(t("msg_guardado_borrador"))));
  }
  void _abrirGestionar(PendientePC p) async {
    String? fl = _obtenerRutaFoto(p); String? fs = _obtenerFotoServer(p);
    if (fl != null && !File(fl).existsSync()) fl = null;
    String? tagsPrevias = _obtenerTagsPrevias(p);
    final fsd = fotoDespuesServidorDe(p.detalles);
    String? fd = _fotosDespuesLocales[refDeDetalles(p.detalles) ?? p.id.toString()] ?? _fotosDespuesLocales[p.id.toString()];
    if (fd != null && !File(fd).existsSync()) fd = null;
    final refGaleria = RegExp(r"\[REF:(\d+)\]").firstMatch(p.detalles)?.group(1) ?? p.id.toString();
    Navigator.push(context, MaterialPageRoute(builder: (_) => FormScreen(
      // Si es una edición del historial aún sin enviar (id temporal en _colaRevertir) no se pide firma.
      pedirFirma: !_colaRevertir.any((t) => t['idTemp'] == p.id),
      contrataInicial: _contrataDeReversion(p),
      pendientePC: p, fotoInicialPath: fl, fotoDespuesInicialPath: fd, serverImageName: fs, serverImageNameDespues: fsd, urlPC: _urlPC, tagsIniciales: tagsPrevias ?? p.borrador?['tags'] as String?,
      onBorrador: _colaRevertir.any((t) => t['idTemp'] == p.id) ? null : (r) => _dejarPendienteEnBorrador(p, r),
      fotosExtraIniciales: _galeriaLocales[refGaleria] ?? _galeriaLocales[p.id.toString()],
      onSave: (r) async {
        String? ref = RegExp(r"\[REF:(\d+)\]").firstMatch(p.detalles)?.group(1);

        // Si este "pendiente" es en realidad una reversión de historial que
        // todavía no se ha sincronizado con el PC, su id es un comodín local
        // que el servidor no reconoce. Completarlo con el flujo normal
        // crearía un trabajo nuevo en el historial Y dejaría la reversión
        // pendiente, duplicando el trabajo cuando ambas cosas se sincronicen.
        // En su lugar, cancelamos la reversión: el trabajo original nunca
        // llega a tocarse en el servidor, solo se actualiza con los cambios
        // hechos aquí.
        final idxRevertir = _colaRevertir.indexWhere((t) => t['idTemp'] == p.id);
        if (idxRevertir != -1) {
          final entry = _colaRevertir[idxRevertir];
          final idOriginal = entry['id'].toString();
          final detallesSinGaleria = r.detalles.replaceAll(RegExp(r"\n?\[FOTOS:.*?\]"), "").trim();
          final descFinal = r.titulo + (detallesSinGaleria.isNotEmpty ? "\n$detallesSinGaleria" : "");
          final prefs = await SharedPreferences.getInstance();

          setState(() => _colaRevertir.removeAt(idxRevertir));

          List<Map<String, dynamic>> edicionesHist = [];
          final ce = prefs.getString('historial_cola_ediciones');
          if (ce != null) { try { edicionesHist = List<Map<String, dynamic>>.from(json.decode(ce)); } catch (_) {} }
          edicionesHist.removeWhere((e) => e['id'] == idOriginal);
          edicionesHist.add({'id': idOriginal, 'op': nuevaOperacion(), 'detalles': descFinal, 'tags': r.tags, 'fotoPath': r.imagePath, 'fotoPathDespues': r.imagePathDespues,
              'fotosExtra': r.fotosExtra, 'fotosExtraMantener': r.serverFotosExtra,
              // contrata: solo si se cambió respecto a la del trabajo original de la reversión
              ...camposContrataEdicionDeRegistro(entry['registro'] is Map ? Map<String, dynamic>.from(entry['registro'] as Map) : null, r.contrataId, r.contrataNombre, r.contrataUuid)});
          await prefs.setString('historial_cola_ediciones', json.encode(edicionesHist));

          final regOriginal = entry['registro'] != null ? Map<String, dynamic>.from(entry['registro']) : null;
          if (regOriginal != null) {
            regOriginal['detalles'] = descFinal;
            regOriginal['tags'] = r.tags;
            if (r.imagePath != null) regOriginal['imagePath'] = r.imagePath;
            if (r.imagePathDespues != null) regOriginal['imagePathDespues'] = r.imagePathDespues;
            regOriginal['serverFotosExtra'] = r.serverFotosExtra;
            regOriginal['fotosExtra'] = r.fotosExtra;
            _ponerContrataEnJson(regOriginal, r);
            List<Map<String, dynamic>> cacheHist = [];
            final ch = prefs.getString('historial_cache');
            if (ch != null) { try { cacheHist = List<Map<String, dynamic>>.from(json.decode(ch)); } catch (_) {} }
            cacheHist.removeWhere((c) => c['id'] == regOriginal['id']);
            cacheHist.insert(0, regOriginal);
            await prefs.setString('historial_cache', json.encode(cacheHist));
          }

          setState(() {
            _listaPC.removeWhere((i) => i.id == p.id);
            if (ref != null) { _fotosLocales.remove(ref); _tagsLocales.remove(ref); _galeriaLocales.remove(ref); }
            _fotosLocales.remove(p.id.toString()); _fotosDespuesLocales.remove(p.id.toString()); if (ref != null) _fotosDespuesLocales.remove(ref);
            _tagsLocales.remove(p.id.toString());
            _galeriaLocales.remove(p.id.toString());
          });
          await _guardarCache();
          datosSincronizadosNotifier.value++;
          _sincronizarTodo(silencioso: true);
          return;
        }

        final maquinaUuidCompletar = await uuidDeMaquina(r.maquinaId);

        // --- AÑADIMOS FECHA ---
        Map<String, dynamic> mapTemp = {
          'id': p.id,
          if (p.uuid != null) 'uuid': p.uuid,
          'op': nuevaOperacion(),
          // Pendiente creado sin conexión (id temporal): el servidor lo localiza por la marca [REF:n].
          if (refParaCompletar(p.id, p.detalles) != null) 'ref': refParaCompletar(p.id, p.detalles),
          'titulo': r.titulo,
          'detalles': r.detalles,
          'tags': r.tags,
          'imagePath': r.imagePath,
          'imagePathDespues': r.imagePathDespues,
          'fecha': r.fecha,
          'prioridad': r.prioridad,
          'materiales': r.materiales,
          'fotosExtra': r.fotosExtra,
          'checklist': r.checklist,
          'checklist_id': p.checklistId,   // para recuperarla si se deshace
          // Para recuperar el pendiente tal cual (máquina y borrador) si se deshace; no se envían.
          'maquinaIdPendiente': p.maquinaId,
          if (p.esBorrador) 'eraBorrador': true,
          'minutos_trabajo': r.minutosTrabajo,
          'personas': r.personas,
          // Firma del cliente (si la sede la pide): se envía con la cola, offline incluido.
          if (r.firmaPath != null) 'firmaPath': r.firmaPath,
          if ((r.firmaNombre ?? '').isNotEmpty) 'firma_nombre': r.firmaNombre,
          if ((r.firmaMotivo ?? '').isNotEmpty) 'firma_motivo': r.firmaMotivo,
          ...camposMaquinaCola(r.maquinaId, maquinaUuidCompletar),
          // Contrata que hizo el trabajo (solo su id y su nombre; importe, factura y adjuntos se ponen en el PC).
          ...camposContrataCola(r.contrataId, r.contrataUuid, r.contrataNombre),
        };
        // ---------------------

        setState(() {
          _colaSalida.add(mapTemp);
          _listaPC.removeWhere((i) => i.id == p.id);
          if (ref != null) { _fotosLocales.remove(ref); _tagsLocales.remove(ref); _galeriaLocales.remove(ref); }
          _fotosLocales.remove(p.id.toString()); _fotosDespuesLocales.remove(p.id.toString()); if (ref != null) _fotosDespuesLocales.remove(ref);
          _tagsLocales.remove(p.id.toString());
          _galeriaLocales.remove(p.id.toString());
        });
        _guardarCache();
        _sincronizarTodo(silencioso: true);
        ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(t("msg_tarea_completada"))));
      },
      onUpdate: (r) async {
        final maquinaUuidEdicion = await uuidDeMaquina(r.maquinaId);
        if (!mounted) return;
        // Pendiente que viene de una reversión de historial sin sincronizar (id temporal, sin [REF:]):
        // la edición se aplica sobre la entrada de reversión (como en onSave), no a cola_ediciones.
        final idxRev = refDeDetalles(p.detalles) == null ? _colaRevertir.indexWhere((t) => t['idTemp'] == p.id) : -1;
        if (idxRev != -1) {
          final entry = _colaRevertir[idxRev];
          final idOriginal = entry['id'].toString();
          final sinGaleria = r.detalles.replaceAll(RegExp(r"\n?\[FOTOS:.*?\]"), "").trim();
          final descFinal = r.titulo + (sinGaleria.isNotEmpty ? "\n$sinGaleria" : "");
          final prefs = await SharedPreferences.getInstance();
          List<Map<String, dynamic>> edicionesHist = [];
          final ce = prefs.getString('historial_cola_ediciones');
          if (ce != null) { try { edicionesHist = List<Map<String, dynamic>>.from(json.decode(ce)); } catch (_) {} }
          edicionesHist.removeWhere((e) => e['id'] == idOriginal);
          edicionesHist.add({'id': idOriginal, 'op': nuevaOperacion(), 'detalles': descFinal, 'tags': r.tags, 'fotoPath': r.imagePath, 'fotoPathDespues': r.imagePathDespues,
              'fotosExtra': r.fotosExtra, 'fotosExtraMantener': r.serverFotosExtra,
              // contrata: solo si se cambió respecto a la del trabajo original de la reversión
              ...camposContrataEdicionDeRegistro(entry['registro'] is Map ? Map<String, dynamic>.from(entry['registro'] as Map) : null, r.contrataId, r.contrataNombre, r.contrataUuid)});
          await prefs.setString('historial_cola_ediciones', json.encode(edicionesHist));
          if (entry['registro'] is Map) {
            final reg = Map<String, dynamic>.from(entry['registro']);
            reg['detalles'] = descFinal; reg['tags'] = r.tags;
            if (r.imagePath != null) reg['imagePath'] = r.imagePath;
            if (r.imagePathDespues != null) reg['imagePathDespues'] = r.imagePathDespues;
            reg['serverFotosExtra'] = r.serverFotosExtra; reg['fotosExtra'] = r.fotosExtra; _ponerContrataEnJson(reg, r);
            _colaRevertir[idxRev] = {...entry, 'registro': reg};
          }
          final k0 = p.id.toString();
          setState(() {
            if (r.imagePath != null) _fotosLocales[k0] = r.imagePath!;
            _tagsLocales[k0] = r.tags; _galeriaLocales[k0] = r.fotosExtra;
            final i = _listaPC.indexWhere((x) => x.id == p.id);
            if (i != -1) _listaPC[i] = PendientePC(id: p.id, titulo: r.titulo, detalles: r.detalles, asignadoA: p.asignadoA, asignado: p.asignado, prioridad: r.prioridad,
                especialidadId: p.especialidadId, especialidad: p.especialidad, checklistId: p.checklistId, sedeId: p.sedeId, uuid: p.uuid, maquinaId: p.maquinaId, borrador: p.borrador);
          });
          await _guardarCache();
          if (mounted) Navigator.pop(context);
          return;
        }
        final String k = refDeDetalles(p.detalles) ?? p.id.toString();
        if (r.imagePath != null) setState(() => _fotosLocales[k] = r.imagePath!);
        // Si era un borrador, «Actualizar» lo sigue siendo (con los materiales y el tiempo nuevos) y
        // su foto «después» se guarda aparte para mostrarla al reabrirlo y enviarla al completarlo.
        final borrador = p.esBorrador ? borradorDeRegistro(r) : null;
        setState(() {
          _tagsLocales[k] = r.tags; _galeriaLocales[k] = r.fotosExtra;
          if (borrador != null) { if (r.imagePathDespues != null) { _fotosDespuesLocales[k] = r.imagePathDespues!; } else { _fotosDespuesLocales.remove(k); } }
        });
        // Con id temporal (< 0) la edición lleva `ref` y no se toca cola_nuevos (puede estar enviándose).
        final mapTempEdit = entradaEdicionPendiente(id: p.id, uuid: p.uuid, detallesOriginales: p.detalles, campos: {
          'op': nuevaOperacion(), 'titulo': r.titulo, 'detalles': r.detalles, 'tags': r.tags, 'imagePath': r.imagePath, 'imagePathDespues': r.imagePathDespues, 'prioridad': r.prioridad,
          'fotosExtra': r.fotosExtra, 'galeriaClave': k, if (borrador != null) 'borrador': borrador,
          ...camposMaquinaSiCambia(p.maquinaId, r.maquinaId, maquinaUuidEdicion)});
        setState(() {
          sustituirEdicionEnCola(_colaEdiciones, mapTempEdit);
          int i = _listaPC.indexWhere((x) => x.id == p.id);
          if (i != -1) _listaPC[i] = PendientePC(id: p.id, titulo: r.titulo, detalles: r.detalles, asignadoA: p.asignadoA, asignado: p.asignado, prioridad: r.prioridad, especialidadId: p.especialidadId, especialidad: p.especialidad, checklistId: p.checklistId, sedeId: p.sedeId, uuid: p.uuid, maquinaId: r.maquinaId, borrador: borrador);
        });
          _guardarCache();
          _sincronizarTodo(silencioso: true);
          Navigator.pop(context);
      })));
  }
  @override Widget build(BuildContext context) {
    bool off = _urlPC == null;
    final lista = _listaVisible;
    // Ver comentario del mismo patrón en TabDashboard.build().
    return ValueListenableBuilder<String>(
      valueListenable: idiomaNotifier,
      builder: (context, idiomaActual, _) => Scaffold(
      body: Column(
        children: [
          if (AuthService.esOperario)
            Padding(
              padding: const EdgeInsets.fromLTRB(12, 8, 12, 4),
              child: Text(tt('lbl_pendientes_avisados', 'Pendientes que has avisado'),
                  style: const TextStyle(fontWeight: FontWeight.bold)),
            )
          else
          Padding(
            padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 4),
            child: Row(children: [
              ChoiceChip(
                label: Text(tt('filtro_todos', 'Todos')),
                selected: !_soloMios,
                onSelected: (_) => _cambiarFiltro(false),
              ),
              const SizedBox(width: 8),
              ChoiceChip(
                avatar: const Icon(Icons.person, size: 18),
                label: Text(tt('filtro_solo_mios', 'Solo míos')),
                selected: _soloMios,
                onSelected: (_) => _cambiarFiltro(true),
              ),
              const Spacer(),
              Text('${lista.length}', style: const TextStyle(color: Colors.grey)),
            ]),
          ),
          Expanded(
            child: lista.isEmpty
            ? RefreshIndicator(
              onRefresh: () => _sincronizarTodo(),
              child: ListView(children: [
                SizedBox(height: MediaQuery.of(context).size.height * 0.3),
                Center(child: Column(mainAxisAlignment: MainAxisAlignment.center, children: [
                  const Icon(Icons.assignment_turned_in, size: 60, color: Colors.grey),
                  const SizedBox(height: 10),
                  Text(AuthService.esOperario
                      ? tt("msg_sin_pendientes_avisados", "Todavía no has avisado de ningún trabajo pendiente, o ya están todos hechos.")
                      : _soloMios
                      ? tt("msg_no_hay_pendientes_mios", "No tienes trabajos asignados")
                      : t("msg_no_hay_pendientes")),
                  if (off) TextButton.icon(icon: const Icon(Icons.qr_code), label: Text(t("btn_vincular_pc")), onPressed: _escanearQR)
                ]))
              ]))
            : RefreshIndicator(
              onRefresh: () => _sincronizarTodo(),
              child: ListView.builder(
                physics: const AlwaysScrollableScrollPhysics(),
                itemCount: lista.length + _colaSalida.length,
                itemBuilder: (ctx, i) {
                  if (i < _colaSalida.length) {
                    final cItem = _colaSalida[i];
                    Widget wIcon;
                    if (cItem['imagePath'] != null && File(cItem['imagePath']).existsSync()) {
                      wIcon = Image.file(File(cItem['imagePath']), width: 50, height: 50, fit: BoxFit.cover);
                    } else {
                      wIcon = const Icon(Icons.cloud_upload, color: Colors.green);
                    }
                    return Card(
                      margin: const EdgeInsets.symmetric(horizontal: 8, vertical: 4),
                      color: Colors.green.withOpacity(0.1),
                      child: ListTile(
                        leading: ClipRRect(borderRadius: BorderRadius.circular(4), child: SizedBox(width: 50, height: 50, child: Center(child: wIcon))),
                        title: Text(cItem['titulo'], style: const TextStyle(fontWeight: FontWeight.bold, decoration: TextDecoration.lineThrough)),
                        subtitle: Text(t("estado_listo_esperando_conexion"), style: const TextStyle(color: Colors.green)),
                        onTap: () => _editarColaSalida(i),
                        trailing: IconButton(
                          icon: const Icon(Icons.undo, color: Colors.orange),
                          tooltip: t("tooltip_cancelar_envio"),
                          onPressed: () {
                            setState(() {
                              _listaPC.insert(0, PendientePC(id: cItem['id'], titulo: cItem['titulo'], detalles: cItem['detalles'], prioridad: cItem['prioridad'] ?? 'Media', checklistId: cItem['checklist_id'],
                                  maquinaId: cItem['maquinaIdPendiente'] as int?,
                                  borrador: cItem['eraBorrador'] == true ? {'materiales': cItem['materiales'] ?? [], 'minutos_trabajo': cItem['minutos_trabajo'], 'personas': cItem['personas'] ?? 1, 'tags': cItem['tags'] ?? ''} : null));
                              // El pendiente no tiene foto "de después" ni campo de tags
                              // propio, pero sí recuperamos la foto "de antes" y las tags
                              // que ya tenía (guardadas en cItem al completarlo) para que
                              // deshacer la finalización no las borre sin más.
                              final String idStr = cItem['id'].toString();
                              if (cItem['imagePath'] != null && File(cItem['imagePath']).existsSync()) _fotosLocales[idStr] = cItem['imagePath'];
                              if (cItem['tags'] != null && (cItem['tags'] as String).isNotEmpty) _tagsLocales[idStr] = cItem['tags'];
                              if (cItem['eraBorrador'] == true && cItem['imagePathDespues'] != null && File(cItem['imagePathDespues']).existsSync()) _fotosDespuesLocales[idStr] = cItem['imagePathDespues'];
                              final galeria = listaTextos(cItem['fotosExtra']);
                              if (galeria.isNotEmpty) _galeriaLocales[idStr] = galeria;
                              borrarFirmaLocal(cItem['firmaPath']);   // al deshacer se volverá a firmar
                              _colaSalida.removeAt(i);
                            });
                            _guardarCache();
                          }
                        )
                      )
                    );
                  }
                  final item = lista[i - _colaSalida.length];
                  String? fl = _obtenerRutaFoto(item);
                  String? fs = _obtenerFotoServer(item);
                  String limpio = item.detalles.replaceAll(RegExp(r"\[FOTO.*?:.*?\]"), "").replaceAll(RegExp(r"\[REF:.*?\]"), "").trim();
                  if (limpio.isEmpty) limpio = t("msg_sin_detalles");

                  Widget ico;
                  if (fl != null) ico = Image.file(File(fl), width: 50, height: 50, fit: BoxFit.cover);
                  else if (fs != null) ico = Container(width:50,height:50,color:Colors.blue.withOpacity(0.1),child:const Icon(Icons.cloud_download,color:Colors.blue));
                  else ico = CircleAvatar(backgroundColor: Theme.of(context).colorScheme.secondary.withOpacity(0.2), child: Icon(Icons.build, color: Theme.of(context).colorScheme.secondary));

                  bool ed = _colaEdiciones.any((e) => mismoIdCola(e['id'], item.id));
                  return Card(
                    margin: const EdgeInsets.symmetric(horizontal: 8, vertical: 4),
                    child: ListTile(
                      leading: ClipRRect(borderRadius: BorderRadius.circular(4), child: ico),
                      title: Row(mainAxisSize: MainAxisSize.min, children: [
                        Container(width: 10, height: 10, margin: const EdgeInsets.only(right: 6),
                            decoration: BoxDecoration(color: _colorPrioridad(item.prioridad), shape: BoxShape.circle)),
                        if (item.esBorrador) Container(
          margin: const EdgeInsets.only(right: 6), padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 2),
          decoration: BoxDecoration(color: Colors.deepPurple, borderRadius: BorderRadius.circular(10)),
          child: Text(t("lbl_borrador"), style: const TextStyle(color: Colors.white, fontSize: 11, fontWeight: FontWeight.bold)),
        ),
        Flexible(child: Text("${item.checklistId != null ? '☑️ ' : ''}${item.titulo}", style: const TextStyle(fontWeight: FontWeight.bold))),
                        if (item.checklistId != null) marcaBorradorChecklist(claveBorradorChecklist('pendiente', item.uuid, item.id)),
                      ]),
                      subtitle: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        mainAxisSize: MainAxisSize.min,
                        children: [
                          Text(limpio, maxLines: 2, overflow: TextOverflow.ellipsis),
                          if (item.prioridad == 'Alta' || item.prioridad == 'Crítica')
                            Text(traducirPrioridad(item.prioridad),
                                style: TextStyle(fontSize: 12, color: _colorPrioridad(item.prioridad), fontWeight: FontWeight.bold)),
                          if (item.asignado != null)
                            Padding(
                              padding: const EdgeInsets.only(top: 2),
                              child: Row(children: [
                                Icon(Icons.person, size: 14,
                                    color: item.esMio ? Colors.green : Colors.grey),
                                const SizedBox(width: 4),
                                Text(item.asignado!,
                                    style: TextStyle(
                                        fontSize: 12,
                                        color: item.esMio ? Colors.green : Colors.grey,
                                        fontWeight: item.esMio ? FontWeight.bold : FontWeight.normal)),
                              ]),
                            ),
                        ],
                      ),
                      // Un operario no gestiona pendientes: solo ve los suyos (con la nube si aún no ha llegado)
                      onTap: AuthService.esOperario ? null : () => _abrirGestionar(item),
                      trailing: AuthService.esOperario
                          ? (item.id < 0 ? const Icon(Icons.cloud_upload, color: Colors.orange) : null)
                          : ed ? const Icon(Icons.cloud_upload, color: Colors.orange) : IconButton(icon: const Icon(Icons.delete, color: Colors.grey), onPressed: () => _borrar(item.id))
                    )
                  );
                },
              ),
            ),
          ),
        ],
      ),
      floatingActionButton: Column(mainAxisSize: MainAxisSize.min, children: [
        FloatingActionButton(
          mini: true, heroTag: 'btnSincronizarPendientes', backgroundColor: Colors.blue,
          tooltip: t("btn_sincronizar"),
          child: _cargando
              ? const Padding(padding: EdgeInsets.all(10), child: CircularProgressIndicator(color: Colors.white, strokeWidth: 2))
              : const Icon(Icons.sync, color: Colors.white),
          onPressed: () => _sincronizarTodo(),
        ),
        const SizedBox(height: 10),
        FloatingActionButton.extended(
          heroTag: 'btnAnadirPendiente',
          backgroundColor: Theme.of(context).colorScheme.secondary,
          foregroundColor: Colors.white,
          icon: const Icon(Icons.add_task),
          label: Text(AuthService.esOperario ? tt("btn_avisar_pendiente", "Avisar") : t("lbl_anadir")),
          onPressed: () => Navigator.push(context, MaterialPageRoute(builder: (_) => FormScreen(esCrearPendiente: true, onSave: (r) async {
            final especialidadUuid = await uuidDeEspecialidad(r.especialidadId);   // de la lista de la que se eligió
            if (!mounted) return;
            String ru = DateTime.now().millisecondsSinceEpoch.toString();
            if (r.imagePath != null) setState(() => _fotosLocales[ru] = r.imagePath!);
            if (r.tags.isNotEmpty) setState(() => _tagsLocales[ru] = r.tags);
            String d = "${r.detalles} [REF:$ru]";
            if (r.fotosExtra.isNotEmpty) setState(() => _galeriaLocales[ru] = r.fotosExtra);
            final sedeNueva = sedeElegidaNotifier.value;   // va a la sede elegida (null = la que decida el PC)
            final sedeUuid = SedesCache.uuid(sedeNueva);
            Map<String, dynamic> mapTempNuevo = {if (sedeUuid != null) 'sede_id_uuid': sedeUuid,
                if (especialidadUuid != null) 'especialidad_id_uuid': especialidadUuid,'op': nuevaOperacion(), 'titulo': r.titulo, 'detalles': d, 'tags': r.tags, 'imagePath': r.imagePath, 'prioridad': r.prioridad, 'especialidad_id': r.especialidadId,
                'fotosExtra': r.fotosExtra, 'galeriaClave': ru, 'sede_id': sedeNueva};
            setState(() => _colaNuevos.add(mapTempNuevo));
            setState(() => _listaPC.insert(0, PendientePC(id: -DateTime.now().millisecondsSinceEpoch, titulo: r.titulo, detalles: d, prioridad: r.prioridad, especialidadId: r.especialidadId, sedeId: sedeNueva)));
            _guardarCache();
            _sincronizarTodo(silencioso: true);
            ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(t("msg_pendiente_creado"))));
          }))),
        ),
      ]),
      ),
    );
  }
  void _borrar(int id) async {
    if (await showDialog(context: context, builder: (ctx) => AlertDialog(title: Text(t("lbl_borrar_q")), actions: [TextButton(onPressed: () => Navigator.pop(ctx, false), child: Text(t("btn_no"))), TextButton(onPressed: () => Navigator.pop(ctx, true), child: Text(t("btn_si"), style: const TextStyle(color: Colors.red)))])) != true) return;

    // Si es una reversión de historial aún sin sincronizar, borrarla no debe
    // mandar un "eliminar_pendiente" con un id comodín (el servidor no lo
    // reconoce y el trabajo original se quedaría huérfano como pendiente al
    // sincronizar la reversión). En su lugar, deshacemos la reversión y
    // dejamos el trabajo tal cual estaba en el historial.
    final idxRevertir = _colaRevertir.indexWhere((t) => t['idTemp'] == id);
    if (idxRevertir != -1) {
      final entry = _colaRevertir[idxRevertir];
      final regOriginal = entry['registro'];
      final prefs = await SharedPreferences.getInstance();
      if (regOriginal != null) {
        List<Map<String, dynamic>> cacheHist = [];
        final ch = prefs.getString('historial_cache');
        if (ch != null) { try { cacheHist = List<Map<String, dynamic>>.from(json.decode(ch)); } catch (_) {} }
        cacheHist.removeWhere((c) => c['id'] == regOriginal['id']);
        cacheHist.insert(0, Map<String, dynamic>.from(regOriginal));
        await prefs.setString('historial_cache', json.encode(cacheHist));
      }
      setState(() {
        _colaRevertir.removeAt(idxRevertir);
        _listaPC.removeWhere((p) => p.id == id);
      });
      await _guardarCache();
      datosSincronizadosNotifier.value++;
      return;
    }

    final pendiente = _listaPC.where((p) => p.id == id).firstOrNull;
    final prefs = await SharedPreferences.getInstance();
    // Creado sin conexión (id < 0): el servidor aún no tiene ese id; se borra por `ref` tras el alta. Lo restaurado
    // de la papelera con id temporal va por id: se le pondrá el real al restaurarse.
    final porRef = esTemporalDePapelera(prefs, 'pendiente', id) ? null : entradaBorradoPorRef(id, pendiente?.detalles);
    if (pendiente != null && AuthService.puedeHacerTrabajos) {
      final claves = {refDeDetalles(pendiente.detalles), '$id'}.whereType<String>();
      Map<String, dynamic> de(Map<String, dynamic> m) => {for (final k in claves) if (m.containsKey(k)) k: m[k]};
      await guardarCopiaLocal(prefs, pendiente: pendiente.toJson(), usuario: AuthService.nombre ?? '', extras: {
        'fotos_locales_map': de(_fotosLocales), 'fotos_despues_locales_map': de(_fotosDespuesLocales),
        'tags_locales_map': de(_tagsLocales), 'galeria_locales_map': de(_galeriaLocales),
      });
    }
    if (porRef != null) {
      final ref = porRef['ref'] as String;
      setState(() {
        _listaPC.removeWhere((p) => p.id == id);
        _colaBorradosRef.add(porRef);
        _fotosLocales.remove(ref); _fotosDespuesLocales.remove(ref); _tagsLocales.remove(ref); _galeriaLocales.remove(ref);
      });
    } else {
      await anotarUuidCola('cola_borrados', '$id', pendiente?.uuid);
      setState(() { _listaPC.removeWhere((p) => p.id == id); _colaBorrados.add(id); });
    }
    await _guardarCache();
    if (!mounted || !AuthService.puedeHacerTrabajos) { _sincronizarTodo(silencioso: true); return; }
    // El envío espera a que se cierre el aviso, para que «Deshacer» llegue antes de que salga
    ScaffoldMessenger.of(context).showSnackBar(SnackBar(
      content: Text(t('papelera_msg_movido')),
      duration: const Duration(seconds: 6),
      persist: false,
      action: SnackBarAction(label: t('btn_deshacer'), onPressed: () async {
        final p = await SharedPreferences.getInstance();
        final local = listaPapelera(p, kPapeleraLocal).where((l) => l['id'] == id).firstOrNull;
        if (local == null) return;
        await recuperarLocal(p, local);
        datosSincronizadosNotifier.value++;
      }),
    )).closed.then((_) { if (mounted) _sincronizarTodo(silencioso: true); });
  }
  Future<void> _escanearQR() async {
    final leido = await Navigator.push<String>(context, MaterialPageRoute(builder: (_) => const QRScanScreen()));
    final c = await guardarVinculacion(leido);
    if (c != null) {
      final prefs = await SharedPreferences.getInstance();
      await prefs.setString('pc_ip_url', c);
      setState(() => _urlPC = c);

      showDialog(context: context, barrierDismissible: false, builder: (ctx) => AlertDialog(content: Row(children: [const CircularProgressIndicator(), const SizedBox(width: 20), Text(t("msg_sincronizando_todo"))])));
      await SincronizadorGlobal.sincronizarTodo(c, esperarFotos: false);
      if (mounted) Navigator.pop(context);

      _cargarCache();
    }
  }
}

// ==========================================
// PESTAÑA 3: AVISOS
// ==========================================
class TabAvisos extends StatefulWidget { const TabAvisos({super.key}); @override State<TabAvisos> createState() => _TabAvisosState(); }
class _TabAvisosState extends State<TabAvisos> {
  List<AvisoPC> _avisos = [];
  /// Los de la sede elegida (ver sedes.dart).
  List<AvisoPC> get _avisosVisibles => _avisos.where((a) => enSedeElegida(a.sedeId)).toList();
  void _alCambiarSede() { if (mounted) setState(() {}); }
  List<Map<String, String>> _colaCompletados = [];
  List<String> _colaRestaurar = [];
  bool _cargando = false; String? _urlPC;

  void _alCambiarUrlPC() { if (mounted) setState(() => _urlPC = pcUrlNotifier.value); }
  @override void initState() { super.initState(); _inicializar(); datosSincronizadosNotifier.addListener(_alSincronizar); pcUrlNotifier.addListener(_alCambiarUrlPC); sedeElegidaNotifier.addListener(_alCambiarSede); abrirAvisoNotifier.addListener(_atenderAbrirAviso); }
  void _alSincronizar() { if (mounted) _inicializar(); }
  @override void dispose() { datosSincronizadosNotifier.removeListener(_alSincronizar); pcUrlNotifier.removeListener(_alCambiarUrlPC); sedeElegidaNotifier.removeListener(_alCambiarSede); abrirAvisoNotifier.removeListener(_atenderAbrirAviso); super.dispose(); }
  bool _cacheCargada = false;
  /// Atiende lo que pidió la ficha de una máquina: el mismo flujo que el botón
  /// «Completar» de la lista, o un aviso si no se puede completar / no existe.
  Future<void> _atenderAbrirAviso() async {
    final pedido = abrirAvisoNotifier.value;
    if (pedido == null || !mounted || !_cacheCargada) return;
    abrirAvisoNotifier.value = null;
    final msg = ScaffoldMessenger.of(context);
    final idx = _avisos.indexWhere((x) => x.id == pedido.id);
    if (idx < 0) { msg.showSnackBar(SnackBar(content: Text(t('msg_aviso_no_existe')))); return; }
    final a = _avisos[idx];
    final ev = estadoAvisoConCola(a, completado: _colaCompletados.any((x) => x['id'] == a.id.toString()), restaurar: _colaRestaurar.contains(a.id.toString()));
    if (ev.color == 'red' || ev.color == 'orange') { await _completar(a); return; }
    msg.showSnackBar(SnackBar(content: Text(t('msg_aviso_no_completable').replaceAll('{estado}', ev.estado))));
  }
  Future<void> _inicializar() async {
    final prefs = await SharedPreferences.getInstance();
    setState(() => _urlPC = prefs.getString('pc_ip_url'));

    await _leerColas();

    if (prefs.getString('avisos_cache') != null) {
      try {
        final List<dynamic> d = json.decode(prefs.getString('avisos_cache')!);
        List<AvisoPC> cacheados = d.map((x) => AvisoPC.fromJson(x)).toList();

        // Recalculamos el ciclo de cada aviso con la fecha de hoy del propio
        // móvil (no la del último sincronizado), así siguen apareciendo
        // correctos y disparando notificaciones aunque pasen meses sin
        // conectar con el PC.
        final hoy = DateTime.now();
        final locales = await lecturasLocales();
        for (var a in cacheados) { recalcularAviso(a, hoy, locales); }

        setState(() => _avisos = ordenarAvisosPendientesPrimero(cacheados));
      } catch (e) { /* */ }
    }
    _cacheCargada = true;
    unawaited(_atenderAbrirAviso());
    if (_urlPC != null) _sincronizar();
  }
  Future<void> _leerColas() async {
    final prefs = await SharedPreferences.getInstance();
    // CORRECCIÓN CRÍTICA DE TIPOS
    String? cc = prefs.getString('avisos_cola_completados');
    if (cc != null) {
      List<dynamic> dec = json.decode(cc);
      _colaCompletados = dec.map((e) => Map<String, String>.from(e)).toList();
    }

    String? cr = prefs.getString('avisos_cola_restaurar');
    if (cr != null) _colaRestaurar = List<String>.from(json.decode(cr));
  }
  Future<void> _guardarColas() async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.setString('avisos_cola_completados', json.encode(_colaCompletados));
    await prefs.setString('avisos_cola_restaurar', json.encode(_colaRestaurar));
  }
  Future<void> _sincronizar() => serializarEnvioSinError(_sincronizarEnSerie);
  Future<void> _sincronizarEnSerie() async {
    final prefs = await SharedPreferences.getInstance();
    String? ip = prefs.getString('pc_ip_url'); // Leer IP fresca
    if (ip != null) _urlPC = ip;
    if (_urlPC == null) return;
    if (!mounted) return;
    empezarIntentoPC();
    setState(() => _cargando = true);

    if (await enviarPapelera(_urlPC!)) await _leerColas();
    final espera = idsBloqueados(prefs);
    await sincronizarLecturas(_urlPC!);
    List<String> ro = []; for (var id in _colaRestaurar) { if (esperaRestauracion(espera, 'avisos_cola_restaurar', id)) continue; try { final r = await httpPostAuth(Uri.parse("$esquemaPC://$_urlPC/api/descompletar_aviso"), body: {'id': id, ...await uuidDeCola('avisos_cola_restaurar', id)}, headers: cabeceraOperacion(await opRestaurar(id))).timeout(const Duration(seconds: 5)); if (r.statusCode == 403) { avisarSinPermisoTrabajos(tt('lbl_restaurar_aviso', 'Restaurar aviso'), motivoDeRespuesta(r.body)); ro.add(id); } else if (r.statusCode == 200) ro.add(id); } catch (e) { /* */ } }
    List<Map<String, String>> co = []; for (var item in _colaCompletados) { if (esperaRestauracion(espera, 'avisos_cola_completados', item)) continue; try { final r = await postCompletarAviso(Uri.parse("$esquemaPC://$_urlPC/api/completar_aviso"), item, headers: cabeceraOperacion(item['op']), body: {'id': item['id'], ...camposUuid(item), 'titulo': item['titulo'], 'fecha_custom': item['fecha'], if (item['checklist'] != null) 'checklist': item['checklist']!, if (item['checklist_plantilla'] != null) 'checklist_plantilla': item['checklist_plantilla']!, if (item['materiales'] != null) 'materiales': item['materiales']!, if (item['minutos_trabajo'] != null) 'minutos_trabajo': item['minutos_trabajo']!, if (item['personas'] != null) 'personas': item['personas']!, if (item['lectura'] != null) 'lectura': item['lectura']!, if (item['lectura_uid'] != null) 'lectura_uid': item['lectura_uid']!, if (item['lectura_fecha'] != null) 'lectura_fecha': item['lectura_fecha']!, ...camposContrataEnvio(item)}).timeout(const Duration(seconds: 5)); if (r.statusCode == 403) { avisarSinPermisoTrabajos(item['titulo'] ?? tt('lbl_completar_aviso', 'Completar aviso'), motivoDeRespuesta(r.body)); co.add(item); } else if (r.statusCode == 200) co.add(item); } catch (e) { /* */ } }

    if (ro.isNotEmpty || co.isNotEmpty) {
      setState(() { for (var id in ro) _colaRestaurar.remove(id); for (var item in co) { _colaCompletados.remove(item); borrarFirmaLocal(item['firmaPath']); } });
      if (mounted && envioVigente()) await _guardarColas();

      // --- NUEVO: Descargar el nuevo historial en segundo plano al marcar avisos ---
      try {
        final resH = await httpGetAuth(Uri.parse("$esquemaPC://$_urlPC/api/historial?q=&page=0&limit=$_historialPorPagina")).timeout(const Duration(seconds: 5));
        if (resH.statusCode == 200) {
          final body = json.decode(resH.body);
          final List<dynamic> dH = body is Map ? (body['items'] ?? []) : body;
          List<Map<String, dynamic>> nuevosH = dH.map((i) => mapaHistorialDeApi(i as Map)).toList();
          await cachearFotosHistorial(_urlPC!, nuevosH);
          List<Map<String, dynamic>> cacheH = [];
          final actual = prefs.getString('historial_cache');
          if (actual != null) { try { cacheH = List<Map<String, dynamic>>.from(json.decode(actual)); } catch (_) {} }
          for (var n in nuevosH) { cacheH.removeWhere((c) => c['id'] == n['id']); }
          cacheH = [...nuevosH, ...cacheH];
          await prefs.setString('historial_cache', json.encode(cacheH));
        }
      } catch (_) {}
      // -----------------------------------------------------------------------------
    }
    try {
      final res = await httpGetAuth(Uri.parse("$esquemaPC://$_urlPC/api/avisos")).timeout(const Duration(seconds: 5));
      if (res.statusCode == 200) {
        final List<dynamic> d = json.decode(res.body);
        final lista = d.map((x) => AvisoPC.fromJson(x)).toList();
        // Con las lecturas que el móvil aún no haya podido enviar
        final locales = await lecturasLocales();
        if (locales.isNotEmpty) { final hoy = DateTime.now(); for (var a in lista) { recalcularAviso(a, hoy, locales); } }
        if (!mounted) return;
        setState(() => _avisos = ordenarAvisosPendientesPrimero(lista));
        await prefs.setString('avisos_cache', res.body);
        await superponerRestaurados(prefs);
        final crudos = json.decode(prefs.getString('avisos_cache')!) as List;
        if (crudos.length != lista.length && mounted) {
          final todos = crudos.map((x) => AvisoPC.fromJson(x)).toList();
          for (var a in todos) { recalcularAviso(a, DateTime.now(), locales); }
          setState(() => _avisos = ordenarAvisosPendientesPrimero(todos));
        }
        // Las contratas, para el desplegable al completar
        if (!AuthService.esOperario) unawaited(ContratasCache.sincronizar(_urlPC!));
      }
    } catch (e) { /* */ } finally {
      evaluarNotificacionesAvisos();
      if (mounted) setState(() => _cargando = false);
      if (mounted && certificadoCambiado.value != null) unawaited(mostrarAvisoCertificado(context, () => reescanearVinculacion(context)));
    }
  }
  Future<void> _completar(AvisoPC a) async {
    if (_colaRestaurar.contains(a.id.toString())) { setState(() => _colaRestaurar.remove(a.id.toString())); await _guardarColas(); return; }
    // Con lista de comprobación, rellenarla es la confirmación; si se
    // cancela, el aviso sigue como estaba. Sin conexión funciona igual: la
    // plantilla está guardada en el móvil y lo rellenado va en la cola.
    final claveBorrador = claveBorradorChecklist('aviso', a.uuid, a.id);
    final lista = await rellenarChecklistSiHay(context, a.checklistId, a.titulo, claveBorrador: claveBorrador);
    if (lista == null || !mounted) return;
    // Repuestos usados (opcional): sin lista, con un botón más en la
    // confirmación; con lista, se pregunta al guardarla.
    bool conRepuestos = false;
    // Tiempo trabajado (opcional), en el mismo diálogo: se apunta al acabar
    final tiempoCtrl = TextEditingController();
    int personas = 1;
    // Por contador: lectura en el momento de hacerlo (opcional), en el mismo diálogo
    final lecturaCtrl = TextEditingController();
    final contador = a.contador;
    double? lecturaPrevia;
    if (contador != null) lecturaPrevia = (lecturaActual(contador, await lecturasLocales())?['valor'] as num?)?.toDouble();
    // «Hecho por contrata», con la habitual del aviso ya elegida (con la lista guardada: funciona sin conexión)
    final selector = AuthService.esOperario
        ? (lista: <Map<String, dynamic>>[], habitual: null)
        : contratasAlCompletarAviso(await ContratasCache.obtener(), a.contrataId, a.contrataNombre, a.contrataUuid);
    final contratas = selector.lista;
    final habitual = selector.habitual;
    int? contrataSel = habitual;
    if (!mounted) return;
    Widget campoContrata(StateSetter setSt) => Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.start, children: [
      DropdownButtonFormField<int?>(
        value: contrataSel, isExpanded: true,
        decoration: InputDecoration(labelText: t("contrata_lbl_hecho_por")),
        items: [for (final o in opcionesContrata(lista: contratas, inicialId: habitual, inicialNombre: habitual == null ? null : a.contrataNombre,
            ninguna: t("contrata_ninguna"), plantillaNoDisponible: t("contrata_borrada")))
          DropdownMenuItem<int?>(value: o.valor, child: Text(o.texto, overflow: TextOverflow.ellipsis))],
        onChanged: (v) => setSt(() => contrataSel = v),
      ),
      // Aviso no bloqueante: una contrata con documentos caducados se puede elegir igualmente.
      if (contratas.any((c) => c['id'] == contrataSel && c['caducada'] == true))
        Padding(padding: const EdgeInsets.only(top: 4), child: Text(t("contrata_aviso_caducada"), style: const TextStyle(fontSize: 12, color: Colors.orange))),
    ]);
    Widget campoTiempo(StateSetter setSt) => Column(mainAxisSize: MainAxisSize.min, children: [
      if (contratas.isNotEmpty) ...[campoContrata(setSt), const SizedBox(height: 10)],
      if (contador != null) ...[CampoLecturaContador(controlador: lecturaCtrl, contador: contador, actual: lecturaPrevia), const SizedBox(height: 10)],
      CampoTiempoTrabajo(controlador: tiempoCtrl, personas: personas, alCambiarPersonas: (v) => setSt(() => personas = v), ayudaVacio: t('msg_tiempo_aviso_opcional')),
    ]);
    if (lista.isEmpty) {
      final r = await showDialog<String>(context: context, builder: (ctx) => StatefulBuilder(builder: (ctx, setSt) => AlertDialog(scrollable: true, title: Text(t("lbl_confirmar")),
          content: Column(mainAxisSize: MainAxisSize.min, children: [Text(t("msg_marcar_q").replaceAll('{titulo}', a.titulo)), const SizedBox(height: 10), campoTiempo(setSt)]), actions: [
        TextButton(onPressed: () => Navigator.pop(ctx, 'no'), child: Text(t("btn_no"))),
        if (_urlPC != null) TextButton.icon(icon: const Icon(Icons.build, size: 16), onPressed: () => Navigator.pop(ctx, 'repuestos'), label: Text(t("btn_con_repuestos"))),
        ElevatedButton(style: ElevatedButton.styleFrom(backgroundColor: Colors.green), onPressed: () => Navigator.pop(ctx, 'si'), child: Text(t("btn_si"), style: const TextStyle(color: Colors.white)))])));
      if (r == null || r == 'no') return;
      conRepuestos = r == 'repuestos';
    } else {
      conRepuestos = await showDialog<bool>(context: context, builder: (ctx) => StatefulBuilder(builder: (ctx, setSt) => AlertDialog(
        scrollable: true,
        title: Text(_urlPC != null ? t("lbl_repuestos_usados_q") : t("lbl_tiempo_trabajado")),
        content: campoTiempo(setSt),
        actions: [
          TextButton(onPressed: () => Navigator.pop(ctx, false), child: Text(_urlPC != null ? t("btn_sin_repuestos") : t("btn_si"))),
          if (_urlPC != null) ElevatedButton.icon(icon: const Icon(Icons.build, size: 16), onPressed: () => Navigator.pop(ctx, true), label: Text(t("btn_anadir_material")))]))) == true;
    }
    final minutos = leerDuracion(tiempoCtrl.text);
    final lectura = contador != null ? leerNumero(lecturaCtrl.text) : null;
    List<Map<String, dynamic>> materiales = [];
    if (conRepuestos && mounted) {
      final elegidos = await pedirRepuestosUsados(context, _urlPC!);
      if (elegidos == null) return;   // cancelado: el aviso sigue como estaba
      materiales = elegidos;
    }
    // Firma del cliente si la sede del aviso la pide; cancelar deja el aviso como estaba.
    final firma = await pedirFirmaSiHace(context, a.sedeId);
    if (firma == null || !mounted) return;
    borrarBorradorChecklist(claveBorrador);   // completada: ya no hay lista a medias
    setState(() => _colaCompletados.add({'id': a.id.toString(), if (a.uuid != null) 'uuid': a.uuid!, 'op': nuevaOperacion(), 'titulo': a.titulo, 'fecha': DateTime.now().toString().split(' ')[0], ...camposChecklist(lista),
        if (materiales.isNotEmpty) 'materiales': json.encode(materiales),
        if (minutos != null) 'minutos_trabajo': '$minutos', if (minutos != null) 'personas': '$personas',
        if (lectura != null) ...{'lectura': '$lectura', 'lectura_uid': nuevoUidLectura(), 'lectura_contador': '${contador!['contador_id']}',
          'lectura_fecha': DateTime.now().toIso8601String().substring(0, 19)},
        // Contrata que lo hizo (solo su id, uuid y nombre; el importe y la factura, en el PC o la web)
        ...camposContrataAviso(contrataDelFormulario(sel: contrataSel, inicialId: habitual,
            inicialNombre: habitual == null ? null : a.contrataNombre, inicialUuid: a.contrataUuid, lista: contratas)),
        ...firma.camposCola()})); await _guardarColas(); _sincronizar();
  }
  Future<void> _descompletar(AvisoPC a) async {
    if (_colaCompletados.any((i) => i['id'] == a.id.toString())) { for (final c in _colaCompletados.where((i) => i['id'] == a.id.toString())) { borrarFirmaLocal(c['firmaPath']); } setState(() => _colaCompletados.removeWhere((i) => i['id'] == a.id.toString())); await _guardarColas(); ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(t("msg_deshecho")))); return; }
    if (await showDialog(context: context, builder: (ctx) => AlertDialog(title: Text(t("lbl_desmarcar")), content: Text(t("msg_volver_pendiente")), actions: [TextButton(onPressed: () => Navigator.pop(ctx, false), child: Text(t("btn_cancelar_mayus"))), ElevatedButton(style: ElevatedButton.styleFrom(backgroundColor: Colors.red), onPressed: () => Navigator.pop(ctx, true), child: Text(t("btn_desmarcar_mayus"), style: const TextStyle(color: Colors.white)))])) != true) return;
    await guardarOpRestaurar(a.id.toString(), nuevaOperacion());
    await anotarUuidCola('avisos_cola_restaurar', a.id.toString(), a.uuid);
    setState(() => _colaRestaurar.add(a.id.toString())); await _guardarColas(); _sincronizar();
  }
  @override Widget build(BuildContext context) {
    // Ver comentario del mismo patrón en TabDashboard.build().
    return ValueListenableBuilder<String>(
      valueListenable: idiomaNotifier,
      builder: (context, idiomaActual, _) {
    if (_urlPC == null && _avisos.isEmpty) return Center(child: Text(t("lbl_conecta_pc_sync")));
    int p = _colaCompletados.length + _colaRestaurar.length;
    return Scaffold(
      body: Column(children: [
        if (p > 0) Container(width: double.infinity, color: Colors.orangeAccent, padding: const EdgeInsets.all(8), child: Row(mainAxisAlignment: MainAxisAlignment.center, children: [const Icon(Icons.cloud_upload, color: Colors.white, size: 16), const SizedBox(width: 8), Text(t("msg_cambios_pendientes").replaceAll('{p}', p.toString()), style: const TextStyle(color: Colors.white, fontWeight: FontWeight.bold))])),
          Expanded(child: _avisosVisibles.isEmpty
          ? RefreshIndicator(onRefresh: _sincronizar, child: ListView(children:[SizedBox(height:MediaQuery.of(context).size.height*0.3), Center(child:Text(t("msg_no_hay_avisos")))]))
          : RefreshIndicator(onRefresh: _sincronizar, child: ListView.builder(physics: const AlwaysScrollableScrollPhysics(), padding: const EdgeInsets.all(10), itemCount: _avisosVisibles.length, itemBuilder: (ctx, i) {
            final a = _avisosVisibles[i]; String id = a.id.toString(); bool ec = _colaCompletados.any((x) => x['id'] == id); bool er = _colaRestaurar.contains(id);
            final ev = estadoAvisoConCola(a, completado: ec, restaurar: er); String st = ev.estado; String cl = ev.color;
            Color c = cl == 'red' ? Colors.redAccent : (cl == 'orange' ? Colors.orange : (cl == 'green' ? Colors.green : Colors.blue));
            Widget w; if (cl == 'green') { w = ActionChip(avatar: ec ? const Icon(Icons.undo,size:14,color:Colors.white):const Icon(Icons.close,size:14,color:Colors.white), label: Text(ec?t("btn_deshacer"):t("lbl_desmarcar"),style:const TextStyle(color:Colors.white,fontSize:10)), backgroundColor: c, onPressed: () => _descompletar(a)); } else if (cl == 'red' || cl == 'orange') { w = ElevatedButton.icon(style: ElevatedButton.styleFrom(backgroundColor: Colors.green, foregroundColor: Colors.white, padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 5), visualDensity: VisualDensity.compact), icon: const Icon(Icons.check, size: 16), label: Text(t("btn_completar_min")), onPressed: () => _completar(a)); } else { w = Chip(label: Text(st, style: const TextStyle(color: Colors.white, fontSize: 10)), backgroundColor: c); }
            return Card(elevation: 2, margin: const EdgeInsets.symmetric(vertical: 6), shape: RoundedRectangleBorder(side: BorderSide(color: c.withOpacity(0.3)), borderRadius: BorderRadius.circular(8)), child: ListTile(leading: Container(padding: const EdgeInsets.all(8), decoration: BoxDecoration(color: c.withOpacity(0.1), shape: BoxShape.circle), child: Icon((cl=='red'||cl=='orange')?Icons.warning_amber_rounded:(cl=='green'?Icons.check_circle_outline:(a.contador != null ? Icons.speed : Icons.calendar_month)), color: c, size: 24)), title: Row(children: [Flexible(child: Text("${a.checklistId != null ? '☑️ ' : ''}${a.titulo}", style: const TextStyle(fontWeight: FontWeight.bold))), if (a.checklistId != null) marcaBorradorChecklist(claveBorradorChecklist('aviso', a.uuid, a.id))]), subtitle: conContrataAviso(a, conMaquinaAviso(a, Text((cl=='red'||cl=='orange') ? "$st · ${t('lbl_proxima')}${a.rango}" : "${t('lbl_proxima')}${a.rango}", style: TextStyle(fontSize: 12, color: (cl=='red'||cl=='orange') ? c : null, fontWeight: (cl=='red'||cl=='orange') ? FontWeight.bold : null)))), trailing: w));
          }))),
      ]),
      floatingActionButton: FloatingActionButton(mini: true, backgroundColor: p>0?Colors.white:Colors.blue, child: _cargando ? const Padding(padding:EdgeInsets.all(10),child:CircularProgressIndicator(color:Colors.white,strokeWidth:2)) : Icon(Icons.sync, color: p>0?Colors.orange:Colors.white), onPressed: _sincronizar),
    );
      },
    );
  }
}

// ==========================================
// PESTAÑA 4: HISTORIAL
// ==========================================
class TabHistorial extends StatefulWidget { const TabHistorial({super.key}); @override State<TabHistorial> createState() => _TabHistorialState(); }
class _TabHistorialState extends State<TabHistorial> {
  List<Registro> _registros = []; List<Map<String, dynamic>> _colaEdiciones = [];
  /// Los de la sede elegida (ver sedes.dart).
  List<Registro> get _registrosVisibles => _registros.where((r) => enSedeElegida(r.sedeId)).toList();
  void _alCambiarSede() { if (mounted) setState(() {}); }
  bool _cargando = false; String? _urlPC; final _searchCtrl = TextEditingController();
  static const int _porPagina = 50;
  String _filtroAno = "TODO"; String _filtroMes = "TODO";
  List<String> _aniosLista = ["TODO"];
  Future<void> _actualizarAnios() async {
    final prefs = await SharedPreferences.getInstance();
    Set<String> anios = {DateTime.now().year.toString()};
    final c = prefs.getString('historial_cache');
    if (c != null) {
      try {
        final List<dynamic> d = json.decode(c);
        for (var item in d) {
          String fecha = (item['titulo'] ?? '').toString();
          if (fecha.length >= 4) anios.add(fecha.substring(0, 4));
        }
      } catch (_) {}
    }
    List<String> ordenados = anios.toList()..sort((a, b) => b.compareTo(a));
    if (mounted) setState(() => _aniosLista = ["TODO", ...ordenados]);
  }
  final _scrollCtrl = ScrollController();
  int _pagina = 0; bool _hayMas = true; bool _cargandoMas = false; bool _sinConexion = false;
  void _alCambiarUrlPC() { if (mounted) setState(() => _urlPC = pcUrlNotifier.value); }
  @override void initState() {
    super.initState();
    _inicializarHistorial();
    datosSincronizadosNotifier.addListener(_alSincronizar); pcUrlNotifier.addListener(_alCambiarUrlPC);
    sedeElegidaNotifier.addListener(_alCambiarSede);
    _scrollCtrl.addListener(() {
      if (_scrollCtrl.position.pixels >= _scrollCtrl.position.maxScrollExtent - 400) _cargarMas();
    });
  }
  void _alSincronizar() { if (mounted) _inicializarHistorial(); }
  @override void dispose() { datosSincronizadosNotifier.removeListener(_alSincronizar); pcUrlNotifier.removeListener(_alCambiarUrlPC); sedeElegidaNotifier.removeListener(_alCambiarSede); _scrollCtrl.dispose(); super.dispose(); }
  Future<void> _inicializarHistorial() async {
    await _actualizarAnios();
    final prefs = await SharedPreferences.getInstance();
    setState(() => _urlPC = prefs.getString('pc_ip_url'));
    if (prefs.getString('historial_cola_ediciones') != null) _colaEdiciones = List<Map<String, dynamic>>.from(json.decode(prefs.getString('historial_cola_ediciones')!));
    if (prefs.getString('historial_cache') != null) { try { final List<dynamic> d = json.decode(prefs.getString('historial_cache')!); List<Registro> cargados = d.map((i) => Registro.fromJson(i)).toList(); cargados.sort((a, b) { int cmp = b.titulo.compareTo(a.titulo); return cmp == 0 ? (b.id ?? 0).compareTo(a.id ?? 0) : cmp; }); setState(() { _registros = cargados; _hayMas = false; _sinConexion = _urlPC == null; }); _aplicarCambiosVisuales(); } catch (e) { /* */ } }
    if (_urlPC != null) { _sincronizarCompleto(); }
  }
  Future<void> _sincronizarCompleto() async {
    final prefs = await SharedPreferences.getInstance(); String? ip = prefs.getString('pc_ip_url'); if (ip != null) _urlPC = ip;
    if (_urlPC == null) return;
    await _sincronizarEdiciones(); await _buscar("");
  }
  Future<void> _guardarCola() async { final p = await SharedPreferences.getInstance(); await p.setString('historial_cola_ediciones', json.encode(_colaEdiciones)); }
  void _aplicarCambiosVisuales() {
    for (var e in _colaEdiciones) { int i = _registros.indexWhere((r) => r.id.toString() == e['id']); if (i != -1) { _registros[i] = Registro(id: _registros[i].id, titulo: _registros[i].titulo, detalles: e['detalles'], tags: e['tags'], serverImageName: _registros[i].serverImageName, serverImageNameDespues: _registros[i].serverImageNameDespues, imagePath: e['detalles'] ?? _registros[i].imagePath, imagePathDespues: e['fotoPathDespues'] ?? _registros[i].imagePathDespues, maquinaId: e.containsKey('maquinaId') ? e['maquinaId'] : _registros[i].maquinaId,
        contrataId: e.containsKey('contrata_id') ? e['contrata_id'] as int? : _registros[i].contrataId,
        contrataNombre: e.containsKey('contrata_id') ? e['contrata_nombre'] as String? : _registros[i].contrataNombre,
        contrataUuid: e.containsKey('contrata_id') ? e['contrata_id_uuid'] as String? : _registros[i].contrataUuid,
        serverFotosExtra: e.containsKey('fotosExtraMantener') ? listaTextos(e['fotosExtraMantener']) : _registros[i].serverFotosExtra, fotosExtra: listaTextos(e['fotosExtra']),
        checklist: _registros[i].checklist,
        materiales: e.containsKey('materiales') ? List<Map<String, dynamic>>.from((e['materiales'] as List).map((x) => Map<String, dynamic>.from(x))) : _registros[i].materiales,
        minutosTrabajo: e.containsKey('minutos_trabajo') ? e['minutos_trabajo'] : _registros[i].minutosTrabajo,
        personas: e.containsKey('minutos_trabajo') ? (e['personas'] ?? 1) : _registros[i].personas); } }
  }
  Future<void> _sincronizarEdiciones() => serializarEnvioSinError(_sincronizarEdicionesEnSerie);
  Future<void> _sincronizarEdicionesEnSerie() async {
    if (!mounted || _urlPC == null) return;
    await enviarPapelera(_urlPC!);
    final prefs = await SharedPreferences.getInstance();
    if (prefs.getString('historial_cola_ediciones') != null) _colaEdiciones = List<Map<String, dynamic>>.from(json.decode(prefs.getString('historial_cola_ediciones')!));
    if (_colaEdiciones.isEmpty) return;
    final espera = idsBloqueados(prefs);
    List<Map<String, dynamic>> ok = [];
    for (var e in _colaEdiciones) {
      if (esperaRestauracion(espera, 'historial_cola_ediciones', e)) continue;
      try {
        var req = http.MultipartRequest('POST', Uri.parse("$esquemaPC://$_urlPC/api/editar_historial"));
        req.headers.addAll(AuthService.cabeceras());
        req.headers.addAll(cabeceraOperacion(e['op']));
        req.fields['id'] = e['id']; req.fields['detalles'] = e['detalles']; req.fields['tags'] = e['tags'];
        if (e.containsKey('maquinaId')) req.fields['maquina_id'] = (e['maquinaId'] ?? '').toString();
        req.fields.addAll(camposContrataEnvio(e));   // contrata: solo si el usuario la cambió (vacío = quitarla)
        req.fields.addAll(camposUuid(e));
        if (e['fotoPath'] != null && File(e['fotoPath']).existsSync()) req.files.add(await http.MultipartFile.fromPath('foto', e['fotoPath']));
        if (e['fotoPathDespues'] != null && File(e['fotoPathDespues']).existsSync()) req.files.add(await http.MultipartFile.fromPath('foto_despues', e['fotoPathDespues']));
        if (e.containsKey('fotosExtraMantener')) req.fields['fotos_extra_mantener'] = listaTextos(e['fotosExtraMantener']).join(',');
        if (e.containsKey('materiales')) req.fields['materiales'] = json.encode(e['materiales']);
        if (e.containsKey('minutos_trabajo')) { req.fields['minutos_trabajo'] = '${e['minutos_trabajo'] ?? ''}'; req.fields['personas'] = '${e['personas'] ?? 1}'; }
        for (final fp in listaTextos(e['fotosExtra'])) { if (File(fp).existsSync()) req.files.add(await http.MultipartFile.fromPath('fotos_extra', fp)); }
        final res = await enviarAuth(req);
        if (rechazoDefinitivo(res.statusCode, req.url)) { avisarSinPermisoTrabajos(tt('lbl_editar_historial', 'Editar historial'), motivoDeRespuesta(await res.stream.bytesToString())); ok.add(e); } else if (res.statusCode == 200) ok.add(e);
      } catch (e) { /* */ }
    }
    if (ok.isNotEmpty && mounted && envioVigente()) { setState(() { for (var s in ok) _colaEdiciones.remove(s); }); await _guardarCola(); }
  }
  // Fusiona páginas nuevas en el caché offline persistente ('historial_cache'), sin perder lo ya guardado.
  // Solo se toca ese caché cuando la búsqueda está vacía: así nunca lo "ensuciamos" con resultados filtrados.
  Future<void> _fusionarEnCacheOffline(String q, List<Registro> nuevos, {required bool alPrincipio}) async {
    if (q.isNotEmpty) return;
    final prefs = await SharedPreferences.getInstance();
    List<Map<String, dynamic>> cache = [];
    final actual = prefs.getString('historial_cache');
    if (actual != null) { try { cache = List<Map<String, dynamic>>.from(json.decode(actual)); } catch (_) {} }
    final nuevosJson = nuevos.map((r) => r.toJson()).toList();
    for (var n in nuevosJson) { cache.removeWhere((c) => c['id'] == n['id']); }
    cache = alPrincipio ? [...nuevosJson, ...cache] : [...cache, ...nuevosJson];
    cache.sort((a, b) {
      int cmp = (b['titulo'] ?? '').toString().compareTo((a['titulo'] ?? '').toString());
      return cmp == 0 ? (b['id'] ?? 0).compareTo(a['id'] ?? 0) : cmp;
    });
    await prefs.setString('historial_cache', json.encode(cache));
    _actualizarAnios();
  }
  // Carga TODO lo guardado localmente (todas las páginas ya sincronizadas alguna vez), para poder buscar sin conexión.
  Future<List<Registro>> _cargarCacheOfflineCompleta() async {
    final prefs = await SharedPreferences.getInstance();
    final c = prefs.getString('historial_cache');
    if (c == null) return [];
    try { final List<dynamic> d = json.decode(c); return d.map((i) => Registro.fromJson(i)).toList(); } catch (_) { return []; }
  }
  // Filtra localmente por texto (título/fecha, descripción y tags), igual que hace el servidor.
  List<Registro> _filtrarLocal(List<Registro> lista, String q) {
    String fDate = _filtroAno != "TODO" ? (_filtroMes != "TODO" ? "$_filtroAno-$_filtroMes" : _filtroAno) : "";
    final ql = q.toLowerCase();
    return lista.where((r) {
      bool pTexto = ql.isEmpty || r.detalles.toLowerCase().contains(ql) || r.tags.toLowerCase().contains(ql);
      bool pFecha = fDate.isEmpty || r.titulo.startsWith(fDate);
      return pTexto && pFecha;
    }).toList();
  }
  // Descarga una página del historial (page=0 es la más reciente) y cachea sus fotos localmente.
  Future<List<Registro>> _descargarPagina(String q, int pagina) async {
    String fDate = _filtroAno != "TODO" ? (_filtroMes != "TODO" ? "$_filtroAno-$_filtroMes" : _filtroAno) : "";
    final res = await httpGetAuth(Uri.parse("$esquemaPC://$_urlPC/api/historial?q=$q&mes=$fDate&page=$pagina&limit=$_porPagina")).timeout(const Duration(seconds: 8));
    if (res.statusCode != 200) return [];
    final body = json.decode(res.body);
    final List<dynamic> d = body is Map ? (body['items'] ?? []) : body; // compat por si el servidor es antiguo
    _hayMas = body is Map ? (body['has_more'] ?? false) : false;
    List<Registro> nuevos = d.map((i) => Registro(id: i['id'], titulo: "${i['fecha']}", detalles: i['descripcion'], tags: i['tags'], serverImageName: i['foto'], serverImageNameDespues: i['foto_d'], serverFotosExtra: listaTextos(i['fotos']), imagePath: i['raw_desc'], maquinaId: i['maquina_id'], maquinaNombre: i['maquina_nombre'], sedeId: i['sede_id'], uuid: i['uuid'] as String?, maquinaUuid: i['maquina_id_uuid'] as String?, contrataId: i['contrata_id'] as int?, contrataNombre: i['contrata_nombre'] as String?, contrataUuid: i['contrata_id_uuid'] as String?, serverFirma: i['firma'] as String?, firmaNombre: i['firma_nombre'] as String?, firmaMotivo: i['firma_motivo'] as String?, checklist: i['checklist'] is Map ? Map<String, dynamic>.from(i['checklist']) : null,
        materiales: (i['materiales'] as List? ?? []).map((e) => Map<String, dynamic>.from(e)).toList(),
        minutosTrabajo: i['minutos_trabajo'], personas: i['personas'] ?? 1)).toList();
    final dir = await getApplicationDocumentsDirectory();
    for (var r in nuevos) {
      if (r.serverImageName != null) { final fp = path.join(dir.path, r.serverImageName!); if (!File(fp).existsSync()) { try { var ir = await httpGetAuth(Uri.parse("$esquemaPC://$_urlPC/api/foto/${r.serverImageName}")); if (ir.statusCode == 200) await File(fp).writeAsBytes(ir.bodyBytes); } catch (e) { /* */ } } }
      if (r.serverImageNameDespues != null) { final fp_d = path.join(dir.path, r.serverImageNameDespues!); if (!File(fp_d).existsSync()) { try { var ir_d = await httpGetAuth(Uri.parse("$esquemaPC://$_urlPC/api/foto/${r.serverImageNameDespues}")); if (ir_d.statusCode == 200) await File(fp_d).writeAsBytes(ir_d.bodyBytes); } catch (e) { /* */ } } }
      if (r.serverFotosExtra.isNotEmpty && _urlPC != null) await cachearFotosHistorial(_urlPC!, [{'serverFotosExtra': r.serverFotosExtra}]);
    }
    return nuevos;
  }
  // Recarga desde cero (búsqueda nueva o pull-to-refresh): vuelve a la página 0.
  // Si no hay conexión (o falla la petición) se filtra directamente sobre el caché guardado en el móvil.
  Future<void> _buscar(String q) async {
    final prefs = await SharedPreferences.getInstance(); String? ip = prefs.getString('pc_ip_url'); if (ip != null) _urlPC = ip;
    setState(() => _cargando = true);
    bool ok = false;
    if (_urlPC != null) {
      try {
        _pagina = 0; _hayMas = true;
        final nuevos = await _descargarPagina(q, 0);
        setState(() { _registros = nuevos; _sinConexion = false; });
        _aplicarCambiosVisuales();
        if (!_hayMas && q.isEmpty) {
          // La página 0 contiene TODO el historial: es la verdad completa del
          // servidor, así que sustituimos el caché entero en vez de fusionar.
          // Esto limpia entradas locales obsoletas (p. ej. duplicados de un
          // trabajo ya borrado en el PC) que un simple merge nunca purgaría.
          final prefs = await SharedPreferences.getInstance();
          await prefs.setString('historial_cache', json.encode(nuevos.map((r) => r.toJson()).toList()));
          await superponerRestaurados(prefs);
          _actualizarAnios();
        } else {
          await _fusionarEnCacheOffline(q, nuevos, alPrincipio: true);
          if (q.isEmpty && _urlPC != null) {
            await podarHistorialCache(_urlPC!);
            final quedan = (await _cargarCacheOfflineCompleta()).map((r) => r.id).toSet();
            if (mounted) setState(() => _registros.removeWhere((r) => r.id != null && !quedan.contains(r.id)));
          }
        }
        ok = true;
      } catch (e) { ok = false; }
    }
    if (!ok) {
      // Sin conexión (o PC inalcanzable): buscamos en todo lo que tengamos guardado localmente.
      final completa = await _cargarCacheOfflineCompleta();
      final filtrados = _filtrarLocal(completa, q);
      filtrados.sort((a, b) { int cmp = b.titulo.compareTo(a.titulo); return cmp == 0 ? (b.id ?? 0).compareTo(a.id ?? 0) : cmp; });
      setState(() { _registros = filtrados; _hayMas = false; _sinConexion = true; });
      _aplicarCambiosVisuales();
    }
    if (mounted) setState(() => _cargando = false);
  }
  // Scroll infinito: pide la siguiente página y la añade al final, sin tocar lo ya cargado.
  // Sin conexión no hay "más páginas" que pedir: el filtrado local ya trae todos los resultados de golpe.
  Future<void> _cargarMas() async {
    if (_cargandoMas || !_hayMas || _urlPC == null || _sinConexion) return;
    setState(() => _cargandoMas = true);
    try {
      final siguiente = _pagina + 1;
      final nuevos = await _descargarPagina(_searchCtrl.text, siguiente);
      if (nuevos.isNotEmpty) {
        _pagina = siguiente;
        setState(() => _registros.addAll(nuevos));
        _aplicarCambiosVisuales();
        await _fusionarEnCacheOffline(_searchCtrl.text, nuevos, alPrincipio: false);
      }
    } catch (e) { /* */ } finally { if (mounted) setState(() => _cargandoMas = false); }
  }
  Future<String> _localPath(String f) async { final d = await getApplicationDocumentsDirectory(); return path.join(d.path, f); }
  /// Texto que abre el formulario de edición: el de la edición sin enviar si la hay; si no, la descripción original
  /// (en el historial va en imagePath, raw_desc del PC). Nunca la ruta de una foto del móvil: con cachés antiguas
  /// imagePath podía tener la foto de una edición anterior, y al guardar se subía la ruta como descripción.
  String _descripcionParaEditar(Map<String, dynamic> edicion, Registro r) =>
      descripcionParaEditar(edicion['detalles'] as String?, r.imagePath, r.detalles);
  Widget? _widgetFoto(String? localPath, String? serverName) {
    if (localPath != null && File(localPath).existsSync() && !localPath.contains("[")) {
      return Image.file(File(localPath), width: 50, height: 50, fit: BoxFit.cover);
    }
    if (serverName != null) {
      return FutureBuilder<String>(future: _localPath(serverName), builder: (c, s) {
        if (s.hasData && File(s.data!).existsSync()) return Image.file(File(s.data!), width: 50, height: 50, fit: BoxFit.cover);
        else if (_urlPC != null) return Image.network("$esquemaPC://$_urlPC/api/foto/$serverName", headers: AuthService.cabeceras(), width: 50, height: 50, fit: BoxFit.cover, errorBuilder: (c, e, s) => const Icon(Icons.broken_image, color: Colors.red));
        else return const Icon(Icons.no_photography, color: Colors.grey);
      });
    }
    return null;
  }
  Future<bool> _faltaEnPC(String filename) async {
    try {
      final r = await http.head(Uri.parse("$esquemaPC://$_urlPC/api/foto/$filename"), headers: AuthService.cabeceras()).timeout(const Duration(seconds: 5));
      return r.statusCode != 200;
    } catch (e) { return true; } // si no se puede comprobar, se intenta subir igualmente
  }
  Future<bool> _subirFotoRestaurar(String id, String tipo, String rutaLocal, {String? nombre}) async {
    try {
      var req = http.MultipartRequest('POST', Uri.parse("$esquemaPC://$_urlPC/api/restaurar_foto"));
      req.headers.addAll(AuthService.cabeceras());
      req.fields['id'] = id; req.fields['tipo'] = tipo;
      if (nombre != null) req.fields['nombre'] = nombre;
      final campo = tipo == 'antes' ? 'foto' : (tipo == 'galeria' ? 'foto_galeria' : 'foto_despues');
      req.files.add(await http.MultipartFile.fromPath(campo, rutaLocal));
      final r = await enviarAuth(req);
      if (r.statusCode == 403) { avisarSinPermisoTrabajos(tt('lbl_restaurar_foto', 'Restaurar foto'), motivoDeRespuesta(await r.stream.bytesToString())); return true; }
      return r.statusCode == 200;
    } catch (e) { return false; }
  }
  Future<void> _reenviarFotosAlPC() async {
    if (_urlPC == null) { ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(t("msg_sin_conexion_pc")))); return; }
    setState(() => _cargando = true);
    int enviadas = 0, revisados = 0;
    try {
      final dir = await getApplicationDocumentsDirectory();
      final res = await httpGetAuth(Uri.parse("$esquemaPC://$_urlPC/api/historial_todo")).timeout(const Duration(seconds: 20));
      if (res.statusCode == 200) {
        final List<dynamic> d = json.decode(res.body);
        for (var item in d) {
          revisados++;
          final id = item['id'].toString();
          final String? fotoAntes = item['foto'];
          final String? fotoDespues = item['foto_d'];
          if (fotoAntes != null) {
            final fp = path.join(dir.path, fotoAntes);
            if (File(fp).existsSync() && await _faltaEnPC(fotoAntes)) { if (await _subirFotoRestaurar(id, 'antes', fp)) enviadas++; }
          }
          if (fotoDespues != null) {
            final fpD = path.join(dir.path, fotoDespues);
            if (File(fpD).existsSync() && await _faltaEnPC(fotoDespues)) { if (await _subirFotoRestaurar(id, 'despues', fpD)) enviadas++; }
          }
          for (final n in listaTextos(item['fotos'])) {
            final fpG = path.join(dir.path, n);
            if (File(fpG).existsSync() && await _faltaEnPC(n)) { if (await _subirFotoRestaurar(id, 'galeria', fpG, nombre: n)) enviadas++; }
          }
        }
      }
    } catch (e) { /* */ }
    if (mounted) { setState(() => _cargando = false); ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(t("msg_fotos_reenviadas").replaceAll('{n}', enviadas.toString()).replaceAll('{r}', revisados.toString())))); }
    await _buscar(_searchCtrl.text);
  }
  void _edit(Registro r) async {
    String? lp; String? lpD; var ep = _colaEdiciones.firstWhere((e) => e['id'] == r.id.toString(), orElse: () => {});
    if (ep.isNotEmpty && ep['fotoPath'] != null) lp = ep['fotoPath']; else if (r.serverImageName != null) { final fp = await _localPath(r.serverImageName!); if (File(fp).existsSync()) lp = fp; }
    if (ep.isNotEmpty && ep['fotoPathDespues'] != null) lpD = ep['fotoPathDespues']; else if (r.serverImageNameDespues != null) { final fpD = await _localPath(r.serverImageNameDespues!); if (File(fpD).existsSync()) lpD = fpD; }
    int? maquinaIdInicial = (ep.isNotEmpty && ep.containsKey('maquinaId')) ? ep['maquinaId'] : r.maquinaId;
    await Navigator.push(context, MaterialPageRoute(builder: (_) => FormScreen(urlPC: _urlPC, serverImageName: r.serverImageName, serverImageNameDespues: r.serverImageNameDespues, registroExistente: Registro(id: r.id, titulo: "", detalles: _descripcionParaEditar(ep, r), tags: r.tags, imagePath: lp, imagePathDespues: lpD, maquinaId: maquinaIdInicial, contrataId: r.contrataId, contrataNombre: r.contrataNombre, contrataUuid: r.contrataUuid,
        // Si ya había una edición sin enviar, su colección es la vigente.
        serverFotosExtra: ep.containsKey('fotosExtraMantener') ? listaTextos(ep['fotosExtraMantener']) : r.serverFotosExtra,
        fotosExtra: listaTextos(ep['fotosExtra']),
        materiales: ep.containsKey('materiales') ? List<Map<String, dynamic>>.from((ep['materiales'] as List).map((e) => Map<String, dynamic>.from(e))) : r.materiales,
        minutosTrabajo: ep.containsKey('minutos_trabajo') ? ep['minutos_trabajo'] : r.minutosTrabajo,
        personas: ep.containsKey('minutos_trabajo') ? (ep['personas'] ?? 1) : r.personas,
        serverFirma: r.serverFirma, firmaNombre: r.firmaNombre, firmaMotivo: r.firmaMotivo),
        esHistorial: true, onSave: (re) async {
      Map<String, dynamic> ne = {'id': r.id.toString(), if (r.uuid != null) 'uuid': r.uuid, 'op': nuevaOperacion(), 'detalles': re.detalles, 'tags': re.tags, 'fotoPath': re.imagePath, 'fotoPathDespues': re.imagePathDespues, 'maquinaId': re.maquinaId,
          'fotosExtra': re.fotosExtra, 'fotosExtraMantener': re.serverFotosExtra,
          // Repuestos usados: el PC ajusta el stock por la diferencia
          'materiales': re.materiales,
          'minutos_trabajo': re.minutosTrabajo, 'personas': re.personas,
          // Contrata: solo si el usuario la ha cambiado respecto a lo que hay en el PC (si no, el servidor conserva la suya)
          ...camposContrataEdicion(previa: ep, idActual: r.contrataId, nombreActual: r.contrataNombre,
              idNuevo: re.contrataId, nombreNuevo: re.contrataNombre, uuidNuevo: re.contrataUuid)};
      int i = _colaEdiciones.indexWhere((e) => e['id'] == r.id.toString()); if (i != -1) _colaEdiciones[i] = ne; else _colaEdiciones.add(ne);
      await _guardarCola(); setState(() => _aplicarCambiosVisuales()); _sincronizarEdiciones(); ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(t("msg_guardado"))));
    })));
  }
  Future<void> _revertirAPendiente(Registro r) async {
    if (_urlPC == null) return;
    String aviso = t("msg_revertir_aviso");
    if (r.maquinaId != null) {
      aviso += t("msg_revertir_aviso_maquina");
    }
    final ok = await showDialog<bool>(context: context, builder: (ctx) => AlertDialog(
      title: Text(t("titulo_revertir_pendiente")),
      content: Text(aviso),
      actions: [
        TextButton(onPressed: () => Navigator.pop(ctx, false), child: Text(t("btn_no"))),
        TextButton(onPressed: () => Navigator.pop(ctx, true), child: Text(t("btn_si"))),
      ],
    ));
    if (ok != true || !mounted) return;

    // Offline-first: reconstruimos título/detalles igual que hace el servidor
    // y lo movemos a Pendientes al instante, sin depender de tener conexión.
    // La petición real al PC se encola y la sincroniza la pestaña Pendientes
    // en cuanto haya conexión, igual que el resto de acciones de la app.
    final partes = r.detalles.split("\n");
    final tituloNuevo = partes.first.trim();
    final detallesNuevo = partes.skip(1).join("\n").trim();
    final idTemp = -DateTime.now().millisecondsSinceEpoch;

    final prefs = await SharedPreferences.getInstance();

    List<Map<String, dynamic>> cola = [];
    final cCola = prefs.getString('cola_revertir');
    if (cCola != null) { try { cola = List<Map<String, dynamic>>.from(json.decode(cCola)); } catch (_) {} }
    // Guardamos 'idTemp' (el id del comodín en Pendientes) y el registro original completo:
    // si el usuario completa este mismo trabajo desde Pendientes antes de sincronizar,
    // hace falta poder cancelar esta reversión y restaurar el historial sin duplicar nada.
    cola.add({'id': r.id.toString(), if (r.uuid != null) 'uuid': r.uuid, 'op': nuevaOperacion(), 'titulo': tituloNuevo, 'detalles': detallesNuevo, 'idTemp': idTemp, 'registro': r.toJson()});
    await prefs.setString('cola_revertir', json.encode(cola));

    List<Map<String, dynamic>> pc = [];
    final cPc = prefs.getString('trabajos_pc');
    if (cPc != null) { try { pc = List<Map<String, dynamic>>.from(json.decode(cPc)); } catch (_) {} }
    pc.insert(0, {'id': idTemp, 'titulo': tituloNuevo, 'detalles': detallesNuevo, 'asignado_a': AuthService.usuarioId, 'asignado': AuthService.nombre});
    await prefs.setString('trabajos_pc', json.encode(pc));

    // PendientePC no tiene campo de tags propio: guardamos las que tenía el
    // trabajo original en el mismo canal que usa la pestaña Pendientes
    // (_tagsLocales/'tags_locales_map') para que "Gestionar" las recupere
    // en vez de mostrarlas siempre vacías.
    if (r.tags.isNotEmpty) {
      Map<String, String> tagsMap = {};
      final cTags = prefs.getString('tags_locales_map');
      if (cTags != null) { try { tagsMap = Map<String, String>.from(json.decode(cTags)); } catch (_) {} }
      tagsMap[idTemp.toString()] = r.tags;
      await prefs.setString('tags_locales_map', json.encode(tagsMap));
    }

    setState(() => _registros.removeWhere((x) => x.id == r.id));
    final c = prefs.getString('historial_cache');
    if (c != null) {
      try {
        List<dynamic> d = json.decode(c);
        d.removeWhere((item) => item['id'] == r.id);
        await prefs.setString('historial_cache', json.encode(d));
      } catch (_) {}
    }
    // Y de la caché de su máquina, para que no siga saliendo en la ficha
    final claveMaq = r.maquinaId == null ? null : 'historial_maquina_${r.maquinaId}';
    final cm = claveMaq == null ? null : prefs.getString(claveMaq);
    if (claveMaq != null && cm != null) {
      try {
        final List<dynamic> d = json.decode(cm);
        d.removeWhere((item) => item['id'] == r.id);
        await prefs.setString(claveMaq, json.encode(d));
      } catch (_) {}
    }

    datosSincronizadosNotifier.value++;

    // Si hay conexión con el PC, sincronizamos ya mismo (no hace falta esperar
    // a entrar en la pestaña Pendientes): la pestaña Historial no tiene acceso
    // a las colas de Pendientes, así que usamos el sincronizador global.
    // Si no hay conexión, el cambio se queda guardado en local y se sincroniza
    // solo, como con el resto de acciones de la app.
    if (_urlPC != null) SincronizadorGlobal.sincronizarTodo(_urlPC!);
  }
  @override Widget build(BuildContext context) {
    // Ver comentario del mismo patrón en TabDashboard.build().
    return ValueListenableBuilder<String>(
      valueListenable: idiomaNotifier,
      builder: (context, idiomaActual, _) => Scaffold(
      body: Column(children: [
        if (_colaEdiciones.isNotEmpty) Container(width: double.infinity, color: Colors.orangeAccent, padding: const EdgeInsets.all(8), child: Text(t("msg_pendientes_subir").replaceAll('{n}', _colaEdiciones.length.toString()), textAlign: TextAlign.center, style: const TextStyle(color: Colors.white, fontWeight: FontWeight.bold))),
          if (_sinConexion) Container(width: double.infinity, color: Colors.blueGrey, padding: const EdgeInsets.all(6), child: Text(t("msg_sin_conexion_datos_guardados"), textAlign: TextAlign.center, style: const TextStyle(color: Colors.white, fontSize: 12))),

            const SizedBox(height: 5),
            // Pestañas de Años
            SingleChildScrollView(scrollDirection: Axis.horizontal, child: Row(children: _aniosLista.map((a) => Padding(padding: const EdgeInsets.symmetric(horizontal: 4), child: ChoiceChip(label: Text(a == "TODO" ? t("lbl_todos_los_anos") : a), selected: _filtroAno == a, onSelected: (sel) { if (sel) { setState(() { _filtroAno = a; if (a == "TODO") _filtroMes = "TODO"; }); _buscar(_searchCtrl.text); } }))).toList())),

            // Pestañas de Meses (Solo si hay un año seleccionado)
            if (_filtroAno != "TODO") SingleChildScrollView(scrollDirection: Axis.horizontal, child: Row(children: ["TODO", "01", "02", "03", "04", "05", "06", "07", "08", "09", "10", "11", "12"].asMap().entries.map((e) { List<String> n = [t("mes_todo"), t("mes_01_corto"), t("mes_02_corto"), t("mes_03_corto"), t("mes_04_corto"), t("mes_05_corto"), t("mes_06_corto"), t("mes_07_corto"), t("mes_08_corto"), t("mes_09_corto"), t("mes_10_corto"), t("mes_11_corto"), t("mes_12_corto")]; return Padding(padding: const EdgeInsets.symmetric(horizontal: 4), child: ChoiceChip(label: Text(n[e.key]), selected: _filtroMes == e.value, onSelected: (sel) { if (sel) { setState(() => _filtroMes = e.value); _buscar(_searchCtrl.text); } })); }).toList())),

              Padding(padding: const EdgeInsets.all(8.0), child: TextField(controller: _searchCtrl, decoration: InputDecoration(hintText: t("ph_buscar_historial"), suffixIcon: IconButton(icon: const Icon(Icons.search), onPressed: () => _buscar(_searchCtrl.text)), border: const OutlineInputBorder(), filled: _urlPC == null, fillColor: _urlPC == null ? Colors.red.withOpacity(0.05) : null), onSubmitted: _buscar)),
          Expanded(child: RefreshIndicator(onRefresh: _sincronizarCompleto, child: _registrosVisibles.isEmpty
          ? ListView(children:[SizedBox(height:MediaQuery.of(context).size.height*0.3), Center(child:Text(t("msg_sin_historial")))])
          : ListView.builder(controller: _scrollCtrl, itemCount: _registrosVisibles.length + (_hayMas ? 1 : 0), itemBuilder: (ctx, i) {
            if (i >= _registrosVisibles.length) {
              // Centinela final: dispara la carga de la siguiente página y muestra el indicador.
              WidgetsBinding.instance.addPostFrameCallback((_) => _cargarMas());
              return const Padding(padding: EdgeInsets.symmetric(vertical: 16), child: Center(child: SizedBox(width: 24, height: 24, child: CircularProgressIndicator(strokeWidth: 2))));
            }
            final r = _registrosVisibles[i]; Widget w;
            // En el historial, imagePath guarda la descripción original (raw_desc); la foto nueva de una edición sin enviar está en su cola
            final fotoEdicion = _colaEdiciones.firstWhere((e) => e['id'] == r.id.toString(), orElse: () => {})['fotoPath'] as String?;
            w = _widgetFoto(fotoEdicion ?? r.imagePath, r.serverImageName) ?? _widgetFoto(r.imagePathDespues, r.serverImageNameDespues)
                // Miniatura: la primera foto de la colección que no sea un vídeo.
                ?? (r.fotosExtra.where((f) => !esVideoNombre(f)).isNotEmpty ? _widgetFoto(r.fotosExtra.firstWhere((f) => !esVideoNombre(f)), null) : null)
                ?? (r.serverFotosExtra.where((f) => !esVideoNombre(f)).isNotEmpty ? _widgetFoto(null, r.serverFotosExtra.firstWhere((f) => !esVideoNombre(f))) : null)
                ?? const Icon(Icons.article, color: Colors.blueGrey);
              bool p = _colaEdiciones.any((e) => e['id'] == r.id.toString());
            return Card(color: p ? Colors.orange.withOpacity(0.1) : null, margin: const EdgeInsets.symmetric(horizontal: 8, vertical: 4), child: ListTile(leading: ClipRRect(borderRadius: BorderRadius.circular(4), child: SizedBox(width: 50, height: 50, child: Center(child: w))), title: Text(r.detalles, maxLines: 2, overflow: TextOverflow.ellipsis), subtitle: Column(crossAxisAlignment: CrossAxisAlignment.start, mainAxisSize: MainAxisSize.min, children: [
              Text("${r.titulo} | ${traducirTagsBD(r.tags)}"),
              if (r.maquinaNombre != null && r.maquinaNombre!.isNotEmpty)
                Padding(padding: const EdgeInsets.only(top: 2), child: Row(children: [
                  const Icon(Icons.precision_manufacturing, size: 14, color: Colors.blueGrey),
                  const SizedBox(width: 4),
                  Flexible(child: Text(r.maquinaNombre!, style: const TextStyle(fontSize: 12, color: Colors.blueGrey))),
                ])),
              if (textoContrata(r) != null)
                Padding(padding: const EdgeInsets.only(top: 2), child: Row(children: [
                  const Icon(Icons.engineering, size: 14, color: Colors.blueGrey),
                  const SizedBox(width: 4),
                  Flexible(child: Text(textoContrata(r)!, style: const TextStyle(fontSize: 12, color: Colors.blueGrey))),
                ])),
              filaChecklistHistorial(context, r.checklist, r.detalles.split('\n').first),
              if ((r.minutosTrabajo ?? 0) > 0) Padding(padding: const EdgeInsets.only(top: 3), child: Row(children: [
                const Icon(Icons.timer_outlined, size: 14, color: Colors.blueGrey),
                const SizedBox(width: 4),
                Text(textoDuracion(r.minutosTrabajo) + (r.personas > 1 ? ' × ${r.personas}' : ''), style: const TextStyle(fontSize: 12, color: Colors.blueGrey)),
              ])),
              if (r.materiales.isNotEmpty) Padding(padding: const EdgeInsets.only(top: 3), child: Row(children: [
                const Icon(Icons.build, size: 14, color: Colors.blueGrey),
                const SizedBox(width: 4),
                Flexible(child: Text(r.materiales.map((m) {
                  final c = ((m['cantidad'] ?? 0) as num).toDouble();
                  return "${c == c.roundToDouble() ? c.toInt() : c} ${m['unidad'] ?? ''} ${m['nombre']}".replaceAll('  ', ' ');
                }).join(' · '), style: const TextStyle(fontSize: 12, color: Colors.blueGrey))),
              ])),
            ]), trailing: Icon(p ? Icons.cloud_upload : Icons.edit, size: 20, color: p ? Colors.orange : Colors.blueGrey), onTap: () => _edit(r), onLongPress: p ? null : () => _revertirAPendiente(r)));
          })))
      ]),
      floatingActionButton: Column(mainAxisSize: MainAxisSize.min, children: [
        FloatingActionButton(mini: true, heroTag: 'btnRestaurarFotos', backgroundColor: Colors.deepOrange, tooltip: t("tooltip_reenviar_fotos"), child: const Icon(Icons.cloud_upload, color: Colors.white), onPressed: _cargando ? null : _reenviarFotosAlPC),
        const SizedBox(height: 10),
        FloatingActionButton(mini: true, heroTag: 'btnSincronizar', backgroundColor: Colors.blue, child: _cargando ? const Padding(padding:EdgeInsets.all(10),child:CircularProgressIndicator(color:Colors.white,strokeWidth:2)) : const Icon(Icons.sync, color: Colors.white), onPressed: _sincronizarCompleto),
      ]),
      ),
    );
  }
}

// ==========================================
// FORMULARIO Y QR (COMPACTOS)
// ==========================================
// ==========================================
// FOTOS DE UN TRABAJO (colección y visor a pantalla completa)
// ==========================================

/// Nombres de la colección de fotos guardada en un texto con la marca
/// [FOTOS: a.jpg, b.jpg] (misma marca que usa el PC).
List<String> fotosGaleriaDe(String? texto) {
  final m = RegExp(r"\[FOTOS:\s*(.*?)\]").firstMatch(texto ?? '');
  if (m == null) return [];
  return m.group(1)!.split(',').map((e) => e.trim()).where((e) => e.isNotEmpty).toList();
}

/// Quita de la caché del historial del móvil los trabajos que ya no existen
/// en el PC (borrados allí, p. ej. con "Tiempo máximo de guardado"), y sus
/// fotos descargadas. Sin esto la caché solo crece: las páginas nuevas se
/// fusionan, pero nada se quita. Si no hay conexión no hace nada.
Future<void> podarHistorialCache(String ip) async {
  final Set<int> existentes;
  try {
    final res = await httpGetAuth(Uri.parse("$esquemaPC://$ip/api/historial_todo")).timeout(const Duration(seconds: 10));
    if (res.statusCode != 200) return;
    final d = json.decode(res.body);
    if (d is! List) return;
    existentes = d.map((e) => e['id']).whereType<int>().toSet();
  } catch (_) { return; }
  final prefs = await SharedPreferences.getInstance();
  final raw = prefs.getString('historial_cache');
  if (raw == null) return;
  List<Map<String, dynamic>> cache;
  try { cache = List<Map<String, dynamic>>.from(json.decode(raw)); } catch (_) { return; }
  // Los ids negativos son restauraciones de la papelera aún sin enviar: no se tocan
  final quitar = cache.where((c) => c['id'] is int && c['id'] > 0 && !existentes.contains(c['id'])).toList();
  if (quitar.isEmpty) return;
  final dir = await getApplicationDocumentsDirectory();
  for (final c in quitar) {
    for (final n in <String?>[c['serverImageName'], c['serverImageNameDespues'], ...listaTextos(c['serverFotosExtra'])]) {
      if (n == null) continue;
      try { final f = File(path.join(dir.path, n)); if (f.existsSync()) f.deleteSync(); } catch (_) {}
    }
  }
  cache.removeWhere((c) => quitar.contains(c));
  await prefs.setString('historial_cache', json.encode(cache));
}

/// Quita del mapa persistido de fotos locales de pendientes las que ya ha
/// recibido el PC con un alta o una edición (ver _olvidarGaleriaSubida).
Future<void> olvidarGaleriaSubida(SharedPreferences prefs, List<Map<String, dynamic>> enviados) async {
  final raw = prefs.getString('galeria_locales_map');
  if (raw == null || enviados.isEmpty) return;
  final mapa = (json.decode(raw) as Map).map((k, v) => MapEntry(k.toString(), listaTextos(v)));
  for (final item in enviados) {
    final clave = item['galeriaClave']?.toString();
    if (clave == null || !mapa.containsKey(clave)) continue;
    final subidas = listaTextos(item['fotosExtra']);
    final quedan = mapa[clave]!.where((f) => !subidas.contains(f)).toList();
    if (quedan.isEmpty) { mapa.remove(clave); } else { mapa[clave] = quedan; }
  }
  await prefs.setString('galeria_locales_map', json.encode(mapa));
}

/// Vídeos de la colección de un trabajo. Mismas extensiones que EXTENSIONES_VIDEO del PC
/// (mantpro/nucleo/seguridad.py), que rechaza lo que no cumpla; el tamaño máximo (topes_envio.dart) es algo
/// menor que el del PC para que quepa por MantPro Cloud. La foto de antes y la de después son siempre fotos.
const Set<String> kExtensionesVideo = {'.mp4', '.m4v', '.mov', '.3gp', '.webm'};
const Duration kDuracionMaximaVideo = Duration(seconds: 30);
bool esVideoNombre(String? nombre) =>
    nombre != null && kExtensionesVideo.contains(path.extension(nombre).toLowerCase());

/// Una foto (o vídeo) de un trabajo: un fichero del móvil (recién hecha o ya
/// descargada) o el nombre de una foto que está en el PC.
class FotoTrabajo {
  final String? rutaLocal;
  final String? nombreServidor;
  const FotoTrabajo({this.rutaLocal, this.nombreServidor});
  bool get esVideo => esVideoNombre(rutaLocal ?? nombreServidor);
}

/// Imagen para mostrar una [FotoTrabajo]: primero la copia local (sirve sin
/// conexión) y, si no hay, la del PC por red.
ImageProvider? proveedorFotoTrabajo(FotoTrabajo f, String? dirDocs, String? urlPC) {
  if (f.rutaLocal != null && File(f.rutaLocal!).existsSync()) return FileImage(File(f.rutaLocal!));
  final n = f.nombreServidor;
  if (n != null) {
    if (dirDocs != null) {
      final fp = path.join(dirDocs, n);
      if (File(fp).existsSync()) return FileImage(File(fp));
    }
    if (urlPC != null) return NetworkImage("$esquemaPC://$urlPC/api/foto/$n", headers: AuthService.cabeceras());
  }
  return null;
}

Future<void> abrirVisorFotos(BuildContext context, List<FotoTrabajo> fotos, int inicial, {String? urlPC}) async {
  if (fotos.isEmpty) return;
  final dir = (await getApplicationDocumentsDirectory()).path;
  if (!context.mounted) return;
  await Navigator.push(context, MaterialPageRoute(builder: (_) =>
      PantallaVisorFotos(fotos: fotos, inicial: inicial.clamp(0, fotos.length - 1), dirDocs: dir, urlPC: urlPC)));
}

/// Fotos a pantalla completa: se pasa de una a otra deslizando y se puede
/// ampliar con dos dedos.
class PantallaVisorFotos extends StatefulWidget {
  final List<FotoTrabajo> fotos;
  final int inicial;
  final String? dirDocs, urlPC;
  const PantallaVisorFotos({super.key, required this.fotos, this.inicial = 0, this.dirDocs, this.urlPC});
  @override State<PantallaVisorFotos> createState() => _PantallaVisorFotosState();
}

class _PantallaVisorFotosState extends State<PantallaVisorFotos> {
  late final PageController _ctrl = PageController(initialPage: widget.inicial);
  late int _actual = widget.inicial;
  @override void dispose() { _ctrl.dispose(); super.dispose(); }
  @override Widget build(BuildContext context) {
    return Scaffold(
      backgroundColor: Colors.black,
      appBar: AppBar(backgroundColor: Colors.black, foregroundColor: Colors.white,
          title: Text(widget.fotos.length > 1 ? "${_actual + 1} / ${widget.fotos.length}" : "")),
      body: PageView.builder(
        controller: _ctrl,
        itemCount: widget.fotos.length,
        onPageChanged: (i) => setState(() => _actual = i),
        itemBuilder: (_, i) {
          if (widget.fotos[i].esVideo) {
            return PaginaVideo(foto: widget.fotos[i], dirDocs: widget.dirDocs, urlPC: widget.urlPC);
          }
          final prov = proveedorFotoTrabajo(widget.fotos[i], widget.dirDocs, widget.urlPC);
          if (prov == null) return const Center(child: Icon(Icons.no_photography, color: Colors.white54, size: 64));
          return InteractiveViewer(minScale: 1, maxScale: 5, child: Center(child: Image(image: prov, fit: BoxFit.contain,
              errorBuilder: (_, __, ___) => const Icon(Icons.broken_image, color: Colors.white54, size: 64))));
        },
      ),
    );
  }
}

/// Un vídeo de la colección dentro del visor: se reproduce desde el móvil
/// (sin conexión) y, si solo está en el PC, se descarga primero y se guarda
/// para la próxima vez. Tocar el vídeo lo pausa o lo sigue.
class PaginaVideo extends StatefulWidget {
  final FotoTrabajo foto;
  final String? dirDocs, urlPC;
  const PaginaVideo({super.key, required this.foto, this.dirDocs, this.urlPC});
  @override State<PaginaVideo> createState() => _PaginaVideoState();
}

class _PaginaVideoState extends State<PaginaVideo> {
  VideoPlayerController? _ctrl;
  bool _descargando = false, _error = false;

  @override void initState() { super.initState(); _preparar(); }
  @override void dispose() { _ctrl?.dispose(); super.dispose(); }

  /// Ruta del vídeo en el móvil, descargándolo del PC si hace falta (null si
  /// no está y no se puede bajar ahora).
  Future<String?> _ficheroLocal() async {
    final f = widget.foto;
    if (f.rutaLocal != null && File(f.rutaLocal!).existsSync()) return f.rutaLocal;
    final n = f.nombreServidor;
    if (n == null || widget.dirDocs == null) return null;
    final fp = path.join(widget.dirDocs!, n);
    if (File(fp).existsSync()) return fp;
    if (widget.urlPC == null) return null;
    if (mounted) setState(() => _descargando = true);
    try {
      final r = await httpGetAuth(Uri.parse("$esquemaPC://${widget.urlPC}/api/foto/$n")).timeout(const Duration(minutes: 5));
      if (r.statusCode != 200) return null;
      // Primero a un temporal: un vídeo a medias nunca queda con su nombre.
      final tmp = File('$fp.descargando');
      await tmp.writeAsBytes(r.bodyBytes, flush: true);
      await tmp.rename(fp);
      return fp;
    } catch (_) {
      return null;
    } finally {
      if (mounted) setState(() => _descargando = false);
    }
  }

  Future<void> _preparar() async {
    final fp = await _ficheroLocal();
    if (!mounted) return;
    if (fp == null) { setState(() => _error = true); return; }
    final c = VideoPlayerController.file(File(fp));
    try {
      await c.initialize();
    } catch (_) {
      await c.dispose();
      if (mounted) setState(() => _error = true);
      return;
    }
    if (!mounted) { await c.dispose(); return; }
    setState(() => _ctrl = c);
    await c.play();
  }

  String _mmss(Duration d) => "${d.inMinutes}:${(d.inSeconds % 60).toString().padLeft(2, '0')}";

  @override Widget build(BuildContext context) {
    const blanco = TextStyle(color: Colors.white70);
    if (_error) {
      return Center(child: Padding(padding: const EdgeInsets.all(24), child: Column(mainAxisSize: MainAxisSize.min, children: [
        const Icon(Icons.videocam_off, color: Colors.white54, size: 64),
        const SizedBox(height: 12),
        Text(tt("msg_video_no_disponible", "Este vídeo no está en el móvil y ahora no se puede descargar del PC."),
            textAlign: TextAlign.center, style: blanco),
      ])));
    }
    final c = _ctrl;
    if (c == null) {
      return Center(child: Column(mainAxisSize: MainAxisSize.min, children: [
        const CircularProgressIndicator(color: Colors.white),
        if (_descargando) ...[const SizedBox(height: 12), Text(tt("msg_descargando_video", "Descargando el vídeo…"), style: blanco)],
      ]));
    }
    return Column(children: [
      Expanded(child: Center(child: AspectRatio(
        aspectRatio: c.value.aspectRatio,
        child: GestureDetector(
          onTap: () => c.value.isPlaying ? c.pause() : c.play(),
          child: Stack(alignment: Alignment.center, children: [
            VideoPlayer(c),
            ValueListenableBuilder<VideoPlayerValue>(valueListenable: c, builder: (_, v, __) => v.isPlaying
                ? const SizedBox.shrink()
                : const Icon(Icons.play_circle_fill, color: Colors.white70, size: 72)),
          ]),
        ),
      ))),
      VideoProgressIndicator(c, allowScrubbing: true, padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 8)),
      ValueListenableBuilder<VideoPlayerValue>(valueListenable: c, builder: (_, v, __) => Padding(
        padding: const EdgeInsets.only(bottom: 16),
        child: Row(mainAxisAlignment: MainAxisAlignment.center, children: [
          IconButton(color: Colors.white, iconSize: 36,
              icon: Icon(v.isPlaying ? Icons.pause : Icons.play_arrow),
              onPressed: () => v.isPlaying ? c.pause() : c.play()),
          Text("${_mmss(v.position)} / ${_mmss(v.duration)}", style: blanco),
        ]),
      )),
    ]);
  }
}

/// Fila de miniaturas de la colección de fotos de un trabajo, con botones
/// para añadir (foto o vídeo con la cámara, o varias de la galería) y quitar.
class GaleriaFotosTrabajo extends StatelessWidget {
  final List<FotoTrabajo> fotos;
  final String? dirDocs, urlPC;
  final VoidCallback onCamara, onVideo, onGaleria;
  final void Function(int) onQuitar, onVer;
  const GaleriaFotosTrabajo({super.key, required this.fotos, required this.dirDocs, required this.urlPC,
      required this.onCamara, required this.onVideo, required this.onGaleria, required this.onQuitar, required this.onVer});
  @override Widget build(BuildContext context) {
    return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      Text("${tt("lbl_coleccion_fotos", "Colección de fotos")}${fotos.isEmpty ? "" : " (${fotos.length})"}",
          style: const TextStyle(fontWeight: FontWeight.bold)),
      const SizedBox(height: 6),
      if (fotos.isNotEmpty) SizedBox(height: 96, child: ListView.separated(
        scrollDirection: Axis.horizontal,
        itemCount: fotos.length,
        separatorBuilder: (_, __) => const SizedBox(width: 6),
        itemBuilder: (_, i) {
          final prov = proveedorFotoTrabajo(fotos[i], dirDocs, urlPC);
          return Stack(children: [
            GestureDetector(onTap: () => onVer(i), child: ClipRRect(borderRadius: BorderRadius.circular(6), child: Container(
              width: 96, height: 96, color: fotos[i].esVideo ? Colors.black87 : Colors.grey.withValues(alpha: 0.2),
              child: fotos[i].esVideo ? const Center(child: Icon(Icons.play_circle_fill, color: Colors.white, size: 40))
                  : prov == null ? const Icon(Icons.cloud_download, color: Colors.grey)
                  : Image(image: prov, fit: BoxFit.cover, errorBuilder: (_, __, ___) => const Icon(Icons.broken_image, color: Colors.grey))))),
            Positioned(top: 0, right: 0, child: GestureDetector(onTap: () => onQuitar(i), child: Container(
              decoration: const BoxDecoration(color: Colors.red, shape: BoxShape.circle),
              padding: const EdgeInsets.all(3), child: const Icon(Icons.close, size: 16, color: Colors.white)))),
          ]);
        },
      )),
      const SizedBox(height: 6),
      Wrap(spacing: 8, children: [
        ElevatedButton.icon(icon: const Icon(Icons.camera_alt), label: Text(tt("btn_foto_coleccion_camara", "Hacer foto")), onPressed: onCamara),
        ElevatedButton.icon(icon: const Icon(Icons.videocam), label: Text(tt("btn_video_coleccion_camara", "Grabar vídeo")), onPressed: onVideo),
        ElevatedButton.icon(icon: const Icon(Icons.photo_library), label: Text(tt("btn_fotos_coleccion_galeria", "Elegir de la galería")), onPressed: onGaleria),
      ]),
    ]);
  }
}

class FormScreen extends StatefulWidget { final Function(Registro) onSave; final Function(Registro)? onUpdate; final PendientePC? pendientePC; final Registro? registroExistente; final bool esCrearPendiente, esHistorial; /// false = al terminar no se pide la firma del cliente.
  final bool pedirFirma; /// Contrata con la que se abre al completar un pendiente que viene de revertir un trabajo ({id, nombre, uuid}); manda sobre la del borrador.
  final Map<String, dynamic>? contrataInicial; final String? fotoInicialPath, serverImageName, urlPC, serverImageNameDespues, tagsIniciales; const FormScreen({super.key, required this.onSave, this.onUpdate, this.pendientePC, this.registroExistente, this.esCrearPendiente=false, this.esHistorial=false, this.pedirFirma=true, this.contrataInicial, this.fotoInicialPath, this.serverImageName, this.urlPC, this.serverImageNameDespues, this.tagsIniciales, this.fotosExtraIniciales, this.maquinaInicialId, this.onBorrador, this.fotoDespuesInicialPath}); final List<String>? fotosExtraIniciales;
  /// «Dejar en borrador»: guarda el trabajo a medias como pendiente (ver PendientePC.borrador). Si es null, el botón no sale.
  final Function(Registro)? onBorrador;
  /// Foto «después» guardada en el móvil de un borrador (se muestra al reabrirlo).
  final String? fotoDespuesInicialPath; /// Máquina ya elegida al abrir el formulario (al registrar un trabajo desde la ficha de una máquina escaneada por QR).
  final int? maquinaInicialId; @override State<FormScreen> createState() => _FormScreenState(); }
class _FormScreenState extends State<FormScreen> {
  final _t = TextEditingController(); final _d = TextEditingController(); final _tag = TextEditingController(); String? _img; String? _imgDespues;
  bool _u=false, _e=false, _m=false, _p=false;
  String _prioridad = 'Media';
  /// Una máquina crítica (clase A) propone prioridad Alta al crear un pendiente, mientras no se elija otra a mano.
  bool _prioridadAMano = false;
  Set<int> _maquinasCriticas = {};
  bool get _proponeAlta => widget.esCrearPendiente && !_prioridadAMano && _maquinasCriticas.contains(_maquinaId);
  List<Map<String, dynamic>> _materiales = [];
  final _tiempoCtrl = TextEditingController();   // tiempo trabajado («1:30»)
  int _personas = 1;
  int? _maquinaId;
  int? _especialidadId;
  /// Contratas externas de la lista guardada en el móvil y la elegida: null = ninguna; [kContrataBorrada] = la que
  /// tenía el trabajo y ya no existe en el PC (solo hay nombre); si no, su id. Lo que tenía al abrir se guarda
  /// para devolverlo tal cual si el usuario no lo toca (nunca se manda una contrata vacía sin querer).
  List<Map<String, dynamic>> _contratas = [];
  int? _contrataSel;
  int? _contrataIdInicial;
  String? _contrataNombreInicial, _contrataUuidInicial;
  List<MapEntry<String, int?>> _arbolMaquinas = MaquinasCache.arbol([]);
  List<Map<String, dynamic>> _especialidades = [];
  /// Colección de fotos extra del trabajo (ver GaleriaFotosTrabajo).
  List<FotoTrabajo> _galeria = [];
  String? _dirDocs;
  /// La colección está en todos los formularios: alta de trabajo, crear o
  /// gestionar un pendiente y editar el historial.
  bool get _muestraGaleria => true;
  @override void initState() { super.initState();
    if (widget.registroExistente == null && widget.pendientePC == null) _maquinaId = widget.maquinaInicialId;
    if (widget.pendientePC != null) { _t.text = widget.pendientePC!.titulo; _d.text = widget.pendientePC!.detalles.replaceAll(RegExp(r"\[FOTO:.*?\]"), "").replaceAll(RegExp(r"\[FOTO_DESPUES:.*?\]"), "").replaceAll(RegExp(r"\[REF:.*?\]"), "").trim(); if (widget.fotoInicialPath != null) _img = widget.fotoInicialPath; _prioridad = widget.pendientePC!.prioridad; _especialidadId = widget.pendientePC!.especialidadId;
      // PendientePC no tiene campo de tags propio: las tags elegidas al crear
      // o al guardar un borrador se guardan aparte (ver _tagsLocales) y se
      // pasan aquí como tagsIniciales para no reiniciarlas cada vez que se
      // reabre "Gestionar" sobre el mismo pendiente.
      // Un borrador trae además lo que se dejó a medias: materiales, tiempo y personas.
      final bor = widget.pendientePC!.borrador;
      if (widget.fotoDespuesInicialPath != null) _imgDespues = widget.fotoDespuesInicialPath;
      if (bor != null) {
        _materiales = (bor['materiales'] is List ? bor['materiales'] as List : const []).map((e) => Map<String, dynamic>.from(e as Map)).toList();
        _tiempoCtrl.text = textoEntradaDuracion(bor['minutos_trabajo'] as int?);
        _personas = (bor['personas'] as int?) ?? 1;
        // La contrata que se eligió al dejarlo en borrador (el servidor ya descartó la que dejó de ser contrata)
        _contrataIdInicial = bor['contrata_id'] as int?; _contrataNombreInicial = bor['contrata_nombre'] as String?;
        _contrataUuidInicial = bor['contrata_id_uuid'] as String?;
        _contrataSel = _contrataIdInicial ?? ((_contrataNombreInicial ?? '').isNotEmpty ? kContrataBorrada : null);
      }
      _maquinaId = widget.pendientePC!.maquinaId;
      if (widget.tagsIniciales != null) { final tgs = widget.tagsIniciales!; _u=tgs.contains("Urgente"); _e=tgs.contains("Eléctrico"); _m=tgs.contains("Mecánico"); _p=tgs.contains("Preventivo"); _tag.text = tgs.split(', ').where((x) => x.isNotEmpty && !['Urgente','Eléctrico','Mecánico','Preventivo'].contains(x)).join(', '); }
    }
    if (widget.contrataInicial != null) {
      final ci = widget.contrataInicial!;
      _contrataIdInicial = ci['id'] as int?; _contrataNombreInicial = ci['nombre'] as String?; _contrataUuidInicial = ci['uuid'] as String?;
      _contrataSel = _contrataIdInicial ?? ((_contrataNombreInicial ?? '').isNotEmpty ? kContrataBorrada : null);
    }
    if (widget.registroExistente != null) { final r = widget.registroExistente!; if (r.titulo.isNotEmpty) _t.text = r.titulo; _d.text = r.detalles.replaceAll(RegExp(r"\[FOTO.*?:.*?\]"), "").replaceAll(RegExp(r"\[REF:.*?\]"), "").trim(); if (r.imagePath != null && File(r.imagePath!).existsSync()) _img = r.imagePath; if (r.imagePathDespues != null && File(r.imagePathDespues!).existsSync()) _imgDespues = r.imagePathDespues; _u=r.tags.contains("Urgente"); _e=r.tags.contains("Eléctrico"); _m=r.tags.contains("Mecánico"); _p=r.tags.contains("Preventivo"); _tag.text = r.tags.split(', ').where((t) => !['Urgente','Eléctrico','Mecánico','Preventivo'].contains(t)).join(', '); _materiales = r.materiales.map((e) => Map<String, dynamic>.from(e)).toList(); _tiempoCtrl.text = textoEntradaDuracion(r.minutosTrabajo); _personas = r.personas; _maquinaId = r.maquinaId; _prioridad = r.prioridad;
      _contrataIdInicial = r.contrataId; _contrataNombreInicial = r.contrataNombre; _contrataUuidInicial = r.contrataUuid;
      _contrataSel = r.contrataId ?? ((r.contrataNombre ?? '').isNotEmpty ? kContrataBorrada : null); }
    if (widget.pendientePC != null) {
      // Un pendiente puede traer colección si viene de revertir un trabajo.
      _d.text = _d.text.replaceAll(RegExp(r"\[FOTOS:.*?\]"), "").trim();
      _galeria = [
        ...fotosGaleriaDe(widget.pendientePC!.detalles).map((n) => FotoTrabajo(nombreServidor: n)),
        ...?widget.fotosExtraIniciales?.map((p) => FotoTrabajo(rutaLocal: p)),
      ];
    }
    if (widget.registroExistente != null) {
      final r = widget.registroExistente!;
      _galeria = [
        ...r.serverFotosExtra.map((n) => FotoTrabajo(nombreServidor: n)),
        ...r.fotosExtra.map((p) => FotoTrabajo(rutaLocal: p)),
      ];
    }
    getApplicationDocumentsDirectory().then((d) { if (mounted) setState(() => _dirDocs = d.path); });
    _cargarMaquinas();
    _cargarEspecialidades();
    if (_muestraContrata) _cargarContratas();
  }
  Future<void> _galeriaCamara() async {
    final f = await ImagePicker().pickImage(source: ImageSource.camera, imageQuality: kFotoCalidad, maxWidth: kFotoLadoMax, maxHeight: kFotoLadoMax);
    if (f == null) return;
    await _anadirAGaleria([f]);
  }
  /// Graba un vídeo con la cámara (como mucho [kDuracionMaximaVideo]).
  Future<void> _galeriaVideo() async {
    final f = await ImagePicker().pickVideo(source: ImageSource.camera, maxDuration: kDuracionMaximaVideo);
    if (f == null) return;
    await _anadirAGaleria([f]);
  }
  /// Fotos y vídeos ya hechos, de la galería del móvil.
  Future<void> _galeriaElegir() async {
    final fs = await ImagePicker().pickMultipleMedia(imageQuality: kFotoCalidad, maxWidth: kFotoLadoMax, maxHeight: kFotoLadoMax);
    if (fs.isNotEmpty) await _anadirAGaleria(fs);
  }
  /// Copia las fotos y vídeos a la carpeta de la app (los ficheros del
  /// selector son temporales) y los añade a la colección. No se añade un vídeo
  /// de un formato que el PC no admite, ni lo que pase de los topes de tamaño
  /// (ver topes_envio.dart): se avisa.
  Future<void> _anadirAGaleria(List<XFile> fs) async {
    final d = await getApplicationDocumentsDirectory();
    final ms = DateTime.now().millisecondsSinceEpoch;
    final nuevas = <FotoTrabajo>[];
    final avisos = <String>{};
    var rechazados = 0;
    var actual = _bytesDelEnvio();
    for (var i = 0; i < fs.length; i++) {
      final ext = path.extension(fs[i].path).toLowerCase();
      final esVideo = kExtensionesVideo.contains(ext) || (fs[i].mimeType?.startsWith('video/') ?? false);
      if (esVideo && !kExtensionesVideo.contains(ext)) {
        rechazados++;
        continue;
      }
      final int tamano;
      try {
        tamano = await File(fs[i].path).length();
      } on FileSystemException {
        continue;   // el fichero temporal del selector ya no está: se salta solo ese
      }
      final motivo = motivoRechazoAdjunto(actual, tamano, esVideo: esVideo);
      if (motivo != null) {
        avisos.add(textoRechazoAdjunto(motivo, actual, tamano));
        continue;
      }
      actual += tamano;
      final n = path.join(d.path, esVideo ? 'video_g_${ms}_$i$ext' : 'foto_g_${ms}_$i.jpg');
      await File(fs[i].path).copy(n);
      nuevas.add(FotoTrabajo(rutaLocal: n));
    }
    if (!mounted) return;
    setState(() => _galeria.addAll(nuevas));
    if (rechazados > 0) {
      avisos.add(t("msg_videos_rechazados").replaceAll("{n}", "$rechazados"));
    }
    if (avisos.isNotEmpty) _avisarAdjunto(avisos.join('\n'));
  }
  void _avisarAdjunto(String texto) => ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(texto)));
  /// Bytes de los ficheros que irían en la petición de este trabajo. [sinAntes]/[sinDespues]: sin la foto que
  /// se va a sustituir.
  int _bytesDelEnvio({bool sinAntes = false, bool sinDespues = false}) => bytesDeFicheros([
        if (!sinAntes) _img,
        if (!sinDespues) _imgDespues,
        widget.registroExistente?.firmaPath,
        ..._galeria.map((f) => f.rutaLocal),
      ]);
  /// ¿Cabe la foto [ruta] en el envío? Si no, avisa.
  bool _cabe(String ruta, {bool sinAntes = false, bool sinDespues = false}) {
    final actual = _bytesDelEnvio(sinAntes: sinAntes, sinDespues: sinDespues);
    final tamano = bytesDeFicheros([ruta]);
    final motivo = motivoRechazoAdjunto(actual, tamano);
    if (motivo == null) return true;
    _avisarAdjunto(textoRechazoAdjunto(motivo, actual, tamano));
    return false;
  }
  /// Todas las fotos del trabajo en orden (antes, después y colección), para
  /// el visor a pantalla completa.
  List<FotoTrabajo> get _todasLasFotos => [
    if (_img != null) FotoTrabajo(rutaLocal: _img),
    if (_imgDespues != null) FotoTrabajo(rutaLocal: _imgDespues),
    if (_muestraGaleria) ..._galeria,
  ];
  void _verFoto(int indice) => abrirVisorFotos(context, _todasLasFotos, indice, urlPC: widget.urlPC);
  Future<void> _cargarMaquinas() async {
    if (widget.urlPC != null) await MaquinasCache.sincronizar(widget.urlPC!);
    final planas = await MaquinasCache.obtener();
    if (!mounted) return;
    setState(() {
      _arbolMaquinas = MaquinasCache.arbol(planas);
      _maquinasCriticas = {for (final m in planas) if (claseMaquina(m) == 'A' && m['id'] is int) m['id'] as int};
    });
  }
  /// El selector «Hecho por contrata» solo sale al completar, registrar o editar un trabajo hecho (no al crear
  /// un pendiente) y no a los operarios, que solo avisan.
  bool get _muestraContrata => !widget.esCrearPendiente && !AuthService.esOperario;
  Future<void> _cargarContratas() async {
    // Primero la lista guardada (funciona sin conexión); después, si hay PC, se refresca.
    final guardada = await ContratasCache.obtener();
    if (mounted) setState(() => _contratas = guardada);
    if (widget.urlPC == null) return;
    await ContratasCache.sincronizar(widget.urlPC!);
    final lista = await ContratasCache.obtener();
    if (!mounted) return;
    // La elegida que ya no viene en la lista nueva se conserva como «ya no disponible» (no puede quedar fuera de las opciones).
    setState(() => _contratas = fusionarContratas(_contratas, lista, _contrataSel));
  }
  /// Opciones del selector de contrata (ver opcionesContrata).
  List<DropdownMenuItem<int?>> _opcionesContrata() => [
    for (final o in opcionesContrata(lista: _contratas, inicialId: _contrataIdInicial, inicialNombre: _contrataNombreInicial,
        ninguna: t("contrata_ninguna"), plantillaNoDisponible: t("contrata_borrada")))
      DropdownMenuItem<int?>(value: o.valor, child: Text(o.texto, overflow: TextOverflow.ellipsis)),
  ];
  void _alElegirContrata(int? v) {
    setState(() => _contrataSel = v);
    final c = _contratas.where((x) => x['id'] == v).firstOrNull;
    // Aviso no bloqueante: una contrata con documentos caducados se puede elegir igualmente.
    if (c != null && c['caducada'] == true) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(t("contrata_aviso_caducada"))));
  }
  Future<void> _cargarEspecialidades() async {
    if (widget.urlPC != null) await EspecialidadesCache.sincronizar(widget.urlPC!);
    final lista = await EspecialidadesCache.obtener();
    if (!mounted) return;
    setState(() => _especialidades = lista);
  }
  /// La especialidad solo tiene sentido en los trabajos pendientes (sirve
  /// para que cada técnico vea los suyos), no al registrar un trabajo nuevo
  /// directamente. Al crear un pendiente el propio técnico puede fijarla;
  /// para modificarla en uno ya existente hace falta ser admin (igual que en el PC).
  bool get _muestraEspecialidad => widget.esCrearPendiente || widget.pendientePC != null;
  bool get _puedeEditarEspecialidad => widget.esCrearPendiente || AuthService.esAdmin;
  /// Igual que la especialidad: la prioridad solo sirve para decidir qué
  /// pendiente atacar primero, así que solo tiene sentido al crear/gestionar
  /// un pendiente. Un trabajo nuevo directo (o su edición antes de
  /// sincronizar) no la usa ni la envía al PC.
  bool get _muestraPrioridad => widget.esCrearPendiente || widget.pendientePC != null;
  Future<void> _anadirMaterial() async {
    if (widget.urlPC == null) return;
    final resultado = await showDialog<Map<String, dynamic>>(context: context, builder: (_) => _DialogoSeleccionarMaterial(urlPC: widget.urlPC!, maquinaId: _maquinaId));
    if (resultado != null) setState(() => _materiales.add(resultado));
  }
  /// [borrador] = true es «Dejar en borrador»: mismo guardado que al actualizar, pero por onBorrador y sin completar.
  Future<void> _save(bool end, {bool borrador = false}) async {
    if (_t.text.isEmpty && !widget.esHistorial) return;
    // Terminar un pendiente con lista de comprobación: primero se rellena; si
    // se cancela, se vuelve al formulario sin perder nada.
    Map<String, dynamic>? lista;
    if (end && widget.pendientePC?.checklistId != null) {
      lista = await rellenarChecklistSiHay(context, widget.pendientePC!.checklistId, _t.text,
          claveBorrador: claveBorradorChecklist('pendiente', widget.pendientePC!.uuid, widget.pendientePC!.id));
      if (lista == null || !mounted) return;
    }
    // Firma del cliente al terminar (completar pendiente o registrar trabajo nuevo) si la sede la pide.
    // Un trabajo local que se reedita conserva la que ya tenía. Cancelar = no se completa.
    ResultadoFirma firma = ResultadoFirma(ruta: widget.registroExistente?.firmaPath, nombre: widget.registroExistente?.firmaNombre ?? '', motivo: widget.registroExistente?.firmaMotivo ?? '');
    final cierraTrabajo = end && widget.pedirFirma && !widget.esHistorial && !widget.esCrearPendiente;
    if (cierraTrabajo && firma.ruta == null && firma.motivo.isEmpty) {
      int? sedeFirma;
      if (widget.pendientePC != null) {
        sedeFirma = widget.pendientePC!.sedeId;
      } else {
        sedeFirma = sedeElegidaNotifier.value;
        // Sin sede elegida ni máquina: la principal; si el técnico no la tiene, la primera de sus sedes
        // (misma regla que sedes.para_nuevo del servidor).
        if (sedeFirma == null && SedesCache.lista.isNotEmpty && !SedesCache.lista.any((x) => x['principal'] == true || x['principal'] == 1)) {
          sedeFirma = SedesCache.lista.first['id'] as int?;
        }
        if (_maquinaId != null) {
          final m = (await MaquinasCache.obtener()).where((x) => x['id'] == _maquinaId).firstOrNull;
          if (m != null && m['sede_id'] is int) sedeFirma = m['sede_id'] as int;
        }
      }
      if (!mounted) return;
      final pedida = await pedirFirmaSiHace(context, sedeFirma);
      if (pedida == null || !mounted) return;
      firma = pedida;
    }
    List<String> l=[]; if(_u)l.add("Urgente"); if(_e)l.add("Eléctrico"); if(_m)l.add("Mecánico"); if(_p)l.add("Preventivo"); if(_tag.text.isNotEmpty)l.add(_tag.text.trim());
    String df = _d.text; if (widget.pendientePC != null) { final m = RegExp(r"\[REF:(\d+)\]").firstMatch(widget.pendientePC!.detalles); if (m != null) df += " ${m.group(0)}"; }

    final galeriaServidor = _muestraGaleria
        ? _galeria.where((f) => f.rutaLocal == null && f.nombreServidor != null).map((f) => f.nombreServidor!).toList()
        : <String>[];
    final galeriaLocal = _muestraGaleria ? _galeria.where((f) => f.rutaLocal != null).map((f) => f.rutaLocal!).toList() : <String>[];
    // Las fotos de la colección que ya están en el PC viajan como marca en los
    // detalles (igual que en el PC), para no perderlas al completar o guardar
    // un pendiente. En el historial se mandan aparte (fotos_extra_mantener).
    if (!widget.esHistorial && galeriaServidor.isNotEmpty) df += "\n[FOTOS: ${galeriaServidor.join(', ')}]";
    // La foto «después» que ya tiene el pendiente en el servidor no se pierde al completar o editar.
    if (widget.pendientePC != null) df = conMarcaFotoDespues(df, widget.pendientePC!.detalles, hayFotoNueva: _imgDespues != null);

    // --- CAPTURAR FECHA REAL ---
    String? fechaFinal;
    if (widget.registroExistente?.fecha != null) {
      fechaFinal = widget.registroExistente!.fecha;
    }
    if (end) {
      fechaFinal = DateTime.now().toString().substring(0, 10);
    }
    // ---------------------------

    Registro r = Registro(id: widget.registroExistente?.id, titulo: _t.text, detalles: df, tags: l.join(", "), imagePath: _img, imagePathDespues: _imgDespues, fecha: fechaFinal, maquinaId: _maquinaId, prioridad: _prioridad, materiales: _materiales, especialidadId: _especialidadId, fotosExtra: galeriaLocal, serverFotosExtra: galeriaServidor,
        checklist: (lista != null && lista.isNotEmpty) ? lista : null,
        minutosTrabajo: leerDuracion(_tiempoCtrl.text), personas: _personas,
        firmaPath: firma.ruta, firmaNombre: firma.nombre.isEmpty ? null : firma.nombre, firmaMotivo: firma.motivo.isEmpty ? null : firma.motivo);
    // Contrata: sin tocarla, lo mismo que traía el trabajo; si se elige otra, con su uuid de la lista.
    final ce = contrataDelFormulario(sel: _contrataSel, inicialId: _contrataIdInicial, inicialNombre: _contrataNombreInicial,
        inicialUuid: _contrataUuidInicial, lista: _contratas);
    r.contrataId = ce.id; r.contrataNombre = ce.nombre; r.contrataUuid = ce.uuid;
    if (end && widget.pendientePC != null) {
      borrarBorradorChecklist(claveBorradorChecklist('pendiente', widget.pendientePC!.uuid, widget.pendientePC!.id));
    }
    if (borrador) { widget.onBorrador!(r); Navigator.pop(context); return; }
    if (end) widget.onSave(r); else if (widget.onUpdate != null) widget.onUpdate!(r); else widget.onSave(r);
    if (widget.onUpdate == null || end) Navigator.pop(context);
  }
  /// Abre el editor de dibujo sobre una copia de la foto con nombre nuevo (así viaja como foto nueva aunque fuera
  /// una ya bajada del PC). Devuelve la ruta de la copia si se guarda; si se cancela, la borra y devuelve null.
  Future<String?> _dibujarEn(String? ruta, String prefijo) async {
    if (ruta == null || !File(ruta).existsSync()) return null;
    final d = await getApplicationDocumentsDirectory();
    final copia = File(path.join(d.path, '$prefijo${DateTime.now().millisecondsSinceEpoch}.jpg'));
    await File(ruta).copy(copia.path);
    if (!mounted) return null;
    final ok = await Navigator.push<bool>(context, MaterialPageRoute(builder: (_) => ImageEditorScreen(imageFile: copia)));
    if (ok == true) return copia.path;
    try { await copia.delete(); } catch (_) {}
    return null;
  }
  /// Foto de «antes» o «después»: pregunta si se hace con la cámara o se elige de la galería, la copia a la
  /// carpeta de la app (el fichero del selector es temporal) y devuelve su ruta, o null si se cancela.
  Future<String?> _elegirFotoAntesDespues(String prefijo) async {
    final origen = await showModalBottomSheet<ImageSource>(context: context, builder: (ctx) => SafeArea(child: Column(mainAxisSize: MainAxisSize.min, children: [
      ListTile(leading: const Icon(Icons.camera_alt), title: Text(tt("btn_foto_coleccion_camara", "Hacer foto")), onTap: () => Navigator.pop(ctx, ImageSource.camera)),
      ListTile(leading: const Icon(Icons.photo_library), title: Text(tt("btn_fotos_coleccion_galeria", "Elegir de la galería")), onTap: () => Navigator.pop(ctx, ImageSource.gallery)),
    ])));
    if (origen == null) return null;
    final f = await ImagePicker().pickImage(source: origen, imageQuality: kFotoCalidad, maxWidth: kFotoLadoMax, maxHeight: kFotoLadoMax);
    if (f == null) return null;
    final d = await getApplicationDocumentsDirectory();
    final n = path.join(d.path, '$prefijo${DateTime.now().millisecondsSinceEpoch}.jpg');
    await File(f.path).copy(n);
    return n;
  }
  Future<void> _cam() async { final n = await _elegirFotoAntesDespues('foto_'); if (n != null && mounted && _cabe(n, sinAntes: true)) setState(() => _img = n); }
  Future<void> _down() async { String? sn = widget.serverImageName ?? widget.registroExistente?.serverImageName; if (sn!=null && widget.urlPC!=null) { final d = await getApplicationDocumentsDirectory(); final fp = path.join(d.path, sn); var r = await httpGetAuth(Uri.parse("$esquemaPC://${widget.urlPC}/api/foto/$sn")); if (r.statusCode==200) { await File(fp).writeAsBytes(r.bodyBytes); if (mounted && _cabe(fp, sinAntes: true)) setState(() => _img = fp); } } }
  Future<void> _camDespues() async { final n = await _elegirFotoAntesDespues('foto_d_'); if (n != null && mounted && _cabe(n, sinDespues: true)) setState(() => _imgDespues = n); }
  Future<void> _downDespues() async { String? sn = widget.serverImageNameDespues ?? widget.registroExistente?.serverImageNameDespues; if (sn!=null && widget.urlPC!=null) { final d = await getApplicationDocumentsDirectory(); final fp = path.join(d.path, sn); var r = await httpGetAuth(Uri.parse("$esquemaPC://${widget.urlPC}/api/foto/$sn")); if (r.statusCode==200) { await File(fp).writeAsBytes(r.bodyBytes); if (mounted && _cabe(fp, sinDespues: true)) setState(() => _imgDespues = fp); } } }
  @override Widget build(BuildContext context) {
    return Scaffold(appBar: AppBar(title: Text(widget.esHistorial ? t("lbl_editar") : t("lbl_nuevo"))), body: SingleChildScrollView(padding: const EdgeInsets.all(16), child: Column(children: [
      if(!widget.esHistorial) TextField(controller: _t, decoration: InputDecoration(labelText: t("lbl_titulo"))), const SizedBox(height: 15),
        TextField(controller: _d, maxLines: 5, decoration: InputDecoration(labelText: t("lbl_detalles"))), const SizedBox(height: 15),
        Wrap(spacing: 8, children: [FilterChip(label: Text('🚨 ${t("tag_urgente")}'), selected: _u, onSelected: (v)=>setState(()=>_u=v)), FilterChip(label: Text('⚡ ${t("tag_electrico")}'), selected: _e, onSelected: (v)=>setState(()=>_e=v)), FilterChip(label: Text('⚙️ ${t("tag_mecanico")}'), selected: _m, onSelected: (v)=>setState(()=>_m=v)), FilterChip(label: Text('🛡️ ${t("tag_preventivo")}'), selected: _p, onSelected: (v)=>setState(()=>_p=v))]),
        TextField(controller: _tag, decoration: InputDecoration(labelText: t("lbl_tags_extra"))), const SizedBox(height: 15),
        if (!widget.esHistorial) ...[
          if (_muestraPrioridad) ...[
            DropdownButtonFormField<String>(
              key: ValueKey('prioridad-$_prioridad'),   // para que se vea también la que se propone
              value: _prioridad,
              decoration: InputDecoration(labelText: t("lbl_prioridad")),
              items: const ['Baja', 'Media', 'Alta', 'Crítica']
                  .map((p) => DropdownMenuItem(value: p, child: Text(traducirPrioridad(p))))
                  .toList(),
              onChanged: (v) => setState(() { _prioridad = v ?? 'Media'; _prioridadAMano = true; }),
            ),
            const SizedBox(height: 15),
          ],
          if (_muestraEspecialidad) ...[
            const SizedBox(height: 15),
            DropdownButtonFormField<int?>(
              value: _especialidades.any((e) => e['id'] == _especialidadId) ? _especialidadId : null,
              decoration: InputDecoration(labelText: tt("lbl_especialidad", "Especialidad")),
              isExpanded: true,
              items: [
                DropdownMenuItem<int?>(value: null, child: Text(tt("lbl_sin_especialidad", "Sin especialidad"))),
                ..._especialidades.map((e) => DropdownMenuItem<int?>(value: e['id'] as int?, child: Text(e['nombre']?.toString() ?? ''))),
              ],
              onChanged: _puedeEditarEspecialidad ? (v) => setState(() => _especialidadId = v) : null,
            ),
          ],
          const SizedBox(height: 15),
        ],
        if (!AuthService.esOperario) DropdownButtonFormField<int?>(
          value: _arbolMaquinas.any((e) => e.value == _maquinaId) ? _maquinaId : null,
          decoration: InputDecoration(labelText: t("lbl_maquina")),
          isExpanded: true,
          items: _arbolMaquinas.map((e) => DropdownMenuItem<int?>(value: e.value, child: Text(e.key))).toList(),
          onChanged: (v) => setState(() {
            _maquinaId = v;
            if (widget.esCrearPendiente && !_prioridadAMano) _prioridad = _proponeAlta ? 'Alta' : 'Media';
          }),
        ),
        if (_proponeAlta) Padding(padding: const EdgeInsets.only(top: 6),
            child: Text(t('clase_nota_alta'), style: const TextStyle(color: Colors.grey))),
        if (_muestraContrata) ...[
          const SizedBox(height: 15),
          DropdownButtonFormField<int?>(
            value: _contrataSel,
            decoration: InputDecoration(labelText: t("contrata_lbl_hecho_por")),
            isExpanded: true,
            items: _opcionesContrata(),
            onChanged: _alElegirContrata,
          ),
        ],
        if (!widget.esCrearPendiente) ...[
          const SizedBox(height: 10),
          CampoTiempoTrabajo(controlador: _tiempoCtrl, personas: _personas, alCambiarPersonas: (v) => setState(() => _personas = v)),
        ],
        if (!AuthService.esOperario) ...[
        const SizedBox(height: 15), const Divider(),
        Row(mainAxisAlignment: MainAxisAlignment.spaceBetween, children: [
          Text(t("lbl_materiales_usados"), style: const TextStyle(fontWeight: FontWeight.bold)),
          if (widget.urlPC != null) TextButton.icon(icon: const Icon(Icons.add), label: Text(t("btn_anadir_material")), onPressed: _anadirMaterial),
        ]),
        if (_materiales.isEmpty)
          Padding(padding: const EdgeInsets.symmetric(vertical: 4), child: Align(alignment: Alignment.centerLeft, child: Text(t("msg_sin_materiales"), style: const TextStyle(color: Colors.grey))))
        else Column(children: _materiales.asMap().entries.map((e) => ListTile(
          dense: true, contentPadding: EdgeInsets.zero,
          leading: const Icon(Icons.inventory_2_outlined),
          title: Text(e.value['nombre']?.toString() ?? ''),
          subtitle: materialHuerfano(e.value)
              ? Text('⚠ ${t("msg_material_no_existe")}', style: const TextStyle(color: Colors.orange))
              : Text('${e.value['cantidad']} ${e.value['unidad'] ?? ''}'.trim()),
          trailing: IconButton(icon: const Icon(Icons.delete, color: Colors.red), onPressed: () => setState(() => _materiales.removeAt(e.key))),
        )).toList()),
        ],
        const SizedBox(height: 15), const Divider(),
        Row(
          children: [
            Expanded(child: Column(children: [
              Text(t("lbl_antes"), style: const TextStyle(fontWeight: FontWeight.bold)),
              if (_img != null) ...[GestureDetector(onTap: () => _verFoto(0), child: SizedBox(height: 150, child: Image.file(File(_img!)))), Row(mainAxisAlignment: MainAxisAlignment.center, children: [IconButton(icon: const Icon(Icons.brush, color: Colors.orange), tooltip: t("btn_dibujar"), onPressed: () async { final n = await _dibujarEn(_img, "foto_"); if (n != null && mounted && _cabe(n, sinAntes: true)) setState(() => _img = n); }), TextButton.icon(icon: const Icon(Icons.delete, color: Colors.red), label: const Text("X", style: TextStyle(color: Colors.red)), onPressed: () => setState(() => _img = null))])]
                else ...[
                  if (widget.serverImageName != null || widget.registroExistente?.serverImageName != null) ElevatedButton.icon(icon: const Icon(Icons.cloud_download), label: Text(t("btn_bajar")), onPressed: _down),
                    ElevatedButton.icon(icon: const Icon(Icons.camera_alt), label: Text(t("btn_foto_camara")), onPressed: _cam)
                ]
            ])),
            Expanded(child: Column(children: [
              Text(t("lbl_despues"), style: const TextStyle(fontWeight: FontWeight.bold)),
              if (_imgDespues != null) ...[GestureDetector(onTap: () => _verFoto(_img != null ? 1 : 0), child: SizedBox(height: 150, child: Image.file(File(_imgDespues!)))), Row(mainAxisAlignment: MainAxisAlignment.center, children: [IconButton(icon: const Icon(Icons.brush, color: Colors.orange), tooltip: t("btn_dibujar"), onPressed: () async { final n = await _dibujarEn(_imgDespues, "foto_d_"); if (n != null && mounted && _cabe(n, sinDespues: true)) setState(() => _imgDespues = n); }), TextButton.icon(icon: const Icon(Icons.delete, color: Colors.red), label: const Text("X", style: TextStyle(color: Colors.red)), onPressed: () => setState(() => _imgDespues = null))])]
                else ...[
                  if (widget.serverImageNameDespues != null || widget.registroExistente?.serverImageNameDespues != null) ElevatedButton.icon(icon: const Icon(Icons.cloud_download), label: Text(t("btn_bajar")), onPressed: _downDespues),
                    ElevatedButton.icon(icon: const Icon(Icons.camera_alt), label: Text(t("btn_foto_camara")), onPressed: _camDespues)
                ]
            ])),
          ],
        ),
        if (_muestraGaleria) ...[
          const SizedBox(height: 15),
          GaleriaFotosTrabajo(
            fotos: _galeria, dirDocs: _dirDocs, urlPC: widget.urlPC,
            onCamara: _galeriaCamara, onVideo: _galeriaVideo, onGaleria: _galeriaElegir,
            onQuitar: (i) => setState(() => _galeria.removeAt(i)),
            onVer: (i) => _verFoto((_img != null ? 1 : 0) + (_imgDespues != null ? 1 : 0) + i),
          ),
        ],
        const SizedBox(height: 20),
        if (widget.registroExistente != null && FirmaTrabajoVista.hay(widget.registroExistente!.firmaPath, widget.registroExistente!.serverFirma, widget.registroExistente!.firmaNombre, widget.registroExistente!.firmaMotivo))
          FirmaTrabajoVista(rutaLocal: widget.registroExistente!.firmaPath, nombreServidor: widget.registroExistente!.serverFirma,
              firmante: widget.registroExistente!.firmaNombre, motivo: widget.registroExistente!.firmaMotivo, urlPC: widget.urlPC),
        if (widget.onBorrador != null && !widget.esCrearPendiente && !widget.esHistorial && !AuthService.esOperario) ...[
          OutlinedButton.icon(
            style: OutlinedButton.styleFrom(minimumSize: const Size.fromHeight(46)),
            icon: const Icon(Icons.drafts_outlined), label: Text(t("btn_dejar_borrador")),
            onPressed: () => _save(false, borrador: true)),
          const SizedBox(height: 10),
        ],
        if (widget.pendientePC != null) Row(children: [Expanded(child: ElevatedButton(onPressed: ()=>_save(false), child: Text(t("btn_actualizar")))), const SizedBox(width: 10), Expanded(child: ElevatedButton(style: ElevatedButton.styleFrom(backgroundColor: Colors.green), onPressed: ()=>_save(true), child: Text(t("btn_terminar"))))])
          else ElevatedButton(style: ElevatedButton.styleFrom(minimumSize: const Size.fromHeight(50)), onPressed: ()=>_save(true), child: Text(t("btn_guardar_form")))
    ])));
  }
}
/// Lista de repuestos usados al completar un aviso (sin conexión también: el
/// selector usa la copia del almacén guardada en el móvil). Devuelve la
/// lista, o null si se cancela.
Future<List<Map<String, dynamic>>?> pedirRepuestosUsados(BuildContext context, String urlPC) async {
  final elegidos = <Map<String, dynamic>>[];
  return showDialog<List<Map<String, dynamic>>>(context: context, barrierDismissible: false, builder: (ctx) => StatefulBuilder(
    builder: (ctx, setSt) => AlertDialog(
      title: Text(t("lbl_materiales_usados")),
      content: SizedBox(width: double.maxFinite, child: Column(mainAxisSize: MainAxisSize.min, children: [
        if (elegidos.isEmpty) Text(t("msg_sin_materiales"), style: const TextStyle(color: Colors.grey)),
        for (var i = 0; i < elegidos.length; i++) ListTile(dense: true, contentPadding: EdgeInsets.zero,
          leading: const Icon(Icons.build, size: 18),
          title: Text(elegidos[i]['nombre']?.toString() ?? ''),
          subtitle: Text('${elegidos[i]['cantidad']} ${elegidos[i]['unidad'] ?? ''}'.trim()),
          trailing: IconButton(icon: const Icon(Icons.delete, color: Colors.red), onPressed: () => setSt(() => elegidos.removeAt(i)))),
        Align(alignment: Alignment.centerLeft, child: TextButton.icon(icon: const Icon(Icons.add), label: Text(t("btn_anadir_material")), onPressed: () async {
          final r = await showDialog<Map<String, dynamic>>(context: ctx, builder: (_) => _DialogoSeleccionarMaterial(urlPC: urlPC));
          if (r != null) setSt(() => elegidos.add(r));
        })),
      ])),
      actions: [
        TextButton(onPressed: () => Navigator.pop(ctx, null), child: Text(t("btn_cancelar"))),
        ElevatedButton(style: ElevatedButton.styleFrom(backgroundColor: Colors.green), onPressed: () => Navigator.pop(ctx, elegidos),
            child: Text(t("btn_si"), style: const TextStyle(color: Colors.white))),
      ],
    ),
  ));
}

/// Diálogo para buscar un material del almacén y fijar la cantidad usada.
/// Devuelve un mapa {material_id, nombre, unidad, cantidad} al cerrarse, o
/// null si se cancela.
class _DialogoSeleccionarMaterial extends StatefulWidget {
  final String urlPC;
  /// Máquina del trabajo: sus repuestos salen primero (🔩), con su cantidad montada.
  final int? maquinaId;
  const _DialogoSeleccionarMaterial({required this.urlPC, this.maquinaId});
  @override
  State<_DialogoSeleccionarMaterial> createState() => _DialogoSeleccionarMaterialState();
}
class _DialogoSeleccionarMaterialState extends State<_DialogoSeleccionarMaterial> {
  static const _claveCache = 'stock_materiales_cache_busqueda';
  final _buscarCtrl = TextEditingController();
  List<Map<String, dynamic>> _resultados = [];
  List<Map<String, dynamic>> _todosCache = [];
  Map<String, dynamic>? _seleccionado;
  final _cantidadCtrl = TextEditingController(text: '1');
  bool _buscando = false;
  bool _sinConexion = false;
  Map<int, double> _montados = {};   // material_id -> cantidad montada en la máquina

  /// Los repuestos de la máquina del trabajo, primero.
  void _ordenarMontadosPrimero() {
    if (_montados.isEmpty) return;
    final primero = _resultados.where((m) => _montados.containsKey(m['id'])).toList();
    final resto = _resultados.where((m) => !_montados.containsKey(m['id'])).toList();
    _resultados = [...primero, ...resto];
  }

  /// Filtra localmente la caché de materiales cuando no hay conexión con el
  /// PC, igual que hace el servidor (nombre, código o descripción).
  List<Map<String, dynamic>> _filtrarCache(String q) {
    if (q.isEmpty) return _todosCache;
    final ql = q.toLowerCase();
    return _todosCache.where((m) =>
        (m['nombre']?.toString().toLowerCase().contains(ql) ?? false) ||
        (m['codigo']?.toString().toLowerCase().contains(ql) ?? false) ||
        (m['descripcion']?.toString().toLowerCase().contains(ql) ?? false)).toList();
  }

  Future<void> _buscar(String q) async {
    setState(() => _buscando = true);
    bool ok = false;
    try {
      final res = await httpGetAuth(Uri.parse("$esquemaPC://${widget.urlPC}/api/stock/materiales?almacen=todos&q=${Uri.encodeQueryComponent(q)}")).timeout(const Duration(seconds: 5));
      if (res.statusCode == 200) {
        final data = json.decode(res.body);
        _resultados = List<Map<String, dynamic>>.from(data['materiales'] ?? []);
        ok = true;
        _sinConexion = false;
        if (q.isEmpty) {
          _todosCache = _resultados;
          final prefs = await SharedPreferences.getInstance();
          await prefs.setString(_claveCache, json.encode(_todosCache));
        }
      }
    } catch (_) {}
    if (!ok) {
      if (_todosCache.isEmpty) {
        final prefs = await SharedPreferences.getInstance();
        final guardado = prefs.getString(_claveCache);
        if (guardado != null) { try { _todosCache = List<Map<String, dynamic>>.from(json.decode(guardado)); } catch (_) {} }
      }
      _resultados = _filtrarCache(q);
      _sinConexion = true;
    }
    _ordenarMontadosPrimero();
    if (mounted) setState(() => _buscando = false);
  }

  @override
  void initState() {
    super.initState();
    if (widget.maquinaId != null) {
      RepuestosCache.deMaquina(widget.maquinaId!).then((lista) {
        _montados = {for (final r in lista) if (r['material_id'] is int) r['material_id'] as int: ((r['cantidad'] ?? 1) as num).toDouble()};
        if (mounted) setState(_ordenarMontadosPrimero);
      });
    }
    _buscar('');
  }

  @override
  Widget build(BuildContext context) {
    if (_seleccionado != null) {
      return AlertDialog(
        title: Text(_seleccionado!['nombre']?.toString() ?? ''),
        content: TextField(
          controller: _cantidadCtrl,
          autofocus: true,
          keyboardType: const TextInputType.numberWithOptions(decimal: true),
          decoration: InputDecoration(labelText: t("lbl_cantidad"), suffixText: _seleccionado!['unidad']?.toString() ?? ''),
        ),
        actions: [
          TextButton(onPressed: () => setState(() => _seleccionado = null), child: const Text('←')),
          ElevatedButton(
            onPressed: () {
              final cantidad = double.tryParse(_cantidadCtrl.text.replaceAll(',', '.')) ?? 0;
              if (cantidad <= 0) return;
              Navigator.pop(context, {
                'material_id': _seleccionado!['id'],
                if (_seleccionado!['uuid'] != null) 'material_uuid': _seleccionado!['uuid'],
                'nombre': _seleccionado!['nombre'],
                'unidad': _seleccionado!['unidad'],
                'cantidad': cantidad,
              });
            },
            child: Text(t("btn_anadir_material")),
          ),
        ],
      );
    }
    return AlertDialog(
      title: TextField(
        controller: _buscarCtrl,
        autofocus: true,
        decoration: InputDecoration(hintText: t("hint_buscar_material"), prefixIcon: const Icon(Icons.search)),
        onChanged: _buscar,
      ),
      content: SizedBox(
        width: double.maxFinite,
        height: 300,
        child: Column(children: [
          if (_sinConexion) Padding(padding: const EdgeInsets.only(bottom: 6), child: Text(t("msg_material_sin_conexion"), style: const TextStyle(color: Colors.orange, fontSize: 12))),
          Expanded(child: _buscando
              ? const Center(child: CircularProgressIndicator())
              : _resultados.isEmpty
                  ? Center(child: Text(t("msg_sin_resultados_material"), style: const TextStyle(color: Colors.grey)))
                  : ListView.builder(
                      itemCount: _resultados.length,
                      itemBuilder: (_, i) {
                        final m = _resultados[i];
                        final montado = _montados[m['id']];
                        return ListTile(
                          leading: Icon(montado != null ? Icons.build : Icons.inventory_2_outlined, color: montado != null ? Colors.blueGrey : null),
                          title: Text(m['nombre']?.toString() ?? ''),
                          subtitle: Text('${m['stock_actual']} ${m['unidad'] ?? ''}'.trim() +
                              (montado != null ? ' · ${t("lbl_repuesto_de_maquina")}' : '')),
                          onTap: () => setState(() {
                            _seleccionado = m;
                            if (montado != null) _cantidadCtrl.text = montado == montado.roundToDouble() ? montado.toInt().toString() : montado.toString();
                          }),
                        );
                      },
                    )),
        ]),
      ),
      actions: [TextButton(onPressed: () => Navigator.pop(context), child: Text(t("btn_cancelar_mayus")))],
    );
  }
}

class QRScanScreen extends StatefulWidget {
  /// Si es true, también acepta una etiqueta NFC acercada al móvil (solo al escanear máquinas).
  final bool aceptaNfc;
  const QRScanScreen({super.key, this.aceptaNfc = false});
  @override State<QRScanScreen> createState() => _QRScanScreenState();
}
class _QRScanScreenState extends State<QRScanScreen> {
  bool _s = false;
  bool _hayNfc = false;
  bool Function(String)? _miCapturador;
  bool Function(String)? _capturadorAnterior;
  @override void initState() {
    super.initState();
    if (widget.aceptaNfc) {
      _miCapturador = (texto) {
        if (!_s && mounted) { _s = true; Navigator.pop(context, texto); }
        return true;
      };
      _capturadorAnterior = Nfc.capturador;
      Nfc.capturador = _miCapturador;
      Nfc.estado().then((e) { if (mounted && e == 'si') setState(() => _hayNfc = true); });
    }
  }
  @override void dispose() {
    if (_miCapturador != null && identical(Nfc.capturador, _miCapturador)) Nfc.capturador = _capturadorAnterior;
    _camara.dispose();
    super.dispose();
  }
  // Un único controlador y un árbol que no cambia de forma: si el visor se recreaba al
  // aparecer el texto del NFC (body: cámara → Stack), la vista previa seguía pero ya no
  // se analizaban los fotogramas y no se leía ningún QR.
  final MobileScannerController _camara = MobileScannerController();
  @override Widget build(BuildContext context) {
    final camara = MobileScanner(controller: _camara, onDetect: (c) { if (!_s && c.barcodes.isNotEmpty && c.barcodes.first.rawValue!=null) { setState(()=>_s=true); Navigator.pop(context, c.barcodes.first.rawValue!); } });
    return Scaffold(appBar: AppBar(title: Text(t("title_qr"))), body: Stack(children: [
            Positioned.fill(child: camara),
            if (_hayNfc) Positioned(left: 0, right: 0, bottom: 0, child: Container(
              color: Colors.black54,
              padding: const EdgeInsets.all(12),
              child: SafeArea(top: false, child: Row(mainAxisAlignment: MainAxisAlignment.center, children: [
                const Icon(Icons.nfc, color: Colors.white),
                const SizedBox(width: 8),
                Flexible(child: Text(tt('msg_qr_o_nfc', 'También puedes acercar el móvil a la etiqueta NFC'), style: const TextStyle(color: Colors.white))),
              ])),
            )),
          ]));
  }
}
class ImageEditorScreen extends StatefulWidget { final File imageFile; const ImageEditorScreen({super.key, required this.imageFile}); @override State<ImageEditorScreen> createState() => _ImageEditorScreenState(); }
class _ImageEditorScreenState extends State<ImageEditorScreen> {
  final _c = ImagePainterController(color: Colors.red, strokeWidth: 4.0, mode: PaintMode.freeStyle); bool _g = false;
  @override void initState() { super.initState(); SystemChrome.setPreferredOrientations([DeviceOrientation.portraitUp]); }
  @override void dispose() { SystemChrome.setPreferredOrientations([DeviceOrientation.portraitUp, DeviceOrientation.portraitDown, DeviceOrientation.landscapeLeft, DeviceOrientation.landscapeRight]); super.dispose(); }
  @override Widget build(BuildContext context) { return WillPopScope(onWillPop: () async => !_g, child: Scaffold(backgroundColor: Colors.black, appBar: AppBar(actions: [IconButton(icon: const Icon(Icons.check), onPressed: () async { setState(()=>_g=true); final b = await _c.exportImage(); if (b!=null) { await widget.imageFile.writeAsBytes(await fotoDibujadaAJpeg(b)); if (mounted) Navigator.pop(context, true); } setState(()=>_g=false); })]), body: ImagePainter.file(widget.imageFile, controller: _c, scalable: true))); }
}

class SincronizadorGlobal {
  /// Hora de la última sincronización completa (con descarga) terminada con éxito.
  static DateTime? _ultimaCompletaOk;
  static bool _ultimaCompletaEnNube = false;
  /// Lo deja _sincronizarTodo: ¿respondieron 200 las descargas principales (historial, pendientes, avisos, máquinas)?
  static bool _principalesOk = false;
  static const _cuantoEsReciente = Duration(minutes: 2);

  /// Reloj de [completaReciente] (cambia en las pruebas).
  @visibleForTesting
  static DateTime Function() reloj = DateTime.now;

  /// true si la última sincronización completa terminó con éxito hace menos de 2 minutos.
  static bool completaReciente() {
    final u = _ultimaCompletaOk;
    // Solo vale la descarga hecha por la misma ruta (la del PC y la de la nube no tienen los mismos datos ni ids).
    return u != null && _ultimaCompletaEnNube == RutasServidor.enNube.value && reloj().difference(u) < _cuantoEsReciente;
  }

  @visibleForTesting
  static void marcarCompletaParaPruebas(DateTime? cuando, {bool enNube = false}) {
    _ultimaCompletaOk = cuando;
    _ultimaCompletaEnNube = enNube;
  }

  /// Anota una sincronización completa terminada (cuenta solo si [principalesOk] y la ruta no cambió).
  @visibleForTesting
  static void anotarCompleta({required bool principalesOk, required bool enNubeAlEmpezar}) {
    if (!principalesOk || enNubeAlEmpezar != RutasServidor.enNube.value) return;
    _ultimaCompletaOk = reloj();
    _ultimaCompletaEnNube = enNubeAlEmpezar;
  }

  /// [soloEnviar]: solo vacía las colas (sin descargar datos ni fotos): lo usa el cambio de usuario.
  /// El cerrojo de envío solo se retiene durante la fase de envío: la descarga de datos y fotos va fuera de él.
  /// Con [esperarFotos] en false (el diálogo de la vinculación por QR) la llamada termina en cuanto están los
  /// datos descargados y las fotos siguen bajando en segundo plano.
  static Future<void> sincronizarTodo(String ip, {bool soloEnviar = false, bool esperarFotos = true}) {
    final datosListos = Completer<void>();
    final todo = () async {
      try {
        await serializarEnvioLiberable(
            (liberar) => _sincronizarEnSerie(ip, soloEnviar: soloEnviar, liberar: liberar, datosListos: datosListos));
      } on EpocaCambiada {
        // La sesión cambió: lo que no se envió sigue en su cola.
      }
    }();
    if (esperarFotos) return todo;
    unawaited(todo.then<void>((_) {}, onError: (_) {}));   // las fotos siguen en segundo plano: sus errores no son de nadie
    return Future.any([todo, datosListos.future]);
  }

  /// La sincronización en sí. Con [liberar] suelta el cerrojo al acabar el envío (solo en modo normal);
  /// [datosListos] se completa al acabar la descarga de datos (antes de las fotos).
  static Future<void> _sincronizarEnSerie(String ip, {bool soloEnviar = false, void Function()? liberar, Completer<void>? datosListos}) async {
    final prefs = await SharedPreferences.getInstance();
    // La sincronización puede lanzarse fuera de la UI: recargamos el token.
    if (!AuthService.autenticado) await AuthService.cargar();
    if (!AuthService.autenticado) return; // sin sesión no se envía nada
    empezarIntentoPC();

    void progreso(String texto, [double? fraccion]) =>
        progresoSincronizacion.value = ProgresoSincronizacion(texto, fraccion);
    progreso(tt('msg_sync_enviando', 'Enviando cambios al PC…'));
    final enNubeAlEmpezar = RutasServidor.enNube.value;
    try {
      _principalesOk = false;
      await _sincronizarTodo(ip, prefs, progreso, soloEnviar: soloEnviar, liberar: liberar, datosListos: datosListos);
      // Anuncios del operador de MantPro Cloud: los «Entendido» pendientes y los anuncios de ahora (anuncios.dart)
      if (!soloEnviar) await Anuncios.sincronizar("$esquemaPC://$ip", AuthService.cabeceras(), AuthService.login);
      if (!soloEnviar) anotarCompleta(principalesOk: _principalesOk, enNubeAlEmpezar: enNubeAlEmpezar);
    } finally {
      progresoSincronizacion.value = null;
    }
  }

  /// Primero se envía al PC todo lo pendiente (para que lo que se descargue
  /// ya lo incluya), después se descargan a la vez todos los datos y se avisa
  /// a las pestañas, y por último las fotos del historial.
  static Future<void> _sincronizarTodo(String ip, SharedPreferences prefs,
      void Function(String, [double?]) progreso, {bool soloEnviar = false, void Function()? liberar, Completer<void>? datosListos}) async {
    final rescate = EstadoEnvio.modo == ModoEnvio.rescate;   // trabajos nuevos y completados con autor genérico
    // 0. PAPELERA: lo restaurado primero; las demás colas esperan a tener su id real
    await enviarPapelera(ip);
    final espera = idsBloqueados(prefs);
    // 1. MIS REGISTROS
    final String? datosJson = prefs.getString('registros_pendientes');
    if (datosJson != null) {
      List<dynamic> l = json.decode(datosJson);
      List<Registro> pendientes = l.map((item) => Registro.fromJson(item)).toList();
      // El elemento tal y como está en la cola guardada (para reconocerlo luego si el servidor lo rechaza).
      final crudos = <Registro, dynamic>{for (var k = 0; k < l.length; k++) pendientes[k]: l[k]};
      List<Registro> enviados = [];
      for (var item in pendientes) {
        try {
          var req = http.MultipartRequest('POST', Uri.parse("$esquemaPC://$ip/api/upload"));
          req.headers.addAll(AuthService.cabeceras());
          req.headers.addAll(cabeceraOperacion(item.op));
          req.fields['titulo'] = item.titulo;
          req.fields['detalles'] = item.detalles;
          req.fields['tags'] = item.tags;
          if (rescate) req.fields['autor_generico'] = '1';
          if (item.fecha != null) req.fields['fecha'] = item.fecha!;
          if (item.materiales.isNotEmpty) req.fields['materiales'] = json.encode(item.materiales);
          if (item.minutosTrabajo != null) { req.fields['minutos_trabajo'] = '${item.minutosTrabajo}'; req.fields['personas'] = '${item.personas}'; }
        if (item.maquinaId != null) req.fields['maquina_id'] = item.maquinaId.toString();
        if (item.maquinaId != null && item.maquinaUuid != null) req.fields['maquina_id_uuid'] = item.maquinaUuid!;
        req.fields.addAll(camposContrataEnvio(camposContrataCola(item.contrataId, item.contrataUuid)));
        if (item.maquinaId == null && item.sedeId != null) req.fields['sede_id'] = item.sedeId.toString();
          if (item.imagePath != null && File(item.imagePath!).existsSync()) {
            req.files.add(await http.MultipartFile.fromPath('foto', item.imagePath!));
          }
          if (item.imagePathDespues != null && File(item.imagePathDespues!).existsSync()) {
            req.files.add(await http.MultipartFile.fromPath('foto_despues', item.imagePathDespues!));
          }
          for (final fp in item.fotosExtra) {
            if (File(fp).existsSync()) req.files.add(await http.MultipartFile.fromPath('fotos_extra', fp));
          }
          await adjuntarFirma(req, item.firmaPath, item.firmaNombre, item.firmaMotivo);
          final resEnvio = await enviarAuth(req);
          await comprobar401(resEnvio.statusCode);
          marcarRespuesta('registros_pendientes', crudos[item], resEnvio.statusCode);
          if (resEnvio.statusCode == 200) {
            enviados.add(item);
          } else if (rechazoDefinitivo(resEnvio.statusCode, req.url)) {
            // Sin permiso (o ni el PC admite su tamaño): reintentarlo no sirve. Se quita de la cola y se avisa con el motivo (en modo rescate
            // se deja en la cola para apartarlo y que no se pierda).
            final motivo = motivoDeRespuesta(await resEnvio.stream.bytesToString());
            if (!rechazoRescate('registros_pendientes', crudos[item])) {
              avisarSinPermisoTrabajos(descripcionDeTrabajo(item.titulo, item.detalles), motivo);
              enviados.add(item);
            }
          }
        } catch (e) {}
      }
      await quitarDeColaGuardada(prefs, 'registros_pendientes', enviados.map((r) => r.toJson()));
      for (final e in enviados) { borrarFirmaLocal(e.firmaPath); }
    }

    // 2. PENDIENTES PC
    await traducirColasDePapelera(prefs);
    List<int> colaBorrados = prefs.getString('cola_borrados') != null ? List<int>.from(json.decode(prefs.getString('cola_borrados')!)) : [];
    List<Map<String, dynamic>> colaNuevos = prefs.getString('cola_nuevos') != null ? List<Map<String, dynamic>>.from(json.decode(prefs.getString('cola_nuevos')!)) : [];
    List<Map<String, dynamic>> colaEdiciones = prefs.getString('cola_ediciones') != null ? List<Map<String, dynamic>>.from(json.decode(prefs.getString('cola_ediciones')!)) : [];
    List<Map<String, dynamic>> colaSalida = prefs.getString('cola_salida') != null ? List<Map<String, dynamic>>.from(json.decode(prefs.getString('cola_salida')!)) : [];
    List<Map<String, dynamic>> colaBorradosRef = prefs.getString('cola_borrados_ref') != null ? List<Map<String, dynamic>>.from(json.decode(prefs.getString('cola_borrados_ref')!)) : [];
    List<Map<String, dynamic>> colaRevertir = prefs.getString('cola_revertir') != null ? List<Map<String, dynamic>>.from(json.decode(prefs.getString('cola_revertir')!)) : [];

    List<int> bo = []; for (var id in colaBorrados) { if (esperaRestauracion(espera, 'cola_borrados', id)) continue; try { final r = await httpPostAuth(Uri.parse("$esquemaPC://$ip/api/eliminar_pendiente"), body: {'id': id.toString(), ...await uuidDeCola('cola_borrados', '$id')}); marcarRespuesta('cola_borrados', id, r.statusCode); if (r.statusCode == 403) { if (!rechazoRescate('cola_borrados', id)) { avisarSinPermisoTrabajos(tt('lbl_eliminar_trabajo', 'Eliminar trabajo'), motivoDeRespuesta(r.body)); bo.add(id); } } else if (r.statusCode == 200) bo.add(id); } catch(e){} }
    for (var id in bo) { colaBorrados.remove(id); }

    List<Map<String, dynamic>> rv = []; for (var t in colaRevertir) { if (esperaRestauracion(espera, 'cola_revertir', t)) continue; try { final r = await httpPostAuth(Uri.parse("$esquemaPC://$ip/api/revertir_pendiente"), body: {'id': t['id'].toString(), ...camposUuid(t)}, headers: cabeceraOperacion(t['op'])); marcarRespuesta('cola_revertir', t, r.statusCode); if (r.statusCode == 403) { if (!rechazoRescate('cola_revertir', t)) { avisarSinPermisoTrabajos(tt('lbl_revertir_trabajo', 'Revertir trabajo'), motivoDeRespuesta(r.body)); rv.add(t); } } else if (r.statusCode == 200) rv.add(t); } catch (e) {} }
    for (var t in rv) { colaRevertir.remove(t); }

    int ultimoEstado = 0;
    Future<bool> apiMultipart(String ep, Map<String, dynamic> d) async {
      try {
        ultimoEstado = 0;
        var r = http.MultipartRequest('POST', Uri.parse("$esquemaPC://$ip/api/$ep"));
        r.headers.addAll(AuthService.cabeceras());
        r.headers.addAll(cabeceraOperacion(d['op']));
        if (rescate && ep == 'completar_pendiente') r.fields['autor_generico'] = '1';
        if (d.containsKey('id')) r.fields['id'] = d['id'].toString();
        if (d['ref'] != null) r.fields['ref'] = d['ref'].toString();
        r.fields.addAll(camposUuid(d));
        r.fields['titulo'] = d['titulo'];
        r.fields['detalles'] = d['detalles'];
        if (d.containsKey('tags')) r.fields['tags'] = d['tags'];
        if (d.containsKey('prioridad') && d['prioridad'] != null) r.fields['prioridad'] = d['prioridad'];
        if (d.containsKey('especialidad_id') && d['especialidad_id'] != null) r.fields['especialidad_id'] = d['especialidad_id'].toString();
        if (d['sede_id'] != null) r.fields['sede_id'] = d['sede_id'].toString();
        // Campo vacío = «Sin máquina» en una edición (ver _apiMultipart).
        if (d.containsKey('maquina_id')) r.fields['maquina_id'] = d['maquina_id']?.toString() ?? '';
        r.fields.addAll(camposContrataEnvio(d));   // contrata: solo si se eligió o cambió (vacío = quitarla); nunca importe ni factura
        if (d['borrador'] != null) r.fields['borrador'] = json.encode(d['borrador']);
        if (d.containsKey('fecha') && d['fecha'] != null) r.fields['fecha'] = d['fecha'];
        if (d['materiales'] != null && (d['materiales'] as List).isNotEmpty) r.fields['materiales'] = json.encode(d['materiales']);
        r.fields.addAll(camposChecklist(d['checklist']));
        if (d['minutos_trabajo'] != null) { r.fields['minutos_trabajo'] = '${d['minutos_trabajo']}'; r.fields['personas'] = '${d['personas'] ?? 1}'; }
        if (d['imagePath'] != null && File(d['imagePath']).existsSync()) r.files.add(await http.MultipartFile.fromPath('foto', d['imagePath']));
        if (d['imagePathDespues'] != null && File(d['imagePathDespues']).existsSync()) r.files.add(await http.MultipartFile.fromPath('foto_despues', d['imagePathDespues']));
        await adjuntarFirma(r, d['firmaPath'], d['firma_nombre'], d['firma_motivo']);
        for (final fp in listaTextos(d['fotosExtra'])) { if (File(fp).existsSync()) r.files.add(await http.MultipartFile.fromPath('fotos_extra', fp)); }
        final res = await enviarAuth(r);
        await comprobar401(res.statusCode);
        ultimoEstado = res.statusCode;
        const colas = {'agregar_pendiente': 'cola_nuevos', 'editar_pendiente': 'cola_ediciones', 'completar_pendiente': 'cola_salida'};
        marcarRespuesta(colas[ep] ?? ep, d, res.statusCode);
        if (rechazoDefinitivo(res.statusCode, r.url)) {
          final motivo = motivoDeRespuesta(await res.stream.bytesToString());
          if (rechazoRescate(colas[ep] ?? ep, d)) return false;
          avisarSinPermisoTrabajos(d['titulo']?.toString() ?? ep, motivo);
          return true;
        }
        if (ep == 'editar_pendiente' && res.statusCode == 404) {
          // El pendiente ya no existe en el PC: fuera de la cola con aviso y el texto perdido (como en _apiMultipart).
          final cuerpo = await res.stream.bytesToString();
          if (edicionSinPendiente(res.statusCode, cuerpo)) {
            if (rechazoRescate(colas[ep] ?? ep, d)) return false;
            avisarEdicionPerdida(d, motivoDeRespuesta(cuerpo));
            return true;
          }
        }
        return res.statusCode == 200;
      } catch (e) { return false; }
    }

    List<Map<String, dynamic>> no = []; for (var t in colaNuevos) { if (await apiMultipart('agregar_pendiente', t)) no.add(t); }
    for (var t in no) { colaNuevos.remove(t); }
    await olvidarGaleriaSubida(prefs, no);

    List<Map<String, dynamic>> eo = []; for (var t in colaEdiciones) {
      if (esperaRestauracion(espera, 'cola_ediciones', t)) continue;
      if (await apiMultipart('editar_pendiente', t)) { eo.add(t); }
      else if (descartarPorNoEncontrado(ultimoEstado, t['ref']?.toString(), colaNuevos.map((n) => n['detalles']?.toString()))) { avisarEdicionPerdida(t); eo.add(t); }
    }
    for (var t in eo) { colaEdiciones.remove(t); }
    await olvidarGaleriaSubida(prefs, eo);

    List<Map<String, dynamic>> so = []; for (var t in colaSalida) { if (!esperaRestauracion(espera, 'cola_salida', t) && await apiMultipart('completar_pendiente', t)) so.add(t); }
    for (var t in so) { colaSalida.remove(t); }

    // Borrados de pendientes creados sin conexión: por `ref`, después de agregar/editar/completar.
    List<Map<String, dynamic>> bro = []; for (var t in colaBorradosRef) { try { final r = await httpPostAuth(Uri.parse("$esquemaPC://$ip/api/eliminar_pendiente"), body: {'ref': '${t['ref']}', ...camposUuid(t)}); marcarRespuesta('cola_borrados_ref', t, r.statusCode); if (r.statusCode == 403) { if (!rechazoRescate('cola_borrados_ref', t)) { avisarSinPermisoTrabajos(tt('lbl_eliminar_trabajo', 'Eliminar trabajo'), motivoDeRespuesta(r.body)); bro.add(t); } } else if (r.statusCode == 200 || descartarPorNoEncontrado(r.statusCode, t['ref']?.toString(), colaNuevos.map((n) => n['detalles']?.toString()))) bro.add(t); } catch (e) {} }

    // Se quita solo lo enviado, volviendo a leer cada cola (ver quitarDeColaGuardada)
    await quitarDeColaGuardada(prefs, 'cola_borrados', bo);
    await quitarDeColaGuardada(prefs, 'cola_borrados_ref', bro);
    await quitarDeColaGuardada(prefs, 'cola_nuevos', no);
    await quitarDeColaGuardada(prefs, 'cola_ediciones', eo);
    await quitarDeColaGuardada(prefs, 'cola_salida', so);
    for (final t in so) { borrarFirmaLocal(t['firmaPath']); }
    await quitarDeColaGuardada(prefs, 'cola_revertir', rv);

    // 3. AVISOS (y antes, las lecturas de contadores apuntadas en las máquinas)
    await sincronizarLecturas(ip);
    List<Map<String, String>> colaCompletados = [];
    await traducirColasDePapelera(prefs);
    String? cc = prefs.getString('avisos_cola_completados');
    if (cc != null) { colaCompletados = (json.decode(cc) as List<dynamic>).map((e) => Map<String, String>.from(e)).toList(); }
    List<String> colaRestaurar = prefs.getString('avisos_cola_restaurar') != null ? List<String>.from(json.decode(prefs.getString('avisos_cola_restaurar')!)) : [];

    List<String> ro = []; for (var id in colaRestaurar) { if (esperaRestauracion(espera, 'avisos_cola_restaurar', id)) continue; try { final r = await httpPostAuth(Uri.parse("$esquemaPC://$ip/api/descompletar_aviso"), body: {'id': id, ...await uuidDeCola('avisos_cola_restaurar', id)}, headers: cabeceraOperacion(await opRestaurar(id))).timeout(const Duration(seconds: 5)); marcarRespuesta('avisos_cola_restaurar', id, r.statusCode); if (r.statusCode == 403) { if (!rechazoRescate('avisos_cola_restaurar', id)) { avisarSinPermisoTrabajos(tt('lbl_restaurar_aviso', 'Restaurar aviso'), motivoDeRespuesta(r.body)); ro.add(id); } } else if (r.statusCode == 200) ro.add(id); } catch (e) {} }
    List<Map<String, String>> co = []; for (var item in colaCompletados) { if (esperaRestauracion(espera, 'avisos_cola_completados', item)) continue; try { final r = await postCompletarAviso(Uri.parse("$esquemaPC://$ip/api/completar_aviso"), item, headers: cabeceraOperacion(item['op']), body: {'id': item['id'], ...camposUuid(item), 'titulo': item['titulo'], 'fecha_custom': item['fecha'], if (rescate) 'autor_generico': '1', if (item['checklist'] != null) 'checklist': item['checklist']!, if (item['checklist_plantilla'] != null) 'checklist_plantilla': item['checklist_plantilla']!, if (item['materiales'] != null) 'materiales': item['materiales']!, if (item['minutos_trabajo'] != null) 'minutos_trabajo': item['minutos_trabajo']!, if (item['personas'] != null) 'personas': item['personas']!, if (item['lectura'] != null) 'lectura': item['lectura']!, if (item['lectura_uid'] != null) 'lectura_uid': item['lectura_uid']!, if (item['lectura_fecha'] != null) 'lectura_fecha': item['lectura_fecha']!, ...camposContrataEnvio(item)}).timeout(const Duration(seconds: 5)); marcarRespuesta('avisos_cola_completados', item, r.statusCode); if (r.statusCode == 403) { if (!rechazoRescate('avisos_cola_completados', item)) { avisarSinPermisoTrabajos(item['titulo'] ?? tt('lbl_completar_aviso', 'Completar aviso'), motivoDeRespuesta(r.body)); co.add(item); } } else if (r.statusCode == 200) co.add(item); } catch (e) {} }

    await quitarDeColaGuardada(prefs, 'avisos_cola_completados', co);
    for (final c in co) { borrarFirmaLocal(c['firmaPath']); }
    await quitarDeColaGuardada(prefs, 'avisos_cola_restaurar', ro);

    // 4. HISTORIAL
    await traducirColasDePapelera(prefs);
    List<Map<String, dynamic>> histEdiciones = prefs.getString('historial_cola_ediciones') != null ? List<Map<String, dynamic>>.from(json.decode(prefs.getString('historial_cola_ediciones')!)) : [];
    List<Map<String, dynamic>> hok = [];
    for (var e in histEdiciones) {
      if (esperaRestauracion(espera, 'historial_cola_ediciones', e)) continue;
      try {
        var req = http.MultipartRequest('POST', Uri.parse("$esquemaPC://$ip/api/editar_historial"));
        req.headers.addAll(AuthService.cabeceras());
        req.headers.addAll(cabeceraOperacion(e['op']));
        req.fields['id'] = e['id']; req.fields['detalles'] = e['detalles']; req.fields['tags'] = e['tags'];
        if (e.containsKey('maquinaId')) req.fields['maquina_id'] = (e['maquinaId'] ?? '').toString();
        req.fields.addAll(camposContrataEnvio(e));   // contrata: solo si el usuario la cambió (vacío = quitarla)
        req.fields.addAll(camposUuid(e));
        if (e['fotoPath'] != null && File(e['fotoPath']).existsSync()) req.files.add(await http.MultipartFile.fromPath('foto', e['fotoPath']));
        if (e['fotoPathDespues'] != null && File(e['fotoPathDespues']).existsSync()) req.files.add(await http.MultipartFile.fromPath('foto_despues', e['fotoPathDespues']));
        if (e.containsKey('fotosExtraMantener')) req.fields['fotos_extra_mantener'] = listaTextos(e['fotosExtraMantener']).join(',');
        if (e.containsKey('materiales')) req.fields['materiales'] = json.encode(e['materiales']);
        if (e.containsKey('minutos_trabajo')) { req.fields['minutos_trabajo'] = '${e['minutos_trabajo'] ?? ''}'; req.fields['personas'] = '${e['personas'] ?? 1}'; }
        for (final fp in listaTextos(e['fotosExtra'])) { if (File(fp).existsSync()) req.files.add(await http.MultipartFile.fromPath('fotos_extra', fp)); }
        final res = await enviarAuth(req);
        await comprobar401(res.statusCode);
        marcarRespuesta('historial_cola_ediciones', e, res.statusCode);
        if (rechazoDefinitivo(res.statusCode, req.url)) {
          final motivo = motivoDeRespuesta(await res.stream.bytesToString());
          if (!rechazoRescate('historial_cola_ediciones', e)) { avisarSinPermisoTrabajos(tt('lbl_editar_historial', 'Editar historial'), motivo); hok.add(e); }
        } else if (res.statusCode == 200) hok.add(e);
      } catch (e) {}
    }
    await quitarDeColaGuardada(prefs, 'historial_cola_ediciones', hok);
    if (soloEnviar) return;   // cambio de usuario: solo se vacían las colas, no se baja nada
    // La papelera se cruza con las colas: se baja con el cerrojo todavía cogido (después de soltarlo, la misma zona
    // seguiría entrando en `serializarEnvio` sin pedirlo).
    if (EstadoEnvio.modo == ModoEnvio.normal) await PapeleraCache.sincronizar(ip);
    // Fin de la fase de envío: lo que sigue (descargas y fotos) no necesita el cerrojo.
    if (EstadoEnvio.modo == ModoEnvio.normal) liberar?.call();

    // 5. DESCARGA DE DATOS, todo a la vez (son JSON pequeños)
    progreso(tt('msg_sync_descargando', 'Descargando datos…'));
    var principalesOk = true;   // pendientes, avisos, historial y máquinas respondieron 200
    Future<void> descargar(String ruta, String clave, {bool principal = false}) async {
      try {
        final res = await httpGetAuth(Uri.parse("$esquemaPC://$ip/api/$ruta")).timeout(const Duration(seconds: 10));
        if (res.statusCode == 200) {
          await prefs.setString(clave, res.body);
          return;
        }
      } catch (_) {}
      if (principal) principalesOk = false;
    }
    List<Map<String, dynamic>> nuevosH = [];
    Future<void> descargarHistorial() async {
      try {
        final resH = await httpGetAuth(Uri.parse("$esquemaPC://$ip/api/historial?q=&page=0&limit=$_historialPorPagina")).timeout(const Duration(seconds: 10));
        if (resH.statusCode != 200) { principalesOk = false; return; }
        final body = json.decode(resH.body);
        final List<dynamic> dH = body is Map ? (body['items'] ?? []) : body;
        nuevosH = dH.map((i) => mapaHistorialDeApi(i as Map)).toList();
        List<Map<String, dynamic>> cacheH = [];
        final actual = prefs.getString('historial_cache');
        if (actual != null) { try { cacheH = List<Map<String, dynamic>>.from(json.decode(actual)); } catch (_) {} }
        for (var n in nuevosH) { cacheH.removeWhere((c) => c['id'] == n['id']); }
        cacheH = [...nuevosH, ...cacheH];
        await prefs.setString('historial_cache', json.encode(cacheH));
        await podarHistorialCache(ip);
      } catch (_) { principalesOk = false; }
    }
    Future<void> descargarSedes() async {
      try {
        final res = await httpGetAuth(Uri.parse("$esquemaPC://$ip/api/sedes")).timeout(const Duration(seconds: 10));
        if (res.statusCode == 200) await SedesCache.guardarRespuesta(res.body);
      } catch (_) {}
    }
    // Los trabajos de todas las máquinas de mis sedes (también los de otros técnicos), para que la ficha de cada
    // máquina los tenga ya sin conexión. Solo texto: las fotos se bajan al abrir el trabajo. Como mucho cada 30
    // minutos y 50 por máquina; si una página falla o el servidor no es de los que entienden `con_maquina`, no se
    // toca ninguna caché.
    Future<void> descargarTrabajosMaquinas() async {
      if (!AuthService.puedeHacerTrabajos || EstadoEnvio.modo != ModoEnvio.normal) return;
      try {
        final marca = prefs.getInt('historial_maquinas_marca') ?? 0;
        if (DateTime.now().millisecondsSinceEpoch - marca < 30 * 60 * 1000) return;
        final items = <Map<String, dynamic>>[];
        var completo = false;   // false = nos paró el tope de páginas: no se sabe qué máquinas faltan
        for (var pagina = 0; pagina < 50; pagina++) {
          final res = await httpGetAuth(Uri.parse("$esquemaPC://$ip/api/historial?con_maquina=1&page=$pagina&limit=200"))
              .timeout(const Duration(seconds: 15));
          if (res.statusCode != 200) return;
          final validos = itemsConMaquinaValidos(json.decode(res.body));
          if (validos == null) return;
          items.addAll(validos);
          if (validos.length < 200) { completo = true; break; }
        }
        if (!envioVigente()) return;
        final porMaquina = agruparTrabajosPorMaquina(items, maxPorMaquina: 50);
        for (final e in porMaquina.entries) {
          if (!envioVigente()) return;
          final nuevo = json.encode(e.value);
          final clave = 'historial_maquina_${e.key}';
          if (prefs.getString(clave) != nuevo) await prefs.setString(clave, nuevo);
        }
        // Fuera las cachés de máquinas que ya no vienen (trabajos borrados o de sedes que ya no veo)
        if (completo) {
          for (final k in prefs.getKeys().toList()) {
            if (!k.startsWith('historial_maquina_')) continue;
            if (!envioVigente()) return;
            if (!porMaquina.containsKey(int.tryParse(k.substring('historial_maquina_'.length)))) await prefs.remove(k);
          }
        }
        if (!envioVigente()) return;
        await prefs.setInt('historial_maquinas_marca', DateTime.now().millisecondsSinceEpoch);
        datosSincronizadosNotifier.value++;
      } catch (_) {}
    }
    await Future.wait([
      descargarSedes(),
      MaquinasCache.sincronizar(ip).then((ok) { if (!ok) principalesOk = false; }),
      if (!AuthService.esOperario) ContratasCache.sincronizar(ip),
      RepuestosCache.sincronizar(ip),
      DocumentosCache.sincronizar(ip, forzar: true),
      descargar('pendientes', 'trabajos_pc', principal: true),
      descargar('avisos', 'avisos_cache', principal: true),
      descargar('dashboard', 'dashboard_cache'),
      descargar('checklists', claveCacheChecklists),
      descargarHistorial(),
    ]);
    // Encima de lo descargado, lo restaurado aún sin enviar
    await superponerRestaurados(prefs);
    _principalesOk = principalesOk;
    // Las pestañas ya pueden enseñar los datos sin esperar a las fotos.
    datosSincronizadosNotifier.value++;
    if (datosListos != null && !datosListos.isCompleted) datosListos.complete();

    // 6. FOTOS DEL HISTORIAL (lo que más tarda la primera vez), y a la vez los trabajos de todas las máquinas
    await Future.wait([
      cachearFotosHistorial(ip, nuevosH, alAvanzar: (hechas, total) => progreso(
          tt('msg_sync_fotos', 'Descargando fotos {n}/{total}')
              .replaceAll('{n}', '$hechas').replaceAll('{total}', '$total'),
          total == 0 ? null : hechas / total)),
      descargarTrabajosMaquinas(),
    ]);
  }
}


/// Ficha de una máquina, abierta al escanear su etiqueta QR: nombre, dónde
/// está, sus últimos trabajos guardados en el móvil y un botón para registrar
/// un trabajo ya vinculado a ella. Todo con los datos del móvil (sin conexión).
/// Un trabajo en solo lectura (se abre al pulsarlo en la lista de la máquina):
/// fecha, etiquetas, detalles, fotos, lista de comprobación, tiempo y materiales.
/// Funciona sin conexión con lo guardado en el móvil; las fotos que no estén en el
/// móvil se piden al PC o a la nube si hay conexión. Para editarlo, el Historial.
class PantallaVerTrabajo extends StatefulWidget {
  final Registro registro;
  const PantallaVerTrabajo({super.key, required this.registro});
  @override
  State<PantallaVerTrabajo> createState() => _PantallaVerTrabajoState();
}

class _PantallaVerTrabajoState extends State<PantallaVerTrabajo> {
  String? _dirDocs, _urlPC;

  @override
  void initState() {
    super.initState();
    () async {
      String? dir, url;
      try { dir = (await getApplicationDocumentsDirectory()).path; } catch (_) {}
      try { url = (await SharedPreferences.getInstance()).getString('pc_ip_url'); } catch (_) {}
      if (mounted) setState(() { _dirDocs = dir; _urlPC = url; });
    }();
  }

  static String _limpiar(String texto) =>
      texto.replaceAll(RegExp(r"\[(FOTO|FOTO_DESPUES|FOTOS|REF):.*?\]"), '').trim();

  List<FotoTrabajo> get _coleccion {
    final r = widget.registro;
    return [
      for (final n in r.serverFotosExtra) FotoTrabajo(nombreServidor: n),
      for (final ruta in r.fotosExtra) FotoTrabajo(rutaLocal: ruta),
    ];
  }

  Widget _foto(String etiqueta, FotoTrabajo? f) {
    final prov = f == null ? null : proveedorFotoTrabajo(f, _dirDocs, _urlPC);
    return Expanded(child: Column(children: [
      Text(etiqueta, style: const TextStyle(fontWeight: FontWeight.bold, fontSize: 12)),
      const SizedBox(height: 4),
      GestureDetector(
        onTap: f == null ? null : () => abrirVisorFotos(context, [f], 0, urlPC: _urlPC),
        child: ClipRRect(borderRadius: BorderRadius.circular(6), child: Container(
          height: 140, color: Colors.grey.withValues(alpha: 0.15),
          child: prov == null ? const Center(child: Icon(Icons.image_not_supported_outlined, color: Colors.grey))
              : Image(image: prov, fit: BoxFit.cover, width: double.infinity,
                  errorBuilder: (_, __, ___) => const Center(child: Icon(Icons.broken_image, color: Colors.grey))))),
      ),
    ]));
  }

  @override
  Widget build(BuildContext context) {
    final r = widget.registro;
    final detalles = _limpiar(r.detalles);
    final primera = detalles.split('\n').first;
    // En los trabajos del historial imagePath lleva la descripción original (raw_desc), no una foto: solo vale como
    // foto local si es un fichero que existe; si no, la del servidor.
    FotoTrabajo? antes = r.imagePath != null && esRutaFicheroMovil(r.imagePath) && File(r.imagePath!).existsSync()
        ? FotoTrabajo(rutaLocal: r.imagePath)
        : (r.serverImageName != null ? FotoTrabajo(nombreServidor: r.serverImageName) : null);
    FotoTrabajo? despues = r.imagePathDespues != null ? FotoTrabajo(rutaLocal: r.imagePathDespues)
        : (r.serverImageNameDespues != null ? FotoTrabajo(nombreServidor: r.serverImageNameDespues) : null);
    final coleccion = _coleccion;
    final gris = TextStyle(color: Colors.blueGrey.shade400);
    return Scaffold(
      appBar: AppBar(title: Text(primera.isEmpty ? r.titulo : primera, overflow: TextOverflow.ellipsis)),
      body: ListView(padding: const EdgeInsets.all(16), children: [
        Text(r.titulo, style: gris),
        if (r.tags.trim().isNotEmpty) Padding(padding: const EdgeInsets.only(top: 4), child: Text(traducirTagsBD(r.tags), style: gris)),
        if (r.maquinaNombre != null && r.maquinaNombre!.isNotEmpty)
          Padding(padding: const EdgeInsets.only(top: 4), child: Row(children: [
            const Icon(Icons.precision_manufacturing, size: 16, color: Colors.blueGrey),
            const SizedBox(width: 4),
            Flexible(child: Text(r.maquinaNombre!, style: gris)),
          ])),
        if (textoContrata(r) != null)
          Padding(padding: const EdgeInsets.only(top: 4), child: Row(children: [
            const Icon(Icons.engineering, size: 16, color: Colors.blueGrey),
            const SizedBox(width: 4),
            Flexible(child: Text(textoContrata(r)!, style: gris)),
          ])),
        const SizedBox(height: 16),
        Text(t('lbl_detalles'), style: Theme.of(context).textTheme.titleMedium),
        const SizedBox(height: 4),
        SelectableText(detalles.isEmpty ? tt('msg_sin_detalles', 'Sin detalles') : detalles),
        if (antes != null || despues != null) ...[
          const SizedBox(height: 16),
          Row(children: [_foto(t('lbl_antes'), antes), const SizedBox(width: 8), _foto(t('lbl_despues'), despues)]),
        ],
        if (coleccion.isNotEmpty) ...[
          const SizedBox(height: 16),
          Text("${tt('lbl_coleccion_fotos', 'Colección de fotos')} (${coleccion.length})", style: const TextStyle(fontWeight: FontWeight.bold)),
          const SizedBox(height: 6),
          SizedBox(height: 96, child: ListView.separated(
            scrollDirection: Axis.horizontal,
            itemCount: coleccion.length,
            separatorBuilder: (_, __) => const SizedBox(width: 6),
            itemBuilder: (_, i) {
              final prov = proveedorFotoTrabajo(coleccion[i], _dirDocs, _urlPC);
              return GestureDetector(
                onTap: () => abrirVisorFotos(context, coleccion, i, urlPC: _urlPC),
                child: ClipRRect(borderRadius: BorderRadius.circular(6), child: Container(
                  width: 96, height: 96, color: coleccion[i].esVideo ? Colors.black87 : Colors.grey.withValues(alpha: 0.2),
                  child: coleccion[i].esVideo ? const Center(child: Icon(Icons.play_circle_fill, color: Colors.white, size: 40))
                      : prov == null ? const Icon(Icons.cloud_download, color: Colors.grey)
                      : Image(image: prov, fit: BoxFit.cover, errorBuilder: (_, __, ___) => const Icon(Icons.broken_image, color: Colors.grey)))));
            })),
        ],
        if (r.checklist != null) ...[
          const SizedBox(height: 12),
          filaChecklistHistorial(context, r.checklist, primera),
        ],
        if ((r.minutosTrabajo ?? 0) > 0) ...[
          const SizedBox(height: 16),
          Text(tt('lbl_tiempo_trabajado', 'Tiempo trabajado'), style: Theme.of(context).textTheme.titleMedium),
          Text(textoDuracion(r.minutosTrabajo) + (r.personas > 1 ? ' × ${r.personas}' : '')),
        ],
        if (r.materiales.isNotEmpty) ...[
          const SizedBox(height: 16),
          Text(t('lbl_materiales_usados'), style: Theme.of(context).textTheme.titleMedium),
          for (final m in r.materiales)
            Padding(padding: const EdgeInsets.only(top: 2), child: Text(() {
              final c = ((m['cantidad'] ?? 0) as num).toDouble();
              return "• ${c == c.roundToDouble() ? c.toInt() : c} ${m['unidad'] ?? ''} ${m['nombre']}".replaceAll('  ', ' ');
            }())),
        ],
      ]),
    );
  }
}

class PantallaMaquina extends StatefulWidget {
  final int maquinaId;
  const PantallaMaquina({super.key, required this.maquinaId});
  @override
  State<PantallaMaquina> createState() => _PantallaMaquinaState();
}

class _PantallaMaquinaState extends State<PantallaMaquina> {
  Map<String, dynamic>? _maquina;
  String _superior = '';
  List<Map<String, dynamic>> _trabajos = [];
  List<Registro> _locales = [];
  List<Map<String, dynamic>> _repuestos = [];
  List<Map<String, dynamic>> _documentos = [];
  List<Map<String, dynamic>> _contadores = [];
  Map<int, Map<String, dynamic>> _lecturasLocales = {};
  /// Avisos completados o por restaurar que aún no se han subido (ids de las colas de la pestaña Avisos)
  Set<String> _avisosCompletadosSinSubir = {}, _avisosRestauradosSinSubir = {};
  List<AvisoPC> _preventivos = [];
  List<Map<String, dynamic>> _planas = [];   // todas las máquinas (con sus lecturas de las listas)
  String _estadoNfc = 'sin';   // «sin» / «apagado» / «si» (solo se usa para grabar etiquetas)

  @override
  void initState() {
    super.initState();
    datosSincronizadosNotifier.addListener(_alSincronizarFicha);
    _cargar();
    Nfc.estado().then((e) { if (mounted) setState(() => _estadoNfc = e); });
  }

  /// Graba en una etiqueta NFC el mismo texto que el QR de esta máquina (solo administradores).
  Future<void> _grabarNfc() async {
    final uuid = (_maquina?['uuid'] ?? '').toString();
    if (uuid.isEmpty) return;
    final estado = await Nfc.estado();
    if (!mounted) return;
    if (estado == 'apagado') {
      final abrir = await showDialog<bool>(context: context, builder: (ctx) => AlertDialog(
        content: Text(t('msg_nfc_apagado')),
        actions: [
          TextButton(onPressed: () => Navigator.pop(ctx, false), child: Text(t('btn_cancelar'))),
          TextButton(onPressed: () => Navigator.pop(ctx, true), child: Text(t('btn_abrir_ajustes'))),
        ],
      ));
      if (abrir == true) await Nfc.abrirAjustes();
      return;
    }
    if (estado != 'si') return;
    var bloquear = false;
    var grabando = false;
    final anterior = Nfc.capturador;
    // Una pegatina acercada antes de pulsar «Grabar» no debe abrir otra ficha.
    Nfc.capturador = (_) => true;
    String? resultado;
    try {
      resultado = await showDialog<String>(context: context, barrierDismissible: false, builder: (ctx) => StatefulBuilder(
        builder: (ctx, setD) => AlertDialog(
          title: Text(t('title_grabar_nfc')),
          content: grabando
              ? Column(mainAxisSize: MainAxisSize.min, children: [
                  const CircularProgressIndicator(),
                  const SizedBox(height: 16),
                  Text(t('msg_nfc_acerca')),
                ])
              : Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.start, children: [
                  Text(_maquina?['nombre']?.toString() ?? '', style: const TextStyle(fontWeight: FontWeight.bold)),
                  CheckboxListTile(
                    contentPadding: EdgeInsets.zero,
                    value: bloquear,
                    title: Text(t('chk_nfc_bloquear')),
                    onChanged: (v) => setD(() => bloquear = v ?? false),
                  ),
                  if (bloquear) Text(t('msg_nfc_bloquear_aviso'), style: const TextStyle(color: Colors.red)),
                ]),
          actions: [
            TextButton(
              onPressed: () {
                if (grabando) { Nfc.cancelar(); } else { Navigator.pop(ctx, 'cancelado'); }
              },
              child: Text(t('btn_cancelar')),
            ),
            if (!grabando) TextButton(
              onPressed: () {
                setD(() => grabando = true);
                Nfc.grabar(Nfc.contenido(uuid), bloquear: bloquear).then((r) {
                  if (ctx.mounted) Navigator.pop(ctx, r);
                });
              },
              child: Text(t('btn_grabar')),
            ),
          ],
        ),
      ));
    } finally {
      Nfc.capturador = anterior;
      // Si el diálogo se cerró con Atrás mientras grababa, el modo de grabación seguiría
      // activo y reescribiría la siguiente pegatina que se acercase: se cancela siempre.
      await Nfc.cancelar();
    }
    if (!mounted) return;
    const claves = {
      'ok': 'msg_nfc_grabada',
      'bloqueada': 'msg_nfc_grabada_bloqueada',
      'bloqueo_fallido': 'msg_nfc_bloqueo_fallido',
      'solo_lectura': 'msg_nfc_solo_lectura',
      'sin_espacio': 'msg_nfc_sin_espacio',
      'no_compatible': 'msg_nfc_no_compatible',
      'error': 'msg_nfc_error',
    };
    final clave = claves[resultado];
    if (clave != null) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(t(clave))));
  }

  @override
  void dispose() {
    datosSincronizadosNotifier.removeListener(_alSincronizarFicha);
    super.dispose();
  }

  /// Tras una sincronización solo se recarga lo guardado: la petición propia de la ficha no se repite con cada aviso.
  void _alSincronizarFicha() => _cargar(descargar: false);

  bool _bajandoHistorial = false;
  /// Mientras se piden al PC los trabajos de la máquina, y si no se ha podido (sin conexión): avisos junto al título.
  bool _actualizandoTrabajos = false, _trabajosSinConexion = false;

  /// Todos los trabajos de esta máquina, también los de otros técnicos (el historial general del móvil solo
  /// trae los del propio usuario): se piden al PC y se guardan en `historial_maquina_<id>` para verlos sin conexión.
  Future<void> _bajarHistorialMaquina() async {
    if (_bajandoHistorial) return;
    _bajandoHistorial = true;
    if (mounted) setState(() { _actualizandoTrabajos = true; _trabajosSinConexion = false; });
    var sinConexion = false;
    try {
      final prefs = await SharedPreferences.getInstance();
      final ip = prefs.getString('pc_ip_url');
      if (ip == null) { sinConexion = true; return; }
      unawaited(DocumentosCache.sincronizar(ip));
      final res = await httpGetAuth(Uri.parse("$esquemaPC://$ip/api/historial?maquina=${widget.maquinaId}&page=0&limit=200"))
          .timeout(const Duration(seconds: 15));
      // Un 401/403/otro error con respuesta no es un fallo de red: no se avisa de nada.
      if (res.statusCode != 200) return;
      final body = json.decode(res.body);
      final List<dynamic> items = body is Map ? (body['items'] ?? []) : body;
      final lista = items.map((i) => mapaHistorialDeApi(i as Map)).toList();
      // Se JUNTA con lo guardado (lo nuevo manda), no se sustituye: con dos rutas (PC y nube) una puede ir por
      // detrás y quitaría trabajos que la otra sí tiene. Lo borrado de verdad lo limpia la descarga de todas las
      // máquinas (descargarTrabajosMaquinas), que solo acepta respuestas del servidor que la entiende.
      final clave = 'historial_maquina_${widget.maquinaId}';
      List<Map<String, dynamic>> previa = [];
      try { previa = List<Map<String, dynamic>>.from(json.decode(prefs.getString(clave) ?? '[]')); } catch (_) {}
      final juntas = unirPorId(lista, previa).toList();
      await prefs.setString(clave, json.encode(juntas));
      if (mounted) await _cargar(descargar: false);
    } on FormatException {
      // Respuesta que no es JSON: hubo respuesta, no se avisa.
    } catch (_) {
      // Sin conexión (o el PC no responde): se queda lo que había guardado.
      sinConexion = true;
    } finally {
      _bajandoHistorial = false;
      if (mounted) setState(() { _actualizandoTrabajos = false; _trabajosSinConexion = sinConexion; });
    }
  }

  /// Deslizar hacia abajo en la ficha: vuelve a pedir los trabajos y los documentos.
  /// Sin vínculo con el PC no hace nada: se siguen viendo las cachés.
  Future<void> _refrescarFicha() async {
    final prefs = await SharedPreferences.getInstance();
    final ip = prefs.getString('pc_ip_url');
    if (ip == null) return;
    await Future.wait([_bajarHistorialMaquina(), DocumentosCache.sincronizar(ip, forzar: true)]);
  }

  Future<void> _cargar({bool descargar = true}) async {
    final planas = await MaquinasCache.obtener();
    final porId = {for (final m in planas) m['id']: m};
    final maquina = porId[widget.maquinaId];
    final ruta = <String>[];
    var padre = maquina?['padre_id'];
    while (padre != null && porId[padre] != null && ruta.length < 20) {
      ruta.insert(0, porId[padre]!['nombre'].toString());
      padre = porId[padre]!['padre_id'];
    }
    final prefs = await SharedPreferences.getInstance();
    List<Map<String, dynamic>> historial = [];
    try { historial = List<Map<String, dynamic>>.from(json.decode(prefs.getString('historial_cache') ?? '[]')); } catch (_) {}
    List<Map<String, dynamic>> historialMaquina = [];
    try { historialMaquina = List<Map<String, dynamic>>.from(json.decode(prefs.getString('historial_maquina_${widget.maquinaId}') ?? '[]')); } catch (_) {}
    List<Registro> locales = [];
    try { locales = (json.decode(prefs.getString('registros_pendientes') ?? '[]') as List).map((e) => Registro.fromJson(e)).toList(); } catch (_) {}
    final repuestos = await RepuestosCache.deMaquina(widget.maquinaId);
    final documentos = await DocumentosCache.deMaquina(widget.maquinaId);
    // Contadores (llegan con las máquinas) y sus preventivos, recalculados con
    // las lecturas apuntadas en el móvil aunque no se hayan enviado
    final lecturasSinEnviar = await lecturasLocales();
    final contadoresMaq = List<Map<String, dynamic>>.from(
        ((maquina?['contadores'] as List?) ?? []).map((e) => Map<String, dynamic>.from(e)));
    final preventivos = <AvisoPC>[];
    final completadosSinSubir = <String>{}, restauradosSinSubir = <String>{};
    try {
      for (final e in json.decode(prefs.getString('avisos_cola_completados') ?? '[]') as List) { completadosSinSubir.add('${e['id']}'); }
      for (final e in json.decode(prefs.getString('avisos_cola_restaurar') ?? '[]') as List) { restauradosSinSubir.add('$e'); }
    } catch (_) {}
    try {
      final hoy = DateTime.now();
      for (final x in json.decode(prefs.getString('avisos_cache') ?? '[]') as List) {
        final a = AvisoPC.fromJson(x);
        if (avisoEsDeMaquina(a, widget.maquinaId)) { recalcularAviso(a, hoy, lecturasSinEnviar); preventivos.add(a); }
      }
    } catch (_) {}
    if (!mounted) return;
    setState(() {
      _contadores = contadoresMaq;
      _lecturasLocales = lecturasSinEnviar;
      _avisosCompletadosSinSubir = completadosSinSubir;
      _avisosRestauradosSinSubir = restauradosSinSubir;
      _preventivos = ordenarAvisosPendientesPrimero(preventivos);
      _repuestos = repuestos;
      _documentos = documentos;
      _maquina = maquina;
      _planas = planas;
      _superior = ruta.join(' > ');
      // Lo del historial del móvil primero (con sus fotos ya bajadas) y, sin repetir por id, lo que el PC
      // dijo de esta máquina (también los trabajos de otros técnicos).
      _trabajos = unirPorId(historial.where((h) => h['maquinaId'] == widget.maquinaId), historialMaquina).toList()
        ..sort((a, b) => '${b['titulo']}'.compareTo('${a['titulo']}'));
      _locales = locales.where((r) => r.maquinaId == widget.maquinaId).toList();
    });
    if (descargar) unawaited(_bajarHistorialMaquina());
  }

  /// Guarda el trabajo nuevo en la cola local, igual que la pestaña "Nuevo"
  /// (se envía al PC en la siguiente sincronización).
  Future<void> _guardarNuevo(Registro r) async {
    final prefs = await SharedPreferences.getInstance();
    List<dynamic> lista = [];
    try { lista = json.decode(prefs.getString('registros_pendientes') ?? '[]'); } catch (_) {}
    r.maquinaUuid = await uuidDeMaquina(r.maquinaId);
    lista.add(r.toJson());
    await prefs.setString('registros_pendientes', json.encode(lista));
    datosSincronizadosNotifier.value++;
  }

  Future<void> _registrarTrabajo() async {
    final prefs = await SharedPreferences.getInstance();
    if (!mounted) return;
    await Navigator.push(context, MaterialPageRoute(builder: (_) => FormScreen(
        urlPC: prefs.getString('pc_ip_url'), maquinaInicialId: widget.maquinaId, onSave: _guardarNuevo,
        onBorrador: (r) async {
          await dejarTrabajoNuevoEnBorrador(r);
          if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(t("msg_guardado_borrador"))));
        })));
  }

  /// Apunta una lectura del contador: al momento en el móvil (cola local) y
  /// al PC en cuanto haya conexión.
  Future<void> _apuntarLectura(Map<String, dynamic> c) async {
    final actual = (lecturaActual(c, _lecturasLocales)?['valor'] as num?)?.toDouble();
    final valor = await pedirLecturaContador(context, c, actual);
    if (valor == null) return;
    await apuntarLectura(c['id'] as int, valor, uuid: c['uuid'] as String?);
    await _cargar();
    if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(t('msg_lectura_guardada'))));
    final prefs = await SharedPreferences.getInstance();
    final ip = prefs.getString('pc_ip_url');
    if (ip != null) { await sincronizarLecturas(ip); await MaquinasCache.sincronizar(ip); await _cargar(); }
  }

  Widget _filaContador(Map<String, dynamic> c) {
    final l = lecturaActual(c, _lecturasLocales);
    final u = c['unidad'] as String?;
    final local = l?['local'] == true;
    String fecha = '';
    if (l?['fecha'] != null) {
      try { final d = DateTime.parse(l!['fecha'] as String); fecha = '${_fmtFechaYMD(d)} ${d.hour.toString().padLeft(2, '0')}:${d.minute.toString().padLeft(2, '0')}'; } catch (_) {}
    }
    return ListTile(
      dense: true,
      leading: const Icon(Icons.speed),
      title: Text('${c['nombre']}: ${l == null ? t('lbl_sin_lecturas') : conUnidad(l['valor'] as num?, u)}',
          style: const TextStyle(fontWeight: FontWeight.bold)),
      subtitle: Text(local ? '$fecha · ${t('estado_pendiente_subir')}' : fecha),
      trailing: AuthService.puedeHacerTrabajos ? TextButton.icon(icon: const Icon(Icons.edit_note), label: Text(t('btn_apuntar_lectura')),
          onPressed: () => _apuntarLectura(c)) : null,
    );
  }

  Widget _filaPreventivo(AvisoPC a) {
    final ev = estadoAvisoConCola(a, completado: _avisosCompletadosSinSubir.contains('${a.id}'), restaurar: _avisosRestauradosSinSubir.contains('${a.id}'));
    final cl = ev.color;
    final c = cl == 'red' ? Colors.redAccent : (cl == 'orange' ? Colors.orange : (cl == 'green' ? Colors.green : Colors.blue));
    return ListTile(
      dense: true,
      leading: Icon(cl == 'red' || cl == 'orange' ? Icons.warning_amber_rounded : (a.contador != null ? Icons.speed : Icons.calendar_month), color: c),
      title: Text(a.titulo),
      subtitle: conContrataAviso(a, Text('${ev.estado} · ${a.rango}', style: TextStyle(color: c))),
      // Completar el aviso lo hace la pestaña Avisos (dueña de la cola); un
      // operario no tiene esa pestaña y aquí no hace nada.
      trailing: AuthService.esOperario ? null : const Icon(Icons.chevron_right),
      onTap: AuthService.esOperario ? null : () => abrirAvisoNotifier.value = a,
    );
  }

  /// Un repuesto: cuántos lleva la máquina, cuántos hay en el almacén (en rojo
  /// si está bajo mínimo, con el dato de la última sincronización) y dónde.
  Widget _filaRepuesto(Map<String, dynamic> r) {
    String cifra(dynamic v) {
      final d = (v as num?)?.toDouble() ?? 0;
      return d == d.roundToDouble() ? d.toInt().toString() : d.toString();
    }
    final unidad = (r['unidad'] ?? '').toString().isNotEmpty ? ' ${r['unidad']}' : '';
    final stock = (r['stock_actual'] as num?)?.toDouble() ?? 0;
    final bajo = stock <= 0 || stock < ((r['stock_minimo'] as num?)?.toDouble() ?? 0);
    final codigo = (r['codigo'] ?? '').toString();
    final notas = (r['notas'] ?? '').toString();
    final ubicacion = (r['ubicacion'] ?? '').toString();
    return ListTile(
      dense: true,
      leading: Icon(Icons.settings_suggest_outlined, color: bajo ? Colors.red : null),
      title: Text(codigo.isNotEmpty ? '[$codigo] ${r['nombre']}' : '${r['nombre']}'),
      subtitle: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Text.rich(TextSpan(children: [
          TextSpan(text: '${tt('lbl_lleva', 'Lleva')}: ${cifra(r['cantidad'])}$unidad   ·   ${tt('lbl_en_almacen', 'En almacén')}: '),
          TextSpan(text: '${cifra(stock)}$unidad',
              style: TextStyle(fontWeight: FontWeight.bold, color: bajo ? Colors.red : Colors.green)),
        ])),
        if (ubicacion.isNotEmpty) Text('📍 $ubicacion'),
        if (notas.isNotEmpty) Text(notas, style: const TextStyle(fontStyle: FontStyle.italic)),
      ]),
    );
  }

  void _verTrabajo(Registro r) =>
      Navigator.push(context, MaterialPageRoute(builder: (_) => PantallaVerTrabajo(registro: r)));

  String _primeraLinea(String? texto) =>
      (texto ?? '').replaceAll(RegExp(r"\[(FOTO|FOTO_DESPUES|FOTOS|REF):.*?\]"), '').trim().split('\n').first;

  @override
  Widget build(BuildContext context) {
    final m = _maquina;
    final ficha = fichaTecnica(m);
    return Scaffold(
      appBar: AppBar(
        title: Text(m?['nombre']?.toString() ?? t('lbl_maquina')),
        actions: [
          if (AuthService.esAdmin && (m?['uuid'] ?? '').toString().isNotEmpty && _estadoNfc != 'sin')
            IconButton(icon: const Icon(Icons.nfc), tooltip: t('btn_grabar_nfc'), onPressed: _grabarNfc),
        ],
      ),
      body: m == null
          ? const Center(child: CircularProgressIndicator())
          : RefreshIndicator(onRefresh: _refrescarFicha, child: ListView(
              physics: const AlwaysScrollableScrollPhysics(), padding: const EdgeInsets.all(16), children: [
              Text(m['nombre'].toString(), style: Theme.of(context).textTheme.headlineSmall),
              if (_superior.isNotEmpty) Padding(padding: const EdgeInsets.only(top: 4),
                  child: Text(_superior, style: Theme.of(context).textTheme.bodyMedium)),
              if ((m['zona_nombre'] ?? '').toString().isNotEmpty) Padding(padding: const EdgeInsets.only(top: 2),
                  child: Row(children: [const Icon(Icons.place, size: 16), const SizedBox(width: 4), Text(m['zona_nombre'].toString())])),
              if (claseMaquina(m).isNotEmpty) Padding(padding: const EdgeInsets.only(top: 2),
                  child: Text('${t('clase_hdr')}: ${t('clase_${claseMaquina(m).toLowerCase()}')}')),
              if ((m['notas'] ?? '').toString().trim().isNotEmpty) Padding(padding: const EdgeInsets.only(top: 8),
                  child: Text(m['notas'].toString())),
              if (ficha.isNotEmpty) ...[
                const SizedBox(height: 20),
                Text(t('lbl_ficha_tecnica'), style: Theme.of(context).textTheme.titleMedium),
                const Divider(),
                for (final f in ficha)
                  Padding(
                    padding: const EdgeInsets.symmetric(vertical: 2),
                    child: SelectableText.rich(TextSpan(children: [
                      TextSpan(text: '${f.nombre}: ', style: const TextStyle(fontWeight: FontWeight.bold)),
                      TextSpan(text: f.valor),
                    ])),
                  ),
              ],
              const SizedBox(height: 16),
              if (AuthService.puedeHacerTrabajos) ElevatedButton.icon(
                icon: const Icon(Icons.add),
                label: Text(tt('btn_registrar_en_maquina', 'Registrar trabajo en esta máquina')),
                onPressed: _registrarTrabajo,
              ),
              // Evolución de las lecturas de las listas de comprobación (de la última sincronización)
              if (hayLecturas(_planas, widget.maquinaId)) ...[
                const SizedBox(height: 8),
                OutlinedButton.icon(
                  icon: const Icon(Icons.show_chart),
                  label: Text(t('btn_lecturas_maquina')),
                  onPressed: () => Navigator.push(context, MaterialPageRoute(
                      builder: (_) => PantallaLecturas(maquinaId: widget.maquinaId, planas: _planas))),
                ),
              ],
              if (_contadores.isNotEmpty) ...[
                const SizedBox(height: 20),
                Text(t('lbl_contadores_maquina'), style: Theme.of(context).textTheme.titleMedium),
                const Divider(),
                for (final c in _contadores) _filaContador(c),
              ],
              if (_preventivos.isNotEmpty) ...[
                const SizedBox(height: 20),
                Text(t('lbl_avisos_maquina'), style: Theme.of(context).textTheme.titleMedium),
                const Divider(),
                for (final a in _preventivos) _filaPreventivo(a),
              ],
              if (_repuestos.isNotEmpty) ...[
                const SizedBox(height: 20),
                Text(tt('lbl_repuestos_maquina', 'Repuestos'), style: Theme.of(context).textTheme.titleMedium),
                const Divider(),
                for (final r in _repuestos) _filaRepuesto(r),
              ],
              if (_documentos.isNotEmpty) ...[
                const SizedBox(height: 20),
                Text(t('lbl_documentacion_maquina'), style: Theme.of(context).textTheme.titleMedium),
                const Divider(),
                for (final d in _documentos) FilaDocumento(d, key: ValueKey(d['fichero'])),
              ],
              const SizedBox(height: 20),
              Text(tt('lbl_ultimos_trabajos_maquina', 'Últimos trabajos'), style: Theme.of(context).textTheme.titleMedium),
              if (_actualizandoTrabajos)
                Padding(padding: const EdgeInsets.only(top: 4), child: Row(children: [
                  const SizedBox(width: 16, height: 16, child: CircularProgressIndicator(strokeWidth: 2)),
                  const SizedBox(width: 8),
                  Expanded(child: Text(t('msg_actualizando_trabajos'), style: Theme.of(context).textTheme.bodySmall)),
                ]))
              else if (_trabajosSinConexion)
                Padding(padding: const EdgeInsets.only(top: 4), child: Row(children: [
                  const Icon(Icons.cloud_off, size: 16),
                  const SizedBox(width: 8),
                  Expanded(child: Text(t('msg_trabajos_sin_conexion'), style: Theme.of(context).textTheme.bodySmall)),
                ])),
              const Divider(),
              for (final r in _locales)
                ListTile(
                  leading: const Icon(Icons.cloud_upload_outlined),
                  title: Text(r.titulo),
                  subtitle: Text(t('estado_pendiente_subir')),
                  trailing: const Icon(Icons.chevron_right),
                  onTap: () => _verTrabajo(r),
                ),
              for (final h in _trabajos)
                ListTile(
                  leading: const Icon(Icons.build_circle_outlined),
                  title: Text(_primeraLinea(h['detalles']?.toString())),
                  subtitle: Text('${h['titulo'] ?? ''}'),
                  trailing: const Icon(Icons.chevron_right),
                  onTap: () { try { _verTrabajo(Registro.fromJson(h)); } catch (_) {} },
                ),
              if (_locales.isEmpty && _trabajos.isEmpty)
                Padding(padding: const EdgeInsets.symmetric(vertical: 12),
                    child: Text(tt('msg_sin_trabajos_maquina', 'No hay trabajos de esta máquina guardados en el móvil.'))),
            ])),
    );
  }
}
