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

/// Avisos con la app cerrada: una consulta periódica en segundo plano (workmanager, cada ~15 min y solo con
/// red) a `GET /api/novedades` del PC o la nube, que lanza una notificación local cuando al técnico le asignan
/// un pendiente o aparece uno urgente (prioridad Alta o Crítica) que puede ver.
///
/// La app sigue siendo 100 % offline: esto SOLO avisa; los datos llegan por la sincronización normal. Cualquier
/// fallo en segundo plano (sin red, 401, JSON raro...) acaba en silencio, sin reintentos agresivos ni avisos.
library;

import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:ui' show DartPluginRegistrant;

import 'package:flutter/widgets.dart';
import 'package:flutter_local_notifications/flutter_local_notifications.dart';
import 'package:http/http.dart' as http;
import 'package:path_provider/path_provider.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:workmanager/workmanager.dart';

import 'conexion_segura.dart';
import 'i18n/strings.dart';
import 'main.dart';
import 'rutas_servidor.dart';

/// Nombre único de la tarea periódica en workmanager.
const String tareaAvisosFondo = 'mantpro_novedades';

/// Fichero (en los documentos de la app) con los ids ya conocidos de cada lista y si el token dejó de valer.
/// NO va en SharedPreferences: primer plano y tarea de fondo son isolates distintos y hacer `reload()` de las
/// preferencias en primer plano pisaría su caché (las colas offline que la app escribe justo después).
const String ficheroConocidos = 'novedades_conocidos.json';
/// Claves de versiones anteriores, que guardaban los conocidos en SharedPreferences (se borran sin migrar).
const List<String> _clavesConocidosAntiguas = ['novedades_conocidos_asignados', 'novedades_conocidos_urgentes'];

/// Con más avisos que esto en una pasada se manda uno solo, agrupado.
const int maxAvisosIndividuales = 3;
/// Id de la notificación agrupada; las individuales usan [_idBaseNotificacion] + id del pendiente (el 1 es
/// el aviso diario de las 8:00).
const int idNotificacionAgrupada = 99999;
const int _idBaseNotificacion = 100000;

const String _canalTareas = 'canal_tareas';

enum TipoAviso { asignado, urgente }

/// Un pendiente del que hay que avisar.
class AvisoNovedad {
  final int id;
  final String titulo;
  final String maquina;
  final String prioridad;
  final TipoAviso tipo;
  const AvisoNovedad(this.id, this.titulo, this.maquina, this.prioridad, this.tipo);
}

/// Resultado de [calcularNovedades]: qué avisar y los nuevos conjuntos de conocidos.
class ResultadoNovedades {
  final List<AvisoNovedad> avisos;
  final Set<int> conocidosAsignados;
  final Set<int> conocidosUrgentes;
  const ResultadoNovedades(this.avisos, this.conocidosAsignados, this.conocidosUrgentes);
}

/// Prioridades que cuentan como urgentes (códigos fijos de la BD).
bool esPrioridadUrgente(String? prioridad) => prioridad == 'Alta' || prioridad == 'Crítica';

int? _idDe(Map m) {
  final v = m['id'];
  return v is num ? v.toInt() : null;
}

AvisoNovedad _aviso(Map m, int id, TipoAviso tipo) => AvisoNovedad(
    id, '${m['titulo'] ?? ''}', '${m['maquina'] ?? ''}', '${m['prioridad'] ?? ''}', tipo);

/// Compara las listas actuales del servidor con los ids ya conocidos. PURA (sin red ni disco).
///
/// - Un conjunto de conocidos `null` es la primera vez: de esa lista no se avisa, solo se guarda.
/// - Se avisa de lo que no estaba en los conocidos de su lista. Los nuevos conocidos son los ids ACTUALES
///   de cada lista, así lo que deja de estar asignado y se vuelve a asignar avisa otra vez.
/// - Un pendiente nuevo en las dos listas da un solo aviso, de tipo asignado.
ResultadoNovedades calcularNovedades({
  required Set<int>? conocidosAsignados,
  required Set<int>? conocidosUrgentes,
  required List<Map> asignados,
  required List<Map> urgentes,
}) {
  final avisos = <AvisoNovedad>[];
  final idsAsignados = <int>{};
  final idsUrgentes = <int>{};
  final yaAvisados = <int>{};
  for (final m in asignados) {
    final id = _idDe(m);
    if (id == null) continue;
    idsAsignados.add(id);
    if (conocidosAsignados != null && !conocidosAsignados.contains(id) && yaAvisados.add(id)) {
      avisos.add(_aviso(m, id, TipoAviso.asignado));
    }
  }
  for (final m in urgentes) {
    final id = _idDe(m);
    if (id == null) continue;
    idsUrgentes.add(id);
    if (conocidosUrgentes != null && !conocidosUrgentes.contains(id) && yaAvisados.add(id)) {
      avisos.add(_aviso(m, id, TipoAviso.urgente));
    }
  }
  return ResultadoNovedades(avisos, idsAsignados, idsUrgentes);
}

/// Cómo se muestran los avisos de una pasada: uno por pendiente, o (con más de [maxAvisosIndividuales])
/// una sola notificación agrupada con el recuento. PURA.
({List<AvisoNovedad> individuales, int agrupados}) planificarAvisos(List<AvisoNovedad> avisos) {
  if (avisos.length > maxAvisosIndividuales) return (individuales: const <AvisoNovedad>[], agrupados: avisos.length);
  return (individuales: avisos, agrupados: 0);
}

// ---------------------------------------------------------------- estado guardado (fichero propio)

/// Lo que se recuerda entre pasadas: ids conocidos de cada lista (null = primera vez, aún no se ha visto
/// ninguna) y si el servidor rechazó el token (401) para no insistir sin red hasta volver a iniciar sesión.
class EstadoNovedades {
  final Set<int>? asignados;
  final Set<int>? urgentes;
  final bool tokenInvalido;
  const EstadoNovedades({this.asignados, this.urgentes, this.tokenInvalido = false});

  Map<String, dynamic> toJson() => {
        if (asignados != null) 'asignados': (asignados!.toList()..sort()),
        if (urgentes != null) 'urgentes': (urgentes!.toList()..sort()),
        'token_invalido': tokenInvalido,
      };

  factory EstadoNovedades.fromJson(Map<String, dynamic> j) {
    Set<int>? ids(Object? v) => v is List ? v.whereType<num>().map((n) => n.toInt()).toSet() : null;
    return EstadoNovedades(asignados: ids(j['asignados']), urgentes: ids(j['urgentes']), tokenInvalido: j['token_invalido'] == true);
  }

  EstadoNovedades copiaCon({Set<int>? asignados, Set<int>? urgentes, bool? tokenInvalido}) => EstadoNovedades(
      asignados: asignados ?? this.asignados, urgentes: urgentes ?? this.urgentes, tokenInvalido: tokenInvalido ?? this.tokenInvalido);
}

/// Dónde está el fichero: se cambia en las pruebas.
Future<File> Function() ficheroNovedades = () async {
  final dir = await getApplicationDocumentsDirectory();
  return File('${dir.path}/$ficheroConocidos');
};

/// Lee el estado; sin fichero o con el fichero roto devuelve el estado vacío (primera vez).
Future<EstadoNovedades> leerEstadoNovedades() async {
  try {
    final f = await ficheroNovedades();
    if (!await f.exists()) return const EstadoNovedades();
    final d = json.decode(await f.readAsString());
    return d is Map<String, dynamic> ? EstadoNovedades.fromJson(d) : const EstadoNovedades();
  } catch (_) {
    return const EstadoNovedades();
  }
}

/// Escritura atómica: fichero temporal y renombrado, para que el otro isolate nunca lea la mitad.
Future<void> guardarEstadoNovedades(EstadoNovedades e) async {
  final f = await ficheroNovedades();
  final tmp = File('${f.path}.tmp');
  await tmp.writeAsString(json.encode(e.toJson()), flush: true);
  await tmp.rename(f.path);
}

Future<void> _borrarClavesAntiguas() async {
  try {
    final prefs = await SharedPreferences.getInstance();
    for (final k in _clavesConocidosAntiguas) {
      if (prefs.containsKey(k)) await prefs.remove(k);
    }
  } catch (_) {}
}

/// Borra los conocidos y el aviso de token inválido (al cerrar sesión: el siguiente usuario empieza de cero y
/// no avisa la primera vez).
Future<void> borrarConocidosNovedades() async {
  try {
    final f = await ficheroNovedades();
    if (await f.exists()) await f.delete();
  } catch (_) {}
  await _borrarClavesAntiguas();
}

/// La app llama a esto cuando baja `/api/pendientes` en primer plano: lo asignado al usuario y lo urgente que
/// ya ha tenido delante no vuelve a avisarse en segundo plano. Añade a los conocidos (si eran null, los
/// inicializa con esto).
Future<void> marcarPendientesComoVistos(List<PendientePC> lista) async {
  try {
    final e = await leerEstadoNovedades();
    await guardarEstadoNovedades(e.copiaCon(
        asignados: {...?e.asignados, ...lista.where((p) => p.esMio).map((p) => p.id)},
        urgentes: {...?e.urgentes, ...lista.where((p) => esPrioridadUrgente(p.prioridad)).map((p) => p.id)}));
  } catch (_) {}   // solo evita un aviso de más: nunca debe romper la carga de pendientes
  await _borrarClavesAntiguas();
}

// ---------------------------------------------------------------- rutas y sesión (puro)

/// Una ruta a probar en segundo plano y cuánto esperarla.
class RutaNovedades {
  final String ruta;
  final Duration espera;
  const RutaNovedades(this.ruta, this.espera);
}

/// Rutas a probar por orden: la activa y, si la activa es la del PC y existe la de la nube, la nube de
/// respaldo (desde el fondo NO se cambia la ruta activa). PC 8 s, nube 20 s (arranca el trabajador de la empresa).
List<RutaNovedades> rutasParaNovedades({required String? activa, required String? nube}) {
  if (activa == null || activa.isEmpty) return const [];
  const esperaPc = Duration(seconds: 8), esperaNube = Duration(seconds: 20);
  final hayNube = nube != null && nube.isNotEmpty;
  if (hayNube && activa == nube) return [RutaNovedades(activa, esperaNube)];
  return [RutaNovedades(activa, esperaPc), if (hayNube) RutaNovedades(nube, esperaNube)];
}

/// Igual que `RutasServidor.sesionEnGracia`: un 401 NO es real si se entró hace menos de 15 minutos por la
/// OTRA ruta (el PC y la nube se pasan las sesiones con retraso). [inicio]/[inicioEnNube] son lo que apuntó
/// `marcarInicioSesion`.
bool sesionEnGraciaFondo({required String? inicio, required bool? inicioEnNube, required bool rutaEnNube, required DateTime ahora}) {
  final t0 = DateTime.tryParse(inicio ?? '');
  if (t0 == null || ahora.difference(t0) >= RutasServidor.graciaSesion) return false;
  return (inicioEnNube ?? false) != rutaEnNube;
}

// ---------------------------------------------------------------- notificaciones

NotificationDetails _detalles() => NotificationDetails(
    android: AndroidNotificationDetails(_canalTareas, t('notif_canal_tareas_nombre'),
        channelDescription: t('notif_canal_tareas_desc'),
        importance: Importance.high, priority: Priority.high, icon: '@mipmap/ic_launcher'));

String _cuerpo(AvisoNovedad a) {
  final prio = traducirPrioridad(a.prioridad);
  if (a.tipo == TipoAviso.urgente) return a.maquina.isNotEmpty ? a.maquina : prio;
  return a.maquina.isNotEmpty ? '${a.maquina} · $prio' : prio;
}

Future<void> _lanzarNotificaciones(List<AvisoNovedad> avisos) async {
  if (avisos.isEmpty) return;
  const ajustes = InitializationSettings(android: AndroidInitializationSettings('@mipmap/ic_launcher'));
  await pluginNotificaciones.initialize(settings: ajustes);
  final plan = planificarAvisos(avisos);
  if (plan.agrupados > 0) {
    await pluginNotificaciones.show(
        id: idNotificacionAgrupada,
        title: t('notif_tareas_nuevas_titulo').replaceAll('{n}', '${plan.agrupados}'),
        body: t('notif_tareas_nuevas_cuerpo'),
        notificationDetails: _detalles());
    return;
  }
  for (final a in plan.individuales) {
    final clave = a.tipo == TipoAviso.asignado ? 'notif_asignado_titulo' : 'notif_urgente_titulo';
    await pluginNotificaciones.show(
        id: _idBaseNotificacion + a.id,
        title: t(clave).replaceAll('{titulo}', a.titulo),
        body: _cuerpo(a),
        notificationDetails: _detalles());
  }
}

// ---------------------------------------------------------------- tarea en segundo plano

/// Punto de entrada de workmanager (corre en un isolate aparte, sin nada de la app inicializado).
@pragma('vm:entry-point')
void callbackDispatcher() {
  Workmanager().executeTask((tarea, datos) async {
    try {
      await consultarNovedades();
    } catch (_) {
      // Sin red, servidor caído, JSON raro...: en silencio y sin reintentos.
    }
    return true;
  });
}

/// ¿Sigue la misma sesión (mismo token y usuario) que al empezar la pasada? Si el técnico cerró sesión
/// mientras tanto, no se escribe ni se avisa de nada.
Future<bool> _sigueLaSesion(SharedPreferences prefs, String? token, int? usuarioId) async {
  await prefs.reload();
  await AuthService.cargar();
  return AuthService.autenticado && AuthService.token == token && AuthService.usuarioId == usuarioId;
}

/// Una pasada: pide `/api/novedades`, calcula lo nuevo, guarda los conocidos y lanza las notificaciones.
/// Cualquier fallo sale sin hacer nada. Con un 401 real NO cierra la sesión (eso lo decide la app al
/// abrirla): solo apunta `token_invalido` para no volver a llamar hasta iniciar sesión otra vez.
Future<void> consultarNovedades() async {
  WidgetsFlutterBinding.ensureInitialized();
  DartPluginRegistrant.ensureInitialized();
  await iniciarConexionSegura();   // fijación del certificado del PC: es por isolate
  final prefs = await SharedPreferences.getInstance();
  await prefs.reload();
  final ruta = prefs.getString(RutasServidor.claveActiva);
  await AuthService.cargar();
  if (ruta == null || ruta.isEmpty || !AuthService.autenticado) return;
  if ((await leerEstadoNovedades()).tokenInvalido) return;
  await cargarIdiomaGuardado();
  final token = AuthService.token;
  final usuarioId = AuthService.usuarioId;
  final nube = prefs.getString('ruta_nube');
  http.Response? res;
  for (final r in rutasParaNovedades(activa: ruta, nube: nube)) {
    try {
      final x = await http.get(Uri.parse('$esquemaPC://${r.ruta}/api/novedades'), headers: AuthService.cabeceras())
          .timeout(r.espera);
      if (x.statusCode == 401) {
        final enNube = nube != null && r.ruta == nube;
        if (sesionEnGraciaFondo(inicio: prefs.getString('ruta_inicio_sesion'), inicioEnNube: prefs.getBool('ruta_inicio_en_nube'),
            rutaEnNube: enNube, ahora: DateTime.now())) {
          continue;   // esa ruta aún no conoce la sesión: se prueba la otra
        }
        if (await _sigueLaSesion(prefs, token, usuarioId)) {
          await guardarEstadoNovedades((await leerEstadoNovedades()).copiaCon(tokenInvalido: true));
        }
        return;
      }
      if (x.statusCode == 200) { res = x; break; }
    } catch (_) {
      // red o tiempo agotado: se prueba la siguiente ruta, si la hay
    }
  }
  if (res == null) return;
  final datos = json.decode(res.body);
  if (datos is! Map || datos['asignados'] is! List || datos['urgentes'] is! List) return;
  if (!await _sigueLaSesion(prefs, token, usuarioId)) return;
  List<Map> lista(String k) => (datos[k] as List).whereType<Map>().toList();
  final estado = await leerEstadoNovedades();   // el primer plano pudo añadir conocidos mientras tanto
  final r = calcularNovedades(
      conocidosAsignados: estado.asignados,
      conocidosUrgentes: estado.urgentes,
      asignados: lista('asignados'),
      urgentes: lista('urgentes'));
  await guardarEstadoNovedades(estado.copiaCon(asignados: r.conocidosAsignados, urgentes: r.conocidosUrgentes));
  await _borrarClavesAntiguas();
  await _lanzarNotificaciones(r.avisos);
}

/// Registra la tarea periódica (cada 15 min, solo con red). Con `keep`, si ya estaba registrada no la toca.
/// Llamar con la sesión iniciada (al arrancar y al iniciar sesión); quita el aviso de token inválido. Nunca lanza.
Future<void> programarAvisosFondo() async {
  try {
    final e = await leerEstadoNovedades();
    if (e.tokenInvalido) await guardarEstadoNovedades(e.copiaCon(tokenInvalido: false));
  } catch (_) {}
  try {
    await Workmanager().initialize(callbackDispatcher);
    await Workmanager().registerPeriodicTask(tareaAvisosFondo, tareaAvisosFondo,
        frequency: const Duration(minutes: 15),
        constraints: Constraints(networkType: NetworkType.connected),
        existingWorkPolicy: ExistingPeriodicWorkPolicy.keep);
  } catch (_) {}
}

/// Al cerrar sesión: cancela la tarea y olvida los conocidos. Nunca lanza.
Future<void> cancelarAvisosFondo() async {
  try {
    await Workmanager().cancelByUniqueName(tareaAvisosFondo);
  } catch (_) {}
  await borrarConocidosNovedades();
}
