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

"""Aviso temporal «N elemento(s) a la papelera · ↩ Deshacer» en la barra de estado, tras borrar un trabajo, un
pendiente o un aviso (los tres sitios lo usan), y «N foto(s) a la papelera» tras una edición que quita fotos. Dura 10 segundos; si se borra otra cosa antes, sustituye al anterior."""

from PyQt6.QtCore import QTimer
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QMessageBox, QPushButton, QWidget

from ...idiomas import t
from ..comun import tt
from ...nucleo import papelera, usuarios

SEGUNDOS = 10


def texto_confirmar(n):
    """El texto de las confirmaciones de borrado: va a la papelera y se puede recuperar unos días."""
    return tt("papelera_msg_confirmar",
              "Se moverá a la papelera: {n} elemento(s). Se puede recuperar durante {dias} días. ¿Continuar?"
              ).format(n=n, dias=papelera.dias())


def avisar_error_borrado(ventana, error=None):
    """Un borrado que ha fallado a medias (no se pudo guardar en la papelera, base bloqueada…): mensaje traducido en
    vez de dejar que la excepción llegue al manejador global. Lo que ya está en la papelera se puede restaurar."""
    if error is not None:
        print(f"Error al mover a la papelera: {error}")
    QMessageBox.warning(ventana, t("aviso"), tt(
        "papelera_err_borrado", "No se ha podido mover todo a la papelera. Lo que no se haya movido sigue donde estaba; "
        "revisa la lista e inténtalo de nuevo."))


def _quitar(ventana, aviso):
    try:
        ventana.statusBar().removeWidget(aviso)
        aviso.deleteLater()
    except RuntimeError:         # ya borrado por Qt
        pass
    if getattr(ventana, "_aviso_deshacer", None) is aviso:
        ventana._aviso_deshacer = None


def mostrar_deshacer(ventana, ids_papelera, refrescar, fotos=False):
    """Enseña el aviso con el botón «Deshacer» para las entradas [ids_papelera] recién creadas; al pulsarlo se
    restauran y se llama a [refrescar]()."""
    if not ids_papelera:
        return None
    anterior = getattr(ventana, "_aviso_deshacer", None)
    if anterior is not None:
        _quitar(ventana, anterior)
    aviso = QWidget()
    lay = QHBoxLayout(aviso)
    lay.setContentsMargins(6, 0, 6, 0)
    texto = tt("papelera_n_fotos", "🗑️ {n} foto(s) a la papelera") if fotos else \
        tt("papelera_n_a_papelera", "🗑️ {n} elemento(s) a la papelera")
    lay.addWidget(QLabel(texto.format(n=len(ids_papelera))))
    boton = QPushButton(tt("papelera_btn_deshacer", "↩ Deshacer"))
    lay.addWidget(boton)

    def deshacer():
        try:
            n, saltados = papelera.restaurar(ventana.db, usuarios.SESION_ACTUAL, ids_papelera)
        except ValueError:
            n, saltados = 0, len(ids_papelera)
        _quitar(ventana, aviso)
        ventana.statusBar().showMessage(
            tt("papelera_msg_deshecho", "↩ Recuperado: {n} elemento(s)").format(n=n) if n else
            tt("papelera_msg_no_restaurado", "No se ha podido recuperar."), 5000)
        refrescar()

    boton.clicked.connect(deshacer)
    ventana.statusBar().addPermanentWidget(aviso)       # permanente: un showMessage (p. ej. el de la búsqueda) no lo tapa
    ventana._aviso_deshacer = aviso
    reloj = QTimer(aviso)
    reloj.setSingleShot(True)
    reloj.timeout.connect(lambda: _quitar(ventana, aviso))
    reloj.start(SEGUNDOS * 1000)
    return aviso
