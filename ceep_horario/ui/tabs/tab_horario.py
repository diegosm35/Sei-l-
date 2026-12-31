"""Aba 4: Geração Inteligente do Horário, Sugestões de Conflitos, Grade Interativa e Exportação."""

from __future__ import annotations

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSplitter,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ceep_horario.constants import DIA_NOME
from ceep_horario.database import Database
from ceep_horario.export.excel_exporter import exportar_csv, exportar_excel
from ceep_horario.export.pdf_exporter import exportar_pdf_completo
from ceep_horario.models import (
    HorarioSlot,
    Professor,
    ResultadoGeracao,
    SugestaoConflito,
    Turma,
    TurmaDisciplina,
    Turno,
)
from ceep_horario.solver.engine import GeradorHorario
from ceep_horario.solver.validator import validar_horario, validar_troca_manual
from ceep_horario.ui.widgets.schedule_grid import ScheduleGridWidget


class SolverWorker(QThread):
    """Executa o motor OR-Tools CP-SAT em thread separada sem travar a interface."""

    finished_result = Signal(object)

    def __init__(
        self,
        turnos: list[Turno],
        professores: list[Professor],
        turmas: list[Turma],
        disciplinas: list[TurmaDisciplina],
        turno_filtro_id: int | None,
        tempo_limite: float,
        slots_fixos: list[HorarioSlot],
    ) -> None:
        super().__init__()
        self._turnos = turnos
        self._professores = professores
        self._turmas = turmas
        self._disciplinas = disciplinas
        self._turno_filtro_id = turno_filtro_id
        self._tempo_limite = tempo_limite
        self._slots_fixos = slots_fixos

    def run(self) -> None:
        gerador = GeradorHorario(tempo_limite_segundos=self._tempo_limite)
        resultado = gerador.gerar(
            turnos=self._turnos,
            professores=self._professores,
            turmas=self._turmas,
            disciplinas=self._disciplinas,
            turno_filtro_id=self._turno_filtro_id,
            slots_fixos=self._slots_fixos,
        )
        self.finished_result.emit(resultado)


class TabHorario(QWidget):
    """Aba final: geração sem choques, diagnóstico de conflitos, grade visual e exportação."""

    data_changed = Signal()

    def __init__(self, db: Database, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.db = db
        self._worker: SolverWorker | None = None
        self._ultimo_resultado: ResultadoGeracao | None = None
        self._turnos_map: dict[int, Turno] = {}
        self._profs_map: dict[int, Professor] = {}
        self._turmas_map: dict[int, Turma] = {}
        self._discs_map: dict[int, TurmaDisciplina] = {}
        self._slots_cache: list[HorarioSlot] = []

        self._build_ui()
        self.refresh()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(14, 14, 14, 14)
        root.setSpacing(10)

        # --------------------------------------------------------------
        # BARRA SUPERIOR DE CONTROLE DO MOTOR
        # --------------------------------------------------------------
        card_ctrl = QFrame()
        card_ctrl.setObjectName("Card")
        cc_lay = QVBoxLayout(card_ctrl)
        cc_lay.setContentsMargins(14, 12, 14, 12)
        cc_lay.setSpacing(10)

        row_gen = QHBoxLayout()
        row_gen.setSpacing(10)

        row_gen.addWidget(QLabel("Escopo:"))
        self.cmb_escopo = QComboBox()
        self.cmb_escopo.setMinimumWidth(190)
        row_gen.addWidget(self.cmb_escopo)

        row_gen.addWidget(QLabel("Tempo máx. busca:"))
        self.cmb_tempo = QComboBox()
        self.cmb_tempo.addItem("Rápido (6s)", 6.0)
        self.cmb_tempo.addItem("Equilibrado (12s)", 12.0)
        self.cmb_tempo.addItem("Profundo (25s)", 25.0)
        self.cmb_tempo.setCurrentIndex(1)
        row_gen.addWidget(self.cmb_tempo)

        self.chk_manter_fixos = QCheckBox("Manter aulas fixadas")
        self.chk_manter_fixos.setChecked(True)
        row_gen.addWidget(self.chk_manter_fixos)

        row_gen.addStretch()

        self.btn_gerar = QPushButton("Gerar Horário Sem Choques")
        self.btn_gerar.setObjectName("GenerateBtn")
        self.btn_gerar.clicked.connect(self._start_generation)
        row_gen.addWidget(self.btn_gerar)
        cc_lay.addLayout(row_gen)

        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        self.progress.setVisible(False)
        self.progress.setFormat("Otimizando horário sem choques e maximizando aulas geminadas...")
        cc_lay.addWidget(self.progress)

        # KPIs
        kpi_row = QHBoxLayout()
        kpi_row.setSpacing(10)
        self.kpi_choques = self._make_kpi_card("Status de Choques", "Aguardando", "#64748B")
        self.kpi_alocadas = self._make_kpi_card("Aulas Alocadas", "0 / 0", "#2563EB")
        self.kpi_geminacao = self._make_kpi_card("Aulas Geminadas", "—", "#059669")
        self.kpi_ranking = self._make_kpi_card("Preferências (Ranking)", "—", "#0891B2")
        self.kpi_janelas = self._make_kpi_card("Janelas de Professores", "—", "#7C3AED")
        for card_k in (self.kpi_choques, self.kpi_alocadas, self.kpi_geminacao, self.kpi_ranking, self.kpi_janelas):
            kpi_row.addWidget(card_k, 1)
        cc_lay.addLayout(kpi_row)

        self.lbl_status_msg = QLabel("Clique em 'Gerar Horário Sem Choques' para montar a grade automaticamente.")
        self.lbl_status_msg.setObjectName("SubTitle")
        self.lbl_status_msg.setWordWrap(True)
        cc_lay.addWidget(self.lbl_status_msg)

        root.addWidget(card_ctrl)

        # --------------------------------------------------------------
        # SPLITTER PRINCIPAL: GRADE INTERATIVA + PAINEL DE SUGESTÕES
        # --------------------------------------------------------------
        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.splitter.setHandleWidth(10)

        # ESQUERDA: VISUALIZADOR DE GRADE + EXPORTAÇÃO
        card_grid = QFrame()
        card_grid.setObjectName("Card")
        glay = QVBoxLayout(card_grid)
        glay.setContentsMargins(14, 12, 14, 12)
        glay.setSpacing(8)

        bar_view = QHBoxLayout()
        bar_view.setSpacing(8)
        bar_view.addWidget(QLabel("Visualizar:"))
        self.cmb_modo_vis = QComboBox()
        self.cmb_modo_vis.addItem("Por Turma", "turma")
        self.cmb_modo_vis.addItem("Por Professor", "professor")
        self.cmb_modo_vis.addItem("Visão Geral do Turno", "turno")
        self.cmb_modo_vis.setMinimumWidth(160)
        self.cmb_modo_vis.currentIndexChanged.connect(self._on_view_mode_changed)
        bar_view.addWidget(self.cmb_modo_vis)

        self.cmb_item_vis = QComboBox()
        self.cmb_item_vis.setMinimumWidth(240)
        self.cmb_item_vis.currentIndexChanged.connect(self._render_current_view)
        bar_view.addWidget(self.cmb_item_vis, 1)

        self.cmb_turno_prof = QComboBox()
        self.cmb_turno_prof.setMinimumWidth(150)
        self.cmb_turno_prof.setVisible(False)
        self.cmb_turno_prof.currentIndexChanged.connect(self._render_current_view)
        bar_view.addWidget(self.cmb_turno_prof)
        glay.addLayout(bar_view)

        bar_exp = QHBoxLayout()
        bar_exp.setSpacing(8)
        lbl_exp = QLabel("Exportar horário:")
        lbl_exp.setObjectName("SubTitle")
        bar_exp.addWidget(lbl_exp)
        btn_pdf_atual = QPushButton("PDF (Visão Atual)")
        btn_pdf_atual.clicked.connect(lambda: self._export_pdf(completo=False))
        btn_pdf_all = QPushButton("PDF Completo (Escola)")
        btn_pdf_all.setObjectName("PrimaryBtn")
        btn_pdf_all.clicked.connect(lambda: self._export_pdf(completo=True))
        btn_xlsx = QPushButton("Excel (.xlsx)")
        btn_xlsx.clicked.connect(self._export_excel)
        btn_csv = QPushButton("CSV")
        btn_csv.clicked.connect(self._export_csv)
        bar_exp.addWidget(btn_pdf_atual)
        bar_exp.addWidget(btn_pdf_all)
        bar_exp.addWidget(btn_xlsx)
        bar_exp.addWidget(btn_csv)
        bar_exp.addStretch()
        glay.addLayout(bar_exp)

        self.stack_view = QStackedWidget()
        self.schedule_grid = ScheduleGridWidget()
        self.schedule_grid.swap_requested.connect(self._on_manual_swap)
        self.schedule_grid.toggle_lock_requested.connect(self._on_toggle_lock)
        self.stack_view.addWidget(self.schedule_grid)

        self.tbl_geral = QTableWidget()
        self.tbl_geral.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.tbl_geral.verticalHeader().setVisible(False)
        self.tbl_geral.setAlternatingRowColors(True)
        self.stack_view.addWidget(self.tbl_geral)

        glay.addWidget(self.stack_view, 1)
        self.splitter.addWidget(card_grid)

        # DIREITA: PAINEL DE CONFLITOS E SUGESTÕES DE RESOLUÇÃO
        self.card_sug = QFrame()
        self.card_sug.setObjectName("Card")
        slay = QVBoxLayout(self.card_sug)
        slay.setContentsMargins(14, 12, 14, 12)
        slay.setSpacing(8)

        lbl_s_title = QLabel("Diagnóstico e Sugestões")
        lbl_s_title.setObjectName("SectionTitle")
        slay.addWidget(lbl_s_title)

        self.sug_scroll = QScrollArea()
        self.sug_scroll.setWidgetResizable(True)
        self.sug_scroll.setStyleSheet("QScrollArea { border: none; background: transparent; }")
        self.sug_container = QWidget()
        self.sug_layout = QVBoxLayout(self.sug_container)
        self.sug_layout.setContentsMargins(0, 0, 4, 0)
        self.sug_layout.setSpacing(8)
        self.sug_layout.addStretch()
        self.sug_scroll.setWidget(self.sug_container)
        slay.addWidget(self.sug_scroll, 1)

        self.splitter.addWidget(self.card_sug)
        self.splitter.setSizes([780, 340])

        root.addWidget(self.splitter, 1)

    def _make_kpi_card(self, titulo: str, valor: str, accent: str) -> QFrame:
        f = QFrame()
        f.setStyleSheet(
            f"QFrame {{ background: #F8FAFC; border: 1px solid #E2E8F0; border-left: 4px solid {accent}; "
            f"border-radius: 8px; }}"
        )
        lay = QVBoxLayout(f)
        lay.setContentsMargins(10, 7, 10, 7)
        lay.setSpacing(2)
        lt = QLabel(titulo)
        lt.setStyleSheet("font-size: 8.5pt; color: #475569; font-weight: 600; border: none; background: transparent;")
        lv = QLabel(valor)
        lv.setObjectName("kpiValue")
        lv.setStyleSheet(f"font-size: 12pt; color: {accent}; font-weight: 700; border: none; background: transparent;")
        lay.addWidget(lt)
        lay.addWidget(lv)
        return f

    @staticmethod
    def _set_kpi(card: QFrame, valor: str, accent: str) -> None:
        card.setStyleSheet(
            f"QFrame {{ background: #F8FAFC; border: 1px solid #E2E8F0; border-left: 4px solid {accent}; "
            f"border-radius: 8px; }}"
        )
        lv = card.findChild(QLabel, "kpiValue")
        if lv:
            lv.setText(valor)
            lv.setStyleSheet(f"font-size: 12pt; color: {accent}; font-weight: 700; border: none; background: transparent;")

    # ------------------------------------------------------------------
    # REFRESH
    # ------------------------------------------------------------------
    def refresh(self) -> None:
        turnos = self.db.list_turnos(only_active=True)
        profs = self.db.list_professores()
        turmas = self.db.list_turmas()
        discs = self.db.list_disciplinas()

        self._turnos_map = {t.id: t for t in turnos if t.id is not None}
        self._profs_map = {p.id: p for p in profs if p.id is not None}
        self._turmas_map = {tm.id: tm for tm in turmas if tm.id is not None and tm.turno_id in self._turnos_map}
        self._discs_map = {d.id: d for d in discs if d.id is not None and d.turma_id in self._turmas_map}
        self._slots_cache = self.db.list_horario()

        prev_esc = self.cmb_escopo.currentData()
        self.cmb_escopo.clear()
        self.cmb_escopo.addItem("Todos os Turnos Ativos", None)
        for t in turnos:
            self.cmb_escopo.addItem(f"Somente Turno {t.nome}", t.id)
        if prev_esc is not None:
            idx = self.cmb_escopo.findData(prev_esc)
            if idx >= 0:
                self.cmb_escopo.setCurrentIndex(idx)

        self._on_view_mode_changed()
        self._refresh_kpis_from_cache()

    def _refresh_kpis_from_cache(self) -> None:
        if not self._slots_cache:
            self._set_kpi(self.kpi_choques, "Sem horário", "#64748B")
            total_esp = sum(d.aulas_semanais for d in self._discs_map.values())
            self._set_kpi(self.kpi_alocadas, f"0 / {total_esp}", "#2563EB")
            self._set_kpi(self.kpi_geminacao, "—", "#059669")
            self._set_kpi(self.kpi_ranking, "—", "#0891B2")
            self._set_kpi(self.kpi_janelas, "—", "#7C3AED")
            if self._ultimo_resultado is None:
                self._render_sugestoes([], [])
            return

        erros, q = validar_horario(
            self._slots_cache,
            list(self._turnos_map.values()),
            list(self._profs_map.values()),
            list(self._turmas_map.values()),
            list(self._discs_map.values()),
        )
        if erros:
            self._set_kpi(self.kpi_choques, f"{len(erros)} CHOQUE(S)", "#DC2626")
        elif q.total_aulas_alocadas < q.total_aulas_esperadas:
            self._set_kpi(self.kpi_choques, "PARCIAL (0 Choques)", "#D97706")
        else:
            self._set_kpi(self.kpi_choques, "0 CHOQUES", "#059669")

        cor_aloc = "#059669" if q.total_aulas_alocadas == q.total_aulas_esperadas else "#D97706"
        self._set_kpi(self.kpi_alocadas, f"{q.total_aulas_alocadas} / {q.total_aulas_esperadas}", cor_aloc)
        self._set_kpi(
            self.kpi_geminacao,
            f"{q.percentual_geminacao:.1f}% ({q.pares_geminados_alcancados}/{q.pares_geminados_possiveis})",
            "#2563EB",
        )
        if q.total_aulas_com_preferencia > 0:
            self._set_kpi(
                self.kpi_ranking,
                f"{q.percentual_preferencias_atendidas:.1f}% ({q.aulas_em_horario_preferencial}/{q.total_aulas_com_preferencia})",
                "#0891B2",
            )
        else:
            self._set_kpi(self.kpi_ranking, "Ranking 1–150 ativo", "#0891B2")
        self._set_kpi(self.kpi_janelas, f"{q.total_janelas_professores} janela(s)", "#7C3AED")

    # ------------------------------------------------------------------
    # GERAÇÃO ASSÍNCRONA CP-SAT
    # ------------------------------------------------------------------
    def _start_generation(self) -> None:
        if self._worker is not None and self._worker.isRunning():
            return

        turnos = list(self._turnos_map.values())
        profs = list(self._profs_map.values())
        turmas = list(self._turmas_map.values())
        discs = list(self._discs_map.values())
        turno_filtro = self.cmb_escopo.currentData()
        tempo = float(self.cmb_tempo.currentData() or 12.0)
        fixos = [s for s in self._slots_cache if s.fixo] if self.chk_manter_fixos.isChecked() else []

        self.btn_gerar.setEnabled(False)
        self.progress.setVisible(True)
        self.lbl_status_msg.setText("Executando motor CP-SAT (garantia matemática de zero choques e máxima geminação)...")

        self._worker = SolverWorker(
            turnos=turnos,
            professores=profs,
            turmas=turmas,
            disciplinas=discs,
            turno_filtro_id=turno_filtro,
            tempo_limite=tempo,
            slots_fixos=fixos,
        )
        self._worker.finished_result.connect(self._on_generation_finished)
        self._worker.start()

    def _on_generation_finished(self, resultado: ResultadoGeracao) -> None:
        self.btn_gerar.setEnabled(True)
        self.progress.setVisible(False)
        self._ultimo_resultado = resultado

        turno_filtro = self.cmb_escopo.currentData()
        turno_ids = [int(turno_filtro)] if turno_filtro is not None else None
        self.db.replace_horario(resultado.slots, turno_ids=turno_ids)
        self._slots_cache = self.db.list_horario()

        self.lbl_status_msg.setText(resultado.mensagem)
        self._refresh_kpis_from_cache()
        self._render_sugestoes(resultado.sugestoes, resultado.aulas_nao_alocadas)
        self._render_current_view()
        self.data_changed.emit()

        if resultado.sugestoes or resultado.aulas_nao_alocadas:
            self.splitter.setSizes([720, 390])

    # ------------------------------------------------------------------
    # PAINEL DE SUGESTÕES E CONFLITOS
    # ------------------------------------------------------------------
    def _render_sugestoes(self, sugestoes: list[SugestaoConflito], nao_alocadas: list[dict]) -> None:
        while self.sug_layout.count():
            item = self.sug_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        if not sugestoes and not nao_alocadas:
            ok_box = QFrame()
            ok_box.setStyleSheet(
                "QFrame { background: #ECFDF5; border: 1px solid #A7F3D0; border-radius: 8px; }"
            )
            ol = QVBoxLayout(ok_box)
            ol.setContentsMargins(12, 10, 12, 10)
            lt = QLabel("● Nenhum conflito detectado")
            lt.setStyleSheet("font-weight: 700; color: #065F46; border: none; background: transparent;")
            ld = QLabel(
                "Quando houver choques ou inviabilidades na geração, o CEEP Horário exibirá aqui o diagnóstico "
                "exato e sugestões práticas (dias a liberar ou professores candidatos)."
            )
            ld.setWordWrap(True)
            ld.setStyleSheet("color: #047857; font-size: 9pt; border: none; background: transparent;")
            ol.addWidget(lt)
            ol.addWidget(ld)
            self.sug_layout.addWidget(ok_box)
            self.sug_layout.addStretch()
            return

        if nao_alocadas:
            pend_box = QFrame()
            pend_box.setStyleSheet(
                "QFrame { background: #FEF2F2; border: 1px solid #FECACA; border-radius: 8px; }"
            )
            pl = QVBoxLayout(pend_box)
            pl.setContentsMargins(10, 8, 10, 8)
            pl.setSpacing(4)
            pt = QLabel(f"Aulas Pendentes ({sum(i['aulas_faltando'] for i in nao_alocadas)} aula(s))")
            pt.setStyleSheet("font-weight: 700; color: #991B1B; border: none; background: transparent;")
            pl.addWidget(pt)
            for item in nao_alocadas:
                lbl = QLabel(
                    f"• {item['turma']} — {item['disciplina']} (Prof. {item['professor']}): "
                    f"faltam {item['aulas_faltando']} de {item['aulas_esperadas']} aula(s)"
                )
                lbl.setWordWrap(True)
                lbl.setStyleSheet("font-size: 8.5pt; color: #7F1D1D; border: none; background: transparent;")
                pl.addWidget(lbl)
            self.sug_layout.addWidget(pend_box)

        palette = {
            "critico": ("#FEF2F2", "#FCA5A5", "#991B1B", "CRÍTICO"),
            "sugestao": ("#EFF6FF", "#93C5FD", "#1E40AF", "SUGESTÃO"),
            "aviso": ("#FFFBEB", "#FCD34D", "#92400E", "AVISO"),
        }
        for s in sugestoes:
            bg, bd, fg, tag = palette.get(s.severidade, palette["sugestao"])
            card = QFrame()
            card.setStyleSheet(
                f"QFrame {{ background: {bg}; border: 1px solid {bd}; border-left: 4px solid {fg}; border-radius: 8px; }}"
            )
            cl = QVBoxLayout(card)
            cl.setContentsMargins(10, 8, 10, 8)
            cl.setSpacing(4)

            lt = QLabel(f"[{tag}] {s.titulo}")
            lt.setWordWrap(True)
            lt.setStyleSheet(f"font-weight: 700; font-size: 9.5pt; color: {fg}; border: none; background: transparent;")
            cl.addWidget(lt)

            ld = QLabel(s.descricao)
            ld.setWordWrap(True)
            ld.setStyleSheet("font-size: 8.8pt; color: #334155; border: none; background: transparent;")
            cl.addWidget(ld)

            la = QLabel(f"Como resolver: {s.acao_recomendada}")
            la.setWordWrap(True)
            la.setStyleSheet(f"font-size: 8.8pt; font-weight: 600; color: {fg}; border: none; background: transparent;")
            cl.addWidget(la)

            self.sug_layout.addWidget(card)

        self.sug_layout.addStretch()

    # ------------------------------------------------------------------
    # MODOS DE VISUALIZAÇÃO DA GRADE
    # ------------------------------------------------------------------
    def _on_view_mode_changed(self) -> None:
        modo = self.cmb_modo_vis.currentData()
        prev_item = self.cmb_item_vis.currentData()
        self.cmb_item_vis.blockSignals(True)
        self.cmb_item_vis.clear()

        if modo == "turma":
            self.cmb_turno_prof.setVisible(False)
            for tm in self._turmas_map.values():
                tr = self._turnos_map.get(tm.turno_id)
                self.cmb_item_vis.addItem(f"{tm.nome} ({tr.nome if tr else ''})", tm.id)
        elif modo == "professor":
            self.cmb_turno_prof.setVisible(True)
            for p in sorted(self._profs_map.values(), key=lambda x: (x.ranking, x.nome.lower())):
                self.cmb_item_vis.addItem(f"#{p.ranking:03d} — {p.nome}", p.id)
            self.cmb_turno_prof.blockSignals(True)
            prev_tp = self.cmb_turno_prof.currentData()
            self.cmb_turno_prof.clear()
            for tr in self._turnos_map.values():
                self.cmb_turno_prof.addItem(f"Turno: {tr.nome}", tr.id)
            if prev_tp is not None:
                i_tp = self.cmb_turno_prof.findData(prev_tp)
                if i_tp >= 0:
                    self.cmb_turno_prof.setCurrentIndex(i_tp)
            self.cmb_turno_prof.blockSignals(False)
        else:
            self.cmb_turno_prof.setVisible(False)
            for tr in self._turnos_map.values():
                self.cmb_item_vis.addItem(f"Turno {tr.nome}", tr.id)

        if prev_item is not None:
            idx = self.cmb_item_vis.findData(prev_item)
            if idx >= 0:
                self.cmb_item_vis.setCurrentIndex(idx)
        self.cmb_item_vis.blockSignals(False)
        self._render_current_view()

    def _render_current_view(self) -> None:
        modo = self.cmb_modo_vis.currentData()
        item_id = self.cmb_item_vis.currentData()

        if modo == "turma":
            self.stack_view.setCurrentWidget(self.schedule_grid)
            if item_id is None or int(item_id) not in self._turmas_map:
                self.schedule_grid.table.setRowCount(0)
                return
            turma = self._turmas_map[int(item_id)]
            turno = self._turnos_map.get(turma.turno_id)
            if not turno:
                return
            slots_tm = [s for s in self._slots_cache if s.turma_id == turma.id]
            self.schedule_grid.render_turma_grid(
                turno=turno,
                slots_turma=slots_tm,
                profs_map=self._profs_map,
                discs_map=self._discs_map,
                interactive=True,
            )

        elif modo == "professor":
            self.stack_view.setCurrentWidget(self.schedule_grid)
            prof_id = item_id
            turno_id = self.cmb_turno_prof.currentData()
            if prof_id is None or turno_id is None:
                self.schedule_grid.table.setRowCount(0)
                return
            prof = self._profs_map.get(int(prof_id))
            turno = self._turnos_map.get(int(turno_id))
            if not prof or not turno:
                return
            slots_p = [s for s in self._slots_cache if s.professor_id == prof.id and s.turno_id == turno.id]
            self.schedule_grid.render_professor_grid(
                turno=turno,
                professor=prof,
                slots_prof=slots_p,
                turmas_map=self._turmas_map,
                discs_map=self._discs_map,
            )

        else:
            self.stack_view.setCurrentWidget(self.tbl_geral)
            self._render_turno_overview(item_id)

    def _render_turno_overview(self, turno_id: int | None) -> None:
        self.tbl_geral.clear()
        if turno_id is None or int(turno_id) not in self._turnos_map:
            self.tbl_geral.setRowCount(0)
            self.tbl_geral.setColumnCount(0)
            return
        turno = self._turnos_map[int(turno_id)]
        turmas_tr = [tm for tm in self._turmas_map.values() if tm.turno_id == turno.id]
        if not turmas_tr:
            self.tbl_geral.setRowCount(0)
            self.tbl_geral.setColumnCount(0)
            return

        slots_tr = {(s.turma_id, s.dia, s.aula): s for s in self._slots_cache if s.turno_id == turno.id}
        linhas_meta: list[tuple[int, int]] = []
        for dia in sorted(turno.dias_semana):
            for aula in range(1, turno.aulas_no_dia(dia) + 1):
                linhas_meta.append((dia, aula))

        self.tbl_geral.setRowCount(len(linhas_meta))
        self.tbl_geral.setColumnCount(len(turmas_tr) + 1)
        self.tbl_geral.setHorizontalHeaderLabels(["Dia / Aula"] + [tm.nome for tm in turmas_tr])
        self.tbl_geral.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        for col in range(1, len(turmas_tr) + 1):
            self.tbl_geral.horizontalHeader().setSectionResizeMode(col, QHeaderView.ResizeMode.Stretch)

        for r, (dia, aula) in enumerate(linhas_meta):
            ini, fim = turno.horario_texto(aula)
            h_lbl = f" ({ini})" if ini else ""
            it0 = QTableWidgetItem(f"{DIA_NOME[dia]} · {aula}ª{h_lbl}")
            f0 = it0.font()
            f0.setBold(True)
            it0.setFont(f0)
            it0.setBackground(QColor("#F1F5F9"))
            self.tbl_geral.setItem(r, 0, it0)

            for c, tm in enumerate(turmas_tr, start=1):
                assert tm.id is not None
                s = slots_tr.get((tm.id, dia, aula))
                if not s:
                    it = QTableWidgetItem("—")
                    it.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                    it.setForeground(QColor("#94A3B8"))
                else:
                    dc = self._discs_map.get(s.disciplina_id)
                    pr = self._profs_map.get(s.professor_id)
                    it = QTableWidgetItem(f"{dc.nome if dc else ''}\n{pr.nome_exibicao if pr else ''}")
                    it.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                self.tbl_geral.setItem(r, c, it)
            self.tbl_geral.setRowHeight(r, 42)

    # ------------------------------------------------------------------
    # EDIÇÃO MANUAL ASSISTIDA (ZERO CHOQUES)
    # ------------------------------------------------------------------
    def _on_manual_swap(self, origem: tuple[int, int], destino: tuple[int, int]) -> None:
        if self.cmb_modo_vis.currentData() != "turma":
            return
        turma_id = self.cmb_item_vis.currentData()
        if turma_id is None or int(turma_id) not in self._turmas_map:
            return
        turma = self._turmas_map[int(turma_id)]
        turno = self._turnos_map.get(turma.turno_id)
        if not turno:
            return

        ok, msg, novos = validar_troca_manual(
            slots_atuais=self._slots_cache,
            turno=turno,
            turma_id=turma.id,  # type: ignore[arg-type]
            origem=origem,
            destino=destino,
            turnos_map=self._turnos_map,
            profs_map=self._profs_map,
            turmas_map=self._turmas_map,
            discs_map=self._discs_map,
        )
        if not ok:
            QMessageBox.warning(self, "Troca Bloqueada — Proteção Contra Choques", msg)
            return

        self.db.replace_horario(novos)
        self._slots_cache = self.db.list_horario()
        self.lbl_status_msg.setText(msg)
        self._refresh_kpis_from_cache()
        self._render_current_view()

    def _on_toggle_lock(self, dia: int, aula: int) -> None:
        if self.cmb_modo_vis.currentData() != "turma":
            return
        turma_id = self.cmb_item_vis.currentData()
        if turma_id is None:
            return
        alterado = False
        for s in self._slots_cache:
            if s.turma_id == int(turma_id) and s.dia == dia and s.aula == aula:
                s.fixo = not s.fixo
                alterado = True
                break
        if alterado:
            self.db.replace_horario(self._slots_cache)
            self._render_current_view()

    # ------------------------------------------------------------------
    # EXPORTAÇÃO PDF / EXCEL / CSV
    # ------------------------------------------------------------------
    def _export_pdf(self, completo: bool) -> None:
        if not self._slots_cache:
            QMessageBox.information(self, "CEEP Horário", "Gere um horário antes de exportar.")
            return
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Exportar Horário em PDF",
            "CEEP_Horario.pdf",
            "Arquivos PDF (*.pdf)",
        )
        if not path:
            return

        escola = self.db.get_escola()
        modo = self.cmb_modo_vis.currentData()
        item_id = self.cmb_item_vis.currentData()

        if completo:
            exportar_pdf_completo(
                output_path=path,
                escola=escola,
                turnos=list(self._turnos_map.values()),
                professores=list(self._profs_map.values()),
                turmas=list(self._turmas_map.values()),
                disciplinas=list(self._discs_map.values()),
                slots=self._slots_cache,
                incluir_turmas=True,
                incluir_professores=True,
            )
        elif modo == "turma" and item_id is not None:
            exportar_pdf_completo(
                output_path=path,
                escola=escola,
                turnos=list(self._turnos_map.values()),
                professores=list(self._profs_map.values()),
                turmas=list(self._turmas_map.values()),
                disciplinas=list(self._discs_map.values()),
                slots=self._slots_cache,
                incluir_turmas=True,
                incluir_professores=False,
                turma_unica_id=int(item_id),
            )
        elif modo == "professor" and item_id is not None:
            exportar_pdf_completo(
                output_path=path,
                escola=escola,
                turnos=list(self._turnos_map.values()),
                professores=list(self._profs_map.values()),
                turmas=list(self._turmas_map.values()),
                disciplinas=list(self._discs_map.values()),
                slots=self._slots_cache,
                incluir_turmas=False,
                incluir_professores=True,
                professor_unico_id=int(item_id),
            )
        else:
            exportar_pdf_completo(
                output_path=path,
                escola=escola,
                turnos=list(self._turnos_map.values()),
                professores=list(self._profs_map.values()),
                turmas=list(self._turmas_map.values()),
                disciplinas=list(self._discs_map.values()),
                slots=self._slots_cache,
                incluir_turmas=True,
                incluir_professores=True,
            )

        QMessageBox.information(self, "CEEP Horário", f"PDF exportado com sucesso:\n{path}")

    def _export_excel(self) -> None:
        if not self._slots_cache:
            QMessageBox.information(self, "CEEP Horário", "Gere um horário antes de exportar.")
            return
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Exportar Horário em Excel",
            "CEEP_Horario.xlsx",
            "Planilha Excel (*.xlsx)",
        )
        if not path:
            return
        exportar_excel(
            output_path=path,
            escola=self.db.get_escola(),
            turnos=list(self._turnos_map.values()),
            professores=list(self._profs_map.values()),
            turmas=list(self._turmas_map.values()),
            disciplinas=list(self._discs_map.values()),
            slots=self._slots_cache,
        )
        QMessageBox.information(self, "CEEP Horário", f"Planilha Excel exportada com sucesso:\n{path}")

    def _export_csv(self) -> None:
        if not self._slots_cache:
            QMessageBox.information(self, "CEEP Horário", "Gere um horário antes de exportar.")
            return
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Exportar Horário em CSV",
            "CEEP_Horario.csv",
            "Arquivo CSV (*.csv)",
        )
        if not path:
            return
        exportar_csv(
            output_path=path,
            turnos=list(self._turnos_map.values()),
            professores=list(self._profs_map.values()),
            turmas=list(self._turmas_map.values()),
            disciplinas=list(self._discs_map.values()),
            slots=self._slots_cache,
        )
        QMessageBox.information(self, "CEEP Horário", f"Arquivo CSV exportado com sucesso:\n{path}")
