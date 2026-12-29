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

/// Funciones puras para las colas de pendientes (ediciones y completados de pendientes
/// creados sin conexión).
library;

import 'dart:convert';

final RegExp _patronRef = RegExp(r"\[REF:([0-9A-Za-z_-]{1,40})\]");

/// Referencia «n» de la marca «[REF:n]» de unos detalles, o null si no la tienen.
String? refDeDetalles(String? detalles) =>
    detalles == null ? null : _patronRef.firstMatch(detalles)?.group(1);

/// Los ids de las colas pueden ser int (los de memoria) o String (según cómo se guardaron).
bool mismoIdCola(dynamic a, dynamic b) => '$a' == '$b';

/// Quita de la cola las ediciones anteriores del mismo pendiente y añade la nueva.
/// Si la nueva no trae máquina (el usuario no la cambió), conserva la que pidiera la edición sustituida
/// (un cambio de máquina aún sin enviar no se pierde al volver a editar el pendiente).
void sustituirEdicionEnCola(List<Map<String, dynamic>> cola, Map<String, dynamic> nueva) {
  final previas = cola.where((e) => mismoIdCola(e['id'], nueva['id'])).toList();
  cola.removeWhere((e) => mismoIdCola(e['id'], nueva['id']));
  if (!nueva.containsKey('maquina_id')) {
    for (final previa in previas) {
      for (final clave in const ['maquina_id', 'maquina_id_uuid']) {
        if (previa.containsKey(clave)) nueva[clave] = previa[clave];
      }
    }
  }
  cola.add(nueva);
}

/// `ref` que debe llevar la entrada de cola_salida al completar un pendiente. Solo se necesita
/// con id temporal (< 0). Se saca de los detalles ORIGINALES del pendiente (los de la lista, que
/// llevan la marca puesta al crearlo), no de los enviados: el usuario pudo editarlos.
String? refParaCompletar(int id, String? detallesOriginales) =>
    id >= 0 ? null : refDeDetalles(detallesOriginales);

/// Entrada de cola_ediciones de un pendiente. Con id temporal (< 0, creado sin conexión) lleva
/// además `ref` (la n de su [REF:n], sacada de los detalles ORIGINALES): el servidor resuelve con
/// ella el id real, sin tocar la entrada de cola_nuevos, que puede estar enviándose.
Map<String, dynamic> entradaEdicionPendiente({
  required int id,
  String? uuid,
  String? detallesOriginales,
  required Map<String, dynamic> campos,
}) {
  final ref = refParaCompletar(id, detallesOriginales);
  return {'id': id, if (uuid != null) 'uuid': uuid, if (ref != null) 'ref': ref, ...campos};
}

/// Entrada de la cola de borrados por `ref` (pendientes creados sin conexión), o null si el id
/// es normal (esos van por cola_borrados) o no hay marca.
Map<String, dynamic>? entradaBorradoPorRef(int id, String? detallesOriginales) {
  final ref = refParaCompletar(id, detallesOriginales);
  return ref == null ? null : {'ref': ref};
}

/// Máquina del trabajo como campos de cola (maquina_id y su uuid); vacío si no hay máquina.
Map<String, dynamic> camposMaquinaCola(int? maquinaId, String? maquinaUuid) => {
      if (maquinaId != null) 'maquina_id': maquinaId,
      if (maquinaId != null && maquinaUuid != null) 'maquina_id_uuid': maquinaUuid,
    };

/// Máquina de una EDICIÓN de pendiente: la clave `maquina_id` va siempre, también a null, para
/// que «Sin máquina» se envíe como campo vacío y el servidor la quite (sin la clave no se toca).
Map<String, dynamic> camposMaquinaEdicion(int? maquinaId, String? maquinaUuid) =>
    {'maquina_id': maquinaId, ...camposMaquinaCola(maquinaId, maquinaUuid)};

/// Máquina de una edición solo si el usuario la ha cambiado ([anterior] != [nueva]): entonces va como en
/// [camposMaquinaEdicion]. Si no, ninguna clave `maquina_id`: el servidor conserva la que tenga (puede
/// haberla cambiado otro en el PC mientras esta edición esperaba en la cola).
Map<String, dynamic> camposMaquinaSiCambia(int? anterior, int? nueva, String? maquinaUuid) =>
    anterior == nueva ? <String, dynamic>{} : camposMaquinaEdicion(nueva, maquinaUuid);

/// Contrata externa del trabajo como campos de cola: `contrata_id`, su uuid y su nombre (este solo para
/// mostrarlo, no se envía). Vacío si no hay contrata (un trabajo nuevo sin contrata no manda nada).
Map<String, dynamic> camposContrataCola(int? contrataId, String? contrataUuid, [String? contrataNombre]) => {
      if (contrataId != null) 'contrata_id': contrataId,
      if (contrataId != null && contrataUuid != null && contrataUuid.isNotEmpty) 'contrata_id_uuid': contrataUuid,
      if (contrataId != null && contrataNombre != null && contrataNombre.isNotEmpty) 'contrata_nombre': contrataNombre,
    };

/// ¿Ha cambiado la contrata de un trabajo? Una contrata ya borrada del PC no tiene id pero sí nombre (el que
/// se copió en el trabajo): «sin id y con nombre» es distinto de «sin id y sin nombre» (la quitaron).
bool contrataCambiada(int? idAntes, String? nombreAntes, int? idAhora, String? nombreAhora) =>
    idAntes != idAhora || (idAhora == null && (nombreAntes ?? '').isNotEmpty != (nombreAhora ?? '').isNotEmpty);

/// Contrata de una EDICIÓN de un trabajo ya enviado, solo si el usuario la ha cambiado: «ausente = no tocar,
/// vacío = quitar». Sin cambio, ninguna clave (el servidor conserva la que tenga, también una ya borrada). Con
/// cambio, `contrata_id` va siempre (a null = quitarla) y `contrata_origen` apunta lo que había en el servidor
/// ANTES de la primera edición sin enviar: así, volver a editar compara con el servidor y no con la edición
/// pendiente, y devolver la contrata a su valor original retira el cambio de la cola. [previa] es la entrada
/// de la cola que se sustituye (si la hay).
Map<String, dynamic> camposContrataEdicion({
  Map<String, dynamic>? previa,
  int? idActual,
  String? nombreActual,
  int? idNuevo,
  String? nombreNuevo,
  String? uuidNuevo,
}) {
  final origenPrevio = previa?['contrata_origen'];
  final origenId = origenPrevio is Map ? origenPrevio['id'] as int? : idActual;
  final origenNombre = origenPrevio is Map ? origenPrevio['nombre'] as String? : nombreActual;
  if (!contrataCambiada(origenId, origenNombre, idNuevo, nombreNuevo)) return <String, dynamic>{};
  return {
    'contrata_id': idNuevo,
    ...camposContrataCola(idNuevo, uuidNuevo, nombreNuevo),
    'contrata_origen': {'id': origenId, 'nombre': origenNombre},
  };
}

/// Valor del selector de contrata para «la que tenía el trabajo y ya no existe en el PC» (solo hay nombre).
const int kContrataBorrada = -1;

/// Una opción del selector de contrata: [valor] (null = ninguna, [kContrataBorrada], o el id), el texto y si
/// tiene documentos caducados.
class OpcionContrata {
  final int? valor;
  final String texto;
  final bool caducada;
  const OpcionContrata(this.valor, this.texto, {this.caducada = false});
}

/// Opciones del selector «Hecho por contrata»: «Ninguna», las de [lista] (con «⚠» y su especialidad) y, si el
/// trabajo tenía una que ya no está en la lista, su nombre con [plantillaNoDisponible] («{nombre} (ya no
/// disponible)»). Las entradas de [lista] marcadas `_perdida` (la elegida cuando se refrescó la lista y ya no
/// estaba) salen igual, con esa plantilla: nunca quedan fuera de las opciones.
List<OpcionContrata> opcionesContrata({
  required List<Map<String, dynamic>> lista,
  required int? inicialId,
  required String? inicialNombre,
  required String ninguna,
  required String plantillaNoDisponible,
}) {
  String noDisponible(String? n) => plantillaNoDisponible.replaceAll('{nombre}', n ?? '');
  return [
    OpcionContrata(null, ninguna),
    for (final c in lista)
      if (c['_perdida'] == true)
        OpcionContrata(c['id'] as int?, noDisponible(c['nombre']?.toString()))
      else
        OpcionContrata(
          c['id'] as int?,
          '${c['caducada'] == true ? '⚠ ' : ''}${c['nombre'] ?? ''}${(c['especialidad'] ?? '').toString().isNotEmpty ? ' · ${c['especialidad']}' : ''}',
          caducada: c['caducada'] == true,
        ),
    if (inicialId != null && !lista.any((c) => c['id'] == inicialId)) OpcionContrata(inicialId, noDisponible(inicialNombre)),
    if (inicialId == null && (inicialNombre ?? '').isNotEmpty) OpcionContrata(kContrataBorrada, noDisponible(inicialNombre)),
  ];
}

/// La lista de contratas tras refrescarla con el formulario abierto: si la contrata elegida ([sel]) ya no está en
/// la [nueva], se conserva su entrada de la [anterior] marcada `_perdida` (se enseña como «ya no disponible» y
/// no se rompe el desplegable). La del propio trabajo (que cubre `opcionesContrata`) también se conserva.
List<Map<String, dynamic>> fusionarContratas(List<Map<String, dynamic>> anterior, List<Map<String, dynamic>> nueva, int? sel) {
  final resultado = [...nueva];
  if (sel != null && sel != kContrataBorrada && !nueva.any((c) => c['id'] == sel)) {
    final vieja = anterior.where((c) => c['id'] == sel).firstOrNull;
    if (vieja != null) resultado.add({...vieja, '_perdida': true});
  }
  return resultado;
}

/// Contrata que deja un formulario: id, nombre y uuid. Lo que el usuario no toca vuelve TAL CUAL (id, nombre y
/// uuid del trabajo, sin buscar en la lista: el uuid de la lista podría ser de otra ruta); una borrada (sin
/// id) conserva solo su nombre; si elige otra, se toma de [lista] con su uuid (que puede ser null sin MantPro
/// Cloud). Una que ya no está en [lista] queda con el nombre que tenía.
({int? id, String? nombre, String? uuid}) contrataDelFormulario({
  required int? sel,
  required int? inicialId,
  required String? inicialNombre,
  required String? inicialUuid,
  required List<Map<String, dynamic>> lista,
}) {
  if (sel == null) return (id: null, nombre: null, uuid: null);
  if (sel == kContrataBorrada) return (id: null, nombre: inicialNombre, uuid: null);
  if (sel == inicialId) return (id: inicialId, nombre: inicialNombre, uuid: inicialUuid);
  final c = lista.where((x) => x['id'] == sel).firstOrNull;
  return (id: sel, nombre: c?['nombre']?.toString(), uuid: c?['uuid'] as String?);
}

/// Contrata de la edición de historial que sustituye a la reversión aún sin enviar de un trabajo: se compara con
/// la contrata del registro original de la reversión ([registro], un Registro.toJson: `contrataId`,
/// `contrataNombre`). Sin cambio, nada (ausente = no tocar).
Map<String, dynamic> camposContrataEdicionDeRegistro(Map<String, dynamic>? registro, int? idNuevo, String? nombreNuevo, String? uuidNuevo) =>
    camposContrataEdicion(
        idActual: registro?['contrataId'] as int?, nombreActual: registro?['contrataNombre'] as String?,
        idNuevo: idNuevo, nombreNuevo: nombreNuevo, uuidNuevo: uuidNuevo);

/// Campos del formulario de envío para la contrata de una entrada de cola: nada si no trae `contrata_id`
/// (ausente = no tocar); con la clave a null, campo vacío (quitar); con un id, el id y su uuid. Importe,
/// factura y adjuntos de la contrata NUNCA viajan desde el móvil.
Map<String, String> camposContrataEnvio(Map<String, dynamic> d) {
  if (!d.containsKey('contrata_id')) return <String, String>{};
  final id = d['contrata_id'];
  if (id == null || '$id'.isEmpty) return {'contrata_id': ''};
  final uuid = d['contrata_id_uuid'];
  return {'contrata_id': '$id', if (uuid != null && '$uuid'.isNotEmpty) 'contrata_id_uuid': '$uuid'};
}

/// Contrata habitual de un aviso ([id] y [uuid] como llegan en la lista de avisos) buscada en la [lista] guardada
/// en el móvil. Si trae uuid (el mismo en el PC y en la nube) solo vale el uuid: el id puede ser de otra contrata
/// en la otra ruta, así que si no está se devuelve [kContrataBorrada] (se enseña como «ya no disponible» y no se
/// envía). Sin uuid, su id; null si el aviso no tiene.
int? contrataHabitualEnLista(List<Map<String, dynamic>> lista, int? id, String? uuid) {
  if (id == null) return null;
  if (uuid != null && uuid.isNotEmpty) {
    final c = lista.where((x) => x['uuid'] == uuid).firstOrNull;
    return c == null ? kContrataBorrada : c['id'] as int?;
  }
  return id;
}

/// Lista y contrata preelegida del selector al completar un aviso. Sin contratas guardadas en el móvil pero con
/// habitual en el aviso, la lista es solo esa: se ve, sale elegida y no se pierde en silencio.
({List<Map<String, dynamic>> lista, int? habitual}) contratasAlCompletarAviso(
    List<Map<String, dynamic>> guardadas, int? id, String? nombre, String? uuid) {
  if (guardadas.isEmpty && id != null) {
    return (lista: [<String, dynamic>{'id': id, 'uuid': uuid, 'nombre': nombre, 'especialidad': '', 'caducada': false}], habitual: id);
  }
  return (lista: guardadas, habitual: contrataHabitualEnLista(guardadas, id, uuid));
}

/// Contrata con la que se completa un aviso, como campos de su cola (que es toda de texto); sin contrata, nada.
Map<String, String> camposContrataAviso(({int? id, String? nombre, String? uuid}) c) => {
      for (final e in camposContrataCola(c.id, c.uuid, c.nombre).entries) e.key: '${e.value}',
    };

/// Máquina de un pendiente tras aplicarle una edición de la cola: la de la edición si trae la
/// clave `maquina_id` (null = quitada); si no la trae (colas antiguas), la que ya tenía.
int? maquinaTrasEdicion(Map<String, dynamic> edicion, int? actual) =>
    edicion.containsKey('maquina_id') ? edicion['maquina_id'] as int? : actual;

/// Sede de la máquina [id] según la lista guardada en el móvil, o [alternativa] si no se sabe.
int? sedeDeMaquinaOr(List<Map<String, dynamic>> maquinas, int? id, int? alternativa) {
  if (id == null) return alternativa;
  for (final m in maquinas) {
    if (m['id'] == id) return (m['sede_id'] as int?) ?? alternativa;
  }
  return alternativa;
}

/// Asignado en local al dejar en borrador: el que ya estaba, y solo si no había nadie, quien lo deja.
int? asignadoTrasBorrador(int? asignadoA, int? usuarioId) => asignadoA ?? usuarioId;

/// true si la entrada de cola_ediciones / cola_borrados_ref con `ref` debe retirarse de la cola
/// tras un 404: el servidor no encuentra el pendiente Y su alta ya no está en cola_nuevos (ya se
/// envió), así que el pendiente no existe (lo completaron o borraron en otro sitio). Si el alta
/// sigue en cola_nuevos se mantiene. No aplicar a cola_salida (completar): no se pierde un trabajo.
bool descartarPorNoEncontrado(int? estado, String? ref, Iterable<String?> detallesDeNuevos) {
  if (estado != 404 || ref == null) return false;
  return !detallesDeNuevos.any((d) => refDeDetalles(d) == ref);
}

/// Código con el que el PC responde (404) a la edición de un pendiente que ya no existe (se completó o se
/// borró mientras la edición esperaba en la cola).
const String kErrorPendienteNoExiste = 'pendiente_no_existe';

/// true si la respuesta a una edición dice que su pendiente ya no existe en el PC: 404 con el código
/// [kErrorPendienteNoExiste] de la API. Un 404 sin él (un proxy, la nube sin desplegar) no cuenta: se reintenta.
bool edicionSinPendiente(int estado, String? cuerpo) {
  if (estado != 404 || cuerpo == null) return false;
  try {
    final v = json.decode(cuerpo);
    return v is Map && v['error'] == kErrorPendienteNoExiste;
  } catch (_) {
    return false;
  }
}

/// Texto que el técnico escribió en una edición que no se ha podido guardar, sin las marcas de fotos ni la
/// referencia y acortado a [maximo] caracteres, para enseñárselo en el aviso y que pueda volver a escribirlo.
String textoDeEdicion(String? detalles, {int maximo = 300}) {
  final limpio = (detalles ?? '')
      .replaceAll(RegExp(r"\[(FOTO|FOTO_DESPUES|FOTOS|REF):[^\]]*\]"), '')
      .replaceAll(RegExp(r"[ \t]+\n"), '\n')
      .trim();
  return limpio.length > maximo ? '${limpio.substring(0, maximo)}…' : limpio;
}

/// Motivo del aviso de una edición perdida: el mensaje del PC y, si había texto, el texto entre comillas.
String motivoEdicionPerdida(String? mensajePc, String? detalles) {
  final texto = textoDeEdicion(detalles);
  final m = (mensajePc ?? '').trim();
  if (texto.isEmpty) return m;
  return m.isEmpty ? '«$texto»' : '$m «$texto»';
}

final RegExp _patronFotoDespues = RegExp(r"\[FOTO_DESPUES:\s*(.*?)\]");

/// Nombre de la foto «después» que el servidor guarda en los detalles ([FOTO_DESPUES: x]), o null.
String? fotoDespuesServidorDe(String? detalles) =>
    detalles == null ? null : _patronFotoDespues.firstMatch(detalles)?.group(1)?.trim();

/// Detalles a enviar: si no hay foto «después» nueva y el pendiente ya tenía la marca
/// [FOTO_DESPUES: x], se vuelve a añadir (si no, completar o editar la perderían).
String conMarcaFotoDespues(String detallesEnviados, String? detallesOriginales, {required bool hayFotoNueva}) {
  final previa = fotoDespuesServidorDe(detallesOriginales);
  if (hayFotoNueva || previa == null || previa.isEmpty || _patronFotoDespues.hasMatch(detallesEnviados)) return detallesEnviados;
  return '$detallesEnviados [FOTO_DESPUES: $previa]';
}

/// Material de un borrador sin id (el material ya no existe en el almacén): no se envía al completar.
bool materialHuerfano(Map<String, dynamic> m) => m['material_id'] == null;

/// ¿Tiene el pendiente [id] (o el creado en el móvil con [ref]) algún cambio del móvil aún sin enviar en [colas]
/// (nuevos, ediciones…)? Mientras lo tenga, lo que se ve en el móvil (p. ej. su foto) es lo local; cuando ya no,
/// manda lo que tiene el PC, que puede haberse cambiado allí.
bool tieneCambiosSinEnviar(Iterable<List<Map<String, dynamic>>> colas, Object id, String? ref) => colas.any((cola) =>
    cola.any((e) => (e['id'] != null && '${e['id']}' == '$id') || (ref != null && e['ref'] != null && '${e['ref']}' == ref)));

final RegExp _rutaFicheroMovil = RegExp(r'^/(data|storage|sdcard)/\S+\.\w{2,5}$');

/// ¿Es [texto] la ruta de un fichero del propio móvil (p. ej. una foto en /data/user/0/…/app_flutter/)?
bool esRutaFicheroMovil(String? texto) => texto != null && _rutaFicheroMovil.hasMatch(texto.trim());

/// Descripción con la que se abre el formulario de editar un trabajo del historial: la de la edición sin enviar
/// ([deEdicion]) si la hay; si no, la original del PC ([original], raw_desc); y si falta, la que se muestra
/// ([mostrada]). Nunca una ruta de fichero del móvil: un fallo antiguo dejaba la ruta de la foto en ese campo y,
/// al guardar, se subía al PC en lugar de la descripción.
String descripcionParaEditar(String? deEdicion, String? original, String mostrada) {
  for (final t in [deEdicion, original]) {
    if (t != null && !esRutaFicheroMovil(t)) return t;
  }
  return esRutaFicheroMovil(mostrada) ? '' : mostrada;
}
