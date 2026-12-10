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

/// Aviso de «el PC ha cambiado» (certificado distinto del vinculado). Solo se muestra cuando el usuario
/// interactúa (entrar, sincronizar a mano o tocar el indicador de estado); la sincronización en segundo
/// plano nunca abre diálogos.
library;

import 'dart:async';
import 'package:flutter/material.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'conexion_segura.dart';
import 'i18n/strings.dart';
import 'pantalla_qr.dart';

bool _dialogoAbierto = false;

/// Abre el aviso con el botón «Escanear QR» ([escanear] abre el escáner de vinculación ya existente).
/// No hace nada si no hay certificado cambiado o si ya hay uno abierto.
Future<void> mostrarAvisoCertificado(BuildContext context, Future<void> Function() escanear) async {
  if (certificadoCambiado.value == null || _dialogoAbierto) return;
  _dialogoAbierto = true;
  try {
    final quiereEscanear = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        icon: const Icon(Icons.gpp_maybe_outlined, color: Colors.orange, size: 36),
        title: Text(t('cert_cambiado_titulo')),
        content: Text(t('cert_cambiado_texto')),
        actions: [
          TextButton(onPressed: () => Navigator.pop(ctx, false), child: Text(t('cert_cambiado_cerrar'))),
          FilledButton.icon(
            onPressed: () => Navigator.pop(ctx, true),
            icon: const Icon(Icons.qr_code_scanner),
            label: Text(t('cert_cambiado_escanear')),
          ),
        ],
      ),
    );
    if (quiereEscanear == true) await escanear();
  } finally {
    _dialogoAbierto = false;
  }
}

/// Tarjeta fija con el aviso y el botón «Escanear QR»; no ocupa nada mientras no haya certificado cambiado.
class AvisoCertificadoTarjeta extends StatelessWidget {
  final Future<void> Function() escanear;
  const AvisoCertificadoTarjeta({super.key, required this.escanear});

  @override
  Widget build(BuildContext context) {
    return ValueListenableBuilder<CertificadoCambiado?>(
      valueListenable: certificadoCambiado,
      builder: (context, cambio, _) {
        if (cambio == null) return const SizedBox.shrink();
        return Card(
          color: Colors.orange.shade100,
          child: Padding(
            padding: const EdgeInsets.all(12),
            child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              Row(children: [
                const Icon(Icons.gpp_maybe_outlined, color: Colors.deepOrange),
                const SizedBox(width: 8),
                Expanded(child: Text(t('cert_cambiado_titulo'),
                    style: const TextStyle(fontWeight: FontWeight.bold, color: Colors.black87))),
              ]),
              const SizedBox(height: 6),
              Text(t('cert_cambiado_texto'), style: const TextStyle(color: Colors.black87)),
              const SizedBox(height: 8),
              Align(
                alignment: Alignment.centerRight,
                child: FilledButton.icon(
                  onPressed: escanear,
                  icon: const Icon(Icons.qr_code_scanner),
                  label: Text(t('cert_cambiado_escanear')),
                ),
              ),
            ]),
          ),
        );
      },
    );
  }
}

/// Abre el escáner de vinculación desde el aviso «El PC ha cambiado»: guarda el PC del QR nuevo (que limpia el
/// aviso). Devuelve true si se vinculó.
Future<bool> reescanearVinculacion(BuildContext context) async {
  final leido = await Navigator.push<String>(context, MaterialPageRoute(builder: (_) => const PantallaQr()));
  final ruta = await guardarVinculacion(leido);
  if (ruta == null) return false;
  final prefs = await SharedPreferences.getInstance();
  await prefs.setString('pc_ip_url', ruta);
  return true;
}
