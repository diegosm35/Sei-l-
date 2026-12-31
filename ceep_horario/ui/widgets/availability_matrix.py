"""Widget interativo de matriz de disponibilidade e prioridade (3 níveis) por turno, dia e aula."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ceep_horario.constants import DIA_CURTO, DIA_NOME
from ceep_horario.models import Turno

# Estados possíveis de cada horário:
# 0 = Indisponível (bloqueado)
# 1 = Disponível / Alternativo (verde)
# 2 = Preferencial / Prioritário pelo Ranking (azul destaque)
STATE_INDISP = 0
STATE_LIVRE = 1
STATE_PREF = 2


class AvailabilityMatrixWidget(QWidget):
    """Permite marcar horários em 3 níveis (Preferencial / Livre / Indisponível) por Turno × Dia × Aula."""

    availability_changed = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._turnos: list[Turno] = []
        self._turnos_ativos_prof: set[int] = set()
        # {turno_id: {dia: {aula: estado (0, 1 ou 2)}}}
        self._state: dict[int, dict[int, dict[int, int]]] = {}
        self._buttons: dict[tuple[int, int, int], QPushButton] = {}

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        info = QLabel(
            "Clique nas células para alternar: Preferencial (azul — prioridade máxima pelo Ranking 1-150) → "
            "Livre (verde — aceita se ceder a ranking melhor) → Indisp. (cinza — bloqueado). "
            "Clique no cabeçalho de dia ou aula para alternar toda a coluna/linha."
        )
        info.setObjectName("SubTitle")
        info.setWordWrap(True)
        layout.addWidget(info)

        self.tabs = QTabWidget()
        layout.addWidget(self.tabs, 1)

    def set_context(
        self,
        turnos: list[Turno],
        turnos_prof: list[int],
        disponibilidade: dict[int, dict[int, list[int]]],
        preferencias: dict[int, dict[int, list[int]]] | None = None,
    ) -> None:
        self._turnos = [t for t in turnos if t.ativo and t.id is not None]
        self._turnos_ativos_prof = set(turnos_prof)
        prefs_all = preferencias or {}
        self._state = {}
        for t in self._turnos:
            assert t.id is not None
            d_map: dict[int, dict[int, int]] = {}
            raw_disp = disponibilidade.get(t.id, {})
            raw_pref = prefs_all.get(t.id, {})
            for dia in t.dias_semana:
                max_a = t.aulas_no_dia(dia)
                disp_set = {int(a) for a in raw_disp.get(dia, []) if 1 <= int(a) <= max_a}
                pref_set = {int(a) for a in raw_pref.get(dia, []) if int(a) in disp_set}
                a_map: dict[int, int] = {}
                for aula in range(1, max_a + 1):
                    if aula in pref_set:
                        a_map[aula] = STATE_PREF
                    elif aula in disp_set:
                        a_map[aula] = STATE_LIVRE
                    else:
                        a_map[aula] = STATE_INDISP
                d_map[dia] = a_map
            self._state[t.id] = d_map
        self._rebuild()

    def apply_quick_days(self, dias_marcados: set[int], turnos_marcados: set[int]) -> None:
        """Sincroniza a matriz quando o gestor marca/desmarca turnos ou dias gerais."""
        self._turnos_ativos_prof = set(turnos_marcados)
        for t in self._turnos:
            assert t.id is not None
            t_map = self._state.setdefault(t.id, {})
            if t.id not in self._turnos_ativos_prof:
                self._state[t.id] = {
                    d: {a: STATE_INDISP for a in range(1, t.aulas_no_dia(d) + 1)}
                    for d in t.dias_semana
                }
                continue
            for dia in t.dias_semana:
                max_a = t.aulas_no_dia(dia)
                a_map = t_map.setdefault(dia, {a: STATE_INDISP for a in range(1, max_a + 1)})
                if dia in dias_marcados:
                    # Se o dia estava totalmente indisponível, marca como Livre
                    if not any(a_map.get(a, STATE_INDISP) > STATE_INDISP for a in range(1, max_a + 1)):
                        t_map[dia] = {a: STATE_LIVRE for a in range(1, max_a + 1)}
                else:
                    t_map[dia] = {a: STATE_INDISP for a in range(1, max_a + 1)}
        self._rebuild()
        self.availability_changed.emit()

    def get_disponibilidade(self) -> dict[int, dict[int, list[int]]]:
        result: dict[int, dict[int, list[int]]] = {}
        for t in self._turnos:
            assert t.id is not None
            if t.id not in self._turnos_ativos_prof:
                continue
            d_map: dict[int, list[int]] = {}
            for dia, a_map in self._state.get(t.id, {}).items():
                livres = sorted(a for a, st in a_map.items() if st >= STATE_LIVRE)
                if livres:
                    d_map[dia] = livres
            result[t.id] = d_map
        return result

    def get_preferencias(self) -> dict[int, dict[int, list[int]]]:
        result: dict[int, dict[int, list[int]]] = {}
        for t in self._turnos:
            assert t.id is not None
            if t.id not in self._turnos_ativos_prof:
                continue
            d_map: dict[int, list[int]] = {}
            for dia, a_map in self._state.get(t.id, {}).items():
                prefs = sorted(a for a, st in a_map.items() if st == STATE_PREF)
                if prefs:
                    d_map[dia] = prefs
            if d_map:
                result[t.id] = d_map
        return result

    def get_active_days(self) -> list[int]:
        days: set[int] = set()
        for t_id in self._turnos_ativos_prof:
            for dia, a_map in self._state.get(t_id, {}).items():
                if any(st >= STATE_LIVRE for st in a_map.values()):
                    days.add(dia)
        return sorted(days)

    def total_available_slots(self) -> int:
        total = 0
        for t_id in self._turnos_ativos_prof:
            for a_map in self._state.get(t_id, {}).values():
                total += sum(1 for st in a_map.values() if st >= STATE_LIVRE)
        return total

    def total_preferred_slots(self) -> int:
        total = 0
        for t_id in self._turnos_ativos_prof:
            for a_map in self._state.get(t_id, {}).values():
                total += sum(1 for st in a_map.values() if st == STATE_PREF)
        return total

    def _rebuild(self) -> None:
        prev_idx = self.tabs.currentIndex()
        self.tabs.clear()
        self._buttons.clear()

        turnos_visiveis = [t for t in self._turnos if t.id in self._turnos_ativos_prof]
        if not turnos_visiveis:
            placeholder = QLabel("Marque pelo menos um turno de trabalho acima para configurar a disponibilidade.")
            placeholder.setAlignment(Qt.AlignmentFlag.AlignCenter)
            placeholder.setStyleSheet("color: #64748B; padding: 24px;")
            self.tabs.addTab(placeholder, "Sem turno selecionado")
            return

        for turno in turnos_visiveis:
            assert turno.id is not None
            tab_w = self._build_turno_tab(turno)
            self.tabs.addTab(tab_w, self._turno_tab_title(turno))

        if 0 <= prev_idx < self.tabs.count():
            self.tabs.setCurrentIndex(prev_idx)

    def _turno_tab_title(self, turno: Turno) -> str:
        assert turno.id is not None
        d_map = self._state.get(turno.id, {})
        qtd_l = sum(1 for a_map in d_map.values() for st in a_map.values() if st >= STATE_LIVRE)
        qtd_p = sum(1 for a_map in d_map.values() for st in a_map.values() if st == STATE_PREF)
        if qtd_p > 0:
            return f"{turno.nome} ({qtd_l} liv. / {qtd_p} pref.)"
        return f"{turno.nome} ({qtd_l} aulas)"

    def _build_turno_tab(self, turno: Turno) -> QWidget:
        assert turno.id is not None
        container = QWidget()
        vlay = QVBoxLayout(container)
        vlay.setContentsMargins(8, 8, 8, 8)
        vlay.setSpacing(6)

        # Barra rápida do turno
        bar = QHBoxLayout()
        btn_pref = QPushButton("Tudo Preferencial")
        btn_pref.setObjectName("PrimaryBtn")
        btn_pref.setStyleSheet("padding: 5px 10px; font-size: 8.5pt;")
        btn_pref.clicked.connect(lambda _=False, tid=turno.id: self._set_all_turno(tid, STATE_PREF))

        btn_all = QPushButton("Tudo Livre")
        btn_all.setStyleSheet("padding: 5px 10px; font-size: 8.5pt;")
        btn_all.clicked.connect(lambda _=False, tid=turno.id: self._set_all_turno(tid, STATE_LIVRE))

        btn_none = QPushButton("Limpar Turno")
        btn_none.setStyleSheet("padding: 5px 10px; font-size: 8.5pt;")
        btn_none.clicked.connect(lambda _=False, tid=turno.id: self._set_all_turno(tid, STATE_INDISP))

        bar.addWidget(btn_pref)
        bar.addWidget(btn_all)
        bar.addWidget(btn_none)
        bar.addStretch()
        vlay.addLayout(bar)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setStyleSheet("QScrollArea { border: none; background: transparent; }")

        grid_host = QWidget()
        grid = QGridLayout(grid_host)
        grid.setSpacing(5)
        grid.setContentsMargins(2, 2, 2, 2)

        dias = sorted(turno.dias_semana)
        max_aulas = turno.max_aulas_dia()

        lbl_corner = QLabel("Aula \\ Dia")
        lbl_corner.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lbl_corner.setStyleSheet("font-weight: 700; color: #475569; padding: 4px;")
        grid.addWidget(lbl_corner, 0, 0)

        for col, dia in enumerate(dias, start=1):
            btn_dia = QPushButton(DIA_CURTO[dia])
            btn_dia.setToolTip(
                f"Clique para alternar toda {DIA_NOME[dia]} no turno {turno.nome} (Livre → Preferencial → Indisp.)"
            )
            btn_dia.setStyleSheet(
                "QPushButton { background: #E2E8F0; color: #1E293B; border: none; padding: 5px; font-weight: 700; }"
                "QPushButton:hover { background: #CBD5E1; }"
            )
            btn_dia.clicked.connect(lambda _=False, tid=turno.id, d=dia: self._cycle_day(tid, d))
            grid.addWidget(btn_dia, 0, col)

        for aula in range(1, max_aulas + 1):
            ini, _fim = turno.horario_texto(aula)
            txt = f"{aula}ª ({ini})" if ini else f"{aula}ª Aula"
            btn_aula = QPushButton(txt)
            btn_aula.setToolTip(f"Clique para alternar a {aula}ª aula em todos os dias deste turno")
            btn_aula.setStyleSheet(
                "QPushButton { background: #F1F5F9; color: #334155; border: 1px solid #E2E8F0; padding: 5px 8px; font-weight: 600; font-size: 9pt; }"
                "QPushButton:hover { background: #E2E8F0; }"
            )
            btn_aula.clicked.connect(lambda _=False, tid=turno.id, a=aula: self._cycle_aula(tid, a))
            grid.addWidget(btn_aula, aula, 0)

            for col, dia in enumerate(dias, start=1):
                if aula > turno.aulas_no_dia(dia):
                    lbl_na = QLabel("—")
                    lbl_na.setAlignment(Qt.AlignmentFlag.AlignCenter)
                    lbl_na.setStyleSheet("color: #CBD5E1;")
                    grid.addWidget(lbl_na, aula, col)
                    continue

                estado = self._state.get(turno.id, {}).get(dia, {}).get(aula, STATE_INDISP)
                btn = QPushButton()
                btn.setMinimumHeight(30)
                self._style_slot_btn(btn, estado)
                btn.clicked.connect(
                    lambda _=False, tid=turno.id, d=dia, a=aula, b=btn: self._cycle_slot(tid, d, a, b)
                )
                self._buttons[(turno.id, dia, aula)] = btn
                grid.addWidget(btn, aula, col)

        scroll.setWidget(grid_host)
        vlay.addWidget(scroll, 1)
        return container

    @staticmethod
    def _style_slot_btn(btn: QPushButton, estado: int) -> None:
        if estado == STATE_PREF:
            btn.setText("Preferencial")
            btn.setStyleSheet(
                "QPushButton { background-color: #DBEAFE; color: #1E40AF; border: 1.5px solid #3B82F6; "
                "border-radius: 5px; font-weight: 700; font-size: 8.5pt; padding: 4px; }"
                "QPushButton:hover { background-color: #BFDBFE; }"
            )
        elif estado == STATE_LIVRE:
            btn.setText("Livre")
            btn.setStyleSheet(
                "QPushButton { background-color: #DCFCE7; color: #166534; border: 1px solid #86EFAC; "
                "border-radius: 5px; font-weight: 700; font-size: 8.5pt; padding: 4px; }"
                "QPushButton:hover { background-color: #BBF7D0; }"
            )
        else:
            btn.setText("Indisp.")
            btn.setStyleSheet(
                "QPushButton { background-color: #F1F5F9; color: #94A3B8; border: 1px solid #E2E8F0; "
                "border-radius: 5px; font-weight: 600; font-size: 8.5pt; padding: 4px; }"
                "QPushButton:hover { background-color: #E2E8F0; color: #475569; }"
            )

    def _cycle_slot(self, turno_id: int, dia: int, aula: int, btn: QPushButton) -> None:
        atual = self._state.setdefault(turno_id, {}).setdefault(dia, {}).get(aula, STATE_INDISP)
        # Ciclo intuitivo: Livre -> Preferencial -> Indisp. -> Livre
        proximo = {STATE_LIVRE: STATE_PREF, STATE_PREF: STATE_INDISP, STATE_INDISP: STATE_LIVRE}[atual]
        self._state[turno_id][dia][aula] = proximo
        self._style_slot_btn(btn, proximo)
        self._refresh_tab_titles()
        self.availability_changed.emit()

    def _cycle_day(self, turno_id: int, dia: int) -> None:
        turno = next((t for t in self._turnos if t.id == turno_id), None)
        if not turno:
            return
        max_a = turno.aulas_no_dia(dia)
        a_map = self._state.setdefault(turno_id, {}).setdefault(dia, {})
        vals = [a_map.get(a, STATE_INDISP) for a in range(1, max_a + 1)]
        if all(v == STATE_PREF for v in vals):
            novo = STATE_INDISP
        elif all(v >= STATE_LIVRE for v in vals):
            novo = STATE_PREF
        else:
            novo = STATE_LIVRE
        for a in range(1, max_a + 1):
            a_map[a] = novo
            btn = self._buttons.get((turno_id, dia, a))
            if btn:
                self._style_slot_btn(btn, novo)
        self._refresh_tab_titles()
        self.availability_changed.emit()

    def _cycle_aula(self, turno_id: int, aula: int) -> None:
        turno = next((t for t in self._turnos if t.id == turno_id), None)
        if not turno:
            return
        dias_validos = [d for d in turno.dias_semana if aula <= turno.aulas_no_dia(d)]
        vals = [self._state.get(turno_id, {}).get(d, {}).get(aula, STATE_INDISP) for d in dias_validos]
        if all(v == STATE_PREF for v in vals):
            novo = STATE_INDISP
        elif all(v >= STATE_LIVRE for v in vals):
            novo = STATE_PREF
        else:
            novo = STATE_LIVRE
        for d in dias_validos:
            self._state.setdefault(turno_id, {}).setdefault(d, {})[aula] = novo
            btn = self._buttons.get((turno_id, d, aula))
            if btn:
                self._style_slot_btn(btn, novo)
        self._refresh_tab_titles()
        self.availability_changed.emit()

    def _set_all_turno(self, turno_id: int, estado: int) -> None:
        turno = next((t for t in self._turnos if t.id == turno_id), None)
        if not turno:
            return
        for d in turno.dias_semana:
            max_a = turno.aulas_no_dia(d)
            a_map = self._state.setdefault(turno_id, {}).setdefault(d, {})
            for a in range(1, max_a + 1):
                a_map[a] = estado
                btn = self._buttons.get((turno_id, d, a))
                if btn:
                    self._style_slot_btn(btn, estado)
        self._refresh_tab_titles()
        self.availability_changed.emit()

    def _refresh_tab_titles(self) -> None:
        turnos_visiveis = [t for t in self._turnos if t.id in self._turnos_ativos_prof]
        for idx, turno in enumerate(turnos_visiveis):
            if idx < self.tabs.count():
                self.tabs.setTabText(idx, self._turno_tab_title(turno))
