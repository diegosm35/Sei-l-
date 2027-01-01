"""Dar turmas e matérias a um professor de uma vez só (aba 2)."""

from __future__ import annotations

import unicodedata

from PySide6.QtCore import Qt
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ceep_horario.database import Database
from ceep_horario.models import TurmaDisciplina
from ceep_horario.solver import edicao

_ID = Qt.ItemDataRole.UserRole


def _simples(texto: str) -> str:
    """Sem acento e em minúsculas, para a busca."""
    return "".join(c for c in unicodedata.normalize("NFD", texto.lower()) if not unicodedata.combining(c))


class AtribuirDialog(QDialog):
    def __init__(self, db: Database, prof_id: int, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.db = db
        self.prof = db.get_professor(prof_id)
        self.profs = {p.id: p for p in db.list_professores()}
        self.discs = {d.id: d for d in db.list_disciplinas()}
        self.setWindowTitle(f"Turmas e Matérias — {self.prof.nome_exibicao}")
        self.resize(760, 640)

        lay = QVBoxLayout(self)
        titulo = QLabel(f"Marque o que {self.prof.nome_exibicao} vai lecionar")
        titulo.setObjectName("SectionTitle")
        lay.addWidget(titulo)
        self.lbl_carga = QLabel("")
        lay.addWidget(self.lbl_carga)

        filtros = QHBoxLayout()
        self.ed_busca = QLineEdit()
        self.ed_busca.setPlaceholderText("Buscar matéria ou turma (ex.: biologia)")
        self.ed_busca.textChanged.connect(self._filtrar)
        filtros.addWidget(self.ed_busca, 1)
        self.chk_livres = QCheckBox("Só as sem professor (e as dele/dela)")
        self.chk_livres.toggled.connect(self._filtrar)
        filtros.addWidget(self.chk_livres)
        lay.addLayout(filtros)

        self.arvore = QTreeWidget()
        self.arvore.setHeaderLabels(["Turma / Matéria", "Aulas", "Professor atual"])
        self.arvore.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.arvore.header().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.arvore.header().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.arvore.header().setStretchLastSection(False)
        lay.addWidget(self.arvore, 1)
        self._montar()
        self.arvore.itemChanged.connect(lambda *_: self._atualizar_carga())
        self.arvore.itemClicked.connect(self._clicar)

        botoes = QHBoxLayout()
        botoes.addStretch()
        cancelar = QPushButton("Cancelar")
        cancelar.setAutoDefault(False)
        cancelar.clicked.connect(self.reject)
        botoes.addWidget(cancelar)
        self.btn_salvar = QPushButton("Salvar")
        self.btn_salvar.setObjectName("SuccessBtn")
        self.btn_salvar.setAutoDefault(False)
        self.btn_salvar.clicked.connect(self.salvar)
        botoes.addWidget(self.btn_salvar)
        lay.addLayout(botoes)
        self._atualizar_carga()

    # ------------------------------------------------------------------
    def _montar(self) -> None:
        turnos = {t.id: t for t in self.db.list_turnos(only_active=True)}
        for turma in self.db.list_turmas():
            discs = sorted((d for d in self.discs.values() if d.turma_id == turma.id), key=lambda d: _simples(d.nome))
            da_turma = [turnos[i] for i in turma.turnos_ids() if i in turnos]
            if not discs or not da_turma:
                continue
            fora = not any(self.prof.slots_disponiveis_no_turno(t) for t in da_turma)
            aviso = " — fora do turno do professor" if fora else ""
            pai = QTreeWidgetItem([f"{turma.nome} ({da_turma[0].nome}){aviso}"])
            fonte = pai.font(0)
            fonte.setBold(True)
            pai.setFont(0, fonte)
            if fora:
                pai.setForeground(0, QBrush(QColor("#DC2626")))
            self.arvore.addTopLevelItem(pai)
            pai.setFirstColumnSpanned(True)
            for d in discs:
                dono = self.profs.get(d.professor_id)
                texto = dono.nome_exibicao if dono else "Sem professor"
                item = QTreeWidgetItem(pai, [d.nome, str(d.aulas_semanais), texto])
                item.setData(0, _ID, d.id)
                item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                item.setCheckState(0, Qt.CheckState.Checked if d.professor_id == self.prof.id else Qt.CheckState.Unchecked)
                if dono is None:
                    item.setForeground(2, QBrush(QColor("#94A3B8")))
            pai.setExpanded(True)

    def _linhas(self):
        for i in range(self.arvore.topLevelItemCount()):
            pai = self.arvore.topLevelItem(i)
            for j in range(pai.childCount()):
                yield pai, pai.child(j)

    def _clicar(self, item: QTreeWidgetItem, coluna: int) -> None:
        """Clicar no nome ou em outra coluna também marca (a caixinha já faz isso sozinha)."""
        if item.data(0, _ID) is not None and coluna > 0:
            marcado = item.checkState(0) == Qt.CheckState.Checked
            item.setCheckState(0, Qt.CheckState.Unchecked if marcado else Qt.CheckState.Checked)

    def marcadas(self) -> set[int]:
        return {f.data(0, _ID) for _, f in self._linhas() if f.checkState(0) == Qt.CheckState.Checked}

    def _atualizar_carga(self) -> None:
        total = sum(self.discs[i].aulas_semanais for i in self.marcadas())
        limite = self.prof.carga_horaria
        extra = total - limite
        sobra = f" — {extra} AULA(S) EXTRA(S)" if extra > 0 else (" — limite atingido" if not extra else f" — faltam {-extra}")
        self.lbl_carga.setText(f"<b>{total} de {limite} aulas por semana</b>{sobra}")
        self.lbl_carga.setStyleSheet(f"color: {'#B91C1C' if extra > 0 else '#185A56' if not extra else '#276A43'};")

    def _filtrar(self, *_: object) -> None:
        busca = _simples(self.ed_busca.text().strip())
        so_livres = self.chk_livres.isChecked()
        visiveis: dict[int, int] = {}
        for i in range(self.arvore.topLevelItemCount()):
            visiveis[i] = 0
        for pai, filho in self._linhas():
            d = self.discs[filho.data(0, _ID)]
            aparece = all(p in _simples(f"{pai.text(0)} {d.nome}") for p in busca.split())
            if so_livres and d.professor_id not in (None, self.prof.id):
                aparece = False
            filho.setHidden(not aparece)
            visiveis[self.arvore.indexOfTopLevelItem(pai)] += aparece
        for i, quantas in visiveis.items():
            self.arvore.topLevelItem(i).setHidden(not quantas)

    # ------------------------------------------------------------------
    def mudancas(self) -> tuple[list[TurmaDisciplina], list[TurmaDisciplina]]:
        """(matérias que passam a ser dele, matérias que ficam sem professor)."""
        marcadas = self.marcadas()
        entram = [self.discs[i] for i in marcadas if self.discs[i].professor_id != self.prof.id]
        saem = [d for d in self.discs.values() if d.professor_id == self.prof.id and d.id not in marcadas]
        # Matérias de turmas que não aparecem na lista ficam como estão.
        listadas = {f.data(0, _ID) for _, f in self._linhas()}
        return entram, [d for d in saem if d.id in listadas]

    def salvar(self) -> None:
        entram, saem = self.mudancas()
        if not entram and not saem:
            self.reject()
            return
        turmas = {t.id: t.nome for t in self.db.list_turmas()}
        trocas = [
            f"{d.nome} ({turmas.get(d.turma_id, '?')}): hoje é de {self.profs[d.professor_id].nome_exibicao}"
            for d in entram if d.professor_id in self.profs
        ]
        total = sum(d.aulas_semanais for d in self.discs.values() if d.professor_id == self.prof.id)
        total += sum(d.aulas_semanais for d in entram) - sum(d.aulas_semanais for d in saem)
        avisos = []
        if trocas:
            resto = f"\n… e mais {len(trocas) - 8}" if len(trocas) > 8 else ""
            avisos.append("Estas matérias vão trocar de professor:\n• " + "\n• ".join(trocas[:8]) + resto)
        if entram and total > self.prof.carga_horaria:
            avisos.append(
                f"{self.prof.nome_exibicao} ficará com {total} aulas, "
                f"{total - self.prof.carga_horaria} acima do limite de {self.prof.carga_horaria} (AULA EXTRA)."
            )
        if avisos and QMessageBox.question(self, "Confirmar", "\n\n".join(avisos) + "\n\nContinuar?") != QMessageBox.StandardButton.Yes:
            return

        for d in saem:
            d.professor_id, d.eh_aula_extra = None, False
            self.db.save_disciplina(d)
        for d in entram:
            d.professor_id, d.eh_aula_extra = self.prof.id, total > self.prof.carga_horaria
            self.db.save_disciplina(d)
        self._avisar_choques({d.id for d in entram})
        self.accept()

    def _avisar_choques(self, ids: set[int]) -> None:
        slots = self.db.list_horario()
        deles = {(s.turma_id, s.turno_id, s.dia, s.aula) for s in slots if s.disciplina_id in ids}
        ctx = edicao.contexto_do_banco(self.db)
        motivos = sorted({m for posicao, m in edicao.conflitos(slots, ctx).items() if posicao in deles})
        if motivos:
            QMessageBox.warning(
                self, "Choque no horário",
                "O horário já foi atualizado, mas há choque:\n• " + "\n• ".join(motivos[:5])
                + "\n\nAbra 'Editar Horário' na aba 4: as aulas estão com borda vermelha.",
            )
