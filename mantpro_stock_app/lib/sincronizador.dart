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

import 'conexion_segura.dart';
import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'package:flutter/foundation.dart' show visibleForTesting;
import 'package:http/http.dart' as http;
import 'package:shared_preferences/shared_preferences.dart';
import 'api.dart';
import 'almacenes.dart';
import 'anuncios.dart';
import 'destino_cola.dart';
import 'identidad_datos.dart';
import 'rutas_servidor.dart';

/// Sincroniza con el PC todo lo que se haya guardado en el móvil mientras no
/// había conexión: artículos nuevos, ediciones y movimientos de stock. Sigue
/// el mismo patrón que SincronizadorGlobal de la app de trabajos: cada cola
/// se intenta enviar entera, los envíos que tienen éxito se quitan de la
/// cola y el resto se queda para el siguiente intento.
/// Resultado de intentar enviar un elemento pendiente al PC: [ok] se envió
/// bien, [error] es un fallo de red o del servidor (se reintenta más tarde,
/// el elemento se queda en la cola) y [sinPermiso] es un rechazo explícito
/// del PC porque el usuario ya no tiene el rol necesario (el elemento se
/// quita de la cola, ya que reintentarlo no serviría de nada, y se avisa al
/// usuario mediante [permisoDenegadoNotifier]). [rechazado] es un movimiento que el PC no
/// puede aplicar nunca (p. ej. stock insuficiente): se quita de la cola con aviso.
enum _ResultadoEnvio { ok, error, sinPermiso, almacenBorrado, rechazado }

class StockSincronizador {
  static Future<_ResultadoEnvio> _enviarMultipart(String url, Map<String, dynamic> item,
      {List<String> omitir = const []}) async {
    try {
      final req = http.MultipartRequest('POST', Uri.parse(url));
      req.headers.addAll(await cabecerasEnvio());
      req.headers.addAll(cabeceraOperacion(item));
      for (final entrada in item.entries) {
        if (entrada.key == 'fotoPath' || entrada.key == 'op' || omitir.contains(entrada.key) || entrada.value == null) continue;
        req.fields[entrada.key] = entrada.value.toString();
      }
      final fotoPath = item['fotoPath'] as String?;
      if (fotoPath != null && File(fotoPath).existsSync()) {
        req.files.add(await http.MultipartFile.fromPath('foto', fotoPath));
      }
      final streamed = await req.send().timeout(const Duration(seconds: 20));
      final res = await http.Response.fromStream(streamed).timeout(const Duration(seconds: 20));
      marcarLatidoSiEsDelPc(req.url, res.statusCode);
      await anotarRespuestaIdentidad(res.headers, avisar: true);
      await RutasServidor.siSuspendida(res.statusCode, res.body);
      await comprobar401(res.statusCode);
      if (res.statusCode == 200) {
        // Si se ha subido una foto desde este móvil, el PC devuelve el
        // nombre de fichero definitivo: dejamos cacheada localmente la copia
        // que ya teníamos, para no tener que descargarla de vuelta.
        if (fotoPath != null && File(fotoPath).existsSync()) {
          try {
            final nombreFoto = (json.decode(res.body) as Map)['foto'] as String?;
            if (nombreFoto != null) await StockApi.guardarFotoEnCache(nombreFoto, fotoPath);
          } catch (_) {}
        }
        await _avisarAltaEnOtroAlmacen(item, res.body);
        return _ResultadoEnvio.ok;
      }
      if (res.statusCode == 403) return _ResultadoEnvio.sinPermiso;
      return _ResultadoEnvio.error;
    } catch (e) {
      ConexionPC.alErrorDeRed(e);
      return _ResultadoEnvio.error;
    }
  }

  static Future<_ResultadoEnvio> _enviarMaterial(String ip, Map<String, dynamic> item, {required bool esNuevo}) {
    if (esNuevo) {
      return _enviarMultipart('$esquemaPC://$ip/api/stock/material', item, omitir: const ['localId', 'almacen_nombre']);
    }
    final id = item['id'];
    final campos = Map<String, dynamic>.from(item)..remove('id');
    if (item['borrarFoto'] == true) campos['borrar_foto'] = '1';
    return _enviarMultipart('$esquemaPC://$ip/api/stock/material/$id', campos,
        omitir: const ['localId', 'borrarFoto', 'almacen_nombre']);
  }

  /// {'uuid': ...} del artículo [id] de la cola de borrados, si se apuntó (ver StockApi.borrarMaterial).
  static Future<Map<String, String>?> _uuidBorrado(int id) async {
    final prefs = await SharedPreferences.getInstance();
    try {
      final u = Map<String, dynamic>.from(json.decode(prefs.getString(kStockUuidsBorrados) ?? '{}'))['$id'];
      return u is String && u.isNotEmpty ? {'uuid': u} : null;
    } catch (_) {
      return null;
    }
  }

  static Future<_ResultadoEnvio> _enviarBorrado(String ip, int id) async {
    try {
      final res = await http
          .delete(Uri.parse('$esquemaPC://$ip/api/stock/material/$id').replace(queryParameters: await _uuidBorrado(id)),
              headers: await cabecerasEnvio())
          .timeout(const Duration(seconds: 10));
      if (res.request != null) marcarLatidoSiEsDelPc(res.request!.url, res.statusCode);
      await anotarRespuestaIdentidad(res.headers, avisar: true);
      await RutasServidor.siSuspendida(res.statusCode, res.body);
      await comprobar401(res.statusCode);
      // 404 (el material ya no existe en el PC) también se considera hecho.
      if (res.statusCode == 200 || res.statusCode == 404) return _ResultadoEnvio.ok;
      if (res.statusCode == 403) return _ResultadoEnvio.sinPermiso;
      return _ResultadoEnvio.error;
    } catch (e) {
      ConexionPC.alErrorDeRed(e);
      return _ResultadoEnvio.error;
    }
  }

  static Future<_ResultadoEnvio> _enviarMovimiento(String ip, Map<String, dynamic> item) async {
    try {
      final res = await http.post(
        Uri.parse('$esquemaPC://$ip/api/stock/material/${item['materialId']}/movimiento'),
        headers: {...await cabecerasEnvio(), ...cabeceraOperacion(item)},
        body: {
          if (item['uuid'] != null) 'uuid': item['uuid'].toString(),
          'tipo': item['tipo'].toString(),
          'cantidad': item['cantidad'].toString(),
          'motivo': (item['motivo'] ?? '').toString(),
        },
      ).timeout(const Duration(seconds: 10));
      if (res.request != null) marcarLatidoSiEsDelPc(res.request!.url, res.statusCode);
      await anotarRespuestaIdentidad(res.headers, avisar: true);
      await RutasServidor.siSuspendida(res.statusCode, res.body);
      await comprobar401(res.statusCode);
      switch (destinoRespuestaMovimiento(res.statusCode, res.body)) {
        case DestinoMovimiento.quitar:
          return _ResultadoEnvio.ok;
        case DestinoMovimiento.sinPermiso:
          return _ResultadoEnvio.sinPermiso;
        case DestinoMovimiento.rechazadoConAviso:
          // Reenviarlo daría siempre el mismo 400 y la cola se atascaría: fuera, con aviso. Al
          // salir de la cola el móvil vuelve a enseñar el stock que dice el PC.
          await _guardarAvisoMovimientoRechazado(item, res.body);
          return _ResultadoEnvio.rechazado;
        case DestinoMovimiento.reintentar:
          return _ResultadoEnvio.error;
      }
    } catch (e) {
      ConexionPC.alErrorDeRed(e);
      return _ResultadoEnvio.error;
    }
  }

  /// Guarda (persistido, como los de las revisiones) el aviso de que el PC ha rechazado el
  /// movimiento [item]. Un mismo movimiento solo avisa una vez aunque dos envíos se solapen.
  static Future<void> _guardarAvisoMovimientoRechazado(Map<String, dynamic> item, String cuerpo) async {
    final prefs = await SharedPreferences.getInstance();
    final avisos = leerColaMapas(prefs, kStockAvisosCola);
    if (avisos.any((a) => a['tipo'] == 'movimiento' && a['localId'] == item['localId'])) return;
    String articulo = '';
    try {
      final cache = json.decode(prefs.getString(kStockCacheMateriales) ?? '{}');
      final lista = cache is Map ? cache['materiales'] : null;
      if (lista is List) {
        final m = lista.whereType<Map>().where((m) => '${m['id']}' == '${item['materialId']}').firstOrNull;
        articulo = (m?['nombre'] ?? '').toString();
      }
    } catch (_) {}
    final motivo = motivoRechazo(cuerpo);
    avisos.add({
      'tipo': 'movimiento',
      'localId': item['localId'],
      'movimiento': (item['tipo'] ?? '').toString(),
      'cantidad': double.tryParse('${item['cantidad']}') ?? 0,
      'articulo': articulo,
      'error': motivo.error,
      'mensaje': motivo.mensaje,
    });
    await prefs.setString(kStockAvisosCola, json.encode(avisos));
    avisosColaNotifier.value++;
  }

  static Future<_ResultadoEnvio> _enviarRevision(String ip, Map<String, dynamic> item) async {
    try {
      final cuerpo = Map<String, dynamic>.from(item)..remove('usuario');
      final res = await http.post(
        Uri.parse('$esquemaPC://$ip/api/stock/revision'),
        headers: {...await cabecerasEnvio(), 'Content-Type': 'application/json'},
        body: json.encode(cuerpo),
      ).timeout(const Duration(seconds: 10));
      if (res.request != null) marcarLatidoSiEsDelPc(res.request!.url, res.statusCode);
      await anotarRespuestaIdentidad(res.headers, avisar: true);
      await RutasServidor.siSuspendida(res.statusCode, res.body);
      await comprobar401(res.statusCode);
      // 400: el PC dice que la revisión no vale; reenviarla no serviría de nada.
      // 410: su almacén se borró (o desactivó) en el PC; se descarta con aviso.
      switch (destinoRespuestaRevision(res.statusCode, res.body)) {
        case DestinoRevision.quitar:
          return _ResultadoEnvio.ok;
        case DestinoRevision.descartarConAviso:
          return _ResultadoEnvio.almacenBorrado;
        case DestinoRevision.sinPermiso:
          return _ResultadoEnvio.sinPermiso;
        case DestinoRevision.reintentar:
          return _ResultadoEnvio.error;
      }
    } catch (e) {
      ConexionPC.alErrorDeRed(e);
      return _ResultadoEnvio.error;
    }
  }

  /// Quita de la cola la revisión [item] ya enviada, salvo que mientras tanto
  /// se haya vuelto a guardar con más avance (entonces se queda para mandarla).
  static Future<void> _quitarRevisionEnviada(SharedPreferences prefs, Map<String, dynamic> item) async {
    final cola = leerColaMapas(prefs, kStockColaRevisiones);
    cola.removeWhere((e) => e['uid'] == item['uid'] && e['actualizada'] == item['actualizada']);
    await prefs.setString(kStockColaRevisiones, json.encode(cola));
  }

  /// Qué hacer con la revisión [item] según el resultado de enviarla: quitarla de la cola si el
  /// PC la ha resuelto (aceptada o rechazada para siempre) y, si ha sido por permisos o porque su
  /// almacén se borró en el PC, avisar al usuario.
  static Future<void> _resolverRevision(SharedPreferences prefs, Map<String, dynamic> item, _ResultadoEnvio resultado) async {
    if (resultado == _ResultadoEnvio.error) return;
    if (await _retenerSiRechazado(prefs, kStockColaRevisiones, item, resultado)) return;
    await _quitarRevisionEnviada(prefs, item);
    if (resultado == _ResultadoEnvio.sinPermiso) {
      _avisarSinPermiso(tt('lbl_revision_stock', 'Revisión del almacén'));
    } else if (resultado == _ResultadoEnvio.almacenBorrado) {
      await _guardarAvisoRevisionDescartada(prefs, item);
    }
  }

  /// Guarda (persistido, por si la app no está en primer plano) el aviso de que la revisión
  /// [item] se ha descartado porque su almacén se borró en el PC. El nombre sale de la propia
  /// revisión o, si no lo trae, de la caché de almacenes.
  static Future<void> _guardarAvisoRevisionDescartada(SharedPreferences prefs, Map<String, dynamic> item) async {
    String? nombre = item['almacen_nombre']?.toString();
    if (nombre == null || nombre.isEmpty) {
      nombre = AlmacenesCache.lista.where((a) => a['id'] == item['almacen_id']).firstOrNull?['nombre']?.toString();
    }
    final fecha = (item['fecha'] ?? item['periodo'] ?? '').toString();
    final avisos = leerColaMapas(prefs, kStockAvisosCola);
    avisos.add({'tipo': 'revision', 'almacen': nombre ?? '', 'fecha': fecha});
    await prefs.setString(kStockAvisosCola, json.encode(avisos));
    if (item['almacen_id'] != null) await prefs.remove('${kStockRevisionHoy}_alm${item['almacen_id']}');
    avisosColaNotifier.value++;
  }

  /// Si el PC guardó el alta [item] en otro almacén porque el pedido ya no existe (respuesta con
  /// `almacen_cambiado`), deja un aviso persistente: «el artículo X se guardó en Y porque Z se borró».
  static Future<void> _avisarAltaEnOtroAlmacen(Map<String, dynamic> item, String cuerpo) async {
    final destino = almacenDondeQuedoElAlta(cuerpo);
    if (destino == null) return;
    final prefs = await SharedPreferences.getInstance();
    String? pedido = item['almacen_nombre']?.toString();
    if (pedido == null || pedido.isEmpty) {
      pedido = AlmacenesCache.lista.where((a) => '${a['id']}' == item['almacen_id']?.toString()).firstOrNull?['nombre']?.toString();
    }
    final avisos = leerColaMapas(prefs, kStockAvisosCola);
    avisos.add({'tipo': 'alta', 'articulo': (item['nombre'] ?? '').toString(), 'almacen': pedido ?? '', 'destino': destino});
    await prefs.setString(kStockAvisosCola, json.encode(avisos));
    avisosColaNotifier.value++;
  }

  // ---------------------------------------------------------- «Enviar igualmente» (otros datos en el servidor)

  static bool _igualmente = false;
  static int _retenidos = 0;

  /// Envía los cambios hechos con otros datos. Lo que el PC rechace por permisos no se quita: se retiene. Si algo
  /// queda sin enviar (red, error) se recupera la identidad de antes y se volverá a preguntar. Devuelve cuántos
  /// cambios se han retenido.
  static Future<int> enviarIgualmente(String ip) async {
    final enCurso = _sincronizacionEnCurso;
    if (enCurso != null) await enCurso;
    final prefs = await SharedPreferences.getInstance();
    final vieja = prefs.getString(kClaveIdentidad);
    if (vieja != null) await prefs.setString(kStockEnvioIdentidad, vieja);
    await aceptarIdentidadServidor(prefs);
    _igualmente = true;
    _retenidos = 0;
    try {
      await sincronizarTodo(ip, silencioso: true);
    } finally {
      _igualmente = false;
      await _cerrarEnvioIgualmente(prefs);
    }
    return _retenidos;
  }

  static Future<void> _cerrarEnvioIgualmente(SharedPreferences prefs) async {
    final vieja = prefs.getString(kStockEnvioIdentidad);
    if (vieja == null) return;
    if (hayCambiosSinEnviar(prefs)) await prefs.setString(kClaveIdentidad, vieja);
    await prefs.remove(kStockEnvioIdentidad);
  }

  /// Durante «Enviar igualmente», un rechazo por permisos retiene [elemento] en vez de quitarlo. true si lo hace.
  static Future<bool> _retenerSiRechazado(
      SharedPreferences prefs, String cola, Object? elemento, _ResultadoEnvio resultado) async {
    if (!_igualmente || resultado != _ResultadoEnvio.sinPermiso) return false;
    await retener(prefs, cola, elemento);
    _retenidos++;
    return true;
  }

  /// Para las pruebas: el PC ha contestado 403 a [elemento].
  @visibleForTesting
  static Future<bool> rechazarPrueba(SharedPreferences prefs, String cola, Object? elemento) =>
      _retenerSiRechazado(prefs, cola, elemento, _ResultadoEnvio.sinPermiso);

  /// Intenta enviar ya la revisión [uid], justo después de guardarla.
  static Future<bool> intentarEnviarRevision(String ip, String uid) async {
    if (!await ConexionPC.accesible(ip)) return false;
    if (!AuthService.autenticado) await AuthService.cargar();
    if (!AuthService.autenticado) return false;
    final prefs = await SharedPreferences.getInstance();
    final item = leerColaMapas(prefs, kStockColaRevisiones).where((e) => e['uid'] == uid).firstOrNull;
    if (item == null) return true;
    if (estaRetenido(prefs, kStockColaRevisiones, item)) return false;
    final resultado = await _enviarRevision(ip, item);
    await _resolverRevision(prefs, item, resultado);
    return resultado == _ResultadoEnvio.ok;
  }

  /// Añade una descripción a [permisoDenegadoNotifier] para que la app avise
  /// al usuario de que un cambio pendiente se ha descartado por falta de
  /// permisos, en vez de dejarlo desaparecer en silencio de la cola.
  static void _avisarSinPermiso(String descripcion) {
    permisoDenegadoNotifier.value = [...permisoDenegadoNotifier.value, descripcion];
  }

  /// Quita de la cola [colaKey] los elementos ya enviados, por su 'localId', volviendo a leer la cola en
  /// ese momento: mientras se enviaba se ha podido añadir o cambiar algo (otro guardado, el envío inmediato),
  /// y guardar la copia leída al empezar lo pisaría y se perdería.
  static Future<void> _quitarDeCola(SharedPreferences prefs, String colaKey, Iterable<Map<String, dynamic>> enviados) async {
    final ids = enviados.map((e) => e['localId']).toSet();
    if (ids.isEmpty) return;
    final cola = leerColaMapas(prefs, colaKey);
    cola.removeWhere((e) => ids.contains(e['localId']));
    await prefs.setString(colaKey, json.encode(cola));
  }

  /// Igual que [_quitarDeCola] para la cola de borrados, que solo guarda ids.
  static Future<void> _quitarBorrados(SharedPreferences prefs, Iterable<int> enviados) async {
    final quitar = enviados.toSet();
    if (quitar.isEmpty) return;
    final cola = leerColaIds(prefs, kStockColaBorrados);
    cola.removeWhere(quitar.contains);
    await prefs.setString(kStockColaBorrados, json.encode(cola));
  }

  /// Intenta enviar solo el elemento [localId] de la cola [colaKey], con un
  /// tiempo de espera acotado por el propio envío. Se usa justo después de
  /// guardar algo, para poder decirle al usuario si ya está en el PC o si se
  /// ha quedado pendiente, sin bloquear la pantalla esperando el resto de la
  /// sincronización (eso se hace aparte, en segundo plano).
  static Future<bool> intentarEnviarInmediato(String ip, String colaKey, int localId) async {
    if (!await ConexionPC.accesible(ip)) return false;
    if (!AuthService.autenticado) await AuthService.cargar();
    if (!AuthService.autenticado) return false;
    final prefs = await SharedPreferences.getInstance();
    final cola = leerColaMapas(prefs, colaKey);
    Map<String, dynamic>? item;
    for (final e in cola) {
      if (e['localId'] == localId) {
        item = e;
        break;
      }
    }
    if (item == null) return true; // ya no está en la cola: se sincronizó por otra vía
    if (estaRetenido(prefs, colaKey, item)) return false;

    final resultado = colaKey == kStockColaMovimientos
        ? await _enviarMovimiento(ip, item)
        : await _enviarMaterial(ip, item, esNuevo: colaKey == kStockColaNuevos);
    if (await _retenerSiRechazado(prefs, colaKey, item, resultado)) return false;
    if (resultado != _ResultadoEnvio.error) {
      // ok o sinPermiso: en ambos casos se quita de la cola (si es sinPermiso
      // reintentarlo no serviría de nada) y se avisa al usuario si procede.
      await _quitarDeCola(prefs, colaKey, [item]);
    }
    if (resultado == _ResultadoEnvio.sinPermiso) {
      _avisarSinPermiso(item['nombre']?.toString() ?? tt('lbl_articulo', 'Artículo'));
    }
    return resultado == _ResultadoEnvio.ok;
  }

  /// Igual que [intentarEnviarInmediato] pero para un borrado, cuya cola solo
  /// guarda ids sueltos (no mapas con 'localId').
  static Future<bool> intentarBorrarInmediato(String ip, int id) async {
    if (!await ConexionPC.accesible(ip)) return false;
    if (!AuthService.autenticado) await AuthService.cargar();
    if (!AuthService.autenticado) return false;
    final prefs = await SharedPreferences.getInstance();
    if (estaRetenido(prefs, kStockColaBorrados, id)) return false;
    final resultado = await _enviarBorrado(ip, id);
    if (await _retenerSiRechazado(prefs, kStockColaBorrados, id, resultado)) return false;
    if (resultado != _ResultadoEnvio.error) {
      await _quitarBorrados(await SharedPreferences.getInstance(), [id]);
    }
    if (resultado == _ResultadoEnvio.sinPermiso) {
      _avisarSinPermiso(tt('msg_borrado_articulo', 'Borrado de artículo'));
    }
    return resultado == _ResultadoEnvio.ok;
  }

  static Future<void>? _sincronizacionEnCurso;

  /// Si ya hay una sincronización en marcha se reutiliza en vez de lanzar otra
  /// a la vez (antes cada guardado y el temporizador lanzaban la suya, y todas
  /// esperaban sus propios timeouts en paralelo).
  static Future<void> sincronizarTodo(String ip, {bool silencioso = false}) {
    final existente = _sincronizacionEnCurso;
    if (existente != null) return existente;
    // Red de seguridad: si una ejecución se cuelga, pasado el tiempo máximo
    // se libera la guarda para que el siguiente disparo vuelva a intentarlo.
    // La ejecución colgada puede seguir viva: cada operación lleva su
    // X-MantPro-Op (el PC la aplica una sola vez) y quitar de la cola relee
    // lo guardado, así que dos ejecuciones solapadas no pierden elementos.
    late final Future<void> actual;
    actual = (ejecutorPrueba ?? _sincronizarTodo)(ip, silencioso: silencioso)
        .timeout(tiempoMaximoSincronizacion, onTimeout: () {})
        .whenComplete(() {
      if (identical(_sincronizacionEnCurso, actual)) _sincronizacionEnCurso = null;
    });
    return _sincronizacionEnCurso = actual;
  }

  /// Tiempo máximo que una sincronización puede retener la guarda.
  @visibleForTesting
  static Duration tiempoMaximoSincronizacion = const Duration(minutes: 2);

  /// Sustituye a la sincronización real en las pruebas.
  @visibleForTesting
  static Future<void> Function(String ip, {bool silencioso})? ejecutorPrueba;

  /// Solo para pruebas: libera la guarda.
  @visibleForTesting
  static void reiniciarGuarda() => _sincronizacionEnCurso = null;

  static Future<void> _sincronizarTodo(String ip, {bool silencioso = false}) async {
    empezarIntentoPC();
    // La app se cerró en medio de un «Enviar igualmente»
    if (!_igualmente) await _cerrarEnvioIgualmente(await SharedPreferences.getInstance());
    // Sin conexión no se recorre ninguna cola ni se avisa a las pantallas:
    // lo guardado sigue en el móvil y se enviará en cuanto vuelva el PC.
    if (!await ConexionPC.accesible(ip, forzar: true)) return;
    final prefs = await SharedPreferences.getInstance();
    // La sincronización puede lanzarse fuera de la UI: recargamos el token.
    if (!AuthService.autenticado) await AuthService.cargar();
    if (!AuthService.autenticado) return; // sin sesión no se envía nada

    // 1. Artículos nuevos
    final colaNuevos = leerColaMapas(prefs, kStockColaNuevos);
    final nuevosQuitar = <Map<String, dynamic>>[];
    for (final item in colaNuevos) {
      if (estaRetenido(prefs, kStockColaNuevos, item)) continue;
      final resultado = await _enviarMaterial(ip, item, esNuevo: true);
      if (ConexionPC.sinConexion) break;
      if (await _retenerSiRechazado(prefs, kStockColaNuevos, item, resultado)) continue;
      if (resultado != _ResultadoEnvio.error) nuevosQuitar.add(item);
      if (resultado == _ResultadoEnvio.sinPermiso) {
        _avisarSinPermiso(item['nombre']?.toString() ?? tt('lbl_articulo', 'Artículo'));
      }
    }
    await _quitarDeCola(prefs, kStockColaNuevos, nuevosQuitar);

    // 2. Ediciones de artículos existentes
    final colaEdiciones = leerColaMapas(prefs, kStockColaEdiciones);
    final edicionesQuitar = <Map<String, dynamic>>[];
    for (final item in colaEdiciones) {
      if (estaRetenido(prefs, kStockColaEdiciones, item)) continue;
      final resultado = await _enviarMaterial(ip, item, esNuevo: false);
      if (ConexionPC.sinConexion) break;
      if (await _retenerSiRechazado(prefs, kStockColaEdiciones, item, resultado)) continue;
      if (resultado != _ResultadoEnvio.error) edicionesQuitar.add(item);
      if (resultado == _ResultadoEnvio.sinPermiso) {
        _avisarSinPermiso(item['nombre']?.toString() ?? tt('lbl_articulo', 'Artículo'));
      }
    }
    await _quitarDeCola(prefs, kStockColaEdiciones, edicionesQuitar);

    // 3. Movimientos (entradas/salidas)
    final colaMovimientos = leerColaMapas(prefs, kStockColaMovimientos);
    final movimientosQuitar = <Map<String, dynamic>>[];
    for (final item in colaMovimientos) {
      if (estaRetenido(prefs, kStockColaMovimientos, item)) continue;
      final resultado = await _enviarMovimiento(ip, item);
      if (ConexionPC.sinConexion) break;
      if (await _retenerSiRechazado(prefs, kStockColaMovimientos, item, resultado)) continue;
      if (resultado != _ResultadoEnvio.error) movimientosQuitar.add(item);
      if (resultado == _ResultadoEnvio.sinPermiso) {
        _avisarSinPermiso(tt('lbl_movimiento_stock', 'Movimiento de stock'));
      }
    }
    await _quitarDeCola(prefs, kStockColaMovimientos, movimientosQuitar);

    // 3b. Revisiones diarias del almacén
    for (final item in leerColaMapas(prefs, kStockColaRevisiones)) {
      if (estaRetenido(prefs, kStockColaRevisiones, item)) continue;
      final resultado = await _enviarRevision(ip, item);
      if (ConexionPC.sinConexion) break;
      await _resolverRevision(prefs, item, resultado);
    }

    // 4. Borrados
    final colaBorrados = leerColaIds(prefs, kStockColaBorrados);
    final borradosQuitar = <int>[];
    for (final id in colaBorrados) {
      if (estaRetenido(prefs, kStockColaBorrados, id)) continue;
      final resultado = await _enviarBorrado(ip, id);
      if (ConexionPC.sinConexion) break;
      if (await _retenerSiRechazado(prefs, kStockColaBorrados, id, resultado)) continue;
      if (resultado != _ResultadoEnvio.error) borradosQuitar.add(id);
      if (resultado == _ResultadoEnvio.sinPermiso) {
        _avisarSinPermiso(tt('msg_borrado_articulo', 'Borrado de artículo'));
      }
    }
    await _quitarBorrados(prefs, borradosQuitar);

    // 5. Refrescamos las cachés de lectura y los roles del usuario (por si
    // han cambiado en el PC mientras la app estaba conectada).
    try {
      // Almacenes que ve (antes que lo demás: decide de qué almacén se baja todo)
      final res = await httpGetAuth(Uri.parse('$esquemaPC://$ip/api/stock/almacenes'))
          .timeout(const Duration(seconds: 8));
      if (res.statusCode == 200) await AlmacenesCache.guardarRespuesta(res.body);
    } catch (_) {}
    try {
      // Sedes que ve, para agrupar los almacenes en el menú del edificio
      final res = await httpGetAuth(Uri.parse('$esquemaPC://$ip/api/sedes')).timeout(const Duration(seconds: 8));
      if (res.statusCode == 200) await SedesStock.guardarRespuesta(res.body);
    } catch (_) {}
    try {
      final res = await httpGetAuth(Uri.parse('$esquemaPC://$ip/api/stock/estructura').replace(queryParameters: paramsAlmacen()))
          .timeout(const Duration(seconds: 8));
      if (res.statusCode == 200) await prefs.setString(kStockCacheEstructura, res.body);
    } catch (_) {}
    try {
      final res = await httpGetAuth(Uri.parse('$esquemaPC://$ip/api/stock/materiales').replace(queryParameters: paramsAlmacen()))
          .timeout(const Duration(seconds: 8));
      if (res.statusCode == 200) await prefs.setString(kStockCacheMateriales, res.body);
    } catch (_) {}
    try {
      final res = await httpGetAuth(Uri.parse('$esquemaPC://$ip/api/stock/bajo_minimo').replace(queryParameters: paramsAlmacen()))
          .timeout(const Duration(seconds: 8));
      if (res.statusCode == 200) await prefs.setString(kStockCacheBajoMinimo, res.body);
    } catch (_) {}
    try {
      // Repuestos de las máquinas, para el «Se usa en…» de cada artículo.
      final res = await httpGetAuth(Uri.parse('$esquemaPC://$ip/api/repuestos'))
          .timeout(const Duration(seconds: 8));
      if (res.statusCode == 200) await prefs.setString(kStockCacheRepuestos, res.body);
    } catch (_) {}
    await AuthService.refrescarRoles();
    // Anuncios del operador de MantPro Cloud: los «Entendido» pendientes y los anuncios de ahora (anuncios.dart)
    await Anuncios.sincronizar('$esquemaPC://$ip', AuthService.cabeceras(), AuthService.login);

    if (!ConexionPC.sinConexion) datosSincronizadosNotifier.value++;
  }
}
