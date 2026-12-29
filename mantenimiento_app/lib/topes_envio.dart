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

/// Topes de tamaño de los envíos. Cada trabajo va en UNA petición multipart y Cloudflare (delante de
/// MantPro Cloud) corta con 413 lo que pase de 100 MB; contra el PC por WiFi el límite es de 1 GB.
library;

import 'dart:io';

import 'package:http/http.dart' as http;
import 'package:shared_preferences/shared_preferences.dart';

import 'i18n/strings.dart';

/// Un mega, decimal (como los cuenta el móvil): de él salen los topes y los textos.
const int kMega = 1000 * 1000;

/// Máximo de un vídeo (de la cámara o de la galería).
const int kTamanoMaximoVideo = 90 * kMega;

/// Máximo de todos los ficheros que van en la misma petición.
const int kTamanoMaximoEnvio = 95 * kMega;

/// Lo que admite Cloudflare: una petición mayor ni se intenta por la nube.
const int kLimiteNube = 100 * kMega;

/// ¿Se puede adjuntar un fichero de [tamanoNuevoBytes] a un envío que ya lleva [tamanoActualBytes]?
/// Devuelve null si cabe o la clave del texto de error.
String? motivoRechazoAdjunto(int tamanoActualBytes, int tamanoNuevoBytes, {bool esVideo = false}) {
  if (esVideo && tamanoNuevoBytes > kTamanoMaximoVideo) return 'msg_video_grande';
  if (tamanoActualBytes + tamanoNuevoBytes > kTamanoMaximoEnvio) return 'msg_envio_grande';
  return null;
}

/// MB con un decimal y el separador del idioma.
String enMB(int bytes) {
  final v = (bytes / kMega).toStringAsFixed(1);
  return idiomaNotifier.value == 'en' || idiomaNotifier.value == 'zh' ? v : v.replaceAll('.', ',');
}

/// Texto del rechazo [clave] de [motivoRechazoAdjunto].
String textoRechazoAdjunto(String clave, int actual, int nuevo) {
  final esVideo = clave == 'msg_video_grande';
  return t(clave)
      .replaceAll('{x}', enMB(esVideo ? nuevo : actual))
      .replaceAll('{max}', '${(esVideo ? kTamanoMaximoVideo : kTamanoMaximoEnvio) ~/ kMega}');
}

/// Aviso de un envío que no cabe por la nube: sin PC vinculado ([hostDelPC] null, empresa solo con MantPro
/// Cloud) nunca habrá otra ruta y hay que quitar algo para que salga.
String claveAvisoEnvioGrande(String? hostDelPC) =>
    hostDelPC == null ? 'msg_envio_grande_solo_nube' : 'msg_envio_grande_nube';

/// Texto de ese aviso.
String textoAvisoEnvioGrande(String? hostDelPC) =>
    t(claveAvisoEnvioGrande(hostDelPC)).replaceAll('{max}', '${kTamanoMaximoEnvio ~/ kMega}');

/// Suma de los tamaños de los ficheros de [rutas] que existen (las null no cuentan).
int bytesDeFicheros(Iterable<String?> rutas) {
  var total = 0;
  for (final r in rutas) {
    if (r != null && File(r).existsSync()) total += File(r).lengthSync();
  }
  return total;
}

/// Qué hacer con un envío de la cola según la respuesta.
enum DecisionEnvio {
  /// No es un rechazo por tamaño: lo de siempre.
  seguirIgual,
  /// Demasiado grande para la nube: se queda en la cola y se salta hasta conectar con el PC.
  esperarPc,
  /// Ni el PC lo admite: se aparta con aviso, como un 403.
  apartar,
}

DecisionEnvio decidirAnte413(int codigo, {required bool porNube}) =>
    codigo != 413 ? DecisionEnvio.seguirIgual : (porNube ? DecisionEnvio.esperarPc : DecisionEnvio.apartar);

/// Envíos marcados como «demasiado grande para la nube» (SharedPreferences).
const String kClaveEnviosGrandes = 'envios_demasiado_grandes';

/// Identifica un envío de una cola: ruta, operación, pendiente y bytes de sus ficheros (al editarlo cambia y
/// se vuelve a intentar). null = no es de una cola (restaurar fotos) y no se marca.
String? claveEnvioGrande(http.MultipartRequest r) {
  final ruta = r.url.pathSegments.isEmpty ? '' : r.url.pathSegments.last;
  if (ruta == 'restaurar_foto') return null;
  final bytes = r.files.fold<int>(0, (a, f) => a + f.length);
  return '$ruta|${r.headers['X-MantPro-Op'] ?? ''}|${r.fields['id'] ?? ''}|${r.fields['titulo'] ?? ''}|$bytes';
}

Future<bool> esEnvioGrande(String clave) async =>
    (await SharedPreferences.getInstance()).getStringList(kClaveEnviosGrandes)?.contains(clave) ?? false;

/// Marca el envío [clave]. Devuelve true solo la primera vez (para avisar una vez).
Future<bool> marcarEnvioGrande(String clave) async {
  final prefs = await SharedPreferences.getInstance();
  final lista = prefs.getStringList(kClaveEnviosGrandes) ?? <String>[];
  if (lista.contains(clave)) return false;
  lista.add(clave);
  if (lista.length > 200) lista.removeRange(0, lista.length - 200);
  await prefs.setStringList(kClaveEnviosGrandes, lista);
  return true;
}
