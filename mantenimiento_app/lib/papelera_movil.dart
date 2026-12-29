// -*- coding: utf-8 -*-
// SPDX-License-Identifier: AGPL-3.0-or-later
//
// MantPro - Sistema de Mantenimiento Preventivo (papelera en el móvil)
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

/// Papelera sin conexión (lógica pura sobre SharedPreferences, sin pantallas ni red).
///
/// - `papelera_cache`: lo que devolvió GET /api/papelera.
/// - `papelera_local`: copias de los pendientes borrados en este móvil, hasta que la lista del servidor las trae.
/// - `cola_papelera_restaurar`: restauraciones por enviar (van antes que todo lo demás).
/// - `papelera_mapa`: id temporal -> id real de lo restaurado (o descartado). Se vuelve a aplicar antes de cada
///   envío, así una pantalla que aún tenga el id temporal en memoria no lo manda nunca.
///
/// Lo restaurado sin conexión lleva un id temporal negativo: las colas que lo usen esperan hasta que el
/// servidor contesta.
library;

import 'dart:convert';
import 'package:shared_preferences/shared_preferences.dart';
import 'cambio_usuario.dart';
import 'colas_pendientes.dart';

const String kPapeleraCache = 'papelera_cache';
const String kPapeleraLocal = 'papelera_local';
const String kColaRestaurarPapelera = 'cola_papelera_restaurar';
const String kPapeleraMapa = 'papelera_mapa';

/// Caché en la que se enseña cada tipo.
const Map<String, String> kCachePorTipo = {'pendiente': 'trabajos_pc', 'trabajo': 'historial_cache', 'aviso': 'avisos_cache'};

/// Tipo del id que lleva cada cola (cola_borrados_ref no lleva id: nunca recibe nada restaurado).
const Map<String, String> kTipoDeCola = {
  'cola_ediciones': 'pendiente',
  'cola_salida': 'pendiente',
  'cola_borrados': 'pendiente',
  'historial_cola_ediciones': 'trabajo',
  'cola_revertir': 'trabajo',
  'avisos_cola_completados': 'aviso',
  'avisos_cola_restaurar': 'aviso',
};

/// Una traducción de `papelera_mapa` que ya nada usa se conserva aún este tiempo: una pestaña con las colas en
/// memoria puede volver a guardar el id temporal. Mientras algo lo use, no se retira nunca.
const Duration _vidaMapa = Duration(days: 1);
/// Sincronizaciones correctas sin ver su entrada tras las que se deja de esperar un «recuperar».
const int _maxSinEntrada = 3;
/// Los ids temporales de la papelera van por debajo de -10^15: la app usa -milisegundos para otras cosas.
const int _baseTemporal = 1000000000000000;
int _ultimoTemporal = 0;

/// Un id temporal (negativo) que no se repite.
int nuevoIdTemporal() {
  var v = DateTime.now().millisecondsSinceEpoch;
  if (v <= _ultimoTemporal) v = _ultimoTemporal + 1;
  _ultimoTemporal = v;
  return -(_baseTemporal + v);
}

List<dynamic> _lista(SharedPreferences prefs, String clave) {
  try {
    final v = json.decode(prefs.getString(clave) ?? '[]');
    return v is List ? v : [];
  } catch (_) {
    return [];
  }
}

Map<String, dynamic> _mapa(SharedPreferences prefs, String clave) {
  try {
    return Map<String, dynamic>.from(json.decode(prefs.getString(clave) ?? '{}') as Map);
  } catch (_) {
    return {};
  }
}

List<Map<String, dynamic>> listaPapelera(SharedPreferences prefs, String clave) =>
    _lista(prefs, clave).whereType<Map>().map((e) => Map<String, dynamic>.from(e)).toList();

Future<void> _guardar(SharedPreferences prefs, String clave, Object valor) => prefs.setString(clave, json.encode(valor));

// ---------------------------------------------------------------- copia local al borrar

/// Guarda lo borrado en este móvil para que salga al momento en su papelera. [pendiente]: el PendientePC en JSON.
/// [extras]: {clave de mapa local: valor} de sus fotos y etiquetas (se devuelven al recuperarlo).
Future<void> guardarCopiaLocal(SharedPreferences prefs,
    {required Map<String, dynamic> pendiente, required String usuario, Map<String, dynamic> extras = const {}, DateTime? ahora}) async {
  final locales = listaPapelera(prefs, kPapeleraLocal)..removeWhere((l) => l['id'] == pendiente['id']);
  locales.insert(0, {
    'id': pendiente['id'],
    'ref': refDeDetalles(pendiente['detalles']?.toString()),
    'uuid': pendiente['uuid'],
    'fecha': (ahora ?? DateTime.now()).toString().substring(0, 19),
    'usuario': usuario,
    'pendiente': pendiente,
    'extras': extras,
  });
  await _guardar(prefs, kPapeleraLocal, locales);
}

/// ¿Sigue en una cola el borrado de [local]?
bool borradoSinEnviar(SharedPreferences prefs, Map<String, dynamic> local) =>
    _lista(prefs, 'cola_borrados').any((id) => mismoIdCola(id, local['id'])) ||
    (local['ref'] != null && _lista(prefs, 'cola_borrados_ref').any((e) => e is Map && '${e['ref']}' == '${local['ref']}'));

/// ¿Es [entrada] (del servidor) la de la copia [local]?
bool _coincide(Map<String, dynamic> local, Map<String, dynamic> entrada) {
  if (entrada['tipo'] != 'pendiente') return false;
  final original = entrada['uuid_original'];
  if (local['uuid'] != null && original == local['uuid']) return true;
  if (original == 'id:${local['id']}') return true;
  final elemento = entrada['elemento'];
  return local['ref'] != null && elemento is Map && refDeDetalles(elemento['detalles']?.toString()) == '${local['ref']}';
}

Map<String, dynamic>? _entradaDe(Iterable<Map<String, dynamic>> entradas, Map<String, dynamic> local) {
  for (final e in entradas) {
    if (_coincide(local, e)) return e;
  }
  return null;
}

// ---------------------------------------------------------------- lo que se enseña

/// Las filas de la pantalla: lo borrado en este móvil que el servidor aún no lista y lo del servidor (sin lo que
/// ya está en cola de restauración). {'origen': 'local'|'servidor', 'tipo', 'titulo', 'fecha', 'usuario', 'dias',
/// 'sinEnviar', 'clave', 'local'|'entrada'}.
List<Map<String, dynamic>> filasPapelera(SharedPreferences prefs) {
  final enCola = {for (final r in listaPapelera(prefs, kColaRestaurarPapelera)) r['uuid_entrada']};
  final servidor = listaPapelera(prefs, kPapeleraCache).where((e) => !enCola.contains(e['uuid'])).toList();
  final filas = <Map<String, dynamic>>[];
  final tapadas = <Object?>{};
  for (final l in listaPapelera(prefs, kPapeleraLocal)) {
    if (l['recuperar'] == true) continue;
    final sinEnviar = borradoSinEnviar(prefs, l);
    final entrada = _entradaDe(servidor, l);
    if (entrada != null) {
      if (!sinEnviar) continue;                 // ya se envió y el servidor la trae: se enseña la suya
      tapadas.add(entrada['uuid']);
    }
    filas.add({'origen': 'local', 'tipo': 'pendiente', 'titulo': (l['pendiente'] as Map)['titulo'] ?? '', 'fecha': l['fecha'],
        'usuario': l['usuario'] ?? '', 'dias': null, 'sinEnviar': sinEnviar, 'clave': 'local:${l['id']}', 'local': l});
  }
  for (final e in servidor) {
    if (tapadas.contains(e['uuid'])) continue;
    filas.add({'origen': 'servidor', 'tipo': e['tipo'], 'titulo': e['titulo'] ?? '', 'fecha': e['fecha_borrado'],
        'usuario': e['borrado_por_nombre'] ?? '', 'dias': e['dias_restantes'], 'sinEnviar': false, 'clave': '${e['uuid']}', 'entrada': e});
  }
  filas.sort((a, b) => '${b['fecha']}'.compareTo('${a['fecha']}'));
  return filas;
}

// ---------------------------------------------------------------- restaurar (todo sin conexión)

Map<String, dynamic>? _elementoDeCache(Map<String, dynamic> entrada, int idTemp) {
  final e = entrada['elemento'];
  if (e is! Map) return null;
  final conId = <String, dynamic>{...Map<String, dynamic>.from(e), 'id': idTemp};
  return entrada['tipo'] == 'trabajo' ? mapaHistorialDeApi(conId) : conId;
}

Future<void> _encolar(SharedPreferences prefs, Map<String, dynamic> entrada, int idTemp) async {
  final cola = listaPapelera(prefs, kColaRestaurarPapelera);
  if (!cola.any((r) => r['uuid_entrada'] == entrada['uuid'])) {
    final elemento = entrada['elemento'];
    cola.add({
      'uuid_entrada': entrada['uuid'],
      'tipo': entrada['tipo'],
      'uuid_nuevo': elemento is Map ? elemento['uuid'] : null,
      'idTemp': idTemp,
      'op': 'mp-pap-${(-idTemp).toRadixString(36)}-${entrada['uuid'].hashCode.toRadixString(36)}',
      'titulo': entrada['titulo'] ?? '',
      'fecha_borrado': entrada['fecha_borrado'],
      'elemento': _elementoDeCache(entrada, idTemp),
      if (entrada['tipo'] == 'foto') 'foto': entrada['foto'],
    });
    await _guardar(prefs, kColaRestaurarPapelera, cola);
  }
  await _guardar(prefs, kPapeleraCache, listaPapelera(prefs, kPapeleraCache)..removeWhere((e) => e['uuid'] == entrada['uuid']));
  await superponerRestaurados(prefs);
}

// ---------------------------------------------------------------- fotos sueltas

/// [texto] (descripción o detalles) con la foto [nombre] de vuelta: en su sitio («antes»/«despues») si está libre y,
/// si no, en la colección. Igual que `fotos.con_foto_repuesta` del PC.
String textoConFoto(String texto, String nombre, String campo) {
  if (_saleEn(texto, nombre)) return texto;
  final marca = const {'antes': 'FOTO', 'despues': 'FOTO_DESPUES'}[campo];
  if (marca != null && !texto.contains('[$marca:')) return '${texto.trimRight()}\n[$marca: $nombre]';
  return _conGaleria(texto, [..._galeria(texto), nombre]);
}

/// [texto] sin la foto [nombre] (lo que se deshace si el PC no la restaura).
String textoSinFoto(String texto, String nombre) {
  var t = texto;
  for (final marca in const ['FOTO', 'FOTO_DESPUES']) {
    t = t.replaceAll(RegExp('\\n?\\[$marca:\\s*${RegExp.escape(nombre)}\\s*\\]'), '');
  }
  return _galeria(t).contains(nombre) ? _conGaleria(t, _galeria(t)..remove(nombre)) : t;
}

final RegExp _reGaleria = RegExp(r'\n?\[FOTOS:\s*(.*?)\]');

List<String> _galeria(String texto) =>
    _reGaleria.firstMatch(texto)?.group(1)!.split(',').map((e) => e.trim()).where((e) => e.isNotEmpty).toList() ?? [];

String _conGaleria(String texto, List<String> nombres) {
  final t = texto.replaceAll(_reGaleria, '').trimRight();
  if (nombres.isEmpty) return t;
  return '$t${t.isEmpty ? '' : '\n'}[FOTOS: ${nombres.join(', ')}]';
}

bool _saleEn(String texto, String nombre) =>
    _galeria(texto).contains(nombre) ||
    RegExp('\\[(FOTO|FOTO_DESPUES):\\s*${RegExp.escape(nombre)}\\s*\\]').hasMatch(texto);

/// Un trabajo de la caché del historial (ver `mapaHistorialDeApi`) con la foto puesta o quitada.
Map<String, dynamic> _trabajoConFoto(Map<String, dynamic> m, String nombre, String campo, bool poner) {
  final galeria = [for (final x in (m['serverFotosExtra'] as List? ?? const [])) '$x'];
  final sale = m['serverImageName'] == nombre || m['serverImageNameDespues'] == nombre || galeria.contains(nombre);
  if (poner && !sale) {
    final hueco = const {'antes': 'serverImageName', 'despues': 'serverImageNameDespues'}[campo];
    if (hueco != null && '${m[hueco] ?? ''}'.isEmpty) {
      m[hueco] = nombre;
    } else {
      galeria.add(nombre);
    }
  } else if (!poner) {
    for (final hueco in const ['serverImageName', 'serverImageNameDespues']) {
      if (m[hueco] == nombre) m[hueco] = null;
    }
    galeria.remove(nombre);
  }
  m['serverFotosExtra'] = galeria;
  final original = m['imagePath'];
  if (original is String && original.contains('[')) {
    m['imagePath'] = poner ? textoConFoto(original, nombre, campo) : textoSinFoto(original, nombre);
  }
  return m;
}

/// Pone (o quita) la foto restaurada en lo que el móvil tiene guardado de su trabajo o pendiente, también en los
/// cambios aún sin enviar (van detrás de la restauración y, sin ella, la volverían a quitar).
/// Con [colas] en false solo se toca la caché (lo que se refresca al sincronizar), no los cambios sin enviar.
Future<void> ponerFoto(SharedPreferences prefs, Object? foto, {bool poner = true, bool colas = true}) async {
  if (foto is! Map || foto['padre'] is! Map) return;
  final padre = foto['padre'] as Map, id = padre['id'];
  final nombre = '${foto['nombre']}', campo = '${foto['campo']}';
  if (id == null) return;          // el trabajo o pendiente no está: lo dirá el PC

  Future<void> cambiar(String clave, void Function(Map<String, dynamic>) cambio) async {
    if (prefs.getString(clave) == null) return;
    final lista = _lista(prefs, clave);
    var hay = false;
    for (var i = 0; i < lista.length; i++) {
      final e = lista[i];
      if (e is Map && mismoIdCola(e['id'], id)) {
        final m = Map<String, dynamic>.from(e);
        cambio(m);
        lista[i] = m;
        hay = true;
      }
    }
    if (hay) await _guardar(prefs, clave, lista);
  }

  void enDetalles(Map<String, dynamic> m) {
    final texto = m['detalles'];
    if (texto is String) m['detalles'] = poner ? textoConFoto(texto, nombre, campo) : textoSinFoto(texto, nombre);
  }

  if (padre['tipo'] == 'pendiente') {
    for (final c in ['trabajos_pc', if (colas) ...['cola_ediciones', 'cola_salida']]) {
      await cambiar(c, enDetalles);
    }
    return;
  }
  for (final c in ['historial_cache', ...prefs.getKeys().where((k) => k.startsWith('historial_maquina_'))]) {
    await cambiar(c, (m) => _trabajoConFoto(m, nombre, campo, poner));
  }
  if (!colas) return;
  await cambiar('historial_cola_ediciones', (m) {
    final lista = m['fotosExtraMantener'];
    if (lista is! List) return;
    final nombres = [for (final x in lista) '$x']..remove(nombre);
    if (poner) nombres.add(nombre);      // el PC solo conserva de esta lista las que ya son de la colección
    m['fotosExtraMantener'] = nombres;
  });
}

Future<void> _quitarLocal(SharedPreferences prefs, Object? id) =>
    _guardar(prefs, kPapeleraLocal, listaPapelera(prefs, kPapeleraLocal)..removeWhere((l) => l['id'] == id));

/// Recupera una fila de [filasPapelera]: reaparece al momento y lo que haga falta queda en cola.
Future<void> recuperarFila(SharedPreferences prefs, Map<String, dynamic> fila) async {
  if (fila['origen'] == 'servidor') {
    await _encolar(prefs, Map<String, dynamic>.from(fila['entrada'] as Map), nuevoIdTemporal());
  } else {
    await recuperarLocal(prefs, Map<String, dynamic>.from(fila['local'] as Map));
  }
}

/// Recupera lo borrado en este móvil (también el «Deshacer»). Sin enviar: se quita de la cola de borrados y
/// vuelve tal cual. Ya enviado: se restaura su entrada del servidor (o, si aún no se ha bajado, se apunta para
/// hacerlo al bajarla, ver [reconciliarPapelera]).
Future<void> recuperarLocal(SharedPreferences prefs, Map<String, dynamic> local) async {
  final id = local['id'];
  final actual = listaPapelera(prefs, kPapeleraLocal).where((l) => l['id'] == id).firstOrNull;
  if (actual == null || actual['recuperar'] == true) return;
  final sinEnviar = borradoSinEnviar(prefs, actual);
  final pendiente = Map<String, dynamic>.from(actual['pendiente'] as Map);
  await _restaurarExtras(prefs, actual['extras']);
  if (sinEnviar) {
    await _guardar(prefs, 'cola_borrados', _lista(prefs, 'cola_borrados')..removeWhere((x) => mismoIdCola(x, id)));
    if (actual['ref'] != null) {
      await _guardar(prefs, 'cola_borrados_ref',
          _lista(prefs, 'cola_borrados_ref')..removeWhere((e) => e is Map && '${e['ref']}' == '${actual['ref']}'));
    }
    await _insertar(prefs, 'trabajos_pc', pendiente);
    // Por si el borrado iba de camino: la copia queda marcada hasta ver la papelera del servidor.
    actual['recuperar'] = true;
  } else {
    final entrada = _entradaDe(listaPapelera(prefs, kPapeleraCache), actual);
    if (entrada != null) {
      await _quitarLocal(prefs, id);
      await _encolar(prefs, entrada, nuevoIdTemporal());
      return;
    }
    final temporal = nuevoIdTemporal();
    actual['recuperar'] = true;
    actual['idTemp'] = temporal;
    actual['pendiente'] = {...pendiente, 'id': temporal};
    await _insertar(prefs, 'trabajos_pc', actual['pendiente']);
  }
  final locales = listaPapelera(prefs, kPapeleraLocal);
  final i = locales.indexWhere((l) => l['id'] == id);
  if (i != -1) locales[i] = actual;
  await _guardar(prefs, kPapeleraLocal, locales);
}

Future<void> _restaurarExtras(SharedPreferences prefs, Object? extras) async {
  if (extras is! Map) return;
  for (final e in extras.entries) {
    if (e.value is! Map || (e.value as Map).isEmpty) continue;
    await _guardar(prefs, '${e.key}', _mapa(prefs, '${e.key}')..addAll(Map<String, dynamic>.from(e.value as Map)));
  }
}

Future<void> _insertar(SharedPreferences prefs, String clave, Map<String, dynamic> elemento) async {
  final lista = _lista(prefs, clave);
  if (lista.any((x) => x is Map && x['id'] == elemento['id'])) return;
  await _guardar(prefs, clave, [elemento, ...lista]);
}

/// Vuelve a poner en las cachés lo restaurado que el servidor aún no tiene (una descarga las sustituye enteras).
Future<void> superponerRestaurados(SharedPreferences prefs) async {
  bool consumido(String tipo, Object? id) => kTipoDeCola.entries.any((c) =>
      c.value == tipo &&
      const ['cola_salida', 'cola_borrados', 'cola_revertir'].contains(c.key) &&
      _lista(prefs, c.key).any((e) => mismoIdCola(e is Map ? e['id'] : e, id)));
  for (final r in listaPapelera(prefs, kColaRestaurarPapelera)) {
    final elemento = r['elemento'], tipo = '${r['tipo']}';
    if (tipo == 'foto') await ponerFoto(prefs, r['foto']);
    if (elemento is! Map || !kCachePorTipo.containsKey(tipo) || consumido(tipo, r['idTemp'])) continue;
    await _insertar(prefs, kCachePorTipo[tipo]!, Map<String, dynamic>.from(elemento));
  }
  for (final l in listaPapelera(prefs, kPapeleraLocal)) {
    if (l['recuperar'] != true || l['idTemp'] == null || consumido('pendiente', l['idTemp'])) continue;
    await _insertar(prefs, 'trabajos_pc', Map<String, dynamic>.from(l['pendiente'] as Map));
  }
}

/// Deja de esperar el «recuperar» de [local] (su entrada no aparece). Solo avisa si ya se había enseñado con id
/// temporal (el borrado constaba como enviado); lo apuntado sobre esa copia se descarta.
Future<void> _caducarRecuperar(
    SharedPreferences prefs, Map<String, dynamic> local, String resultado, List<FalloRestaurar> fallos) async {
  final titulo = (local['pendiente'] as Map)['titulo'] ?? '';
  final temporal = local['idTemp'];
  if (temporal != null) {
    await _apuntarEnMapa(prefs, 'pendiente', temporal, null, null, titulo);
    fallos.add(FalloRestaurar('$titulo', resultado));
  }
  if (borradoSinEnviar(prefs, local)) {
    // El borrado aún está en cola: la copia vuelve a verse en la papelera del móvil.
    await _cambiarLocal(prefs, local['id'], (l) => l..remove('recuperar')..remove('idTemp')..remove('sinEntrada'));
  } else {
    await _quitarLocal(prefs, local['id']);
  }
}

Future<void> _cambiarLocal(SharedPreferences prefs, Object? id, void Function(Map<String, dynamic>) cambio) async {
  final locales = listaPapelera(prefs, kPapeleraLocal);
  for (final l in locales.where((l) => l['id'] == id)) {
    cambio(l);
  }
  await _guardar(prefs, kPapeleraLocal, locales);
}

/// El PC no tiene papelera (versión anterior): no hay entrada que esperar para nada de lo pedido recuperar.
Future<List<FalloRestaurar>> descartarRecuperaciones(SharedPreferences prefs) async {
  final fallos = <FalloRestaurar>[];
  for (final l in listaPapelera(prefs, kPapeleraLocal)) {
    if (l['recuperar'] == true) await _caducarRecuperar(prefs, l, 'pc_antiguo', fallos);
  }
  for (final t in await aplicarMapa(prefs)) {
    fallos.add(FalloRestaurar(t, 'descartados'));
  }
  return fallos;
}

/// Guarda la lista recién bajada del servidor y la cruza con las copias locales. Devuelve de lo que hay que avisar.
Future<List<FalloRestaurar>> reconciliarPapelera(SharedPreferences prefs, List<dynamic> bajadas) async {
  final fallos = <FalloRestaurar>[];
  // Lo de un tipo que esta versión no conoce no se enseña (lo traerá un PC más nuevo)
  var entradas = bajadas
      .whereType<Map>()
      .map((e) => Map<String, dynamic>.from(e))
      .where((e) => e['tipo'] == 'foto' || kCachePorTipo.containsKey(e['tipo']))
      .toList();
  final enCola = {for (final r in listaPapelera(prefs, kColaRestaurarPapelera)) r['uuid_entrada']};
  entradas.removeWhere((e) => enCola.contains(e['uuid']));
  await _guardar(prefs, kPapeleraCache, entradas);
  for (final l in listaPapelera(prefs, kPapeleraLocal)) {
    final sinEnviar = borradoSinEnviar(prefs, l);
    if (l['recuperar'] != true) {
      if (!sinEnviar) await _quitarLocal(prefs, l['id']);   // manda la lista del servidor
      continue;
    }
    final entrada = _entradaDe(entradas, l);
    if (entrada != null) {
      var temporal = l['idTemp'] as int?;
      if (temporal == null) {
        temporal = nuevoIdTemporal();
        await _renombrar(prefs, 'pendiente', '${l['id']}', temporal, null);
      }
      await _quitarLocal(prefs, l['id']);
      await _encolar(prefs, entrada, temporal);
      continue;
    }
    final veces = ((l['sinEntrada'] as int?) ?? 0) + 1;
    if (veces >= _maxSinEntrada) {
      await _caducarRecuperar(prefs, l, 'sin_confirmar', fallos);
    } else {
      await _cambiarLocal(prefs, l['id'], (x) => x['sinEntrada'] = veces);
    }
  }
  for (final t in await aplicarMapa(prefs)) {
    fallos.add(FalloRestaurar(t, 'descartados'));
  }
  return fallos;
}

// ---------------------------------------------------------------- id temporal -> id real

/// Los «tipo:id» que no se pueden enviar: lo que espera su restauración y cualquier id temporal ya resuelto que
/// alguien haya vuelto a guardar (se traduce con [aplicarMapa] antes de enviarlo).
Set<String> idsBloqueados(SharedPreferences prefs) => {
      ..._mapa(prefs, kPapeleraMapa).keys,
      for (final r in listaPapelera(prefs, kColaRestaurarPapelera)) '${r['tipo']}:${r['idTemp']}',
      for (final l in listaPapelera(prefs, kPapeleraLocal))
        if (l['recuperar'] == true && l['idTemp'] != null) 'pendiente:${l['idTemp']}',
    };

/// ¿Tiene que esperar en [cola] este [elemento] (mapa con `id`, o el id suelto)?
bool esperaRestauracion(Set<String> bloqueados, String cola, Object? elemento) =>
    bloqueados.contains('${kTipoDeCola[cola]}:${elemento is Map ? elemento['id'] : elemento}');

/// ¿Es [id] un id temporal de algo restaurado (aún pendiente o ya resuelto)?
bool esTemporalDePapelera(SharedPreferences prefs, String tipo, Object? id) =>
    idsBloqueados(prefs).contains('$tipo:$id');

/// Las entradas de las colas que esperan: (cola, elemento).
List<(String, Object?)> entradasRetenidas(SharedPreferences prefs) {
  final b = idsBloqueados(prefs);
  return [
    for (final c in kTipoDeCola.keys)
      for (final e in _lista(prefs, c))
        if (esperaRestauracion(b, c, e)) (c, e),
  ];
}

Future<void> _apuntarEnMapa(SharedPreferences prefs, String tipo, Object? temporal, Object? id, Object? uuid, Object? titulo,
    {DateTime? ahora}) async {
  final t = (ahora ?? DateTime.now()).millisecondsSinceEpoch;
  final mapa = _mapa(prefs, kPapeleraMapa)..['$tipo:$temporal'] = {'id': id, 'uuid': uuid, 'titulo': titulo, 't': t};
  await _guardar(prefs, kPapeleraMapa, mapa);
}

/// ¿Queda alguna cola o caché con ese id?
bool _referenciado(SharedPreferences prefs, String tipo, String id) {
  if (!kCachePorTipo.containsKey(tipo)) return false;
  bool es(Object? x) => '${x is Map ? x['id'] : x}' == id;
  final listas = [
    for (final c in kTipoDeCola.entries)
      if (c.value == tipo) c.key,
    kCachePorTipo[tipo]!,
    if (tipo == 'pendiente') kPapeleraLocal,
  ];
  if (listas.any((c) => _lista(prefs, c).any(es))) return true;
  if (_mapa(prefs, 'checklist_borradores').containsKey('$tipo:$id')) return true;
  final mapas = [
    if (tipo == 'pendiente') ...const [
      'uuids_cola_borrados', 'fotos_locales_map', 'fotos_despues_locales_map', 'galeria_locales_map', 'tags_locales_map'
    ],
    if (tipo == 'aviso') ...const ['uuids_avisos_cola_restaurar', 'avisos_cola_restaurar_ops'],
  ];
  return mapas.any((c) => _mapa(prefs, c).containsKey(id));
}

/// Retira de `papelera_mapa` las traducciones que ya nada usa (ver [_vidaMapa]). Se llama tras [aplicarMapa].
Future<void> podarMapa(SharedPreferences prefs, {DateTime? ahora}) async {
  if (prefs.getString(kPapeleraMapa) == null) return;
  final t = (ahora ?? DateTime.now()).millisecondsSinceEpoch;
  final mapa = _mapa(prefs, kPapeleraMapa)
    ..removeWhere((k, v) {
      final i = k.indexOf(':');
      if (i < 0 || v is! Map) return true;
      return t - ((v['t'] as num?) ?? 0) > _vidaMapa.inMilliseconds &&
          !_referenciado(prefs, k.substring(0, i), k.substring(i + 1));
    });
  if (mapa.isEmpty) {
    await prefs.remove(kPapeleraMapa);
  } else {
    await _guardar(prefs, kPapeleraMapa, mapa);
  }
}

/// Cambia en las colas y cachés el id [viejo] de un [tipo] por [nuevo] (null = descartado: se quita todo).
/// Devuelve cuántos cambios sin enviar se han descartado.
Future<int> _renombrar(SharedPreferences prefs, String tipo, String viejo, int? nuevo, String? uuid) async {
  var descartados = 0;
  if (!kCachePorTipo.containsKey(tipo)) return descartados;   // un tipo que esta versión no conoce: se ignora
  bool esEl(Object? id) => '$id' == viejo;

  // [texto]: el id se guarda como texto en esa cola.
  Future<void> cola(String clave, {bool texto = false, bool cambiosSinEnviar = true}) async {
    if (prefs.getString(clave) == null) return;
    var cambiado = false;
    final salida = <dynamic>[];
    for (final e in _lista(prefs, clave)) {
      final id = e is Map ? e['id'] : e;
      if (!esEl(id)) {
        salida.add(e);
        continue;
      }
      cambiado = true;
      if (nuevo == null) {
        if (cambiosSinEnviar) descartados++;
        continue;
      }
      final valor = texto ? '$nuevo' : nuevo;
      if (e is! Map) {
        salida.add(valor);
        continue;
      }
      final m = Map<String, dynamic>.from(e)..['id'] = valor;
      if (uuid != null) m['uuid'] = uuid;
      if (cambiosSinEnviar) m.remove('ref');       // ya tiene id real
      if (m['registro'] is Map && esEl((m['registro'] as Map)['id'])) {
        m['registro'] = {...Map<String, dynamic>.from(m['registro'] as Map), 'id': nuevo, if (uuid != null) 'uuid': uuid};
      }
      salida.add(m);
    }
    if (cambiado) await _guardar(prefs, clave, salida);
  }

  Future<void> mapa(String clave, String de, String? a) async {
    if (prefs.getString(clave) == null) return;
    final m = _mapa(prefs, clave);
    if (!m.containsKey(de)) return;
    final v = m.remove(de);
    if (a != null) m[a] = v;
    await _guardar(prefs, clave, m);
  }

  for (final c in kTipoDeCola.entries) {
    if (c.value != tipo) continue;
    await cola(c.key, texto: const ['historial_cola_ediciones', 'cola_revertir', 'avisos_cola_completados', 'avisos_cola_restaurar'].contains(c.key));
  }
  await cola(kCachePorTipo[tipo]!, cambiosSinEnviar: false);

  final nuevoTexto = nuevo?.toString();
  final claveUuids = tipo == 'pendiente' ? 'uuids_cola_borrados' : (tipo == 'aviso' ? 'uuids_avisos_cola_restaurar' : null);
  if (claveUuids != null) {
    await mapa(claveUuids, viejo, nuevoTexto);
    final colaConUuid = tipo == 'pendiente' ? 'cola_borrados' : 'avisos_cola_restaurar';
    if (uuid != null && nuevo != null && _lista(prefs, colaConUuid).any((x) => '$x' == nuevoTexto)) {
      await _guardar(prefs, claveUuids, _mapa(prefs, claveUuids)..[nuevoTexto!] = uuid);
    }
  }
  if (tipo == 'aviso') await mapa('avisos_cola_restaurar_ops', viejo, nuevoTexto);
  await mapa('checklist_borradores', '$tipo:$viejo', nuevo == null ? null : '$tipo:${uuid ?? nuevo}');
  if (tipo == 'pendiente') {
    for (final c in const ['fotos_locales_map', 'fotos_despues_locales_map', 'galeria_locales_map', 'tags_locales_map']) {
      await mapa(c, viejo, nuevoTexto);
    }
    final locales = listaPapelera(prefs, kPapeleraLocal);
    if (locales.any((l) => esEl(l['id']))) {
      if (nuevo == null) {
        locales.removeWhere((l) => esEl(l['id']));
      } else {
        for (final l in locales.where((l) => esEl(l['id']))) {
          l['id'] = nuevo;
          l['uuid'] = uuid ?? l['uuid'];
          l['pendiente'] = {...Map<String, dynamic>.from(l['pendiente'] as Map), 'id': nuevo, if (uuid != null) 'uuid': uuid};
        }
      }
      await _guardar(prefs, kPapeleraLocal, locales);
    }
  }
  return descartados;
}

/// Aplica `papelera_mapa` a las colas y cachés. Devuelve los títulos de lo restaurado sin éxito cuyos cambios sin
/// enviar se acaban de descartar. Se puede repetir.
Future<List<String>> aplicarMapa(SharedPreferences prefs) async {
  final descartados = <String>[];
  for (final e in _mapa(prefs, kPapeleraMapa).entries) {
    final i = e.key.indexOf(':');
    final v = e.value;
    if (i < 0 || v is! Map) continue;
    final n = await _renombrar(prefs, e.key.substring(0, i), e.key.substring(i + 1), v['id'] as int?, v['uuid'] as String?);
    if (n > 0) descartados.add('${v['titulo'] ?? ''}');
  }
  return descartados;
}

// ---------------------------------------------------------------- envío de la cola

typedef RespuestaRestaurar = ({int codigo, String cuerpo});

/// Resultado de una restauración que no se ha podido hacer (para avisar al usuario). [resultado]: el del servidor
/// («no_existe», «caducada», «sin_permiso», «error», «padre_no_existe»), «rechazada» (403/400, con el [motivo] del servidor),
/// «pc_antiguo» (404/405: el PC no tiene papelera), «sin_confirmar» (su entrada nunca apareció) o «descartados»
/// (cambios sobre algo que no se restauró).
class FalloRestaurar {
  final String titulo, resultado;
  final String? motivo;
  const FalloRestaurar(this.titulo, this.resultado, [this.motivo]);
}

/// El cuerpo de la petición de [entrada]. «id:N» (sin MantPro Cloud) va con su huella: el número solo no la
/// identifica si la petición llega a otra base.
Map<String, dynamic> cuerpoRestaurar(Map<String, dynamic> entrada) => {
      'uuids': [entrada['uuid_entrada']],
      if ('${entrada['uuid_entrada']}'.startsWith('id:'))
        'huellas': {
          '${entrada['uuid_entrada']}': {
            'tipo': entrada['tipo'],
            'fecha_borrado': entrada['fecha_borrado'],
            'titulo': entrada['titulo'] ?? '',
          }
        },
    };

/// Envía `cola_papelera_restaurar` (una petición por entrada, con su `op`) y aplica los ids reales. [enviar]
/// devuelve null si no hubo respuesta. [apartar]: en el cambio de usuario, true si un rechazo por permisos debe
/// dejar la entrada en la cola. Con respuesta de red o 5xx se reintenta; con cualquier resultado del servidor sale de la cola.
Future<List<FalloRestaurar>> enviarRestauraciones(SharedPreferences prefs,
    {required Future<RespuestaRestaurar?> Function(Map<String, dynamic> entrada) enviar,
    bool Function(Map<String, dynamic> entrada)? apartar}) async {
  final fallos = <FalloRestaurar>[];
  // Las fotos, detrás: si van con el trabajo o pendiente del que eran, este tiene que estar ya.
  final cola = listaPapelera(prefs, kColaRestaurarPapelera);
  for (final r in [...cola.where((r) => r['tipo'] != 'foto'), ...cola.where((r) => r['tipo'] == 'foto')]) {
    final res = await enviar(r);
    if (res == null) break;
    String? resultado, motivo;
    Object? id, uuid;
    if (res.codigo == 200) {
      try {
        final d = (json.decode(res.cuerpo)['resultados'] as List).first as Map;
        resultado = d['resultado'] as String?;
        if (resultado == 'restaurado') {
          id = d['id_nuevo'] as int?;
          uuid = d['uuid_nuevo'] as String?;
          if (id == null) continue;
        }
      } catch (_) {
        continue;   // respuesta ilegible (un proxy, un portal cautivo): se reintenta
      }
      if (resultado == null) continue;
    } else if (res.codigo == 403 || res.codigo == 400) {
      resultado = 'rechazada';
      motivo = motivoDeRespuesta(res.cuerpo);
    } else if (res.codigo == 404 || res.codigo == 405) {
      resultado = 'pc_antiguo';   // un PC anterior a la papelera: no se atasca lo que espera detrás
    } else {
      continue;
    }
    final bien = resultado == 'restaurado';
    if (const ['sin_permiso', 'rechazada', 'pc_antiguo'].contains(resultado) && (apartar?.call(r) ?? false)) continue;
    if (r['tipo'] != 'foto') {
      await _apuntarEnMapa(prefs, '${r['tipo']}', r['idTemp'], id, uuid, r['titulo']);
    } else if (!bien) {
      // «no_existe»: puede que el PC aún no tenga el fichero; lo apuntado sin enviar se queda como está
      await ponerFoto(prefs, r['foto'], poner: false, colas: resultado != 'no_existe');
    }
    if (!bien) fallos.add(FalloRestaurar('${r['titulo'] ?? ''}', resultado, motivo));
    for (final t in await aplicarMapa(prefs)) {
      fallos.add(FalloRestaurar(t, 'descartados'));
    }
    // Se relee la cola: puede haber entrado algo mientras se enviaba.
    await _guardar(prefs, kColaRestaurarPapelera,
        listaPapelera(prefs, kColaRestaurarPapelera)..removeWhere((x) => x['uuid_entrada'] == r['uuid_entrada']));
  }
  for (final t in await aplicarMapa(prefs)) {
    fallos.add(FalloRestaurar(t, 'descartados'));
  }
  await podarMapa(prefs);
  return fallos;
}
