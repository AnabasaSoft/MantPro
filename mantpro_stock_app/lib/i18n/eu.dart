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

// Traducciones al euskera de la app móvil MantPro Stock (mantpro_stock_app).
const Map<String, String> traduccionesEu = {
    "app_titulo": "MantPro Stock",
    "dlg_idioma_titulo": "Hizkuntza",
    "title_qr": "Eskaneatu QRa",
    "btn_si": "BAI",
    "btn_no": "EZ",
    "btn_cancelar": "Utzi",
    "btn_guardar": "Gorde",
    "btn_editar": "Editatu",
    "btn_anadir": "Gehitu",

    "login_subtitulo": "Hasi saioa biltegia kudeatzeko",
    "login_usuario": "Erabiltzailea",
    "login_password": "Pasahitza",
    "login_entrar": "SARTU",
    "login_vacio": "Sartu erabiltzailea eta pasahitza.",
    "login_error": "Erabiltzailea edo pasahitza okerra.",
    "login_movil_adjudicado": "Mugikor hau {nombre}(r)i esleituta dago.",
    "login_movil_no_dado_de_alta": "Mugikor hau ez dago MantPron alta emanda. Eskatu arduradunari alta-QR bat Gailuen saioak atalean eta eskaneatu ezazu.",
    "cert_cambiado_titulo": "PC-a aldatu da",
    "cert_cambiado_texto": "PC-a ez da jada mugikor hau lotu zen berbera. MantPro berrinstalatu baduzu edo PC-a aldatu baduzu, eskaneatu berriro lotura-QRa. Bestela, abisatu arduradunari: beste ekipo bat PC-aren itxura egiten ari liteke.",
    "cert_cambiado_escanear": "Eskaneatu QRa",
    "cert_cambiado_cerrar": "Itxi",
    "login_movil_de": "Mugikorra esleituta: {nombre}",
    "login_sin_conexion": "Ezin izan da PCarekin konektatu. Egiaztatu WiFia eta MantPro irekita dagoela.",
    "login_sin_conexion_nube": "Ezin izan da PCarekin ez MantPro Cloudekin konektatu. Egiaztatu WiFia edo interneteko konexioa.",
    "login_nube_no_disponible": "MantPro Cloud ez dago eskuragarri orain. Konektatu PCaren WiFira.",
    "login_limite_moviles": "MantPro Cloud planaren gehienezko mugikor kopurura iritsi da.",
    "login_sin_pc": "Lehenik lotu mugikorra PCarekin QR kodea eskaneatuz.",
    "login_pc_no_vinculado": "PCrik lotu gabe",
    "btn_vincular_pc": "Estekatu PCa",
    "btn_vincular_otro_pc": "Lotu beste PC bat",
    "btn_cerrar_sesion": "Amaitu saioa",
    "msg_cerrar_sesion": "Ziur saioa amaitu nahi duzula?",

    "tab_almacen": "Biltegia",

    "lbl_almacen": "Biltegia",

    "sin_almacen": "biltegirik gabe",

    "alm_comunes": "Komunak",
    "tab_buscar": "Bilatu",
    "tab_bajo_minimo": "Gutxienekotik behera",

    "ph_buscar_material": "Bilatu izenez, kodez, deskribapenez...",
    "msg_sin_resultados": "Emaitzarik ez",
    "msg_escribe_para_buscar": "Idatzi zerbait bilatzeko",
    "msg_sin_bajo_minimo": "Ez dago gutxienekotik beherako artikulurik 🎉",
    "msg_sin_estanterias": "Biltegian ez dago apalategirik konfiguratuta",
    "msg_sin_articulos_seccion": "Artikulurik ez",
    "lbl_zona": "Eremua",
    "txt_todas_zonas": "Eremu guztiak",
    "lbl_suelo": "Lurra",
    "lbl_balda": "Apala",

    "titulo_articulo": "Artikulua",
    "titulo_nuevo_articulo": "Artikulu berria",
    "titulo_editar_articulo": "Editatu artikulua",
    "lbl_nombre": "Izena",
    "lbl_codigo": "Kodea",
    "lbl_descripcion": "Deskribapena",
    "lbl_unidad": "Unitatea",
    "lbl_cantidad_actual": "Uneko kopurua",
    "lbl_cantidad_minima": "Gutxieneko kopurua",
    "lbl_cantidad_inicial": "Hasierako kopurua",
    "lbl_ubicacion": "Kokapena",
    "lbl_sin_ubicacion": "Kokapenik gabe",
    "lbl_estanteria": "Apalategia",
    "lbl_seccion": "Atala",
    "lbl_foto": "Argazkia",
    "lbl_sin_foto": "Argazkirik gabe",
    "btn_camara": "Kamera",
    "btn_galeria": "Galeria",
    "btn_quitar_foto": "Kendu argazkia",
    "msg_nombre_obligatorio": "Izena beharrezkoa da.",
    "msg_selecciona_seccion": "Hautatu biltegiko atal bat.",
    "msg_articulo_guardado": "✅ Artikulua gordeta",
    "msg_error_guardar": "❌ Ezin izan da artikulua gorde",

    "lbl_movimientos": "Azken mugimenduak",
    "msg_sin_movimientos": "Ez dago mugimendurik erregistratuta",
    "btn_entrada": "Sarrera",
    "btn_salida": "Irteera",
    "dlg_registrar_movimiento": "Erregistratu mugimendua",
    "lbl_cantidad": "Kopurua",
    "lbl_motivo": "Arrazoia (aukerakoa)",
    "msg_cantidad_invalida": "Sartu 0 baino handiagoa den kopurua.",
    "msg_stock_insuficiente": "Ez dago stock nahikorik irteera honetarako.",
    "msg_movimiento_registrado": "✅ Mugimendua erregistratuta",
    "movimiento_entrada": "Sarrera",
    "movimiento_salida": "Irteera",

    "msg_sin_conexion_pc": "❌ Ez dago konexiorik PCarekin",
    "msg_actualizando": "Eguneratzen...",

    "canal_notif_stock": "Stock egiaztapena",
    "canal_notif_stock_desc": "Eguneroko oroigarria 8:00etan",
    "notif_stock_titulo": "📦 Stock egiaztapena",
    "notif_stock_cuerpo": "Egiaztatu biltegiko 5 materialen stocka.",
    "notif_stock_cuerpo_n": "Egiaztatu biltegiko {n} materialen stocka.",
    "canal_notif_stock_desc_ciclo": "Biltegiaren berrikuspenaren oroigarria 8:00etan",
    "msg_revision_desactivada": "Biltegiaren berrikuspena desaktibatuta dago egoitza honetan.",
    "titulo_comprobar_stock": "Stocka egiaztatu",
    "lbl_comprobar_stock_intro": "Egiaztatu material hauen kopuru erreala eta zuzendu behar bada.",
    "msg_sin_materiales": "Ez dago materialik biltegian.",
    "motivo_comprobacion_stock": "Stock egiaztapena",
    "motivo_usado_en_trabajo": "Lan honetan erabilia: {trabajo}",
    "motivo_alta_inicial": "Hasierako stocka",
    "motivo_ajuste_importacion": "Inportazioaren doikuntza",

    // --- Artículos, permisos y colas ---
    "lbl_articulo": "Artikulua",
    "msg_borrado_articulo": "Artikulua ezabatzea",
    "lbl_movimiento_stock": "Stock mugimendua",
    "titulo_sin_permiso": "Aldaketak ez dira aplikatu",
    "msg_sin_permiso_almacen": "Zure erabiltzaileak ez du jada biltegia kudeatzeko baimenik, beraz PCak zain zeuden aldaketa hauek baztertu ditu:",
    "titulo_avisos_cola": "Sinkronizazio abisua",
    "msg_revision_descartada": "{almacen} biltegiaren {fecha} datako berrikuspena baztertu da, biltegi hori PCan ezabatu zelako.",
    "msg_alta_almacen_cambiado": "{articulo} artikulua {destino} biltegian gorde da, {almacen} biltegia PCan ezabatu zelako.",
    "btn_aceptar": "Ados",
    "msg_articulo_no_encontrado": "Artikulua ez da aurkitu",
    "msg_articulo_pendiente": "💾 Mugikorrean gordeta. PCra bidaliko da konexioa dagoenean.",
    "msg_movimiento_pendiente": "💾 Mugikorrean gordeta. PCra bidaliko da konexioa dagoenean.",
    "dlg_confirmar_borrado_articulo": "Artikulua ezabatu",
    "msg_confirmar_borrar_articulo": "Artikulu hau ezabatu? Bere mugimenduen historia galduko da.",
    "btn_eliminar": "Ezabatu",
    "msg_articulo_eliminado": "✅ Artikulua ezabatuta",
    "msg_articulo_eliminado_pendiente": "💾 Mugikorrean ezabatuta. PCan berretsiko da konexioa dagoenean.",
    "lbl_pendiente_sincronizar": "PCra bidaltzeko zain",
    "lbl_conectado_pc": "🟢 PCra konektatuta",
    "lbl_conectado_nube": "🟢 Hodeira konektatuta",
    "lbl_desconectado_pc": "🔴 PCrekin konexiorik gabe",

    // --- Comprobador de actualizaciones ---
    "msg_nueva_version_titulo": "🚀 Bertsio berria eskuragarri",
    "msg_nueva_version_cuerpo": "{actual} bertsioa instalatuta duzu eta GitHub-en jada {nueva} dago.",
    "btn_luego": "Geroago",
    "btn_descargar": "Deskargatu",
    "msg_sin_actualizaciones_sin_conexion": "❌ Ezin izan da eguneraketarik egiaztatu (konexiorik gabe)",
    "msg_ya_ultima_version": "✅ Azken bertsioa duzu instalatuta: v{version}",
    "tooltip_buscar_actualizaciones": "Eguneraketak bilatu",
    "canal_conexion_pc": "PCarekiko konexioa",
    "canal_conexion_pc_desc": "Aplikazioa PCarekin sinkronizatzen mantentzen du bigarren planoan irekita dagoen bitartean",
    "btn_cerrar_app": "Itxi",
    "title_material_parecido": "Antzeko artikulua",
    "msg_material_parecido": "Badaude kode bera edo izen bera edo oso antzekoa duten artikuluak:\n\n{lista}\n\nHala ere gorde?",
    "lbl_usado_en_maquinas": "Hemen erabiltzen da",
    "lbl_lleva": "Darama",
    "btn_actualizar": "Eguneratu",
    "msg_descargando_actualizacion": "Eguneraketa deskargatzen…",
    "msg_permiso_instalar_actualizacion": "Baimendu aplikazioari aplikazioak instalatzen eta itzuli atzera: instalazioa bere kabuz hasiko da.",
    "msg_error_descarga_actualizacion": "Ezin izan da eguneraketa deskargatu. Egiaztatu interneteko konexioa.",
    "btn_abrir_github": "Ireki GitHub",
    "login_bloqueado": "Saiakera huts gehiegi. Itxaron {min} minutu eta saiatu berriro.",
    // --- Precio de los artículos ---
    "lbl_precio_unitario": "Unitateko prezioa",
    "ph_precio": "prezio gabe",
    "msg_actualizaciones_codigo_fuente": "Garapen-bertsioa (iturburu-kodetik konpilatua): ez da eguneratzerik bilatzen.",
    "lbl_revision_progreso": "{total} artikuluetatik {n} berrikusi dira",
    "msg_revision_completa": "✅ Berrikuspena osatu da: artikulu guztiak ({total}) egiaztatu dituzu.",
    "lbl_revision_stock": "Biltegiaren berrikuspena",
    "login_operario_sin_stock": "Zure erabiltzailea operadorea da: egiteko lanak MantPro aplikaziotik abisatu ditzake soilik.",
    "title_nube_anuncio": "MantPro Cloud-en iragarpena",
    "btn_nube_entendido": "Ulertuta",
    "msg_error_cargar_estructura": "Errorea biltegiaren egitura kargatzean",
    "msg_error_cargar_zonas": "Errorea biltegiaren eremuak kargatzean",
    "msg_error_cargar_materiales": "Errorea materialak kargatzean",
    "msg_error_cargar_bajo_minimo": "Errorea gutxienekotik beherako stocka kargatzean",
    "elegir_idioma_titulo": "Aukeratu zure hizkuntza",
    "elegir_idioma_texto": "Menutik nahi duzunean alda dezakezu.",
    "elegir_idioma_continuar": "Jarraitu",
};
