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

/// Documentación técnica por máquina (manuales, planos, esquemas), de solo
/// consulta en el móvil y disponible sin conexión:
///
/// - La lista llega de /api/documentos y se guarda en SharedPreferences.
/// - Los ficheros se bajan a `documentos_maquinas/` dentro de la carpeta de
///   documentos de la app, y se vuelven a bajar si cambia su sha256.
/// - Los ficheros que ya no están en la lista se borran del móvil.
/// - La lógica de decisión (validar nombres, qué bajar, qué borrar) está en
///   funciones puras para poder probarla sin red ni disco.
library;

import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:math';

import 'package:crypto/crypto.dart';
import 'package:flutter/material.dart';
import 'package:open_filex/open_filex.dart';
import 'package:http/http.dart' as http;
import 'package:path_provider/path_provider.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'conexion_segura.dart' show esquemaPC;
import 'i18n/strings.dart';
import 'sedes.dart' show sedeElegidaNotifier, enSedeElegida;
import 'main.dart' show MaquinasCache, httpGetAuth, comprobar401, AuthService, datosSincronizadosNotifier;

final RegExp _patronFichero = RegExp(r'^doc_[0-9a-f]{32}\.(pdf|jpg|jpeg|png|webp)$');

/// Un nombre de fichero del servidor solo se usa en local si tiene exactamente
/// la forma esperada: nunca rutas ni nombres arbitrarios.
bool nombreDocumentoValido(String? fichero) => fichero != null && _patronFichero.hasMatch(fichero);

final RegExp _patronSha = RegExp(r'^[0-9a-f]{64}$');

/// Un sha256 válido son 64 dígitos hexadecimales; sin él no se acepta el fichero.
bool sha256Valido(String? sha) => sha != null && _patronSha.hasMatch(sha.toLowerCase());

/// Extrae la lista de documentos de la respuesta del servidor. Devuelve null si
/// `documentos` no es de verdad una lista (no hay que tocar la caché ni borrar).
List<Map<String, dynamic>>? listaDocumentosDeRespuesta(dynamic datos) {
  if (datos is! Map || datos['documentos'] is! List) return null;
  final r = <Map<String, dynamic>>[];
  for (final e in datos['documentos'] as List) {
    if (e is Map) r.add(Map<String, dynamic>.from(e));
  }
  return r;
}

/// Un fichero local ya conocido: tamaño, fecha de modificación y sha256.
class HuellaLocal {
  final int tamano;
  final int mtime;
  final String sha;
  const HuellaLocal(this.tamano, this.mtime, this.sha);
  Map<String, dynamic> toJson() => {'t': tamano, 'm': mtime, 's': sha};
  static HuellaLocal? desdeJson(dynamic j) => j is Map && j['t'] is int && j['m'] is int && j['s'] is String
      ? HuellaLocal(j['t'], j['m'], j['s'])
      : null;
}

/// ¿Hay que recalcular el sha256 de un fichero? Solo si no hay huella
/// guardada o ha cambiado su tamaño o su fecha de modificación.
bool hayQueRecalcularSha(HuellaLocal? guardada, int tamano, int mtime) =>
    guardada == null || guardada.tamano != tamano || guardada.mtime != mtime;

/// Resultado de [planificarSincronizacionDocumentos].
class PlanDocumentos {
  final List<Map<String, dynamic>> descargar;
  final List<String> borrar;
  const PlanDocumentos(this.descargar, this.borrar);
}

/// Decide qué documentos hay que bajar y qué ficheros locales borrar.
///
/// [docs] es la lista del servidor; [shaLocales] asocia el nombre de cada
/// fichero presente en local con su sha256 (en minúsculas). Se baja lo que
/// falta o cuyo sha256 no coincide; se borra todo fichero local que no
/// corresponda a un documento válido de la lista. Las entradas con nombre o
/// sha256 inválidos se ignoran (no se bajan y, si ya hay fichero local, se
/// conserva el que haya hasta que el servidor mande datos correctos).
PlanDocumentos planificarSincronizacionDocumentos(
    List<Map<String, dynamic>> docs, Map<String, String> shaLocales) {
  final validos = <String, Map<String, dynamic>>{};
  final nombres = <String>{};
  for (final d in docs) {
    final f = d['fichero']?.toString();
    if (!nombreDocumentoValido(f)) continue;
    nombres.add(f!);
    if (sha256Valido(d['sha256']?.toString())) validos[f] = d;
  }
  final descargar = <Map<String, dynamic>>[];
  validos.forEach((f, d) {
    final sha = d['sha256'].toString().toLowerCase();
    final local = shaLocales[f];
    if (local == null || local.toLowerCase() != sha) descargar.add(d);
  });
  final borrar = shaLocales.keys.where((f) => !nombres.contains(f)).toList()..sort();
  return PlanDocumentos(descargar, borrar);
}

/// Tamaño legible (B, KB, MB).
String tamanoLegible(int bytes) {
  if (bytes < 1024) return '$bytes B';
  if (bytes < 1024 * 1024) return '${(bytes / 1024).toStringAsFixed(0)} KB';
  return '${(bytes / (1024 * 1024)).toStringAsFixed(1)} MB';
}

/// Tiempo mínimo entre dos peticiones de la lista de documentos sin forzar.
const Duration kRefrescoMinimoDocumentos = Duration(seconds: 20);

/// ¿Hay que volver a pedir la lista? Sí si se fuerza, si nunca se ha bajado o
/// si ya han pasado [kRefrescoMinimoDocumentos] desde la [ultima] vez.
bool debeRefrescarListaDocumentos(DateTime? ultima, DateTime ahora, {bool forzar = false}) =>
    forzar || ultima == null || ahora.difference(ultima) >= kRefrescoMinimoDocumentos;

/// ¿Ha cambiado la lista guardada ([antes]) respecto a la [nueva]?
bool listaDocumentosCambio(String? antes, String nueva) => antes != nueva;

class DocumentosCache {
  static const _clave = 'documentos_cache';
  static const _claveHuellas = 'documentos_huellas';
  /// Descargas en curso por nombre de fichero, compartidas por el segundo
  /// plano y el toque en un documento.
  static final Map<String, Future<bool>> _enCurso = {};
  static bool _repetir = false;
  static bool _trabajando = false;

  static Directory? _carpetaCache;

  static Future<Directory> _carpeta() async {
    final guardada = _carpetaCache;
    if (guardada != null) {
      // Por si alguien la borró (p. ej. «borrar datos»): se recrea sin recalcular la ruta.
      if (!await guardada.exists()) await guardada.create(recursive: true);
      return guardada;
    }
    final base = await getApplicationDocumentsDirectory();
    final dir = Directory('${base.path}/documentos_maquinas');
    if (!await dir.exists()) await dir.create(recursive: true);
    return _carpetaCache = dir;
  }

  /// Ruta local del documento si ya está bajado (y su nombre es válido).
  static Future<String?> rutaLocal(Map<String, dynamic> doc) async {
    final f = doc['fichero']?.toString();
    if (!nombreDocumentoValido(f)) return null;
    final fichero = File('${(await _carpeta()).path}/$f');
    return await fichero.exists() ? fichero.path : null;
  }

  /// Todos los documentos de la caché (solo con nombre de fichero válido).
  static Future<List<Map<String, dynamic>>> todos() async {
    final prefs = await SharedPreferences.getInstance();
    try {
      return (json.decode(prefs.getString(_clave) ?? '[]') as List)
          .map((e) => Map<String, dynamic>.from(e))
          .where((d) => nombreDocumentoValido(d['fichero']?.toString()))
          .toList();
    } catch (_) {
      return [];
    }
  }

  static Future<List<Map<String, dynamic>>> deMaquina(int maquinaId) async {
    final lista = (await todos()).where((d) => d['maquina_id'] == maquinaId).toList();
    lista.sort((a, b) => '${a['titulo']}'.toLowerCase().compareTo('${b['titulo']}'.toLowerCase()));
    return lista;
  }

  /// Cuándo se bajó bien la lista por última vez (solo en memoria).
  static DateTime? _ultimaListaBajada;

  /// Baja la lista (rápido) y lanza en segundo plano la descarga de ficheros,
  /// sin retener la sincronización general aunque pesen varios MB. Sin [forzar],
  /// no repite la petición antes de [kRefrescoMinimoDocumentos].
  static Future<void> sincronizar(String ip, {bool forzar = false}) {
    // Si ya hay una petición de la lista en curso, se espera a esa en vez de lanzar otra
    final enVuelo = _listaEnVuelo;
    if (enVuelo != null) return enVuelo;
    if (!debeRefrescarListaDocumentos(_ultimaListaBajada, DateTime.now(), forzar: forzar)) return Future.value();
    final f = _bajarLista(ip);
    _listaEnVuelo = f;
    return f.whenComplete(() { if (identical(_listaEnVuelo, f)) _listaEnVuelo = null; });
  }

  static Future<void>? _listaEnVuelo;

  static Future<void> _bajarLista(String ip) async {
    try {
      final res = await httpGetAuth(Uri.parse("$esquemaPC://$ip/api/documentos")).timeout(const Duration(seconds: 8));
      List<Map<String, dynamic>> docs;
      if (res.statusCode == 404) {
        docs = []; // servidor antiguo: sin documentos
      } else if (res.statusCode == 200) {
        final l = listaDocumentosDeRespuesta(json.decode(utf8.decode(res.bodyBytes)));
        if (l == null) return; // respuesta rara: no se toca nada
        docs = l;
      } else {
        return;
      }
      final prefs = await SharedPreferences.getInstance();
      final nueva = json.encode(docs);
      final cambio = listaDocumentosCambio(prefs.getString(_clave), nueva);
      await prefs.setString(_clave, nueva);
      _ultimaListaBajada = DateTime.now();
      // Las pantallas se repintan aunque no haya ficheros que bajar ni borrar
      if (cambio) datosSincronizadosNotifier.value++;
      unawaited(_trabajar(ip, docs));
    } catch (_) {}
  }

  static Future<String> _sha256Fichero(File f) async =>
      (await sha256.bind(f.openRead()).first).toString();

  /// Sha256 de los ficheros locales, reutilizando la huella (tamaño + fecha +
  /// sha) guardada y recalculando solo los que han cambiado.
  static Future<Map<String, String>> _shaLocales(Directory dir) async {
    final prefs = await SharedPreferences.getInstance();
    var guardadas = <String, HuellaLocal>{};
    try {
      (json.decode(prefs.getString(_claveHuellas) ?? '{}') as Map).forEach((k, v) {
        final h = HuellaLocal.desdeJson(v);
        if (h != null) guardadas[k.toString()] = h;
      });
    } catch (_) {}
    final nuevas = <String, HuellaLocal>{};
    final r = <String, String>{};
    await for (final e in dir.list()) {
      if (e is! File) continue;
      final nombre = e.uri.pathSegments.last;
      if (nombre.endsWith('.part')) continue; // temporales: se tratan aparte
      final st = await e.stat();
      final mtime = st.modified.millisecondsSinceEpoch;
      final previa = guardadas[nombre];
      final h = hayQueRecalcularSha(previa, st.size, mtime)
          ? HuellaLocal(st.size, mtime, nombreDocumentoValido(nombre) ? await _sha256Fichero(e) : '')
          : previa!;
      nuevas[nombre] = h;
      r[nombre] = h.sha;
    }
    await prefs.setString(_claveHuellas, json.encode({for (final e in nuevas.entries) e.key: e.value.toJson()}));
    return r;
  }

  static Future<void> _trabajar(String ip, List<Map<String, dynamic>> docs) async {
    if (_trabajando) {
      _repetir = true; // no se descarta: se repite al acabar con la lista nueva
      _ultimaLista = docs;
      return;
    }
    _trabajando = true;
    try {
      var actual = docs;
      do {
        _repetir = false;
        await _pasada(ip, actual);
        actual = _ultimaLista ?? actual;
      } while (_repetir);
    } catch (_) {
    } finally {
      _trabajando = false;
      _ultimaLista = null;
    }
  }

  static List<Map<String, dynamic>>? _ultimaLista;

  static Future<void> _pasada(String ip, List<Map<String, dynamic>> docs) async {
    final dir = await _carpeta();
    final plan = planificarSincronizacionDocumentos(docs, await _shaLocales(dir));
    for (final f in plan.borrar) {
      try { await File('${dir.path}/$f').delete(); } catch (_) {}
    }
    // Temporales viejos que no están en curso
    await for (final e in dir.list()) {
      if (e is! File) continue;
      final nombre = e.uri.pathSegments.last;
      if (!nombre.endsWith('.part')) continue;
      final partes = nombre.split('.');
      final base = '${partes[0]}.${partes[1]}';
      if (!_enCurso.containsKey(base)) { try { await e.delete(); } catch (_) {} }
    }
    var cambios = plan.borrar.isNotEmpty;
    for (final d in plan.descargar) {
      if (await descargar(ip, d)) cambios = true;
    }
    if (cambios) datosSincronizadosNotifier.value++;
  }

  /// Baja un documento (o espera a la descarga que ya esté en curso del mismo
  /// fichero). Devuelve true si queda guardado y con el sha256 correcto.
  static Future<bool> descargar(String ip, Map<String, dynamic> doc) {
    final f = doc['fichero']?.toString();
    if (!nombreDocumentoValido(f) || !sha256Valido(doc['sha256']?.toString())) return Future.value(false);
    final previa = _enCurso[f!];
    if (previa != null) return previa;
    final fut = _descargarUnico(ip, f, doc['sha256'].toString().toLowerCase());
    _enCurso[f] = fut;
    return fut.whenComplete(() => _enCurso.remove(f));
  }

  static Future<bool> _descargarUnico(String ip, String f, String shaEsperado) async {
    File? tmp;
    final cliente = http.Client();
    try {
      final dir = await _carpeta();
      final peticion = http.Request('GET', Uri.parse("$esquemaPC://$ip/api/documento/$f"))
        ..headers.addAll(AuthService.cabeceras());
      final res = await cliente.send(peticion).timeout(const Duration(seconds: 30));
      await comprobar401(res.statusCode);
      if (res.statusCode != 200) { await res.stream.drain(); return false; }
      tmp = File('${dir.path}/$f.${Random().nextInt(1 << 32).toRadixString(16)}.part');
      final salida = tmp.openWrite();
      final acumulador = _AcumuladorSha();
      final entrada = sha256.startChunkedConversion(acumulador);
      try {
        // Si la red se queda colgada a mitad de fichero, se corta en vez de esperar para siempre
        await for (final bloque in res.stream.timeout(const Duration(seconds: 60))) {
          entrada.add(bloque);
          salida.add(bloque);
        }
      } finally {
        entrada.close();
        await salida.close();
      }
      if (acumulador.resultado.toString() != shaEsperado) {
        await tmp.delete();
        return false;
      }
      await tmp.rename('${dir.path}/$f');
      return true;
    } catch (_) {
      try { if (tmp != null && await tmp.exists()) await tmp.delete(); } catch (_) {}
      return false;
    } finally {
      cliente.close();
    }
  }
}

class _AcumuladorSha implements Sink<Digest> {
  late Digest resultado;
  @override
  void add(Digest d) => resultado = d;
  @override
  void close() {}
}

/// Una máquina con documentos, para la pantalla «Documentación».
class GrupoDocumentos {
  final int maquinaId;
  final String nombre;
  final String ruta; // máquinas superiores, "A > B" (vacío si no tiene)
  final List<Map<String, dynamic>> documentos;
  const GrupoDocumentos(this.maquinaId, this.nombre, this.ruta, this.documentos);
  int get cantidad => documentos.length;
}

/// Ruta de superiores de una máquina ("Planta > Línea 1"), vacía si no tiene.
String rutaDeMaquina(Map<dynamic, Map<String, dynamic>> porId, int id) {
  final ruta = <String>[];
  var padre = porId[id]?['padre_id'];
  while (padre != null && porId[padre] != null && ruta.length < 20) {
    ruta.insert(0, porId[padre]!['nombre'].toString());
    padre = porId[padre]!['padre_id'];
  }
  return ruta.join(' > ');
}

/// Agrupa los documentos por máquina, ordenados por nombre. Los documentos de
/// una máquina que no está en [maquinas] (caché antigua, otra sede...) NO se
/// ocultan: salen con el nombre genérico de [nombreDesconocida], para que no
/// se pierda el acceso a ficheros que ya están en el móvil.
/// Si se da [enSede], las máquinas conocidas cuya `sede_id` no cumple se
/// descartan (sede elegida); las desconocidas se mantienen.
List<GrupoDocumentos> agruparDocumentosPorMaquina(
    List<Map<String, dynamic>> docs, List<Map<String, dynamic>> maquinas, String Function(int id) nombreDesconocida,
    {bool Function(dynamic sedeId)? enSede}) {
  final porId = {for (final m in maquinas) m['id']: m};
  final grupos = <int, List<Map<String, dynamic>>>{};
  for (final d in docs) {
    final id = d['maquina_id'];
    if (id is! int) continue;
    final conocida = porId[id];
    if (enSede != null && conocida != null && !enSede(conocida['sede_id'])) continue;
    grupos.putIfAbsent(id, () => []).add(d);
  }
  final r = grupos.entries.map((e) {
    final m = porId[e.key];
    e.value.sort((a, b) => '${a['titulo']}'.toLowerCase().compareTo('${b['titulo']}'.toLowerCase()));
    return GrupoDocumentos(e.key, m == null ? nombreDesconocida(e.key) : '${m['nombre']}',
        m == null ? '' : rutaDeMaquina(porId, e.key), e.value);
  }).toList();
  r.sort((a, b) => _plano(a.nombre).compareTo(_plano(b.nombre)));
  return r;
}

String _plano(String s) {
  const de = 'áàäâéèëêíìïîóòöôúùüûñçąćęłńśźż';
  const a = 'aaaaeeeeiiiioooouuuuncacelnszz';
  final b = StringBuffer();
  for (final c in s.toLowerCase().split('')) {
    final i = de.indexOf(c);
    b.write(i < 0 ? c : a[i]);
  }
  return b.toString();
}

/// Filtra por nombre de máquina (sin mayúsculas ni tildes); vacío = todas.
List<GrupoDocumentos> filtrarGruposDocumentos(List<GrupoDocumentos> grupos, String consulta) {
  final q = _plano(consulta.trim());
  if (q.isEmpty) return grupos;
  return grupos.where((g) => _plano(g.nombre).contains(q)).toList();
}

/// Un documento: icono según tipo, título y tamaño; marcado «pendiente de
/// descargar» si aún no está en el móvil. Al tocar lo abre con el visor del
/// sistema (bajándolo antes si hay conexión). Se refresca con la sincronización.
class FilaDocumento extends StatefulWidget {
  final Map<String, dynamic> doc;
  const FilaDocumento(this.doc, {super.key});
  @override
  State<FilaDocumento> createState() => _FilaDocumentoState();
}

class _FilaDocumentoState extends State<FilaDocumento> {
  bool _enLocal = false;
  bool _bajando = false;
  int _generacion = 0;

  @override
  void initState() {
    super.initState();
    datosSincronizadosNotifier.addListener(_comprobar);
    _comprobar();
  }

  @override
  void didUpdateWidget(FilaDocumento old) {
    super.didUpdateWidget(old);
    _comprobar();
  }

  @override
  void dispose() {
    datosSincronizadosNotifier.removeListener(_comprobar);
    super.dispose();
  }

  Future<void> _comprobar() async {
    final mia = ++_generacion;
    final local = await DocumentosCache.rutaLocal(widget.doc) != null;
    if (mia != _generacion) return; // respuesta vieja: ya hay una más reciente
    if (mounted && local != _enLocal) setState(() => _enLocal = local);
  }

  Future<void> _abrir() async {
    if (_bajando) return;
    final mensajero = ScaffoldMessenger.of(context);
    void aviso(String texto) => mensajero.showSnackBar(SnackBar(content: Text(texto)));
    var ruta = await DocumentosCache.rutaLocal(widget.doc);
    if (ruta == null) {
      final prefs = await SharedPreferences.getInstance();
      final ip = prefs.getString('pc_ip_url');
      if (ip == null) {
        aviso(t('msg_doc_sin_conexion'));
        return;
      }
      setState(() => _bajando = true);
      final ok = await DocumentosCache.descargar(ip, widget.doc);
      if (mounted) setState(() => _bajando = false);
      if (!ok) {
        aviso(t('msg_doc_sin_conexion'));
        return;
      }
      ruta = await DocumentosCache.rutaLocal(widget.doc);
      if (mounted && ruta != null) setState(() { _generacion++; _enLocal = true; });
    }
    if (ruta == null) return;
    final r = await OpenFilex.open(ruta);
    if (r.type != ResultType.done) aviso(t('msg_doc_sin_visor'));
  }

  @override
  Widget build(BuildContext context) {
    final d = widget.doc;
    final tamano = (d['tamano'] as num?)?.toInt() ?? 0;
    return ListTile(
      dense: true,
      leading: Icon(d['tipo'] == 'pdf' ? Icons.picture_as_pdf_outlined : Icons.image_outlined),
      title: Text('${d['titulo']}'),
      subtitle: Text(_enLocal ? tamanoLegible(tamano) : '${tamanoLegible(tamano)}  ·  ${t('lbl_doc_pendiente_descarga')}'),
      trailing: _bajando
          ? const SizedBox(width: 20, height: 20, child: CircularProgressIndicator(strokeWidth: 2))
          : Icon(_enLocal ? Icons.open_in_new : Icons.cloud_download_outlined, size: 20),
      onTap: _bajando ? null : _abrir,
    );
  }
}

/// Pantalla «Documentación»: las máquinas que tienen documentos, sin conexión.
class PantallaDocumentacion extends StatefulWidget {
  const PantallaDocumentacion({super.key});
  @override
  State<PantallaDocumentacion> createState() => _PantallaDocumentacionState();
}

class _PantallaDocumentacionState extends State<PantallaDocumentacion> {
  static const _minParaBuscar = 6;
  List<GrupoDocumentos> _grupos = [];
  bool _cargado = false;
  String _consulta = '';

  @override
  void initState() {
    super.initState();
    datosSincronizadosNotifier.addListener(_cargar);
    sedeElegidaNotifier.addListener(_cargar);
    _cargar();
  }

  @override
  void dispose() {
    datosSincronizadosNotifier.removeListener(_cargar);
    sedeElegidaNotifier.removeListener(_cargar);
    super.dispose();
  }

  Future<void> _cargar() async {
    final docs = await DocumentosCache.todos();
    final maquinas = await MaquinasCache.obtener();
    final grupos = agruparDocumentosPorMaquina(
        docs, maquinas, (id) => t('lbl_maquina_desconocida').replaceAll('{id}', '$id'),
        enSede: enSedeElegida);
    if (mounted) setState(() { _grupos = grupos; _cargado = true; });
  }

  @override
  Widget build(BuildContext context) {
    final visibles = filtrarGruposDocumentos(_grupos, _consulta);
    return Scaffold(
      appBar: AppBar(title: Text(t('lbl_documentacion_maquina'))),
      body: !_cargado
          ? const SizedBox.shrink()
          : _grupos.isEmpty
              ? Center(child: Padding(padding: const EdgeInsets.all(24),
                  child: Text(t('msg_sin_documentacion'), textAlign: TextAlign.center)))
              : Column(children: [
                  if (_grupos.length >= _minParaBuscar)
                    Padding(
                      padding: const EdgeInsets.fromLTRB(12, 8, 12, 4),
                      child: TextField(
                        decoration: InputDecoration(
                            prefixIcon: const Icon(Icons.search), hintText: t('lbl_buscar_maquina_doc'), border: const OutlineInputBorder()),
                        onChanged: (v) => setState(() => _consulta = v),
                      ),
                    ),
                  Expanded(child: ListView(children: [
                    for (final g in visibles)
                      ListTile(
                        leading: const Icon(Icons.precision_manufacturing_outlined),
                        title: Text(g.nombre),
                        subtitle: Text(g.ruta.isEmpty
                            ? t('lbl_n_documentos').replaceAll('{n}', '${g.cantidad}')
                            : '${g.ruta}\n${t('lbl_n_documentos').replaceAll('{n}', '${g.cantidad}')}'),
                        isThreeLine: g.ruta.isNotEmpty,
                        trailing: const Icon(Icons.chevron_right),
                        onTap: () => Navigator.push(context,
                            MaterialPageRoute(builder: (_) => PantallaDocumentosMaquina(maquinaId: g.maquinaId, nombre: g.nombre))),
                      ),
                  ])),
                ]),
    );
  }
}

/// Todos los documentos de una máquina, con el mismo comportamiento que la ficha.
class PantallaDocumentosMaquina extends StatefulWidget {
  final int maquinaId;
  final String nombre;
  const PantallaDocumentosMaquina({super.key, required this.maquinaId, required this.nombre});
  @override
  State<PantallaDocumentosMaquina> createState() => _PantallaDocumentosMaquinaState();
}

class _PantallaDocumentosMaquinaState extends State<PantallaDocumentosMaquina> {
  List<Map<String, dynamic>> _docs = [];

  @override
  void initState() {
    super.initState();
    datosSincronizadosNotifier.addListener(_cargar);
    _cargar();
  }

  @override
  void dispose() {
    datosSincronizadosNotifier.removeListener(_cargar);
    super.dispose();
  }

  Future<void> _cargar() async {
    final d = await DocumentosCache.deMaquina(widget.maquinaId);
    if (mounted) setState(() => _docs = d);
  }

  @override
  Widget build(BuildContext context) => Scaffold(
        appBar: AppBar(title: Text(widget.nombre)),
        body: ListView(children: [for (final d in _docs) FilaDocumento(d, key: ValueKey(d['fichero']))]),
      );
}
