// SPDX-License-Identifier: AGPL-3.0-or-later
//
// MantPro - Sistema de Mantenimiento Preventivo (identidad de los datos del servidor)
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

/// De qué datos son los cambios sin enviar (lógica sin pantallas).
///
/// El servidor da la identidad de sus datos (`identidad_datos` en el login y la cabecera `X-MantPro-Datos` en
/// todas las respuestas). El móvil guarda con cuál se hicieron sus cambios pendientes y la manda al enviarlos: si
/// el servidor ya tiene otros datos (se ha importado otra empresa o una copia distinta) responde 409 sin aplicar
/// nada y se pregunta al usuario. Los cambios nunca se envían ni se borran solos.
library;

import 'package:shared_preferences/shared_preferences.dart';

const String kCabeceraDatos = 'X-MantPro-Datos';   // i18n: fijo

/// Identidad de los datos con los que se hicieron los cambios sin enviar.
const String kClaveIdentidad = 'datos_identidad';

/// La última que ha dado el servidor.
const String kClaveIdentidadServidor = 'datos_identidad_servidor';

/// La identidad que trae una respuesta (el paquete http pasa los nombres a minúsculas).
String? identidadDeRespuesta(Map<String, String> cabeceras) => cabeceras['x-mantpro-datos'];

/// true si las dos se conocen y no coinciden. Sin alguna de ellas (app recién actualizada o servidor antiguo)
/// no se puede saber y todo sigue como siempre.
bool identidadDistinta(String? guardada, String? recibida) =>
    guardada != null && guardada.isNotEmpty && recibida != null && recibida.isNotEmpty && guardada != recibida;

/// Anota la identidad que acaba de dar el servidor. La de los cambios sin enviar ([hayPendientes]) no se cambia
/// sola: devuelve true si es distinta.
Future<bool> anotarIdentidad(SharedPreferences prefs, String? recibida, {required bool hayPendientes}) async {
  if (recibida == null || recibida.isEmpty) return false;
  if (prefs.getString(kClaveIdentidadServidor) != recibida) await prefs.setString(kClaveIdentidadServidor, recibida);
  final guardada = prefs.getString(kClaveIdentidad);
  if (hayPendientes && identidadDistinta(guardada, recibida)) return true;
  if (guardada != recibida) await prefs.setString(kClaveIdentidad, recibida);
  return false;
}

/// true si hay cambios sin enviar hechos con otros datos que los que tiene ahora el servidor.
bool datosDistintos(SharedPreferences prefs, {required bool hayPendientes}) =>
    hayPendientes &&
    identidadDistinta(prefs.getString(kClaveIdentidad), prefs.getString(kClaveIdentidadServidor));

/// Cabecera para enviar los cambios pendientes (vacía si aún no se sabe la identidad).
Map<String, String> cabeceraDatos(SharedPreferences prefs) {
  final v = prefs.getString(kClaveIdentidad);
  return v == null || v.isEmpty ? const {} : {kCabeceraDatos: v};
}

/// «Enviar igualmente» o «Descartar»: los cambios pasan a ser de los datos que tiene ahora el servidor.
Future<void> aceptarIdentidadServidor(SharedPreferences prefs) async {
  final v = prefs.getString(kClaveIdentidadServidor);
  if (v != null && v.isNotEmpty) await prefs.setString(kClaveIdentidad, v);
}
