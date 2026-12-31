# -*- coding: utf-8 -*-
# SPDX-License-Identifier: AGPL-3.0-or-later
#
# MantPro - Sistema de Mantenimiento Preventivo
# Copyright (C) 2026 Daniel Serrano Armenta (AnabasaSoft) <anabasasoft@gmail.com>
# https://github.com/AnabasaSoft/MantPro
#
# Este programa es software libre: puedes redistribuirlo y/o modificarlo bajo
# los términos de la Licencia Pública General Affero de GNU publicada por la
# Free Software Foundation, ya sea la versión 3 de la Licencia o (a tu
# elección) cualquier versión posterior.
"""Registrar un trabajo hecho (pestaña «📝 Registrar» del PC y la misma pantalla de MantPro Web).

El trabajo va directo al historial con su fecha, título y detalles, máquina, etiquetas (con «Avería» y sus horas
de parada), fotos de antes y de después y colección, repuestos (que salen del stock) y tiempo trabajado. Aquí se
comprueba también lo que el PC ya filtra con sus desplegables y la web tiene que comprobar en el servidor: la
máquina, los artículos y la sede tienen que ser de los que ve el usuario."""

import re

from .. import idiomas

from . import adjuntos, checklists, consumos, contratas, firmas as _firmas, fotos as _fotos, mano_obra, maquinas, papelera, sedes, usuarios
from .pendientes import MAX_MINUTOS, MAX_PERSONAS, _fecha, _repuestos, fijar_ajenos

MAX_HORAS_PARO = 999            # como el campo de horas de parada del PC


def descripcion(titulo, detalles="", foto=None, foto_despues=None, fotos=()):
    """«título\\ndetalles\\n[FOTO: a]\\n[FOTO_DESPUES: b]\\n[FOTOS: c, d]», como la guarda el PC."""
    texto = titulo + (f"\n{detalles}" if detalles else "") + (f"\n[FOTO: {foto}]" if foto else "") \
        + (f"\n[FOTO_DESPUES: {foto_despues}]" if foto_despues else "")
    return _fotos.con_fotos_galeria(texto, list(fotos or ()))


def _sede_nuevo(usuario, maquina_id, sede, permitidas):
    """La sede (id o None = principal) en la que quedaría un trabajo nuevo: la de su máquina o la elegida."""
    if maquina_id is not None:
        return sedes.sede_de_maquina(maquina_id)
    return sedes.para_nuevo(sede if sede is not None else permitidas, usuario)


def pide_firma(usuario, maquina_id=None, sede=None):
    """Si al registrar un trabajo con esa máquina o esa sede elegida hay que pedir la firma del cliente."""
    return _firmas.requerida(_sede_nuevo(usuario, maquina_id, sede, sedes.permitidas(usuario)))


def registrar(db, usuario, fecha, titulo, detalles="", tags="", maquina_id=None, horas_paro=None, sede=None,
              repuestos=(), minutos=None, personas=1, foto=None, foto_despues=None, fotos=(),
              firma=None, firma_nombre="", firma_motivo="", contrata_id=None, contrata_importe=None,
              contrata_factura=None, sin_autor=False):
    """Guarda un trabajo hecho y devuelve su id. [contrata_id]: la contrata externa que lo hizo (un proveedor marcado
    como contrata; una caducada se admite). [contrata_importe] (sin IVA) y [contrata_factura]: solo los guarda un
    administrador; de otro usuario se ignoran (ver contratas.preparar). [horas_paro]: solo si es una avería (None = sin parada).
    [sede]: la elegida en el selector (id, lista o None), como al crear un pendiente; con máquina, el trabajo va a
    la sede de la máquina. [firma], [firma_nombre], [firma_motivo]: la firma del cliente o el motivo de no haberla
    (obligatorio uno de los dos si la sede del trabajo la pide; ver firmas.py). [sin_autor]: el trabajo (y su consumo de
    materiales) queda sin autor (usuario_id NULL) con el nombre genérico «usuario anterior del móvil»; los permisos se
    comprueban igual con [usuario] (el móvil que cambió de usuario con cambios sin enviar). ValueError con un código si algo no vale."""
    if not usuarios.puede_hacer_trabajos(usuario):
        raise ValueError("sin_permiso")                # solo administradores y técnicos registran trabajos
    titulo = _fotos.limpiar_marcas(db, usuario, titulo).strip()      # las marcas de foto que no ve, fuera
    detalles = _fotos.limpiar_marcas(db, usuario, detalles)
    if not titulo:
        raise ValueError("titulo_obligatorio")
    fecha = _fecha(fecha)
    permitidas = sedes.permitidas(usuario)
    if maquina_id is not None:
        if maquina_id not in {m for m, _, _ in maquinas.para_elegir(permitidas)}:
            raise ValueError("maquina_no_existe")
    if horas_paro is not None and (isinstance(horas_paro, bool) or not isinstance(horas_paro, (int, float))
                                   or not 0 <= horas_paro <= MAX_HORAS_PARO):
        raise ValueError("horas_paro_no_validas")
    if minutos is not None and (isinstance(minutos, bool) or not isinstance(minutos, int) or not 0 <= minutos <= MAX_MINUTOS):
        raise ValueError("tiempo_no_valido")
    if isinstance(personas, bool) or not isinstance(personas, int) or not 1 <= personas <= MAX_PERSONAS:
        raise ValueError("personas_no_validas")
    if isinstance(sede, int) and permitidas is not None and sede not in permitidas:
        raise ValueError("sede_no_permitida")
    items = _repuestos(repuestos, usuario)
    firma, firma_nombre, firma_motivo = _firmas.comprobar(_sede_nuevo(usuario, maquina_id, sede, permitidas), firma, firma_nombre, firma_motivo)
    de_contrata = contratas.preparar(usuario, {}, contrata_id, contrata_importe, contrata_factura, MANTENER)
    if sin_autor:
        usuario_id, usuario_nombre = None, idiomas.t("autor_movil_anterior")
    else:
        usuario_id = usuario["id"] if usuario else usuarios.id_actual()
        usuario_nombre = usuario["nombre"] if usuario else usuarios.nombre_actual()
    # Guarda final: solo fotos que el usuario ve o que sube esta operación, y nada que se forme al juntar trozos
    desc_final = _fotos.guardar_descripcion_segura(
        db, usuario, descripcion(titulo, (detalles or "").strip(), foto, foto_despues, fotos),
        extra=[n for n in (foto, foto_despues) if n] + list(fotos or ()))
    tarea_id = db.agregar_tarea(fecha, desc_final,
                                tags or "", usuario_id, usuario_nombre, maquina_id=maquina_id, horas_paro=horas_paro,
                                sede_id=sedes.para_nuevo(sede if sede is not None else permitidas, usuario),
                                firma=firma, firma_nombre=firma_nombre, firma_motivo=firma_motivo, sin_autor=sin_autor)
    if not tarea_id:
        raise ValueError("no_guardado")
    # Repuestos usados: salen del stock y quedan con el trabajo y su precio
    consumos.registrar_consumo(tarea_id, items, usuario_id, usuario_nombre, titulo, fecha)
    mano_obra.fijar_tiempo(tarea_id, minutos, personas, registrar=False)
    contratas.aplicar(tarea_id, de_contrata, registrar=False)
    return tarea_id


def titulos_usados(db, limite=500):
    """Los títulos de los trabajos ya registrados, para autocompletar (como el PC)."""
    return db.obtener_todas_las_descripciones()[:limite]


# ---------------------------------------------------------------- modificar lo ya registrado

MANTENER = object()                       # al editar: deja el valor que tenía
PREFIJO_PREVENTIVO = "Mantenimiento Preventivo: "     # descripción de un trabajo que viene de completar un aviso


def puede_modificar(usuario, fila):
    """Un administrador, todo; un técnico, solo sus trabajos ([fila]: obtener_tarea_por_id); el resto de roles
    (almacén, operario), nada. Los antiguos sin autor («Histórico») solo los toca el administrador."""
    u = usuario or usuarios.SESION_ACTUAL
    if usuarios.es_admin(u):
        return True
    return bool(u) and usuarios.puede_hacer_trabajos(u) and fila is not None and fila[4] is not None \
        and fila[4] == u.get("id")


def solo_de(usuario):
    """Para filtrar listas de trabajos por autor (tareas.usuario_id): None = sin filtro (administrador), el id del
    técnico (solo los suyos; los «Históricos» sin autor son solo del admin) o 0 (almacén y operario: ninguno)."""
    u = usuario or usuarios.SESION_ACTUAL
    if usuarios.es_admin(u):
        return None
    return u["id"] if u and usuarios.puede_hacer_trabajos(u) else 0


def puede_ver(usuario, fila, lectura_maquina=False):
    """¿Ve [usuario] el trabajo [fila] (obtener_tarea_por_id) en el Historial? Administrador, todos; técnico, solo los
    suyos; el resto, ninguno. Con [lectura_maquina] (solo lectura, la ficha de una máquina y el detalle de sus
    trabajos), el técnico ve también los ajenos que tienen máquina. Para editar o borrar se usa puede_modificar."""
    u = usuarios.SESION_ACTUAL if usuario is None else usuario
    if usuarios.es_admin(u):
        return True
    if not u or fila is None or not usuarios.puede_hacer_trabajos(u):
        return False
    if fila[4] is not None and fila[4] == u.get("id"):
        return True
    return bool(lectura_maquina) and fila[6] is not None


def filtrar_vistos(usuario, filas, indice_autor):
    """De [filas] (de cualquier consulta de trabajos), las que ve [usuario] en el Historial (ver solo_de).
    [indice_autor]: posición del id del autor en cada fila."""
    quien = solo_de(usuario)
    return list(filas) if quien is None else [f for f in filas if f[indice_autor] == quien]


def _visible(db, usuario, tarea_id):
    """La fila del trabajo si es de una sede que ve [usuario]; si no (o no existe), ValueError("no_encontrado").
    Quién puede MODIFICARLO lo decide puede_modificar (código «solo_tus_trabajos»)."""
    fila = db.obtener_tarea_por_id(tarea_id)
    if not fila or not sedes.de_la_sede(sedes.sede_de("tareas", tarea_id), sedes.permitidas(usuario)):
        raise ValueError("no_encontrado")
    return fila


def visible_lectura(db, usuario, tarea_id):
    """La fila del trabajo para verlo (sin modificarlo): de una sede que ve [usuario] y que puede ver en lectura
    (puede_ver con lectura_maquina: un técnico ve los suyos y los ajenos con máquina). Si no, None."""
    fila = db.obtener_tarea_por_id(tarea_id)
    if not fila or not sedes.de_la_sede(sedes.sede_de("tareas", tarea_id), sedes.permitidas(usuario)):
        return None
    return fila if puede_ver(usuario, fila, lectura_maquina=True) else None


def _descompletar_aviso(db, fecha, descripcion, tarea_id=None):
    """Si el trabajo venía de completar un aviso recurrente, el aviso vuelve a estar sin completar ese día.
    Con [tarea_id], el aviso es el que el trabajo tiene enlazado (varios avisos pueden compartir título); los
    trabajos antiguos, sin enlace, se buscan por título y fecha. Devuelve {"aviso_id", "ultima_completada_anterior"}
    del aviso que ha dejado sin completar (None si no ha tocado ninguno)."""
    if not (descripcion or "").startswith(PREFIJO_PREVENTIVO):
        return None
    if tarea_id is not None:
        try:
            con = db.conectar()
            try:
                fila = con.execute("SELECT aviso_id FROM tareas WHERE id=?", (tarea_id,)).fetchone()
                if fila and fila[0] is not None:
                    cur = con.execute("UPDATE avisos_recurrentes SET ultima_completada=NULL WHERE id=? AND ultima_completada=?",
                                      (fila[0], fecha))
                    con.commit()
                    return {"aviso_id": fila[0], "ultima_completada_anterior": fecha} if cur.rowcount else None
            finally:
                con.close()
        except Exception as e:                # noqa: BLE001
            print(f"Error intentando restaurar aviso: {e}")
            return None
    # Solo la primera línea: detrás pueden ir los detalles y las marcas de las fotos
    titulo_aviso = descripcion.split("\n")[0].replace(PREFIJO_PREVENTIVO, "", 1).strip()
    try:
        con = db.conectar()
        try:
            aviso = con.execute("SELECT id FROM avisos_recurrentes WHERE titulo=? AND ultima_completada=?",
                                (titulo_aviso, fecha)).fetchone()
            if aviso:
                con.execute("UPDATE avisos_recurrentes SET ultima_completada=NULL WHERE id=?", (aviso[0],))
                con.commit()
                return {"aviso_id": aviso[0], "ultima_completada_anterior": fecha}
        finally:
            con.close()
    except Exception as e:                    # noqa: BLE001  (como antes: el borrado sigue)
        print(f"Error intentando restaurar aviso: {e}")
    return None


def editar(db, usuario, tarea_id, fecha, texto, tags="", maquina_id=None, horas_paro=None, autor_id=MANTENER,
           repuestos=MANTENER, minutos=MANTENER, personas=1, foto=MANTENER, foto_despues=MANTENER, fotos=MANTENER,
           contrata_id=MANTENER, contrata_importe=MANTENER, contrata_factura=MANTENER, estricto=True, en_papelera=None):
    """Guarda los cambios de un trabajo del historial (el diálogo «Editar» del PC). [texto]: título y detalles
    (la referencia del móvil se conserva). [autor_id]: solo lo cambia un administrador (None = «Histórico»).
    [repuestos]: la lista nueva; el stock se ajusta por la diferencia (los que ya tenía valen aunque sean de un
    almacén que el usuario no ve). Fotos: MANTENER, None (quitarla) o el nombre nuevo. Contrata: [contrata_id]
    MANTENER = como estaba, None = quitarla (con su importe y factura); [contrata_importe] y [contrata_factura]
    solo los cambia un administrador (de otro usuario se ignoran)."""
    fila = _visible(db, usuario, tarea_id)
    if not puede_modificar(usuario, fila):
        raise ValueError("solo_tus_trabajos")
    texto = _fotos.limpiar_marcas(db, usuario, texto).strip()     # sin marcas de foto que no ve ni [REF:] (la original se conserva)
    if not texto:
        raise ValueError("titulo_obligatorio")
    fecha = _fecha(fecha)
    permitidas = sedes.permitidas(usuario)
    if maquina_id is not None and maquina_id != fila[6] and \
            maquina_id not in {m for m, _, _ in maquinas.para_elegir(permitidas)}:
        raise ValueError("maquina_no_existe")
    if horas_paro is not None and (isinstance(horas_paro, bool) or not isinstance(horas_paro, (int, float))
                                   or not 0 <= horas_paro <= MAX_HORAS_PARO):
        raise ValueError("horas_paro_no_validas")
    if minutos is not MANTENER and minutos is not None and (isinstance(minutos, bool) or not isinstance(minutos, int)
                                                            or not 0 <= minutos <= MAX_MINUTOS):
        raise ValueError("tiempo_no_valido")
    if isinstance(personas, bool) or not isinstance(personas, int) or not 1 <= personas <= MAX_PERSONAS:
        raise ValueError("personas_no_validas")
    if autor_id is MANTENER or not usuarios.es_admin(usuario):
        autor_id, autor_nombre = fila[4], fila[5] or None
    else:
        autor = next((u for u in usuarios.listar_usuarios(incluir_inactivos=True) if u["id"] == autor_id), None)
        if autor_id is not None and autor is None:
            raise ValueError("usuario_no_existe")
        autor_nombre = autor["nombre"] if autor else usuarios.ETIQUETA_HISTORICO
    items = None
    if repuestos is not MANTENER:
        ya = {m["material_id"] for m in consumos.materiales_de_trabajo(tarea_id)}
        items = _repuestos([r for r in repuestos if r.get("material_id") not in ya], usuario) + \
            [r for r in _cantidades([r for r in repuestos if r.get("material_id") in ya])]
        items = fijar_ajenos(tarea_id, items, usuario)          # M20: los de un almacén que no ve, como estaban
    contratas.preparar(usuario, contratas.de_tarea(tarea_id), contrata_id, contrata_importe, contrata_factura, MANTENER,
                       tarea_id, estricto)
    original = fila[2] or ""
    m_ref = _fotos._RE_REF_MOVIL.search(original)           # la del móvil: letras, números, «_» y «-»
    marcas = {}
    for marca, nuevo in (("FOTO", foto), ("FOTO_DESPUES", foto_despues)):
        m = re.search(rf"\[{marca}:\s*(.*?)\]", original)
        marcas[marca] = (m.group(1).split("]")[0].strip() if m else None) if nuevo is MANTENER else nuevo
    descripcion_nueva = descripcion(texto + (f" {m_ref.group(0)}" if m_ref and m_ref.group(0) not in texto else ""), "",
                                    marcas["FOTO"], marcas["FOTO_DESPUES"],
                                    _fotos.fotos_galeria(original) if fotos is MANTENER else fotos)
    nuevas = [n for n in (foto, foto_despues) if isinstance(n, str) and n] + (list(fotos) if isinstance(fotos, (list, tuple)) else [])
    guardar_editado(db, tarea_id, fecha, descripcion_nueva, tags, autor_id, autor_nombre, maquina_id, horas_paro,
                    items, minutos, personas, usuario, contrata_id, contrata_importe, contrata_factura, estricto,
                    extra=nuevas, en_papelera=en_papelera)
    return True


def guardar_editado(db, tarea_id, fecha, descripcion_nueva, tags, autor_id, autor_nombre, maquina_id, horas_paro,
                    repuestos=None, minutos=MANTENER, personas=1, usuario=None, contrata_id=MANTENER,
                    contrata_importe=MANTENER, contrata_factura=MANTENER, estricto=True, extra=(), en_papelera=None):
    """Guarda un trabajo editado ya comprobado (lo usan editar() y el diálogo del PC, que comprueba con sus
    desplegables): los datos, el tiempo (MANTENER = no se toca) y los repuestos (None = no se tocan; si cambian,
    el stock se ajusta por la diferencia). La contrata se resuelve como en `editar` (contratas.preparar). Las fotos
    que se quitan van a la papelera; sus ids se añaden a la lista [en_papelera] (para el «Deshacer»)."""
    de_contrata = contratas.preparar(usuario, contratas.de_tarea(tarea_id), contrata_id, contrata_importe,
                                     contrata_factura, MANTENER, tarea_id, estricto)
    if repuestos is not None:
        # M20: los de un almacén que el usuario no ve, como estaban (el diálogo del PC llama aquí directamente;
        # `editar` ya ha dado el error si se cambiaban)
        repuestos = fijar_ajenos(tarea_id, list(repuestos), usuario or usuarios.SESION_ACTUAL, estricto=False)
    # Guarda final: pueden salir las fotos y la [REF:] que ya tenía, las de [extra] (las que sube esta edición) y las
    # que el usuario ve; nada más (tampoco lo que se forme al juntar trozos)
    con = db.conectar()
    try:
        fila = con.execute("SELECT descripcion FROM tareas WHERE id = ?", (tarea_id,)).fetchone()
    finally:
        con.close()
    original = (fila[0] if fila else "") or ""
    descripcion_nueva = _fotos.guardar_descripcion_segura(db, usuario, descripcion_nueva,
                                                          extra=list(extra or ()) + _fotos.nombres_canonicos(original),
                                                          refs=_fotos.refs_en(original))
    fotos_quitadas = papelera.apuntar_fotos(usuario, "trabajo", tarea_id, original, descripcion_nueva)
    if db.actualizar_tarea(tarea_id, fecha, descripcion_nueva, tags or "", autor_id, autor_nombre, maquina_id, horas_paro):
        if en_papelera is not None:
            en_papelera.extend(fotos_quitadas)
    else:
        for pid in fotos_quitadas:
            papelera.descartar(pid)
    contratas.aplicar(tarea_id, de_contrata)
    if minutos is not MANTENER:
        mano_obra.fijar_tiempo(tarea_id, minutos, personas)
    if repuestos is not None:
        actor = usuario or usuarios.SESION_ACTUAL or {}
        consumos.corregir_consumo(tarea_id, repuestos, actor.get("id"), actor.get("nombre") or usuarios.nombre_actual(),
                                  (descripcion_nueva or "").split("\n")[0])


def _cantidades(items):
    limpios = []
    for r in items:
        cantidad = consumos.numero(r.get("cantidad"))
        if cantidad is None or not 0 < cantidad < 1e9:
            raise ValueError("cantidad_no_valida")
        limpios.append({"material_id": r["material_id"], "cantidad": cantidad})
    return limpios


def borrar(db, usuario, ids, carpeta_fotos=None):
    """Borra los trabajos [ids] que el usuario puede modificar (los ajenos de un técnico se saltan) y devuelve
    (borrados, saltados). Cada uno va antes a la papelera (nucleo/papelera.py): ningún fichero se borra (fotos,
    firma, adjuntos de contrata) hasta que la papelera lo elimine; los que venían de un aviso lo dejan sin completar.
    [carpeta_fotos] ya no se usa (se mantiene para quien aún lo pasa)."""
    borrados, saltados, _ = borrar_con_papelera(db, usuario, ids)
    return borrados, saltados


def borrar_con_papelera(db, usuario, ids):
    """Como `borrar`, pero devuelve (borrados, saltados, ids de la papelera creados): el «Deshacer» del PC los usa."""
    filas = [_visible(db, usuario, i) for i in ids]
    # los trabajos con datos de contrata (importe, factura, adjuntos) o con adjuntos solo los borra un administrador:
    # se saltan
    permitidas = [f for f in filas if puede_modificar(usuario, f)
                  and (usuarios.es_admin(usuario)
                       or not (contratas.tiene_datos(f[0]) or adjuntos.tiene("trabajo", f[0])))]
    en_papelera, borrados, no_borrados = [], [], 0
    try:
        for fila in permitidas:
            aviso = _descompletar_aviso(db, fila[1], fila[2], fila[0])
            try:
                pid = papelera.guardar(db, usuario, "trabajo", fila[0], {"aviso": aviso})
            except Exception:
                if aviso:          # no se ha podido guardar: el aviso vuelve a como estaba y no se borra nada
                    db.marcar_aviso_completado(aviso["aviso_id"], aviso["ultima_completada_anterior"], True)
                raise
            if db.borrar_tarea(fila[0]):
                borrados.append(fila[0])
                if pid:
                    en_papelera.append(pid)
            else:              # ya no estaba: fuera de la papelera, y el aviso vuelve a como estaba
                no_borrados += 1
                if pid:
                    papelera.descartar(pid)
                if aviso:
                    db.marcar_aviso_completado(aviso["aviso_id"], aviso["ultima_completada_anterior"], True)
    finally:
        # sus adjuntos de contrata (solo las filas; los ficheros siguen en la papelera), también de los ya borrados
        # si falla uno a mitad
        contratas.borrar_de_trabajos(borrados, conservar_ficheros=True)
        adjuntos.borrar_de("trabajo", borrados, conservar_ficheros=True)
    return len(borrados), len(filas) - len(permitidas) + no_borrados, en_papelera


def revertir(db, usuario, tarea_id):
    """Deshace la finalización de un trabajo: sale del historial y vuelve a Pendientes (con su técnico, su sede y,
    si su plantilla sigue existiendo, su lista de comprobación). Devuelve el id del pendiente nuevo."""
    fila = _visible(db, usuario, tarea_id)
    if not puede_modificar(usuario, fila):
        raise ValueError("solo_tus_trabajos")
    contratas.exigir_admin_si_tiene_datos(usuario, tarea_id)
    tid, fecha, desc = fila[0], fila[1], fila[2] or ""
    uid_original, nombre_original = fila[4], fila[5] or ""
    _descompletar_aviso(db, fecha, desc, tid)
    lineas = desc.split("\n")
    titulo, detalles = lineas[0].strip(), "\n".join(lineas[1:]).strip()
    lista_previa = checklists.resultado_de(tid)
    # El texto ya guardado se vuelve a partir en título y detalles: también pasa por la guarda final
    permitido, refs = _fotos.nombres_canonicos(desc), _fotos.refs_en(desc)
    titulo = _fotos.guardar_descripcion_segura(db, usuario, titulo, extra=permitido, refs=refs)
    detalles = _fotos.guardar_descripcion_segura(db, usuario, detalles, extra=permitido, refs=refs)
    con = db.conectar()
    try:
        limite = con.execute("SELECT fecha_limite FROM tareas WHERE id=?", (tid,)).fetchone()
    finally:
        con.close()
    nuevo = db.agregar_pendiente(titulo, detalles, uid_original, nombre_original or None,
                                 sede_id=sedes.sede_de("tareas", tid), fecha_limite=limite[0] if limite else None)
    if not nuevo:
        raise ValueError("no_guardado")
    papelera.mover_fotos("trabajo", tid, "pendiente", nuevo)
    adjuntos.pasar_a_pendiente(tid, nuevo)   # los demás vuelven al pendiente (antes de borrar el trabajo)
    con = db.conectar()
    try:
        # el pendiente conserva la máquina del trabajo (al volver a completarlo, la tarea la lleva otra vez)
        con.execute("UPDATE pendientes SET maquina_id = (SELECT maquina_id FROM tareas WHERE id=?) WHERE id=?", (tid, nuevo))
        con.execute("DELETE FROM tareas WHERE id=?", (tid,))
        con.execute("DELETE FROM checklist_resultados WHERE tarea_id=?", (tid,))
        con.commit()
    finally:
        con.close()
    consumos.olvidar_trabajo(tid)
    contratas.borrar_de_trabajos([tid])      # el trabajo ya no existe: tampoco sus adjuntos de contrata
    if lista_previa:
        plantilla = next((p for p in checklists.listar_plantillas() if p["nombre"] == lista_previa["plantilla"]), None)
        if plantilla:
            checklists.asignar("pendiente", nuevo, plantilla["id"])
    actor = usuario or usuarios.SESION_ACTUAL or {}
    usuarios.registrar_auditoria(actor.get("id"), tid, "revertir",
                                 f"Registro del {fecha}: {titulo[:80]} (autor original: {nombre_original or usuarios.ETIQUETA_HISTORICO})")
    return nuevo


def reasignar_autor(db, usuario, ids, autor_id, progreso=None):
    """Cambia quién hizo los trabajos [ids] (solo administradores; None = «Histórico»). Devuelve cuántos han
    cambiado. [progreso](hechos, total): para la barra del PC."""
    if not usuarios.es_admin(usuario):
        raise ValueError("solo_admin")
    for i in ids:
        _visible(db, usuario, i)
    autor = next((u for u in usuarios.listar_usuarios(incluir_inactivos=True) if u["id"] == autor_id), None)
    if autor_id is not None and autor is None:
        raise ValueError("usuario_no_existe")
    nombre = autor["nombre"] if autor else usuarios.ETIQUETA_HISTORICO
    auditorias = []
    con = db.conectar()
    try:
        for n, tarea_id in enumerate(ids, 1):
            fila = con.execute("SELECT COALESCE(usuario_nombre,'') FROM tareas WHERE id=?", (tarea_id,)).fetchone()
            anterior = fila[0] if fila and fila[0] else usuarios.ETIQUETA_HISTORICO
            if anterior != nombre:
                con.execute("UPDATE tareas SET usuario_id=?, usuario_nombre=? WHERE id=?", (autor_id, nombre, tarea_id))
                auditorias.append((tarea_id, f"autor: {anterior} → {nombre}"))
            if progreso:
                progreso(n, len(ids))
        con.commit()
    finally:
        con.close()
    actor = usuario or usuarios.SESION_ACTUAL or {}
    for tarea_id, detalle in auditorias:        # después de cerrar la conexión (evita bloqueos de SQLite)
        usuarios.registrar_auditoria(actor.get("id"), tarea_id, "editar", detalle)
    return len(auditorias)
