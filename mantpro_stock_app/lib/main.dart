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

import 'dart:async';
import 'dart:convert';
import 'package:flutter/material.dart';
import 'package:flutter_local_notifications/flutter_local_notifications.dart';
import 'package:flutter_timezone/flutter_timezone.dart';
import 'package:http/http.dart' as http;
import 'package:mobile_scanner/mobile_scanner.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:timezone/data/latest_all.dart' as tz;
import 'package:timezone/timezone.dart' as tz;
import 'i18n/strings.dart';
import 'pantalla_elegir_idioma.dart';
import 'actualizador.dart';
import 'servicio_conexion.dart';
import 'conexion_segura.dart';
import 'aviso_certificado.dart';
import 'api.dart';
import 'modelos.dart' show formatearCantidad;
import 'identidad_datos.dart';
import 'rutas_servidor.dart';
import 'sincronizador.dart';
import 'almacenes.dart';
import 'anuncios.dart';
import 'pantallas/pantalla_almacen.dart';
import 'pantallas/pantalla_buscar.dart';
import 'pantallas/pantalla_bajo_minimo.dart';
import 'pantallas/pantalla_comprobar_stock.dart';

// --- GESTOR DE TEMA GLOBAL ---
final ValueNotifier<ThemeMode> themeNotifier = ValueNotifier(ThemeMode.dark);

// Permite navegar a la pantalla de comprobación de stock al pulsar la
// notificación diaria, tanto si la app ya estaba abierta como si se lanza
// desde cero (ver getNotificationAppLaunchDetails en main()).
final GlobalKey<NavigatorState> navigatorKeyStock = GlobalKey<NavigatorState>();
const String _payloadComprobarStock = 'comprobar_stock';

final FlutterLocalNotificationsPlugin pluginNotificaciones = FlutterLocalNotificationsPlugin();

void _alPulsarNotificacion(NotificationResponse respuesta) {
  // Sin idioma elegido aún, la pantalla de idioma va primero (y la comprobación
  // saldría en el idioma provisional): no se abre encima.
  if (respuesta.payload == _payloadComprobarStock && idiomaElegidoNotifier.value) {
    navigatorKeyStock.currentState?.push(
        MaterialPageRoute(builder: (_) => const PantallaComprobarStock()));
  }
}

// Avisa con un diálogo cuando la sincronización en segundo plano descubre que
// el PC ha rechazado algún cambio pendiente por falta de permisos (p. ej. el
// admin le ha quitado al usuario el rol de almacén). Sin este aviso el cambio
// se perdería en silencio, ya que se descarta de la cola al no tener sentido
// reintentarlo.
void _alDenegarPermiso() {
  final mensajes = permisoDenegadoNotifier.value;
  if (mensajes.isEmpty) return;
  final context = navigatorKeyStock.currentState?.overlay?.context;
  if (context == null) return;
  showDialog(
    context: context,
    builder: (_) => AlertDialog(
      title: Text(tt('titulo_sin_permiso', 'Cambios no aplicados')),
      content: Text(
          '${tt('msg_sin_permiso_almacen', 'Tu usuario ya no tiene permiso para gestionar el almacén, así que el PC ha rechazado estos cambios pendientes:')}\n\n${mensajes.join('\n')}'),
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

// Cambios sin enviar hechos con otros datos (ver identidad_datos.dart): nunca se envían ni se borran solos.
bool _datosDistintosAbierto = false;
DateTime? _datosDistintosAplazado;   // cerrado sin elegir: no se repite en cada envío

Future<void> _alDatosDistintos() async {
  if (_datosDistintosAbierto || !AuthService.autenticado) return;
  final aplazado = _datosDistintosAplazado;
  if (aplazado != null && DateTime.now().difference(aplazado) < const Duration(minutes: 5)) return;
  final prefs = await SharedPreferences.getInstance();
  if (_datosDistintosAbierto || !datosDistintos(prefs, hayPendientes: hayCambiosSinEnviar(prefs))) return;
  final context = navigatorKeyStock.currentState?.overlay?.context;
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
      final ip = prefs.getString('pc_ip_url');
      if (ip == null) return;
      final retenidos = await StockSincronizador.enviarIgualmente(ip);
      final ctx = navigatorKeyStock.currentState?.overlay?.context;
      if (retenidos > 0 && ctx != null && ctx.mounted) {
        await showDialog(
          context: ctx,
          builder: (ctx) => AlertDialog(
            content: Text(t('datos_retenidos_msg').replaceAll('{n}', '$retenidos')),
            actions: [TextButton(onPressed: () => Navigator.pop(ctx), child: Text(tt('btn_aceptar', 'Aceptar')))],
          ),
        );
      }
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
        await descartarCambiosSinEnviar();
        return;
      }
    }
    _datosDistintosAplazado = DateTime.now();
  } finally {
    _datosDistintosAbierto = false;
  }
}

// Avisos de la cola: revisiones descartadas porque su almacén se borró en el PC, altas guardadas
// en otro almacén y movimientos que el PC ha rechazado (stock insuficiente...). El aviso se guarda
// en SharedPreferences (kStockAvisosCola), así que no se pierde si la app no
// está en primer plano cuando se sincroniza: se muestra al volver a ella o al abrirla.
bool _mostrandoAvisosCola = false;

Future<void> mostrarAvisosCola() async {
  if (_mostrandoAvisosCola) return;
  final estado = WidgetsBinding.instance.lifecycleState;
  if (estado != null && estado != AppLifecycleState.resumed) {
    return;
  }
  final prefs = await SharedPreferences.getInstance();
  final avisos = leerColaMapas(prefs, kStockAvisosCola);
  if (avisos.isEmpty) return;
  final context = navigatorKeyStock.currentState?.overlay?.context;
  if (context == null) return;
  _mostrandoAvisosCola = true;
  final lineas = avisos.map((a) {
    final nombre = (a['almacen'] ?? '').toString();
    if (a['tipo'] == 'movimiento') {
      final articulo = (a['articulo'] ?? '').toString();
      final cantidad = formatearCantidad(double.tryParse('${a['cantidad']}') ?? 0);
      final articuloTexto = articulo.isEmpty ? tt('lbl_articulo', 'Artículo') : articulo;
      if (a['error'] == 'stock_insuficiente') {
        return tt('msg_movimiento_sin_stock', 'La salida de {cantidad} de {articulo} no se ha aplicado porque en el PC no había stock suficiente. Ahora se muestra el stock del PC.')
            .replaceAll('{cantidad}', cantidad)
            .replaceAll('{articulo}', articuloTexto);
      }
      final mensaje = (a['mensaje'] ?? '').toString();
      return tt('msg_movimiento_rechazado', 'El movimiento de {cantidad} de {articulo} no se ha aplicado porque el PC lo ha rechazado: {motivo}')
          .replaceAll('{cantidad}', cantidad)
          .replaceAll('{articulo}', articuloTexto)
          .replaceAll('{motivo}', mensaje.isEmpty ? (a['error'] ?? '').toString() : mensaje);
    }
    if (a['tipo'] == 'alta') {
      return tt('msg_alta_almacen_cambiado', 'El artículo {articulo} se ha guardado en el almacén {destino} porque el almacén {almacen} se borró en el PC.')
          .replaceAll('{articulo}', (a['articulo'] ?? '').toString())
          .replaceAll('{destino}', (a['destino'] ?? '').toString())
          .replaceAll('{almacen}', nombre.isEmpty ? tt('lbl_almacen', 'Almacén') : nombre);
    }
    return tt('msg_revision_descartada', 'La revisión del almacén {almacen} del {fecha} se ha descartado porque ese almacén se borró en el PC.')
        .replaceAll('{almacen}', nombre.isEmpty ? tt('lbl_almacen', 'Almacén') : nombre)
        .replaceAll('{fecha}', (a['fecha'] ?? '').toString());
  }).join('\n\n');
  try {
    await showDialog(
      // ignore: use_build_context_synchronously
      context: context,
      barrierDismissible: false,
      builder: (ctx) => AlertDialog(
        title: Text(tt('titulo_avisos_cola', 'Aviso de sincronización')),
        content: Text(lineas),
        actions: [
          TextButton(onPressed: () => Navigator.pop(ctx), child: Text(tt('btn_aceptar', 'Aceptar'))),
        ],
      ),
    );
    // Solo se quitan los que se han mostrado: puede haber llegado otro mientras tanto.
    final actuales = leerColaMapas(prefs, kStockAvisosCola);
    await prefs.setString(kStockAvisosCola, json.encode(actuales.skip(avisos.length).toList()));
  } finally {
    _mostrandoAvisosCola = false;
  }
}

// --- EVALUADOR DIARIO DE LA NOTIFICACIÓN DE COMPROBACIÓN DE STOCK ---
// Se reevalúa cada vez que se sincroniza con el PC: si no hay ningún
// material dado de alta en el almacén no tiene sentido pedir que se
// compruebe el stock, así que se cancela el aviso hasta que haya alguno.
Future<void> evaluarNotificacionStock() async {
  final prefs = await SharedPreferences.getInstance();
  bool hayMateriales = false;
  final cache = prefs.getString(kStockCacheMateriales);
  if (cache != null) {
    try {
      final datos = json.decode(cache);
      hayMateriales = (datos['materiales'] as List).isNotEmpty;
    } catch (_) {}
  }

  // Ciclo del almacén elegido (diario, semanal o mensual); sin revisión activa
  // en su sede, no hay recordatorio.
  final config = RevisionAlmacen.delElegido();
  if (hayMateriales && config.activa) {
    final androidDetails = AndroidNotificationDetails(
      'canal_stock', tt('canal_notif_stock', 'Comprobación de stock'),
      channelDescription: tt('canal_notif_stock_desc_ciclo', 'Recordatorio de la revisión del almacén a las 8:00'),
      importance: Importance.max, priority: Priority.high, icon: '@mipmap/ic_launcher');
    final platformDetails = NotificationDetails(android: androidDetails);

    // A las 8:00 del primer día del periodo: hoy (si aún no son las 8) o el
    // próximo. Diario y semanal se repiten solos; el mensual se vuelve a
    // programar cada vez que se evalúa (al abrir la app y al sincronizar),
    // porque los meses cortos cambian el día.
    tz.TZDateTime now = tz.TZDateTime.now(tz.local);
    DateTime dia = config.inicioPeriodo(now);
    tz.TZDateTime fechaProgramada = tz.TZDateTime(tz.local, dia.year, dia.month, dia.day, 8);
    if (fechaProgramada.isBefore(now)) {
      dia = config.siguientePeriodo(now);
      fechaProgramada = tz.TZDateTime(tz.local, dia.year, dia.month, dia.day, 8);
    }

    await pluginNotificaciones.zonedSchedule(
      id: 1,
      title: tt('notif_stock_titulo', '📦 Comprobación de stock'),
      body: tt('notif_stock_cuerpo_n', 'Revisa el stock de {n} materiales del almacén.')
          .replaceAll('{n}', '${config.articulos}'),
      scheduledDate: fechaProgramada,
      notificationDetails: platformDetails,
      androidScheduleMode: AndroidScheduleMode.exactAllowWhileIdle,
      matchDateTimeComponents: config.ciclo == 'semanal'
          ? DateTimeComponents.dayOfWeekAndTime
          : config.ciclo == 'mensual'
              ? null
              : DateTimeComponents.time,
      payload: _payloadComprobarStock,
    );
  } else {
    await pluginNotificaciones.cancel(id: 1);
  }
}

// --- COMPROBADOR DE ACTUALIZACIONES (GitHub Releases) ---
// IMPORTANTE: sube este número cada vez que publiques un nuevo release en GitHub (tag vX.Y.Z),
// así la app sabrá que la instalada se ha quedado atrás. Comparte repositorio con MantPro.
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
    if (!forzar && descartada == tag) return;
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
          descargarEInstalar(context, data, 'MantProStock.apk');
        }),
      ],
    ));
  } catch (e) { if (forzar && context.mounted) _mostrarSnackSinNovedad(context, error: true); } // sin conexión o GitHub caído: no molestamos
}

void _mostrarSnackSinNovedad(BuildContext context, {required bool error}) {
  ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(error ? t("msg_sin_actualizaciones_sin_conexion") : t("msg_ya_ultima_version").replaceAll('{version}', kAppVersion))));
}

void main() async {
  WidgetsFlutterBinding.ensureInitialized();
  // Conexión cifrada con el PC (ver conexion_segura.dart): antes de
  // cualquier petición. Si este móvil se vinculó por HTTP con un PC que ya
  // tiene HTTPS, pasa aquí a HTTPS, antes de que ninguna pantalla lea la
  // dirección del PC (sin conexión no espera más de un segundo).
  await iniciarConexionSegura();
  final ipGuardada = (await SharedPreferences.getInstance()).getString('pc_ip_url');
  if (ipGuardada != null && ipGuardada.isNotEmpty) await migrarAHttps(ipGuardada);
  // Rutas del PC y de la nube: se recuerda la activa y se vuelve a decidir sin esperar (la app es offline).
  await RutasServidor.cargar();
  await AlmacenesCache.cargar();
  await SedesStock.cargar();   // almacenes que ve y el elegido (sin conexión)
  unawaited(RutasServidor.resolver(forzar: true));

  tz.initializeTimeZones();
  try {
    final zonaActual = await FlutterTimezone.getLocalTimezone();
    tz.setLocalLocation(tz.getLocation(zonaActual));
  } catch (e) {
    tz.setLocalLocation(tz.getLocation('Europe/Madrid'));
  }

  const initSettingsAndroid = AndroidInitializationSettings('@mipmap/ic_launcher');
  const initSettings = InitializationSettings(android: initSettingsAndroid);
  await pluginNotificaciones.initialize(
      settings: initSettings, onDidReceiveNotificationResponse: _alPulsarNotificacion);

  final androidImpl = pluginNotificaciones
      .resolvePlatformSpecificImplementation<AndroidFlutterLocalNotificationsPlugin>();
  await androidImpl?.requestNotificationsPermission();
  await androidImpl?.requestExactAlarmsPermission();

  final prefs = await SharedPreferences.getInstance();
  final bool isDark = prefs.getBool('is_dark_mode') ?? true;
  themeNotifier.value = isDark ? ThemeMode.dark : ThemeMode.light;
  await cargarIdiomaGuardado();
  // Después de cargar el idioma: el nombre del canal de su notificación va traducido.
  ServicioConexion.inicializar();
  // El nombre del canal sigue al idioma (el primero puede ser el provisional)
  idiomaNotifier.addListener(ServicioConexion.retraducir);
  await AuthService.cargar();
  sesionNotifier.value = AuthService.autenticado;
  permisoDenegadoNotifier.addListener(_alDenegarPermiso);
  runApp(const MyApp());

  // Si la app se ha abierto pulsando la notificación estando cerrada del
  // todo, el callback de arriba no llega a tiempo: hay que comprobarlo aparte.
  final detalles = await pluginNotificaciones.getNotificationAppLaunchDetails();
  if (detalles?.didNotificationLaunchApp == true && detalles?.notificationResponse != null) {
    _alPulsarNotificacion(detalles!.notificationResponse!);
  }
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
              navigatorKey: navigatorKeyStock,
              home: ValueListenableBuilder<bool>(
                valueListenable: idiomaElegidoNotifier,
                builder: (_, elegido, __) => elegido ? const AuthGate() : const PantallaElegirIdioma(),
              ),
              debugShowCheckedModeBanner: false,
              title: "MantPro Stock",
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

// ==========================================================================
// PANTALLAS DE ACCESO
// ==========================================================================

/// Abre el escáner de vinculación desde el aviso «El PC ha cambiado»: guarda el PC del QR nuevo (que limpia el
/// aviso) y vuelve a sincronizar.
Future<void> reescanearVinculacion(BuildContext context) async {
  final leido = await Navigator.push<String>(context, MaterialPageRoute(builder: (_) => const QRScanScreen()));
  final ip = await guardarVinculacion(leido);
  if (ip == null) return;
  final prefs = await SharedPreferences.getInstance();
  await prefs.setString('pc_ip_url', ip);
  unawaited(StockSincronizador.sincronizarTodo(ip, silencioso: true));
}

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
        if (haySesion) return const MainScreen();
        return LoginScreen(key: ValueKey(_vinculaciones), ip: _ip, onVincular: _vincular);
      },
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

  Future<void> _entrar() async {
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
        widget.ip!, _usuario.text.trim(), _password.text);
    if (!mounted) return;
    setState(() { _cargando = false; _error = error == kErrorCertificadoCambiado ? null : error; });
    if (error == kErrorCertificadoCambiado) {
      await mostrarAvisoCertificado(context, () async => widget.onVincular());
    }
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
                Icon(Icons.warehouse, size: 88, color: tema.colorScheme.primary),
                const SizedBox(height: 16),
                Text(tt('app_titulo', 'MantPro Stock'), style: tema.textTheme.headlineSmall),
                const SizedBox(height: 4),
                Text(
                  tt('login_subtitulo', 'Identifícate para gestionar el almacén'),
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
                if (_error != null) ...[
                  const SizedBox(height: 12),
                  Text(_error!,
                      style: TextStyle(color: tema.colorScheme.error),
                      textAlign: TextAlign.center),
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

class QRScanScreen extends StatefulWidget {
  const QRScanScreen({super.key});
  @override
  State<QRScanScreen> createState() => _QRScanScreenState();
}

class _QRScanScreenState extends State<QRScanScreen> {
  bool _s = false;
  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: Text(t("title_qr"))),
      body: MobileScanner(onDetect: (c) {
        if (!_s && c.barcodes.isNotEmpty && c.barcodes.first.rawValue != null) {
          setState(() => _s = true);
          Navigator.pop(context,
              c.barcodes.first.rawValue!);
        }
      }),
    );
  }
}

// ==========================================================================
// PANTALLA PRINCIPAL: Almacén / Buscar / Bajo mínimo
// ==========================================================================
class MainScreen extends StatefulWidget {
  const MainScreen({super.key});
  @override
  State<MainScreen> createState() => _MainScreenState();
}

class _MainScreenState extends State<MainScreen> with WidgetsBindingObserver {
  int _indiceActual = 0;
  late final List<Widget> _pantallas;
  Timer? _timerSincronizacion;
  Timer? _timerLatido;
  /// Barra fina bajo la barra superior mientras se sincroniza al abrir la app.
  final ValueNotifier<bool> _sincronizando = ValueNotifier(false);

  @override
  void initState() {
    super.initState();
    _pantallas = const [
      PantallaAlmacen(),
      PantallaBuscar(),
      PantallaBajoMinimo(),
    ];
    WidgetsBinding.instance.addPostFrameCallback((_) => comprobarActualizacionGitHub(context));
    avisosColaNotifier.addListener(mostrarAvisosCola);
    WidgetsBinding.instance.addPostFrameCallback((_) => mostrarAvisosCola());
    // Cambios sin enviar hechos con otros datos (al entrar, al abrir la app o al enviar): se pregunta.
    datosDistintosNotifier.addListener(_alDatosDistintos);
    WidgetsBinding.instance.addPostFrameCallback((_) {
      _datosDistintosAplazado = null;
      _alDatosDistintos();
    });
    // Igual que en mantenimiento_app: se reevalúa siempre que se abre la
    // pantalla principal y cada vez que se sincronizan datos, sin depender de
    // que en ese momento haya sesión o PC vinculado (se basa en la caché
    // local de materiales, que puede llevar tiempo guardada).
    evaluarNotificacionStock();
    datosSincronizadosNotifier.addListener(_alSincronizarDatos);
    almacenElegidoNotifier.addListener(_alSincronizarDatos);   // otro almacén, otro ciclo
    _sincronizarAlArrancar();
    WidgetsBinding.instance.addObserver(this);
    _iniciarTemporizadores(enPantalla: true);
    // En segundo plano la app sigue sincronizando (y el PC la ve "En línea")
    // gracias al servicio en primer plano, con su notificación permanente.
    ServicioConexion.iniciar(conectado: ConexionPC.estado.value == true);
    ServicioConexion.escucharCerrar(avisarDesconexionPC);
    ConexionPC.estado.addListener(_alCambiarConexion);
    RutasServidor.enNube.addListener(_alCambiarRuta);
  }

  void _alCambiarConexion() => ServicioConexion.actualizar(ConexionPC.estado.value == true);

  /// Cambio de ruta (PC <-> nube): se olvida lo recordado de la ruta anterior y se actualiza la notificación.
  void _alCambiarRuta() {
    ConexionPC.olvidarEstado();
    ServicioConexion.actualizar(ConexionPC.estado.value == true);
  }

  /// Mientras la app está abierta: cada 25 s reintenta enviar lo pendiente y
  /// refresca los roles del usuario (para detectar sin reconectar cambios
  /// hechos desde el PC, p.ej. que le den permiso de almacén a un técnico), y
  /// cada 5 s un latido ligero para que el PC sepa que sigue conectada. En
  /// segundo plano, cada 60 s y cada 30 s, para gastar menos batería (el PC
  /// adapta su margen al ritmo de cada móvil).
  void _iniciarTemporizadores({required bool enPantalla}) {
    _pararTemporizadores();
    _timerSincronizacion = Timer.periodic(Duration(seconds: enPantalla ? 25 : 60), (_) => _sincronizarPeriodico());
    _timerLatido = Timer.periodic(Duration(seconds: enPantalla ? 5 : 30), (_) => latidoPC());
  }

  void _pararTemporizadores() {
    _timerSincronizacion?.cancel();
    _timerLatido?.cancel();
  }

  /// En segundo plano sigue sincronizando, más espaciado; solo al cerrarse
  /// del todo deja de llamar al PC y se lo avisa.
  @override
  void didChangeAppLifecycleState(AppLifecycleState estado) {
    if (estado == AppLifecycleState.paused) {
      _iniciarTemporizadores(enPantalla: false);
    } else if (estado == AppLifecycleState.resumed) {
      _iniciarTemporizadores(enPantalla: true);
      latidoPC();
      unawaited(_sincronizarPeriodico());
      mostrarAvisosCola();
      // Por si ha cambiado el día: el globo de la revisión pasa a la de hoy.
      if (mounted) setState(() {});
    } else if (estado == AppLifecycleState.detached) {
      _pararTemporizadores();
      avisarDesconexionPC();
      ServicioConexion.detener();
    }
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    datosSincronizadosNotifier.removeListener(_alSincronizarDatos);
    avisosColaNotifier.removeListener(mostrarAvisosCola);
    datosDistintosNotifier.removeListener(_alDatosDistintos);
    almacenElegidoNotifier.removeListener(_alSincronizarDatos);
    _pararTemporizadores();
    _sincronizando.dispose();
    // Al cerrar sesión desaparece esta pantalla: sin sesión no hay nada que
    // mantener vivo en segundo plano.
    ConexionPC.estado.removeListener(_alCambiarConexion);
    RutasServidor.enNube.removeListener(_alCambiarRuta);
    ServicioConexion.dejarDeEscuchar();
    ServicioConexion.detener();
    super.dispose();
  }

  void _alSincronizarDatos() => evaluarNotificacionStock();

  Future<void> _sincronizarAlArrancar() async {
    final prefs = await SharedPreferences.getInstance();
    final ip = prefs.getString('pc_ip_url');
    if (ip == null || !AuthService.autenticado) return;
    _sincronizando.value = true;
    try {
      await StockSincronizador.sincronizarTodo(ip);
    } catch (_) {
      // Sin conexión con el PC: se sigue trabajando con la caché local.
    } finally {
      _sincronizando.value = false;
    }
    evaluarNotificacionStock();
    // Anuncios de MantPro Cloud aún no entendidos (de lo guardado: también sin conexión)
    if (mounted) unawaited(Anuncios.mostrarPendientes(context, AuthService.login));
  }

  Future<void> _sincronizarPeriodico() async {
    final prefs = await SharedPreferences.getInstance();
    final ip = prefs.getString('pc_ip_url');
    if (ip == null || !AuthService.autenticado) return;
    try {
      await StockSincronizador.sincronizarTodo(ip, silencioso: true);
    } catch (_) {}
    evaluarNotificacionStock();
    // Anuncios de MantPro Cloud aún no entendidos (de lo guardado: también sin conexión)
    if (mounted) unawaited(Anuncios.mostrarPendientes(context, AuthService.login));
  }

  Future<void> _cerrarSesion() async {
    final confirmar = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: Text(tt('btn_cerrar_sesion', 'Cerrar sesión')),
        content: Text(tt('msg_cerrar_sesion', '¿Seguro que quieres cerrar la sesión?')),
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

  /// Botón para abrir la revisión diaria del almacén sin depender de la
  /// notificación de las 8:00 (si se cerró sin terminar, o se descartó el
  /// aviso). La pantalla retoma la revisión de hoy con los mismos artículos y
  /// lo ya revisado. Mientras falte alguno, el globo dice cuántos quedan; se
  /// refresca solo al marcar un artículo (guardarRevision avisa del cambio).
  Widget _botonRevision() {
    return ValueListenableBuilder<int>(
      valueListenable: datosSincronizadosNotifier,
      builder: (_, __, ___) => FutureBuilder<Map<String, dynamic>?>(
        future: StockApi.revisionActual(),
        builder: (_, snap) {
          final lineas = (snap.data?['lineas'] as List?) ?? const [];
          final faltan = lineas.where((l) => l['revisado'] != true).length;
          return IconButton(
            tooltip: t("lbl_revision_stock"),
            icon: Badge(
              isLabelVisible: faltan > 0,
              label: Text('$faltan'),
              child: const Icon(Icons.fact_check),
            ),
            onPressed: () async {
              await Navigator.of(context).push(
                  MaterialPageRoute(builder: (_) => const PantallaComprobarStock()));
              if (mounted) setState(() {});
            },
          );
        },
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    bool isDark = Theme.of(context).brightness == Brightness.dark;
    return ValueListenableBuilder<String>(
      valueListenable: idiomaNotifier,
      builder: (context, idiomaActual, _) {
        final titulos = [
          t("tab_almacen"),
          t("tab_buscar"),
          t("tab_bajo_minimo"),
        ];
        return Scaffold(
          // Título solo en su línea y debajo los iconos, más la barra fina de sincronización
          appBar: AppBar(
            title: Text(titulos[_indiceActual]),
            bottom: PreferredSize(
              preferredSize: const Size.fromHeight(51),
              child: Column(mainAxisSize: MainAxisSize.min, children: [
                SizedBox(height: 48, child: Align(alignment: Alignment.centerRight, child: SingleChildScrollView(
                  scrollDirection: Axis.horizontal,
                  child: Row(mainAxisSize: MainAxisSize.min, children: [
            // Al cambiar de almacén: se enseña al momento lo guardado de ese almacén y se baja lo último
            BotonAlmacen(alCambiar: () { datosSincronizadosNotifier.value++; _sincronizarPeriodico(); }),
            _botonRevision(),
            IconButton(tooltip: t("tooltip_buscar_actualizaciones"), icon: const Icon(Icons.system_update), onPressed: () => comprobarActualizacionGitHub(context, forzar: true)),
            IconButton(icon: const Icon(Icons.language), onPressed: _mostrarSelectorIdioma),
            IconButton(icon: Icon(isDark ? Icons.light_mode : Icons.dark_mode), onPressed: _toggleTheme),
            PopupMenuButton<String>(
              // Verde con conexión al PC, rojo sin ella (también mientras no
              // se ha comprobado todavía, al arrancar).
              icon: ListenableBuilder(
                listenable: Listenable.merge([ConexionPC.estado, certificadoCambiado]),
                builder: (_, __) => Icon(Icons.account_circle,
                    color: certificadoCambiado.value != null ? Colors.orange
                        : ConexionPC.estado.value == true ? Colors.green : Colors.red),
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
                if (certificadoCambiado.value != null && ConexionPC.estado.value != true)
                  PopupMenuItem<String>(
                    value: 'cert',
                    child: Text('⚠️ ${t('cert_cambiado_titulo')}'),
                  )
                else
                PopupMenuItem<String>(
                  enabled: false,
                  child: Text(ConexionPC.estado.value == true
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
                  ]),
                ))),
                ValueListenableBuilder<bool>(
                  valueListenable: _sincronizando,
                  builder: (_, activo, __) => activo
                      ? const LinearProgressIndicator(minHeight: 3)
                      : const SizedBox(height: 3),
                ),
              ]),
            ),
          ),
          body: IndexedStack(index: _indiceActual, children: _pantallas),
          bottomNavigationBar: BottomNavigationBar(
            currentIndex: _indiceActual,
            type: BottomNavigationBarType.fixed,
            onTap: (index) => setState(() => _indiceActual = index),
            items: [
              BottomNavigationBarItem(icon: const Icon(Icons.warehouse), label: t("tab_almacen")),
              BottomNavigationBarItem(icon: const Icon(Icons.search), label: t("tab_buscar")),
              BottomNavigationBarItem(icon: const Icon(Icons.warning_amber), label: t("tab_bajo_minimo")),
            ],
          ),
        );
      },
    );
  }
}
