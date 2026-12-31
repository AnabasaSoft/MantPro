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
#
# Este programa se distribuye con la esperanza de que sea útil, pero SIN
# NINGUNA GARANTÍA; ni siquiera la garantía implícita de COMERCIABILIDAD o
# IDONEIDAD PARA UN PROPÓSITO PARTICULAR. Consulta la Licencia Pública
# General Affero de GNU para más detalles.
#
# Deberías haber recibido una copia de la Licencia Pública General Affero de
# GNU junto con este programa. Si no, consulta <https://www.gnu.org/licenses/>.

"""Acceso a la base de datos de trabajos (mantenimiento.db)."""

from .conexion_bd import sqlite3, conectar
import os
import re

from . import usuarios, almacen, maquinas, checklists, contadores, ordenes
from . import sedes as _sedes
from .rutas import DATA_DIR

_SIN_CAMBIO = object()      # «no tocar» en parámetros que admiten None como valor

# Función auxiliar para conectar de forma SEGURA
def get_db_connection(db_path):
    conn = conectar(db_path, timeout=20) # 20 segundos de espera antes de dar error
    conn.row_factory = sqlite3.Row
    # ACTIVAR MODO WAL: Esto es vital para evitar lo que te ha pasado
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA synchronous=NORMAL;")
    return conn


# --- FUNCIÓN PARA REPARAR LA BASE DE DATOS AUTOMÁTICAMENTE ---
def reparar_base_datos(db_path):
    print(f"Verificando estructura de BD en: {db_path}")
    conn = conectar(db_path)
    c = conn.cursor()

    # 1. Intentar añadir columna 'raw_desc' si falta
    try:
        c.execute("ALTER TABLE tareas ADD COLUMN raw_desc TEXT")
        print("🔧 REPARACIÓN: Columna 'raw_desc' añadida con éxito.")
    except sqlite3.OperationalError:
        pass # La columna ya existe, no hacemos nada

    # 2. Intentar añadir columna 'foto' si falta (por seguridad)
    try:
        c.execute("ALTER TABLE tareas ADD COLUMN foto TEXT")
        print("🔧 REPARACIÓN: Columna 'foto' añadida con éxito.")
    except sqlite3.OperationalError:
        pass

    # 3. Firma del cliente al terminar un trabajo (nombre del PNG, quién firma y motivo de no firmar)
    for columna in ("firma", "firma_nombre", "firma_motivo"):
        try:
            c.execute(f"ALTER TABLE tareas ADD COLUMN {columna} TEXT")
        except sqlite3.OperationalError:
            pass

    conn.commit()
    conn.close()


# ==========================================
# 2. GESTORES DE DATOS
# ==========================================

class GestorBaseDatos:
    def __init__(self):
        # USAMOS DATA_DIR PARA UBICAR LA DB
        # La lógica de DATA_DIR se calcula arriba globalmente
        self.db_name = os.path.join(DATA_DIR, "mantenimiento.db")
        self.inicializar_tablas()
        # Tablas de usuarios/sesiones + columnas de autoría (idempotente)
        usuarios.configurar_db(self.db_name)
        usuarios.inicializar()
        # Stock de almacén: base de datos propia, separada de la de trabajos
        self.db_almacen_name = os.path.join(DATA_DIR, "almacen.db")
        almacen.configurar_db(self.db_almacen_name)
        almacen.inicializar()
        # Repuestos consumidos en cada trabajo y precio de los artículos
        from . import consumos
        consumos.inicializar()
        # Tiempo trabajado en cada trabajo y coste de la hora
        from . import mano_obra
        mano_obra.inicializar()
        # Firma del cliente en cada trabajo (columnas de tareas; idempotente)
        from . import firmas
        firmas.inicializar()
        # Columnas de tareas que antes solo creaba la reparación del arranque (raw_desc, foto): en una instalación
        # nueva se ejecutaba antes de existir la tabla y no aparecían hasta el segundo arranque
        reparar_base_datos(self.db_name)
        # Control de las revisiones diarias del almacén (quién, cuándo, si revisó los 5)
        from . import revisiones_almacen
        revisiones_almacen.inicializar()
        # Proveedores del almacén y proveedor habitual de cada artículo
        from . import proveedores
        proveedores.inicializar()
        # Referencia de cada artículo en cada proveedor y tarifas de proveedor (Excel/CSV)
        from . import tarifas
        tarifas.inicializar()
        # Punto de pedido: stock objetivo y múltiplo de pedido de cada artículo
        from . import pedidos
        pedidos.inicializar()
        # Pedido sugerido y pedidos guardados
        from . import compras
        compras.inicializar()
        # Listado de maquinaria + vínculo de cada trabajo con su máquina (idempotente)
        maquinas.configurar_db(self.db_name)
        maquinas.inicializar()
        # Listas de comprobación (plantillas, su asignación a avisos y
        # pendientes, y lo rellenado en cada trabajo)
        checklists.configurar_db(self.db_name)
        checklists.inicializar()
        # Contadores de las máquinas (horas, ciclos, km), sus lecturas y los
        # preventivos por contador
        contadores.configurar_db(self.db_name)
        contadores.inicializar()
        # Documentación técnica de cada máquina (manuales, planos, esquemas)
        from . import documentos
        documentos.inicializar(self)
        # Contratas externas: documentos con vencimiento, adjuntos de trabajo y columnas de tareas (idempotente)
        from . import contratas
        contratas.inicializar()
        # Adjuntos (PDF o imagen) de trabajos, pendientes y pedidos de compra
        from . import adjuntos
        adjuntos.inicializar()
        # Varias sedes: sede_id en máquinas, trabajos, pendientes y avisos + sede principal
        # (al final: necesita que ya existan esas tablas)
        from . import sedes
        sedes.configurar_db(self.db_name)
        sedes.inicializar()
        # Presupuesto anual de mantenimiento por sede o por máquina
        from . import presupuestos
        presupuestos.inicializar()
        # Informes configurables guardados
        from . import informes
        informes.inicializar()
        # Papelera de reciclaje: lo borrado (trabajos, pendientes, avisos) se guarda unos días
        from . import papelera
        papelera.inicializar()
        # Barrido único de las marcas de foto ajenas que se plantaron antes de comprobarlas (necesita todo lo anterior)
        try:
            from . import fotos
            if fotos.BARRIDO_AL_ABRIR:
                fotos.barrer_marcas_antiguas(self)
        except Exception as e:      # noqa: BLE001  (no impide abrir la base; se reintenta en el siguiente arranque)
            print(f"Aviso: no se han podido revisar las marcas de foto antiguas: {e}")

    def conectar(self):
        # timeout=20: igual que en almacen.py/usuarios.py/maquinas.py, para no
        # dar "database is locked" cuando el hilo del servidor Flask lee
        # mientras el PC está escribiendo mucho seguido en mantenimiento.db.
        return conectar(self.db_name, timeout=20)

    def inicializar_tablas(self):
        try:
            conn = self.conectar()
            c = conn.cursor()
            c.execute('CREATE TABLE IF NOT EXISTS tareas (id INTEGER PRIMARY KEY AUTOINCREMENT, fecha TEXT, descripcion TEXT, tags TEXT)')
            c.execute('CREATE TABLE IF NOT EXISTS dias_especiales (fecha TEXT PRIMARY KEY, tipo TEXT)')
            c.execute('CREATE TABLE IF NOT EXISTS pendientes (id INTEGER PRIMARY KEY AUTOINCREMENT, titulo TEXT, detalles TEXT)')
            c.execute('CREATE TABLE IF NOT EXISTS config (clave TEXT PRIMARY KEY, valor TEXT)')

            necesita_recrear = False
            try:
                c.execute("PRAGMA table_info(avisos_recurrentes)")
                cols = [info[1] for info in c.fetchall()]
                if 'mes' in cols: necesita_recrear = True
            except: pass

            if necesita_recrear:
                c.execute("DROP TABLE IF EXISTS avisos_recurrentes")

            c.execute('''CREATE TABLE IF NOT EXISTS avisos_recurrentes (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        titulo TEXT, fecha_inicio TEXT, frecuencia TEXT, duracion_dias INTEGER, ultima_completada TEXT)''')
            conn.commit()
            conn.close()
        except Exception as e: print(f"Error crítico inicializando BD: {e}")

    def set_config(self, clave, valor):
        try:
            conn = self.conectar()
            c = conn.cursor()
            c.execute('INSERT OR REPLACE INTO config (clave, valor) VALUES (?, ?)', (clave, valor))
            conn.commit()
            conn.close()
            return True
        except: return False

    def get_config(self, clave):
        try:
            conn = self.conectar()
            c = conn.cursor()
            c.execute('SELECT valor FROM config WHERE clave = ?', (clave,))
            res = c.fetchone()
            conn.close()
            return res[0] if res else None
        except: return None

    def agregar_aviso(self, titulo, fecha_inicio, frecuencia, duracion, asignado_a=None, asignado_nombre=None, especialidad_id=None,
                      contador=None, sede_id=None, maquina_id=None, contrata_id=None):
        """[contador]: preventivo por contador (ver contadores.fijar_aviso), o None si es solo por fecha.
        [sede_id]: sede del aviso (None = la principal). [maquina_id]: su máquina (opcional; con contador, la de este).
        [contrata_id]: su contrata habitual (opcional)."""
        try:
            conn = self.conectar(); c = conn.cursor()
            c.execute('INSERT INTO avisos_recurrentes (titulo, fecha_inicio, frecuencia, duracion_dias, ultima_completada, asignado_a, asignado_nombre, especialidad_id, sede_id, maquina_id) VALUES (?,?,?,?,?,?,?,?,?,?)',
                      (titulo, fecha_inicio, frecuencia, duracion, "", asignado_a, asignado_nombre, especialidad_id, _sedes.guardable(sede_id), maquina_id))
            nuevo_id = c.lastrowid
            if contrata_id is not None:
                c.execute('UPDATE avisos_recurrentes SET contrata_id=? WHERE id=?', (contrata_id, nuevo_id))
            conn.commit(); conn.close()
            if contador:
                try:
                    contadores.fijar_aviso(nuevo_id, contador)
                except Exception:           # sin su contador el alta no vale: no se deja el aviso a medias
                    conn = self.conectar(); conn.execute('DELETE FROM avisos_recurrentes WHERE id=?', (nuevo_id,))
                    conn.commit(); conn.close()
                    raise
            return nuevo_id
        except Exception: return False

    def actualizar_aviso(self, id_aviso, titulo, fecha_inicio, frecuencia, duracion, asignado_a=None, asignado_nombre=None, especialidad_id=None,
                         contador=False, maquina_id=False, contrata_id=False):
        """[contador]: False = no tocar su contador; None/{} = pasa a ser solo
        por fecha; dict = preventivo por contador (ver contadores.fijar_aviso).
        [maquina_id]: False = no tocar su máquina; None = sin máquina; id = esa máquina (con contador, la de este).
        [contrata_id]: su contrata habitual, igual (False = no tocarla)."""
        try:
            conn = self.conectar(); c = conn.cursor()
            c.execute('UPDATE avisos_recurrentes SET titulo=?, fecha_inicio=?, frecuencia=?, duracion_dias=?, asignado_a=?, asignado_nombre=?, especialidad_id=? WHERE id=?',
                      (titulo, fecha_inicio, frecuencia, duracion, asignado_a, asignado_nombre, especialidad_id, id_aviso))
            if maquina_id is not False:
                c.execute('UPDATE avisos_recurrentes SET maquina_id=? WHERE id=?', (maquina_id, id_aviso))
            if contrata_id is not False:
                c.execute('UPDATE avisos_recurrentes SET contrata_id=? WHERE id=?', (contrata_id, id_aviso))
            conn.commit(); conn.close()
            if contador is not False:
                contadores.fijar_aviso(id_aviso, contador)
            return True
        except: return False

    def obtener_avisos(self, sede=None):
        """[sede]: solo los de esa sede (None = todos; ver sedes.condicion)."""
        try:
            conn = self.conectar(); c = conn.cursor()
            c.execute('SELECT id, titulo, fecha_inicio, frecuencia, duracion_dias, ultima_completada, '
                      'asignado_a, COALESCE(asignado_nombre,\'\'), especialidad_id FROM avisos_recurrentes '
                      'WHERE ' + _sedes.condicion(sede))
            return c.fetchall()
        except: return []
    def borrar_aviso(self, i):
        try:
            conn = self.conectar(); c = conn.cursor()
            c.execute('UPDATE tareas SET aviso_id=NULL WHERE aviso_id=?', (i,))      # sus trabajos se conservan
            c.execute('DELETE FROM avisos_recurrentes WHERE id=?', (i,)); conn.commit(); conn.close(); return True
        except: return False
    def asignar_aviso(self, id_aviso, asignado_a, asignado_nombre):
        try:
            conn = self.conectar(); c = conn.cursor()
            c.execute('UPDATE avisos_recurrentes SET asignado_a=?, asignado_nombre=? WHERE id=?',
                      (asignado_a, asignado_nombre, id_aviso))
            conn.commit(); conn.close(); return True
        except: return False
    def asignar_especialidad_aviso(self, id_aviso, especialidad_id):
        try:
            conn = self.conectar(); c = conn.cursor()
            c.execute('UPDATE avisos_recurrentes SET especialidad_id=? WHERE id=?',
                      (especialidad_id, id_aviso))
            conn.commit(); conn.close(); return True
        except: return False
    def marcar_aviso_completado(self, id_aviso, fecha_completada, estado):
        try:
            conn = self.conectar(); c = conn.cursor(); val = fecha_completada if estado else ""
            c.execute('UPDATE avisos_recurrentes SET ultima_completada=? WHERE id=?', (val, id_aviso))
            conn.commit(); conn.close(); return True
        except: return False

    def agregar_tarea(self, f, d, t, usuario_id=None, usuario_nombre=None, maquina_id=None, horas_paro=None, sede_id=None,
                     firma=None, firma_nombre=None, firma_motivo=None, aviso_id=None, sin_autor=False, fecha_limite=None,
                     pendiente_uuid=None):
        """Guarda un registro atribuido al usuario que ha iniciado sesión (con [sin_autor] queda con usuario_id NULL
        y el [usuario_nombre] dado, sin sustituirlo por el usuario del PC). Con máquina, la sede
        es la de la máquina (disparador); sin máquina, [sede_id] (None = la principal). La firma del cliente
        (o el motivo de no haberla) se guarda en el mismo INSERT."""
        if not sin_autor:
            if usuario_id is None: usuario_id = usuarios.id_actual()
            if usuario_nombre is None: usuario_nombre = usuarios.nombre_actual()
        try:
            conn = self.conectar(); c = conn.cursor()
            c.execute('INSERT INTO tareas (fecha,descripcion,tags,usuario_id,usuario_nombre,maquina_id,horas_paro,sede_id,firma,firma_nombre,firma_motivo,aviso_id,fecha_limite,pendiente_uuid) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                      (f, d, t, usuario_id, usuario_nombre, maquina_id, horas_paro,
                       None if maquina_id else _sedes.guardable(sede_id),
                       firma or None, firma_nombre or None, firma_motivo or None, aviso_id, fecha_limite, pendiente_uuid))
            nuevo_id = c.lastrowid
            conn.commit(); conn.close(); return nuevo_id   # id del trabajo (cierto, como antes)
        except Exception as e:
            print(f"Error agregar_tarea: {e}"); return False
    def obtener_todas_cronologico(self, filtro_usuario=None, sede=None, solo_de=None):
        """[solo_de]: id del autor (tareas.usuario_id) al que limitar la lista (un técnico solo ve los suyos; ver
        trabajos.solo_de). None = sin límite."""
        try:
            conn=self.conectar(); c=conn.cursor()
            sql = "SELECT id,fecha,descripcion,tags,COALESCE(usuario_nombre,''),maquina_id FROM tareas WHERE " + _sedes.condicion(sede)
            params = []
            if filtro_usuario:
                sql += " AND usuario_nombre = ?"
                params.append(filtro_usuario)
            if solo_de is not None:
                sql += " AND usuario_id = ?"
                params.append(solo_de)
            sql += " ORDER BY fecha DESC, id DESC"
            c.execute(sql, params)
            return c.fetchall()
        except: return []
    def obtener_tareas_por_fecha(self, f, sede=None, solo_de=None):
        try:
            conn=self.conectar(); c=conn.cursor()
            c.execute('SELECT id,descripcion,tags FROM tareas WHERE fecha=? AND ' + _sedes.condicion(sede)
                      + ('' if solo_de is None else ' AND usuario_id=?'), (f,) if solo_de is None else (f, solo_de))
            return c.fetchall()
        except: return []
    def borrar_tarea(self, i):
        try:
            conn = self.conectar(); c = conn.cursor()
            c.execute("SELECT fecha, descripcion, COALESCE(usuario_nombre,'') FROM tareas WHERE id=?", (i,))
            fila = c.fetchone()
            detalle = ""
            if fila:
                desc_corta = fila[1][:80].split("\n")[0]
                detalle = f"Registro del {fila[0]}: {desc_corta} (autor original: {fila[2] or 'Histórico'})"
            c.execute('DELETE FROM tareas WHERE id=?', (i,))
            c.execute('DELETE FROM checklist_resultados WHERE tarea_id=?', (i,))
            conn.commit(); conn.close()
            from . import consumos
            consumos.olvidar_trabajo(i)   # fuera de los costes (el stock no cambia)
            usuarios.registrar_auditoria(None, i, "borrar", detalle, "trabajos",
                                         objeto=(fila[1].split("\n")[0][:120] if fila else ""))
            return True
        except Exception as e:
            print(f"Error borrar_tarea: {e}"); return False
    def actualizar_tarea(self, i, f, d, t, usuario_id=None, usuario_nombre=None, maquina_id=None, horas_paro=None):
        try:
            conn = self.conectar(); c = conn.cursor()
            if usuario_id is not None:
                c.execute('UPDATE tareas SET fecha=?, descripcion=?, tags=?, usuario_id=?, usuario_nombre=?, maquina_id=?, horas_paro=? WHERE id=?',
                          (f, d, t, usuario_id, usuario_nombre, maquina_id, horas_paro, i))
            else:
                c.execute('UPDATE tareas SET fecha=?, descripcion=?, tags=?, maquina_id=?, horas_paro=? WHERE id=?', (f, d, t, maquina_id, horas_paro, i))
            conn.commit(); conn.close(); return True
        except: return False
    def obtener_tarea_por_id(self, i):
        try:
            conn = self.conectar(); c = conn.cursor()
            c.execute("SELECT id, fecha, descripcion, tags, usuario_id, COALESCE(usuario_nombre,''), maquina_id, horas_paro FROM tareas WHERE id=?", (i,))
            return c.fetchone()
        except: return None
    def buscar_tareas_avanzado(self, texto, fecha=None, sede=None, solo_de=None):
        try:
            conn = self.conectar(); c = conn.cursor(); param_texto = f"%{texto}%"
            query = "SELECT id, fecha, descripcion, tags, COALESCE(usuario_nombre,''), maquina_id FROM tareas WHERE (descripcion LIKE ? OR tags LIKE ?) AND " + _sedes.condicion(sede)
            parametros = [param_texto, param_texto]
            if solo_de is not None: query += " AND usuario_id = ?"; parametros.append(solo_de)
            if fecha: query += " AND fecha = ?"; parametros.append(fecha)
            query += " ORDER BY fecha DESC, id DESC"; c.execute(query, parametros); return c.fetchall()
        except: return []
    def obtener_fechas_con_tareas(self, sede=None, solo_de=None):
        try:
            conn=self.conectar(); c=conn.cursor()
            c.execute('SELECT DISTINCT fecha FROM tareas WHERE ' + _sedes.condicion(sede) + ('' if solo_de is None else ' AND usuario_id=?'),
                      () if solo_de is None else (solo_de,))
            return [x[0] for x in c.fetchall()]
        except: return []
    def obtener_todas_las_descripciones(self):
        try:
            conn=self.conectar(); c=conn.cursor(); c.execute('SELECT DISTINCT descripcion FROM tareas'); l=[]
            for r in c.fetchall(): t=re.sub(r"\[FOTO:.*?\]","",r[0]).strip().split('\n')[0].replace("[DESDE PENDIENTES] ","").strip(); (l.append(t) if t else None)
            conn.close(); return sorted(list(set(l)))
        except: return []
    def marcar_dia_especial(self,f,t):
        try: conn=self.conectar(); c=conn.cursor(); c.execute('INSERT OR REPLACE INTO dias_especiales (fecha,tipo) VALUES (?,?)',(f,t)); conn.commit(); conn.close(); return True
        except: return False
    def borrar_dia_especial(self,f):
        try: conn=self.conectar(); c=conn.cursor(); c.execute('DELETE FROM dias_especiales WHERE fecha=?',(f,)); conn.commit(); conn.close(); return True
        except: return False
    def obtener_dias_especiales(self):
        try: conn=self.conectar(); c=conn.cursor(); c.execute('SELECT fecha,tipo FROM dias_especiales'); return {r[0]:r[1] for r in c.fetchall()}
        except: return {}
    def agregar_pendiente(self, t, d, asignado_a=None, asignado_nombre=None, prioridad="Media", especialidad_id=None, sede_id=None,
                          creado_por=None, maquina_id=None, fecha_limite=None):
        """[creado_por]: el id del usuario que lo avisa (un operario ve los que ha avisado él). [maquina_id]: su máquina."""
        try:
            conn = self.conectar(); c = conn.cursor()
            c.execute('INSERT INTO pendientes (titulo,detalles,asignado_a,asignado_nombre,prioridad,especialidad_id,sede_id,creado_por,maquina_id,fecha_limite) VALUES (?,?,?,?,?,?,?,?,?,?)',
                      (t, d, asignado_a, asignado_nombre, prioridad, especialidad_id, _sedes.guardable(sede_id), creado_por, maquina_id, fecha_limite))
            nuevo_id = c.lastrowid
            conn.commit(); conn.close(); return nuevo_id
        except Exception as e:
            print(f"Error agregar_pendiente: {e}"); return False
    def obtener_pendientes(self, sede=None):
        """Devuelve (id, titulo, detalles, asignado_a, asignado_nombre, prioridad, especialidad_id).
        [sede]: solo los de esa sede (None = todos)."""
        try:
            conn = self.conectar()
            try:
                return conn.execute("SELECT id,titulo,detalles,asignado_a,COALESCE(asignado_nombre,''),COALESCE(prioridad,'Media'),especialidad_id FROM pendientes "
                                    "WHERE " + _sedes.condicion(sede) + " ORDER BY id DESC").fetchall()
            finally:
                conn.close()     # sin cerrar, la cierra el recolector fuera del cerrojo y puede interbloquear dos hilos
        except: return []
    def asignar_pendiente(self, id_p, asignado_a, asignado_nombre):
        try:
            conn = self.conectar(); c = conn.cursor()
            c.execute('UPDATE pendientes SET asignado_a=?, asignado_nombre=? WHERE id=?',
                      (asignado_a, asignado_nombre, id_p))
            conn.commit(); conn.close(); return True
        except: return False
    def asignar_especialidad_pendiente(self, id_p, especialidad_id):
        try:
            conn = self.conectar(); c = conn.cursor()
            c.execute('UPDATE pendientes SET especialidad_id=? WHERE id=?',
                      (especialidad_id, id_p))
            conn.commit(); conn.close(); return True
        except: return False
    def borrar_pendiente(self,i):
        try: conn=self.conectar(); c=conn.cursor(); c.execute('DELETE FROM pendientes WHERE id=?',(i,)); conn.commit(); conn.close(); return True
        except: return False
    def actualizar_pendiente(self, i, t, d, prioridad="Media", especialidad_id=None, maquina_id=_SIN_CAMBIO,
                             fecha_limite=_SIN_CAMBIO):
        """[maquina_id] y [fecha_limite]: _SIN_CAMBIO = no la toca; None = la quita; un valor = la pone."""
        try:
            conn = self.conectar(); c = conn.cursor()
            if maquina_id is _SIN_CAMBIO:
                c.execute('UPDATE pendientes SET titulo=?, detalles=?, prioridad=?, especialidad_id=? WHERE id=?', (t, d, prioridad, especialidad_id, i))
            else:
                c.execute('UPDATE pendientes SET titulo=?, detalles=?, prioridad=?, especialidad_id=?, maquina_id=? WHERE id=?',
                          (t, d, prioridad, especialidad_id, maquina_id, i))
            if fecha_limite is not _SIN_CAMBIO:
                c.execute('UPDATE pendientes SET fecha_limite=? WHERE id=?', (fecha_limite, i))
            conn.commit(); conn.close(); return True
        except: return False


# ==========================================
# 3. REGISTRO DE CAMBIOS (Herramientas → Registro de cambios)
# ==========================================
# Las operaciones de GestorBaseDatos que cambian trabajos, pendientes, avisos
# y días del calendario apuntan qué ha cambiado, campo a campo. Se envuelven
# aquí para no repetir el código en cada pestaña que las usa.

from functools import wraps as _wraps

_PRIORIDADES = {"Baja": "Baja", "Media": "Media", "Alta": "Alta", "Crítica": "Crítica"}


def _limpiar_desc(desc):
    desc = re.sub(r"\[FOTO.*?:.*?\]", "", desc or "")
    return re.sub(r"\[REF:.*?\]", "", desc).strip()


def _nombre_especialidad(eid):
    if not eid:
        return ""
    return next((e["nombre"] for e in usuarios.listar_especialidades() if e["id"] == eid), str(eid))


def _foto_tarea(db, i):
    d = db.obtener_tarea_por_id(i)
    if not d:
        return {}
    rutas = maquinas.mapa_rutas_completas() if d[6] else {}
    return {"fecha": d[1], "descripcion": _limpiar_desc(d[2]), "tags": d[3], "autor": d[5] or usuarios.ETIQUETA_HISTORICO,
            "maquina": rutas.get(d[6], "") if d[6] else "", "horas_paro": d[7] if d[7] is not None else ""}


_ETIQ_TAREA = {"fecha": "Fecha", "descripcion": "Descripción", "tags": "Etiquetas", "autor": "Realizado por",
               "maquina": "Máquina", "horas_paro": "Horas de paro"}


def _foto_pendiente(db, i):
    try:
        con = db.conectar()
        f = con.execute("SELECT titulo, detalles, asignado_nombre, prioridad, especialidad_id, maquina_id, estado, espera_motivo, "
                        "estado_desde, fecha_limite FROM pendientes WHERE id=?", (i,)).fetchone()
        con.close()
    except Exception:
        return {}
    if not f:
        return {}
    estado = ordenes.estado_valido(f[6])
    motivo = (f[7] or "") if estado == "en_espera" else ""
    return {"estado": "" if estado == "sin_empezar" and not f[8] else estado,      # recién creado: no se apunta
            "espera_motivo": motivo, "fecha_limite": f[9] or "",
            "titulo": f[0], "detalles": _limpiar_desc(f[1]), "asignado": f[2] or "", "prioridad": f[3] or "",
            "especialidad": _nombre_especialidad(f[4]),
            "maquina": maquinas.mapa_rutas_completas().get(f[5], "") if f[5] else ""}


_ETIQ_PENDIENTE = {"titulo": "Título", "detalles": "Detalles", "asignado": "Asignado a", "prioridad": "Prioridad",
                   "especialidad": "Especialidad", "maquina": "Máquina", "estado": "Estado",
                   "espera_motivo": "Motivo de espera", "fecha_limite": "Fecha límite"}


def _foto_aviso(db, i):
    a = next((x for x in db.obtener_avisos() if x[0] == i), None)
    if not a:
        return {}
    foto = {"titulo": a[1], "inicio": a[2], "frecuencia": a[3], "margen": a[4], "ultima": a[5] or "",
            "asignado": a[7] or "", "especialidad": _nombre_especialidad(a[8])}
    try:
        con = db.conectar()
        fila = con.execute("SELECT maquina_id, contrata_id FROM avisos_recurrentes WHERE id=?", (i,)).fetchone()
        con.close()
    except Exception:
        fila = None
    foto["maquina"] = maquinas.mapa_rutas_completas().get(fila[0], "") if fila and fila[0] else ""
    foto["contrata"] = ""
    if fila and fila[1]:
        from . import proveedores
        foto["contrata"] = (proveedores.obtener_proveedor(fila[1]) or {}).get("nombre", "")
    cfg = contadores.estados_avisos().get(i)
    if cfg:
        u = cfg["unidad"]
        foto.update({"contador": f"{cfg['contador']} — {cfg['maquina']}", "cada": contadores.con_unidad(cfg["cada"], u),
                     "antelacion": contadores.con_unidad(cfg["antelacion"], u),
                     "primera": contadores.con_unidad(cfg["primera"], u) if cfg["primera"] is not None else ""})
        if cfg["solo_contador"]:   # sin límite por fecha: esos campos no cuentan
            foto.update({"inicio": "", "frecuencia": "", "margen": ""})
    return foto


_ETIQ_AVISO = {"titulo": "Título", "inicio": "Fecha de inicio", "frecuencia": "Frecuencia", "margen": "Días de margen",
               "asignado": "Asignado a", "especialidad": "Especialidad", "maquina": "Máquina", "contador": "Contador",
               "cada": "Cada", "antelacion": "Avisar antes", "primera": "Primera vez a", "contrata": "Contrata habitual"}


def _envolver_edicion(nombre_metodo, foto, etiquetas, categoria, accion="editar"):
    original = getattr(GestorBaseDatos, nombre_metodo)

    @_wraps(original)
    def envoltorio(self, item_id, *args, **kwargs):
        antes = foto(self, item_id)
        resultado = original(self, item_id, *args, **kwargs)
        if resultado:
            despues = foto(self, item_id)
            usuarios.auditar(categoria, accion, despues.get("titulo") or (despues.get("descripcion") or "").split("\n")[0],
                             cambios=usuarios.diferencias(antes, despues, etiquetas),
                             objeto_id=item_id if categoria == "trabajos" else None)
        return resultado
    setattr(GestorBaseDatos, nombre_metodo, envoltorio)


for _m in ("actualizar_tarea",):
    _envolver_edicion(_m, _foto_tarea, _ETIQ_TAREA, "trabajos")
for _m in ("actualizar_pendiente", "asignar_pendiente", "asignar_especialidad_pendiente"):
    _envolver_edicion(_m, _foto_pendiente, _ETIQ_PENDIENTE, "pendientes")
for _m in ("actualizar_aviso", "asignar_aviso", "asignar_especialidad_aviso"):
    _envolver_edicion(_m, _foto_aviso, _ETIQ_AVISO, "avisos")


def _envolver_creacion(nombre_metodo, foto, etiquetas, categoria):
    original = getattr(GestorBaseDatos, nombre_metodo)

    @_wraps(original)
    def envoltorio(self, *args, **kwargs):
        nuevo_id = original(self, *args, **kwargs)
        if nuevo_id:
            despues = foto(self, nuevo_id)
            usuarios.auditar(categoria, "crear", despues.get("titulo", ""),
                             cambios=usuarios.diferencias({}, despues, etiquetas))
        return nuevo_id
    setattr(GestorBaseDatos, nombre_metodo, envoltorio)


_envolver_creacion("agregar_pendiente", _foto_pendiente, _ETIQ_PENDIENTE, "pendientes")
_envolver_creacion("agregar_aviso", _foto_aviso, _ETIQ_AVISO, "avisos")


def _resumen(foto, etiquetas):
    return "\n".join(f"{etiquetas[k]}: {foto[k]}" for k in etiquetas if foto.get(k) not in (None, ""))


_borrar_aviso_original = GestorBaseDatos.borrar_aviso


def _borrar_aviso(self, i):
    antes = _foto_aviso(self, i)
    ok = _borrar_aviso_original(self, i)
    if ok:
        # Las lecturas apuntadas al completarlo se quedan (son del contador)
        try:
            with get_db_connection(self.db_name) as con:
                con.execute("UPDATE lecturas_contador SET aviso_id=NULL WHERE aviso_id=?", (i,))
        except Exception:
            pass
    if ok and antes:
        usuarios.auditar("avisos", "borrar", antes.get("titulo", ""), cambios=usuarios.diferencias(antes, {}, _ETIQ_AVISO))
    return ok


GestorBaseDatos.borrar_aviso = _borrar_aviso

_borrar_pendiente_original = GestorBaseDatos.borrar_pendiente


def _borrar_pendiente(self, i, motivo="borrar", detalle=""):
    """motivo="completar" cuando el pendiente pasa al historial (no es un borrado); [detalle]: lo que se añade
    en el registro de cambios (el resumen de la lista de comprobación)."""
    antes = _foto_pendiente(self, i)
    ok = _borrar_pendiente_original(self, i)
    if ok and antes:
        if motivo == "completar":
            usuarios.auditar("pendientes", "completar", antes.get("titulo", ""),
                             detalle="Pasa al historial" + (f"\n{detalle}" if detalle else ""))
        else:
            usuarios.auditar("pendientes", "borrar", antes.get("titulo", ""), cambios=usuarios.diferencias(antes, {}, _ETIQ_PENDIENTE))
    return ok


GestorBaseDatos.borrar_pendiente = _borrar_pendiente

_marcar_aviso_original = GestorBaseDatos.marcar_aviso_completado


def _marcar_aviso(self, id_aviso, fecha_completada, estado, detalle="", deshacer=False):
    """[detalle]: lo que se añade en el registro de cambios (el resumen de la lista de comprobación). [deshacer]:
    se deshace el último completado y la «última vez» vuelve a la anterior (es «descompletar», aunque haya fecha)."""
    antes = _foto_aviso(self, id_aviso)
    ok = _marcar_aviso_original(self, id_aviso, fecha_completada, estado)
    if antes:
        if not deshacer and estado and fecha_completada and fecha_completada != antes.get("ultima"):
            usuarios.auditar("avisos", "completar", antes.get("titulo", ""),
                             detalle=f"Completado el {fecha_completada}" + (f"\n{detalle}" if detalle else ""))
        elif deshacer or not estado or fecha_completada != antes.get("ultima"):
            usuarios.auditar("avisos", "descompletar", antes.get("titulo", ""), detalle=detalle,
                             cambios=usuarios.diferencias({"u": antes.get("ultima")}, {"u": fecha_completada or ""},
                                                          {"u": "Última vez completado"}))
    return ok


GestorBaseDatos.marcar_aviso_completado = _marcar_aviso

for _m, _accion in (("marcar_dia_especial", "crear"), ("borrar_dia_especial", "borrar")):
    def _hacer(original, accion):
        @_wraps(original)
        def envoltorio(self, fecha, *args):
            ok = original(self, fecha, *args)
            usuarios.auditar("configuracion", accion, f"Día especial {fecha}",
                             detalle=(f"Tipo: {args[0]}" if args else ""))
            return ok
        return envoltorio
    setattr(GestorBaseDatos, _m, _hacer(getattr(GestorBaseDatos, _m), _accion))


class LectorBD:
    """Lo justo de GestorBaseDatos para leer el estado de un trabajo, un
    pendiente o un aviso desde otra parte (el servidor de los móviles), sin
    volver a preparar las tablas."""

    def __init__(self, ruta):
        self.db_name = ruta

    def conectar(self):
        return conectar(self.db_name, timeout=20)

    obtener_tarea_por_id = GestorBaseDatos.obtener_tarea_por_id
    obtener_avisos = GestorBaseDatos.obtener_avisos
    obtener_pendientes = GestorBaseDatos.obtener_pendientes                  # Dashboard de MantPro Web
    obtener_todas_cronologico = GestorBaseDatos.obtener_todas_cronologico
    # Completar un pendiente desde la app MantPro (nucleo/pendientes.completar): con su registro de cambios
    agregar_tarea = GestorBaseDatos.agregar_tarea
    borrar_pendiente = GestorBaseDatos.borrar_pendiente
    agregar_pendiente = GestorBaseDatos.agregar_pendiente           # revertir un trabajo desde la app
    marcar_aviso_completado = GestorBaseDatos.marcar_aviso_completado   # completar un aviso desde la app


# Para el servidor de los móviles: fotografía de cada cosa y nombres de campo
foto_tarea, foto_pendiente, foto_aviso = _foto_tarea, _foto_pendiente, _foto_aviso
ETIQ_TAREA, ETIQ_PENDIENTE, ETIQ_AVISO = _ETIQ_TAREA, _ETIQ_PENDIENTE, _ETIQ_AVISO


_CONFIG_AUDITADA = {"puerto_servidor": "Puerto de sincronización", "country_iso": "País (festivos)",
                    "region_iso": "Región (festivos)", "parent_iso": "Región superior (festivos)",
                    "idioma": "Idioma"}
_set_config_original = GestorBaseDatos.set_config


def _set_config(self, clave, valor):
    antes = self.get_config(clave) if clave in _CONFIG_AUDITADA else None
    ok = _set_config_original(self, clave, valor)
    if ok and clave in _CONFIG_AUDITADA and (antes or "") != (valor or ""):
        usuarios.auditar("configuracion", "configurar", _CONFIG_AUDITADA[clave],
                         cambios=[{"campo": _CONFIG_AUDITADA[clave], "antes": antes or "", "despues": valor or ""}])
    return ok


GestorBaseDatos.set_config = _set_config
