// -*- coding: utf-8 -*-
// SPDX-License-Identifier: AGPL-3.0-or-later
//
// MantPro Stock - Gestión de almacén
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

/// Pruebas de las rutas del móvil (PC y nube): elección, respaldo, vuelta al PC, regla del 401 y QR.
/// Este fichero es igual en las tres apps móviles (solo cambia el paquete importado).
library;

import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:mantpro_stock_app/conexion_segura.dart';
import 'dart:async';
import 'package:mantpro_stock_app/api.dart' show urlEsDelPc, ConexionPC;
import 'package:mantpro_stock_app/rutas_servidor.dart';

const pc = '192.168.1.20:5001';
const nube = 'mantpro-cloud.com/m/0123456789abcdef0123456789abcdef';
final qrNuevo = 'https://192.168.1.20:5001/?h=${'a' * 64}&p=5000&n=mantpro-cloud.com&e=0123456789abcdef0123456789abcdef';

void main() {
  late Map<String, bool> responde;
  late List<String> sondeos;
  late DateTime reloj;

  Future<String?> activa() async => (await SharedPreferences.getInstance()).getString('pc_ip_url');

  setUp(() async {
    SharedPreferences.setMockInitialValues({'pc_ip_url': pc, 'ruta_pc': pc, 'ruta_nube': nube});
    RutasServidor.reiniciarParaPruebas();
    responde = {pc: true, nube: true};
    sondeos = [];
    reloj = DateTime(2026, 11, 11, 10, 0, 0);
    RutasServidor.ahora = () => reloj;
    RutasServidor.sonda = (esquema, ruta, limite) async {
      sondeos.add(ruta);
      return responde[ruta] ?? false;
    };
  });

  group('elección de ruta', () {
    test('sin ruta de nube no se sondea nada ni se cambia nada (comportamiento de siempre)', () async {
      SharedPreferences.setMockInitialValues({'pc_ip_url': pc});
      await RutasServidor.resolver(forzar: true);
      await RutasServidor.alFallar();
      expect(sondeos, isEmpty);
      expect(await activa(), pc);
      expect(RutasServidor.enNube.value, false);
    });

    test('si el PC responde se usa el PC aunque la nube también', () async {
      await RutasServidor.resolver();
      expect(await activa(), pc);
      expect(RutasServidor.enNube.value, false);
      expect(sondeos, [pc]);                       // ni siquiera se molesta a la nube
    });

    test('si el PC no responde y la nube sí, se usa la nube y se recuerda el PC', () async {
      responde[pc] = false;
      await RutasServidor.resolver();
      expect(await activa(), nube);
      expect(RutasServidor.enNube.value, true);
      expect((await SharedPreferences.getInstance()).getString('ruta_pc'), pc);
    });

    test('si no responde ninguna no cambia nada y no insiste durante 20 s', () async {
      responde = {pc: false, nube: false};
      await RutasServidor.resolver();
      expect(await activa(), pc);
      final llamadas = sondeos.length;
      reloj = reloj.add(const Duration(seconds: 10));
      await RutasServidor.resolver();
      expect(sondeos.length, llamadas, reason: 'dentro de los 20 s no vuelve a sondear');
      reloj = reloj.add(const Duration(seconds: 11));
      await RutasServidor.resolver();
      expect(sondeos.length, greaterThan(llamadas), reason: 'pasados los 20 s sí');
    });

    test('con la nube activa, el PC se vuelve a probar cada minuto y se vuelve a él', () async {
      responde[pc] = false;
      await RutasServidor.resolver();
      expect(RutasServidor.enNube.value, true);
      responde[pc] = true;
      sondeos.clear();
      reloj = reloj.add(const Duration(seconds: 30));
      await RutasServidor.tictac();
      expect(sondeos, isEmpty, reason: 'antes del minuto no se sondea');
      expect(RutasServidor.enNube.value, true);
      reloj = reloj.add(const Duration(seconds: 31));
      await RutasServidor.tictac();
      expect(await activa(), pc);
      expect(RutasServidor.enNube.value, false);
    });

    test('con el PC activo, tictac no hace nada', () async {
      await RutasServidor.tictac();
      expect(sondeos, isEmpty);
    });

    test('al fallar la ruta activa: de la nube vuelve al PC si responde, o se queda en la nube', () async {
      responde[pc] = false;
      await RutasServidor.resolver();                 // nube activa
      reloj = reloj.add(const Duration(seconds: 30));
      responde[pc] = true;
      await RutasServidor.alFallar();
      expect(await activa(), pc, reason: 'el PC ha vuelto');
      responde = {pc: false, nube: true};
      reloj = reloj.add(const Duration(seconds: 30));
      await RutasServidor.alFallar();
      expect(await activa(), pc, reason: 'primer fallo estando en el PC: aún no se deja');
      reloj = reloj.add(const Duration(seconds: 6));
      await RutasServidor.alFallar();
      expect(await activa(), nube);
    });

    group('PC ocupado, no caído', () {
      test('con respuesta del PC hace menos de 20 s, alFallar no cambia de ruta por muchos fallos que haya', () async {
        responde[pc] = false;
        RutasServidor.marcarRespuestaPc();
        for (var i = 0; i < 3; i++) {
          reloj = reloj.add(const Duration(seconds: 6));   // 18 s en total, siempre dentro de los 20 s
          await RutasServidor.alFallar();
        }
        expect(await activa(), pc);
        expect(RutasServidor.enNube.value, false);
        expect(sondeos, isEmpty);
      });

      test('pcVivo caduca a los 20 s', () {
        RutasServidor.marcarRespuestaPc();
        reloj = reloj.add(const Duration(seconds: 19));
        expect(RutasServidor.pcVivo(), true);
        reloj = reloj.add(const Duration(seconds: 1));
        expect(RutasServidor.pcVivo(), false);
      });

      test('sin respuesta reciente, un fallo no cambia la ruta y dos sí', () async {
        responde = {pc: false, nube: true};
        await RutasServidor.alFallar();
        expect(await activa(), pc);
        expect(sondeos, isEmpty);
        reloj = reloj.add(const Duration(seconds: 5));
        await RutasServidor.alFallar();
        expect(await activa(), nube);
        expect(RutasServidor.enNube.value, true);
      });

      test('un éxito reinicia el contador de fallos', () async {
        responde = {pc: false, nube: true};
        await RutasServidor.alFallar();
        RutasServidor.marcarRespuestaPc();               // éxito
        reloj = reloj.add(const Duration(seconds: 40));  // el latido ya caducó
        await RutasServidor.alFallar();
        expect(await activa(), pc, reason: 'vuelve a contar desde uno');
        reloj = reloj.add(const Duration(seconds: 6));
        await RutasServidor.alFallar();
        expect(await activa(), nube);
      });

      test('una respuesta 5xx es latido pero no reinicia el contador', () async {
        responde = {pc: false, nube: true};
        await RutasServidor.alFallar();
        reloj = reloj.add(const Duration(seconds: 31));
        RutasServidor.marcarRespuestaPc(exito: false);
        reloj = reloj.add(const Duration(seconds: 31));
        await RutasServidor.alFallar();
        expect(await activa(), nube, reason: 'el segundo fallo cuenta con el primero');
      });

      test('la sonda al PC espera 5 s', () async {
        Duration? limite;
        RutasServidor.sonda = (e, r, l) async { if (r == pc) limite = l; return true; };
        await RutasServidor.resolver();
        expect(limite, const Duration(seconds: 5));
      });

      test('PC apagado: dos fallos seguidos y a la nube; después vuelve al PC cada 60 s', () async {
        responde = {pc: false, nube: true};
        await RutasServidor.alFallar();
        reloj = reloj.add(const Duration(seconds: 10));
        await RutasServidor.alFallar();
        expect(RutasServidor.enNube.value, true);
        responde[pc] = true;
        reloj = reloj.add(const Duration(seconds: 61));
        await RutasServidor.tictac();
        expect(RutasServidor.enNube.value, false);
      });

      test('con la nube activa un fallo resuelve a la primera', () async {
        responde[pc] = false;
        await RutasServidor.resolver();
        expect(RutasServidor.enNube.value, true);
        responde = {pc: false, nube: true};
        reloj = reloj.add(const Duration(seconds: 10));
        sondeos.clear();
        await RutasServidor.alFallar();
        expect(sondeos, isNotEmpty);
      });

      test('si resolver no actuó (espera tras fallar todo) los fallos siguen contando', () async {
        responde = {pc: false, nube: false};
        await RutasServidor.alFallar();                                   // t0: fallo 1
        reloj = reloj.add(const Duration(seconds: 5));
        await RutasServidor.alFallar();                                   // t5: fallo 2, resuelve y no hay ruta: espera hasta t25
        reloj = reloj.add(const Duration(seconds: 5));
        await RutasServidor.alFallar();                                   // t10
        reloj = reloj.add(const Duration(seconds: 5));
        await RutasServidor.alFallar();                                   // t15: resolver bloqueado por la espera
        reloj = reloj.add(const Duration(seconds: 11));
        sondeos.clear();
        await RutasServidor.alFallar();                                   // t26: la cuenta seguía, resuelve a la primera
        expect(sondeos, isNotEmpty);
      });

      test('el resolver con el PC respondiendo marca el latido', () async {
        await RutasServidor.resolver();
        expect(RutasServidor.pcVivo(), true);
      });
    });

    test('alFallar no se repite más de una vez cada 5 s', () async {
      responde = {pc: false, nube: false};
      await RutasServidor.alFallar();
      final llamadas = sondeos.length;
      reloj = reloj.add(const Duration(seconds: 2));
      await RutasServidor.alFallar();
      expect(sondeos.length, llamadas);
    });

    test('si otra parte de la app reescribe la ruta del PC (p. ej. al pasar a HTTPS) se respeta', () async {
      SharedPreferences.setMockInitialValues({'pc_ip_url': '192.168.1.20:5002', 'ruta_pc': pc, 'ruta_nube': nube});
      responde = {'192.168.1.20:5002': true, pc: false, nube: true};
      await RutasServidor.resolver();
      expect(await activa(), '192.168.1.20:5002');
    });
  });

  group('códigos que significan «esta ruta no puede ahora»', () {
    test('402, 502, 503 y 504 sí', () {
      for (final c in [402, 502, 503, 504]) {
        expect(RutasServidor.esFalloDeRuta(c), true, reason: '$c');
      }
    });
    test('403 (sin permiso: la cola se descartaría), 501 (fotos), 401, 400, 404, 500 y 200 no', () {
      for (final c in [403, 501, 401, 400, 404, 500, 200]) {
        expect(RutasServidor.esFalloDeRuta(c), false, reason: '$c');
      }
    });
  });

  group('un 401 de la nube justo después de entrar', () {
    test('en el PC nunca está en gracia', () async {
      await RutasServidor.marcarInicioSesion();
      expect(await RutasServidor.sesionEnGracia(), false);
    });

    test('en la nube, entrando con el PC hace 5 min: en gracia; hace 16 min: ya no', () async {
      await RutasServidor.marcarInicioSesion();       // entra con el PC
      responde[pc] = false;
      await RutasServidor.resolver();                 // pasa a la nube
      reloj = reloj.add(const Duration(minutes: 5));
      expect(await RutasServidor.sesionEnGracia(), true);
      reloj = reloj.add(const Duration(minutes: 11));
      expect(await RutasServidor.sesionEnGracia(), false, reason: 'pasado el cuarto de hora un 401 es real');
    });

    test('si se entró en la propia nube y se sigue en ella, un 401 es real desde el primer momento', () async {
      responde[pc] = false;
      await RutasServidor.resolver();
      await RutasServidor.marcarInicioSesion();       // entra con la nube
      expect(await RutasServidor.sesionEnGracia(), false);
    });

    test('entrando en la nube y volviendo al PC: el PC aún no conoce la sesión, así que no se cierra', () async {
      responde[pc] = false;
      await RutasServidor.resolver();                 // nube
      await RutasServidor.marcarInicioSesion();       // entra con la nube
      responde[pc] = true;
      reloj = reloj.add(const Duration(seconds: 61));
      await RutasServidor.tictac();                   // sin gracia volvería al PC
      expect(await activa(), nube, reason: 'durante el cuarto de hora no se vuelve al PC (no conoce el token)');
      reloj = reloj.add(const Duration(minutes: 16));
      await RutasServidor.tictac();
      expect(await activa(), pc, reason: 'pasado el cuarto de hora, el PC ya conoce la sesión');
    });

    test('un 401 del PC con la sesión empezada en la nube hace menos de 15 min está en gracia; después, no', () async {
      responde[pc] = false;
      await RutasServidor.resolver();
      await RutasServidor.marcarInicioSesion();       // entra con la nube
      final p = await SharedPreferences.getInstance();
      await p.setString('pc_ip_url', pc);              // la app está usando el PC
      RutasServidor.enNube.value = false;
      expect(await RutasServidor.sesionEnGracia(), true);
      reloj = reloj.add(const Duration(minutes: 16));
      expect(await RutasServidor.sesionEnGracia(), false);
    });
  });

  group('QR de vinculación', () {
    test('el QR nuevo guarda el PC y la nube, y empieza por el PC', () async {
      final ruta = await guardarVinculacion(qrNuevo);
      expect(ruta, pc);
      final p = await SharedPreferences.getInstance();
      expect(p.getString('ruta_nube'), nube);
      expect(p.getString('pc_ip_url'), pc);
      expect(p.getString('ruta_inicio_sesion'), null, reason: 'una vinculación nueva olvida dónde se entró antes');
      expect(RutasServidor.enNube.value, false);
      expect(await RutasServidor.hayNube(), true);
    });

    test('un QR sin ruta de nube (PC sin sesión o antiguo) olvida la nube anterior', () async {
      expect(await RutasServidor.hayNube(), true);
      final ruta = await guardarVinculacion('https://192.168.1.30:5001/?h=${'b' * 64}&p=5000');
      expect(ruta, '192.168.1.30:5001');
      expect(await RutasServidor.hayNube(), false);
    });

    test('el QR de MantPro Web (solo nube, sin huella) deja la nube como única ruta, por https', () async {
      final ruta = await guardarVinculacion('https://mantpro-cloud.com/?n=mantpro-cloud.com&e=0123456789abcdef0123456789abcdef');
      final p = await SharedPreferences.getInstance();
      expect(ruta, nube);
      expect(p.getString('pc_ip_url'), nube);
      expect(p.getString('ruta_pc'), null, reason: 'se olvida el PC anterior');
      expect(p.getString('pc_huella'), null);
      expect(esquemaPC, 'https');
      expect(RutasServidor.enNube.value, true);
      // Nunca se busca un PC: con la nube caída no se cambia de ruta ni se sondea otra cosa
      responde = {pc: true, nube: false};
      await RutasServidor.resolver(forzar: true);
      expect(sondeos, [nube]);
      expect(p.getString('pc_ip_url'), nube);
      // Al volver a arrancar, sigue siendo https (no hay huella de PC)
      await iniciarConexionSegura();
      expect(esquemaPC, 'https');
      await RutasServidor.cargar();
      expect(RutasServidor.enNube.value, true);
    });

    test('tras un QR de solo nube, el QR de un PC vuelve a la regla de siempre (PC primero)', () async {
      await guardarVinculacion('https://mantpro-cloud.com/?n=mantpro-cloud.com&e=0123456789abcdef0123456789abcdef');
      final ruta = await guardarVinculacion(qrNuevo);
      expect(ruta, pc);
      expect((await SharedPreferences.getInstance()).getBool(RutasServidor.claveSoloNube), null);
      sondeos.clear();
      await RutasServidor.resolver(forzar: true);
      expect(sondeos, [pc]);
      expect(RutasServidor.enNube.value, false);
    });

    test('un QR https sin huella y sin nube no es de solo nube', () async {
      final ruta = await guardarVinculacion('https://mantpro-cloud.com/?n=mantpro-cloud.com');
      expect(ruta == nube, false);
      expect((await SharedPreferences.getInstance()).getBool(RutasServidor.claveSoloNube), null);
    });

    test('rutaNubeDelQr solo admite un dominio y un uuid de 32 hexadecimales', () {
      Uri u(String q) => Uri.parse('https://x:1/?h=a&$q');
      expect(rutaNubeDelQr(u('n=mantpro-cloud.com&e=0123456789abcdef0123456789abcdef')), nube);
      expect(rutaNubeDelQr(u('n=mantpro-cloud.com')), null);
      expect(rutaNubeDelQr(u('e=0123456789abcdef0123456789abcdef')), null);
      expect(rutaNubeDelQr(u('n=evil.com/x&e=0123456789abcdef0123456789abcdef')), null, reason: 'un camino en el dominio no vale');
      expect(rutaNubeDelQr(u('n=a@evil.com&e=0123456789abcdef0123456789abcdef')), null);
      expect(rutaNubeDelQr(u('n=mantpro-cloud.com&e=0123456789ABCDEF0123456789abcdef')), null);
      expect(rutaNubeDelQr(u('n=mantpro-cloud.com&e=../../etc')), null);
    });
  });

  test('urlEsDelPc compara el host con el del PC vinculado (no con enNube)', () {
    fijarRutaPC('192.168.1.20:5001');
    expect(urlEsDelPc(Uri.parse('http://192.168.1.20:5001/api/x')), true);
    expect(urlEsDelPc(Uri.parse('https://mantpro-cloud.com/m/abc/api/x')), false);
    RutasServidor.marcarRespuestaPc(exito: true);
    fijarRutaPC(null);
    expect(urlEsDelPc(Uri.parse('http://192.168.1.20:5001/api/x')), false);
  });

  test('error de red con el PC vivo no marca fallo; con el PC mudo o en la nube sí', () {
    ConexionPC.estado.value = true;
    RutasServidor.marcarRespuestaPc();
    ConexionPC.alErrorDeRed(TimeoutException('lento'));
    expect(ConexionPC.estado.value, true, reason: 'PC ocupado, no caído');
    ConexionPC.alErrorDeRed(StateError('otro error'));
    expect(ConexionPC.estado.value, true);
    reloj = reloj.add(const Duration(seconds: 21));
    ConexionPC.alErrorDeRed(TimeoutException('lento'));
    expect(ConexionPC.estado.value, false);
  });
}
