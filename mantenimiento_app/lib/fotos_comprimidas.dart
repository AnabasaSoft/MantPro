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

/// Tamaño y compresión de las fotos antes de guardarlas y enviarlas al PC o a la nube.
library;

import 'package:flutter/foundation.dart';
import 'package:image/image.dart' as img;

/// Lado más largo de una foto, en píxeles (igual que en MantPro Operarios).
const double kFotoLadoMax = 1920;

/// Calidad JPEG al hacer o elegir una foto.
const int kFotoCalidad = 60;

/// Calidad JPEG de una foto en la que se ha dibujado (algo más alta para que los trazos se vean nítidos).
const int kFotoCalidadDibujada = 75;

/// El editor de dibujo devuelve un PNG a tamaño completo (pesa muchísimo más que la foto original).
/// Lo pasa a JPEG, reduciéndolo a [kFotoLadoMax] si hace falta, en segundo plano para no congelar la
/// pantalla. Si no se puede decodificar, devuelve los bytes tal cual.
Future<Uint8List> fotoDibujadaAJpeg(Uint8List bytes) => compute(_aJpeg, bytes);

Uint8List _aJpeg(Uint8List bytes) {
  final imagen = img.decodeImage(bytes);
  if (imagen == null) return bytes;
  var salida = imagen;
  final lado = kFotoLadoMax.toInt();
  if (imagen.width > lado || imagen.height > lado) {
    salida = imagen.width >= imagen.height
        ? img.copyResize(imagen, width: lado, interpolation: img.Interpolation.average)
        : img.copyResize(imagen, height: lado, interpolation: img.Interpolation.average);
  }
  return img.encodeJpg(salida, quality: kFotoCalidadDibujada);
}
