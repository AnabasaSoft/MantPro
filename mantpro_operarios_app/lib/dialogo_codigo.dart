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

// Diálogo para elegir el código de cierre de la tablet (al vincular, al cerrar por primera vez y desde el
// panel de administración).
import 'package:flutter/material.dart';
import 'codigo_cierre.dart';
import 'contrasenas.dart';
import 'i18n/strings.dart';
import 'tema.dart';

/// Pide el código dos veces y lo guarda. Con [obligatorio] no se puede cerrar sin guardarlo (salvo que el
/// almacenamiento falle). Con [pideActual] hay que acertar antes el código que ya tiene. true si queda guardado.
Future<bool> pedirCodigoCierre(BuildContext context, {required bool obligatorio, bool pideActual = false}) async {
  final guardado = await showDialog<bool>(
    context: context,
    barrierDismissible: false,
    barrierColor: colorFondoDialogo,
    builder: (_) => DialogoCodigoNuevo(obligatorio: obligatorio, pideActual: pideActual),
  );
  return guardado == true;
}

class DialogoCodigoNuevo extends StatefulWidget {
  final bool obligatorio;
  final bool pideActual;
  const DialogoCodigoNuevo({super.key, required this.obligatorio, this.pideActual = false});

  @override
  State<DialogoCodigoNuevo> createState() => _DialogoCodigoNuevoState();
}

class _DialogoCodigoNuevoState extends State<DialogoCodigoNuevo> {
  final _actual = TextEditingController();
  final _codigo = TextEditingController();
  final _repetido = TextEditingController();
  bool _guardando = false;
  bool _fallo = false;
  String? _error;

  @override
  void dispose() {
    _actual.dispose();
    _codigo.dispose();
    _repetido.dispose();
    super.dispose();
  }

  Future<void> _guardar() async {
    if (_guardando) return;
    final codigo = _codigo.text;
    if (!codigoCierreValido(codigo)) {
      setState(() => _error = t('codigo_no_valido'));
      return;
    }
    if (_repetido.text != codigo) {
      setState(() => _error = t('codigo_no_coincide'));
      return;
    }
    setState(() {
      _guardando = true;
      _error = null;
    });
    if (widget.pideActual) {
      final r = await CodigoCierre.comprobar(_actual.text);
      if (!mounted) return;
      if (r.resultado != ComprobacionClave.correcta) {
        setState(() {
          _guardando = false;
          _error = r.resultado == ComprobacionClave.bloqueada
              ? t('quiosco_demasiados_intentos').replaceAll('{segundos}', '${r.segundos}')
              : t('codigo_incorrecto');
          _actual.clear();
        });
        return;
      }
    }
    try {
      await CodigoCierre.guardar(codigo);
      if (mounted) Navigator.pop(context, true);
    } catch (_) {
      if (!mounted) return;
      setState(() {
        _guardando = false;
        _fallo = true;
        _error = t('codigo_no_guardado');
      });
    }
  }

  Widget _campo(TextEditingController control, String etiqueta, {bool primero = false, bool ultimo = false}) => TextField(
        controller: control,
        autofocus: primero,
        obscureText: true,
        enabled: !_guardando,
        enableSuggestions: false,
        autocorrect: false,
        keyboardType: TextInputType.number,
        textInputAction: ultimo ? TextInputAction.done : TextInputAction.next,
        onSubmitted: ultimo ? (_) => _guardar() : null,
        decoration: InputDecoration(labelText: etiqueta, border: const OutlineInputBorder()),
      );

  @override
  Widget build(BuildContext context) {
    final k = TokensTema.de(context);
    return PopScope(
      canPop: !widget.obligatorio,
      child: AlertDialog(
        scrollable: true,
        title: Text(t('codigo_titulo')),
        content: SizedBox(
          width: 26 * rem,
          child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            Text(t('codigo_explicacion'), style: TextStyle(fontSize: tamBase, color: k.texto)),
            const SizedBox(height: 6),
            Text(t('codigo_reglas'), style: TextStyle(color: k.textoSuave)),
            const SizedBox(height: 12),
            if (widget.pideActual) ...[
              _campo(_actual, t('codigo_actual'), primero: true),
              const SizedBox(height: 10),
            ],
            _campo(_codigo, t('codigo_campo'), primero: !widget.pideActual),
            const SizedBox(height: 10),
            _campo(_repetido, t('codigo_repetir'), ultimo: true),
            if (_guardando)
              const Padding(padding: EdgeInsets.only(top: 10), child: LinearProgressIndicator()),
            if (_error != null)
              Padding(padding: const EdgeInsets.only(top: 10), child: Text(_error!, style: TextStyle(color: k.error))),
          ]),
        ),
        actions: [
          ElevatedButton(onPressed: _guardando ? null : _guardar, child: Text(t('codigo_guardar'))),
          if (!widget.obligatorio || _fallo)
            TextButton(
                onPressed: _guardando ? null : () => Navigator.pop(context, false), child: Text(t('btn_cancelar'))),
        ],
      ),
    );
  }
}
