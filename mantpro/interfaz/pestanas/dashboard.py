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

"""Pestaña «Dashboard»: indicadores y gráficos."""

import html

from PyQt6.QtWidgets import QVBoxLayout, QHBoxLayout, QLabel, QGroupBox, QProgressBar, QPushButton
from PyQt6.QtCore import Qt

from ... import idiomas
from ...idiomas import t
from ..comun import tt
from ..dialogos.contratas import color_vencimiento, texto_vencimiento
from ..dialogos.estadisticas import DialogoEstadisticasTecnicos
from ..widgets.graficos import GraficoBarrasMensual, GraficoBarrasRanking
from ...nucleo import consumos, contratas, dashboard, usuarios

def _importe_corto(valor):
    """Importe abreviado para las barras del gráfico mensual: «850», «1,2k»."""
    if valor >= 1000:
        texto = f"{valor / 1000:.1f}k"
        return texto if idiomas.get_idioma() in ("en", "zh") else texto.replace(".", ",")
    return f"{valor:.0f}"


class PestanaDashboard:
    """Pestaña «Dashboard»: indicadores y gráficos.

    Mixin de MaintenanceApp: sus métodos usan el estado de la ventana
    principal (self.db, self.tabs...) como si estuvieran en la propia clase."""

    def init_dashboard_tab(self):
        l = QVBoxLayout()
        h_cards = QHBoxLayout()
        style_card = "QGroupBox { border-radius: 8px; margin-top: 10px; font-weight: bold; } QGroupBox::title { subcontrol-origin: margin; left: 10px; padding: 0 5px; } QLabel { font-size: 24px; font-weight: bold; }"
        self.card_avisos = QGroupBox(t("lbl_avisos_pendientes")); self.card_avisos.setStyleSheet(style_card)
        l_c1 = QVBoxLayout(); self.lbl_count_avisos = QLabel("0"); self.lbl_count_avisos.setAlignment(Qt.AlignmentFlag.AlignCenter)
        l_c1.addWidget(self.lbl_count_avisos); self.card_avisos.setLayout(l_c1); h_cards.addWidget(self.card_avisos)
        self.card_todos = QGroupBox(t("lbl_tareas_por_hacer")); self.card_todos.setStyleSheet(style_card)
        l_c2 = QVBoxLayout(); self.lbl_count_todos = QLabel("0"); self.lbl_count_todos.setAlignment(Qt.AlignmentFlag.AlignCenter)
        l_c2.addWidget(self.lbl_count_todos); self.card_todos.setLayout(l_c2); h_cards.addWidget(self.card_todos)
        self.lbl_vencidas = QLabel(); self.lbl_vencidas.setAlignment(Qt.AlignmentFlag.AlignCenter)     # oculta si no hay
        self.lbl_vencidas.hide(); l_c2.addWidget(self.lbl_vencidas)
        self.card_regs = QGroupBox(t("lbl_registros_este_mes")); self.card_regs.setStyleSheet(style_card)
        l_c3 = QVBoxLayout(); self.lbl_count_regs = QLabel("0"); self.lbl_count_regs.setAlignment(Qt.AlignmentFlag.AlignCenter)
        l_c3.addWidget(self.lbl_count_regs); self.card_regs.setLayout(l_c3); h_cards.addWidget(self.card_regs)
        style_card_pequena = "QGroupBox { border-radius: 8px; margin-top: 10px; font-weight: bold; } QGroupBox::title { subcontrol-origin: margin; left: 10px; padding: 0 5px; } QLabel { font-size: 18px; font-weight: bold; }"
        self.card_mtbf = QGroupBox(tt("lbl_mtbf_global", "MTBF medio")); self.card_mtbf.setStyleSheet(style_card_pequena)
        l_c4 = QVBoxLayout(); self.lbl_mtbf_global = QLabel("--"); self.lbl_mtbf_global.setAlignment(Qt.AlignmentFlag.AlignCenter)
        l_c4.addWidget(self.lbl_mtbf_global); self.card_mtbf.setLayout(l_c4); h_cards.addWidget(self.card_mtbf)
        self.card_mttr = QGroupBox(tt("lbl_mttr_global", "MTTR medio")); self.card_mttr.setStyleSheet(style_card_pequena)
        l_c5 = QVBoxLayout(); self.lbl_mttr_global = QLabel("--"); self.lbl_mttr_global.setAlignment(Qt.AlignmentFlag.AlignCenter)
        l_c5.addWidget(self.lbl_mttr_global); self.card_mttr.setLayout(l_c5); h_cards.addWidget(self.card_mttr)
        self.card_coste_mes = QGroupBox(tt("lbl_coste_mes", "Coste del mes")); self.card_coste_mes.setStyleSheet(style_card_pequena)
        l_c6 = QVBoxLayout(); self.lbl_coste_mes = QLabel("--"); self.lbl_coste_mes.setAlignment(Qt.AlignmentFlag.AlignCenter)
        l_c6.addWidget(self.lbl_coste_mes); self.card_coste_mes.setLayout(l_c6); h_cards.addWidget(self.card_coste_mes)
        self.card_coste_anio = QGroupBox(tt("lbl_coste_anio", "Coste del año")); self.card_coste_anio.setStyleSheet(style_card_pequena)
        l_c7 = QVBoxLayout(); self.lbl_coste_anio = QLabel("--"); self.lbl_coste_anio.setAlignment(Qt.AlignmentFlag.AlignCenter)
        l_c7.addWidget(self.lbl_coste_anio); self.card_coste_anio.setLayout(l_c7); h_cards.addWidget(self.card_coste_anio)
        l.addLayout(h_cards)
        # Documentación de contratas que vence pronto o ya ha caducado (solo administradores; oculta si no hay nada)
        self.card_contratas = QGroupBox(tt("contrata_card_title", "Documentación de contratas"))
        self.card_contratas.setStyleSheet("QGroupBox { border-radius: 8px; margin-top: 10px; font-weight: bold; } QGroupBox::title { subcontrol-origin: margin; left: 10px; padding: 0 5px; } QLabel { font-size: 12px; font-weight: normal; }")
        l_contratas = QVBoxLayout(); self.lbl_contratas = QLabel(); self.lbl_contratas.setWordWrap(True)
        self.lbl_contratas.setTextFormat(Qt.TextFormat.RichText)
        l_contratas.addWidget(self.lbl_contratas); self.card_contratas.setLayout(l_contratas)
        self.card_contratas.setVisible(False)
        l.addWidget(self.card_contratas)
        # Presupuesto del año frente a lo gastado (solo administradores; oculta si no hay ninguno)
        self.card_presupuestos = QGroupBox()
        self.card_presupuestos.setStyleSheet(self.card_contratas.styleSheet())
        l_presup = QVBoxLayout(); self.lbl_presupuestos = QLabel(); self.lbl_presupuestos.setWordWrap(True)
        self.lbl_presupuestos.setTextFormat(Qt.TextFormat.RichText)
        l_presup.addWidget(self.lbl_presupuestos); self.card_presupuestos.setLayout(l_presup)
        self.card_presupuestos.setVisible(False)
        l.addWidget(self.card_presupuestos)
        h_split = QHBoxLayout()
        v_list = QVBoxLayout()
        fila_ranking = QHBoxLayout()
        fila_ranking.addWidget(QLabel(tt("lbl_ranking_maquinas_trabajos", "Máquinas con más trabajos")))
        fila_ranking.addStretch()
        btn_tecnicos = QPushButton(tt("btn_estadisticas_tecnicos", "👥 Estadísticas por técnico"))
        btn_tecnicos.clicked.connect(lambda: DialogoEstadisticasTecnicos(self, self.db.db_name).exec())
        fila_ranking.addWidget(btn_tecnicos)
        self.btn_estadisticas_tecnicos = btn_tecnicos      # solo administradores (se actualiza al refrescar)
        self.btn_informes = QPushButton(t("btn_informes"))  # ídem
        self.btn_informes.clicked.connect(self._abrir_informes)
        fila_ranking.addWidget(self.btn_informes)
        v_list.addLayout(fila_ranking)
        self.grafico_ranking_averias = GraficoBarrasRanking(color="#c0392b"); v_list.addWidget(self.grafico_ranking_averias)
        v_list.addWidget(QLabel(tt("lbl_averias_por_mes", "Averías por mes")))
        self.grafico_averias_mes = GraficoBarrasMensual(color="#e67e22"); v_list.addWidget(self.grafico_averias_mes)
        h_split.addLayout(v_list, 80)
        v_stats = QVBoxLayout(); v_stats.addWidget(QLabel(t("lbl_distribucion")))
        self.group_stats = QGroupBox(); self.group_stats.setStyleSheet("QGroupBox { border-radius: 6px; }")
        layout_stats = QVBoxLayout(); layout_stats.setSpacing(10); layout_stats.setContentsMargins(5, 10, 5, 5)
        def crear_barra(titulo, color):
            lbl = QLabel(titulo); lbl.setStyleSheet("font-size: 12px;")
            bar = QProgressBar(); bar.setStyleSheet(f"QProgressBar {{ border-radius: 4px; text-align: center; height: 18px; font-size: 11px; }} QProgressBar::chunk {{ background-color: {color}; border-radius: 3px; }}"); bar.setValue(0)
            return lbl, bar
        self.lbl_elec, self.bar_elec = crear_barra(f"⚡ {t('tag_electrico')}", "#3daee9"); layout_stats.addWidget(self.lbl_elec); layout_stats.addWidget(self.bar_elec)
        self.lbl_mec, self.bar_mec = crear_barra(f"⚙️ {t('tag_mecanico')}", "#e67e22"); layout_stats.addWidget(self.lbl_mec); layout_stats.addWidget(self.bar_mec)
        self.lbl_prev, self.bar_prev = crear_barra(f"🛡️ {t('tag_preventivo')}", "#27ae60"); layout_stats.addWidget(self.lbl_prev); layout_stats.addWidget(self.bar_prev)
        self.lbl_urg, self.bar_urg = crear_barra(f"🚨 {t('tag_urgente')}", "#c0392b"); layout_stats.addWidget(self.lbl_urg); layout_stats.addWidget(self.bar_urg)
        layout_stats.addStretch(); self.group_stats.setLayout(layout_stats); v_stats.addWidget(self.group_stats); h_split.addLayout(v_stats, 20); l.addLayout(h_split)
        h_costes = QHBoxLayout()
        v_rank_coste = QVBoxLayout()
        self.lbl_titulo_ranking_coste = QLabel(tt("lbl_ranking_maquinas_coste", "Máquinas con más coste (año actual)"))
        v_rank_coste.addWidget(self.lbl_titulo_ranking_coste)
        self.grafico_ranking_coste = GraficoBarrasRanking(color="#8e44ad", formato_valor=self._importe_largo); v_rank_coste.addWidget(self.grafico_ranking_coste)
        h_costes.addLayout(v_rank_coste, 50)
        v_mes_coste = QVBoxLayout()
        self.lbl_titulo_coste_mes = QLabel(tt("lbl_coste_por_mes", "Coste de mantenimiento por mes"))
        v_mes_coste.addWidget(self.lbl_titulo_coste_mes)
        self.grafico_coste_mes = GraficoBarrasMensual(color="#16a085", formato_valor=_importe_corto); v_mes_coste.addWidget(self.grafico_coste_mes)
        h_costes.addLayout(v_mes_coste, 50)
        l.addLayout(h_costes); self.tab_dashboard.setLayout(l)

    @staticmethod
    def _importe_largo(valor):
        return consumos.formato_importe(valor, consumos.moneda())

    def _refrescar_costes(self, resumen):
        # Los costes (repuestos y mano de obra) solo los ve un administrador: el núcleo da None al resto
        ver = resumen is not None
        for w in (self.card_coste_mes, self.card_coste_anio, self.lbl_titulo_ranking_coste, self.grafico_ranking_coste,
                  self.lbl_titulo_coste_mes, self.grafico_coste_mes):
            w.setVisible(ver)
        if not ver:
            return
        # «≥» avisa de que a algún repuesto u hora le falta el precio y el total se queda corto
        marca = "≥ " if resumen["sin_precio"] else ""
        self.lbl_coste_mes.setText(marca + self._importe_largo(resumen["mes"]))
        self.lbl_coste_anio.setText(marca + self._importe_largo(resumen["anio"]))
        self.grafico_ranking_coste.establecer_datos(resumen["ranking"])
        self.grafico_coste_mes.establecer_datos(resumen["por_mes"])

    def _refrescar_contratas(self, maximo=6):
        """La tarjeta «Documentación de contratas»: lo que vence en los próximos días de aviso y lo ya caducado. Solo la ve
        un administrador (los datos de contratas no se piden a quien no lo es) y se oculta si no hay nada."""
        vencimientos = contratas.vencimientos() if usuarios.es_admin() else []
        self.card_contratas.setVisible(bool(vencimientos))
        if not vencimientos:
            self.lbl_contratas.setText("")
            return
        aviso = contratas.dias_aviso()
        lineas = []
        for v in vencimientos[:maximo]:
            texto = html.escape(f"{v['contrata']} — {v['titulo']}: {idiomas.formato_fecha_localizada(v['vence'])} "
                                f"({texto_vencimiento(v['dias_restantes'], aviso)})")
            color = color_vencimiento(v["dias_restantes"], aviso)
            lineas.append(f'<span style="color:{color}">{texto}</span>' if color else texto)
        if len(vencimientos) > maximo:
            lineas.append(html.escape(tt("contrata_card_mas", "…y {n} más").format(n=len(vencimientos) - maximo)))
        self.lbl_contratas.setText("<br>".join(lineas))

    def _abrir_informes(self):
        if not usuarios.es_admin(): return
        from ..dialogos.informes import DialogoInformes
        DialogoInformes(self, self.db, self.sede_filtro()).exec()

    def _refrescar_presupuestos(self, datos):
        """La tarjeta del presupuesto: el de las sedes y el de las máquinas que ya van por el 80 % o se han pasado."""
        self.card_presupuestos.setVisible(datos is not None)
        if datos is None:                    # sin presupuestos, o no es administrador
            self.lbl_presupuestos.setText("")
            return
        from ..dialogos.presupuestos import COLORES
        self.card_presupuestos.setTitle(t("pres_card_title").format(anio=datos["anio"]))
        lineas = []
        for p in datos["lineas"]:
            texto = html.escape(t("pres_card_linea").format(
                nombre=p["nombre"], gastado=("≥ " if p["sin_precio"] else "") + self._importe_largo(p["gastado"]),
                importe=self._importe_largo(p["importe"]), pct=p["porcentaje"]))
            color = COLORES.get(p["nivel"])
            lineas.append(f'<span style="color:{color}">{texto}</span>' if color else texto)
        if datos["mas"]:
            lineas.append(html.escape(t("contrata_card_mas").format(n=datos["mas"])))
        self.lbl_presupuestos.setText("<br>".join(lineas))

    def refresh_dashboard(self):
        # Los cálculos son los del núcleo (los mismos que usa MantPro Web); aquí solo se pintan
        d = dashboard.datos(self.db, usuarios.SESION_ACTUAL, sede=self.sede_filtro())
        self.btn_estadisticas_tecnicos.setVisible(usuarios.es_admin())
        self.btn_informes.setVisible(usuarios.es_admin())
        pendientes_reales = d["avisos_pendientes"]
        self.lbl_count_avisos.setText(str(pendientes_reales))
        self.lbl_count_avisos.setStyleSheet("color: #e74c3c; font-size: 32px; font-weight: bold;" if pendientes_reales > 0 else "color: #2ecc71; font-size: 32px; font-weight: bold;")
        self.lbl_count_todos.setText(str(d["por_hacer"])); self.lbl_count_todos.setStyleSheet("color: #f1c40f; font-size: 32px; font-weight: bold;")
        n = d["vencidas"]
        self.lbl_vencidas.setText(t("ord_vencidas_una") if n == 1 else t("ord_vencidas_n").format(n=n))
        rojo = "#ff8a80" if getattr(self, "_tema_actual", "oscuro") == "oscuro" else "#b00020"   # contraste con el fondo
        self.lbl_vencidas.setStyleSheet(f"color: {rojo}; font-size: 13px; font-weight: bold;")
        self.lbl_vencidas.setVisible(n > 0)
        self.lbl_count_regs.setText(str(d["registros_mes"])); self.lbl_count_regs.setStyleSheet("color: #3daee9; font-size: 32px; font-weight: bold;")
        self.grafico_ranking_averias.establecer_datos(d["ranking_trabajos"])
        self.grafico_averias_mes.establecer_datos(d["averias_por_mes"])
        self._refrescar_costes(d["costes"])
        self._refrescar_contratas()
        self._refrescar_presupuestos(d["presupuestos"])
        mtbf = d["mtbf_dias"]
        self.lbl_mtbf_global.setText(f"{mtbf:.0f} {tt('lbl_dias_abrev', 'días')}" if mtbf is not None else "--")
        mttr = d["mttr_horas"]
        self.lbl_mttr_global.setText(f"{mttr:.1f} {tt('lbl_horas_abrev', 'h')}" if mttr is not None else "--")
        for barra, tipo in zip((self.bar_elec, self.bar_mec, self.bar_prev, self.bar_urg), d["distribucion"]):
            barra.setValue(tipo["porcentaje"])
            if tipo["cantidad"] or any(x["cantidad"] for x in d["distribucion"]):
                barra.setFormat(f"{tipo['porcentaje']}% ({tipo['cantidad']})")
