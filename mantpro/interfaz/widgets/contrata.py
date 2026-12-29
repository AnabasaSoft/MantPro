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

"""Campo «Hecho por contrata» de un trabajo (Registrar, Completar y Editar registro).

Todos los usuarios ven el desplegable con las contratas (solo el nombre y la especialidad) y pueden elegir cuál hizo el
trabajo. El importe, el nº de factura y los adjuntos (albaranes, facturas escaneadas) son SOLO de administradores: a los
demás ni se les muestran los controles. Quien manda es el núcleo (nucleo/contratas.py), que además lo comprueba.

Los adjuntos no se tocan hasta que se guarda el trabajo (`aplicar_adjuntos`): en un trabajo nuevo aún no tiene id, y
en uno existente cancelar el diálogo no debe dejar altas ni bajas hechas."""

import os

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (QAbstractItemView, QApplication, QComboBox, QFileDialog, QHBoxLayout, QLabel, QLineEdit, QListWidget,
                             QListWidgetItem, QMessageBox, QPushButton, QVBoxLayout, QWidget)

from ...idiomas import t
from ..comun import abrir_fichero_local, tt
from ...nucleo import consumos, contratas, documentos, proveedores, seguridad, usuarios
from ...nucleo.trabajos import MANTENER

_BORRADA = "__contrata_borrada__"      # la contrata del trabajo ya no existe como proveedor: solo queda su nombre
_ROL_CADUCADA = Qt.ItemDataRole.UserRole + 1


def _padre(por_defecto):
    """Los cuadros abiertos desde otro diálogo modal cuelgan de la ventana modal activa (Wayland los deja detrás si no)."""
    return QApplication.activeModalWidget() or QApplication.activeWindow() or por_defecto


def avisar_errores(parent, errores, cabecera=None):
    """Cuadro con los ficheros que no se han podido añadir o quitar (texto plano: los nombres no son HTML). [cabecera]:
    la frase de arriba (por defecto, «No se han podido añadir estos documentos:»)."""
    if not errores:
        return
    cabecera = cabecera or tt("doc_msg_no_anadidos", "No se han podido añadir estos documentos:")
    caja = QMessageBox(QMessageBox.Icon.Warning, t("aviso"), cabecera + "\n\n" + "\n".join(errores),
                       QMessageBox.StandardButton.Ok, _padre(parent))
    caja.setTextFormat(Qt.TextFormat.PlainText)
    caja.setWindowModality(Qt.WindowModality.ApplicationModal)
    caja.exec()


def texto_importe(valor):
    """El importe como se escribe en el campo («120,50»); vacío si no hay."""
    return "" if valor is None else f"{float(valor):.2f}".replace(".", ",")


def llenar_combo_habitual(combo, actual=None):
    """El desplegable «Contrata habitual» de un aviso: «Ninguna» y las contratas, con [actual] elegida (si ya no está
    disponible se muestra así, para no quitarla sin querer)."""
    combo.clear()
    combo.addItem(tt("contrata_ninguna", "Ninguna"), None)
    for c in proveedores.contratas_para_elegir():
        texto = c["nombre"] + (f" — {c['especialidad']}" if c.get("especialidad") else "")
        combo.addItem(("⚠ " if c["caducada"] else "") + texto, c["id"])
    if actual is not None and combo.findData(actual) < 0:
        nombre = (proveedores.obtener_proveedor(actual) or {}).get("nombre") or str(actual)
        combo.addItem(tt("contrata_borrada", "{nombre} (ya no disponible)").format(nombre=nombre), actual)
    combo.setCurrentIndex(max(0, combo.findData(actual)))


class CampoContrata(QWidget):
    """[db]: la base de datos (para listar los adjuntos de un trabajo existente). [tarea_id]: el trabajo que se edita
    (None en uno nuevo). [contrata]: lo que ya tiene el trabajo (`contratas.de_tarea`)."""

    def __init__(self, parent=None, db=None, tarea_id=None, contrata=None):
        super().__init__(parent)
        self.db = db
        self.tarea_id = tarea_id
        contrata = contrata or {}
        self._ini_id = contrata.get("contrata_id")
        self._ini_nombre = contrata.get("contrata_nombre") or ""
        self._admin = usuarios.es_admin()
        # importe y factura: solo de administradores; a los demás ni se les cargan en los campos
        self._ini_importe = contrata.get("contrata_importe") if self._admin else None
        self._ini_factura = (contrata.get("contrata_factura") or "").strip() if self._admin else ""
        self._clave_inicial = self._ini_id if self._ini_id is not None else (_BORRADA if self._ini_nombre else None)
        self._existentes, self._altas, self._bajas = [], [], set()
        self._stash = {}              # altas pendientes de cada contrata (por si se vuelve a ella antes de guardar)
        self._descartados = False     # los adjuntos existentes se perderán al guardar (se cambió o quitó la contrata)
        self.moneda = consumos.moneda()

        v = QVBoxLayout(self); v.setContentsMargins(0, 0, 0, 0)
        fila = QHBoxLayout()
        fila.addWidget(QLabel(tt("contrata_lbl_hecho_por", "🔧 Hecho por contrata") + ":"))
        self.combo = QComboBox()
        self.combo.setToolTip(tt("contrata_tt_combo", "Si lo hizo una empresa externa, elige cuál. Déjalo en «Ninguna» si lo hicisteis vosotros."))
        fila.addWidget(self.combo, 1)
        v.addLayout(fila)
        self.lbl_aviso = QLabel(tt("contrata_aviso_caducada", "⚠ Esta contrata tiene documentación caducada. Puedes asignarla igualmente."))
        self.lbl_aviso.setWordWrap(True); self.lbl_aviso.setStyleSheet("color: #e67e22;")
        self.lbl_aviso.setVisible(False)
        v.addWidget(self.lbl_aviso)

        # Solo administradores: importe, nº de factura y adjuntos
        self.panel_admin = QWidget()
        pa = QVBoxLayout(self.panel_admin); pa.setContentsMargins(0, 0, 0, 0)
        f2 = QHBoxLayout()
        f2.addWidget(QLabel(tt("contrata_lbl_importe", "Importe de la contrata (sin IVA)") + f" ({self.moneda}):"))
        self.campo_importe = QLineEdit(texto_importe(self._ini_importe)); self.campo_importe.setMaximumWidth(110)
        self.campo_importe.setPlaceholderText(tt("contrata_ph_importe", "sin importe"))
        f2.addWidget(self.campo_importe)
        f2.addWidget(QLabel(tt("contrata_lbl_factura", "Nº de factura") + ":"))
        self.campo_factura = QLineEdit(self._ini_factura); self.campo_factura.setMaximumWidth(160)
        self.campo_factura.setMaxLength(contratas.MAX_FACTURA)
        f2.addWidget(self.campo_factura)
        f2.addStretch()
        pa.addLayout(f2)
        pa.addWidget(QLabel(tt("contrata_lbl_adjuntos", "Adjuntos del trabajo (albaranes, facturas escaneadas)") + ":"))
        self.lista_adjuntos = QListWidget(); self.lista_adjuntos.setMaximumHeight(80)
        self.lista_adjuntos.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.lista_adjuntos.itemDoubleClicked.connect(lambda _i: self.abrir_adjunto())
        pa.addWidget(self.lista_adjuntos)
        f3 = QHBoxLayout()
        self.btn_adj_anadir = QPushButton(t("doc_btn_anadir")); self.btn_adj_anadir.clicked.connect(self.anadir_adjunto)
        self.btn_adj_abrir = QPushButton(t("doc_btn_abrir")); self.btn_adj_abrir.clicked.connect(self.abrir_adjunto)
        self.btn_adj_quitar = QPushButton(t("doc_btn_quitar")); self.btn_adj_quitar.clicked.connect(self.quitar_adjunto)
        for b in (self.btn_adj_anadir, self.btn_adj_abrir, self.btn_adj_quitar):
            f3.addWidget(b)
        f3.addStretch()
        pa.addLayout(f3)
        v.addWidget(self.panel_admin)

        if self._admin and tarea_id and db is not None:
            try:
                self._existentes = contratas.adjuntos_de(db, usuarios.SESION_ACTUAL, tarea_id)
            except ValueError:
                self._existentes = []
        self.recargar_contratas()
        self._recargar_adjuntos()
        # Un técnico no puede cambiar ni quitar la contrata de un trabajo con importe, factura o adjuntos (lo impone el núcleo)
        if not self._admin and tarea_id and self._clave_inicial is not None and contratas.tiene_datos(tarea_id):
            self.combo.setEnabled(False)
            self.combo.setToolTip(contratas.texto_error("contrata_solo_admin"))
        self._actual = self.combo.currentData()
        self.combo.currentIndexChanged.connect(self._al_elegir)
        self._al_cambiar()

    # ------------------------------------------------------------------ el desplegable

    def recargar_contratas(self):
        """Rellena el desplegable con las contratas actuales (conserva lo elegido)."""
        actual = self.combo.currentData() if self.combo.count() else self._clave_inicial
        texto_actual = self.combo.currentText() if self.combo.count() else ""
        self.combo.blockSignals(True)
        self.combo.clear()
        self.combo.addItem(tt("contrata_ninguna", "Ninguna"), None)
        for c in proveedores.contratas_para_elegir():
            texto = c["nombre"] + (f" — {c['especialidad']}" if c.get("especialidad") else "")
            self.combo.addItem(("⚠ " if c["caducada"] else "") + texto, c["id"])
            self.combo.setItemData(self.combo.count() - 1, bool(c["caducada"]), _ROL_CADUCADA)
        if self._clave_inicial is not None and self.combo.findData(self._clave_inicial) < 0:
            # la que ya tenía el trabajo no sale en la lista (borrada o ya no es contrata): se muestra y se conserva
            nombre = self._ini_nombre or str(self._ini_id)
            self.combo.addItem(tt("contrata_borrada", "{nombre} (ya no disponible)").format(nombre=nombre), self._clave_inicial)
            self.combo.setItemData(self.combo.count() - 1, False, _ROL_CADUCADA)
        self._huerfanas = set()
        if actual is not None and self.combo.findData(actual) < 0:
            # la elegida ya no es contrata (la quitaron o la borraron mientras tanto): no se pasa a «Ninguna» en silencio
            # (se perderían su importe y sus adjuntos); se conserva a la vista como una contrata borrada y no se manda
            nombre = texto_actual.replace("⚠ ", "").split(" — ")[0] or str(actual)
            self.combo.addItem(tt("contrata_borrada", "{nombre} (ya no disponible)").format(nombre=nombre), actual)
            self.combo.setItemData(self.combo.count() - 1, False, _ROL_CADUCADA)
            self._huerfanas.add(actual)
        idx = self.combo.findData(actual)
        self.combo.setCurrentIndex(idx if idx >= 0 else 0)
        self.combo.blockSignals(False)
        if hasattr(self, "lbl_aviso"):
            self._al_cambiar()

    def preseleccionar(self, contrata_id):
        """Deja elegida [contrata_id] en un trabajo NUEVO (la del borrador de un pendiente empezado en el móvil). Si ya
        no está en la lista no hace nada. Se manda al núcleo como una elección normal (no es la «inicial»)."""
        idx = self.combo.findData(contrata_id) if contrata_id is not None else -1
        if idx < 0:
            return
        self.combo.blockSignals(True)
        self.combo.setCurrentIndex(idx)
        self.combo.blockSignals(False)
        self._actual = contrata_id
        self._al_cambiar()

    def showEvent(self, evento):
        super().showEvent(evento)
        self.recargar_contratas()          # por si se dio de alta o cambió alguna contrata mientras tanto

    def contrata_elegida(self):
        """El id de la contrata elegida (None = ninguna; el id de la inicial si era una ya borrada)."""
        elegida = self.combo.currentData()
        return None if elegida == _BORRADA else elegida

    def _adjuntos_en_riesgo(self):
        """Cuántos adjuntos se perderían al cambiar o quitar la contrata actual: los ya guardados (si es la original del
        trabajo y siguen) y los añadidos en este diálogo."""
        guardados = 0 if self._descartados or self._actual != self._clave_inicial else sum(
            1 for a in self._existentes if a["uuid"] not in self._bajas)
        return guardados + len(self._altas)

    def _al_elegir(self, *_):
        """Quitar la contrata o cambiarla a otra borra también sus adjuntos: el administrador confirma; si cancela, se
        vuelve a la anterior. Volver a la original antes de guardar recupera sus adjuntos."""
        nueva = self.combo.currentData()
        self._admin = usuarios.es_admin()
        if nueva == self._actual:
            return
        n = self._adjuntos_en_riesgo() if self._admin else 0
        if n:
            caja = QMessageBox(QMessageBox.Icon.Question, t("aviso"),
                               tt("contrata_msg_quitar_adjuntos", "Se quitarán también {n} adjuntos de la contrata. ¿Continuar?").format(n=n),
                               QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, _padre(self))
            caja.setWindowModality(Qt.WindowModality.ApplicationModal)
            if caja.exec() != QMessageBox.StandardButton.Yes:
                self.combo.blockSignals(True)
                self.combo.setCurrentIndex(max(0, self.combo.findData(self._actual)))
                self.combo.blockSignals(False)
                return
        self._stash[self._actual] = list(self._altas)         # las altas son de la contrata que se deja
        self._altas = self._stash.pop(nueva, [])
        self._descartados = nueva != self._clave_inicial
        self._actual = nueva
        # al cambiar de verdad de contrata lo de la anterior no vale (importe y factura empiezan vacíos); al volver a la
        # original se recuperan los suyos
        if nueva == self._clave_inicial:
            self.campo_importe.setText(texto_importe(self._ini_importe)); self.campo_factura.setText(self._ini_factura)
        else:
            self.campo_importe.clear(); self.campo_factura.clear()
        self._recargar_adjuntos()
        self._al_cambiar()

    def _al_cambiar(self, *_):
        elegida = self.combo.currentData()
        self._admin = usuarios.es_admin()
        self.lbl_aviso.setVisible(bool(self.combo.currentData(_ROL_CADUCADA)) and elegida is not None)
        # (no toca importe ni factura: recargar la lista o mostrar el widget no puede borrar lo escrito)
        self.panel_admin.setVisible(self._admin and elegida is not None)

    # ------------------------------------------------------------------ lo que se guarda

    def error_importe(self):
        """True si el importe escrito no vale (hay texto y no es un número entre 0 y el máximo)."""
        texto = self.campo_importe.text().strip()
        if not texto or not self._admin:
            return False
        n = consumos.numero(texto)
        return n is None or not 0 <= n <= contratas.MAX_IMPORTE

    def validar(self, parent=None):
        """Avisa y devuelve False si el importe no vale (el diálogo no debe cerrarse)."""
        if self.error_importe():
            QMessageBox.warning(parent or self, t("aviso"), contratas.texto_error("importe_no_valido"))
            return False
        return True

    def kw(self, mantener=MANTENER):
        """Los argumentos de contrata para el núcleo (registrar, completar, guardar_editado): [mantener] (el centinela del núcleo que toque: el de trabajos, o el de pendientes al completar) en lo que no se
        ha tocado (así editar un trabajo no cambia su contrata, importe ni factura)."""
        elegida = self.combo.currentData()
        self._admin = usuarios.es_admin()          # por si cambió la sesión desde que se creó el widget
        resultado = {"contrata_id": mantener if elegida == self._clave_inicial else elegida,
                     "contrata_importe": mantener, "contrata_factura": mantener}
        if not self._admin or elegida is None or elegida in getattr(self, "_huerfanas", ()):
            return resultado
        mismo = elegida == self._clave_inicial
        texto = self.campo_importe.text().strip()
        n = consumos.numero(texto) if texto else None
        if not (mismo and (n is None and self._ini_importe is None
                           or n is not None and self._ini_importe is not None and round(n, 2) == round(float(self._ini_importe), 2))):
            resultado["contrata_importe"] = n
        factura = self.campo_factura.text().strip()
        if not (mismo and factura == self._ini_factura):
            resultado["contrata_factura"] = factura or None
        return resultado

    def vaciar(self):
        """Tras guardar un trabajo nuevo: todo como al abrir."""
        self.combo.setCurrentIndex(0)
        self.campo_importe.clear(); self.campo_factura.clear()
        self._altas.clear(); self._bajas.clear(); self._stash.clear(); self._existentes = []
        self._recargar_adjuntos()

    # ------------------------------------------------------------------ adjuntos (solo administradores)

    def _recargar_adjuntos(self):
        self.lista_adjuntos.clear()
        for a in ([] if self._descartados else self._existentes):
            if a["uuid"] in self._bajas:
                continue
            item = QListWidgetItem(a["titulo"]); item.setData(Qt.ItemDataRole.UserRole, ("existente", a["uuid"]))
            self.lista_adjuntos.addItem(item)
        for ruta in self._altas:
            item = QListWidgetItem(os.path.basename(ruta) + " " + tt("contrata_adj_nuevo", "(nuevo)"))
            item.setData(Qt.ItemDataRole.UserRole, ("nuevo", ruta))
            self.lista_adjuntos.addItem(item)

    def hay_cambios_adjuntos(self):
        return bool(self._altas or self._bajas)

    def anadir_adjunto(self):
        if not usuarios.es_admin():
            return
        extensiones = " ".join("*" + e for e in sorted(seguridad.EXTENSIONES_DOCUMENTO))
        dialogo = QFileDialog(_padre(self), tt("doc_dlg_anadir", "Añadir documentos"))
        dialogo.setWindowModality(Qt.WindowModality.ApplicationModal)
        dialogo.setFileMode(QFileDialog.FileMode.ExistingFiles)
        dialogo.setNameFilter(tt("doc_filtro", "Documentos ({extensiones})").format(extensiones=extensiones))
        dialogo.setOption(QFileDialog.Option.DontUseNativeDialog, True)
        if dialogo.exec():
            self.anadir_rutas(dialogo.selectedFiles())

    def anadir_rutas(self, rutas):
        """Deja pendientes de subir los ficheros [rutas] (el núcleo los valida de verdad al guardar el trabajo)."""
        rechazados = []
        for ruta in rutas:
            if os.path.splitext(ruta)[1].lower() not in seguridad.EXTENSIONES_DOCUMENTO:
                rechazados.append(f"{os.path.basename(ruta)}: {contratas.texto_error('tipo_no_permitido')}")
            elif ruta not in self._altas:
                self._altas.append(ruta)
        self._recargar_adjuntos()
        avisar_errores(self, rechazados)

    def _seleccion(self):
        return [i.data(Qt.ItemDataRole.UserRole) for i in self.lista_adjuntos.selectedItems()]

    def abrir_adjunto(self):
        for tipo, valor in self._seleccion()[:1]:
            if tipo == "nuevo":
                abrir_fichero_local(valor)
                continue
            doc = next((a for a in self._existentes if a["uuid"] == valor), None)
            almacen = documentos.ALMACEN
            if doc is None or almacen is None or not almacen.existe(doc["fichero"]):
                QMessageBox.information(_padre(self), t("aviso"), tt("doc_msg_sin_fichero", "El fichero de este documento todavía no está en este equipo (se descarga al sincronizar con MantPro Cloud)."))
                continue
            abrir_fichero_local(almacen.ruta(doc["fichero"]))

    def quitar_adjunto(self):
        for tipo, valor in self._seleccion():
            if tipo == "nuevo":
                if valor in self._altas:
                    self._altas.remove(valor)
            else:
                self._bajas.add(valor)
        self._recargar_adjuntos()

    def aplicar_adjuntos(self, tarea_id):
        """Hace las altas y bajas de adjuntos pendientes sobre el trabajo [tarea_id] (ya guardado) y avisa de los que no se
        hayan podido añadir o quitar. Devuelve la lista de errores en texto (vacía si todo fue bien). Si se quitó o
        cambió la contrata, el núcleo ya borró los adjuntos antiguos al guardar el trabajo: las bajas sobran."""
        fallos_quitar, fallos_anadir = [], []
        if not usuarios.es_admin() or self.db is None:
            return []
        almacen = documentos.ALMACEN
        for uuid_adj in ([] if self._descartados else sorted(self._bajas)):
            titulo = next((a["titulo"] for a in self._existentes if a["uuid"] == uuid_adj), uuid_adj)
            try:
                contratas.quitar_adjunto(self.db, almacen, usuarios.SESION_ACTUAL, uuid_adj)
            except ValueError as e:
                fallos_quitar.append(f"{titulo}: {contratas.texto_error(str(e))}")
            except OSError as e:
                fallos_quitar.append(f"{titulo}: {e.strerror or e}")
        for ruta in ([] if self.combo.currentData() is None or self.combo.currentData() in self._huerfanas else self._altas):
            try:
                contratas.anadir_adjunto(self.db, almacen, usuarios.SESION_ACTUAL, tarea_id, ruta)
            except ValueError as e:
                fallos_anadir.append(f"{os.path.basename(ruta)}: {contratas.texto_error(str(e))}")
            except OSError as e:
                fallos_anadir.append(f"{os.path.basename(ruta)}: {e.strerror or e}")
        self._altas.clear(); self._bajas.clear(); self._stash.clear(); self._descartados = False
        try:
            self._existentes = contratas.adjuntos_de(self.db, usuarios.SESION_ACTUAL, tarea_id)
        except ValueError:
            self._existentes = []
        self._recargar_adjuntos()
        avisar_errores(self, fallos_quitar, tt("contrata_msg_adj_no_quitados", "No se han podido quitar estos adjuntos:"))
        avisar_errores(self, fallos_anadir)
        return fallos_quitar + fallos_anadir
