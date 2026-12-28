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

// MantPro Stock - Gestión de almacén

// Traduccions al català de l'app mòbil MantPro Stock (mantpro_stock_app).
const Map<String, String> traduccionesCa = {
    "app_titulo": "MantPro Stock",
    "dlg_idioma_titulo": "Idioma",
    "title_qr": "Escanejar QR",
    "btn_si": "SÍ",
    "btn_no": "NO",
    "datos_distintos_msg": "Les dades del servidor han canviat (s'ha importat una altra empresa o una còpia diferent). Tens {n} canvis sense enviar fets amb les dades anteriors.",
  "datos_retenidos_msg": "El PC no ha acceptat {n} canvis perquè el teu usuari no té permís de magatzem. No s'han esborrat: continuen en aquest mòbil i es tornarà a preguntar en tornar a entrar.",
    "datos_enviar_igualmente": "Envia igualment",
    "datos_descartar": "Descarta",
    "datos_descartar_confirmar": "Vols descartar els {n} canvis sense enviar? No es podran recuperar.",
    "btn_cancelar": "Cancel·lar",
    "btn_guardar": "Desar",
    "btn_editar": "Editar",
    "btn_anadir": "Afegir",

    "login_subtitulo": "Identifica't per gestionar el magatzem",
    "login_usuario": "Usuari",
    "login_password": "Contrasenya",
    "login_entrar": "ENTRAR",
    "login_vacio": "Introdueix usuari i contrasenya.",
    "login_error": "Usuari o contrasenya incorrectes.",
    "login_movil_adjudicado": "Aquest mòbil està adjudicat a {nombre}.",
    "login_movil_no_dado_de_alta": "Aquest mòbil no està donat d'alta a MantPro. Demana al responsable un QR d'alta a Sessions de dispositius i escaneja'l.",
    "cert_cambiado_titulo": "El PC ha canviat",
    "cert_cambiado_texto": "El PC ja no és el mateix amb què es va vincular aquest mòbil. Si has reinstal·lat MantPro o has canviat de PC, torna a escanejar el QR de vinculació. Si no, avisa el responsable: podria ser un altre equip fent-se passar pel PC.",
    "cert_cambiado_escanear": "Escaneja el QR",
    "cert_cambiado_cerrar": "Tanca",
    "login_movil_de": "Mòbil adjudicat a {nombre}",
    "login_sin_conexion": "No s'ha pogut connectar amb el PC. Comprova la WiFi i que MantPro estigui obert.",
    "login_sin_conexion_nube": "No s'ha pogut connectar amb el PC ni amb MantPro Cloud. Comprova la WiFi o la connexió a internet.",
    "login_nube_no_disponible": "MantPro Cloud no està disponible ara. Connecta't a la WiFi del PC.",
    "login_limite_moviles": "S'ha assolit el màxim de mòbils del pla de MantPro Cloud.",
    "login_sin_pc": "Primer vincula el mòbil amb el PC escanejant el QR.",
    "login_pc_no_vinculado": "Sense PC vinculat",
    "btn_vincular_pc": "Vincular PC",
    "btn_vincular_otro_pc": "Vincular un altre PC",
    "btn_cerrar_sesion": "Tancar sessió",
    "msg_cerrar_sesion": "Segur que vols tancar la sessió?",

    "tab_almacen": "Magatzem",

    "lbl_almacen": "Magatzem",

    "sin_almacen": "sense magatzem",

    "alm_comunes": "Comuns",
    "tab_buscar": "Cercar",
    "tab_bajo_minimo": "Per sota del mínim",

    "ph_buscar_material": "Cercar per nom, codi, descripció...",
    "msg_sin_resultados": "Sense resultats",
    "msg_escribe_para_buscar": "Escriu alguna cosa per cercar",
    "msg_sin_bajo_minimo": "No hi ha articles per sota del mínim 🎉",
    "msg_sin_estanterias": "No hi ha prestatgeries configurades al magatzem",
    "msg_sin_articulos_seccion": "Sense articles",
    "lbl_zona": "Zona",
    "txt_todas_zonas": "Totes les zones",
    "lbl_suelo": "Terra",
    "lbl_balda": "Prestatge",

    "titulo_articulo": "Article",
    "titulo_nuevo_articulo": "Nou article",
    "titulo_editar_articulo": "Editar article",
    "lbl_nombre": "Nom",
    "lbl_codigo": "Codi",
    "lbl_descripcion": "Descripció",
    "lbl_unidad": "Unitat",
    "lbl_cantidad_actual": "Quantitat actual",
    "lbl_cantidad_minima": "Quantitat mínima",
    "lbl_cantidad_inicial": "Quantitat inicial",
    "lbl_ubicacion": "Ubicació",
    "lbl_sin_ubicacion": "Sense ubicació",
    "lbl_estanteria": "Prestatgeria",
    "lbl_seccion": "Secció",
    "lbl_foto": "Foto",
    "lbl_sin_foto": "Sense foto",
    "btn_camara": "Càmera",
    "btn_galeria": "Galeria",
    "btn_quitar_foto": "Treure foto",
    "msg_nombre_obligatorio": "El nom és obligatori.",
    "msg_selecciona_seccion": "Selecciona una secció del magatzem.",
    "msg_articulo_guardado": "✅ Article desat",
    "msg_error_guardar": "❌ No s'ha pogut desar l'article",

    "lbl_movimientos": "Últims moviments",
    "msg_sin_movimientos": "Sense moviments registrats",
    "btn_entrada": "Entrada",
    "btn_salida": "Sortida",
    "dlg_registrar_movimiento": "Registrar moviment",
    "lbl_cantidad": "Quantitat",
    "lbl_motivo": "Motiu (opcional)",
    "msg_cantidad_invalida": "Introdueix una quantitat més gran que 0.",
    "msg_stock_insuficiente": "No hi ha estoc suficient per a aquesta sortida.",
    "msg_movimiento_registrado": "✅ Moviment registrat",
    "movimiento_entrada": "Entrada",
    "movimiento_salida": "Sortida",

    "msg_sin_conexion_pc": "❌ Sense connexió amb el PC",
    "msg_actualizando": "Actualitzant...",

    "canal_notif_stock": "Comprovació d'estoc",
    "canal_notif_stock_desc": "Recordatori diari a les 8:00 AM",
    "notif_stock_titulo": "📦 Comprovació d'estoc",
    "notif_stock_cuerpo": "Revisa l'estoc de 5 materials del magatzem.",
    "notif_stock_cuerpo_n": "Revisa l'estoc de {n} materials del magatzem.",
    "canal_notif_stock_desc_ciclo": "Recordatori de la revisió del magatzem a les 8:00",
    "msg_revision_desactivada": "La revisió del magatzem està desactivada en aquesta seu.",
    "titulo_comprobar_stock": "Comprovar estoc",
    "lbl_comprobar_stock_intro": "Comprova la quantitat real d'aquests materials i corregeix-la si cal.",
    "msg_sin_materiales": "No hi ha materials al magatzem.",
    "motivo_comprobacion_stock": "Comprovació d'estoc",
    "motivo_usado_en_trabajo": "Utilitzat en el treball: {trabajo}",
    "motivo_alta_inicial": "Alta inicial",
    "motivo_ajuste_importacion": "Ajust per importació",

    // --- Artículos, permisos y colas ---
    "lbl_articulo": "Article",
    "msg_borrado_articulo": "Esborrat d'article",
    "lbl_movimiento_stock": "Moviment d'estoc",
    "titulo_sin_permiso": "Canvis no aplicats",
    "msg_sin_permiso_almacen": "El teu usuari ja no té permís per gestionar el magatzem, per això el PC ha rebutjat aquests canvis pendents:",
    "titulo_avisos_cola": "Avís de sincronització",
    "msg_revision_descartada": "La revisió del magatzem {almacen} del {fecha} s'ha descartat perquè aquest magatzem es va esborrar al PC.",
    "msg_movimiento_sin_stock": "La sortida de {cantidad} de {articulo} no s'ha aplicat perquè al PC no hi havia prou estoc. Ara es mostra l'estoc del PC.",
    "msg_movimiento_rechazado": "El moviment de {cantidad} de {articulo} no s'ha aplicat perquè el PC l'ha rebutjat: {motivo}",
    "msg_alta_almacen_cambiado": "L'article {articulo} s'ha desat al magatzem {destino} perquè el magatzem {almacen} es va esborrar al PC.",
    "btn_aceptar": "D'acord",
    "msg_articulo_no_encontrado": "Article no trobat",
    "msg_articulo_pendiente": "💾 Desat al mòbil. S'enviarà al PC quan hi hagi connexió.",
    "msg_movimiento_pendiente": "💾 Desat al mòbil. S'enviarà al PC quan hi hagi connexió.",
    "dlg_confirmar_borrado_articulo": "Eliminar article",
    "msg_confirmar_borrar_articulo": "Eliminar aquest article? Es perdrà el seu historial de moviments.",
    "btn_eliminar": "Eliminar",
    "msg_articulo_eliminado": "✅ Article eliminat",
    "msg_articulo_eliminado_pendiente": "💾 Eliminat al mòbil. Es confirmarà al PC quan hi hagi connexió.",
    "lbl_pendiente_sincronizar": "Pendent d'enviar al PC",
    "lbl_conectado_pc": "🟢 Connectat al PC",
    "lbl_conectado_nube": "🟢 Connectat al núvol",
    "lbl_desconectado_pc": "🔴 Sense connexió amb el PC",

    // --- Comprobador de actualizaciones ---
    "msg_nueva_version_titulo": "🚀 Nova versió disponible",
    "msg_nueva_version_cuerpo": "Tens la versió {actual} instal·lada i a GitHub ja hi ha la {nueva}.",
    "btn_luego": "Després",
    "btn_descargar": "Descarregar",
    "msg_sin_actualizaciones_sin_conexion": "❌ No s'han pogut comprovar actualitzacions (sense connexió)",
    "msg_ya_ultima_version": "✅ Ja tens instal·lada l'última versió: v{version}",
    "tooltip_buscar_actualizaciones": "Cercar actualitzacions",
    "canal_conexion_pc": "Connexió amb el PC",
    "canal_conexion_pc_desc": "Manté l'app sincronitzant amb el PC mentre és oberta en segon pla",
    "btn_cerrar_app": "Tancar",
    "title_material_parecido": "Article semblant",
    "msg_material_parecido": "Ja hi ha articles amb el mateix codi o un nom igual o molt semblant:\n\n{lista}\n\nVols desar-lo igualment?",
    "lbl_usado_en_maquinas": "S'utilitza a",
    "lbl_lleva": "Porta",
    "btn_actualizar": "Actualitzar",
    "msg_descargando_actualizacion": "S'està baixant l'actualització…",
    "msg_permiso_instalar_actualizacion": "Permet que l'app instal·li aplicacions i torna enrere: la instal·lació començarà sola.",
    "msg_error_descarga_actualizacion": "No s'ha pogut baixar l'actualització. Comprova la connexió a internet.",
    "btn_abrir_github": "Obrir GitHub",
    "login_bloqueado": "Massa intents fallits. Espera {min} minuts i torna-ho a provar.",
    // --- Precio de los artículos ---
    "lbl_precio_unitario": "Preu unitari",
    "ph_precio": "sense preu",
    "msg_actualizaciones_codigo_fuente": "Versió de desenvolupament (compilada des del codi): no se cerquen actualitzacions.",
    "lbl_revision_progreso": "{n} de {total} revisats",
    "msg_revision_completa": "✅ Revisió completa: has comprovat els {total} articles.",
    "lbl_revision_stock": "Revisió del magatzem",
    "login_operario_sin_stock": "El teu usuari és d'operari: només pot avisar de treballs pendents des de l'app MantPro.",
    "title_nube_anuncio": "Anunci de MantPro Cloud",
    "btn_nube_entendido": "Entès",
    "msg_error_cargar_estructura": "Error en carregar l'estructura del magatzem",
    "msg_error_cargar_zonas": "Error en carregar les zones del magatzem",
    "msg_error_cargar_materiales": "Error en carregar els materials",
    "msg_error_cargar_bajo_minimo": "Error en carregar l'estoc per sota del mínim",
    "elegir_idioma_titulo": "Tria el teu idioma",
    "elegir_idioma_texto": "Podràs canviar-lo quan vulguis des del menú.",
    "elegir_idioma_continuar": "Continua",
};
