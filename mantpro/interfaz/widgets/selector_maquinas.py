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

"""Selector de NINGUNA, UNA o VARIAS máquinas para el alta de un aviso (un botón con el resumen: «Ninguna»,
«Compresor 1», «3 máquinas», que abre una lista con casillas y buscador) y los textos de los errores de máquina de
los avisos. Con varias máquinas el alta crea un aviso independiente por cada una (nucleo/avisos.py: crear_varios)."""

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (QDialog, QDialogButtonBox, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem,
                             QPushButton, QVBoxLayout)

from ...idiomas import t
from ..comun import tt
from ...nucleo import maquinas
from ...nucleo.nombres import normalizar


def texto_error_aviso(codigo):
    """El texto de un error de máquina o de contrata habitual de los avisos, o None si el código es otro."""
    if codigo == "maquina_no_existe":
        return tt("msg_aviso_maquina_no_existe", "La máquina elegida ya no existe o no está en una sede a la que tengas acceso.")
    if codigo == "contrata_habitual_no_valida":
        return tt("aviso_err_contrata_habitual", "La contrata habitual elegida ya no existe o no es una contrata.")
    if codigo == "maquina_distinta_contador":
        return tt("msg_aviso_maquina_distinta_contador",
                  "Un aviso por contador es siempre de la máquina de su contador: no se puede elegir otra.")
    return None


class DialogoElegirMaquinas(QDialog):
    """Lista de máquinas (rutas «Padre > Hija») con casilla y buscador."""

    def __init__(self, parent, opciones, marcadas):
        super().__init__(parent)
        self.setWindowTitle(tt("selmaq_titulo", "Elegir máquinas"))
        self.resize(460, 520)
        v = QVBoxLayout(self)
        v.addWidget(QLabel(tt("selmaq_ayuda", "Se creará un aviso independiente por cada máquina marcada.")))
        self.buscador = QLineEdit()
        self.buscador.setPlaceholderText(tt("selmaq_ph_buscar", "Buscar máquina…"))
        self.buscador.setClearButtonEnabled(True)
        self.buscador.textChanged.connect(self._filtrar)
        v.addWidget(self.buscador)
        self.lista = QListWidget()
        for maquina_id, ruta in opciones:
            it = QListWidgetItem(ruta)
            it.setData(Qt.ItemDataRole.UserRole, maquina_id)
            it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            it.setCheckState(Qt.CheckState.Checked if maquina_id in marcadas else Qt.CheckState.Unchecked)
            self.lista.addItem(it)
        self.lista.itemChanged.connect(lambda _i: self._contar())
        self._textos = [normalizar(ruta) for _m, ruta in opciones]     # para buscar sin tildes ni mayúsculas
        v.addWidget(self.lista, 1)
        fila = QHBoxLayout()
        self.btn_visibles = QPushButton(tt("selmaq_marcar_visibles", "Marcar las visibles"))
        self.btn_visibles.clicked.connect(lambda: self._marcar_todas(True, solo_visibles=True))
        self.btn_ninguna = QPushButton(tt("selmaq_quitar_marcas", "Quitar todas las marcas"))
        self.btn_ninguna.clicked.connect(lambda: self._marcar_todas(False))
        self.lbl_n = QLabel()
        fila.addWidget(self.btn_visibles); fila.addWidget(self.btn_ninguna); fila.addStretch(); fila.addWidget(self.lbl_n)
        v.addLayout(fila)
        b = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        b.button(QDialogButtonBox.StandardButton.Ok).setText(t("btn_aceptar"))
        b.button(QDialogButtonBox.StandardButton.Cancel).setText(t("btn_cancelar"))
        b.accepted.connect(self.accept); b.rejected.connect(self.reject)
        v.addWidget(b)
        self._contar()

    def _filtrar(self, texto):
        texto = normalizar(texto)
        for i in range(self.lista.count()):
            self.lista.item(i).setHidden(bool(texto) and texto not in self._textos[i])

    def _marcar_todas(self, marcar, solo_visibles=False):
        estado = Qt.CheckState.Checked if marcar else Qt.CheckState.Unchecked
        self.lista.blockSignals(True)          # sin señales por casilla: contar cada vez haría el bucle cuadrático
        try:
            for i in range(self.lista.count()):
                it = self.lista.item(i)
                if not (solo_visibles and it.isHidden()):
                    it.setCheckState(estado)
        finally:
            self.lista.blockSignals(False)
        self._contar()

    def _contar(self):
        self.lbl_n.setText(tt("selmaq_marcadas", "Marcadas: {n}").format(n=len(self.marcadas())))

    def marcadas(self):
        """Los ids marcados, en el orden de la lista."""
        return [self.lista.item(i).data(Qt.ItemDataRole.UserRole) for i in range(self.lista.count())
                if self.lista.item(i).checkState() == Qt.CheckState.Checked]


class SelectorMaquinas(QPushButton):
    """Botón «🛠️ Ninguna / Compresor 1 / 3 máquinas» que abre DialogoElegirMaquinas. ids() da las elegidas; con
    bloquear(id) (el aviso es por contador) queda fijo en la máquina del contador y sin poder pulsarse."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._ids = []
        self._bloqueada = None
        self._opciones = []
        self._rutas = {}
        self.setStyleSheet("text-align: left; padding: 4px 8px;")
        self.setToolTip(tt("selmaq_tt", "Elige una o varias máquinas: se crea un aviso por cada una."))
        self.clicked.connect(self._abrir)
        self._actualizar()        # las máquinas las trae cargar(sede), que llama quien lo monta

    def cargar(self, sede=None):
        """Recarga las máquinas que se pueden elegir ([sede]: id, lista o None = todas) y quita las que ya no están."""
        self._rutas = maquinas.mapa_rutas_completas()
        self._opciones = [(m, self._rutas.get(m, n)) for m, _nivel, n in maquinas.para_elegir(sede)]
        validas = {m for m, _ in self._opciones}
        self._ids = [m for m in self._ids if m in validas]
        self._actualizar()

    def ids(self):
        """Las máquinas elegidas ([] = ninguna); con el selector bloqueado, la del contador."""
        return [self._bloqueada] if self._bloqueada is not None else list(self._ids)

    def poner(self, ids):
        self._ids = list(ids)
        self._actualizar()

    def bloquear(self, maquina_id):
        """Fija la máquina del contador (None = desbloquea y recupera lo que había elegido)."""
        self._bloqueada = maquina_id
        self.setEnabled(maquina_id is None)
        self.setToolTip(tt("msg_aviso_maquina_distinta_contador",
                           "Un aviso por contador es siempre de la máquina de su contador: no se puede elegir otra.")
                        if maquina_id is not None else
                        tt("selmaq_tt", "Elige una o varias máquinas: se crea un aviso por cada una."))
        self._actualizar()

    def _abrir(self):
        dlg = DialogoElegirMaquinas(self.window(), self._opciones, set(self._ids))
        if dlg.exec():
            self._ids = dlg.marcadas()
            self._actualizar()

    def resumen(self):
        ids = self.ids()
        if not ids:
            return tt("selmaq_ninguna", "Ninguna")
        if len(ids) == 1:
            return self._rutas.get(ids[0], str(ids[0]))
        return tt("selmaq_n", "{n} máquinas").format(n=len(ids))

    def _actualizar(self):
        self.setText("🛠️ " + self.resumen())
