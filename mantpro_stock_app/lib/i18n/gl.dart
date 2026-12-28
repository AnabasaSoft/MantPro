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

// Traducións ao galego da app móbil MantPro Stock (mantpro_stock_app).
const Map<String, String> traduccionesGl = {
    "app_titulo": "MantPro Stock",
    "dlg_idioma_titulo": "Idioma",
    "title_qr": "Escanear QR",
    "btn_si": "SI",
    "btn_no": "NON",
    "datos_distintos_msg": "Os datos do servidor cambiaron (importouse outra empresa ou unha copia distinta). Tes {n} cambios sen enviar feitos cos datos anteriores.",
  "datos_retenidos_msg": "O PC non aceptou {n} cambios porque o teu usuario non ten permiso de almacén. Non se borraron: seguen neste móbil e volverase preguntar ao entrar de novo.",
    "datos_enviar_igualmente": "Enviar igualmente",
    "datos_descartar": "Descartar",
    "datos_descartar_confirmar": "Descartar os {n} cambios sen enviar? Non se poderán recuperar.",
    "btn_cancelar": "Cancelar",
    "btn_guardar": "Gardar",
    "btn_editar": "Editar",
    "btn_anadir": "Engadir",

    "login_subtitulo": "Identifícate para xestionar o almacén",
    "login_usuario": "Usuario",
    "login_password": "Contrasinal",
    "login_entrar": "ENTRAR",
    "login_vacio": "Introduce usuario e contrasinal.",
    "login_error": "Usuario ou contrasinal incorrectos.",
    "login_movil_adjudicado": "Este móbil está adxudicado a {nombre}.",
    "login_movil_no_dado_de_alta": "Este móbil non está dado de alta en MantPro. Pídelle ao responsable un QR de alta en Sesións de dispositivos e escanéao.",
    "cert_cambiado_titulo": "O PC cambiou",
    "cert_cambiado_texto": "O PC xa non é o mesmo co que se vinculou este móbil. Se reinstalaches MantPro ou cambiaches de PC, volve escanear o QR de vinculación. Se non, avisa ao responsable: podería ser outro equipo facéndose pasar polo PC.",
    "cert_cambiado_escanear": "Escanear QR",
    "cert_cambiado_cerrar": "Pechar",
    "login_movil_de": "Móbil adxudicado a {nombre}",
    "login_sin_conexion": "Non se puido conectar co PC. Comproba a WiFi e que MantPro estea aberto.",
    "login_sin_conexion_nube": "Non se puido conectar co PC nin con MantPro Cloud. Comproba a WiFi ou a conexión a internet.",
    "login_nube_no_disponible": "MantPro Cloud non está dispoñible agora. Conéctate á WiFi do PC.",
    "login_limite_moviles": "Alcanzouse o máximo de móbiles do plan de MantPro Cloud.",
    "login_sin_pc": "Primeiro vincula o móbil co PC escaneando o QR.",
    "login_pc_no_vinculado": "Sen PC vinculado",
    "btn_vincular_pc": "Vincular PC",
    "btn_vincular_otro_pc": "Vincular outro PC",
    "btn_cerrar_sesion": "Pechar sesión",
    "msg_cerrar_sesion": "Seguro que queres pechar a sesión?",

    "tab_almacen": "Almacén",

    "lbl_almacen": "Almacén",

    "sin_almacen": "sen almacén",

    "alm_comunes": "Comúns",
    "tab_buscar": "Buscar",
    "tab_bajo_minimo": "Por baixo do mínimo",

    "ph_buscar_material": "Buscar por nome, código, descrición...",
    "msg_sin_resultados": "Sen resultados",
    "msg_escribe_para_buscar": "Escribe algo para buscar",
    "msg_sin_bajo_minimo": "Non hai artigos por baixo do mínimo 🎉",
    "msg_sin_estanterias": "Non hai estanterías configuradas no almacén",
    "msg_sin_articulos_seccion": "Sen artigos",
    "lbl_zona": "Zona",
    "txt_todas_zonas": "Todas as zonas",
    "lbl_suelo": "Chan",
    "lbl_balda": "Estante",

    "titulo_articulo": "Artigo",
    "titulo_nuevo_articulo": "Novo artigo",
    "titulo_editar_articulo": "Editar artigo",
    "lbl_nombre": "Nome",
    "lbl_codigo": "Código",
    "lbl_descripcion": "Descrición",
    "lbl_unidad": "Unidade",
    "lbl_cantidad_actual": "Cantidade actual",
    "lbl_cantidad_minima": "Cantidade mínima",
    "lbl_cantidad_inicial": "Cantidade inicial",
    "lbl_ubicacion": "Ubicación",
    "lbl_sin_ubicacion": "Sen ubicación",
    "lbl_estanteria": "Estantería",
    "lbl_seccion": "Sección",
    "lbl_foto": "Foto",
    "lbl_sin_foto": "Sen foto",
    "btn_camara": "Cámara",
    "btn_galeria": "Galería",
    "btn_quitar_foto": "Quitar foto",
    "msg_nombre_obligatorio": "O nome é obrigatorio.",
    "msg_selecciona_seccion": "Selecciona unha sección do almacén.",
    "msg_articulo_guardado": "✅ Artigo gardado",
    "msg_error_guardar": "❌ Non se puido gardar o artigo",

    "lbl_movimientos": "Últimos movementos",
    "msg_sin_movimientos": "Sen movementos rexistrados",
    "btn_entrada": "Entrada",
    "btn_salida": "Saída",
    "dlg_registrar_movimiento": "Rexistrar movemento",
    "lbl_cantidad": "Cantidade",
    "lbl_motivo": "Motivo (opcional)",
    "msg_cantidad_invalida": "Introduce unha cantidade maior que 0.",
    "msg_stock_insuficiente": "Non hai stock suficiente para esta saída.",
    "msg_movimiento_registrado": "✅ Movemento rexistrado",
    "movimiento_entrada": "Entrada",
    "movimiento_salida": "Saída",

    "msg_sin_conexion_pc": "❌ Sen conexión co PC",
    "msg_actualizando": "Actualizando...",

    "canal_notif_stock": "Comprobación de stock",
    "canal_notif_stock_desc": "Recordatorio diario ás 8:00 AM",
    "notif_stock_titulo": "📦 Comprobación de stock",
    "notif_stock_cuerpo": "Revisa o stock de 5 materiais do almacén.",
    "notif_stock_cuerpo_n": "Revisa o stock de {n} materiais do almacén.",
    "canal_notif_stock_desc_ciclo": "Recordatorio da revisión do almacén ás 8:00",
    "msg_revision_desactivada": "A revisión do almacén está desactivada nesta sede.",
    "titulo_comprobar_stock": "Comprobar stock",
    "lbl_comprobar_stock_intro": "Comproba a cantidade real destes materiais e corríxea se fai falta.",
    "msg_sin_materiales": "Non hai materiais no almacén.",
    "motivo_comprobacion_stock": "Comprobación de stock",
    "motivo_usado_en_trabajo": "Usado no traballo: {trabajo}",
    "motivo_alta_inicial": "Alta inicial",
    "motivo_ajuste_importacion": "Axuste por importación",

    // --- Artículos, permisos y colas ---
    "lbl_articulo": "Artigo",
    "msg_borrado_articulo": "Borrado de artigo",
    "lbl_movimiento_stock": "Movemento de stock",
    "titulo_sin_permiso": "Cambios non aplicados",
    "msg_sin_permiso_almacen": "O teu usuario xa non ten permiso para xestionar o almacén, así que o PC rexeitou estes cambios pendentes:",
    "titulo_avisos_cola": "Aviso de sincronización",
    "msg_revision_descartada": "A revisión do almacén {almacen} do {fecha} descartouse porque ese almacén se borrou no PC.",
    "msg_movimiento_sin_stock": "A saída de {cantidad} de {articulo} non se aplicou porque no PC non había stock suficiente. Agora móstrase o stock do PC.",
    "msg_movimiento_rechazado": "O movemento de {cantidad} de {articulo} non se aplicou porque o PC o rexeitou: {motivo}",
    "msg_alta_almacen_cambiado": "O artigo {articulo} gardouse no almacén {destino} porque o almacén {almacen} se borrou no PC.",
    "btn_aceptar": "Aceptar",
    "msg_articulo_no_encontrado": "Artigo non atopado",
    "msg_articulo_pendiente": "💾 Gardado no móbil. Enviarase ao PC cando haxa conexión.",
    "msg_movimiento_pendiente": "💾 Gardado no móbil. Enviarase ao PC cando haxa conexión.",
    "dlg_confirmar_borrado_articulo": "Eliminar artigo",
    "msg_confirmar_borrar_articulo": "Eliminar este artigo? Perderase o seu historial de movementos.",
    "btn_eliminar": "Eliminar",
    "msg_articulo_eliminado": "✅ Artigo eliminado",
    "msg_articulo_eliminado_pendiente": "💾 Eliminado no móbil. Confirmarase no PC cando haxa conexión.",
    "lbl_pendiente_sincronizar": "Pendente de enviar ao PC",
    "lbl_conectado_pc": "🟢 Conectado ao PC",
    "lbl_conectado_nube": "🟢 Conectado á nube",
    "lbl_desconectado_pc": "🔴 Sen conexión co PC",

    // --- Comprobador de actualizaciones ---
    "msg_nueva_version_titulo": "🚀 Nova versión dispoñible",
    "msg_nueva_version_cuerpo": "Tes a versión {actual} instalada e en GitHub xa está a {nueva}.",
    "btn_luego": "Despois",
    "btn_descargar": "Descargar",
    "msg_sin_actualizaciones_sin_conexion": "❌ Non se puideron comprobar actualizacións (sen conexión)",
    "msg_ya_ultima_version": "✅ Xa tes instalada a última versión: v{version}",
    "tooltip_buscar_actualizaciones": "Buscar actualizacións",
    "canal_conexion_pc": "Conexión co PC",
    "canal_conexion_pc_desc": "Mantén a app sincronizando co PC mentres está aberta en segundo plano",
    "btn_cerrar_app": "Pechar",
    "title_material_parecido": "Artigo parecido",
    "msg_material_parecido": "Xa hai artigos co mesmo código ou un nome igual ou moi parecido:\n\n{lista}\n\nGardar igualmente?",
    "lbl_usado_en_maquinas": "Úsase en",
    "lbl_lleva": "Leva",
    "btn_actualizar": "Actualizar",
    "msg_descargando_actualizacion": "Descargando a actualización…",
    "msg_permiso_instalar_actualizacion": "Permite que a app instale aplicacións e volve atrás: a instalación comezará soa.",
    "msg_error_descarga_actualizacion": "Non se puido descargar a actualización. Comproba a conexión a internet.",
    "btn_abrir_github": "Abrir GitHub",
    "login_bloqueado": "Demasiados intentos fallidos. Agarda {min} minutos e volve probar.",
    // --- Precio de los artículos ---
    "lbl_precio_unitario": "Prezo unitario",
    "ph_precio": "sen prezo",
    "msg_actualizaciones_codigo_fuente": "Versión de desenvolvemento (compilada desde o código): non se buscan actualizacións.",
    "lbl_revision_progreso": "{n} de {total} revisados",
    "msg_revision_completa": "✅ Revisión completa: comprobaches os {total} artigos.",
    "lbl_revision_stock": "Revisión do almacén",
    "login_operario_sin_stock": "O teu usuario é de operario: só pode avisar de traballos pendentes dende a app MantPro.",
    "title_nube_anuncio": "Anuncio de MantPro Cloud",
    "btn_nube_entendido": "Entendido",
    "msg_error_cargar_estructura": "Erro ao cargar a estrutura do almacén",
    "msg_error_cargar_zonas": "Erro ao cargar as zonas do almacén",
    "msg_error_cargar_materiales": "Erro ao cargar os materiais",
    "msg_error_cargar_bajo_minimo": "Erro ao cargar o stock por baixo do mínimo",
    "elegir_idioma_titulo": "Escolle o teu idioma",
    "elegir_idioma_texto": "Poderás cambialo cando queiras dende o menú.",
    "elegir_idioma_continuar": "Continuar",
};
