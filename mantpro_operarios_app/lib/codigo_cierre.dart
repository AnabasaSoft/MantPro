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

// Código de cierre propio de cada tablet: lo elige el administrador y solo sirve para cerrarla cuando no hay
// conexión con el PC ni con MantPro Cloud. La tablet guarda únicamente su hash (PBKDF2-HMAC-SHA256) en el
// almacenamiento seguro; los fallos y el bloqueo van a SharedPreferences para que reiniciar la app no los borre.
import 'dart:math';
import 'dart:typed_data';
import 'package:crypto/crypto.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'contrasenas.dart';

const int iteracionesCodigoCierre = 200000;
const int longitudMinimaCodigo = 6;
const int fallosMaximosCodigo = 5;
const int segundosBloqueoCodigo = 15 * 60;
// Iteraciones que se admiten al leer el hash guardado: fuera de aquí cuenta como «sin código».
const int _iteracionesMinimas = 100000;
const int _iteracionesMaximas = 1000000;

const String _claveHash = 'codigo_cierre';
const String _claveFallos = 'codigo_cierre_fallos';
const String _claveHasta = 'codigo_cierre_bloqueado_hasta';
const String _prefijo = 'pbkdf2_sha256';

/// Solo cifras, 6 o más, y ni todas iguales ni seguidas hacia arriba o abajo (como `pin_trivial` del PC).
bool codigoCierreValido(String codigo) {
  if (codigo.length < longitudMinimaCodigo || !RegExp(r'^[0-9]+$').hasMatch(codigo)) return false;
  final diferencias = <int>{
    for (var i = 1; i < codigo.length; i++) codigo.codeUnitAt(i) - codigo.codeUnitAt(i - 1),
  };
  return !(diferencias.length == 1 && const [0, 1, -1].contains(diferencias.first));
}

/// PBKDF2-HMAC-SHA256 (RFC 8018).
Uint8List pbkdf2Sha256(List<int> clave, List<int> sal, int iteraciones, {int longitud = 32}) {
  final hmac = Hmac(sha256, clave);
  final salida = BytesBuilder();
  for (var bloque = 1; salida.length < longitud; bloque++) {
    var u = hmac.convert([...sal, bloque >> 24 & 0xff, bloque >> 16 & 0xff, bloque >> 8 & 0xff, bloque & 0xff]).bytes;
    final acumulado = Uint8List.fromList(u);
    for (var i = 1; i < iteraciones; i++) {
      u = hmac.convert(u).bytes;
      for (var j = 0; j < acumulado.length; j++) {
        acumulado[j] ^= u[j];
      }
    }
    salida.add(acumulado);
  }
  return salida.toBytes().sublist(0, longitud);
}

String _hex(List<int> bytes) => bytes.map((b) => b.toRadixString(16).padLeft(2, '0')).join();

/// Lo que se guarda: `pbkdf2_sha256$<iteraciones>$<sal_hex>$<hash_hex>`.
String hashCodigo(String codigo, List<int> sal, int iteraciones) =>
    '$_prefijo\$$iteraciones\$${_hex(sal)}\$${_hex(pbkdf2Sha256(codigo.codeUnits, sal, iteraciones))}';

/// Lo que se puede llegar a comprobar: solo cifras, 6 o más.
bool formatoDeCodigo(String codigo) => RegExp(r'^[0-9]{6,}$').hasMatch(codigo);

/// Comprueba [codigo] contra un hash guardado, comparando en tiempo constante. Un formato roto nunca vale.
bool verificarCodigo(String codigo, String guardado) {
  final partes = guardado.split('\$');
  if (partes.length != 4 || partes[0] != _prefijo) return false;
  final iteraciones = int.tryParse(partes[1]) ?? 0;
  final hexSal = partes[2];
  if (iteraciones < 1 || hexSal.length.isOdd || !RegExp(r'^[0-9a-f]+$').hasMatch(hexSal)) return false;
  final sal = [for (var i = 0; i < hexSal.length; i += 2) int.parse(hexSal.substring(i, i + 2), radix: 16)];
  final calculado = hashCodigo(codigo, sal, iteraciones);
  var distinto = calculado.length ^ guardado.length;
  for (var i = 0; i < calculado.length && i < guardado.length; i++) {
    distinto |= calculado.codeUnitAt(i) ^ guardado.codeUnitAt(i);
  }
  return distinto == 0;
}

// Para compute(): el cálculo tarda y no puede congelar la interfaz.
String _calcular((String, List<int>, int) a) => hashCodigo(a.$1, a.$2, a.$3);
bool _comprobar((String, String) a) => verificarCodigo(a.$1, a.$2);

class CodigoCierre {
  static const _almacen = FlutterSecureStorage();

  /// Reloj sustituible en las pruebas.
  @visibleForTesting
  static DateTime Function() ahora = DateTime.now;

  static Future<String?> _leer() async {
    try {
      final guardado = await _almacen.read(key: _claveHash);
      final partes = guardado?.split('\$') ?? const [];
      final iteraciones = partes.length == 4 ? int.tryParse(partes[1]) ?? 0 : 0;
      return iteraciones >= _iteracionesMinimas && iteraciones <= _iteracionesMaximas ? guardado : null;
    } catch (_) {
      return null;
    }
  }

  static Future<bool> hay() async => (await _leer()) != null;

  static Future<void> guardar(String codigo) async {
    if (!codigoCierreValido(codigo)) throw ArgumentError('codigo no válido');
    final azar = Random.secure();
    final sal = List<int>.generate(16, (_) => azar.nextInt(256));
    final hash = await compute(_calcular, (codigo, sal, iteracionesCodigoCierre));
    await _almacen.write(key: _claveHash, value: hash);
    await reiniciarFallos();
  }

  /// Segundos que quedan de bloqueo por fallos (0 = ninguno).
  static Future<int> segundosBloqueado() async {
    final prefs = await SharedPreferences.getInstance();
    final hasta = prefs.getInt(_claveHasta);
    if (hasta == null) return 0;
    final s = ((hasta - ahora().millisecondsSinceEpoch) / 1000).ceil();
    if (s <= 0) return 0;
    if (s <= segundosBloqueoCodigo) return s;
    // Reloj atrasado: el bloqueo se vuelve a contar desde ahora, para que no dure más de 15 minutos.
    await _guardarFin(prefs);
    return segundosBloqueoCodigo;
  }

  static Future<void> _guardarFin(SharedPreferences prefs) =>
      prefs.setInt(_claveHasta, ahora().add(const Duration(seconds: segundosBloqueoCodigo)).millisecondsSinceEpoch);

  static Future<void> reiniciarFallos() async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.remove(_claveFallos);
    await prefs.remove(_claveHasta);
  }

  /// Comprueba el código tecleado sin servidor: correcta (marcada como local), incorrecta o bloqueada. El bloqueo es
  /// solo del código: no toca el botón «Cerrar» ni la contraseña del administrador.
  static Future<RespuestaClave> comprobar(String codigo) async {
    RespuestaClave bloqueada(int s) => RespuestaClave(ComprobacionClave.bloqueada, segundos: s);
    final quedan = await segundosBloqueado();
    if (quedan > 0) return bloqueada(quedan);
    final guardado = await _leer();
    // Lo que ni siquiera tiene forma de código no gasta intento.
    if (guardado == null || !formatoDeCodigo(codigo)) return const RespuestaClave(ComprobacionClave.incorrecta);
    // El intento se apunta antes de comprobarlo: matar la app a medias no lo regala.
    final prefs = await SharedPreferences.getInstance();
    final fallos = (prefs.getInt(_claveFallos) ?? 0) + 1;
    await prefs.setInt(_claveFallos, fallos);
    if (await compute(_comprobar, (codigo, guardado))) {
      await reiniciarFallos();
      return const RespuestaClave(ComprobacionClave.correcta, local: true);
    }
    if (fallos < fallosMaximosCodigo) return const RespuestaClave(ComprobacionClave.incorrecta);
    await prefs.remove(_claveFallos);
    await _guardarFin(prefs);
    return bloqueada(segundosBloqueoCodigo);
  }

  static Future<void> borrar() async {
    try {
      await _almacen.delete(key: _claveHash);
    } catch (_) {}
    await reiniciarFallos();
  }
}
