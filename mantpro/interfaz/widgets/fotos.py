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

"""Widgets de fotos: visor, colección, selector y zona de arrastre."""

import os
import shutil
from datetime import datetime
from PyQt6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QListWidget,
                             QMessageBox, QDialog, QAbstractItemView, QListWidgetItem, QFileDialog,
                             QSizePolicy, QTreeView, QStyle)
from PyQt6.QtCore import Qt, pyqtSignal, QDir, QSize, QUrl, QPointF, QRectF
from PyQt6.QtGui import (QIcon, QPixmap, QFileSystemModel, QDesktopServices, QImage, QPainter, QPen, QColor,
                         QPainterPath)

from ...idiomas import t
from ...nucleo.seguridad import EXTENSIONES_VIDEO, es_video, foto_valida
from ...nucleo import cifrado_ficheros
from ...nucleo.fotos import preparar_foto
from ..comun import _estilo_zona_arrastre, abrir_fichero_local, imagen_de, pixmap_de, tt

class VisorFoto(QDialog):
    """Muestra una foto a tamaño completo. Si se le pasa [rutas] (la colección
    entera), permite pasar de una a otra con los botones o las flechas."""
    def __init__(self, ruta_imagen, parent=None, rutas=None):
        super().__init__(parent)
        self.setWindowTitle(t("title_visor_imagen"))
        self.resize(900, 680)
        self.rutas = [r for r in (rutas or [ruta_imagen]) if r]
        self.indice = self.rutas.index(ruta_imagen) if ruta_imagen in self.rutas else 0
        layout = QVBoxLayout()
        self.setLayout(layout)
        self.label = QLabel()
        self.label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
        layout.addWidget(self.label, 1)
        barra = QHBoxLayout()
        self.btn_ant = QPushButton("◀"); self.btn_ant.clicked.connect(lambda: self.mover(-1))
        self.btn_sig = QPushButton("▶"); self.btn_sig.clicked.connect(lambda: self.mover(1))
        self.lbl_pos = QLabel(); self.lbl_pos.setAlignment(Qt.AlignmentFlag.AlignCenter)
        btn_cerrar = QPushButton(t("btn_cerrar"))
        btn_cerrar.clicked.connect(self.accept)
        barra.addWidget(self.btn_ant); barra.addWidget(self.lbl_pos, 1); barra.addWidget(self.btn_sig); barra.addWidget(btn_cerrar)
        layout.addLayout(barra)
        varias = len(self.rutas) > 1
        for w in (self.btn_ant, self.btn_sig, self.lbl_pos): w.setVisible(varias)
        self.cargar()

    def cargar(self):
        self.pixmap_original = pixmap_de(self.rutas[self.indice]) if self.rutas else QPixmap()
        self.lbl_pos.setText(f"{self.indice + 1} / {len(self.rutas)}")
        if self.pixmap_original.isNull():
            self.label.setPixmap(QPixmap()); self.label.setText(t("msg_error_cargar_imagen"))
        else:
            self.label.setText(""); self.actualizar_imagen()

    def mover(self, paso):
        if len(self.rutas) < 2: return
        self.indice = (self.indice + paso) % len(self.rutas)
        self.cargar()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Left: self.mover(-1)
        elif event.key() == Qt.Key.Key_Right: self.mover(1)
        else: super().keyPressEvent(event)

    def resizeEvent(self, event):
        self.actualizar_imagen()
        super().resizeEvent(event)

    def actualizar_imagen(self):
        if not self.pixmap_original.isNull() and self.label.width() > 0:
            pixmap_scaled = self.pixmap_original.scaled(
                self.label.size(), Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation
            )
            self.label.setPixmap(pixmap_scaled)


class GaleriaFotosWidget(QWidget):
    """Colección de fotos extra de un trabajo (además de la de antes y la de
    después): miniaturas en fila, añadir varias de golpe (botón o arrastrar),
    quitar la seleccionada y doble clic para verlas a tamaño completo pasando
    de una a otra. Guarda las fotos en la carpeta de fotos de la app. También
    admite vídeos (los graba el móvil): salen con un icono de reproducir y el
    doble clic los abre con el reproductor del sistema. Con [al_anadir] (ventana de avisos, modo quiosco), el
    botón «Añadir fotos» llama a esa función en vez de abrir el selector de ficheros del PC."""
    def __init__(self, carpeta_fotos, parent=None, nombres=None, al_anadir=None):
        super().__init__(parent)
        self.carpeta_fotos = carpeta_fotos
        self.setAcceptDrops(al_anadir is None)      # en el quiosco no se arrastran ficheros del PC
        v = QVBoxLayout(self); v.setContentsMargins(0, 0, 0, 0); v.setSpacing(4)
        cab = QHBoxLayout()
        self.lbl_titulo = QLabel(); cab.addWidget(self.lbl_titulo, 1)
        btn_add = QPushButton(tt("btn_anadir_fotos", "➕ Añadir fotos")); btn_add.clicked.connect((lambda _marcado=False: al_anadir()) if al_anadir else self.elegir_fotos)
        self.btn_quitar = QPushButton(tt("btn_quitar_foto_coleccion", "🗑️ Quitar"))
        self.btn_quitar.setStyleSheet("background-color: #c0392b; color: white;")
        self.btn_quitar.clicked.connect(self.quitar_seleccionadas)
        cab.addWidget(btn_add); cab.addWidget(self.btn_quitar)
        v.addLayout(cab)
        self.lista = QListWidget()
        self.lista.setViewMode(QListWidget.ViewMode.IconMode)
        self.lista.setFlow(QListWidget.Flow.LeftToRight)
        self.lista.setWrapping(False)
        self.lista.setIconSize(QSize(90, 90))
        self.lista.setFixedHeight(118)
        self.lista.setMovement(QListWidget.Movement.Static)
        self.lista.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.lista.setToolTip(tt("tt_coleccion_fotos", "Doble clic para ver a tamaño completo. Puedes arrastrar fotos aquí."))
        self.lista.itemDoubleClicked.connect(self.ver)
        self.lista.setAcceptDrops(False)
        v.addWidget(self.lista)
        self.set_nombres(nombres or [])

    def _ruta(self, nombre): return os.path.join(self.carpeta_fotos, nombre)

    def _actualizar_titulo(self):
        n = self.lista.count()
        self.lbl_titulo.setText(tt("lbl_coleccion_fotos", "Colección de fotos") + (f" ({n})" if n else ""))
        self.btn_quitar.setEnabled(n > 0)

    def set_nombres(self, nombres):
        self.lista.clear()
        for n in nombres: self._anadir_item(n)
        self._actualizar_titulo()

    def nombres(self):
        return [self.lista.item(i).data(Qt.ItemDataRole.UserRole) for i in range(self.lista.count())]

    def _anadir_item(self, nombre):
        it = QListWidgetItem()
        if es_video(nombre):
            it.setIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_MediaPlay))
            it.setText(tt("lbl_video", "Vídeo"))
            it.setData(Qt.ItemDataRole.UserRole, nombre)
            it.setToolTip(nombre)
            self.lista.addItem(it)
            return
        pix = pixmap_de(self._ruta(nombre))
        if pix.isNull(): it.setText(nombre)
        else: it.setIcon(QIcon(pix.scaled(90, 90, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)))
        it.setData(Qt.ItemDataRole.UserRole, nombre)
        it.setToolTip(nombre)
        self.lista.addItem(it)

    def anadir_nombre(self, nombre):
        """Añade a la colección un fichero que ya está en la carpeta de fotos (p. ej. subido desde el móvil)."""
        self._anadir_item(nombre)
        self._actualizar_titulo()

    def anadir_rutas(self, rutas):
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        no_validas = []                                   # un solo aviso por lote
        for i, origen in enumerate(rutas):
            if es_video(origen):
                # Mismo límite y comprobación que los que llegan del móvil.
                if not foto_valida(origen):
                    QMessageBox.warning(self, t("title_error"), tt(
                        "msg_video_no_valido", "No se puede añadir «{nombre}»: pasa de 100 MB o no es un vídeo válido."
                    ).format(nombre=os.path.basename(origen)))
                    continue
            nuevo = f"pc_galeria_{ts}_{i}{os.path.splitext(origen)[1].lower()}"
            lista = origen
            try:
                if not es_video(origen):          # las grandes se reducen y la extensión equivocada se corrige
                    carpeta = os.path.dirname(self._ruta(nuevo))
                    preparada = preparar_foto(origen, origen, carpeta_temporal=carpeta)
                    if preparada is not None:
                        lista, final = preparada
                    if preparada is None or QPixmap(lista).isNull():
                        no_validas.append(os.path.basename(origen))
                        continue
                    nuevo = f"pc_galeria_{ts}_{i}{os.path.splitext(final)[1].lower()}"
                cifrado_ficheros.importar(lista, self._ruta(nuevo))
                self._anadir_item(nuevo)
            except Exception as e:
                QMessageBox.critical(self, t("title_error"), str(e))
            finally:
                if lista != origen:
                    os.remove(lista)
        if no_validas:
            QMessageBox.warning(self, t("title_error"), t("msg_no_imagen_valida") + "\n\n"
                                + t("lbl_error_foto").format(nombre=", ".join(no_validas)))
        self._actualizar_titulo()

    def elegir_fotos(self):
        dlg = QFileDialog(self, tt("btn_anadir_fotos", "➕ Añadir fotos"))
        dlg.setFileMode(QFileDialog.FileMode.ExistingFiles)
        videos = " ".join(f"*{e}" for e in sorted(EXTENSIONES_VIDEO))
        dlg.setNameFilters([tt("filtro_imagenes_videos", "Imágenes y vídeos") + f" (*.png *.jpg *.jpeg *.bmp *.gif *.webp {videos})",
                            tt("filtro_imagenes", "Imágenes") + " (*.png *.jpg *.jpeg *.bmp *.gif *.webp)",
                            tt("filtro_videos", "Vídeos") + f" ({videos})"])
        dlg.setOption(QFileDialog.Option.DontUseNativeDialog, True)
        dlg.setDirectory(QDir.homePath())
        dlg.setLabelText(QFileDialog.DialogLabel.Accept, t("btn_elegir_foto"))
        dlg.setLabelText(QFileDialog.DialogLabel.Reject, t("btn_cancelar"))
        if dlg.exec(): self.anadir_rutas(dlg.selectedFiles())

    def quitar_seleccionadas(self):
        for it in self.lista.selectedItems() or ([self.lista.currentItem()] if self.lista.currentItem() else []):
            self.lista.takeItem(self.lista.row(it))
        self._actualizar_titulo()

    def ver(self, item):
        nombre = item.data(Qt.ItemDataRole.UserRole)
        if es_video(nombre):
            if not os.path.exists(self._ruta(nombre)):
                QMessageBox.information(self, tt("lbl_video", "Vídeo"), tt(
                    "msg_video_no_en_pc", "Este vídeo todavía no está en este PC (llegará al sincronizar)."))
                return
            abrir_fichero_local(self._ruta(nombre))
            return
        # El visor solo pasa de una foto a otra (los vídeos se abren aparte).
        rutas = [self._ruta(n) for n in self.nombres() if not es_video(n)]
        VisorFoto(self._ruta(nombre), self, rutas=rutas).exec()

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls(): e.acceptProposedAction()
    def dropEvent(self, e):
        self.anadir_rutas([u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()])


class DialogoSelectorFoto(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(t("title_visor_manual"))
        self.resize(1100, 600)
        self.ruta_seleccionada = None

        layout = QHBoxLayout()
        self.setLayout(layout)

        self.model = QFileSystemModel()
        ruta_inicial = QDir.homePath()
        self.model.setRootPath(ruta_inicial)
        self.model.setNameFilters(["*.png", "*.jpg", "*.jpeg", "*.bmp", "*.gif"])
        self.model.setNameFilterDisables(False)

        self.tree = QTreeView()
        self.tree.setModel(self.model)
        self.tree.setRootIndex(self.model.index(ruta_inicial))
        self.tree.setColumnWidth(0, 400)
        self.tree.hideColumn(1); self.tree.hideColumn(2); self.tree.hideColumn(3)
        self.tree.setHeaderHidden(True)
        self.tree.setAlternatingRowColors(True)

        self.tree.clicked.connect(self.on_click)
        self.tree.doubleClicked.connect(self.on_double_click)

        right_layout = QVBoxLayout()
        self.preview_lbl = QLabel(t("lbl_seleccionar_archivo"))
        self.preview_lbl.setFixedWidth(500)
        self.preview_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview_lbl.setStyleSheet(_estilo_zona_arrastre())

        btn_ok = QPushButton(t("btn_elegir_foto"))
        btn_ok.setMinimumHeight(45)
        btn_ok.setStyleSheet("background-color: #2980b9; color: white; font-weight: bold;")
        btn_ok.clicked.connect(self.accept)

        btn_cancel = QPushButton(t("btn_cancelar"))
        btn_cancel.clicked.connect(self.reject)

        right_layout.addWidget(self.preview_lbl)
        right_layout.addWidget(btn_ok)
        right_layout.addWidget(btn_cancel)

        layout.addWidget(self.tree, 1)
        layout.addLayout(right_layout, 0)

    def on_click(self, index):
        path = self.model.filePath(index)
        if os.path.isfile(path):
            self.mostrar_preview(path)
            self.ruta_seleccionada = path
        else:
            self.ruta_seleccionada = None
            self.preview_lbl.setText(t("msg_es_carpeta"))
            self.preview_lbl.setPixmap(QPixmap())

    def on_double_click(self, index):
        path = self.model.filePath(index)
        if os.path.isfile(path):
            self.ruta_seleccionada = path
            self.accept()

    def mostrar_preview(self, path):
        pix = pixmap_de(path)          # descifra si la foto está cifrada
        if not pix.isNull():
            self.preview_lbl.setPixmap(pix.scaled(
                self.preview_lbl.size(), Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation
            ))
        else:
            self.preview_lbl.setText(t("msg_no_imagen_valida"))

    def selectedFiles(self):
        if self.ruta_seleccionada: return [self.ruta_seleccionada]
        return []


class LabelArrastrable(QLabel):
    archivo_soltado = pyqtSignal(str)
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAcceptDrops(True)
        self.setText(t("lbl_arrastra_foto"))
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setStyleSheet(_estilo_zona_arrastre())
    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls(): self.setStyleSheet(_estilo_zona_arrastre(activo=True)); event.accept()
        else: event.ignore()
    def dragLeaveEvent(self, event): self.setStyleSheet(_estilo_zona_arrastre())
    def dropEvent(self, event):
        urls = event.mimeData().urls()
        if urls:
            ruta = urls[0].toLocalFile()
            if ruta.lower().endswith(('.png', '.jpg', '.jpeg', '.bmp', '.gif')): self.archivo_soltado.emit(ruta)
            else: self.setText(t("lbl_formato_invalido")); self.setStyleSheet("border: 2px dashed red; color: red;")


class VistaPreviaFoto(QLabel):
    """Miniatura de una foto que se ajusta al tamaño disponible (sin deformarla) y, al
    pulsarla, la abre en grande con VisorFoto. Sin foto, muestra «Sin foto»."""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
        self.setMinimumSize(80, 60)
        self.ruta = ""
        self.pixmap_original = QPixmap()
        self.mostrar("")

    def mostrar(self, ruta):
        """Carga la foto de [ruta] (vacía o inexistente: «Sin foto»)."""
        self.ruta = ruta if ruta and os.path.isfile(ruta) else ""
        self.pixmap_original = pixmap_de(self.ruta) if self.ruta else QPixmap()
        if self.pixmap_original.isNull():
            self.ruta = ""
            self.setPixmap(QPixmap()); self.setText(tt("lbl_sin_foto", "Sin foto"))
            self.setCursor(Qt.CursorShape.ArrowCursor)
        else:
            self.setText(""); self.setCursor(Qt.CursorShape.PointingHandCursor)
            self._escalar()

    def _escalar(self):
        if not self.pixmap_original.isNull() and self.width() > 0 and self.height() > 0:
            self.setPixmap(self.pixmap_original.scaled(self.size(), Qt.AspectRatioMode.KeepAspectRatio,
                                                       Qt.TransformationMode.SmoothTransformation))

    def resizeEvent(self, event):
        self._escalar()
        super().resizeEvent(event)

    def mousePressEvent(self, event):
        if self.ruta and event.button() == Qt.MouseButton.LeftButton:
            VisorFoto(self.ruta, self.window()).exec()
        else:
            super().mousePressEvent(event)


# --- Dibujar sobre una foto ------------------------------------------------------------------------------------------

FOTO_LADO_MAX = 1920        # igual que en las apps móviles
FOTO_CALIDAD_DIBUJADA = 75  # JPEG; algo más alta que la de la cámara para que los trazos se vean nítidos


class _LienzoDibujo(QWidget):
    """La foto, ajustada al hueco, con trazos a mano alzada en rojo. Los trazos se guardan en coordenadas de la
    foto (no de la pantalla), para que no se muevan al cambiar el tamaño de la ventana."""
    def __init__(self, imagen, parent=None):
        super().__init__(parent)
        self.imagen = imagen
        self.trazos = []
        self.setMinimumSize(400, 300)
        self.setCursor(Qt.CursorShape.CrossCursor)
        # Grosor proporcional a la foto: se ve igual en una foto pequeña que en una grande.
        self.grosor = max(3.0, max(imagen.width(), imagen.height()) / 300)

    def _rect(self):
        tam = self.imagen.size().scaled(self.size(), Qt.AspectRatioMode.KeepAspectRatio)
        return QRectF((self.width() - tam.width()) / 2, (self.height() - tam.height()) / 2, tam.width(), tam.height())

    def _a_foto(self, pos):
        r = self._rect()
        if r.width() <= 0 or not r.contains(pos): return None
        escala = self.imagen.width() / r.width()
        return QPointF((pos.x() - r.x()) * escala, (pos.y() - r.y()) * escala)

    def mousePressEvent(self, e):
        p = self._a_foto(e.position()) if e.button() == Qt.MouseButton.LeftButton else None
        if p is not None:
            self.trazos.append([p]); self.update()

    def mouseMoveEvent(self, e):
        if not self.trazos or not (e.buttons() & Qt.MouseButton.LeftButton): return
        p = self._a_foto(e.position())
        if p is not None:
            self.trazos[-1].append(p); self.update()

    def deshacer(self):
        if self.trazos: self.trazos.pop(); self.update()

    def borrar(self):
        self.trazos.clear(); self.update()

    @staticmethod
    def _pintar_trazos(pintor, trazos, grosor, escala=1.0):
        pintor.setRenderHint(QPainter.RenderHint.Antialiasing)
        pintor.setPen(QPen(QColor("red"), grosor * escala, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                           Qt.PenJoinStyle.RoundJoin))
        for trazo in trazos:
            if len(trazo) == 1:
                pintor.drawPoint(trazo[0] * escala)
                continue
            camino = QPainterPath(trazo[0] * escala)
            for p in trazo[1:]: camino.lineTo(p * escala)
            pintor.drawPath(camino)

    def paintEvent(self, _):
        pintor = QPainter(self)
        r = self._rect()
        pintor.drawImage(r, self.imagen)
        pintor.translate(r.x(), r.y())
        self._pintar_trazos(pintor, self.trazos, self.grosor, r.width() / self.imagen.width())
        pintor.end()

    def resultado(self):
        """La foto con los trazos, reducida a FOTO_LADO_MAX por el lado largo si hace falta."""
        img = self.imagen.convertToFormat(QImage.Format.Format_RGB32)
        if max(img.width(), img.height()) > FOTO_LADO_MAX:
            img = img.scaled(FOTO_LADO_MAX, FOTO_LADO_MAX, Qt.AspectRatioMode.KeepAspectRatio,
                             Qt.TransformationMode.SmoothTransformation)
        pintor = QPainter(img)
        self._pintar_trazos(pintor, self.trazos, self.grosor, img.width() / self.imagen.width())
        pintor.end()
        return img


class DialogoDibujarFoto(QDialog):
    """Dibujar a mano alzada sobre una foto. Al guardar deja una foto NUEVA (JPEG en una carpeta temporal) en
    [ruta_resultado]; la original no se toca."""
    def __init__(self, ruta, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tt("title_dibujar_foto", "Dibujar sobre la foto"))
        self.resize(1000, 760)
        self.ruta_resultado = None
        l = QVBoxLayout(self)
        ayuda = QLabel(tt("lbl_dibujar_ayuda", "Dibuja con el ratón sobre la foto. Al guardar se añade como una foto nueva; si sustituye a la original en su sitio, la original queda en la papelera."))
        ayuda.setWordWrap(True); l.addWidget(ayuda)
        self.lienzo = _LienzoDibujo(imagen_de(ruta), self)
        l.addWidget(self.lienzo, 1)
        barra = QHBoxLayout()
        btn_deshacer = QPushButton(tt("btn_deshacer", "↩ Deshacer")); btn_deshacer.clicked.connect(self.lienzo.deshacer)
        btn_borrar = QPushButton(tt("btn_borrar_dibujo", "Borrar dibujo")); btn_borrar.clicked.connect(self.lienzo.borrar)
        btn_cancelar = QPushButton(tt("btn_cancelar", "Cancelar")); btn_cancelar.clicked.connect(self.reject)
        btn_guardar = QPushButton(tt("btn_guardar", "Guardar")); btn_guardar.setDefault(True); btn_guardar.clicked.connect(self._guardar)
        for b in (btn_deshacer, btn_borrar): barra.addWidget(b)
        barra.addStretch()
        for b in (btn_cancelar, btn_guardar): barra.addWidget(b)
        l.addLayout(barra)

    def _guardar(self):
        if not self.lienzo.trazos:      # sin dibujar nada no hay foto nueva que guardar
            self.reject(); return
        carpeta = cifrado_ficheros.carpeta_temporal_privada()      # 0o700 y se borra al salir (atexit)
        ruta = os.path.join(carpeta, f"dibujo_{datetime.now().strftime('%Y%m%d_%H%M%S')}.jpg")
        if not self.lienzo.resultado().save(ruta, "JPG", FOTO_CALIDAD_DIBUJADA):
            QMessageBox.critical(self, t("title_error"), t("msg_error_cargar_imagen")); return
        try: os.chmod(ruta, 0o600)      # carpeta temporal privada y foto sin cifrar solo legible por el usuario
        except OSError: pass
        self.ruta_resultado = ruta
        self.accept()


def dibujar_sobre_foto(parent, ruta):
    """Abre el editor sobre [ruta]. Devuelve la ruta de la foto nueva (JPEG temporal) o None si se cancela, no se
    dibuja nada o la foto no se puede abrir."""
    if not ruta or not os.path.isfile(ruta) or imagen_de(ruta).isNull():
        QMessageBox.warning(parent, t("title_error"), t("msg_error_cargar_imagen"))
        return None
    dlg = DialogoDibujarFoto(ruta, parent)
    return dlg.ruta_resultado if dlg.exec() == QDialog.DialogCode.Accepted else None


def dibujar_y_usar(parent, carpeta_fotos, foto, usar):
    """Botón «Dibujar» de una zona de foto: abre el editor sobre [foto] (nombre dentro de [carpeta_fotos] o ruta
    completa) y pasa la foto dibujada a [usar], la misma función que recibe una foto arrastrada a esa zona, para
    que se guarde y se sincronice como cualquier foto nueva."""
    if not foto:
        QMessageBox.information(parent, tt("title_dibujar_foto", "Dibujar sobre la foto"),
                                tt("msg_dibujar_sin_foto", "Primero añade una foto para poder dibujar sobre ella."))
        return
    nueva = dibujar_sobre_foto(parent, os.path.join(carpeta_fotos or "", foto))
    if nueva:
        usar(nueva)
