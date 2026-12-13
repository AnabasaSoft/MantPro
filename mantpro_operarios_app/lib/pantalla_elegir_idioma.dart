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

import 'package:flutter/material.dart';
import 'i18n/strings.dart';

/// Primera pantalla de la app cuando aún no hay idioma guardado: el usuario
/// elige idioma (vista previa al momento) y «Continuar» lo guarda. Todo local.
class PantallaElegirIdioma extends StatefulWidget {
  const PantallaElegirIdioma({super.key});

  @override
  State<PantallaElegirIdioma> createState() => _PantallaElegirIdiomaState();
}

class _PantallaElegirIdiomaState extends State<PantallaElegirIdioma> {
  bool _guardando = false;

  Future<void> _continuar() async {
    if (_guardando) return;
    setState(() => _guardando = true);
    await cambiarIdioma(idiomaNotifier.value);
  }

  @override
  Widget build(BuildContext context) {
    final esquema = Theme.of(context).colorScheme;
    return PopScope(
      canPop: false,
      child: Scaffold(
        body: SafeArea(
          child: ValueListenableBuilder<String>(
            valueListenable: idiomaNotifier,
            builder: (context, actual, _) => Column(
              children: [
                Padding(
                  padding: const EdgeInsets.fromLTRB(24, 32, 24, 8),
                  child: Column(
                    children: [
                      Icon(Icons.language, size: 56, color: esquema.primary),
                      const SizedBox(height: 12),
                      Text(t('elegir_idioma_titulo'),
                          textAlign: TextAlign.center,
                          style: Theme.of(context).textTheme.headlineSmall?.copyWith(fontWeight: FontWeight.bold)),
                      const SizedBox(height: 8),
                      Text(t('elegir_idioma_texto'), textAlign: TextAlign.center),
                    ],
                  ),
                ),
                Expanded(
                  child: ListView(
                    padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 8),
                    children: [
                      for (final idioma in idiomasDisponibles)
                        Card(
                          child: ListTile(
                            key: ValueKey('idioma_${idioma['codigo']}'),
                            title: Text(idioma['nombre']!),
                            trailing: idioma['codigo'] == actual
                                ? Icon(Icons.check_circle, color: esquema.primary)
                                : const Icon(Icons.circle_outlined),
                            selected: idioma['codigo'] == actual,
                            onTap: () => idiomaNotifier.value = idioma['codigo']!,
                          ),
                        ),
                    ],
                  ),
                ),
                Padding(
                  padding: const EdgeInsets.fromLTRB(24, 8, 24, 24),
                  child: SizedBox(
                    width: double.infinity,
                    height: 48,
                    child: ElevatedButton(
                      key: const ValueKey('boton_continuar_idioma'),
                      onPressed: _guardando ? null : _continuar,
                      child: Text(t('elegir_idioma_continuar')),
                    ),
                  ),
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}
