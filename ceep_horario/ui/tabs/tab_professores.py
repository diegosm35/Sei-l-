"""Aba 2: Cadastro de Professores (Ranking 1-150, Questionário Rigoroso de Dias/Turnos e Matriz 3-Níveis)."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal, QSize
from PySide6.QtGui import QColor, QPixmap
from PySide6.QtWidgets import (
    QStyledItemDelegate,
    QCheckBox,
    QColorDialog,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from ceep_horario.constants import DIAS_SEMANA, PALETA_CORES, proxima_cor
from ceep_horario.database import Database
from ceep_horario.models import RANKING_MAX, RANKING_MIN, Professor, Turno
from ceep_horario.ui.dialogs.atribuir_dialog import AtribuirDialog
from ceep_horario.ui.widgets.availability_matrix import AvailabilityMatrixWidget


PAPEL_CARGA = Qt.ItemDataRole.UserRole + 1


class _BarraDeCarga(QStyledItemDelegate):
    """Desenha, no rodapé de cada professor, quanto da carga semanal já está atribuída."""

    def sizeHint(self, option, index) -> QSize:
        return super().sizeHint(option, index) + QSize(0, 8)

    def paint(self, painter, option, index) -> None:
        super().paint(painter, option, index)
        fracao = index.data(PAPEL_CARGA) or 0.0
        trilho = option.rect.adjusted(36, 0, -12, -5)
        trilho.setTop(trilho.bottom() - 3)
        painter.fillRect(trilho, QColor("#E4E0D6"))
        trilho.setWidth(int(trilho.width() * fracao))
        painter.fillRect(trilho, QColor("#1F6F6A"))


def _color_icon(hex_color: str) -> QPixmap:
    pm = QPixmap(14, 14)
    pm.fill(QColor(hex_color or "#1F6F6A"))
    return pm


class TabProfessores(QWidget):
    """Aba de cadastro de professores — preserva tudo e inclui Questionário Rigoroso de Dias e Turnos."""

    data_changed = Signal()
    import_ai_requested = Signal()
    report_carga_requested = Signal()

    def __init__(self, db: Database, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.db = db
        self._current_prof_id: int | None = None
        self._current_color: str = PALETA_CORES[0]
        self._loading = False
        self._turno_checks: dict[int, QCheckBox] = {}
        self._dia_checks: dict[int, QCheckBox] = {}
        self._quest_turno_checks: dict[int, QCheckBox] = {}
        self._perfil_spins: list[QSpinBox] = []
        self._turnos_ativos: list[Turno] = []

        self._build_ui()
        self.refresh()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(14, 14, 14, 14)
        root.setSpacing(10)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setHandleWidth(10)

        # --------------------------------------------------------------
        # ESQUERDA: LISTA DE PROFESSORES (RANKING 1..150)
        # --------------------------------------------------------------
        left_card = QFrame()
        left_card.setObjectName("Card")
        llay = QVBoxLayout(left_card)
        llay.setContentsMargins(14, 14, 14, 14)
        llay.setSpacing(8)

        lbl_l = QLabel("Professores (Ranking 1–150)")
        lbl_l.setObjectName("SectionTitle")
        llay.addWidget(lbl_l)

        row_filter = QHBoxLayout()
        row_filter.setSpacing(6)
        self.ed_busca = QLineEdit()
        self.ed_busca.setPlaceholderText("Buscar professor...")
        self.ed_busca.textChanged.connect(self._filter_list)
        row_filter.addWidget(self.ed_busca, 1)

        self.cmb_ordem = QComboBox()
        self.cmb_ordem.addItem("Ranking (1→150)", "ranking")
        self.cmb_ordem.addItem("Nome (A→Z)", "nome")
        self.cmb_ordem.currentIndexChanged.connect(self.refresh)
        row_filter.addWidget(self.cmb_ordem)
        llay.addLayout(row_filter)

        self.list_profs = QListWidget()
        self.list_profs.currentItemChanged.connect(self._on_prof_selected)
        llay.addWidget(self.list_profs, 1)

        row_btns = QHBoxLayout()
        self.btn_novo = QPushButton("+ Novo Professor")
        self.btn_novo.setObjectName("PrimaryBtn")
        self.btn_novo.clicked.connect(self._new_professor)
        self.btn_excluir = QPushButton("Excluir")
        self.btn_excluir.setObjectName("DangerBtn")
        self.btn_excluir.clicked.connect(self._delete_professor)
        row_btns.addWidget(self.btn_novo)
        row_btns.addWidget(self.btn_excluir)
        llay.addLayout(row_btns)

        self.btn_import_ia = QPushButton("Importar Excel / PDF com IA")
        self.btn_import_ia.setObjectName("SuccessBtn")
        self.btn_import_ia.clicked.connect(self.import_ai_requested.emit)
        llay.addWidget(self.btn_import_ia)

        self.btn_rel_carga = QPushButton("Relatório de Aulas / Extras")
        self.btn_rel_carga.clicked.connect(self.report_carga_requested.emit)
        llay.addWidget(self.btn_rel_carga)

        splitter.addWidget(left_card)

        # --------------------------------------------------------------
        # DIREITA: FORMULÁRIO COMPLETO EM SCROLLAREA + RODAPÉ FIXO SALVAR
        # --------------------------------------------------------------
        right_card = QFrame()
        right_card.setObjectName("Card")
        rc_lay = QVBoxLayout(right_card)
        rc_lay.setContentsMargins(16, 12, 16, 12)
        rc_lay.setSpacing(8)

        top_r = QHBoxLayout()
        self.lbl_form_title = QLabel("Cadastro do Professor")
        self.lbl_form_title.setObjectName("SectionTitle")
        top_r.addWidget(self.lbl_form_title)
        top_r.addStretch()
        self.lbl_stats_prof = QLabel("0 horários livres")
        self.lbl_stats_prof.setObjectName("BadgeInfo")
        top_r.addWidget(self.lbl_stats_prof)
        rc_lay.addLayout(top_r)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setStyleSheet("QScrollArea { border: none; background: transparent; }")

        form_host = QWidget()
        form_host.setObjectName("FormHost")
        form_host.setStyleSheet("QWidget#FormHost { background: transparent; }")
        rlay = QVBoxLayout(form_host)
        rlay.setContentsMargins(0, 0, 6, 0)
        rlay.setSpacing(10)

        # Dados básicos + Ranking 1..150
        row_dados = QHBoxLayout()
        row_dados.setSpacing(10)

        v_n = QVBoxLayout()
        v_n.addWidget(QLabel("Nome Completo:"))
        self.ed_nome = QLineEdit()
        self.ed_nome.setPlaceholderText("Ex.: Ana Paula Silva")
        v_n.addWidget(self.ed_nome)
        row_dados.addLayout(v_n, 4)

        v_ap = QVBoxLayout()
        v_ap.addWidget(QLabel("Nome Curto na Grade:"))
        self.ed_apelido = QLineEdit()
        self.ed_apelido.setPlaceholderText("Ex.: Ana Paula")
        v_ap.addWidget(self.ed_apelido)
        row_dados.addLayout(v_ap, 2)

        v_ch = QVBoxLayout()
        v_ch.addWidget(QLabel("Aulas / Semana:"))
        self.sp_carga = QSpinBox()
        self.sp_carga.setRange(1, 60)
        self.sp_carga.setValue(20)
        self.sp_carga.setSuffix(" a.")
        self.sp_carga.valueChanged.connect(self._update_stats_badge)
        v_ch.addWidget(self.sp_carga)
        row_dados.addLayout(v_ch, 1)

        v_rk = QVBoxLayout()
        v_rk.addWidget(QLabel("Ranking (1=Máx, 150=Mín):"))
        self.sp_ranking = QSpinBox()
        self.sp_ranking.setRange(RANKING_MIN, RANKING_MAX)
        self.sp_ranking.setValue(1)
        self.sp_ranking.setPrefix("#")
        self.sp_ranking.setToolTip(
            "Posição no Ranking de Prioridade (1 a 150).\n"
            "1 = maior prioridade na ocupação dos horários/dias/turnos.\n"
            "150 = menor prioridade (em caso de choque, cede o horário aos mais bem ranqueados)."
        )
        v_rk.addWidget(self.sp_ranking)
        row_dados.addLayout(v_rk, 2)

        v_cor = QVBoxLayout()
        v_cor.addWidget(QLabel("Cor:"))
        self.btn_cor = QPushButton("Cor")
        self.btn_cor.clicked.connect(self._pick_color)
        v_cor.addWidget(self.btn_cor)
        row_dados.addLayout(v_cor, 1)

        rlay.addLayout(row_dados)

        # Turnos e Dias de Trabalho (mantido intacto!)
        box_tr = QFrame()
        box_tr.setObjectName("SubCard")
        btr_lay = QVBoxLayout(box_tr)
        btr_lay.setContentsMargins(12, 8, 12, 8)
        btr_lay.setSpacing(6)

        lbl_tr = QLabel("Turnos e Dias Livres para Lecionar:")
        lbl_tr.setStyleSheet("font-weight: 700; color: #1E293B; border: none;")
        btr_lay.addWidget(lbl_tr)

        self.turnos_row_layout = QHBoxLayout()
        self.turnos_row_layout.setSpacing(14)
        btr_lay.addLayout(self.turnos_row_layout)

        dias_row = QHBoxLayout()
        dias_row.setSpacing(10)
        lbl_dr = QLabel("Dias:")
        lbl_dr.setStyleSheet("font-weight: 600; color: #475569; border: none;")
        dias_row.addWidget(lbl_dr)
        for d_idx, d_nome, d_curto in DIAS_SEMANA:
            chk = QCheckBox(d_curto)
            chk.setToolTip(d_nome)
            chk.stateChanged.connect(self._on_quick_selection_changed)
            self._dia_checks[d_idx] = chk
            dias_row.addWidget(chk)

        btn_seg_sex = QPushButton("Seg–Sex")
        btn_seg_sex.clicked.connect(lambda: self._set_quick_days([0, 1, 2, 3, 4]))
        dias_row.addWidget(btn_seg_sex)
        dias_row.addStretch()
        btr_lay.addLayout(dias_row)
        rlay.addWidget(box_tr)

        # --------------------------------------------------------------
        # QUESTIONÁRIO RIGOROSO DE LIMITE DE DIAS E TURNOS DE ATUAÇÃO (v3.0)
        # --------------------------------------------------------------
        box_quest = QFrame()
        box_quest.setObjectName("SubCard")
        bq_lay = QVBoxLayout(box_quest)
        bq_lay.setContentsMargins(12, 10, 12, 10)
        bq_lay.setSpacing(8)

        q_head = QHBoxLayout()
        self.chk_limite_rigoroso = QCheckBox(
            "Questionário de Atuação (Regra Rígida): limitar quantos dias e turnos o professor poderá atuar"
        )
        self.chk_limite_rigoroso.setStyleSheet("font-weight: 700; color: #16233A;")
        self.chk_limite_rigoroso.stateChanged.connect(self._on_quest_toggled)
        q_head.addWidget(self.chk_limite_rigoroso)
        q_head.addStretch()
        bq_lay.addLayout(q_head)

        self.quest_body = QWidget()
        self.quest_body.setObjectName("QuestBody")
        self.quest_body.setStyleSheet("QWidget#QuestBody { background: transparent; }")
        qb_lay = QVBoxLayout(self.quest_body)
        qb_lay.setContentsMargins(8, 2, 0, 2)
        qb_lay.setSpacing(6)

        lbl_q_desc = QLabel(
            "Exemplo: o professor tem todos os dias e turnos livres acima, mas só poderá vir em 2 dias (quaisquer que sejam), "
            "atuando em até 3 turnos em um dos dias e até 2 turnos no outro. O gerador cumprirá esta regra rigorosamente."
        )
        lbl_q_desc.setObjectName("SubTitle")
        lbl_q_desc.setWordWrap(True)
        qb_lay.addWidget(lbl_q_desc)

        q_row1 = QHBoxLayout()
        q_row1.setSpacing(10)
        q_row1.addWidget(QLabel("Em quantos dias na semana poderá atuar (quaisquer que sejam):"))
        self.sp_max_dias = QSpinBox()
        self.sp_max_dias.setRange(1, 7)
        self.sp_max_dias.setValue(2)
        self.sp_max_dias.setSuffix(" dia(s)")
        self.sp_max_dias.setMaximumWidth(100)
        self.sp_max_dias.valueChanged.connect(self._on_max_dias_changed)
        q_row1.addWidget(self.sp_max_dias)
        q_row1.addStretch()
        qb_lay.addLayout(q_row1)

        # Quais turnos poderá atuar (questionário explícito)
        self.quest_turnos_row = QHBoxLayout()
        self.quest_turnos_row.setSpacing(12)
        qb_lay.addLayout(self.quest_turnos_row)

        # Perfil individual de quantos turnos em cada dia de atuação
        lbl_perf = QLabel("Máximo de turnos em cada dia de atuação (ex.: Dia 1 = 3 turnos, Dia 2 = 2 turnos):")
        lbl_perf.setStyleSheet("font-weight: 600; color: #334155;")
        qb_lay.addWidget(lbl_perf)

        self.perfil_spins_row = QHBoxLayout()
        self.perfil_spins_row.setSpacing(10)
        qb_lay.addLayout(self.perfil_spins_row)

        bq_lay.addWidget(self.quest_body)
        self.quest_body.setVisible(False)
        rlay.addWidget(box_quest)

        # Matriz detalhada 3-níveis (Preferencial / Livre / Indisponível) por turno
        self.matrix = AvailabilityMatrixWidget()
        self.matrix.setMinimumHeight(250)
        self.matrix.availability_changed.connect(self._on_matrix_changed)
        rlay.addWidget(self.matrix, 1)

        scroll.setWidget(form_host)
        rc_lay.addWidget(scroll, 1)

        # Rodapé fixo salvar
        foot = QHBoxLayout()
        self.lbl_aloc_info = QLabel("")
        self.lbl_aloc_info.setObjectName("SubTitle")
        foot.addWidget(self.lbl_aloc_info, 1)
        self.btn_atribuir = QPushButton("Turmas e Matérias...")
        self.btn_atribuir.setObjectName("PrimaryBtn")
        self.btn_atribuir.setToolTip("Escolha de uma vez as turmas e matérias deste professor.")
        self.btn_atribuir.clicked.connect(self._atribuir_materias)
        foot.addWidget(self.btn_atribuir)
        self.btn_salvar = QPushButton("Salvar Professor")
        self.btn_salvar.setObjectName("SuccessBtn")
        self.btn_salvar.clicked.connect(self._save_professor)
        foot.addWidget(self.btn_salvar)
        rc_lay.addLayout(foot)

        splitter.addWidget(right_card)
        splitter.setSizes([330, 740])

        root.addWidget(splitter, 1)

    # ------------------------------------------------------------------
    # QUESTIONÁRIO DE LIMITE DE DIAS E TURNOS
    # ------------------------------------------------------------------
    def _on_max_dias_changed(self) -> None:
        if self._loading:
            return
        self._rebuild_perfil_turnos_spins()

    def _on_quest_toggled(self) -> None:
        ativo = self.chk_limite_rigoroso.isChecked()
        self.quest_body.setVisible(ativo)
        if ativo and not self._perfil_spins:
            self._rebuild_perfil_turnos_spins()

    def _rebuild_quest_turno_checkboxes(self) -> None:
        while self.quest_turnos_row.count():
            item = self.quest_turnos_row.takeAt(0)
            w = item.widget()
            if w:
                w.hide()
                w.setParent(None)
                w.deleteLater()
        self._quest_turno_checks.clear()

        lbl = QLabel("Quais turnos poderá atuar:")
        lbl.setStyleSheet("font-weight: 600; color: #475569; border: none;")
        self.quest_turnos_row.addWidget(lbl)
        for t in self._turnos_ativos:
            assert t.id is not None
            chk = QCheckBox(t.nome)
            chk.setChecked(True)
            self._quest_turno_checks[t.id] = chk
            self.quest_turnos_row.addWidget(chk)
        self.quest_turnos_row.addStretch()

    def _rebuild_perfil_turnos_spins(self, valores_iniciais: list[int] | None = None) -> None:
        prev_vals = valores_iniciais if isinstance(valores_iniciais, list) else [sp.value() for sp in self._perfil_spins]
        while self.perfil_spins_row.count():
            item = self.perfil_spins_row.takeAt(0)
            w = item.widget()
            if w:
                w.hide()
                w.setParent(None)
                w.deleteLater()
            elif item.layout():
                sub = item.layout()
                while sub.count():
                    sub_item = sub.takeAt(0)
                    sw = sub_item.widget()
                    if sw:
                        sw.hide()
                        sw.setParent(None)
                        sw.deleteLater()
        self._perfil_spins.clear()

        qtd_dias = self.sp_max_dias.value()
        max_turnos = max(1, len(self._turnos_ativos))
        for i in range(qtd_dias):
            col = QVBoxLayout()
            col.setSpacing(2)
            lbl = QLabel(f"Dia {i + 1}:")
            lbl.setStyleSheet("font-size: 8.5pt; color: #475569; font-weight: 600;")
            sp = QSpinBox()
            sp.setRange(1, max(3, max_turnos))
            default_v = prev_vals[i] if i < len(prev_vals) else max_turnos
            sp.setValue(max(1, min(max(3, max_turnos), default_v)))
            sp.setSuffix(" turno(s)")
            sp.setMaximumWidth(108)
            col.addWidget(lbl)
            col.addWidget(sp)
            self.perfil_spins_row.addLayout(col)
            self._perfil_spins.append(sp)
        self.perfil_spins_row.addStretch()

    # ------------------------------------------------------------------
    # REFRESH E CARREGAMENTO
    # ------------------------------------------------------------------
    def refresh(self) -> None:
        self._loading = True
        self._turnos_ativos = self.db.list_turnos(only_active=True)
        self._rebuild_turno_checkboxes()
        self._rebuild_quest_turno_checkboxes()

        order_by = self.cmb_ordem.currentData() or "ranking"
        profs = self.db.list_professores(order_by=order_by)
        aloc_map = self.db.aulas_atribuidas_por_professor()
        turnos_nome = {t.id: t.nome for t in self._turnos_ativos if t.id is not None}

        prev_id = self._current_prof_id
        self.list_profs.clear()
        sel_row = -1

        for idx, p in enumerate(profs):
            atrib = aloc_map.get(p.id, 0) if p.id is not None else 0
            item = QListWidgetItem(self._texto_da_lista(p, atrib, turnos_nome))
            item.setData(Qt.ItemDataRole.UserRole, p.id)
            item.setIcon(_color_icon(p.cor))
            item.setData(PAPEL_CARGA, min(1.0, atrib / p.carga_horaria) if p.carga_horaria else 0.0)
            self.list_profs.addItem(item)
            if p.id == prev_id:
                sel_row = idx

        self.list_profs.setItemDelegate(_BarraDeCarga(self.list_profs))
        self.list_profs.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._loading = False
        self._filter_list(self.ed_busca.text())

        if profs:
            row_to_sel = sel_row if sel_row >= 0 else 0
            self.list_profs.setCurrentRow(row_to_sel)
            self._load_prof_into_form(profs[row_to_sel])
        else:
            self._new_professor()

    def _rebuild_turno_checkboxes(self) -> None:
        while self.turnos_row_layout.count():
            item = self.turnos_row_layout.takeAt(0)
            w = item.widget()
            if w:
                w.hide()
                w.setParent(None)
                w.deleteLater()
        self._turno_checks.clear()

        lbl = QLabel("Turnos:")
        lbl.setStyleSheet("font-weight: 600; color: #475569; border: none;")
        self.turnos_row_layout.addWidget(lbl)

        if not self._turnos_ativos:
            warn = QLabel("Nenhum turno ativo cadastrado na Aba 1.")
            warn.setStyleSheet("color: #DC2626; font-weight: 600; border: none;")
            self.turnos_row_layout.addWidget(warn)
        else:
            for t in self._turnos_ativos:
                assert t.id is not None
                chk = QCheckBox(f"{t.nome} ({t.resumo_aulas_dia()})")
                chk.stateChanged.connect(self._on_quick_selection_changed)
                self._turno_checks[t.id] = chk
                self.turnos_row_layout.addWidget(chk)
        self.turnos_row_layout.addStretch()

    def _filter_list(self, text: str) -> None:
        q = text.strip().lower()
        for i in range(self.list_profs.count()):
            it = self.list_profs.item(i)
            it.setHidden(bool(q) and q not in it.text().lower())

    def _on_prof_selected(self, current: QListWidgetItem | None, _previous: QListWidgetItem | None) -> None:
        if self._loading or current is None:
            return
        pid = current.data(Qt.ItemDataRole.UserRole)
        if pid is None:
            return
        prof = self.db.get_professor(int(pid))
        if prof:
            self._load_prof_into_form(prof)

    def _load_prof_into_form(self, prof: Professor) -> None:
        self._loading = True
        self._current_prof_id = prof.id
        self.btn_atribuir.setEnabled(True)
        self._current_color = prof.cor or PALETA_CORES[0]
        self.lbl_form_title.setText(f"Editar Professor — #{prof.ranking} {prof.nome}")
        self.ed_nome.setText(prof.nome)
        self.ed_apelido.setText(prof.apelido)
        self.sp_carga.setValue(prof.carga_horaria)
        self.sp_ranking.setValue(prof.ranking)
        self._apply_color_btn()

        for tid, chk in self._turno_checks.items():
            chk.setChecked(tid in prof.turnos_trabalho)
        for d_idx, chk in self._dia_checks.items():
            chk.setChecked(d_idx in prof.dias_trabalho)

        # Carrega Questionário Rigoroso de Limite de Dias/Turnos
        tem_lim = prof.tem_limite_dias_turnos
        self.chk_limite_rigoroso.setChecked(tem_lim)
        self.quest_body.setVisible(tem_lim)
        if tem_lim:
            k_dias = prof.max_dias_atuacao or len(prof.perfil_turnos_dia) or 2
            self.sp_max_dias.setValue(max(1, min(7, k_dias)))
            self._rebuild_perfil_turnos_spins(prof.perfil_turnos_dia or None)
            t_perm = set(prof.turnos_atuacao_permitidos or prof.turnos_trabalho)
            for tid, chk in self._quest_turno_checks.items():
                chk.setChecked(tid in t_perm)
        else:
            self.sp_max_dias.setValue(2)
            self._rebuild_perfil_turnos_spins([max(1, len(self._turnos_ativos)), max(1, len(self._turnos_ativos))])
            for tid, chk in self._quest_turno_checks.items():
                chk.setChecked(tid in prof.turnos_trabalho)

        self.matrix.set_context(
            self._turnos_ativos,
            prof.turnos_trabalho,
            prof.disponibilidade,
            prof.preferencias,
        )
        self._loading = False
        self._update_stats_badge()

    def _new_professor(self) -> None:
        self._loading = True
        self._current_prof_id = None
        self.btn_atribuir.setEnabled(False)
        self._current_color = proxima_cor([p.cor for p in self.db.list_professores()])
        self.lbl_form_title.setText("Novo Professor")
        self.ed_nome.clear()
        self.ed_apelido.clear()
        self.sp_carga.setValue(20)
        self.sp_ranking.setValue(self.db.proximo_ranking_livre())
        self._apply_color_btn()

        default_turnos = [self._turnos_ativos[0].id] if self._turnos_ativos and self._turnos_ativos[0].id else []
        default_dias = [0, 1, 2, 3, 4]
        for tid, chk in self._turno_checks.items():
            chk.setChecked(tid in default_turnos)
        for d_idx, chk in self._dia_checks.items():
            chk.setChecked(d_idx in default_dias)

        self.chk_limite_rigoroso.setChecked(False)
        self.quest_body.setVisible(False)
        self.sp_max_dias.setValue(2)
        self._rebuild_perfil_turnos_spins([max(1, len(self._turnos_ativos)), max(1, len(self._turnos_ativos))])
        for tid, chk in self._quest_turno_checks.items():
            chk.setChecked(tid in default_turnos)

        init_disp: dict[int, dict[int, list[int]]] = {}
        for t in self._turnos_ativos:
            if t.id in default_turnos and t.id is not None:
                init_disp[t.id] = {d: list(range(1, t.aulas_no_dia(d) + 1)) for d in t.dias_semana if d in default_dias}

        self.matrix.set_context(self._turnos_ativos, default_turnos, init_disp, {})
        self._loading = False
        self._update_stats_badge()
        self.ed_nome.setFocus()

    def _apply_color_btn(self) -> None:
        self.btn_cor.setStyleSheet(
            f"QPushButton {{ background-color: {self._current_color}; color: #FFFFFF; "
            f"border: none; border-radius: 6px; font-weight: 700; }}"
        )

    def _pick_color(self) -> None:
        color = QColorDialog.getColor(QColor(self._current_color), self, "Escolher Cor do Professor")
        if color.isValid():
            self._current_color = color.name()
            self._apply_color_btn()

    def _set_quick_days(self, dias: list[int]) -> None:
        self._loading = True
        for d_idx, chk in self._dia_checks.items():
            chk.setChecked(d_idx in dias)
        self._loading = False
        self._on_quick_selection_changed()

    def _on_quick_selection_changed(self) -> None:
        if self._loading:
            return
        turnos_sel = {tid for tid, chk in self._turno_checks.items() if chk.isChecked()}
        dias_sel = {d for d, chk in self._dia_checks.items() if chk.isChecked()}
        if not self.chk_limite_rigoroso.isChecked():
            for tid, chk in self._quest_turno_checks.items():
                chk.setChecked(tid in turnos_sel)
        self.matrix.apply_quick_days(dias_sel, turnos_sel)
        self._update_stats_badge()

    def _on_matrix_changed(self) -> None:
        if self._loading:
            return
        self._loading = True
        active_days = set(self.matrix.get_active_days())
        for d_idx, chk in self._dia_checks.items():
            chk.setChecked(d_idx in active_days)
        self._loading = False
        self._update_stats_badge()

    def _update_stats_badge(self) -> None:
        livres = self.matrix.total_available_slots()
        prefs = self.matrix.total_preferred_slots()
        carga = self.sp_carga.value()
        aloc_map = self.db.aulas_atribuidas_por_professor()
        atrib = aloc_map.get(self._current_prof_id, 0) if self._current_prof_id is not None else 0

        pref_txt = f" ({prefs} pref.)" if prefs > 0 else ""
        self.lbl_stats_prof.setText(f"{livres} livres{pref_txt} | Carga: {carga} a.")
        if livres < carga:
            self.lbl_stats_prof.setObjectName("BadgeWarn")
        else:
            self.lbl_stats_prof.setObjectName("BadgeOk")
        self.lbl_stats_prof.style().unpolish(self.lbl_stats_prof)
        self.lbl_stats_prof.style().polish(self.lbl_stats_prof)

        if self._current_prof_id is not None:
            extra_txt = f" — ATENÇÃO: {atrib - carga} AULA(S) EXTRA(S)!" if atrib > carga else (
                " — Limite atingido" if atrib == carga else ""
            )
            self.lbl_aloc_info.setText(
                f"Ranking #{self.sp_ranking.value()} | Programadas nas turmas (Aba 3): {atrib} de {carga} aulas{extra_txt}."
            )
        else:
            self.lbl_aloc_info.setText("Preencha os dados, defina o Ranking (1 a 150) e clique em 'Salvar Professor'.")

    # ------------------------------------------------------------------
    # SALVAR E EXCLUIR
    # ------------------------------------------------------------------
    def _save_professor(self) -> None:
        self.sp_carga.interpretText()
        self.sp_ranking.interpretText()
        self.sp_max_dias.interpretText()
        for sp in self._perfil_spins:
            sp.interpretText()

        nome = self.ed_nome.text().strip()
        if not nome:
            QMessageBox.warning(self, "CEEP Horário", "Informe o nome do professor.")
            return
        turnos_sel = sorted(tid for tid, chk in self._turno_checks.items() if chk.isChecked())
        if not turnos_sel:
            QMessageBox.warning(self, "CEEP Horário", "Selecione pelo menos um turno de trabalho para o professor.")
            return
        disp = self.matrix.get_disponibilidade()
        prefs = self.matrix.get_preferencias()
        dias_ativos = self.matrix.get_active_days()
        if not dias_ativos:
            QMessageBox.warning(
                self,
                "CEEP Horário",
                "Marque pelo menos um dia/horário disponível na matriz de disponibilidade.",
            )
            return

        max_dias: int | None = None
        perfil_turnos: list[int] = []
        turnos_perm: list[int] = []
        if self.chk_limite_rigoroso.isChecked():
            max_dias = self.sp_max_dias.value()
            perfil_turnos = [sp.value() for sp in self._perfil_spins]
            turnos_perm = sorted(tid for tid, chk in self._quest_turno_checks.items() if chk.isChecked())
            if not turnos_perm:
                QMessageBox.warning(
                    self,
                    "CEEP Horário",
                    "No Questionário de Atuação, marque pelo menos um turno em que o professor poderá atuar.",
                )
                return

        prof = Professor(
            id=self._current_prof_id,
            nome=nome,
            apelido=self.ed_apelido.text().strip(),
            carga_horaria=self.sp_carga.value(),
            cor=self._current_color,
            ranking=self.sp_ranking.value(),
            dias_trabalho=dias_ativos,
            turnos_trabalho=turnos_sel,
            disponibilidade=disp,
            preferencias=prefs,
            max_dias_atuacao=max_dias,
            perfil_turnos_dia=perfil_turnos,
            turnos_atuacao_permitidos=turnos_perm,
        )
        saved_id = self.db.save_professor(prof)
        self._current_prof_id = saved_id
        self.refresh()
        self.data_changed.emit()

    def _atribuir_materias(self) -> None:
        if self._current_prof_id is None:
            return
        if not self.db.list_disciplinas():
            QMessageBox.information(self, "CEEP Horário", "Cadastre primeiro as turmas e matérias na aba 3.")
            return
        if AtribuirDialog(self.db, self._current_prof_id, self).exec():
            self._atualizar_cargas()
            self.data_changed.emit()

    def _atualizar_cargas(self) -> None:
        """Só os contadores: recarregar o formulário perderia o que ainda não foi salvo."""
        aloc = self.db.aulas_atribuidas_por_professor()
        profs = {p.id: p for p in self.db.list_professores()}
        nomes = {t.id: t.nome for t in self._turnos_ativos}
        for i in range(self.list_profs.count()):
            item = self.list_profs.item(i)
            p = profs.get(item.data(Qt.ItemDataRole.UserRole))
            if p:
                item.setText(self._texto_da_lista(p, aloc.get(p.id, 0), nomes))
        self._update_stats_badge()

    @staticmethod
    def _texto_da_lista(p: Professor, atrib: int, turnos_nome: dict) -> str:
        t_names = ", ".join(turnos_nome[tid] for tid in p.turnos_trabalho if tid in turnos_nome) or "Sem turno"
        extra_tag = f" (+{atrib - p.carga_horaria} EXTRA)" if atrib > p.carga_horaria else ""
        lim_tag = f" · Máx {p.max_dias_atuacao}d" if p.max_dias_atuacao else ""
        status_mark = "[EXTRA]" if atrib > p.carga_horaria else ("●" if atrib == p.carga_horaria else "•")
        return (
            f"#{p.ranking:03d}  {p.nome}\n"
            f"   {status_mark} {atrib}/{p.carga_horaria} aulas{extra_tag}{lim_tag} · {t_names}"
        )

    def _delete_professor(self) -> None:
        if self._current_prof_id is None:
            return
        prof = self.db.get_professor(self._current_prof_id)
        if not prof:
            return
        resp = QMessageBox.question(
            self,
            "Excluir Professor",
            f"Deseja excluir o(a) Prof. '{prof.nome}' (#{prof.ranking})?\nDisciplinas vinculadas a ele(a) ficarão sem professor na Aba 3.",
        )
        if resp == QMessageBox.StandardButton.Yes:
            self.db.delete_professor(self._current_prof_id)
            self._current_prof_id = None
            self.refresh()
            self.data_changed.emit()
