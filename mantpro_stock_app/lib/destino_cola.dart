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

/// Decisión pura de qué hacer con una revisión de la cola según lo que
/// responde el PC (sin red ni preferencias, para poder probarla).
library;

import 'dart:convert';

/// [quitar]: enviada (o rechazada sin remedio por datos no válidos); fuera de la cola.
/// [descartarConAviso]: el almacén ya no existe en el PC; fuera de la cola y se avisa.
/// [sinPermiso]: el usuario ya no puede; fuera de la cola y se avisa por permisos.
/// [reintentar]: fallo de red o del servidor; se queda en la cola.
enum DestinoRevision { quitar, descartarConAviso, sinPermiso, reintentar }

/// Si el PC guardó un alta en otro almacén porque el pedido se borró (campo `almacen_cambiado`
/// de la respuesta 200): el nombre del almacén donde quedó. null si no hubo cambio.
String? almacenDondeQuedoElAlta(String cuerpo) {
  try {
    final datos = json.decode(cuerpo);
    final cambio = datos is Map ? datos['almacen_cambiado'] : null;
    if (cambio is Map) return (cambio['nombre'] ?? '').toString();
  } catch (_) {}
  return null;
}

/// Código de error que manda el PC cuando el almacén se borró o se desactivó.
const String kErrorAlmacenNoExiste = 'almacen_no_existe';

/// Qué hacer con un movimiento de stock de la cola según lo que responde el PC.
/// [quitar]: aplicado; fuera de la cola.
/// [rechazadoConAviso]: el PC lo ha rechazado sin remedio (stock insuficiente, artículo que ya
/// no existe...); fuera de la cola y se avisa, porque reenviarlo daría siempre lo mismo.
/// [sinPermiso]: el usuario ya no puede; fuera de la cola y se avisa por permisos.
/// [reintentar]: fallo de red o del servidor; se queda en la cola.
enum DestinoMovimiento { quitar, rechazadoConAviso, sinPermiso, reintentar }

/// El cuerpo de un rechazo de la API de MantPro (`{"status": "error", ...}`), o null si no lo es
/// (un 400 de un proxy o una página HTML no se toma como rechazo definitivo).
Map<String, dynamic>? _errorDeLaApi(String cuerpo) {
  try {
    final datos = json.decode(cuerpo);
    if (datos is Map && datos['status'] == 'error') return Map<String, dynamic>.from(datos);
  } catch (_) {}
  return null;
}

DestinoMovimiento destinoRespuestaMovimiento(int estado, String cuerpo) {
  if (estado == 200) return DestinoMovimiento.quitar;
  if (estado == 403) return DestinoMovimiento.sinPermiso;
  if (estado == 400 && _errorDeLaApi(cuerpo) != null) return DestinoMovimiento.rechazadoConAviso;
  return DestinoMovimiento.reintentar;
}

/// Código (`stock_insuficiente`, `material_no_existe`...) y texto (ya en el idioma de la app) del
/// rechazo de la API; cadenas vacías si el cuerpo no los trae.
({String error, String mensaje}) motivoRechazo(String cuerpo) {
  final datos = _errorDeLaApi(cuerpo);
  return (error: (datos?['error'] ?? '').toString(), mensaje: (datos?['message'] ?? '').toString());
}

DestinoRevision destinoRespuestaRevision(int estado, String cuerpo) {
  if (estado == 200 || estado == 400) return DestinoRevision.quitar;
  if (estado == 410) {
    // Solo con el código del PC: un 410 de otro origen (proxy...) no descarta nada.
    try {
      final datos = json.decode(cuerpo);
      if (datos is Map && datos['error'] == kErrorAlmacenNoExiste) return DestinoRevision.descartarConAviso;
    } catch (_) {}
    return DestinoRevision.reintentar;
  }
  if (estado == 403) return DestinoRevision.sinPermiso;
  return DestinoRevision.reintentar;
}
