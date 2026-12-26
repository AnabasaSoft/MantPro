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

// Contraseñas de la tablet. La tablet no guarda contraseñas ni hashes: lo que se teclea lo comprueba el
// servidor (PC o MantPro Cloud, POST /api/quiosco/comprobar). Aquí solo está qué hacer con su respuesta:
// los bloqueos que mande (los límites de intentos los lleva él) y cuándo hay que pedir un administrador.
import 'dart:async';
import 'dart:convert';
import 'package:flutter/foundation.dart';

/// Qué hacer tras preguntar al servidor por una contraseña.
enum ComprobacionClave { correcta, incorrecta, bloqueada, sinPermiso, sesionCaducada, claveCorta, sinConexion }

class RespuestaClave {
  final ComprobacionClave resultado;

  /// Con [ComprobacionClave.bloqueada], los segundos que dice el servidor (cabecera Retry-After).
  final int? segundos;

  /// Con [ComprobacionClave.bloqueada], a qué afecta: 'usuario', 'tablet' o 'cerrar' (null si no lo dice).
  final String? alcance;

  /// Con [ComprobacionClave.sinPermiso] o [ComprobacionClave.claveCorta], el texto del servidor (ya en el
  /// idioma de la tablet).
  final String mensaje;

  /// Acertada con el código de cierre de la tablet, sin que ningún servidor haya comprobado nada.
  final bool local;

  const RespuestaClave(this.resultado, {this.segundos, this.alcance, this.mensaje = '', this.local = false});
}

/// Decisión pura: de la respuesta HTTP de /api/quiosco/comprobar a lo que hace la tablet. Lo que no se
/// entienda (5xx, portal cautivo, 402...) cuenta como «sin conexión»: nunca como contraseña buena.
RespuestaClave clasificarRespuestaClave(int estado, String cuerpo, {String? retryAfter}) {
  Map datos = const {};
  try {
    final j = json.decode(cuerpo);
    if (j is Map) datos = j;
  } catch (_) {}
  if (estado == 200 && datos['ok'] == true) return const RespuestaClave(ComprobacionClave.correcta);
  if (estado == 401) {
    return RespuestaClave(
        datos['error'] == 'clave_incorrecta' ? ComprobacionClave.incorrecta : ComprobacionClave.sesionCaducada);
  }
  if (estado == 429) {
    return RespuestaClave(ComprobacionClave.bloqueada,
        segundos: int.tryParse(retryAfter ?? ''), alcance: datos['alcance']?.toString());
  }
  if (estado == 403) {
    return RespuestaClave(datos['error'] == 'clave_corta_nube' ? ComprobacionClave.claveCorta : ComprobacionClave.sinPermiso,
        mensaje: (datos['message'] ?? '').toString());
  }
  return const RespuestaClave(ComprobacionClave.sinConexion);
}

/// Qué hace «Cerrar» tras preguntar la contraseña del administrador.
enum AccionCerrar { abrir, pedirAdmin, nada }

/// Sin una sesión de administrador válida (caducada o sin permiso) la pantalla NO se suelta: se pide usuario
/// y contraseña de un administrador para volver a vincular. Solo [AccionCerrar.abrir] suelta la pantalla.
AccionCerrar accionTrasComprobarCerrar(ComprobacionClave? resultado) => switch (resultado) {
      ComprobacionClave.correcta => AccionCerrar.abrir,
      ComprobacionClave.sesionCaducada || ComprobacionClave.sinPermiso => AccionCerrar.pedirAdmin,
      _ => AccionCerrar.nada,
    };

/// Segundos de bloqueo si el servidor no dice cuántos.
const int segundosBloqueoPorDefecto = 30;

const String _claveTablet = 'tablet';
const String _claveCerrar = 'cerrar';
String _claveUsuario(String login) => 'usuario:${login.toLowerCase()}';

/// Qué se bloquea con un 429: la tablet entera para avisar, el botón Cerrar o solo ese operario.
String claveDeBloqueo(String? alcance, {required String para, required String login}) {
  if (alcance == _claveTablet) return _claveTablet;
  if (alcance == _claveCerrar || (alcance == null && para == _claveCerrar)) return _claveCerrar;
  return _claveUsuario(login);
}

int _quedan(DateTime? hasta, DateTime ahora) {
  if (hasta == null) return 0;
  final s = (hasta.difference(ahora).inMilliseconds / 1000).ceil();
  return s > 0 ? s : 0;
}

/// Segundos que le faltan a «Añadir» con el operario [login] elegido (su bloqueo o el de la tablet).
int segundosParaAnadir(Map<String, DateTime> bloqueos, String? login, DateTime ahora) {
  final tablet = _quedan(bloqueos[_claveTablet], ahora);
  final usuario = login == null ? 0 : _quedan(bloqueos[_claveUsuario(login)], ahora);
  return tablet > usuario ? tablet : usuario;
}

/// Segundos que le faltan al botón «Cerrar» (ni los operarios ni la tablet lo bloquean).
int segundosParaCerrar(Map<String, DateTime> bloqueos, DateTime ahora) => _quedan(bloqueos[_claveCerrar], ahora);

/// Los bloqueos que ha mandado el servidor, con cuenta atrás.
class Bloqueos extends ChangeNotifier {
  final Map<String, DateTime> _hasta = {};
  Timer? _reloj;

  /// Reloj sustituible en las pruebas.
  DateTime Function() ahora = DateTime.now;

  int anadir(String? login) => segundosParaAnadir(_hasta, login, ahora());

  int get cerrar => segundosParaCerrar(_hasta, ahora());

  void bloquear(String clave, int? segundos) {
    _hasta[clave] = ahora().add(Duration(seconds: segundos ?? segundosBloqueoPorDefecto));
    _reloj ??= Timer.periodic(const Duration(seconds: 1), (_) {
      _hasta.removeWhere((_, hasta) => _quedan(hasta, ahora()) == 0);
      if (_hasta.isEmpty) {
        _reloj?.cancel();
        _reloj = null;
      }
      notifyListeners();
    });
    notifyListeners();
  }

  @override
  void dispose() {
    _reloj?.cancel();
    super.dispose();
  }
}
