"""Diálogo interativo para marcar horários específicos obrigatórios de uma disciplina na grade do turno."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ceep_horario.constants import DIA_CURTO, DIA_NOME
from ceep_horario.models import Turno


class HorariosEspecificosDialog(QDialog):
    """Permite selecionar exatamente em quais (Dia, Aula) do turno a disciplina deve ser ofertada."""

    def __init__(
        self,
        turno: Turno,
        disciplina_nome: str,
        aulas_semanais: int,
        horarios_atuais: dict[int, list[int]] | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.turno = turno
        self.aulas_semanais = max(1, int(aulas_semanais))
        self._selected: set[tuple[int, int]] = set()
        self._buttons: dict[tuple[int, int], QPushButton] = {}

        if horarios_atuais:
            validos = set(turno.slots_validos())
            for dia, aulas in horarios_atuais.items():
                for aula in aulas:
                    if (int(dia), int(aula)) in validos:
                        self._selected.add((int(dia), int(aula)))

        self.setWindowTitle(f"Horários Obrigatórios — {disciplina_nome or 'Disciplina'} ({turno.nome})")
        self.resize(680, 480)
        self._build_ui(disciplina_nome or "Disciplina")
        self._update_counter()

    def _build_ui(self, disciplina_nome: str) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(10)

        lbl_t = QLabel(f"Horários Específicos Obrigatórios — {disciplina_nome}")
        lbl_t.setObjectName("SectionTitle")
        lbl_sub = QLabel(
            f"Turno: {self.turno.nome}  |  Marque os horários em que esta disciplina DEVE obrigatoriamente ser ofertada "
            f"(selecione pelo menos {self.aulas_semanais} horário(s)). Se marcar exatamente {self.aulas_semanais}, "
            "a disciplina ficará fixada nesses horários; se marcar mais, o gerador escolherá somente dentro deles."
        )
        lbl_sub.setObjectName("SubTitle")
        lbl_sub.setWordWrap(True)
        root.addWidget(lbl_t)
        root.addWidget(lbl_sub)

        top_bar = QHBoxLayout()
        self.lbl_count = QLabel("")
        self.lbl_count.setObjectName("BadgeInfo")
        top_bar.addWidget(self.lbl_count)
        top_bar.addStretch()
        btn_limpar = QPushButton("Limpar Seleção")
        btn_limpar.clicked.connect(self._clear_all)
        top_bar.addWidget(btn_limpar)
        root.addLayout(top_bar)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setStyleSheet("QScrollArea { border: 1px solid #E2E8F0; border-radius: 8px; background: #FFFFFF; }")

        host = QWidget()
        grid = QGridLayout(host)
        grid.setSpacing(6)
        grid.setContentsMargins(10, 10, 10, 10)

        dias = sorted(self.turno.dias_semana)
        max_aulas = self.turno.max_aulas_dia()

        lbl_c = QLabel("Aula \\ Dia")
        lbl_c.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lbl_c.setStyleSheet("font-weight: 700; color: #475569;")
        grid.addWidget(lbl_c, 0, 0)

        for col, dia in enumerate(dias, start=1):
            btn_d = QPushButton(DIA_CURTO[dia])
            btn_d.setToolTip(f"Alternar toda {DIA_NOME[dia]}")
            btn_d.setStyleSheet(
                "QPushButton { background: #E2E8F0; color: #1E293B; border: none; padding: 6px; font-weight: 700; }"
                "QPushButton:hover { background: #CBD5E1; }"
            )
            btn_d.clicked.connect(lambda _=False, d=dia: self._toggle_day(d))
            grid.addWidget(btn_d, 0, col)

        for aula in range(1, max_aulas + 1):
            ini, fim = self.turno.horario_texto(aula)
            txt = f"{aula}ª ({ini})" if ini else f"{aula}ª Aula"
            btn_a = QPushButton(txt)
            btn_a.setToolTip(f"Alternar a {aula}ª aula em todos os dias")
            btn_a.setStyleSheet(
                "QPushButton { background: #F1F5F9; color: #334155; border: 1px solid #E2E8F0; padding: 5px 8px; font-weight: 600; }"
                "QPushButton:hover { background: #E2E8F0; }"
            )
            btn_a.clicked.connect(lambda _=False, a=aula: self._toggle_aula(a))
            grid.addWidget(btn_a, aula, 0)

            for col, dia in enumerate(dias, start=1):
                if aula > self.turno.aulas_no_dia(dia):
                    lbl_na = QLabel("—")
                    lbl_na.setAlignment(Qt.AlignmentFlag.AlignCenter)
                    lbl_na.setStyleSheet("color: #CBD5E1;")
                    grid.addWidget(lbl_na, aula, col)
                    continue

                ativo = (dia, aula) in self._selected
                btn = QPushButton()
                btn.setMinimumHeight(34)
                self._style_btn(btn, ativo)
                btn.clicked.connect(lambda _=False, d=dia, a=aula, b=btn: self._toggle_slot(d, a, b))
                self._buttons[(dia, aula)] = btn
                grid.addWidget(btn, aula, col)

        scroll.setWidget(host)
        root.addWidget(scroll, 1)

        btns = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        btns.button(QDialogButtonBox.StandardButton.Ok).setText("Confirmar Horários")
        btns.button(QDialogButtonBox.StandardButton.Ok).setObjectName("SuccessBtn")
        btns.button(QDialogButtonBox.StandardButton.Cancel).setText("Cancelar")
        btns.accepted.connect(self._validate_accept)
        btns.rejected.connect(self.reject)
        root.addWidget(btns)

    @staticmethod
    def _style_btn(btn: QPushButton, ativo: bool) -> None:
        if ativo:
            btn.setText("Obrigatório")
            btn.setStyleSheet(
                "QPushButton { background-color: #2563EB; color: #FFFFFF; border: 1.5px solid #1D4ED8; "
                "border-radius: 5px; font-weight: 700; font-size: 8.5pt; padding: 4px; }"
                "QPushButton:hover { background-color: #1D4ED8; }"
            )
        else:
            btn.setText("—")
            btn.setStyleSheet(
                "QPushButton { background-color: #F8FAFC; color: #94A3B8; border: 1px solid #E2E8F0; "
                "border-radius: 5px; font-weight: 600; font-size: 8.5pt; padding: 4px; }"
                "QPushButton:hover { background-color: #E2E8F0; color: #334155; }"
            )

    def _toggle_slot(self, dia: int, aula: int, btn: QPushButton) -> None:
        key = (dia, aula)
        if key in self._selected:
            self._selected.remove(key)
            self._style_btn(btn, False)
        else:
            self._selected.add(key)
            self._style_btn(btn, True)
        self._update_counter()

    def _toggle_day(self, dia: int) -> None:
        max_a = self.turno.aulas_no_dia(dia)
        todos = all((dia, a) in self._selected for a in range(1, max_a + 1))
        for a in range(1, max_a + 1):
            if todos:
                self._selected.discard((dia, a))
            else:
                self._selected.add((dia, a))
            btn = self._buttons.get((dia, a))
            if btn:
                self._style_btn(btn, not todos)
        self._update_counter()

    def _toggle_aula(self, aula: int) -> None:
        dias_v = [d for d in self.turno.dias_semana if aula <= self.turno.aulas_no_dia(d)]
        todos = all((d, aula) in self._selected for d in dias_v)
        for d in dias_v:
            if todos:
                self._selected.discard((d, aula))
            else:
                self._selected.add((d, aula))
            btn = self._buttons.get((d, aula))
            if btn:
                self._style_btn(btn, not todos)
        self._update_counter()

    def _clear_all(self) -> None:
        self._selected.clear()
        for btn in self._buttons.values():
            self._style_btn(btn, False)
        self._update_counter()

    def _update_counter(self) -> None:
        qtd = len(self._selected)
        self.lbl_count.setText(f"Selecionados: {qtd} horário(s)  |  Mínimo necessário: {self.aulas_semanais}")
        if qtd < self.aulas_semanais:
            self.lbl_count.setObjectName("BadgeWarn")
        else:
            self.lbl_count.setObjectName("BadgeOk")
        self.lbl_count.style().unpolish(self.lbl_count)
        self.lbl_count.style().polish(self.lbl_count)

    def _validate_accept(self) -> None:
        if len(self._selected) < self.aulas_semanais:
            QMessageBox.warning(
                self,
                "Horários Insuficientes",
                f"Esta disciplina possui {self.aulas_semanais} aula(s) semanais.\n"
                f"Marque pelo menos {self.aulas_semanais} horário(s) obrigatórios (atualmente: {len(self._selected)}).",
            )
            return
        self.accept()

    def horarios_selecionados(self) -> dict[int, list[int]]:
        mapa: dict[int, list[int]] = {}
        for dia, aula in sorted(self._selected):
            mapa.setdefault(dia, []).append(aula)
        return mapa
