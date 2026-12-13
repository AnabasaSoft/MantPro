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

// Traducciones al inglés de la app móvil MantPro Stock (mantpro_stock_app).
const Map<String, String> traduccionesEn = {
    "app_titulo": "MantPro Stock",
    "dlg_idioma_titulo": "Language",
    "title_qr": "Scan QR",
    "btn_si": "YES",
    "btn_no": "NO",
    "btn_cancelar": "Cancel",
    "btn_guardar": "Save",
    "btn_editar": "Edit",
    "btn_anadir": "Add",

    "login_subtitulo": "Sign in to manage the warehouse",
    "login_usuario": "User",
    "login_password": "Password",
    "login_entrar": "SIGN IN",
    "login_vacio": "Enter your user and password.",
    "login_error": "Wrong user or password.",
    "login_movil_adjudicado": "This phone is assigned to {nombre}.",
    "login_movil_no_dado_de_alta": "This phone is not registered in MantPro. Ask the person in charge for a registration QR in Device sessions and scan it.",
    "cert_cambiado_titulo": "The PC has changed",
    "cert_cambiado_texto": "The PC is no longer the one this phone was linked with. If you have reinstalled MantPro or changed PC, scan the linking QR again. If not, tell the person in charge: it could be another computer posing as the PC.",
    "cert_cambiado_escanear": "Scan QR",
    "cert_cambiado_cerrar": "Close",
    "login_movil_de": "Phone assigned to {nombre}",
    "login_sin_conexion": "Could not reach the PC. Check the WiFi and that MantPro is running.",
    "login_sin_conexion_nube": "Could not reach the PC or MantPro Cloud. Check the WiFi or the internet connection.",
    "login_nube_no_disponible": "MantPro Cloud is not available right now. Connect to the PC's WiFi.",
    "login_limite_moviles": "The maximum number of phones for the MantPro Cloud plan has been reached.",
    "login_sin_pc": "Link the phone to the PC first by scanning the QR code.",
    "login_pc_no_vinculado": "No PC linked",
    "btn_vincular_pc": "Link PC",
    "btn_vincular_otro_pc": "Link another PC",
    "btn_cerrar_sesion": "Sign out",
    "msg_cerrar_sesion": "Are you sure you want to sign out?",

    "tab_almacen": "Warehouse",

    "lbl_almacen": "Warehouse",

    "sin_almacen": "no warehouse",

    "alm_comunes": "Shared",
    "tab_buscar": "Search",
    "tab_bajo_minimo": "Low stock",

    "ph_buscar_material": "Search by name, code, description...",
    "msg_sin_resultados": "No results",
    "msg_escribe_para_buscar": "Type something to search",
    "msg_sin_bajo_minimo": "No items below their minimum 🎉",
    "msg_sin_estanterias": "No shelving units configured in the warehouse",
    "msg_sin_articulos_seccion": "No items",
    "lbl_zona": "Zone",
    "txt_todas_zonas": "All zones",
    "lbl_suelo": "Floor",
    "lbl_balda": "Shelf",

    "titulo_articulo": "Item",
    "titulo_nuevo_articulo": "New item",
    "titulo_editar_articulo": "Edit item",
    "lbl_nombre": "Name",
    "lbl_codigo": "Code",
    "lbl_descripcion": "Description",
    "lbl_unidad": "Unit",
    "lbl_cantidad_actual": "Current quantity",
    "lbl_cantidad_minima": "Minimum quantity",
    "lbl_cantidad_inicial": "Initial quantity",
    "lbl_ubicacion": "Location",
    "lbl_sin_ubicacion": "No location",
    "lbl_estanteria": "Shelving unit",
    "lbl_seccion": "Section",
    "lbl_foto": "Photo",
    "lbl_sin_foto": "No photo",
    "btn_camara": "Camera",
    "btn_galeria": "Gallery",
    "btn_quitar_foto": "Remove photo",
    "msg_nombre_obligatorio": "Name is required.",
    "msg_selecciona_seccion": "Select a section of the warehouse.",
    "msg_articulo_guardado": "✅ Item saved",
    "msg_error_guardar": "❌ Could not save the item",

    "lbl_movimientos": "Latest movements",
    "msg_sin_movimientos": "No movements recorded",
    "btn_entrada": "In",
    "btn_salida": "Out",
    "dlg_registrar_movimiento": "Record movement",
    "lbl_cantidad": "Quantity",
    "lbl_motivo": "Reason (optional)",
    "msg_cantidad_invalida": "Enter a quantity greater than 0.",
    "msg_stock_insuficiente": "Not enough stock for this outgoing movement.",
    "msg_movimiento_registrado": "✅ Movement recorded",
    "movimiento_entrada": "In",
    "movimiento_salida": "Out",

    "msg_sin_conexion_pc": "❌ No connection to the PC",
    "msg_actualizando": "Updating...",

    "canal_notif_stock": "Stock check",
    "canal_notif_stock_desc": "Daily reminder at 8:00 AM",
    "notif_stock_titulo": "📦 Stock check",
    "notif_stock_cuerpo": "Check the stock of 5 warehouse materials.",
    "notif_stock_cuerpo_n": "Check the stock of {n} warehouse materials.",
    "canal_notif_stock_desc_ciclo": "Warehouse check reminder at 8:00",
    "msg_revision_desactivada": "The warehouse check is turned off for this site.",
    "titulo_comprobar_stock": "Check stock",
    "lbl_comprobar_stock_intro": "Check the actual quantity of these materials and correct it if needed.",
    "msg_sin_materiales": "There are no materials in the warehouse.",
    "motivo_comprobacion_stock": "Stock check",
    "motivo_usado_en_trabajo": "Used in job: {trabajo}",
    "motivo_alta_inicial": "Initial stock",
    "motivo_ajuste_importacion": "Import adjustment",

    // --- Artículos, permisos y colas ---
    "lbl_articulo": "Item",
    "msg_borrado_articulo": "Item deletion",
    "lbl_movimiento_stock": "Stock movement",
    "titulo_sin_permiso": "Changes not applied",
    "msg_sin_permiso_almacen": "Your user no longer has permission to manage the warehouse, so the PC rejected these pending changes:",
    "titulo_avisos_cola": "Sync notice",
    "msg_revision_descartada": "The review of warehouse {almacen} from {fecha} was discarded because that warehouse was deleted on the PC.",
    "msg_alta_almacen_cambiado": "The item {articulo} was saved in warehouse {destino} because warehouse {almacen} was deleted on the PC.",
    "btn_aceptar": "OK",
    "msg_articulo_no_encontrado": "Item not found",
    "msg_articulo_pendiente": "💾 Saved on the phone. It will be sent to the PC when there is a connection.",
    "msg_movimiento_pendiente": "💾 Saved on the phone. It will be sent to the PC when there is a connection.",
    "dlg_confirmar_borrado_articulo": "Delete item",
    "msg_confirmar_borrar_articulo": "Delete this item? Its movement history will be lost.",
    "btn_eliminar": "Delete",
    "msg_articulo_eliminado": "✅ Item deleted",
    "msg_articulo_eliminado_pendiente": "💾 Deleted on the phone. It will be confirmed on the PC when there is a connection.",
    "lbl_pendiente_sincronizar": "Pending upload to the PC",
    "lbl_conectado_pc": "🟢 Connected to the PC",
    "lbl_conectado_nube": "🟢 Connected to the cloud",
    "lbl_desconectado_pc": "🔴 No connection to the PC",

    // --- Comprobador de actualizaciones ---
    "msg_nueva_version_titulo": "🚀 New version available",
    "msg_nueva_version_cuerpo": "You have version {actual} installed and {nueva} is already on GitHub.",
    "btn_luego": "Later",
    "btn_descargar": "Download",
    "msg_sin_actualizaciones_sin_conexion": "❌ Could not check for updates (no connection)",
    "msg_ya_ultima_version": "✅ You already have the latest version installed: v{version}",
    "tooltip_buscar_actualizaciones": "Check for updates",
    "canal_conexion_pc": "Connection to the PC",
    "canal_conexion_pc_desc": "Keeps the app syncing with the PC while it is open in the background",
    "btn_cerrar_app": "Close",
    "title_material_parecido": "Similar item",
    "msg_material_parecido": "There are already items with the same code or the same or a very similar name:\n\n{lista}\n\nSave anyway?",
    "lbl_usado_en_maquinas": "Used in",
    "lbl_lleva": "Fitted",
    "btn_actualizar": "Update",
    "msg_descargando_actualizacion": "Downloading the update…",
    "msg_permiso_instalar_actualizacion": "Allow the app to install apps and go back: the installation will start by itself.",
    "msg_error_descarga_actualizacion": "The update could not be downloaded. Check the internet connection.",
    "btn_abrir_github": "Open GitHub",
    "login_bloqueado": "Too many failed attempts. Wait {min} minutes and try again.",
    // --- Precio de los artículos ---
    "lbl_precio_unitario": "Unit price",
    "ph_precio": "no price",
    "msg_actualizaciones_codigo_fuente": "Development version (built from source): no update check.",
    "lbl_revision_progreso": "{n} of {total} checked",
    "msg_revision_completa": "✅ Check complete: you have checked all {total} items.",
    "lbl_revision_stock": "Warehouse check",
    "login_operario_sin_stock": "Your user is an operator: it can only report pending jobs from the MantPro app.",
    "title_nube_anuncio": "MantPro Cloud announcement",
    "btn_nube_entendido": "Understood",
    "msg_error_cargar_estructura": "Error loading the warehouse structure",
    "msg_error_cargar_zonas": "Error loading the warehouse zones",
    "msg_error_cargar_materiales": "Error loading the items",
    "msg_error_cargar_bajo_minimo": "Error loading the low stock list",
    "elegir_idioma_titulo": "Choose your language",
    "elegir_idioma_texto": "You can change it whenever you want from the menu.",
    "elegir_idioma_continuar": "Continue",
};
