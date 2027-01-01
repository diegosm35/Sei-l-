"""Aba 3: Turmas, Disciplinas BNCC, Horários Obrigatórios, Alocação Livre e Controle de Aula Extra."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QApplication,
    QComboBox,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QCompleter,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ceep_horario.constants import DIA_CURTO, bncc_por_nivel
from ceep_horario.database import Database
from ceep_horario.matrizes import Matriz
from ceep_horario.solver import edicao
from ceep_horario.solver.validator import pares_conflito_entre_turnos
from ceep_horario.ui.matrizes_ui import adicionar_matrizes
from ceep_horario.models import Professor, Turma, TurmaDisciplina, Turno
from ceep_horario.ui.dialogs.horarios_especificos_dialog import HorariosEspecificosDialog


def _resumo_horarios_especificos(horarios: dict[int, list[int]]) -> str:
    partes = []
    for dia in sorted(horarios.keys()):
        aulas = sorted(horarios[dia])
        if aulas:
            a_txt = ",".join(f"{a}ª" for a in aulas)
            partes.append(f"{DIA_CURTO.get(dia, str(dia))} {a_txt}")
    return "; ".join(partes) if partes else "Nenhum selecionado"


class _NomeColorido(QStyledItemDelegate):
    """Respeita a cor do item na lista suspensa, que a folha de estilo do programa ignora."""

    def paint(self, painter, option, index) -> None:
        cor = index.data(Qt.ItemDataRole.ForegroundRole)
        if cor is None:
            super().paint(painter, option, index)
            return
        opcao = QStyleOptionViewItem(option)
        self.initStyleOption(opcao, index)
        texto, opcao.text = opcao.text, ""
        estilo = opcao.widget.style() if opcao.widget else QApplication.style()
        estilo.drawControl(QStyle.ControlElement.CE_ItemViewItem, opcao, painter, opcao.widget)
        painter.save()
        painter.setPen(QColor(cor))
        painter.drawText(opcao.rect.adjusted(3, 0, -4, 0), Qt.AlignmentFlag.AlignVCenter, texto)
        painter.restore()


# Cores da coluna Horário: (fundo, texto, borda). O menu usa as mesmas.
CORES_HORARIO = {
    "livre": ("#D1FAE5", "#065F46", "#6EE7B7"),
    "fixo": ("#E5F1EF", "#185A56", "#B9D8D4"),
    "parte": ("#FEF3C7", "#92400E", "#FCD34D"),
    "toda": ("#FEE2E2", "#991B1B", "#FCA5A5"),
}

ESTILO_MENU_HORARIO = """
QMenu { background: #FFFFFF; border: 1px solid #D6D1C4; border-radius: 10px; padding: 6px; }
QMenu::item { padding: 8px 18px 8px 8px; border-radius: 6px; color: #16233A; font-size: 9.5pt; }
QMenu::item:selected { background: #EEF6F5; color: #16233A; }
QMenu::item:disabled { color: #64748B; font-size: 8pt; font-weight: 700; padding: 6px 8px 2px 8px; }
QMenu::icon { padding-left: 6px; }
QMenu::separator { height: 1px; background: #E4E0D6; margin: 5px 4px; }
"""


def _estilo_botao_horario(estado: str) -> str:
    fundo, texto, borda = CORES_HORARIO[estado]
    return (
        f"QPushButton {{ background: {fundo}; color: {texto}; border: 1px solid {borda}; border-radius: 12px; "
        "padding: 3px 9px; font-size: 8.3pt; font-weight: 700; }"
        f"QPushButton:hover {{ background: {borda}; }}"
    )


def _bolinha(estado: str) -> QIcon:
    _, texto, borda = CORES_HORARIO[estado]
    imagem = QPixmap(32, 32)
    imagem.fill(Qt.GlobalColor.transparent)
    pintor = QPainter(imagem)
    pintor.setRenderHint(QPainter.RenderHint.Antialiasing)
    pintor.setPen(QPen(QColor(texto), 3))
    pintor.setBrush(QColor(borda))
    pintor.drawEllipse(5, 5, 22, 22)
    pintor.end()
    return QIcon(imagem)


class TurmaDialog(QDialog):
    """Diálogo para criar ou editar uma Turma vinculada a um Turno, com opção de pré-preencher a BNCC."""

    def __init__(
        self,
        turnos: list[Turno],
        nivel_escola: str,
        turma: Turma | None = None,
        parent: QWidget | None = None,
        db: Database | None = None,
    ) -> None:
        super().__init__(parent)
        self.db = db
        self._turnos = {t.id: t for t in turnos}
        self._matrizes: list[Matriz] = []
        self.setWindowTitle("Editar Turma" if turma else "Nova Turma")
        self.setMinimumWidth(430)

        lay = QVBoxLayout(self)
        form = QFormLayout()

        self.ed_nome = QLineEdit(turma.nome if turma else "")
        self.ed_nome.setPlaceholderText("Ex.: 1º Ano A — Informática")
        form.addRow("Nome da Turma:", self.ed_nome)

        self.cmb_turno = QComboBox()
        for t in turnos:
            if t.id is not None:
                self.cmb_turno.addItem(f"{t.nome} ({t.total_aulas_semana()} aulas/sem)", t.id)
        if turma:
            idx = self.cmb_turno.findData(turma.turno_id)
            if idx >= 0:
                self.cmb_turno.setCurrentIndex(idx)
        form.addRow("Turno da Turma:", self.cmb_turno)

        self.chk_contra = QCheckBox("Tem contraturno")
        self.cmb_contra = QComboBox()
        for t in turnos:
            if t.id is not None:
                self.cmb_contra.addItem(t.nome, t.id)
        form.addRow(self.chk_contra, self.cmb_contra)
        lay.addLayout(form)
        self.lbl_contra = QLabel(
            "As aulas que não couberem no turno vão para o contraturno, a partir do 1º horário. "
            "Só recebem essas aulas os professores que atuam naquele turno (aba 2)."
        )
        self.lbl_contra.setWordWrap(True)
        self.lbl_contra.setObjectName("SubTitle")
        lay.addWidget(self.lbl_contra)
        salvo = self.cmb_contra.findData(turma.contraturno_id) if turma else -1
        if salvo >= 0:
            self.chk_contra.setChecked(True)
            self.cmb_contra.setCurrentIndex(salvo)
        else:
            outro = next((t.id for t in turnos if t.id != self.cmb_turno.currentData()), None)
            self.cmb_contra.setCurrentIndex(max(0, self.cmb_contra.findData(outro)))
        self.cmb_contra.setEnabled(self.chk_contra.isChecked())
        self.lbl_contra.setVisible(self.chk_contra.isChecked())
        self.chk_contra.toggled.connect(self.cmb_contra.setEnabled)
        self.chk_contra.toggled.connect(self.lbl_contra.setVisible)

        self.chk_bncc = QCheckBox(f"Pré-preencher disciplinas oficiais da BNCC ({nivel_escola})")
        self.chk_bncc.setChecked(turma is None)
        self.chk_bncc.setVisible(turma is None)
        lay.addWidget(self.chk_bncc)

        # Matriz curricular: só na criação da turma.
        self.box_matriz = QFrame()
        ml = QVBoxLayout(self.box_matriz)
        ml.setContentsMargins(0, 6, 0, 0)
        fm = QFormLayout()
        self.cmb_curso = QComboBox()
        self.cmb_curso.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.cmb_curso.setMinimumContentsLength(30)
        self.cmb_serie = QComboBox()
        fm.addRow("Curso (matriz):", self.cmb_curso)
        fm.addRow("Série:", self.cmb_serie)
        ml.addLayout(fm)
        self.btn_matriz = QPushButton("Adicionar Matriz (PDF)...")
        self.btn_matriz.setAutoDefault(False)
        self.btn_matriz.clicked.connect(self._adicionar_matrizes)
        ml.addWidget(self.btn_matriz)
        self.lbl_matriz = QLabel("")
        self.lbl_matriz.setWordWrap(True)
        self.lbl_matriz.setObjectName("SubTitle")
        ml.addWidget(self.lbl_matriz)
        lay.addWidget(self.box_matriz)
        self.box_matriz.setVisible(turma is None and db is not None)
        self.cmb_curso.currentIndexChanged.connect(self._ao_trocar_curso)
        self.cmb_serie.currentIndexChanged.connect(self._atualizar_resumo)
        self.cmb_turno.currentIndexChanged.connect(self._atualizar_resumo)
        self.cmb_contra.currentIndexChanged.connect(self._atualizar_resumo)
        self.chk_contra.toggled.connect(self._atualizar_resumo)
        if turma is None and db is not None:
            self._carregar_matrizes()

        btns = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        btns.accepted.connect(self._validate_accept)
        btns.rejected.connect(self.reject)
        lay.addWidget(btns)

    def _carregar_matrizes(self, selecionar: str = "") -> None:
        self._matrizes = self.db.list_matrizes()
        self.cmb_curso.blockSignals(True)
        self.cmb_curso.clear()
        self.cmb_curso.addItem("Sem matriz (cadastrar disciplinas à mão)")
        self.cmb_curso.addItems([m.nome for m in self._matrizes])
        self.cmb_curso.setCurrentIndex(max(0, self.cmb_curso.findText(selecionar)) if selecionar else 0)
        self.cmb_curso.blockSignals(False)
        self._ao_trocar_curso()

    def _matriz_atual(self) -> Matriz | None:
        i = self.cmb_curso.currentIndex() - 1
        return self._matrizes[i] if 0 <= i < len(self._matrizes) else None

    def matriz_escolhida(self) -> tuple[Matriz, str] | None:
        matriz = self._matriz_atual()
        return (matriz, self.cmb_serie.currentText()) if matriz else None

    def _ao_trocar_curso(self) -> None:
        matriz = self._matriz_atual()
        self.cmb_serie.blockSignals(True)
        self.cmb_serie.clear()
        self.cmb_serie.addItems(matriz.series if matriz else [])
        self.cmb_serie.blockSignals(False)
        self.cmb_serie.setEnabled(matriz is not None)
        # A matriz já traz a base comum, então não soma a BNCC por cima.
        self.chk_bncc.setEnabled(matriz is None)
        self.chk_bncc.setChecked(matriz is None)
        self._atualizar_resumo()

    def _atualizar_resumo(self) -> None:
        escolha = self.matriz_escolhida()
        if not escolha:
            self.lbl_matriz.setText("")
            return
        matriz, serie = escolha
        disciplinas = matriz.disciplinas_da_serie(serie)
        total = sum(aulas for _, aulas in disciplinas)
        texto = f"{len(disciplinas)} disciplinas, {total} aulas por semana."
        turno = self._turnos.get(self.cmb_turno.currentData())
        if turno and total > turno.total_aulas_semana():
            sobra = total - turno.total_aulas_semana()
            contra = self._turnos.get(self.contraturno_id())
            fora = sobra - (contra.total_aulas_semana() if contra else 0)
            if contra:
                texto += f" {min(sobra, contra.total_aulas_semana())} aula(s) vão para o contraturno ({contra.nome})."
            if fora > 0:
                texto += f" {fora} aula(s) ficariam fora do horário: marque o contraturno ou aumente as aulas do turno."
        self.lbl_matriz.setText(texto)

    def _adicionar_matrizes(self) -> None:
        lidas = adicionar_matrizes(self, self.db)
        if lidas:
            self._carregar_matrizes(selecionar=lidas[-1])

    def contraturno_id(self) -> int | None:
        return self.cmb_contra.currentData() if self.chk_contra.isChecked() else None

    def _validate_accept(self) -> None:
        if not self.ed_nome.text().strip():
            QMessageBox.warning(self, "CEEP Horário", "Informe o nome da turma.")
            return
        if self.cmb_turno.currentData() is None:
            QMessageBox.warning(self, "CEEP Horário", "Selecione um turno ativo.")
            return
        contra = self._turnos.get(self.contraturno_id())
        principal = self._turnos.get(self.cmb_turno.currentData())
        if contra and (contra.id == principal.id or _turnos_se_sobrepoem(principal, contra)):
            QMessageBox.warning(
                self, "CEEP Horário",
                "O contraturno precisa ser outro turno, em horário que não bata com o turno da turma.",
            )
            return
        self.accept()

    def values(self) -> tuple[str, int, bool]:
        return self.ed_nome.text().strip(), int(self.cmb_turno.currentData()), self.chk_bncc.isChecked()


def _turnos_se_sobrepoem(a: Turno, b: Turno) -> bool:
    return any(pares_conflito_entre_turnos([a, b]))


class TabTurmas(QWidget):
    """Aba 3: Turmas, BNCC, Horários Específicos Obrigatórios, Alocação Livre e Confirmação de Aula Extra."""

    data_changed = Signal()
    import_ai_requested = Signal()
    report_carga_requested = Signal()

    def __init__(self, db: Database, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.db = db
        self._current_turma_id: int | None = None
        self._editing_disc_id: int | None = None
        self._editing_horarios_especificos: dict[int, list[int]] = {}
        self._loading = False
        self._turnos_map: dict[int, Turno] = {}
        self._profs_map: dict[int, Professor] = {}

        self._build_ui()
        self.refresh()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(14, 14, 14, 14)
        root.setSpacing(10)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setHandleWidth(10)

        # --------------------------------------------------------------
        # ESQUERDA: LISTA DE TURMAS + BNCC + IA + RELATÓRIO
        # --------------------------------------------------------------
        left_card = QFrame()
        left_card.setObjectName("Card")
        llay = QVBoxLayout(left_card)
        llay.setContentsMargins(14, 14, 14, 14)
        llay.setSpacing(8)

        lbl_t = QLabel("Turmas da Escola")
        lbl_t.setObjectName("SectionTitle")
        llay.addWidget(lbl_t)

        f_row = QHBoxLayout()
        f_row.addWidget(QLabel("Filtrar turno:"))
        self.cmb_filtro_turno = QComboBox()
        self.cmb_filtro_turno.currentIndexChanged.connect(self._reload_turmas_list)
        f_row.addWidget(self.cmb_filtro_turno, 1)
        llay.addLayout(f_row)

        self.list_turmas = QListWidget()
        self.list_turmas.currentItemChanged.connect(self._on_turma_selected)
        llay.addWidget(self.list_turmas, 1)

        row_b1 = QHBoxLayout()
        self.btn_add_turma = QPushButton("+ Nova Turma")
        self.btn_add_turma.setObjectName("PrimaryBtn")
        self.btn_add_turma.clicked.connect(self._add_turma)
        self.btn_edit_turma = QPushButton("Editar")
        self.btn_edit_turma.clicked.connect(self._edit_turma)
        self.btn_del_turma = QPushButton("Excluir")
        self.btn_del_turma.setObjectName("DangerBtn")
        self.btn_del_turma.clicked.connect(self._delete_turma)
        row_b1.addWidget(self.btn_add_turma)
        row_b1.addWidget(self.btn_edit_turma)
        row_b1.addWidget(self.btn_del_turma)
        llay.addLayout(row_b1)

        self.btn_add_matriz = QPushButton("Adicionar Matriz do Curso (PDF)...")
        self.btn_add_matriz.clicked.connect(lambda: adicionar_matrizes(self, self.db))
        llay.addWidget(self.btn_add_matriz)

        self.btn_bncc = QPushButton("+ Carregar BNCC na Turma")
        self.btn_bncc.clicked.connect(self._carregar_bncc_na_turma)
        llay.addWidget(self.btn_bncc)

        self.btn_duplicar = QPushButton("Duplicar Matriz desta Turma...")
        self.btn_duplicar.clicked.connect(self._duplicar_turma)
        llay.addWidget(self.btn_duplicar)

        self.btn_import_ia = QPushButton("Importar Excel / PDF com IA")
        self.btn_import_ia.setObjectName("SuccessBtn")
        self.btn_import_ia.clicked.connect(self.import_ai_requested.emit)
        llay.addWidget(self.btn_import_ia)

        self.btn_rel_carga = QPushButton("Relatório de Aulas / Extras")
        self.btn_rel_carga.clicked.connect(self.report_carga_requested.emit)
        llay.addWidget(self.btn_rel_carga)

        splitter.addWidget(left_card)

        # --------------------------------------------------------------
        # DIREITA: DISCIPLINAS + HORÁRIOS ESPECÍFICOS + AULA EXTRA
        # --------------------------------------------------------------
        right_card = QFrame()
        right_card.setObjectName("Card")
        rlay = QVBoxLayout(right_card)
        rlay.setContentsMargins(16, 14, 16, 14)
        rlay.setSpacing(10)

        head_r = QHBoxLayout()
        v_head = QVBoxLayout()
        self.lbl_turma_titulo = QLabel("Selecione ou cadastre uma turma")
        self.lbl_turma_titulo.setObjectName("SectionTitle")
        self.lbl_turma_sub = QLabel(
            "Escolha livremente o professor de cada disciplina. Ao ultrapassar o limite cadastrado, "
            "o sistema solicita confirmação de Aula Extra."
        )
        self.lbl_turma_sub.setObjectName("SubTitle")
        self.lbl_turma_sub.setWordWrap(True)
        v_head.addWidget(self.lbl_turma_titulo)
        v_head.addWidget(self.lbl_turma_sub)
        head_r.addLayout(v_head, 1)

        self.lbl_cap_badge = QLabel("0 / 0 aulas")
        self.lbl_cap_badge.setObjectName("BadgeInfo")
        head_r.addWidget(self.lbl_cap_badge)
        rlay.addLayout(head_r)

        # Formulário de inclusão/edição de disciplina
        box_form = QFrame()
        box_form.setObjectName("SubCard")
        bf_lay = QVBoxLayout(box_form)
        bf_lay.setContentsMargins(12, 10, 12, 10)
        bf_lay.setSpacing(8)

        row1 = QHBoxLayout()
        row1.setSpacing(10)

        v_d = QVBoxLayout()
        v_d.addWidget(QLabel("Disciplina (BNCC ou Técnica):"))
        self.ed_disc_nome = QLineEdit()
        self.ed_disc_nome.setPlaceholderText("Ex.: Língua Portuguesa, Matemática, Lógica de Programação...")
        v_d.addWidget(self.ed_disc_nome)
        row1.addLayout(v_d, 3)

        v_a = QVBoxLayout()
        v_a.addWidget(QLabel("Aulas/sem:"))
        self.sp_disc_aulas = QSpinBox()
        self.sp_disc_aulas.setRange(1, 20)
        self.sp_disc_aulas.setValue(2)
        self.sp_disc_aulas.valueChanged.connect(self._update_prof_limit_hint)
        v_a.addWidget(self.sp_disc_aulas)
        row1.addLayout(v_a, 1)

        v_p = QVBoxLayout()
        v_p.addWidget(QLabel("Professor (escolha livre do gestor):"))
        self.cmb_disc_prof = QComboBox()
        self.cmb_disc_prof.currentIndexChanged.connect(self._update_prof_limit_hint)
        v_p.addWidget(self.cmb_disc_prof)
        row1.addLayout(v_p, 4)

        bf_lay.addLayout(row1)

        # Linha 2: Geminação + Especificidade de Horário Obrigatório (v3.0)
        row2 = QHBoxLayout()
        row2.setSpacing(10)
        self.chk_geminada = QCheckBox("Priorizar geminadas")
        self.chk_geminada.setChecked(True)
        row2.addWidget(self.chk_geminada)

        row2.addWidget(QLabel("Máx./dia:"))
        self.sp_max_dia = QSpinBox()
        self.sp_max_dia.setRange(1, 6)
        self.sp_max_dia.setValue(2)
        self.sp_max_dia.setMaximumWidth(56)
        row2.addWidget(self.sp_max_dia)

        self.chk_horario_espec = QCheckBox("Disciplina com horário específico obrigatório")
        self.chk_horario_espec.setStyleSheet("font-weight: 700; color: #185A56;")
        self.chk_horario_espec.clicked.connect(self._on_horario_espec_clicked)
        row2.addWidget(self.chk_horario_espec)

        self.btn_escolher_hor = QPushButton("Marcar Horários...")
        self.btn_escolher_hor.setVisible(False)
        self.btn_escolher_hor.clicked.connect(self._open_horarios_especificos_dialog)
        row2.addWidget(self.btn_escolher_hor)

        row2.addStretch()

        self.btn_cancelar_ed = QPushButton("Cancelar Edição")
        self.btn_cancelar_ed.setVisible(False)
        self.btn_cancelar_ed.clicked.connect(self._reset_disc_form)
        row2.addWidget(self.btn_cancelar_ed)

        self.btn_add_disc = QPushButton("+ Adicionar Disciplina")
        self.btn_add_disc.setObjectName("SuccessBtn")
        self.btn_add_disc.clicked.connect(self._save_disciplina)
        row2.addWidget(self.btn_add_disc)
        bf_lay.addLayout(row2)

        # Linha 3: Feedback ao vivo de limite de aulas do professor e horários obrigatórios marcados
        row3 = QHBoxLayout()
        self.lbl_prof_limit_hint = QLabel("")
        self.lbl_prof_limit_hint.setObjectName("SubTitle")
        row3.addWidget(self.lbl_prof_limit_hint, 1)

        self.lbl_hor_espec_resumo = QLabel("")
        self.lbl_hor_espec_resumo.setStyleSheet("color: #185A56; font-weight: 600; font-size: 8.8pt;")
        row3.addWidget(self.lbl_hor_espec_resumo)
        bf_lay.addLayout(row3)

        rlay.addWidget(box_form)

        # Tabela de Disciplinas da Turma
        self.tbl_discs = QTableWidget(0, 7)
        self.tbl_discs.setHorizontalHeaderLabels(
            ["Disciplina", "Aulas", "Professor (troca rápida)", "Gem.", "Horário", "Diagnóstico", "Ações"]
        )
        self.tbl_discs.verticalHeader().setVisible(False)
        self.tbl_discs.setAlternatingRowColors(True)
        self.tbl_discs.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.tbl_discs.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.tbl_discs.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.tbl_discs.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self.tbl_discs.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        self.tbl_discs.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        self.tbl_discs.horizontalHeader().setSectionResizeMode(5, QHeaderView.ResizeMode.ResizeToContents)
        self.tbl_discs.horizontalHeader().setSectionResizeMode(6, QHeaderView.ResizeMode.ResizeToContents)
        rlay.addWidget(self.tbl_discs, 1)

        splitter.addWidget(right_card)
        splitter.setSizes([270, 850])

        root.addWidget(splitter, 1)

    # ------------------------------------------------------------------
    # REFRESH
    # ------------------------------------------------------------------
    def refresh(self) -> None:
        self._loading = True
        escola = self.db.get_escola()
        self.btn_bncc.setText(f"+ Carregar BNCC ({escola.nivel_ensino})")

        turnos = self.db.list_turnos(only_active=True)
        self._turnos_map = {t.id: t for t in turnos if t.id is not None}
        profs = self.db.list_professores(order_by="ranking")
        self._profs_map = {p.id: p for p in profs if p.id is not None}

        prev_filter = self.cmb_filtro_turno.currentData()
        self.cmb_filtro_turno.clear()
        self.cmb_filtro_turno.addItem("Todos os Turnos Ativos", None)
        for t in turnos:
            self.cmb_filtro_turno.addItem(t.nome, t.id)
        if prev_filter is not None:
            idx = self.cmb_filtro_turno.findData(prev_filter)
            if idx >= 0:
                self.cmb_filtro_turno.setCurrentIndex(idx)

        # Autocomplete com BNCC do nível da escola + disciplinas já cadastradas
        bncc_nomes = [nome for nome, _ in bncc_por_nivel(escola.nivel_ensino)]
        existentes = [d.nome for d in self.db.list_disciplinas()]
        nomes_unicos = sorted(set(bncc_nomes + existentes))
        completer = QCompleter(nomes_unicos, self)
        completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self.ed_disc_nome.setCompleter(completer)

        self._loading = False
        self._reload_turmas_list()

    def _reload_turmas_list(self) -> None:
        if self._loading:
            return
        self._loading = True
        filtro_tid = self.cmb_filtro_turno.currentData()
        turmas = self.db.list_turmas(turno_id=filtro_tid)
        turmas = [tm for tm in turmas if tm.turno_id in self._turnos_map]
        todas_discs = self.db.list_disciplinas()
        soma_turma: dict[int, int] = {}
        sem_prof_turma: dict[int, int] = {}
        for d in todas_discs:
            soma_turma[d.turma_id] = soma_turma.get(d.turma_id, 0) + d.aulas_programadas
            if d.professor_id is None:
                sem_prof_turma[d.turma_id] = sem_prof_turma.get(d.turma_id, 0) + 1

        prev_id = self._current_turma_id
        self.list_turmas.clear()
        sel_row = 0
        for idx, tm in enumerate(turmas):
            assert tm.id is not None
            turno = self._turnos_map[tm.turno_id]
            usadas = soma_turma.get(tm.id, 0)
            cap = self._capacidade(tm)
            alerta = " [!]" if (usadas > cap or sem_prof_turma.get(tm.id, 0) > 0) else ""
            item = QListWidgetItem(f"{tm.nome}{alerta}\n   {turno.nome} · {usadas}/{cap} aulas")
            item.setData(Qt.ItemDataRole.UserRole, tm.id)
            self.list_turmas.addItem(item)
            if tm.id == prev_id:
                sel_row = idx

        self._loading = False
        if turmas:
            self.list_turmas.setCurrentRow(sel_row)
            self._current_turma_id = turmas[sel_row].id
            self._load_turma_details()
        else:
            self._current_turma_id = None
            self._clear_turma_details()

    def _avisar_choques(self, disc_id: int | None) -> None:
        """Depois de trocar o professor, diz se o horário já gerado ficou com choque."""
        if disc_id is None:
            return
        ctx = edicao.contexto_do_banco(self.db)
        slots = self.db.list_horario()
        dela = {(s.turma_id, s.turno_id, s.dia, s.aula) for s in slots if s.disciplina_id == disc_id}
        motivos = [m for posicao, m in edicao.conflitos(slots, ctx).items() if posicao in dela]
        if motivos:
            QMessageBox.warning(
                self, "Choque no horário",
                "O horário já foi atualizado com o novo professor, mas há choque:\n• "
                + "\n• ".join(sorted(set(motivos))[:5])
                + "\n\nAbra 'Editar Horário' na aba 4: as aulas estão com borda vermelha.",
            )

    def _capacidade(self, turma: Turma) -> int:
        return sum(self._turnos_map[i].total_aulas_semana() for i in turma.turnos_ids() if i in self._turnos_map)

    def _on_turma_selected(self, current: QListWidgetItem | None, _previous: QListWidgetItem | None) -> None:
        if self._loading or current is None:
            return
        tid = current.data(Qt.ItemDataRole.UserRole)
        if tid is not None:
            self._current_turma_id = int(tid)
            self._reset_disc_form()
            self._load_turma_details()

    def _clear_turma_details(self) -> None:
        self.lbl_turma_titulo.setText("Nenhuma turma selecionada")
        self.lbl_cap_badge.setText("0 / 0 aulas")
        self.tbl_discs.setRowCount(0)
        self._populate_prof_combo(self.cmb_disc_prof, None, None)

    def _get_current_turno(self) -> Turno | None:
        if self._current_turma_id is None:
            return None
        turma = next((t for t in self.db.list_turmas() if t.id == self._current_turma_id), None)
        if not turma:
            return None
        return self._turnos_map.get(turma.turno_id)

    def _populate_prof_combo(self, combo: QComboBox, turno_id: int | None, selected_prof_id: int | None) -> None:
        aloc_map = self.db.aulas_atribuidas_por_professor()
        combo.blockSignals(True)
        combo.clear()
        combo.setItemDelegate(_NomeColorido(combo))
        combo.addItem("— Selecionar Professor —", None)

        # Turnos em que a turma tem aula: o principal e, se houver, o contraturno.
        turma = next((t for t in self.db.list_turmas() if t.id == self._current_turma_id), None)
        da_turma = [
            self._turnos_map[i]
            for i in (turno_id, turma.contraturno_id if turma else None)
            if i in self._turnos_map
        ]

        def fora_do_turno(p) -> bool:
            return bool(da_turma) and not any(p.slots_disponiveis_no_turno(t) for t in da_turma)

        profs_ordenados = sorted(
            self._profs_map.values(), key=lambda p: (fora_do_turno(p), p.ranking, p.nome.lower())
        )
        for p in profs_ordenados:
            assert p.id is not None
            atrib = aloc_map.get(p.id, 0)
            lim_tag = " [EXTRA]" if atrib > p.carga_horaria else (" [LIMITE]" if atrib == p.carga_horaria else "")
            turno_tag = " [outro turno]" if fora_do_turno(p) else ""
            label = f"#{p.ranking} {p.nome_exibicao} ({atrib}/{p.carga_horaria}){lim_tag}{turno_tag}"
            combo.addItem(label, p.id)
            if fora_do_turno(p):
                i = combo.count() - 1
                combo.setItemData(i, QColor("#DC2626"), Qt.ItemDataRole.ForegroundRole)
                combo.setItemData(i, "Não trabalha no turno desta turma.", Qt.ItemDataRole.ToolTipRole)

        if selected_prof_id is not None:
            idx = combo.findData(selected_prof_id)
            if idx >= 0:
                combo.setCurrentIndex(idx)
        combo.blockSignals(False)

    def _update_prof_limit_hint(self) -> None:
        prof_id = self.cmb_disc_prof.currentData()
        if prof_id is None or int(prof_id) not in self._profs_map:
            self.lbl_prof_limit_hint.setText("")
            return
        prof = self._profs_map[int(prof_id)]
        aloc_sem_atual = self.db.aulas_atribuidas_por_professor(excluir_disc_id=self._editing_disc_id).get(prof.id, 0)  # type: ignore[arg-type]
        aulas_novas = self.sp_disc_aulas.value()
        total_apos = aloc_sem_atual + aulas_novas

        if total_apos > prof.carga_horaria:
            exc = total_apos - prof.carga_horaria
            self.lbl_prof_limit_hint.setText(
                f"ATENÇÃO: Prof. {prof.nome_exibicao} atingirá {total_apos}/{prof.carga_horaria} aulas "
                f"(+{exc} AULA EXTRA — será solicitada confirmação ao salvar)."
            )
            self.lbl_prof_limit_hint.setStyleSheet("color: #B91C1C; font-weight: 700; font-size: 8.8pt;")
        elif total_apos == prof.carga_horaria:
            self.lbl_prof_limit_hint.setText(
                f"● Prof. {prof.nome_exibicao} atingirá exatamente o limite cadastrado ({total_apos}/{prof.carga_horaria} aulas)."
            )
            self.lbl_prof_limit_hint.setStyleSheet("color: #185A56; font-weight: 700; font-size: 8.8pt;")
        else:
            self.lbl_prof_limit_hint.setText(
                f"Prof. {prof.nome_exibicao}: ficará com {total_apos}/{prof.carga_horaria} aulas "
                f"(saldo restante: {prof.carga_horaria - total_apos})."
            )
            self.lbl_prof_limit_hint.setStyleSheet("color: #2F7D4F; font-weight: 600; font-size: 8.8pt;")

    def _load_turma_details(self) -> None:
        if self._current_turma_id is None:
            self._clear_turma_details()
            return
        turmas = [t for t in self.db.list_turmas() if t.id == self._current_turma_id]
        if not turmas:
            self._clear_turma_details()
            return
        turma = turmas[0]
        turno = self._turnos_map.get(turma.turno_id)
        if not turno:
            self._clear_turma_details()
            return

        discs = self.db.list_disciplinas(turma_id=turma.id)
        total_aulas = sum(d.aulas_programadas for d in discs)
        total_fora = sum(d.aulas_fora for d in discs)
        cap = self._capacidade(turma)

        contra = self._turnos_map.get(turma.contraturno_id)
        extra = f" + contraturno {contra.nome}" if contra else ""
        self.lbl_turma_titulo.setText(f"{turma.nome} — Turno {turno.nome}{extra}")
        fora_txt = f" (+{total_fora} fora do horário)" if total_fora else ""
        self.lbl_cap_badge.setText(f"{total_aulas} / {cap} aulas semanais{fora_txt}")
        if total_aulas > cap:
            self.lbl_cap_badge.setObjectName("BadgeError")
        elif total_aulas == cap:
            self.lbl_cap_badge.setObjectName("BadgeOk")
        else:
            self.lbl_cap_badge.setObjectName("BadgeInfo")
        self.lbl_cap_badge.style().unpolish(self.lbl_cap_badge)
        self.lbl_cap_badge.style().polish(self.lbl_cap_badge)

        self._populate_prof_combo(self.cmb_disc_prof, turno.id, self.cmb_disc_prof.currentData())
        self._update_prof_limit_hint()

        aloc_map = self.db.aulas_atribuidas_por_professor()
        self.tbl_discs.clearContents()
        self.tbl_discs.setRowCount(0)
        self.tbl_discs.setRowCount(len(discs))

        for row, d in enumerate(discs):
            assert d.id is not None
            it_nome = QTableWidgetItem(d.nome)
            it_nome.setFlags(it_nome.flags() & ~Qt.ItemFlag.ItemIsEditable)
            f = it_nome.font()
            f.setBold(True)
            it_nome.setFont(f)
            self.tbl_discs.setItem(row, 0, it_nome)

            it_a = QTableWidgetItem(f"{d.aulas_semanais}")
            it_a.setFlags(it_a.flags() & ~Qt.ItemFlag.ItemIsEditable)
            it_a.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.tbl_discs.setItem(row, 1, it_a)

            cmb_inline = QComboBox()
            self._populate_prof_combo(cmb_inline, turno.id, d.professor_id)
            cmb_inline.currentIndexChanged.connect(
                lambda _i, disc_obj=d, cb=cmb_inline: self._on_inline_prof_changed(disc_obj, cb)
            )
            self.tbl_discs.setCellWidget(row, 2, cmb_inline)

            it_gem = QTableWidgetItem("Sim" if d.priorizar_geminacao else "Não")
            it_gem.setFlags(it_gem.flags() & ~Qt.ItemFlag.ItemIsEditable)
            it_gem.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.tbl_discs.setItem(row, 3, it_gem)

            # Coluna 4: Horário Específico Obrigatório
            fixos = sum(len(v) for v in d.horarios_especificos.values()) if d.tem_horarios_especificos else 0
            if d.aulas_fora:
                todas = d.aulas_fora >= d.aulas_semanais
                estado, rotulo = ("toda", "Fora") if todas else ("parte", f"{d.aulas_fora} fora")
                dica = f"{d.aulas_fora} de {d.aulas_semanais} aula(s) não entram no horário."
            elif fixos:
                estado, rotulo = "fixo", f"Fixo ({fixos})"
                dica = _resumo_horarios_especificos(d.horarios_especificos)
            else:
                estado, rotulo = "livre", "Livre"
                dica = "Clique para fixar horários ou deixar aulas fora do horário"
            btn_h = QPushButton(f"{rotulo}  ▾")
            btn_h.setToolTip(dica)
            btn_h.setCursor(Qt.CursorShape.PointingHandCursor)
            btn_h.setStyleSheet(_estilo_botao_horario(estado))
            btn_h.clicked.connect(lambda _=False, disc_obj=d, b=btn_h: self._menu_horario(disc_obj, b))
            btn_h.setFixedHeight(26)
            caixa_h = QWidget()
            caixa_h.setObjectName("ActCell")
            caixa_h.setStyleSheet("QWidget#ActCell { background: transparent; }")
            lay_h = QHBoxLayout(caixa_h)
            lay_h.setContentsMargins(6, 0, 6, 0)
            lay_h.addWidget(btn_h, 0, Qt.AlignmentFlag.AlignCenter)
            self.tbl_discs.setCellWidget(row, 4, caixa_h)

            # Coluna 5: Diagnóstico assistivo (incluindo Limite Atingido e AULA EXTRA!)
            diag_txt, diag_color = self._diagnostico_disciplina(d, turno, aloc_map)
            it_diag = QTableWidgetItem(diag_txt)
            it_diag.setFlags(it_diag.flags() & ~Qt.ItemFlag.ItemIsEditable)
            it_diag.setForeground(QColor(diag_color))
            self.tbl_discs.setItem(row, 5, it_diag)

            # Coluna 6: Ações
            act_w = QWidget()
            act_w.setObjectName("ActCell")
            act_w.setStyleSheet("QWidget#ActCell { background: transparent; }")
            act_lay = QHBoxLayout(act_w)
            act_lay.setContentsMargins(4, 2, 4, 2)
            act_lay.setSpacing(4)
            btn_ed = QPushButton("Editar")
            btn_ed.setStyleSheet("padding: 3px 8px; font-size: 8.5pt;")
            btn_ed.clicked.connect(lambda _=False, disc_obj=d: self._start_edit_disc(disc_obj))
            btn_rm = QPushButton("Excluir")
            btn_rm.setObjectName("DangerBtn")
            btn_rm.setStyleSheet("padding: 3px 8px; font-size: 8.5pt;")
            btn_rm.clicked.connect(lambda _=False, disc_id=d.id: self._delete_disciplina(disc_id))
            act_lay.addWidget(btn_ed)
            act_lay.addWidget(btn_rm)
            self.tbl_discs.setCellWidget(row, 6, act_w)
            self.tbl_discs.setRowHeight(row, 42)

    def _diagnostico_disciplina(
        self,
        disc: TurmaDisciplina,
        turno: Turno,
        aloc_map: dict[int, int],
    ) -> tuple[str, str]:
        if disc.professor_id is None or disc.professor_id not in self._profs_map:
            return "Sem professor", "#DC2626"
        prof = self._profs_map[disc.professor_id]
        if turno.id not in prof.turnos_efetivos() or len(prof.slots_disponiveis_no_turno(turno)) == 0:
            return f"Fora do turno {turno.nome}", "#DC2626"
        if disc.tem_horarios_especificos:
            intersec = disc.slots_especificos_validos(turno) & prof.slots_disponiveis_no_turno(turno)
            if len(intersec) < disc.aulas_programadas:
                return "Prof. indisp. no hor. obrigatório", "#DC2626"
        atrib = aloc_map.get(prof.id, 0) if prof.id is not None else 0
        if atrib > prof.carga_horaria:
            return f"AULA EXTRA (+{atrib - prof.carga_horaria} a.)", "#D97706"
        if atrib == prof.carga_horaria:
            return f"● Limite atingido ({atrib}/{prof.carga_horaria})", "#185A56"
        return "● OK", "#2F7D4F"

    # ------------------------------------------------------------------
    # HORÁRIOS ESPECÍFICOS OBRIGATÓRIOS
    # ------------------------------------------------------------------
    def _on_horario_espec_clicked(self, checked: bool) -> None:
        self.btn_escolher_hor.setVisible(checked)
        if checked:
            self._open_horarios_especificos_dialog()
            # Se o gestor cancelou sem marcar horários suficientes, desmarca a caixinha
            qtd = sum(len(v) for v in self._editing_horarios_especificos.values())
            if qtd < self.sp_disc_aulas.value():
                self.chk_horario_espec.setChecked(False)
                self.btn_escolher_hor.setVisible(False)
                self._editing_horarios_especificos = {}
        else:
            self._editing_horarios_especificos = {}
        self._update_hor_espec_resumo()

    def _open_horarios_especificos_dialog(self) -> None:
        turno = self._get_current_turno()
        if not turno:
            QMessageBox.warning(self, "CEEP Horário", "Selecione uma turma primeiro.")
            return
        dlg = HorariosEspecificosDialog(
            turno=turno,
            disciplina_nome=self.ed_disc_nome.text().strip() or "Nova Disciplina",
            aulas_semanais=self.sp_disc_aulas.value(),
            horarios_atuais=self._editing_horarios_especificos,
            parent=self,
        )
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self._editing_horarios_especificos = dlg.horarios_selecionados()
            self._update_hor_espec_resumo()

    def _opcoes_horario(self, disc: TurmaDisciplina) -> list[tuple[str, int | None]]:
        """Itens do menu da coluna Horário: (texto, aulas fora); None abre a escolha de horários fixos."""
        n = disc.aulas_semanais
        opcoes: list[tuple[str, int | None]] = [("Livre", 0), ("Horário obrigatório...", None)]
        opcoes += [(f"Deixar {k} aula{'s' if k > 1 else ''} fora", k) for k in range(1, n)]
        opcoes.append(("Matéria toda fora", n))
        return opcoes

    def _montar_menu_horario(self, disc: TurmaDisciplina) -> QMenu:
        menu = QMenu(self)
        menu.setWindowFlags(menu.windowFlags() | Qt.WindowType.FramelessWindowHint)
        menu.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        menu.setStyleSheet(ESTILO_MENU_HORARIO)
        fixo = disc.tem_horarios_especificos and any(disc.horarios_especificos.values())
        secao = ""
        for texto, fora in self._opcoes_horario(disc):
            if fora is None:
                estado, marcada, grupo = "fixo", fixo and not disc.aulas_fora, "ENTRA NO HORÁRIO"
            elif fora == 0:
                estado, marcada, grupo = "livre", not fixo and not disc.aulas_fora, "ENTRA NO HORÁRIO"
            else:
                estado = "toda" if fora >= disc.aulas_semanais else "parte"
                marcada, grupo = disc.aulas_fora == fora, "FICA DE FORA"
            if grupo != secao:
                if secao:
                    menu.addSeparator()
                menu.addAction(grupo).setEnabled(False)
                secao = grupo
            acao = menu.addAction(_bolinha(estado), f"{texto}   ✓" if marcada else texto)
            acao.setData(-1 if fora is None else fora)
        return menu

    def _menu_horario(self, disc: TurmaDisciplina, botao: QPushButton) -> None:
        escolhida = self._montar_menu_horario(disc).exec(botao.mapToGlobal(botao.rect().bottomLeft()))
        if escolhida is None:
            return
        if escolhida.data() < 0:
            self._edit_horarios_especificos_da_linha(disc)
        else:
            self._definir_aulas_fora(disc, escolhida.data())

    def _definir_aulas_fora(self, disc: TurmaDisciplina, fora: int) -> None:
        disc.aulas_fora = fora
        if fora == 0:  # "Livre" também solta os horários fixos
            disc.tem_horarios_especificos = False
            disc.horarios_especificos = {}
        self.db.save_disciplina(disc)
        self.refresh()
        self.data_changed.emit()

    def _edit_horarios_especificos_da_linha(self, disc: TurmaDisciplina) -> None:
        turno = self._get_current_turno()
        if not turno:
            return
        dlg = HorariosEspecificosDialog(
            turno=turno,
            disciplina_nome=disc.nome,
            aulas_semanais=max(1, disc.aulas_programadas),
            horarios_atuais=disc.horarios_especificos if disc.tem_horarios_especificos else {},
            parent=self,
        )
        if dlg.exec() == QDialog.DialogCode.Accepted:
            sel = dlg.horarios_selecionados()
            disc.tem_horarios_especificos = bool(sel)
            disc.horarios_especificos = sel
            self.db.save_disciplina(disc)
            self._load_turma_details()
            self.data_changed.emit()

    def _update_hor_espec_resumo(self) -> None:
        if self.chk_horario_espec.isChecked() and self._editing_horarios_especificos:
            self.lbl_hor_espec_resumo.setText(
                f"Horário obrigatório: {_resumo_horarios_especificos(self._editing_horarios_especificos)}"
            )
        else:
            self.lbl_hor_espec_resumo.setText("")

    # ------------------------------------------------------------------
    # CONFIRMAÇÃO DE AULA EXTRA
    # ------------------------------------------------------------------
    def _confirmar_aula_extra_se_necessario(
        self,
        prof_id: int | None,
        aulas_novas: int,
        disc_nome: str,
        excluir_disc_id: int | None = None,
    ) -> tuple[bool, bool]:
        """Retorna (autorizado, eh_aula_extra)."""
        if prof_id is None or prof_id not in self._profs_map:
            return True, False
        prof = self._profs_map[prof_id]
        aloc_atual = self.db.aulas_atribuidas_por_professor(excluir_disc_id=excluir_disc_id).get(prof_id, 0)
        total_apos = aloc_atual + aulas_novas

        if total_apos <= prof.carga_horaria:
            return True, False

        excesso = total_apos - prof.carga_horaria
        turma_obj = next((t for t in self.db.list_turmas() if t.id == self._current_turma_id), None)
        turma_txt = turma_obj.nome if turma_obj else "Turma atual"

        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Warning)
        box.setWindowTitle("Limite de Aulas Atingido — Confirmação de Aula Extra")
        box.setText(
            f"O(a) Prof. {prof.nome_exibicao} atingiu o limite programado de {prof.carga_horaria} aula(s) no cadastro!"
        )
        box.setInformativeText(
            f"• Aulas já programadas: {aloc_atual}\n"
            f"• Disciplina a incluir: {disc_nome} ({aulas_novas} aulas) na turma {turma_txt}\n"
            f"• Total resultante: {total_apos} aulas ({excesso} aula(s) além do limite cadastrado)\n\n"
            "Todas as aulas além do limite cadastrado serão acusadas como AULAS EXTRAS no relatório da escola.\n"
            "Deseja confirmar a inclusão como Aula Extra?"
        )
        btn_conf = box.addButton("Confirmar Aula Extra", QMessageBox.ButtonRole.AcceptRole)
        box.addButton("Cancelar", QMessageBox.ButtonRole.RejectRole)
        box.exec()
        if box.clickedButton() == btn_conf:
            return True, True
        return False, False

    # ------------------------------------------------------------------
    # AÇÕES TURMAS + PRÉ-PREENCHIMENTO BNCC
    # ------------------------------------------------------------------
    def _inserir_bncc_na_turma(self, turma_id: int) -> int:
        escola = self.db.get_escola()
        existentes = {d.nome.strip().lower() for d in self.db.list_disciplinas(turma_id=turma_id)}
        adicionadas = 0
        for nome_disc, aulas in bncc_por_nivel(escola.nivel_ensino):
            if nome_disc.strip().lower() in existentes:
                continue
            self.db.save_disciplina(
                TurmaDisciplina(
                    id=None,
                    turma_id=turma_id,
                    nome=nome_disc,
                    aulas_semanais=aulas,
                    professor_id=None,
                    priorizar_geminacao=(aulas >= 2),
                    max_aulas_dia=2,
                )
            )
            adicionadas += 1
        return adicionadas

    def _inserir_matriz_na_turma(self, turma_id: int, matriz: Matriz, serie: str) -> None:
        for nome, aulas in matriz.disciplinas_da_serie(serie):
            self.db.save_disciplina(
                TurmaDisciplina(
                    id=None,
                    turma_id=turma_id,
                    nome=nome,
                    aulas_semanais=aulas,
                    professor_id=None,
                    priorizar_geminacao=(aulas >= 2),
                    max_aulas_dia=2,
                )
            )

    def _add_turma(self) -> None:
        turnos = list(self._turnos_map.values())
        if not turnos:
            QMessageBox.warning(self, "CEEP Horário", "Cadastre e ative pelo menos um turno na Aba 1 primeiro.")
            return
        escola = self.db.get_escola()
        dlg = TurmaDialog(turnos, nivel_escola=escola.nivel_ensino, parent=self, db=self.db)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            nome, turno_id, preencher_bncc = dlg.values()
            nova_id = self.db.save_turma(Turma(id=None, nome=nome, turno_id=turno_id, contraturno_id=dlg.contraturno_id()))
            escolha = dlg.matriz_escolhida()
            if escolha:
                self._inserir_matriz_na_turma(nova_id, *escolha)
            elif preencher_bncc:
                self._inserir_bncc_na_turma(nova_id)
            self._current_turma_id = nova_id
            self.refresh()
            self.data_changed.emit()

    def _carregar_bncc_na_turma(self) -> None:
        if self._current_turma_id is None:
            QMessageBox.warning(self, "CEEP Horário", "Selecione ou cadastre uma turma primeiro.")
            return
        escola = self.db.get_escola()
        qtd = self._inserir_bncc_na_turma(self._current_turma_id)
        self.refresh()
        self.data_changed.emit()
        if qtd > 0:
            QMessageBox.information(
                self,
                "BNCC Carregada",
                f"Foram adicionadas {qtd} disciplina(s) da BNCC ({escola.nivel_ensino}) na turma selecionada!",
            )
        else:
            QMessageBox.information(
                self,
                "BNCC",
                f"Todas as disciplinas da BNCC ({escola.nivel_ensino}) já estão cadastradas nesta turma.",
            )

    def _edit_turma(self) -> None:
        if self._current_turma_id is None:
            return
        turmas = [t for t in self.db.list_turmas() if t.id == self._current_turma_id]
        if not turmas:
            return
        escola = self.db.get_escola()
        dlg = TurmaDialog(list(self._turnos_map.values()), nivel_escola=escola.nivel_ensino, turma=turmas[0], parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            nome, turno_id, _ = dlg.values()
            turmas[0].nome = nome
            turmas[0].turno_id = turno_id
            turmas[0].contraturno_id = dlg.contraturno_id()
            self.db.save_turma(turmas[0])
            self.refresh()
            self.data_changed.emit()

    def _delete_turma(self) -> None:
        if self._current_turma_id is None:
            return
        turmas = [t for t in self.db.list_turmas() if t.id == self._current_turma_id]
        if not turmas:
            return
        resp = QMessageBox.question(
            self,
            "Excluir Turma",
            f"Deseja excluir a turma '{turmas[0].nome}' e todas as suas disciplinas?",
        )
        if resp == QMessageBox.StandardButton.Yes:
            self.db.delete_turma(self._current_turma_id)
            self._current_turma_id = None
            self.refresh()
            self.data_changed.emit()

    def _duplicar_turma(self) -> None:
        if self._current_turma_id is None:
            return
        origem_list = [t for t in self.db.list_turmas() if t.id == self._current_turma_id]
        if not origem_list:
            return
        origem = origem_list[0]
        escola = self.db.get_escola()
        dlg = TurmaDialog(list(self._turnos_map.values()), nivel_escola=escola.nivel_ensino, parent=self)
        dlg.setWindowTitle(f"Duplicar Matriz de '{origem.nome}'")
        dlg.ed_nome.setText(f"{origem.nome} (Cópia)")
        dlg.chk_bncc.setChecked(False)
        dlg.chk_bncc.setVisible(False)
        idx = dlg.cmb_turno.findData(origem.turno_id)
        if idx >= 0:
            dlg.cmb_turno.setCurrentIndex(idx)
        contra = dlg.cmb_contra.findData(origem.contraturno_id)
        if contra >= 0:
            dlg.cmb_contra.setCurrentIndex(contra)
            dlg.chk_contra.setChecked(True)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            nome, turno_id, _ = dlg.values()
            nova_id = self.db.save_turma(Turma(id=None, nome=nome, turno_id=turno_id, contraturno_id=dlg.contraturno_id()))
            for d in self.db.list_disciplinas(turma_id=origem.id):
                self.db.save_disciplina(
                    TurmaDisciplina(
                        id=None,
                        turma_id=nova_id,
                        nome=d.nome,
                        aulas_semanais=d.aulas_semanais,
                        aulas_fora=d.aulas_fora,
                        professor_id=d.professor_id,
                        priorizar_geminacao=d.priorizar_geminacao,
                        max_aulas_dia=d.max_aulas_dia,
                        cor=d.cor,
                        tem_horarios_especificos=d.tem_horarios_especificos,
                        horarios_especificos=dict(d.horarios_especificos),
                    )
                )
            self._current_turma_id = nova_id
            self.refresh()
            self.data_changed.emit()

    # ------------------------------------------------------------------
    # AÇÕES DISCIPLINAS
    # ------------------------------------------------------------------
    def _start_edit_disc(self, disc: TurmaDisciplina) -> None:
        self._editing_disc_id = disc.id
        self.ed_disc_nome.setText(disc.nome)
        self.sp_disc_aulas.setValue(disc.aulas_semanais)
        self.chk_geminada.setChecked(disc.priorizar_geminacao)
        self.sp_max_dia.setValue(disc.max_aulas_dia)
        self.chk_horario_espec.setChecked(disc.tem_horarios_especificos)
        self.btn_escolher_hor.setVisible(disc.tem_horarios_especificos)
        self._editing_horarios_especificos = {k: list(v) for k, v in disc.horarios_especificos.items()}
        self._update_hor_espec_resumo()
        idx = self.cmb_disc_prof.findData(disc.professor_id)
        self.cmb_disc_prof.setCurrentIndex(idx if idx >= 0 else 0)
        self.btn_add_disc.setText("Salvar Alterações")
        self.btn_cancelar_ed.setVisible(True)
        self._update_prof_limit_hint()
        self.ed_disc_nome.setFocus()

    def _reset_disc_form(self) -> None:
        self._editing_disc_id = None
        self._editing_horarios_especificos = {}
        self.ed_disc_nome.clear()
        self.sp_disc_aulas.setValue(2)
        self.chk_geminada.setChecked(True)
        self.sp_max_dia.setValue(2)
        self.chk_horario_espec.setChecked(False)
        self.btn_escolher_hor.setVisible(False)
        self.lbl_hor_espec_resumo.setText("")
        self.cmb_disc_prof.setCurrentIndex(0)
        self.btn_add_disc.setText("+ Adicionar Disciplina")
        self.btn_cancelar_ed.setVisible(False)
        self._update_prof_limit_hint()

    def _save_disciplina(self) -> None:
        self.sp_disc_aulas.interpretText()
        self.sp_max_dia.interpretText()
        if self._current_turma_id is None:
            QMessageBox.warning(self, "CEEP Horário", "Cadastre ou selecione uma turma primeiro.")
            return
        nome = self.ed_disc_nome.text().strip()
        if not nome:
            QMessageBox.warning(self, "CEEP Horário", "Informe o nome da disciplina.")
            return

        aulas = self.sp_disc_aulas.value()
        prof_raw = self.cmb_disc_prof.currentData()
        prof_id = int(prof_raw) if prof_raw is not None else None

        # Valida horários específicos se marcado
        tem_espec = self.chk_horario_espec.isChecked()
        if tem_espec:
            qtd_slots = sum(len(v) for v in self._editing_horarios_especificos.values())
            if qtd_slots < aulas:
                QMessageBox.warning(
                    self,
                    "Horários Obrigatórios Insuficientes",
                    f"Marque pelo menos {aulas} horário(s) específicos para '{nome}' antes de salvar.",
                )
                self._open_horarios_especificos_dialog()
                return

        # Confirmação obrigatória de Aula Extra se ultrapassar o limite do professor!
        ok_extra, eh_extra = self._confirmar_aula_extra_se_necessario(
            prof_id=prof_id,
            aulas_novas=aulas,
            disc_nome=nome,
            excluir_disc_id=self._editing_disc_id,
        )
        if not ok_extra:
            return

        disc_id = self.db.save_disciplina(
            TurmaDisciplina(
                id=self._editing_disc_id,
                turma_id=self._current_turma_id,
                nome=nome,
                aulas_semanais=aulas,
                professor_id=prof_id,
                priorizar_geminacao=self.chk_geminada.isChecked(),
                max_aulas_dia=self.sp_max_dia.value(),
                tem_horarios_especificos=tem_espec,
                horarios_especificos=dict(self._editing_horarios_especificos) if tem_espec else {},
                eh_aula_extra=eh_extra,
                aulas_fora=next(
                    (d.aulas_fora for d in self.db.list_disciplinas() if d.id == self._editing_disc_id), 0
                ),
            )
        )
        self._reset_disc_form()
        self.refresh()
        self.data_changed.emit()
        self._avisar_choques(disc_id)

    def _on_inline_prof_changed(self, disc: TurmaDisciplina, combo: QComboBox) -> None:
        novo_raw = combo.currentData()
        novo_prof = int(novo_raw) if novo_raw is not None else None
        if novo_prof == disc.professor_id:
            return

        ok_extra, eh_extra = self._confirmar_aula_extra_se_necessario(
            prof_id=novo_prof,
            aulas_novas=disc.aulas_semanais,
            disc_nome=disc.nome,
            excluir_disc_id=disc.id,
        )
        if not ok_extra:
            # Reverte seleção no ComboBox se o gestor cancelou a Aula Extra
            combo.blockSignals(True)
            idx_ant = combo.findData(disc.professor_id)
            combo.setCurrentIndex(idx_ant if idx_ant >= 0 else 0)
            combo.blockSignals(False)
            return

        disc.professor_id = novo_prof
        disc.eh_aula_extra = eh_extra
        self.db.save_disciplina(disc)
        self._load_turma_details()
        self.data_changed.emit()
        self._avisar_choques(disc.id)

    def _delete_disciplina(self, disc_id: int) -> None:
        self.db.delete_disciplina(disc_id)
        if self._editing_disc_id == disc_id:
            self._reset_disc_form()
        self.refresh()
        self.data_changed.emit()
