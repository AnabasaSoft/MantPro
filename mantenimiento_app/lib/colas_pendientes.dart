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
