"""Grade visual interativa do horário escolar com suporte a geminação, cadeado e troca assistida."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QAction, QColor
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMenu,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ceep_horario.constants import DIA_NOME
from ceep_horario.models import HorarioSlot, Professor, Turma, TurmaDisciplina, Turno, COR_SEM_PROFESSOR, SEM_PROFESSOR


def _tinted_bg(hex_color: str, geminada: bool) -> str:
    c = QColor(hex_color or "#1F6F6A")
    if not c.isValid():
        c = QColor("#1F6F6A")
    alpha = 0.14 if geminada else 0.08
    r = int(255 * (1 - alpha) + c.red() * alpha)
    g = int(255 * (1 - alpha) + c.green() * alpha)
    b = int(255 * (1 - alpha) + c.blue() * alpha)
    return f"rgb({r}, {g}, {b})"


class ScheduleGridWidget(QWidget):
    """Exibe grade Dias × Aulas (por Turma ou por Professor) com troca assistida e fixação."""

    swap_requested = Signal(tuple, tuple)  # ((dia_o, aula_o), (dia_d, aula_d))
    toggle_lock_requested = Signal(int, int)  # (dia, aula)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._interactive = False
        self._selected_slot: tuple[int, int] | None = None
        self._row_to_aula: dict[int, int] = {}
        self._col_to_dia: dict[int, int] = {}
        self._turno: Turno | None = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        self.hint_label = QLabel("")
        self.hint_label.setObjectName("SubTitle")
        self.hint_label.setWordWrap(True)
        layout.addWidget(self.hint_label)

        self.table = QTableWidget()
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionMode(QTableWidget.SelectionMode.NoSelection)
        self.table.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.cellClicked.connect(self._on_cell_clicked)
        self.table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._on_context_menu)
        layout.addWidget(self.table, 1)

    def render_turma_grid(
        self,
        turno: Turno,
        slots_turma: list[HorarioSlot],
        profs_map: dict[int, Professor],
        discs_map: dict[int, TurmaDisciplina],
        interactive: bool = True,
        conflitos: dict[tuple[int, int], str] | None = None,
    ) -> None:
        self._interactive = interactive
        self._selected_slot = None
        self._turno = turno
        self.hint_label.setText(
            "Edição assistida ativa: clique em uma aula e depois em outro horário para trocar com validação "
            "instantânea de ZERO choques. Botão direito na aula para fixar/desfixar."
            if interactive
            else ""
        )

        grid = {(s.dia, s.aula): s for s in slots_turma}
        dias = sorted(turno.dias_semana)
        max_aulas = turno.max_aulas_dia()

        # Identifica blocos geminados (topo e base do par)
        gem_top: set[tuple[int, int]] = set()
        gem_bot: set[tuple[int, int]] = set()
        for dia in dias:
            for a in range(1, max_aulas):
                s1, s2 = grid.get((dia, a)), grid.get((dia, a + 1))
                if s1 and s2 and s1.disciplina_id == s2.disciplina_id:
                    gem_top.add((dia, a))
                    gem_bot.add((dia, a + 1))

        self._setup_table_structure(turno, dias, max_aulas)

        for row, aula in self._row_to_aula.items():
            for col, dia in self._col_to_dia.items():
                if aula > turno.aulas_no_dia(dia):
                    self._set_disabled_cell(row, col)
                    continue
                slot = grid.get((dia, aula))
                if not slot:
                    self._set_empty_cell(row, col, interactive)
                else:
                    disc = discs_map.get(slot.disciplina_id)
                    prof = profs_map.get(slot.professor_id)
                    is_gem = (dia, aula) in gem_top or (dia, aula) in gem_bot
                    gem_lbl = "GEMINADA" if is_gem else ""
                    lock_txt = "[FIXA] " if slot.fixo else ""
                    motivo = (conflitos or {}).get((dia, aula), "")
                    if motivo:
                        lock_txt = "⚠ " + lock_txt
                    self._set_filled_cell(
                        row=row,
                        col=col,
                        title=f"{lock_txt}{disc.nome if disc else 'Disciplina'}",
                        subtitle=prof.nome_exibicao if prof else SEM_PROFESSOR,
                        cor=prof.cor if prof else COR_SEM_PROFESSOR,
                        gem_badge=gem_lbl,
                        is_gem=is_gem,
                    )
                    if motivo:
                        card = self.table.cellWidget(row, col)
                        base = card.property("baseStyle") + " border: 3px solid #DC2626;"
                        card.setProperty("baseStyle", base)
                        card.setStyleSheet(f"QFrame {{ {base} }}")
                        card.setToolTip(motivo)

    def render_professor_grid(
        self,
        turnos: list[Turno],
        professor: Professor,
        slots_prof: list[HorarioSlot],
        turmas_map: dict[int, Turma],
        discs_map: dict[int, TurmaDisciplina],
    ) -> None:
        """Semana do professor com todos os turnos, um embaixo do outro."""
        self._interactive = False
        self._selected_slot = None
        self._turno = None
        self.hint_label.setText(
            f"Visualização individual do(a) Prof. {professor.nome_exibicao} em todos os turnos "
            "(células em cinza claro indicam horários em que o professor está indisponível)."
        )

        self.table.clear()
        self.table.clearSpans()
        self._row_to_aula.clear()
        self._col_to_dia.clear()
        dias = sorted({d for t in turnos for d in t.dias_semana})
        self.table.setRowCount(sum(t.max_aulas_dia() + 1 for t in turnos))
        self.table.setColumnCount(len(dias) + 1)
        self.table.setHorizontalHeaderLabels(["Horário / Aula"] + [DIA_NOME[d] for d in dias])
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        for col, dia in enumerate(dias, start=1):
            self._col_to_dia[col] = dia
            self.table.horizontalHeader().setSectionResizeMode(col, QHeaderView.ResizeMode.Stretch)

        row = 0
        for turno in turnos:
            grid = {(s.dia, s.aula): s for s in slots_prof if s.turno_id == turno.id}
            disp = professor.slots_disponiveis_no_turno(turno)
            self.table.setSpan(row, 0, 1, len(dias) + 1)
            faixa = self._item_fixo(turno.nome.upper(), "#16233A", "#FFFFFF")
            self.table.setItem(row, 0, faixa)
            self.table.setRowHeight(row, 26)
            row += 1
            for aula in range(1, turno.max_aulas_dia() + 1):
                ini, fim = turno.horario_texto(aula)
                rotulo = f"{aula}ª Aula\n{ini} - {fim}" if ini and fim else f"{aula}ª Aula"
                self.table.setItem(row, 0, self._item_fixo(rotulo, "#FAF9F6", "#1E293B"))
                self.table.setRowHeight(row, 50)
                for col, dia in self._col_to_dia.items():
                    if dia not in turno.dias_semana or aula > turno.aulas_no_dia(dia):
                        self._set_disabled_cell(row, col)
                        continue
                    slot = grid.get((dia, aula))
                    if slot:
                        tm = turmas_map.get(slot.turma_id)
                        dc = discs_map.get(slot.disciplina_id)
                        geminada = any(
                            (v := grid.get((dia, aula + passo))) is not None
                            and (v.turma_id, v.disciplina_id) == (slot.turma_id, slot.disciplina_id)
                            for passo in (-1, 1)
                        )
                        self._set_filled_cell(
                            row=row,
                            col=col,
                            title=tm.nome if tm else "Turma",
                            subtitle=dc.nome if dc else "Disciplina",
                            cor=professor.cor,
                            gem_badge="GEMINADA" if geminada else "",
                            is_gem=geminada,
                            compacta=True,
                        )
                    elif (dia, aula) not in disp:
                        self.table.setItem(row, col, self._item_fixo("Indisponível", "#F1EEE6", "#94A3B8"))
                    else:
                        self._set_empty_cell(row, col, False, text="Disponível")
                row += 1

    @staticmethod
    def _item_fixo(texto: str, fundo: str, cor: str) -> QTableWidgetItem:
        item = QTableWidgetItem(texto)
        item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
        item.setBackground(QColor(fundo))
        item.setForeground(QColor(cor))
        fonte = item.font()
        fonte.setBold(True)
        item.setFont(fonte)
        return item

    def _setup_table_structure(self, turno: Turno, dias: list[int], max_aulas: int) -> None:
        self.table.clear()
        self.table.clearSpans()
        self._row_to_aula.clear()
        self._col_to_dia.clear()

        has_break = turno.intervalo_apos_aula > 0 and turno.intervalo_apos_aula < max_aulas
        total_rows = max_aulas + (1 if has_break else 0)
        self.table.setRowCount(total_rows)
        self.table.setColumnCount(len(dias) + 1)

        headers = ["Horário / Aula"] + [DIA_NOME[d] for d in dias]
        self.table.setHorizontalHeaderLabels(headers)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        for col, dia in enumerate(dias, start=1):
            self._col_to_dia[col] = dia
            self.table.horizontalHeader().setSectionResizeMode(col, QHeaderView.ResizeMode.Stretch)

        row_idx = 0
        for aula in range(1, max_aulas + 1):
            self._row_to_aula[row_idx] = aula
            ini, fim = turno.horario_texto(aula)
            lbl_txt = f"{aula}ª Aula\n{ini} - {fim}" if ini and fim else f"{aula}ª Aula"
            item_h = QTableWidgetItem(lbl_txt)
            item_h.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            item_h.setBackground(QColor("#FAF9F6"))
            item_h.setForeground(QColor("#1E293B"))
            f = item_h.font()
            f.setBold(True)
            item_h.setFont(f)
            self.table.setItem(row_idx, 0, item_h)
            self.table.setRowHeight(row_idx, 82)
            row_idx += 1

            if has_break and aula == turno.intervalo_apos_aula:
                self.table.setSpan(row_idx, 0, 1, len(dias) + 1)
                brk = QTableWidgetItem(f"—  INTERVALO / RECREIO ({turno.duracao_intervalo} minutos)  —")
                brk.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                brk.setBackground(QColor("#FEF3C7"))
                brk.setForeground(QColor("#92400E"))
                fb = brk.font()
                fb.setBold(True)
                brk.setFont(fb)
                self.table.setItem(row_idx, 0, brk)
                self.table.setRowHeight(row_idx, 30)
                row_idx += 1

    def _set_disabled_cell(self, row: int, col: int) -> None:
        item = QTableWidgetItem("—")
        item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
        item.setBackground(QColor("#FAF9F6"))
        item.setForeground(QColor("#D6D1C4"))
        self.table.setItem(row, col, item)

    def _set_empty_cell(self, row: int, col: int, interactive: bool, text: str = "Horário livre") -> None:
        card = QFrame()
        card.setProperty("cellType", "empty")
        card.setStyleSheet(
            "QFrame { background: #FFFFFF; border: 1px dashed #E4E0D6; border-radius: 6px; margin: 3px; }"
            + ("QFrame:hover { border-color: #B9D8D4; background: #FAF9F6; }" if interactive else "")
        )
        lay = QVBoxLayout(card)
        lay.setContentsMargins(6, 4, 6, 4)
        lbl = QLabel(text)
        lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lbl.setStyleSheet("color: #94A3B8; font-style: italic; font-size: 8.5pt; border: none; background: transparent;")
        lay.addWidget(lbl)
        self.table.setCellWidget(row, col, card)

    def _set_filled_cell(
        self,
        row: int,
        col: int,
        title: str,
        subtitle: str,
        cor: str,
        gem_badge: str,
        is_gem: bool,
        compacta: bool = False,
    ) -> None:
        margem = 1 if compacta else 3
        bg = _tinted_bg(cor, is_gem)
        card = QFrame()
        card.setProperty("baseStyle", f"background-color: {bg}; border: 1px solid #D6D1C4; border-left: 5px solid {cor}; border-radius: 6px; margin: {margem}px;")
        card.setStyleSheet(f"QFrame {{ {card.property('baseStyle')} }}")

        lay = QVBoxLayout(card)
        lay.setContentsMargins(8, *((0, 6, 0) if compacta else (5, 6, 5)))
        lay.setSpacing(0 if compacta else 2)

        top = QHBoxLayout()
        top.setSpacing(4)
        lbl_t = QLabel(title)
        lbl_t.setStyleSheet("font-weight: 700; font-size: 9pt; color: #16233A; border: none; background: transparent;")
        lbl_t.setWordWrap(True)
        top.addWidget(lbl_t, 1)

        if gem_badge:
            badge = QLabel("G")
            badge.setToolTip("Aula Geminada (bloco consecutivo)")
            badge.setStyleSheet(
                "background-color: #1F6F6A; color: #FFFFFF; font-size: 7pt; font-weight: 700; "
                "padding: 1px 5px; border-radius: 4px; border: none;"
            )
        lay.addLayout(top)
        base_row = QHBoxLayout()
        base_row.setSpacing(4)

        lbl_s = QLabel(subtitle)
        lbl_s.setStyleSheet("font-size: 8.5pt; color: #334155; border: none; background: transparent;")
        base_row.addWidget(lbl_s, 1)
        if gem_badge:
            base_row.addWidget(badge)
        lay.addLayout(base_row)

        self.table.setCellWidget(row, col, card)

    def _highlight_selected(self, slot_key: tuple[int, int] | None) -> None:
        for row, aula in self._row_to_aula.items():
            for col, dia in self._col_to_dia.items():
                w = self.table.cellWidget(row, col)
                if not isinstance(w, QFrame):
                    continue
                is_sel = slot_key == (dia, aula)
                base = w.property("baseStyle")
                if base:
                    if is_sel:
                        w.setStyleSheet(f"QFrame {{ {base} border: 2px solid #1F6F6A; }}")
                    else:
                        w.setStyleSheet(f"QFrame {{ {base} }}")
                else:
                    if is_sel:
                        w.setStyleSheet("QFrame { background: #EEF6F5; border: 2px solid #1F6F6A; border-radius: 6px; margin: 3px; }")
                    else:
                        w.setStyleSheet("QFrame { background: #FFFFFF; border: 1px dashed #E4E0D6; border-radius: 6px; margin: 3px; }")

    def _on_cell_clicked(self, row: int, col: int) -> None:
        if not self._interactive:
            return
        if row not in self._row_to_aula or col not in self._col_to_dia:
            return
        aula = self._row_to_aula[row]
        dia = self._col_to_dia[col]
        if self._turno and aula > self._turno.aulas_no_dia(dia):
            return

        clicado = (dia, aula)
        if self._selected_slot is None:
            self._selected_slot = clicado
            self._highlight_selected(clicado)
        elif self._selected_slot == clicado:
            self._selected_slot = None
            self._highlight_selected(None)
        else:
            origem = self._selected_slot
            self._selected_slot = None
            self._highlight_selected(None)
            self.swap_requested.emit(origem, clicado)

    def _on_context_menu(self, pos) -> None:
        if not self._interactive:
            return
        idx = self.table.indexAt(pos)
        if not idx.isValid():
            return
        row, col = idx.row(), idx.column()
        if row not in self._row_to_aula or col not in self._col_to_dia:
            return
        dia = self._col_to_dia[col]
        aula = self._row_to_aula[row]
        menu = QMenu(self)
        act_lock = QAction("Fixar / Desfixar esta aula na geração", self)
        act_lock.triggered.connect(lambda: self.toggle_lock_requested.emit(dia, aula))
        menu.addAction(act_lock)
        menu.exec(self.table.viewport().mapToGlobal(pos))
