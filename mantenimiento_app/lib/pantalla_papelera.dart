// -*- coding: utf-8 -*-
// SPDX-License-Identifier: AGPL-3.0-or-later
//
// MantPro - Sistema de Mantenimiento Preventivo (pantalla Papelera)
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

/// La papelera de la app: lo borrado (en este móvil y, ya sincronizado, en cualquier sitio) se puede recuperar,
/// también sin conexión (ver papelera_movil.dart). Eliminar, vaciar y los días: solo en el PC y en la web.
library;

import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'package:flutter/material.dart';
import 'package:path/path.dart' as path;
import 'package:path_provider/path_provider.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'conexion_segura.dart';
import 'i18n/strings.dart';
import 'lecturas.dart';
import 'main.dart';
import 'papelera_movil.dart';

class PapeleraCache {
  /// Baja la papelera del servidor y la cruza con lo borrado en este móvil. Solo para quien puede hacer trabajos.
  /// Todo dentro del cerrojo de envío: la lista se cruza con las colas y nadie debe estar enviándolas.
  static Future<void> sincronizar(String ip) async {
    if (!AuthService.puedeHacerTrabajos) return;
    await serializarEnvioSinError(() async {
      try {
        final url = Uri.parse("$esquemaPC://$ip/api/papelera?fotos=1");
        final alPc = urlEsDelPc(url);
        final res = await httpGetAuth(url).timeout(const Duration(seconds: 10));
        if (!envioVigente()) return;
        final prefs = await SharedPreferences.getInstance();
        if (res.statusCode == 404 || res.statusCode == 405) {
          // Un PC anterior a la papelera. Por la nube no se descarta nada: se volverá a intentar.
          if (alPc) avisarFallosPapelera(await descartarRecuperaciones(prefs));
          return;
        }
        if (res.statusCode != 200) return;
        final lista = json.decode(res.body);
        if (lista is! List) return;
        avisarFallosPapelera(await reconciliarPapelera(prefs, lista));
      } catch (_) {/* sin conexión: se queda lo guardado */}
    });
  }
}

class PantallaPapelera extends StatefulWidget {
  const PantallaPapelera({super.key});
  @override
  State<PantallaPapelera> createState() => _PantallaPapeleraState();
}

class _PantallaPapeleraState extends State<PantallaPapelera> {
  List<Map<String, dynamic>> _filas = [];
  final Set<String> _marcadas = {};
  String? _dirDocs;          // donde la app guarda las fotos descargadas

  @override
  void initState() {
    super.initState();
    datosSincronizadosNotifier.addListener(_cargar);
    getApplicationDocumentsDirectory().then((d) {
      if (mounted) setState(() => _dirDocs = d.path);
    }).catchError((_) {});
    _cargar();
    unawaited(_refrescar());
  }

  @override
  void dispose() {
    datosSincronizadosNotifier.removeListener(_cargar);
    super.dispose();
  }

  Future<void> _cargar() async {
    final prefs = await SharedPreferences.getInstance();
    if (!mounted) return;
    setState(() {
      _filas = filasPapelera(prefs);
      _marcadas.retainAll(_filas.map((f) => f['clave'] as String));
    });
  }

  Future<void> _refrescar() async {
    final ip = (await SharedPreferences.getInstance()).getString('pc_ip_url');
    if (ip == null) return;
    await PapeleraCache.sincronizar(ip);
    await _cargar();
  }

  /// La miniatura de una fila de foto (un icono si la foto no está en el móvil); null en las demás.
  Widget? _miniatura(Map<String, dynamic> f) {
    if (f['tipo'] != 'foto') return null;
    final nombre = '${((f['entrada'] as Map?)?['foto'] as Map?)?['nombre'] ?? ''}';
    final fichero = _dirDocs == null || nombre.isEmpty ? null : File(path.join(_dirDocs!, nombre));
    final hay = fichero != null && !esVideoNombre(nombre) && fichero.existsSync();
    return SizedBox(
        width: 56,
        height: 56,
        child: hay
            ? Image.file(fichero, fit: BoxFit.cover, cacheWidth: 112, errorBuilder: (ctx, error, pila) => const Icon(Icons.broken_image))
            : const Icon(Icons.image_outlined));
  }

  Future<void> _restaurar() async {
    final prefs = await SharedPreferences.getInstance();
    final elegidas = _filas.where((f) => _marcadas.contains(f['clave'])).toList();
    for (final f in elegidas) {
      await recuperarFila(prefs, f);
    }
    _marcadas.clear();
    datosSincronizadosNotifier.value++;
    if (!mounted) return;
    ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text(t('papelera_msg_deshecho').replaceAll('{n}', '${elegidas.length}'))));
    final ip = prefs.getString('pc_ip_url');
    if (ip != null) unawaited(SincronizadorGlobal.sincronizarTodo(ip, esperarFotos: false));
  }

  String _detalle(Map<String, dynamic> f) => [
        t('papelera_tipo_${f['tipo']}'),
        t('papelera_borrado_el').replaceAll('{fecha}', fechaCortaIdioma('${f['fecha']}')),
        if ('${f['usuario']}'.isNotEmpty) t('papelera_borrado_por').replaceAll('{nombre}', '${f['usuario']}'),
        if (f['dias'] != null) t('papelera_quedan').replaceAll('{n}', '${f['dias']}'),
        if (f['sinEnviar'] == true) t('papelera_sin_enviar'),
      ].join(' · ');

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: Text(t('papelera_titulo'))),
      body: RefreshIndicator(
        onRefresh: _refrescar,
        child: _filas.isEmpty
            ? ListView(children: [
                SizedBox(height: MediaQuery.of(context).size.height * 0.3),
                Center(child: Text(t('papelera_vacia'))),
              ])
            : ListView.builder(
                physics: const AlwaysScrollableScrollPhysics(),
                itemCount: _filas.length,
                itemBuilder: (context, i) {
                  final f = _filas[i];
                  final clave = f['clave'] as String;
                  return CheckboxListTile(
                    controlAffinity: ListTileControlAffinity.leading,
                    value: _marcadas.contains(clave),
                    onChanged: (v) => setState(() => v == true ? _marcadas.add(clave) : _marcadas.remove(clave)),
                    title: Text('${f['titulo']}'),
                    subtitle: Text(_detalle(f)),
                    secondary: _miniatura(f),
                  );
                },
              ),
      ),
      bottomNavigationBar: _marcadas.isEmpty
          ? null
          : SafeArea(
              child: Padding(
                padding: const EdgeInsets.all(8),
                child: ElevatedButton.icon(
                  icon: const Icon(Icons.restore_from_trash),
                  label: Text('${t('papelera_btn_restaurar')} (${_marcadas.length})'),
                  onPressed: _restaurar,
                ),
              ),
            ),
    );
  }
}
