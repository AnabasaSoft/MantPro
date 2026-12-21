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

/// Firma del cliente al terminar un trabajo (opción por sede, ver [firmaActiva]), 100 % sin conexión:
///
/// - La pantalla [PantallaFirma] recoge la firma (lienzo propio, sin paquetes), el nombre de quien
///   firma o, si nadie puede firmar, el motivo. Guarda el PNG en la carpeta de documentos de la app,
///   igual que las fotos locales.
/// - El resultado ([ResultadoFirma]) viaja en el elemento de la cola (`firmaPath`, `firma_nombre`,
///   `firma_motivo`) y [adjuntarFirma] lo añade al multipart (`firma`) al sincronizar.
library;

import 'dart:io';
import 'dart:typed_data';
import 'dart:ui' as ui;
import 'package:flutter/material.dart';
import 'package:http/http.dart' as http;
import 'package:path/path.dart' as path;
import 'package:path_provider/path_provider.dart';
import 'i18n/strings.dart';
import 'conexion_segura.dart' show esquemaPC;
import 'main.dart' show AuthService, httpGetAuth, httpPostAuth, comprobar401, enviarAuth;
import 'sedes.dart';

/// Lo que devuelve la pantalla de firma. [ruta] = PNG local (null si se terminó sin firma);
/// [nombre] va con la firma y [motivo] con «terminar sin firma». Todo vacío = no se pidió firma.
class ResultadoFirma {
  final String? ruta;
  final String nombre, motivo;
  const ResultadoFirma({this.ruta, this.nombre = '', this.motivo = ''});

  /// No hacía falta firma (la sede no la pide).
  static const ninguna = ResultadoFirma();

  /// Campos para el elemento de la cola (solo los que tienen valor).
  Map<String, String> camposCola() => {
        if (ruta != null) 'firmaPath': ruta!,
        if (nombre.isNotEmpty) 'firma_nombre': nombre,
        if (motivo.isNotEmpty) 'firma_motivo': motivo,
      };
}

/// Pide la firma solo si la sede [sedeId] la tiene activa (null = sede principal).
/// Devuelve [ResultadoFirma.ninguna] si no hace falta y null si el usuario cancela
/// (cancelar = el trabajo no se completa).
Future<ResultadoFirma?> pedirFirmaSiHace(BuildContext context, int? sedeId) async {
  if (!firmaActiva(sedeId)) return ResultadoFirma.ninguna;
  return Navigator.push<ResultadoFirma>(context, MaterialPageRoute(builder: (_) => const PantallaFirma()));
}

/// Añade al multipart la firma (fichero `firma`) y los campos `firma_nombre` / `firma_motivo`.
Future<void> adjuntarFirma(http.MultipartRequest r, dynamic ruta, dynamic nombre, dynamic motivo) async {
  if (ruta is String && ruta.isNotEmpty && File(ruta).existsSync()) {
    r.files.add(await http.MultipartFile.fromPath('firma', ruta));
  }
  if (nombre is String && nombre.isNotEmpty) r.fields['firma_nombre'] = nombre;
  if (motivo is String && motivo.isNotEmpty) r.fields['firma_motivo'] = motivo;
}

/// Borra el PNG local de una firma ya enviada (o descartada); no falla si no existe.
void borrarFirmaLocal(dynamic ruta) {
  if (ruta is! String || ruta.isEmpty) return;
  try {
    final f = File(ruta);
    if (f.existsSync()) f.deleteSync();
  } catch (_) {}
}

/// Envía «completar aviso». Sin firma es el POST de siempre; con firma pasa a multipart.
Future<http.Response> postCompletarAviso(Uri url, Map<String, String> item,
    {required Map<String, String?> body, Map<String, String>? headers}) async {
  final cuerpo = {for (final e in body.entries) if (e.value != null) e.key: e.value!};
  final ruta = item['firmaPath'];
  final nombre = item['firma_nombre'], motivo = item['firma_motivo'];
  if ((ruta == null || ruta.isEmpty) && (nombre == null || nombre.isEmpty) && (motivo == null || motivo.isEmpty)) {
    return httpPostAuth(url, body: cuerpo, headers: headers);
  }
  final r = http.MultipartRequest('POST', url);
  r.headers.addAll({...AuthService.cabeceras(), ...?headers});
  r.fields.addAll(cuerpo);
  await adjuntarFirma(r, ruta, nombre, motivo);
  final res = await http.Response.fromStream(await enviarAuth(r));
  await comprobar401(res.statusCode);
  return res;
}

class _TrazoFirma extends CustomPainter {
  final List<List<Offset>> trazos;
  _TrazoFirma(this.trazos);

  static void pintar(Canvas canvas, List<List<Offset>> trazos) {
    final pincel = Paint()
      ..color = Colors.black
      ..strokeWidth = 3
      ..strokeCap = StrokeCap.round
      ..strokeJoin = StrokeJoin.round
      ..style = PaintingStyle.stroke;
    for (final t in trazos) {
      if (t.length == 1) {
        canvas.drawCircle(t.first, 1.5, pincel..style = PaintingStyle.fill);
        pincel.style = PaintingStyle.stroke;
        continue;
      }
      final p = Path()..moveTo(t.first.dx, t.first.dy);
      for (final o in t.skip(1)) {
        p.lineTo(o.dx, o.dy);
      }
      canvas.drawPath(p, pincel);
    }
  }

  @override
  void paint(Canvas canvas, Size size) => pintar(canvas, trazos);

  @override
  bool shouldRepaint(covariant _TrazoFirma old) => true;
}

class PantallaFirma extends StatefulWidget {
  const PantallaFirma({super.key});
  @override
  State<PantallaFirma> createState() => _PantallaFirmaState();
}

class _PantallaFirmaState extends State<PantallaFirma> {
  final List<List<Offset>> _trazos = [];
  final _nombreCtrl = TextEditingController();
  String? _errorNombre;
  bool _guardando = false;

  @override
  void dispose() {
    _nombreCtrl.dispose();
    super.dispose();
  }

  /// Dibuja los trazos sobre fondo blanco y los guarda como PNG en la carpeta de documentos.
  /// La imagen se recorta alrededor de los trazos (con margen) y no al tamaño del recuadro: al abrir
  /// el teclado para escribir el nombre el recuadro encoge y la firma salía cortada por abajo.
  Future<String> _guardarPng() async {
    const escala = 2.0;
    const margen = 16.0;
    var limites = Rect.fromPoints(_trazos.first.first, _trazos.first.first);
    for (final t in _trazos) {
      for (final o in t) {
        limites = limites.expandToInclude(Rect.fromPoints(o, o));
      }
    }
    limites = limites.inflate(margen);
    final grabador = ui.PictureRecorder();
    final canvas = Canvas(grabador);
    canvas.scale(escala);
    canvas.translate(-limites.left, -limites.top);
    canvas.drawRect(limites, Paint()..color = Colors.white);
    _TrazoFirma.pintar(canvas, _trazos);
    final img = await grabador.endRecording().toImage((limites.width * escala).round(), (limites.height * escala).round());
    final datos = await img.toByteData(format: ui.ImageByteFormat.png);
    final bytes = Uint8List.view(datos!.buffer);
    final dir = await getApplicationDocumentsDirectory();
    final ruta = path.join(dir.path, 'firma_${DateTime.now().millisecondsSinceEpoch}.png');
    await File(ruta).writeAsBytes(bytes);
    return ruta;
  }

  Future<void> _firmar() async {
    if (_trazos.isEmpty) {
      ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(t('firma_err_vacia'))));
      return;
    }
    final nombre = _nombreCtrl.text.trim();
    if (nombre.isEmpty) {
      setState(() => _errorNombre = t('firma_err_nombre'));
      return;
    }
    setState(() => _guardando = true);
    try {
      final ruta = await _guardarPng();
      if (mounted) Navigator.pop(context, ResultadoFirma(ruta: ruta, nombre: nombre));
    } catch (_) {
      if (mounted) setState(() => _guardando = false);
    }
  }

  Future<void> _sinFirma() async {
    final ctrl = TextEditingController();
    String? error;
    final motivo = await showDialog<String>(
        context: context,
        builder: (ctx) => StatefulBuilder(
            builder: (ctx, setSt) => AlertDialog(
                  title: Text(t('firma_motivo_titulo')),
                  content: TextField(
                      controller: ctrl,
                      autofocus: true,
                      maxLines: 3,
                      decoration: InputDecoration(hintText: t('firma_motivo_hint'), errorText: error)),
                  actions: [
                    TextButton(onPressed: () => Navigator.pop(ctx), child: Text(t('btn_cancelar'))),
                    ElevatedButton(
                        onPressed: () {
                          if (ctrl.text.trim().isEmpty) {
                            setSt(() => error = t('firma_err_motivo'));
                            return;
                          }
                          Navigator.pop(ctx, ctrl.text.trim());
                        },
                        child: Text(t('firma_sin_firma'))),
                  ],
                )));
    ctrl.dispose();
    if (motivo != null && mounted) Navigator.pop(context, ResultadoFirma(motivo: motivo));
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: Text(t('firma_titulo'))),
      body: SafeArea(
        child: Padding(
          padding: const EdgeInsets.all(12),
          child: Column(children: [
            Align(alignment: Alignment.centerLeft, child: Text(t('firma_instruccion'), style: const TextStyle(color: Colors.grey))),
            const SizedBox(height: 6),
            Expanded(
              child: LayoutBuilder(builder: (context, c) {
                return Container(
                  decoration: BoxDecoration(color: Colors.white, border: Border.all(color: Colors.blueGrey, width: 2)),
                  child: ClipRect(
                    child: GestureDetector(
                      behavior: HitTestBehavior.opaque,
                      onPanStart: (d) => setState(() => _trazos.add([d.localPosition])),
                      onPanUpdate: (d) => setState(() => _trazos.last.add(d.localPosition)),
                      child: CustomPaint(painter: _TrazoFirma(_trazos), size: Size.infinite),
                    ),
                  ),
                );
              }),
            ),
            Align(
                alignment: Alignment.centerRight,
                child: TextButton.icon(
                    icon: const Icon(Icons.delete_outline),
                    label: Text(t('firma_borrar')),
                    onPressed: _trazos.isEmpty ? null : () => setState(() => _trazos.clear()))),
            TextField(
                controller: _nombreCtrl,
                textCapitalization: TextCapitalization.words,
                decoration: InputDecoration(labelText: t('firma_nombre'), errorText: _errorNombre, border: const OutlineInputBorder()),
                onChanged: (_) { if (_errorNombre != null) setState(() => _errorNombre = null); }),
            const SizedBox(height: 10),
            Row(children: [
              Expanded(child: OutlinedButton(onPressed: _guardando ? null : _sinFirma, child: Text(t('firma_sin_firma')))),
              const SizedBox(width: 10),
              Expanded(
                  child: ElevatedButton(
                      style: ElevatedButton.styleFrom(backgroundColor: Colors.green),
                      onPressed: _guardando ? null : _firmar,
                      child: Text(t('firma_aceptar'), style: const TextStyle(color: Colors.white)))),
            ]),
            TextButton(onPressed: _guardando ? null : () => Navigator.pop(context), child: Text(t('btn_cancelar'))),
          ]),
        ),
      ),
    );
  }
}

/// Botón «Ver firma» de un trabajo ya hecho (historial o pendiente de enviar): abre un diálogo con la imagen y «Firmado por X»,
/// o «Sin firma: motivo». [rutaLocal] = PNG aún sin sincronizar; [nombreServidor] = el que viene
/// del servidor (se baja por /api/foto/ y se guarda en el móvil, como las fotos).
class FirmaTrabajoVista extends StatefulWidget {
  final String? rutaLocal, nombreServidor, firmante, motivo, urlPC;
  const FirmaTrabajoVista({super.key, this.rutaLocal, this.nombreServidor, this.firmante, this.motivo, this.urlPC});

  /// ¿Hay algo que mostrar?
  static bool hay(String? rutaLocal, String? nombreServidor, String? firmante, String? motivo) =>
      (rutaLocal != null && rutaLocal.isNotEmpty) ||
      (nombreServidor != null && nombreServidor.isNotEmpty) ||
      (firmante != null && firmante.isNotEmpty) ||
      (motivo != null && motivo.isNotEmpty);

  @override
  State<FirmaTrabajoVista> createState() => _FirmaTrabajoVistaState();
}

class _FirmaTrabajoVistaState extends State<FirmaTrabajoVista> {
  Future<String?> _resolver() async {
    final l = widget.rutaLocal;
    if (l != null && l.isNotEmpty && File(l).existsSync()) return l;
    final sn = widget.nombreServidor;
    if (sn == null || sn.isEmpty) return null;
    final dir = await getApplicationDocumentsDirectory();
    final fp = path.join(dir.path, path.basename(sn));
    if (File(fp).existsSync()) return fp;
    if (widget.urlPC == null) return null;
    try {
      final r = await httpGetAuth(Uri.parse('$esquemaPC://${widget.urlPC}/api/foto/$sn')).timeout(const Duration(seconds: 8));
      if (r.statusCode == 200) {
        await File(fp).writeAsBytes(r.bodyBytes);
        return fp;
      }
    } catch (_) {}
    return null;
  }

  /// Diálogo con la firma grande sobre fondo blanco, «Firmado por X» o «Sin firma: motivo».
  Future<void> _ver() async {
    final nombre = widget.firmante ?? '', motivo = widget.motivo ?? '';
    final hayImagen = (widget.rutaLocal ?? '').isNotEmpty || (widget.nombreServidor ?? '').isNotEmpty;
    final imagen = hayImagen ? _resolver() : null;
    await showDialog<void>(
        context: context,
        builder: (ctx) => AlertDialog(
              title: Text(t('firma_titulo')),
              content: SingleChildScrollView(
                  child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.start, children: [
                if (hayImagen)
                  FutureBuilder<String?>(
                      future: imagen,
                      builder: (context, s) {
                        if (s.connectionState != ConnectionState.done) {
                          return const SizedBox(height: 120, child: Center(child: CircularProgressIndicator()));
                        }
                        if (s.data == null) {
                          return Padding(
                              padding: const EdgeInsets.only(bottom: 8),
                              child: Text(t('firma_sin_imagen'), style: const TextStyle(color: Colors.orange)));
                        }
                        return Container(
                            color: Colors.white,
                            width: double.infinity,
                            constraints: const BoxConstraints(maxHeight: 320),
                            margin: const EdgeInsets.only(bottom: 10),
                            child: Image.file(File(s.data!), fit: BoxFit.contain));
                      }),
                if (nombre.isNotEmpty) Text(t('firma_firmado_por').replaceAll('{nombre}', nombre)),
                if (motivo.isNotEmpty) Text(t('firma_sin_firma_motivo').replaceAll('{motivo}', motivo), style: const TextStyle(color: Colors.orange)),
              ])),
              actions: [TextButton(onPressed: () => Navigator.pop(ctx), child: Text(t('btn_cerrar_app')))],
            ));
  }

  @override
  Widget build(BuildContext context) {
    return Padding(
        padding: const EdgeInsets.only(bottom: 8),
        child: OutlinedButton(
            style: OutlinedButton.styleFrom(minimumSize: const Size.fromHeight(46)),
            onPressed: _ver,
            child: Text(t('firma_ver'))));
  }
}
