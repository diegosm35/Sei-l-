"""Aba 1: Cadastro da Escola e Configuração Individualizada por Turno (com atualização imediata)."""

from __future__ import annotations

from collections import Counter
import re

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ceep_horario.constants import DIAS_SEMANA, NIVEIS_ENSINO, gerar_horarios_turno, parse_horario_minutos
from ceep_horario.database import Database
from ceep_horario.models import Escola, Turno


def _minutos_entre(aula: dict) -> int | None:
    inicio = parse_horario_minutos(str(aula.get("inicio", "")))
    fim = parse_horario_minutos(str(aula.get("fim", "")))
    return fim - inicio if inicio is not None and fim is not None and fim > inicio else None


class TabEscola(QWidget):
    """Aba inicial: dados gerais da escola + cadastro individualizado de cada turno."""

    data_changed = Signal()

    def __init__(self, db: Database, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.db = db
        self._current_turno_id: int | None = None
        self._loading = False
        self._dirty_escola = False
        self._dirty_turno = False
        self._day_checks: dict[int, QCheckBox] = {}
        self._day_aulas_spins: dict[int, QSpinBox] = {}

        self._build_ui()
        self.refresh()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(14, 14, 14, 14)
        root.setSpacing(10)

        # --------------------------------------------------------------
        # CARD 1: DADOS GERAIS DA ESCOLA + BOTÃO GLOBAL DE ATUALIZAÇÃO
        # --------------------------------------------------------------
        card_escola = QFrame()
        card_escola.setObjectName("Card")
        ce_lay = QVBoxLayout(card_escola)
        ce_lay.setContentsMargins(16, 12, 16, 12)
        ce_lay.setSpacing(8)

        h_top = QHBoxLayout()
        lbl_t = QLabel("Dados Gerais da Escola")
        lbl_t.setObjectName("SectionTitle")
        h_top.addWidget(lbl_t)

        self.lbl_dirty_status = QLabel("● Tudo salvo")
        self.lbl_dirty_status.setObjectName("BadgeOk")
        h_top.addSpacing(10)
        h_top.addWidget(self.lbl_dirty_status)
        h_top.addStretch()

        self.btn_atualizar_tudo = QPushButton("Atualizar Escola e Turnos")
        self.btn_atualizar_tudo.setObjectName("SuccessBtn")
        self.btn_atualizar_tudo.setToolTip(
            "Salva e aplica imediatamente todas as alterações nos Dados da Escola e no Turno selecionado"
        )
        self.btn_atualizar_tudo.clicked.connect(self.atualizar_escola_e_turnos)
        h_top.addWidget(self.btn_atualizar_tudo)
        ce_lay.addLayout(h_top)

        form_row = QHBoxLayout()
        form_row.setSpacing(12)

        v_nome = QVBoxLayout()
        v_nome.addWidget(QLabel("Nome da Escola:"))
        self.ed_nome_escola = QLineEdit()
        self.ed_nome_escola.setPlaceholderText("Ex.: CEEP — Centro Estadual de Educação Profissional")
        self.ed_nome_escola.textEdited.connect(self._mark_dirty_escola)
        v_nome.addWidget(self.ed_nome_escola)
        form_row.addLayout(v_nome, 4)

        v_nivel = QVBoxLayout()
        v_nivel.addWidget(QLabel("Nível da Escola (BNCC):"))
        self.cmb_nivel_escola = QComboBox()
        for niv in NIVEIS_ENSINO:
            self.cmb_nivel_escola.addItem(niv, niv)
        self.cmb_nivel_escola.setToolTip(
            "Define automaticamente as disciplinas da Base Nacional Comum Curricular (BNCC) pré-preenchidas na Aba 3."
        )
        self.cmb_nivel_escola.currentIndexChanged.connect(self._mark_dirty_escola)
        v_nivel.addWidget(self.cmb_nivel_escola)
        form_row.addLayout(v_nivel, 2)

        v_ano = QVBoxLayout()
        v_ano.addWidget(QLabel("Ano Letivo:"))
        self.ed_ano = QLineEdit()
        self.ed_ano.setPlaceholderText("2026")
        self.ed_ano.textEdited.connect(self._mark_dirty_escola)
        v_ano.addWidget(self.ed_ano)
        form_row.addLayout(v_ano, 1)

        v_cid = QVBoxLayout()
        v_cid.addWidget(QLabel("Cidade / Estado (opcional):"))
        self.ed_cidade = QLineEdit()
        self.ed_cidade.setPlaceholderText("Ex.: Salvador - BA")
        self.ed_cidade.textEdited.connect(self._mark_dirty_escola)
        v_cid.addWidget(self.ed_cidade)
        form_row.addLayout(v_cid, 2)

        ce_lay.addLayout(form_row)
        root.addWidget(card_escola)

        # --------------------------------------------------------------
        # CARD 2: CONFIGURAÇÃO INDIVIDUALIZADA POR TURNO
        # --------------------------------------------------------------
        card_turnos = QFrame()
        card_turnos.setObjectName("Card")
        ct_lay = QVBoxLayout(card_turnos)
        ct_lay.setContentsMargins(16, 12, 16, 12)
        ct_lay.setSpacing(8)

        lbl_turnos = QLabel("Turnos de Funcionamento (Cadastro Individualizado por Turno)")
        lbl_turnos.setObjectName("SectionTitle")
        lbl_desc = QLabel(
            "Selecione um turno à esquerda e ajuste dias letivos, número de aulas por dia e horários. "
            "Clique em 'Atualizar Turno' ou 'Atualizar Escola e Turnos' para gravar (alterações também são salvas ao trocar de turno ou aba)."
        )
        lbl_desc.setObjectName("SubTitle")
        lbl_desc.setWordWrap(True)
        ct_lay.addWidget(lbl_turnos)
        ct_lay.addWidget(lbl_desc)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setHandleWidth(8)

        # Painel Esquerdo: Lista de Turnos
        left_w = QWidget()
        left_lay = QVBoxLayout(left_w)
        left_lay.setContentsMargins(0, 0, 4, 0)
        left_lay.setSpacing(8)

        self.list_turnos = QListWidget()
        self.list_turnos.currentItemChanged.connect(self._on_turno_selected)
        left_lay.addWidget(self.list_turnos, 1)

        btn_row = QHBoxLayout()
        self.btn_add_turno = QPushButton("+ Novo Turno")
        self.btn_add_turno.setObjectName("PrimaryBtn")
        self.btn_add_turno.clicked.connect(self._add_turno)
        self.btn_del_turno = QPushButton("Excluir")
        self.btn_del_turno.setObjectName("DangerBtn")
        self.btn_del_turno.clicked.connect(self._delete_turno)
        btn_row.addWidget(self.btn_add_turno)
        btn_row.addWidget(self.btn_del_turno)
        left_lay.addLayout(btn_row)

        splitter.addWidget(left_w)

        # Painel Direito: Container com ScrollArea no meio e barra de salvar FIXA no rodapé
        right_shell = QWidget()
        rs_lay = QVBoxLayout(right_shell)
        rs_lay.setContentsMargins(0, 0, 0, 0)
        rs_lay.setSpacing(8)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setStyleSheet("QScrollArea { border: 1px solid #E4E0D6; border-radius: 8px; background: #FAF9F6; }")

        right_w = QWidget()
        right_w.setStyleSheet("background-color: #FAF9F6;")
        rlay = QVBoxLayout(right_w)
        rlay.setContentsMargins(14, 12, 14, 12)
        rlay.setSpacing(10)

        # Linha 1: Nome do turno + Ativo + Resumo badge
        r1 = QHBoxLayout()
        r1.addWidget(QLabel("Nome do Turno:"))
        self.ed_turno_nome = QLineEdit()
        self.ed_turno_nome.textEdited.connect(self._mark_dirty_turno)
        r1.addWidget(self.ed_turno_nome, 2)
        self.chk_turno_ativo = QCheckBox("Turno em funcionamento (Ativo)")
        self.chk_turno_ativo.setChecked(True)
        self.chk_turno_ativo.stateChanged.connect(self._mark_dirty_turno)
        r1.addWidget(self.chk_turno_ativo)
        self.lbl_resumo_turno = QLabel("0 aulas/semana")
        self.lbl_resumo_turno.setObjectName("BadgeInfo")
        r1.addWidget(self.lbl_resumo_turno)
        rlay.addLayout(r1)

        # Linha 2: Quantidade de dias letivos + aulas por dia + grade semanal individual
        box_dias = QFrame()
        box_dias.setObjectName("Card")
        bd_lay = QVBoxLayout(box_dias)
        bd_lay.setContentsMargins(12, 10, 12, 10)
        bd_lay.setSpacing(8)

        d_top = QHBoxLayout()
        d_top.setSpacing(8)
        d_top.addWidget(QLabel("Dias letivos/semana:"))
        self.sp_qtd_dias = QSpinBox()
        self.sp_qtd_dias.setRange(1, 7)
        self.sp_qtd_dias.setValue(5)
        self.sp_qtd_dias.setMaximumWidth(64)
        self.sp_qtd_dias.valueChanged.connect(self._on_qtd_dias_changed)
        d_top.addWidget(self.sp_qtd_dias)
        d_top.addSpacing(14)
        d_top.addWidget(QLabel("Aulas por dia (neste turno):"))
        self.sp_aulas_dia = QSpinBox()
        self.sp_aulas_dia.setRange(1, 14)
        self.sp_aulas_dia.setValue(5)
        self.sp_aulas_dia.setMaximumWidth(68)
        self.sp_aulas_dia.valueChanged.connect(self._on_aulas_padrao_changed)
        d_top.addWidget(self.sp_aulas_dia)
        d_top.addStretch()
        bd_lay.addLayout(d_top)

        lbl_d_sub = QLabel(
            "Dias de funcionamento deste turno (você também pode variar a quantidade de aulas em dias específicos):"
        )
        lbl_d_sub.setObjectName("SubTitle")
        lbl_d_sub.setWordWrap(True)
        bd_lay.addWidget(lbl_d_sub)

        days_grid = QGridLayout()
        days_grid.setSpacing(6)
        for col, (dia_idx, dia_nome, dia_curto) in enumerate(DIAS_SEMANA):
            chk = QCheckBox(dia_curto)
            chk.setToolTip(dia_nome)
            chk.stateChanged.connect(self._on_day_checkbox_changed)
            self._day_checks[dia_idx] = chk
            days_grid.addWidget(chk, 0, col)

            sp_d = QSpinBox()
            sp_d.setRange(1, 14)
            sp_d.setValue(5)
            sp_d.setSuffix(" a.")
            sp_d.setMaximumWidth(74)
            sp_d.setToolTip(f"Quantidade de aulas de {dia_nome} neste turno")
            sp_d.valueChanged.connect(self._on_single_day_aulas_changed)
            self._day_aulas_spins[dia_idx] = sp_d
            days_grid.addWidget(sp_d, 1, col)
        bd_lay.addLayout(days_grid)
        rlay.addWidget(box_dias)

        # Linha 3: Horários de relógio e intervalo do turno
        box_hor = QFrame()
        box_hor.setObjectName("Card")
        bh_lay = QVBoxLayout(box_hor)
        bh_lay.setContentsMargins(12, 10, 12, 10)
        bh_lay.setSpacing(8)

        lbl_h = QLabel("Horários das Aulas e Intervalo deste Turno (usado na grade e no PDF)")
        lbl_h.setStyleSheet("font-weight: 700; color: #1E293B;")
        bh_lay.addWidget(lbl_h)

        gen_row = QHBoxLayout()
        gen_row.setSpacing(6)
        gen_row.addWidget(QLabel("Início:"))
        self.ed_hora_inicio = QLineEdit("07:30")
        self.ed_hora_inicio.setMaximumWidth(68)
        self.ed_hora_inicio.textEdited.connect(self._mark_dirty_turno)
        self.ed_hora_inicio.editingFinished.connect(self._aplicar_inicio)
        self._inicio_aplicado = "07:30"  # início com que a tabela de horários foi montada
        gen_row.addWidget(self.ed_hora_inicio)

        gen_row.addWidget(QLabel("Aula (min):"))
        self.sp_duracao_aula = QSpinBox()
        self.sp_duracao_aula.setRange(20, 120)
        self.sp_duracao_aula.setValue(50)
        self.sp_duracao_aula.setMaximumWidth(64)
        self.sp_duracao_aula.valueChanged.connect(self._on_relogio_mudou)
        gen_row.addWidget(self.sp_duracao_aula)

        gen_row.addWidget(QLabel("Interv. após aula:"))
        self.sp_interv_apos = QSpinBox()
        self.sp_interv_apos.setRange(0, 12)
        self.sp_interv_apos.setValue(3)
        self.sp_interv_apos.setMaximumWidth(58)
        self.sp_interv_apos.setToolTip("0 = sem intervalo")
        self.sp_interv_apos.valueChanged.connect(self._on_relogio_mudou)
        gen_row.addWidget(self.sp_interv_apos)

        gen_row.addWidget(QLabel("Duração (min):"))
        self.sp_duracao_interv = QSpinBox()
        self.sp_duracao_interv.setRange(0, 60)
        self.sp_duracao_interv.setValue(20)
        self.sp_duracao_interv.setMaximumWidth(58)
        self.sp_duracao_interv.valueChanged.connect(self._on_relogio_mudou)
        gen_row.addWidget(self.sp_duracao_interv)

        btn_calc_hor = QPushButton("Gerar Relógios")
        btn_calc_hor.clicked.connect(self._recalcular_horarios_tabela)
        gen_row.addWidget(btn_calc_hor)
        gen_row.addStretch()
        bh_lay.addLayout(gen_row)

        self.tbl_horarios = QTableWidget(0, 3)
        self.tbl_horarios.setHorizontalHeaderLabels(["Aula", "Início (HH:MM)", "Término (HH:MM)"])
        self.tbl_horarios.verticalHeader().setVisible(False)
        self.tbl_horarios.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.tbl_horarios.setMinimumHeight(140)
        self.tbl_horarios.cellChanged.connect(self._mark_dirty_turno)
        bh_lay.addWidget(self.tbl_horarios)
        rlay.addWidget(box_hor, 1)

        scroll.setWidget(right_w)
        rs_lay.addWidget(scroll, 1)

        # Rodapé FIXO fora da ScrollArea — SEMPRE VISÍVEL!
        footer_bar = QHBoxLayout()
        footer_bar.setContentsMargins(2, 2, 2, 0)
        lbl_tip = QLabel("Alterar o número de aulas atualiza automaticamente a matriz de disponibilidade dos professores.")
        lbl_tip.setObjectName("SubTitle")
        footer_bar.addWidget(lbl_tip, 1)
        self.btn_save_turno = QPushButton("Atualizar Este Turno")
        self.btn_save_turno.setObjectName("PrimaryBtn")
        self.btn_save_turno.clicked.connect(lambda: self._save_current_turno(show_feedback=True))
        footer_bar.addWidget(self.btn_save_turno)
        rs_lay.addLayout(footer_bar)

        splitter.addWidget(right_shell)
        splitter.setSizes([270, 760])

        ct_lay.addWidget(splitter, 1)
        root.addWidget(card_turnos, 1)

    # ------------------------------------------------------------------
    # ESTADO DIRTY / AUTO-SAVE SEGURO
    # ------------------------------------------------------------------
    def _set_dirty_badge(self) -> None:
        if self._dirty_escola or self._dirty_turno:
            self.lbl_dirty_status.setText("Alterações pendentes — clique em Atualizar")
            self.lbl_dirty_status.setObjectName("BadgeWarn")
        else:
            self.lbl_dirty_status.setText("● Escola e Turnos atualizados")
            self.lbl_dirty_status.setObjectName("BadgeOk")
        self.lbl_dirty_status.style().unpolish(self.lbl_dirty_status)
        self.lbl_dirty_status.style().polish(self.lbl_dirty_status)

    def _mark_dirty_escola(self, *_args) -> None:
        if self._loading:
            return
        self._dirty_escola = True
        self._set_dirty_badge()

    def _mark_dirty_turno(self, *_args) -> None:
        if self._loading:
            return
        self._dirty_turno = True
        self._set_dirty_badge()

    def commit_pending_changes(self) -> bool:
        """Persiste automaticamente edições pendentes (ex.: ao trocar de aba ou turno)."""
        saved = False
        if self._dirty_escola:
            self._save_escola_internal()
            saved = True
        if self._dirty_turno and self._current_turno_id is not None:
            if self._save_current_turno(show_feedback=False, refresh_after=False):
                saved = True
        if saved:
            self.data_changed.emit()
        return saved

    # ------------------------------------------------------------------
    # REFRESH E SINCRONIZAÇÃO
    # ------------------------------------------------------------------
    def refresh(self) -> None:
        self._loading = True
        escola = self.db.get_escola()
        self.ed_nome_escola.setText(escola.nome)
        idx_niv = self.cmb_nivel_escola.findData(escola.nivel_ensino)
        self.cmb_nivel_escola.setCurrentIndex(idx_niv if idx_niv >= 0 else 2)
        self.ed_ano.setText(escola.ano_letivo)
        self.ed_cidade.setText(escola.cidade)

        turnos = self.db.list_turnos()
        prev_id = self._current_turno_id
        self.list_turnos.clear()
        select_row = 0
        for idx, t in enumerate(turnos):
            status_txt = "● Ativo" if t.ativo else "○ Inativo"
            item = QListWidgetItem(
                f"{t.nome}  ({status_txt})\n"
                f"   {len(t.dias_semana)} dias · {t.resumo_aulas_dia()} · {t.total_aulas_semana()} aulas/sem"
            )
            item.setData(Qt.ItemDataRole.UserRole, t.id)
            self.list_turnos.addItem(item)
            if t.id == prev_id:
                select_row = idx

        self._dirty_escola = False
        self._dirty_turno = False
        self._loading = False
        if turnos:
            self.list_turnos.setCurrentRow(select_row)
            self._load_turno_into_form(turnos[select_row])
        else:
            self._current_turno_id = None
        self._set_dirty_badge()

    def _on_turno_selected(self, current: QListWidgetItem | None, _previous: QListWidgetItem | None) -> None:
        if self._loading or current is None:
            return
        novo_tid = current.data(Qt.ItemDataRole.UserRole)
        if novo_tid is None:
            return
        # Salva automaticamente alterações pendentes do turno anterior antes de trocar!
        if self._dirty_turno and self._current_turno_id is not None and int(novo_tid) != self._current_turno_id:
            self._save_current_turno(show_feedback=False, refresh_after=False)
            self._refresh_turnos_list_labels_only()
        turno = self.db.get_turno(int(novo_tid))
        if turno:
            self._load_turno_into_form(turno)

    def _refresh_turnos_list_labels_only(self) -> None:
        turnos_map = {t.id: t for t in self.db.list_turnos() if t.id is not None}
        for i in range(self.list_turnos.count()):
            it = self.list_turnos.item(i)
            tid = it.data(Qt.ItemDataRole.UserRole)
            t = turnos_map.get(tid)
            if t:
                status_txt = "● Ativo" if t.ativo else "○ Inativo"
                it.setText(
                    f"{t.nome}  ({status_txt})\n"
                    f"   {len(t.dias_semana)} dias · {t.resumo_aulas_dia()} · {t.total_aulas_semana()} aulas/sem"
                )

    def _load_turno_into_form(self, turno: Turno) -> None:
        self._loading = True
        self._current_turno_id = turno.id
        self.ed_turno_nome.setText(turno.nome)
        self.chk_turno_ativo.setChecked(turno.ativo)
        self.sp_qtd_dias.setValue(max(1, len(turno.dias_semana)))
        self.sp_aulas_dia.setValue(turno.aulas_por_dia)

        for dia_idx, chk in self._day_checks.items():
            marcado = dia_idx in turno.dias_semana
            chk.setChecked(marcado)
            sp = self._day_aulas_spins[dia_idx]
            sp.setEnabled(marcado)
            sp.setValue(turno.aulas_no_dia(dia_idx) if marcado else turno.aulas_por_dia)

        self.sp_interv_apos.setValue(turno.intervalo_apos_aula)
        self.sp_duracao_interv.setValue(turno.duracao_intervalo)
        if turno.horarios:
            self.ed_hora_inicio.setText(str(turno.horarios[0].get("inicio", "07:30")))
        self._inicio_aplicado = self.ed_hora_inicio.text()
        # A duração da aula não é gravada à parte: sai da primeira aula da tabela.
        duracao = _minutos_entre(turno.horarios[0]) if turno.horarios else None
        if duracao:
            self.sp_duracao_aula.setValue(duracao)
        self._populate_horarios_table(turno.max_aulas_dia(), turno.horarios)
        self._dirty_turno = False
        self._loading = False
        self._update_resumo_turno()
        self._set_dirty_badge()

    def _populate_horarios_table(self, max_aulas: int, horarios: list[dict]) -> None:
        prev_loading = self._loading
        self._loading = True
        mapa = {int(h.get("aula", 0)): (str(h.get("inicio", "")), str(h.get("fim", ""))) for h in horarios}
        self.tbl_horarios.setRowCount(max_aulas)
        for idx in range(max_aulas):
            aula = idx + 1
            ini, fim = mapa.get(aula, ("", ""))
            it_a = QTableWidgetItem(f"{aula}ª Aula")
            it_a.setFlags(it_a.flags() & ~Qt.ItemFlag.ItemIsEditable)
            it_a.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.tbl_horarios.setItem(idx, 0, it_a)

            it_i = QTableWidgetItem(ini)
            it_i.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.tbl_horarios.setItem(idx, 1, it_i)

            it_f = QTableWidgetItem(fim)
            it_f.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.tbl_horarios.setItem(idx, 2, it_f)
        self._loading = prev_loading

    def _on_qtd_dias_changed(self, qtd: int) -> None:
        if self._loading:
            return
        self._loading = True
        for dia_idx, chk in self._day_checks.items():
            marcado = dia_idx < qtd
            chk.setChecked(marcado)
            self._day_aulas_spins[dia_idx].setEnabled(marcado)
            if marcado:
                self._day_aulas_spins[dia_idx].setValue(self.sp_aulas_dia.value())
        self._loading = False
        self._dirty_turno = True
        self._update_resumo_turno()
        self._set_dirty_badge()

    def _on_day_checkbox_changed(self) -> None:
        if self._loading:
            return
        self._loading = True
        ativos = [d for d, chk in self._day_checks.items() if chk.isChecked()]
        for d, sp in self._day_aulas_spins.items():
            sp.setEnabled(self._day_checks[d].isChecked())
        if ativos:
            self.sp_qtd_dias.setValue(len(ativos))
        self._loading = False
        self._dirty_turno = True
        self._update_resumo_turno()
        self._set_dirty_badge()

    def _on_aulas_padrao_changed(self, valor: int) -> None:
        if self._loading:
            return
        self._loading = True
        for sp in self._day_aulas_spins.values():
            sp.setValue(valor)
        self._loading = False
        self._dirty_turno = True
        self._recalcular_horarios_tabela(mark_dirty=False)
        self._update_resumo_turno()
        self._set_dirty_badge()

    def _on_single_day_aulas_changed(self, _valor: int) -> None:
        if self._loading:
            return
        # Se todos os dias ativos ficarem com o mesmo número de aulas, sincroniza sp_aulas_dia também!
        dias_ativos = [d for d, chk in self._day_checks.items() if chk.isChecked()]
        if dias_ativos:
            valores = [self._day_aulas_spins[d].value() for d in dias_ativos]
            if len(set(valores)) == 1 and valores[0] != self.sp_aulas_dia.value():
                self._loading = True
                self.sp_aulas_dia.setValue(valores[0])
                self._loading = False
        self._dirty_turno = True
        self._recalcular_horarios_tabela(mark_dirty=False)
        self._update_resumo_turno()
        self._set_dirty_badge()

    def _recalcular_horarios_tabela(self, mark_dirty: bool = True) -> None:
        self.sp_aulas_dia.interpretText()
        dias_ativos = [d for d, chk in self._day_checks.items() if chk.isChecked()]
        vals = [self.sp_aulas_dia.value()]
        for d in dias_ativos:
            self._day_aulas_spins[d].interpretText()
            vals.append(self._day_aulas_spins[d].value())
        max_a = max(vals)
        horarios = gerar_horarios_turno(
            qtd_aulas=max_a,
            hora_inicio=self.ed_hora_inicio.text(),
            duracao_aula_min=self.sp_duracao_aula.value(),
            intervalo_apos_aula=self.sp_interv_apos.value(),
            duracao_intervalo_min=self.sp_duracao_interv.value(),
        )
        self._populate_horarios_table(max_a, horarios)
        if mark_dirty and not self._loading:
            self._dirty_turno = True
            self._set_dirty_badge()

    def _on_relogio_mudou(self, *_: object) -> None:
        """Duração da aula ou intervalo mudou: os horários são refeitos na hora."""
        if not self._loading:
            self._recalcular_horarios_tabela()

    def _aplicar_inicio(self) -> None:
        """Aceita 7, 7h, 7:00 ou 07h30 e refaz os horários a partir desse início."""
        texto = self.ed_hora_inicio.text().strip()
        if texto == self._inicio_aplicado:
            return
        achado = re.fullmatch(r"(\d{1,2})\s*(?:[:hH.,]\s*(\d{2})?)?", texto)
        hora, minuto = (int(achado[1]), int(achado[2] or 0)) if achado else (99, 0)
        if hora > 23 or minuto > 59:
            self.ed_hora_inicio.setText(self._inicio_aplicado)
            QMessageBox.warning(self, "CEEP Horário", f"'{texto}' não é um horário. Use, por exemplo, 07:00.")
            return
        self._inicio_aplicado = f"{hora:02d}:{minuto:02d}"
        self.ed_hora_inicio.setText(self._inicio_aplicado)
        self._recalcular_horarios_tabela()

    def _update_resumo_turno(self) -> None:
        dias_ativos = [d for d, chk in self._day_checks.items() if chk.isChecked()]
        total = sum(self._day_aulas_spins[d].value() for d in dias_ativos)
        self.lbl_resumo_turno.setText(f"{len(dias_ativos)} dias · {total} aulas/semana")

    # ------------------------------------------------------------------
    # AÇÕES CRUD + BOTÃO UNIFICADO "ATUALIZAR ESCOLA E TURNOS"
    # ------------------------------------------------------------------
    def _save_escola_internal(self) -> bool:
        nome = self.ed_nome_escola.text().strip()
        if not nome:
            QMessageBox.warning(self, "CEEP Horário", "Informe o nome da escola.")
            return False
        self.db.save_escola(
            Escola(
                nome=nome,
                ano_letivo=self.ed_ano.text().strip() or "2026",
                cidade=self.ed_cidade.text().strip(),
                nivel_ensino=str(self.cmb_nivel_escola.currentData() or "Ensino Médio"),
            )
        )
        self._dirty_escola = False
        return True

    def atualizar_escola_e_turnos(self, show_feedback: bool = True) -> bool:
        """Salva e aplica simultaneamente Dados da Escola e a configuração do Turno selecionado."""
        if not self._save_escola_internal():
            return False
        ok_turno = True
        if self._current_turno_id is not None:
            ok_turno = self._save_current_turno(show_feedback=False, refresh_after=False)
        if not ok_turno:
            return False
        self.refresh()
        self.data_changed.emit()
        if show_feedback:
            turno_atual = self.db.get_turno(self._current_turno_id) if self._current_turno_id else None
            det = (
                f"\nTurno '{turno_atual.nome}': {len(turno_atual.dias_semana)} dias · "
                f"{turno_atual.resumo_aulas_dia()} ({turno_atual.total_aulas_semana()} aulas/semana)."
                if turno_atual
                else ""
            )
            QMessageBox.information(
                self,
                "CEEP Horário",
                f"Alterações da Escola e Turnos atualizadas com sucesso!{det}",
            )
        return True

    def _add_turno(self) -> None:
        self.commit_pending_changes()
        nome, ok = QInputDialog.getText(self, "Novo Turno", "Nome do novo turno (ex.: Integral, Intermediário):")
        if not ok or not nome.strip():
            return
        try:
            novo_id = self.db.save_turno(
                Turno(
                    id=None,
                    nome=nome.strip(),
                    ativo=True,
                    dias_semana=[0, 1, 2, 3, 4],
                    aulas_por_dia=5,
                    horarios=gerar_horarios_turno(5, "07:30", 50, 3, 20),
                    intervalo_apos_aula=3,
                    duracao_intervalo=20,
                )
            )
            self._current_turno_id = novo_id
            self.refresh()
            self.data_changed.emit()
        except Exception as exc:
            QMessageBox.warning(
                self,
                "CEEP Horário",
                f"Não foi possível criar o turno (verifique se o nome já existe):\n{exc}",
            )

    def _delete_turno(self) -> None:
        if self._current_turno_id is None:
            return
        turno = self.db.get_turno(self._current_turno_id)
        if not turno:
            return
        turmas_vinc = self.db.list_turmas(turno_id=self._current_turno_id)
        aviso = (
            f"Este turno possui {len(turmas_vinc)} turma(s) vinculada(s) que também serão removidas.\n"
            if turmas_vinc
            else ""
        )
        resp = QMessageBox.question(
            self,
            "Excluir Turno",
            f"{aviso}Deseja realmente excluir o turno '{turno.nome}'?",
        )
        if resp == QMessageBox.StandardButton.Yes:
            self.db.delete_turno(self._current_turno_id)
            self._current_turno_id = None
            self._dirty_turno = False
            self.refresh()
            self.data_changed.emit()

    def _save_current_turno(self, show_feedback: bool = True, refresh_after: bool = True) -> bool:
        if self._current_turno_id is None:
            return False

        # Garante que qualquer valor digitado nos QSpinBox sem Enter seja confirmado!
        self.sp_qtd_dias.interpretText()
        self.sp_aulas_dia.interpretText()
        self.sp_duracao_aula.interpretText()
        self.sp_interv_apos.interpretText()
        self.sp_duracao_interv.interpretText()
        for sp in self._day_aulas_spins.values():
            sp.interpretText()

        self._aplicar_inicio()
        nome = self.ed_turno_nome.text().strip()
        if not nome:
            if show_feedback:
                QMessageBox.warning(self, "CEEP Horário", "Informe o nome do turno.")
            return False
        dias_ativos = sorted(d for d, chk in self._day_checks.items() if chk.isChecked())
        if not dias_ativos:
            if show_feedback:
                QMessageBox.warning(self, "CEEP Horário", "Selecione pelo menos 1 dia letivo para este turno.")
            return False

        valores_dias = [self._day_aulas_spins[d].value() for d in dias_ativos]
        # Se todos os dias têm o mesmo valor, esse valor É aulas_por_dia;
        # caso contrário, usa o valor mais frequente como padrão e grava exceções no mapa.
        if len(set(valores_dias)) == 1:
            aulas_padrao = valores_dias[0]
            mapa_dias: dict[int, int] = {}
        else:
            aulas_padrao = Counter(valores_dias).most_common(1)[0][0]
            mapa_dias = {
                d: self._day_aulas_spins[d].value()
                for d in dias_ativos
                if self._day_aulas_spins[d].value() != aulas_padrao
            }

        max_a = max(valores_dias)
        horarios: list[dict] = []
        # Se a tabela de relógios tem menos linhas que max_a, completa automaticamente
        if self.tbl_horarios.rowCount() < max_a:
            self._recalcular_horarios_tabela(mark_dirty=False)
        for row in range(max_a):
            if row < self.tbl_horarios.rowCount():
                i_it = self.tbl_horarios.item(row, 1)
                f_it = self.tbl_horarios.item(row, 2)
                horarios.append(
                    {
                        "aula": row + 1,
                        "inicio": i_it.text().strip() if i_it else "",
                        "fim": f_it.text().strip() if f_it else "",
                    }
                )
            else:
                horarios.append({"aula": row + 1, "inicio": "", "fim": ""})

        existente = self.db.get_turno(self._current_turno_id)
        ordem = existente.ordem if existente else 0

        try:
            self.db.save_turno(
                Turno(
                    id=self._current_turno_id,
                    nome=nome,
                    ativo=self.chk_turno_ativo.isChecked(),
                    dias_semana=dias_ativos,
                    aulas_por_dia=aulas_padrao,
                    aulas_por_dia_mapa=mapa_dias,
                    horarios=horarios,
                    intervalo_apos_aula=self.sp_interv_apos.value(),
                    duracao_intervalo=self.sp_duracao_interv.value(),
                    ordem=ordem,
                )
            )
            self._dirty_turno = False
            if refresh_after:
                self.refresh()
                self.data_changed.emit()
            if show_feedback:
                QMessageBox.information(
                    self,
                    "CEEP Horário",
                    f"Turno '{nome}' atualizado com sucesso "
                    f"({len(dias_ativos)} dias · {aulas_padrao} aulas/dia · {sum(valores_dias)} aulas/semana)!",
                )
            return True
        except Exception as exc:
            if show_feedback:
                QMessageBox.warning(self, "CEEP Horário", f"Erro ao atualizar turno:\n{exc}")
            return False
