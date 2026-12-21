// -*- coding: utf-8 -*-
// SPDX-License-Identifier: AGPL-3.0-or-later
//
// MantPro Operarios - Tablet de avisos de trabajos pendientes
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

/// Conexión cifrada (HTTPS) con el PC.
///
/// El PC usa un certificado propio, que ninguna autoridad avala: el móvil
/// confía en él porque su huella SHA-256 le llega en el QR de vinculación y
/// la compara en cada conexión («pinning»). Así nadie en la WiFi puede leer
/// el tráfico ni hacerse pasar por el PC.
///
/// Los móviles vinculados con una versión anterior (QR sin huella, por HTTP)
/// pasan solos a HTTPS la primera vez que conectan ([migrarAHttps]).
///
/// Este fichero es igual en mantenimiento_app, mantpro_stock_app y mantpro_operarios_app.
library;

import 'dart:convert';
import 'dart:io';
import 'package:crypto/crypto.dart';
import 'package:flutter/foundation.dart';
import 'package:http/http.dart' as http;
import 'package:shared_preferences/shared_preferences.dart';

import 'i18n/strings.dart';
import 'rutas_servidor.dart';

/// «https» si el PC vinculado tiene huella guardada; «http» si no (PC con
/// una versión anterior de MantPro). Se usa en todas las direcciones del
/// PC: "$esquemaPC://$ip/api/...".
String esquemaPC = 'http';

/// Huella SHA-256 (hexadecimal) del certificado del PC vinculado.
String? huellaPC;

const _claveHuella = 'pc_huella';

/// Aviso de «el PC ha cambiado»: la huella del certificado que presenta el PC ya no coincide con la que se
/// guardó al vincular. Se limpia al vincular con un QR nuevo o al volver a ver el certificado bueno.
class CertificadoCambiado {
  final String huellaVista;
  final DateTime hora;
  const CertificadoCambiado(this.huellaVista, this.hora);
}

/// Distinto de null mientras el último certificado rechazado fue por huella distinta (nunca se acepta solo).
final ValueNotifier<CertificadoCambiado?> certificadoCambiado = ValueNotifier(null);

/// Qué hacer con un certificado del PC. [rechazar]: no hay huella guardada (nada que comparar, no es un
/// cambio). [rechazarPorCambio]: hay huella y es otra.
enum DecisionCertificado { aceptar, rechazar, rechazarPorCambio }

/// Llamar al empezar cada intento de conexión con el PC (login, sincronización): el aviso del certificado
/// no se arrastra de un intento anterior. Si el intento vuelve a fallar por la huella, se marca otra vez.
void empezarIntentoPC() {
  if (certificadoCambiado.value != null) certificadoCambiado.value = null;
}

/// Llamar al recibir una respuesta correcta del PC: si el certificado se había marcado como cambiado,
/// ya no lo está. (Con la nube activa la respuesta no es del PC y no cuenta.)
void alRecibirRespuestaDelPC() {
  if (certificadoCambiado.value != null && !RutasServidor.enNube.value) certificadoCambiado.value = null;
}

/// Host (sin puerto) del PC vinculado; null si no hay PC (vinculado solo con la nube).
String? hostPC;

/// Host de una ruta «ip:puerto» o «dominio/m/empresa».
String? hostDeRuta(String? ruta) {
  if (ruta == null || ruta.isEmpty) return null;
  var h = ruta.split('/').first;
  if (h.contains(':')) h = h.substring(0, h.lastIndexOf(':'));
  return h.isEmpty ? null : h.toLowerCase();
}

/// Actualiza [hostPC] con la ruta del PC (null si ya no hay PC). Lo llama RutasServidor al guardar la ruta.
void fijarRutaPC(String? ruta) => hostPC = hostDeRuta(ruta);

/// true si [host] es el del PC vinculado: solo para él vale la huella guardada y solo en él un certificado
/// distinto significa «el PC ha cambiado». Un certificado inválido de otro host (portal cautivo, inspección
/// TLS, imágenes externas) se rechaza sin más.
bool esHostDelPC(String host, String? hostGuardado) => hostGuardado != null && host.toLowerCase() == hostGuardado;

/// true si [url] apunta al host del PC vinculado (no a la nube ni a otro sitio): solo esas respuestas son latido del PC.
bool urlEsDelPc(Uri url) => esHostDelPC(url.host, hostPC);

/// Latido del PC: llamar al recibir cualquier respuesta HTTP de [url]; solo cuenta si es la ruta del PC.
void marcarLatidoSiEsDelPc(Uri url, int codigo) {
  if (urlEsDelPc(url)) RutasServidor.marcarRespuestaPc(exito: codigo < 500);
}

/// Comparación pura de la huella guardada con la que presenta el PC.
DecisionCertificado decidirCertificado(String? guardada, String vista) {
  if (guardada == null) return DecisionCertificado.rechazar;
  if (guardada.toLowerCase() == vista.toLowerCase()) return DecisionCertificado.aceptar;
  return DecisionCertificado.rechazarPorCambio;
}

/// Lo que devuelve el login cuando no ha podido conectar porque el PC ha cambiado de certificado: quien
/// lo recibe enseña `mostrarAvisoCertificado` en vez de «sin conexión».
const kErrorCertificadoCambiado = 'certificado_cambiado';

/// true mientras [migrarAHttps] prueba la huella nueva: ahí un rechazo no es «el PC ha cambiado».
bool _migrando = false;

/// Decide si se acepta un certificado que no valida la cadena normal. Solo para el host del PC vinculado y
/// con la huella guardada; marca [certificadoCambiado] solo si es ese host y la huella es otra.
bool evaluarCertificado(List<int> der, String host) {
  if (!esHostDelPC(host, hostPC)) return false;
  final vista = sha256.convert(der).toString();
  switch (decidirCertificado(huellaPC, vista)) {
    case DecisionCertificado.aceptar:
      if (certificadoCambiado.value != null) certificadoCambiado.value = null;
      return true;
    case DecisionCertificado.rechazarPorCambio:
      if (!_migrando && certificadoCambiado.value?.huellaVista != vista) {
        certificadoCambiado.value = CertificadoCambiado(vista, DateTime.now());
      }
      return false;
    case DecisionCertificado.rechazar:
      return false;
  }
}

/// Acepta el certificado del PC solo si su huella coincide con la guardada, y
/// dice en el User-Agent el idioma de la app («MantPro idioma/eu») para que el PC
/// y MantPro Cloud respondan sus mensajes en él. Va aquí porque todas las
/// peticiones (también las del aislado de fondo) crean su HttpClient.
class _FijacionCertificado extends HttpOverrides {
  @override
  HttpClient createHttpClient(SecurityContext? context) {
    return super.createHttpClient(context)
      ..userAgent = agenteConIdioma(idiomaNotifier.value)
      ..badCertificateCallback = (X509Certificate cert, String host, int port) => evaluarCertificado(cert.der, host);
  }
}

/// User-Agent con el idioma de la app, que lee el servidor (ver idioma_de_peticion en servidor.py).
String agenteConIdioma(String idioma) => 'MantPro idioma/$idioma';  // i18n: fijo (cabecera técnica)

// ---- Alta previa del móvil por QR ------------------------------------------------------------------------

/// Código de alta que llevaba el último QR de vinculación (`a=`), pendiente de mandar al PC.
const claveAltaMovil = 'alta_movil_codigo';
final RegExp _patronAlta = RegExp(r'^[A-Za-z0-9_-]{1,64}$');

/// Código `a` del QR, o null si no lo lleva o no es válido.
String? altaDelQr(Uri? uri) {
  final a = uri?.queryParameters['a'];
  return a != null && _patronAlta.hasMatch(a) ? a : null;
}

/// Alta que queda guardada tras escanear un QR: la del QR si la trae; si no, se conserva la pendiente solo
/// si el PC vinculado es el mismo (otra huella, IP o empresa: se borra).
String? altaTrasVincular({String? altaQr, String? altaGuardada, required bool mismoPC}) =>
    altaQr ?? (mismoPC ? altaGuardada : null);

/// Alta pendiente de mandar, o null.
Future<String?> altaPendiente() async {
  final a = (await SharedPreferences.getInstance()).getString(claveAltaMovil);
  return a != null && _patronAlta.hasMatch(a) ? a : null;
}

/// Cuerpo con `"alta": código` si hay alta pendiente.
Map<String, dynamic> conAlta(Map<String, dynamic> cuerpo, String? alta) =>
    alta == null ? cuerpo : {...cuerpo, 'alta': alta};

/// true si la respuesta del servidor dice que el alta ya se aplicó o que no vale: se borra del móvil.
bool respuestaCierraAlta(Object? datos) =>
    datos is Map && (datos['alta_aplicada'] == true || datos['alta_no_valida'] == true);

/// Borra el alta pendiente si el cuerpo de la respuesta (con cualquier código HTTP) la cierra. Un fallo
/// de red nunca llega aquí, así que el alta se conserva para el siguiente intento.
Future<void> alRecibirRespuestaAlta(String cuerpo) async {
  try {
    if (!respuestaCierraAlta(json.decode(cuerpo))) return;
    await (await SharedPreferences.getInstance()).remove(claveAltaMovil);
  } catch (_) {}
}

String _identidadPC(SharedPreferences prefs) =>
    '${prefs.getString(_claveHuella)}|${prefs.getString('ruta_pc')}|${prefs.getString('ruta_nube')}|${prefs.getBool('ruta_solo_nube')}';

/// Llamar al arrancar la app, antes de cualquier conexión con el PC: vale
/// para todo (http, Image.network...), porque todos crean su HttpClient.
Future<void> iniciarConexionSegura() async {
  HttpOverrides.global = _FijacionCertificado();
  final prefs = await SharedPreferences.getInstance();
  huellaPC = prefs.getString(_claveHuella);
  // Vinculado solo con la nube (QR de MantPro Web): también https, con el certificado público de la nube.
  esquemaPC = huellaPC != null || prefs.getBool(RutasServidor.claveSoloNube) == true ? 'https' : 'http';
  pcUrlNotifier.value = prefs.getString(RutasServidor.claveActiva);
  fijarRutaPC(prefs.getString('ruta_pc') ?? (prefs.getString('ruta_nube') == null ? pcUrlNotifier.value : null));
}

/// Dirección ("ip:puerto") del PC vinculado: única fuente de verdad en memoria. La actualiza
/// [guardarVinculacion] y las pestañas que la cachean la escuchan para usar la nueva al momento.
final ValueNotifier<String?> pcUrlNotifier = ValueNotifier(null);

/// Guarda el PC leído del QR y devuelve su dirección ("ip:puerto") para
/// guardarla en 'pc_ip_url'. Admite el QR nuevo
/// (https://ip:puerto/?h=HUELLA&p=puertoHttp) y el de versiones anteriores
/// del PC (http://ip:puerto). Guarda también el código de alta (`a=`) y limpia el aviso de certificado cambiado.
Future<String?> guardarVinculacion(String? leido) async {
  if (leido == null || leido.trim().isEmpty) return null;
  final prefs = await SharedPreferences.getInstance();
  final antes = _identidadPC(prefs);
  final ruta = await _guardarVinculacionPC(leido);
  if (ruta == null) return null;
  final alta = altaTrasVincular(
      altaQr: altaDelQr(Uri.tryParse(leido.trim())),
      altaGuardada: prefs.getString(claveAltaMovil),
      mismoPC: antes == _identidadPC(prefs));
  if (alta == null) {
    await prefs.remove(claveAltaMovil);
  } else {
    await prefs.setString(claveAltaMovil, alta);
  }
  certificadoCambiado.value = null;
  pcUrlNotifier.value = prefs.getString(RutasServidor.claveActiva) ?? ruta;   // tras guardar: las pestañas usan la nueva
  return ruta;
}

Future<String?> _guardarVinculacionPC(String leido) async {
  final prefs = await SharedPreferences.getInstance();
  final uri = Uri.tryParse(leido.trim());
  final huella = uri?.queryParameters['h'];
  // QR de MantPro Web (empresa sin PC): https con la nube (&n=dominio&e=empresa) y SIN huella de PC.
  final soloNube = uri != null && uri.scheme == 'https' && huella == null ? rutaNubeDelQr(uri) : null;
  if (soloNube != null) {
    huellaPC = null;
    esquemaPC = 'https';
    await prefs.remove(_claveHuella);
    await RutasServidor.guardar(nube: soloNube);
    return soloNube;
  }
  if (uri != null && uri.scheme == 'https' && huella != null && huella.length == 64) {
    huellaPC = huella.toLowerCase();
    esquemaPC = 'https';
    await prefs.setString(_claveHuella, huellaPC!);
    final ruta = '${uri.host}:${uri.port}';
    // El QR puede llevar también la ruta de la nube (&n=dominio&e=empresa): se guardan las dos.
    await RutasServidor.guardar(pc: ruta, nube: rutaNubeDelQr(uri));
    return ruta;
  }
  // QR antiguo: sin cifrar hasta que el PC se actualice ([migrarAHttps]).
  huellaPC = null;
  esquemaPC = 'http';
  await prefs.remove(_claveHuella);
  final ruta = leido.trim().replaceAll('http://', '').replaceAll('/', '');
  await RutasServidor.guardar(pc: ruta);       // QR antiguo: solo el PC, y se olvida cualquier ruta de nube anterior
  return ruta;
}

/// Ruta de MantPro Cloud que lleva el QR del PC (`&n=dominio&e=empresa`): «dominio/m/empresa», o null si
/// el QR no la lleva o trae algo que no vale (solo se admiten un dominio y un uuid de 32 hexadecimales).
String? rutaNubeDelQr(Uri uri) {
  final n = uri.queryParameters['n'];
  final e = uri.queryParameters['e'];
  if (n == null || e == null) return null;
  if (!RegExp(r'^[A-Za-z0-9.:-]{1,100}$').hasMatch(n) || !RegExp(r'^[0-9a-f]{32}$').hasMatch(e)) return null;
  return '$n/m/$e';
}

/// Si el móvil sigue por HTTP con un PC que ya tiene HTTPS, pasa a HTTPS:
/// pide al PC su puerto y su huella, comprueba que la conexión cifrada
/// funciona y guarda la nueva dirección. Devuelve la dirección a usar a
/// partir de ahora (la misma si no ha cambiado nada).
Future<String> migrarAHttps(String ip) async {
  if (esquemaPC == 'https') return ip;
  try {
    // Primero, una comprobación rápida de que el PC está a mano: sin
    // conexión (lo normal en el taller) no se hace esperar al arranque.
    final host0 = ip.contains(':') ? ip.substring(0, ip.lastIndexOf(':')) : ip;
    final puerto0 = int.tryParse(ip.contains(':') ? ip.substring(ip.lastIndexOf(':') + 1) : '') ?? 80;
    final prueba = await Socket.connect(host0, puerto0, timeout: const Duration(milliseconds: 800));
    prueba.destroy();
    final res = await http.get(Uri.parse('http://$ip/api/tls')).timeout(const Duration(seconds: 4));
    if (res.statusCode != 200) return ip;
    final datos = json.decode(res.body);
    final huella = (datos['huella'] ?? '').toString().toLowerCase();
    final puerto = datos['puerto'];
    if (huella.length != 64 || puerto is! int) return ip;
    final host = ip.contains(':') ? ip.substring(0, ip.lastIndexOf(':')) : ip;
    final nueva = '$host:$puerto';
    final anterior = huellaPC;
    huellaPC = huella;
    _migrando = true;
    try {
      final ping = await http.get(Uri.parse('https://$nueva/api/ping')).timeout(const Duration(seconds: 4));
      if (ping.statusCode != 200) { huellaPC = anterior; return ip; }
    } catch (_) {
      huellaPC = anterior;
      return ip;
    } finally {
      _migrando = false;
    }
    final prefs = await SharedPreferences.getInstance();
    await prefs.setString(_claveHuella, huella);
    await prefs.setString('pc_ip_url', nueva);
    pcUrlNotifier.value = nueva;
    esquemaPC = 'https';
    return nueva;
  } catch (_) {
    return ip;
  }
}
