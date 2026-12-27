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

// Traducciones al ruso de la app móvil MantPro Stock (mantpro_stock_app).
const Map<String, String> traduccionesRu = {
    "app_titulo": "MantPro Stock",
    "dlg_idioma_titulo": "Язык",
    "title_qr": "Сканировать QR",
    "btn_si": "ДА",
    "btn_no": "НЕТ",
    "btn_cancelar": "Отмена",
    "btn_guardar": "Сохранить",
    "btn_editar": "Изменить",
    "btn_anadir": "Добавить",

    "login_subtitulo": "Войдите, чтобы управлять складом",
    "login_usuario": "Пользователь",
    "login_password": "Пароль",
    "login_entrar": "ВОЙТИ",
    "login_vacio": "Введите имя пользователя и пароль.",
    "login_error": "Неверное имя пользователя или пароль.",
    "login_movil_adjudicado": "Этот телефон закреплён за пользователем {nombre}.",
    "login_movil_no_dado_de_alta": "Этот телефон не зарегистрирован в MantPro. Попросите у ответственного QR для регистрации в разделе «Сеансы устройств» и отсканируйте его.",
    "cert_cambiado_titulo": "ПК изменился",
    "cert_cambiado_texto": "Это уже не тот ПК, к которому был привязан телефон. Если вы переустановили MantPro или сменили ПК, снова отсканируйте QR для привязки. Если нет, сообщите ответственному: возможно, другой компьютер выдаёт себя за ПК.",
    "cert_cambiado_escanear": "Сканировать QR",
    "cert_cambiado_cerrar": "Закрыть",
    "login_movil_de": "Телефон закреплён за: {nombre}",
    "login_sin_conexion": "Не удалось подключиться к ПК. Проверьте WiFi и убедитесь, что MantPro открыт.",
    "login_sin_conexion_nube": "Не удалось подключиться ни к ПК, ни к MantPro Cloud. Проверьте WiFi или подключение к интернету.",
    "login_nube_no_disponible": "MantPro Cloud сейчас недоступен. Подключитесь к WiFi ПК.",
    "login_limite_moviles": "Достигнуто максимальное число телефонов по тарифу MantPro Cloud.",
    "login_sin_pc": "Сначала привяжите телефон к ПК, отсканировав QR.",
    "login_pc_no_vinculado": "ПК не привязан",
    "btn_vincular_pc": "Привязать ПК",
    "btn_vincular_otro_pc": "Привязать другой ПК",
    "btn_cerrar_sesion": "Выйти",
    "msg_cerrar_sesion": "Вы действительно хотите выйти?",

    "tab_almacen": "Склад",

    "lbl_almacen": "Склад",

    "sin_almacen": "без склада",

    "alm_comunes": "Общие",
    "tab_buscar": "Поиск",
    "tab_bajo_minimo": "Ниже минимума",

    "ph_buscar_material": "Поиск по названию, коду, описанию...",
    "msg_sin_resultados": "Ничего не найдено",
    "msg_escribe_para_buscar": "Начните вводить для поиска",
    "msg_sin_bajo_minimo": "Нет позиций ниже минимума 🎉",
    "msg_sin_estanterias": "На складе не настроены стеллажи",
    "msg_sin_articulos_seccion": "Нет позиций",
    "lbl_zona": "Зона",
    "txt_todas_zonas": "Все зоны",
    "lbl_suelo": "Пол",
    "lbl_balda": "Полка",

    "titulo_articulo": "Позиция",
    "titulo_nuevo_articulo": "Новая позиция",
    "titulo_editar_articulo": "Изменение позиции",
    "lbl_nombre": "Название",
    "lbl_codigo": "Код",
    "lbl_descripcion": "Описание",
    "lbl_unidad": "Единица",
    "lbl_cantidad_actual": "Текущее количество",
    "lbl_cantidad_minima": "Минимальное количество",
    "lbl_cantidad_inicial": "Начальное количество",
    "lbl_ubicacion": "Расположение",
    "lbl_sin_ubicacion": "Без расположения",
    "lbl_estanteria": "Стеллаж",
    "lbl_seccion": "Секция",
    "lbl_foto": "Фото",
    "lbl_sin_foto": "Нет фото",
    "btn_camara": "Камера",
    "btn_galeria": "Галерея",
    "btn_quitar_foto": "Убрать фото",
    "msg_nombre_obligatorio": "Название обязательно.",
    "msg_selecciona_seccion": "Выберите секцию склада.",
    "msg_articulo_guardado": "✅ Позиция сохранена",
    "msg_error_guardar": "❌ Не удалось сохранить позицию",

    "lbl_movimientos": "Последние движения",
    "msg_sin_movimientos": "Движений не зарегистрировано",
    "btn_entrada": "Приход",
    "btn_salida": "Расход",
    "dlg_registrar_movimiento": "Регистрация движения",
    "lbl_cantidad": "Количество",
    "lbl_motivo": "Причина (необязательно)",
    "msg_cantidad_invalida": "Введите количество больше 0.",
    "msg_stock_insuficiente": "Остатков недостаточно для этого расхода.",
    "msg_movimiento_registrado": "✅ Движение зарегистрировано",
    "movimiento_entrada": "Приход",
    "movimiento_salida": "Расход",

    "msg_sin_conexion_pc": "❌ Нет подключения к ПК",
    "msg_actualizando": "Обновление...",

    "canal_notif_stock": "Проверка остатков",
    "canal_notif_stock_desc": "Ежедневное напоминание в 8:00",
    "notif_stock_titulo": "📦 Проверка остатков",
    "notif_stock_cuerpo": "Проверьте остатки 5 материалов на складе.",
    "notif_stock_cuerpo_n": "Проверьте остатки материалов на складе: {n}.",
    "canal_notif_stock_desc_ciclo": "Напоминание о проверке склада в 8:00",
    "msg_revision_desactivada": "Проверка склада на этой площадке отключена.",
    "titulo_comprobar_stock": "Проверка остатков",
    "lbl_comprobar_stock_intro": "Проверьте фактическое количество этих материалов и при необходимости исправьте его.",
    "msg_sin_materiales": "На складе нет материалов.",
    "motivo_comprobacion_stock": "Проверка остатков",
    "motivo_usado_en_trabajo": "Использовано в работе: {trabajo}",
    "motivo_alta_inicial": "Начальный ввод",
    "motivo_ajuste_importacion": "Корректировка при импорте",

    // --- Artículos, permisos y colas ---
    "lbl_articulo": "Позиция",
    "msg_borrado_articulo": "Удаление позиции",
    "lbl_movimiento_stock": "Движение остатков",
    "titulo_sin_permiso": "Изменения не применены",
    "msg_sin_permiso_almacen": "У вашей учётной записи больше нет прав на управление складом, поэтому ПК отклонил эти неотправленные изменения:",
    "titulo_avisos_cola": "Сообщение о синхронизации",
    "msg_revision_descartada": "Проверка склада {almacen} от {fecha} отброшена, так как этот склад удалён на ПК.",
    "msg_alta_almacen_cambiado": "Позиция {articulo} сохранена на складе {destino}, так как склад {almacen} удалён на ПК.",
    "btn_aceptar": "OK",
    "msg_articulo_no_encontrado": "Позиция не найдена",
    "msg_articulo_pendiente": "💾 Сохранено в телефоне. Будет отправлено на ПК при подключении.",
    "msg_movimiento_pendiente": "💾 Сохранено в телефоне. Будет отправлено на ПК при подключении.",
    "dlg_confirmar_borrado_articulo": "Удаление позиции",
    "msg_confirmar_borrar_articulo": "Удалить эту позицию? История её движений будет потеряна.",
    "btn_eliminar": "Удалить",
    "msg_articulo_eliminado": "✅ Позиция удалена",
    "msg_articulo_eliminado_pendiente": "💾 Удалено в телефоне. Удаление будет подтверждено на ПК при подключении.",
    "lbl_pendiente_sincronizar": "Ожидает отправки на ПК",
    "lbl_conectado_pc": "🟢 Подключено к ПК",
    "lbl_conectado_nube": "🟢 Подключено к облаку",
    "lbl_desconectado_pc": "🔴 Нет подключения к ПК",

    // --- Comprobador de actualizaciones ---
    "msg_nueva_version_titulo": "🚀 Доступна новая версия",
    "msg_nueva_version_cuerpo": "У вас установлена версия {actual}, а на GitHub уже есть {nueva}.",
    "btn_luego": "Позже",
    "btn_descargar": "Скачать",
    "msg_sin_actualizaciones_sin_conexion": "❌ Не удалось проверить обновления (нет подключения)",
    "msg_ya_ultima_version": "✅ У вас уже установлена последняя версия: v{version}",
    "tooltip_buscar_actualizaciones": "Проверить обновления",
    "canal_conexion_pc": "Подключение к ПК",
    "canal_conexion_pc_desc": "Позволяет приложению синхронизироваться с ПК, пока оно открыто в фоновом режиме",
    "btn_cerrar_app": "Закрыть",
    "title_material_parecido": "Похожая позиция",
    "msg_material_parecido": "Уже есть позиции с таким же кодом либо с таким же или очень похожим названием:\n\n{lista}\n\nВсё равно сохранить?",
    "lbl_usado_en_maquinas": "Используется в",
    "lbl_lleva": "На оборудовании",
    "btn_actualizar": "Обновить",
    "msg_descargando_actualizacion": "Загрузка обновления…",
    "msg_permiso_instalar_actualizacion": "Разрешите приложению устанавливать приложения и вернитесь назад: установка начнётся сама.",
    "msg_error_descarga_actualizacion": "Не удалось скачать обновление. Проверьте подключение к интернету.",
    "btn_abrir_github": "Открыть GitHub",
    "login_bloqueado": "Слишком много неудачных попыток. Подождите (минут: {min}) и повторите.",
    // --- Precio de los artículos ---
    "lbl_precio_unitario": "Цена за единицу",
    "ph_precio": "без цены",
    "msg_actualizaciones_codigo_fuente": "Версия для разработки (собрана из исходного кода): обновления не проверяются.",
    "lbl_revision_progreso": "Проверено: {n} из {total}",
    "msg_revision_completa": "✅ Проверка завершена: проверены все позиции ({total}).",
    "lbl_revision_stock": "Проверка склада",
    "login_operario_sin_stock": "Ваша учётная запись — оператор: вы можете только сообщать о задачах из приложения MantPro.",
    "title_nube_anuncio": "Объявление MantPro Cloud",
    "btn_nube_entendido": "Понятно",
    "msg_error_cargar_estructura": "Ошибка загрузки структуры склада",
    "msg_error_cargar_zonas": "Ошибка загрузки зон склада",
    "msg_error_cargar_materiales": "Ошибка загрузки материалов",
    "msg_error_cargar_bajo_minimo": "Ошибка загрузки остатков ниже минимума",
    "elegir_idioma_titulo": "Выберите язык",
    "elegir_idioma_texto": "Его можно изменить в любой момент в меню.",
    "elegir_idioma_continuar": "Продолжить",
};
