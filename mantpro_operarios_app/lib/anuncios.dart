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

/// Anuncios del operador de MantPro Cloud (avisos de mantenimiento del servicio, novedades…).
///
/// Este fichero es IDÉNTICO en las tres apps (MantPro, MantPro Stock y MantPro Operarios) salvo la línea 4: si se
/// cambia en una, se copia a las otras dos.
///
/// Sin conexión, como todo lo demás:
/// 1. Al sincronizar se descargan (GET /api/anuncios, del PC o de la nube) con los textos en todos los idiomas y su
///    fecha de fin, y se guardan en el móvil por usuario.
/// 2. Se enseñan desde esa copia, haya o no conexión, hasta que el usuario pulsa «Entendido» (o cierra el cuadro)
///    o hasta que acaban.
/// 3. «Entendido» se apunta al momento en el móvil y va a una cola (`cola_anuncios_vistos`) que se envía
///    (POST /api/anuncios/visto) en la siguiente sincronización, con el token de ese mismo usuario.
library;

import 'dart:convert';
import 'package:flutter/material.dart';
import 'package:http/http.dart' as http;
import 'package:shared_preferences/shared_preferences.dart';
import 'i18n/strings.dart';

class Anuncios {
  static const _claveCache = 'anuncios_cache';          // {login: [anuncio]}
  static const _claveVistos = 'anuncios_vistos';        // {login: [{id, hasta}]}: entendidos en este móvil
  static const _claveCola = 'cola_anuncios_vistos';     // [{id, login, hasta}]: falta decírselo al servidor
  static bool _mostrando = false;

  static String _quien(String? login) => (login ?? '').trim().toLowerCase();

  static DateTime? _fin(Object? hasta) => hasta is String ? DateTime.tryParse(hasta) : null;

  /// ¿Sigue vigente? (sin fecha de fin válida se da por acabado).
  static bool _vigente(Object? hasta) {
    final fin = _fin(hasta);
    return fin != null && DateTime.now().toUtc().isBefore(fin);
  }

  static Map<String, dynamic> _mapa(SharedPreferences prefs, String clave) {
    try {
      final v = json.decode(prefs.getString(clave) ?? '{}');
      return v is Map ? Map<String, dynamic>.from(v) : {};
    } catch (_) {
      return {};
    }
  }

  static List<Map<String, dynamic>> _lista(Object? v) =>
      v is List ? v.whereType<Map>().map((e) => Map<String, dynamic>.from(e)).toList() : [];

  static List<Map<String, dynamic>> _cola(SharedPreferences prefs) {
    try {
      return _lista(json.decode(prefs.getString(_claveCola) ?? '[]'));
    } catch (_) {
      return [];
    }
  }

  /// Envía los «Entendido» pendientes de [login] y descarga sus anuncios. [base]: «https://ip:puerto» del PC o la
  /// ruta de la nube; [cabeceras]: las de la sesión (token). Sin conexión, o con un PC antiguo sin esta ruta, no
  /// hace nada y se sigue con lo guardado.
  static Future<void> sincronizar(String base, Map<String, String> cabeceras, String? login) async {
    final quien = _quien(login);
    if (quien.isEmpty) return;
    final prefs = await SharedPreferences.getInstance();

    // 1. La cola: solo los de este usuario (el token es el suyo); los que ya acabaron se olvidan sin enviarlos
    final cola = _cola(prefs);
    final quedan = <Map<String, dynamic>>[];
    for (final v in cola) {
      if (!_vigente(v['hasta'])) continue;
      if (v['login'] != quien) {
        quedan.add(v);
        continue;
      }
      try {
        final r = await http
            .post(Uri.parse('$base/api/anuncios/visto'),
                headers: {...cabeceras, 'Content-Type': 'application/json'}, body: json.encode({'id': v['id']}))
            .timeout(const Duration(seconds: 5));
        // 200: apuntado; 404: ya no está activo. Lo demás (sin conexión, 503, 402…) se reintenta luego
        if (r.statusCode != 200 && r.statusCode != 404) quedan.add(v);
      } catch (_) {
        quedan.add(v);
      }
    }
    await prefs.setString(_claveCola, json.encode(quedan));

    // 2. Los anuncios de ahora
    try {
      final r = await http.get(Uri.parse('$base/api/anuncios'), headers: cabeceras).timeout(const Duration(seconds: 5));
      if (r.statusCode != 200) return;
      final datos = json.decode(r.body);
      if (datos is! Map || datos['anuncios'] is! List) return;
      final cache = _mapa(prefs, _claveCache);
      cache[quien] = _lista(datos['anuncios']);
      await prefs.setString(_claveCache, json.encode(cache));
    } catch (_) {}
  }

  /// Los anuncios guardados de [login] que siguen vigentes y aún no ha entendido en este móvil.
  static Future<List<Map<String, dynamic>>> pendientes(String? login) async {
    final quien = _quien(login);
    if (quien.isEmpty) return [];
    final prefs = await SharedPreferences.getInstance();
    final vistos = _lista(_mapa(prefs, _claveVistos)[quien]).map((v) => v['id']).toSet();
    return _lista(_mapa(prefs, _claveCache)[quien])
        .where((a) => a['id'] is int && _vigente(a['hasta']) && !vistos.contains(a['id']))
        .toList();
  }

  /// «Entendido»: se apunta ya en el móvil y se encola para el servidor. De paso se limpian los que acabaron.
  static Future<void> marcarVisto(String? login, Map<String, dynamic> anuncio) async {
    final quien = _quien(login);
    if (quien.isEmpty) return;
    final prefs = await SharedPreferences.getInstance();
    final apunte = {'id': anuncio['id'], 'hasta': anuncio['hasta']};
    final vistos = _mapa(prefs, _claveVistos);
    for (final k in vistos.keys.toList()) {
      final l = _lista(vistos[k]).where((v) => _vigente(v['hasta'])).toList();
      if (l.isEmpty) {
        vistos.remove(k);
      } else {
        vistos[k] = l;
      }
    }
    vistos[quien] = [..._lista(vistos[quien]), apunte];
    await prefs.setString(_claveVistos, json.encode(vistos));
    final cola = _cola(prefs);
    cola.add({...apunte, 'login': quien});
    await prefs.setString(_claveCola, json.encode(cola));
  }

  /// (título, texto) en el idioma de la app o, si ese idioma no tiene nada, en español (o el primero que haya).
  static (String, String) textos(Map<String, dynamic> anuncio) {
    final t = anuncio['textos'] is Map ? Map<String, dynamic>.from(anuncio['textos']) : <String, dynamic>{};
    Map? par = t[idiomaNotifier.value] is Map ? t[idiomaNotifier.value] : null;
    if (par == null || '${par['titulo'] ?? ''}${par['texto'] ?? ''}'.isEmpty) {
      par = t['es'] is Map ? t['es'] : (t.values.whereType<Map>().firstOrNull);
    }
    return ('${par?['titulo'] ?? ''}', '${par?['texto'] ?? ''}');
  }

  /// Enseña, uno detrás de otro, los anuncios que [login] aún no ha entendido. Cerrar el cuadro cuenta como
  /// «Entendido», igual que en el PC.
  static Future<void> mostrarPendientes(BuildContext context, String? login) async {
    if (_mostrando) return;
    _mostrando = true;
    try {
      for (final a in await pendientes(login)) {
        if (!context.mounted) return;
        final (titulo, texto) = textos(a);
        final importante = a['nivel'] == 'importante';
        await showDialog<void>(
          context: context,
          builder: (ctx) => AlertDialog(
            icon: Icon(importante ? Icons.warning_amber_rounded : Icons.campaign_outlined,
                color: importante ? Colors.orange : Theme.of(ctx).colorScheme.primary, size: 36),
            title: Text(t('title_nube_anuncio'), style: const TextStyle(fontSize: 16)),
            content: SingleChildScrollView(
              child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.start, children: [
                if (titulo.isNotEmpty)
                  Text(titulo, style: const TextStyle(fontWeight: FontWeight.bold, fontSize: 17)),
                if (titulo.isNotEmpty && texto.isNotEmpty) const SizedBox(height: 10),
                if (texto.isNotEmpty) Text(texto),
              ]),
            ),
            actions: [
              FilledButton(onPressed: () => Navigator.pop(ctx), child: Text(t('btn_nube_entendido'))),
            ],
          ),
        );
        await marcarVisto(login, a);
      }
    } finally {
      _mostrando = false;
    }
  }
}
