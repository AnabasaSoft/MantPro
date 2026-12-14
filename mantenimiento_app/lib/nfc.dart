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

/// Etiquetas NFC de máquina (pegatinas NTAG con el mismo texto que el QR:
/// «mantpro:maquina:UUID», como registro NDEF de URI). Funciona sin
/// conexión; la parte nativa está en MainActivity.kt (canal «mantpro/nfc»).
library;

import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart';

class Nfc {
  static const _canal = MethodChannel('mantpro/nfc');

  /// Etiqueta leída que nadie ha recogido aún (p. ej. llegó antes de iniciar sesión).
  static final ValueNotifier<String?> etiquetaPendiente = ValueNotifier(null);

  /// Si no es null, recibe primero las etiquetas leídas (QRScanScreen, diálogo
  /// de grabar); true = consumida.
  static bool Function(String)? capturador;

  /// Texto que lleva la etiqueta de una máquina: el mismo que su QR.
  static String contenido(String uuid) => 'mantpro:maquina:$uuid';

  /// «sin» (el móvil no tiene NFC), «apagado» o «si». Ante cualquier error, «sin».
  static Future<String> estado() async {
    try {
      return (await _canal.invokeMethod<String>('estado')) ?? 'sin';
    } catch (_) {
      return 'sin';
    }
  }

  static Future<void> abrirAjustes() async {
    try {
      await _canal.invokeMethod('abrirAjustes');
    } catch (_) {}
  }

  /// Espera una etiqueta y graba [texto]. Devuelve: ok, bloqueada, bloqueo_fallido,
  /// solo_lectura, sin_espacio, no_compatible, error o cancelado.
  static Future<String> grabar(String texto, {required bool bloquear}) async {
    try {
      return (await _canal.invokeMethod<String>('grabar', {'texto': texto, 'bloquear': bloquear})) ?? 'error';
    } catch (_) {
      return 'error';
    }
  }

  static Future<void> cancelar() async {
    try {
      await _canal.invokeMethod('cancelar');
    } catch (_) {}
  }

  /// Escucha las etiquetas nuevas y recoge la que ya hubiera al arrancar.
  static Future<void> iniciar() async {
    try {
      _canal.setMethodCallHandler((llamada) async {
        if (llamada.method == 'hayEtiqueta') await _recoger();
        return null;
      });
      await _recoger();
    } catch (_) {}
  }

  static Future<void> _recoger() async {
    try {
      final texto = await _canal.invokeMethod<String>('recoger');
      if (texto != null && texto.isNotEmpty) recibir(texto);
    } catch (_) {}
  }

  @visibleForTesting
  static void recibir(String texto) {
    final c = capturador;
    if (c != null && c(texto)) return;
    etiquetaPendiente.value = texto;
  }
}
