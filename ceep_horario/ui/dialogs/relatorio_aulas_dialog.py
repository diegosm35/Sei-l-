"""Diálogo de Relatório Completo de Aulas Programadas por Professor, Aulas Normais e Aulas Extras."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPushButton,
    QTabWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ceep_horario.database import Database
from ceep_horario.reports import (
    COLUNAS_FORA,
    calcular_relatorio_carga_aulas,
    exportar_relatorio_carga_csv,
    exportar_relatorio_carga_excel,
    linha_fora,
)


def _fmt_aulas(n: int) -> str:
    return "1 aula" if n == 1 else f"{n} aulas"


def _fmt_registros(n: int) -> str:
    return "1 registro" if n == 1 else f"{n} registros"


class RelatorioAulasDialog(QDialog):
    """Exibe quantas aulas cada professor está programado, total da escola, aulas normais e extras."""

    def __init__(self, db: Database, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.db = db
        self.rel = calcular_relatorio_carga_aulas(db)
        self.setWindowTitle("Relatório de Programação de Aulas e Aulas Extras — CEEP Horário")
        self.resize(1040, 680)
        self.setMinimumSize(840, 520)
        self._build_ui()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(12)

        escola = self.db.get_escola()
        lbl_t = QLabel(f"Relatório de Aulas da Escola — {escola.nome}")
        lbl_t.setObjectName("SectionTitle")
        lbl_sub = QLabel(
            f"Nível: {escola.nivel_ensino}  |  Todas as aulas além da carga horária cadastrada de cada professor "
            "são contabilizadas e detalhadas abaixo como Aulas Extras."
        )
        lbl_sub.setObjectName("SubTitle")
        lbl_sub.setWordWrap(True)
        root.addWidget(lbl_t)
        root.addWidget(lbl_sub)

        # 4 KPIs Consolidados da Escola
        kpi_row = QHBoxLayout()
        kpi_row.setSpacing(10)
        kpi_row.addWidget(self._kpi("Total de Aulas na Escola", _fmt_aulas(self.rel.total_aulas_escola), "#1F6F6A"), 1)
        kpi_row.addWidget(self._kpi("Aulas Normais (Dentro do Limite)", _fmt_aulas(self.rel.total_aulas_normais), "#2F7D4F"), 1)
        cor_ex = "#DC2626" if self.rel.total_aulas_extras > 0 else "#2F7D4F"
        kpi_row.addWidget(self._kpi("Aulas Extras (Além do Limite)", _fmt_aulas(self.rel.total_aulas_extras), cor_ex), 1)
        cor_sp = "#D97706" if self.rel.total_aulas_sem_professor > 0 else "#64748B"
        kpi_row.addWidget(self._kpi("Aulas Sem Professor", _fmt_aulas(self.rel.total_aulas_sem_professor), cor_sp), 1)
        root.addLayout(kpi_row)

        # Abas de Detalhamento
        self.tabs = QTabWidget()

        # Aba 1: Por Professor
        self.tbl_profs = QTableWidget(len(self.rel.professores), 8)
        self.tbl_profs.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.tbl_profs.verticalHeader().setVisible(False)
        self.tbl_profs.setAlternatingRowColors(True)
        self.tbl_profs.setHorizontalHeaderLabels(
            [
                "Ranking",
                "Professor",
                "Limite Cadastrado",
                "Aulas Programadas",
                "Aulas Normais",
                "Aulas Extras",
                "Saldo",
                "Status",
            ]
        )
        self.tbl_profs.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        for col in (0, 2, 3, 4, 5, 6, 7):
            self.tbl_profs.horizontalHeader().setSectionResizeMode(col, QHeaderView.ResizeMode.ResizeToContents)

        for r, p in enumerate(self.rel.professores):
            vals = [
                f"#{p.ranking}",
                p.professor_nome,
                f"{p.carga_cadastrada}",
                f"{p.aulas_programadas}",
                f"{p.aulas_normais}",
                f"{p.aulas_extras}",
                f"{p.saldo:+d}" if p.saldo != 0 else "0",
                p.status,
            ]
            for c, val in enumerate(vals):
                it = QTableWidgetItem(val)
                if c != 1:
                    it.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                if p.aulas_extras > 0:
                    it.setBackground(QColor("#FEF3C7"))
                    if c in (5, 7):
                        it.setForeground(QColor("#B91C1C"))
                        f = it.font()
                        f.setBold(True)
                        it.setFont(f)
                elif p.status == "Limite atingido" and c == 7:
                    it.setForeground(QColor("#185A56"))
                    f = it.font()
                    f.setBold(True)
                    it.setFont(f)
                elif c == 7:
                    it.setForeground(QColor("#2F7D4F"))
                self.tbl_profs.setItem(r, c, it)
            self.tbl_profs.setRowHeight(r, 34)

        self.tabs.addTab(self.tbl_profs, f"Programação por Professor ({len(self.rel.professores)})")

        # Aba 2: Detalhamento Exato das Aulas Extras
        self.tbl_extras = QTableWidget(len(self.rel.itens_extras), 8)
        self.tbl_extras.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.tbl_extras.verticalHeader().setVisible(False)
        self.tbl_extras.setAlternatingRowColors(True)
        self.tbl_extras.setHorizontalHeaderLabels(
            [
                "Ranking",
                "Professor",
                "Turno",
                "Turma",
                "Disciplina",
                "Total Disc.",
                "Aulas Extras",
                "Detalhamento",
            ]
        )
        self.tbl_extras.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.tbl_extras.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        self.tbl_extras.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        self.tbl_extras.horizontalHeader().setSectionResizeMode(7, QHeaderView.ResizeMode.Stretch)
        for col in (0, 2, 5, 6):
            self.tbl_extras.horizontalHeader().setSectionResizeMode(col, QHeaderView.ResizeMode.ResizeToContents)

        for r, item in enumerate(self.rel.itens_extras):
            vals = [
                f"#{item.professor_ranking}",
                item.professor_nome,
                item.turno_nome,
                item.turma_nome,
                item.disciplina_nome,
                str(item.aulas_disciplina),
                str(item.aulas_extras),
                item.observacao,
            ]
            for c, val in enumerate(vals):
                it = QTableWidgetItem(val)
                if c in (0, 2, 5, 6):
                    it.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                if c == 6:
                    it.setForeground(QColor("#B91C1C"))
                    f = it.font()
                    f.setBold(True)
                    it.setFont(f)
                self.tbl_extras.setItem(r, c, it)
            self.tbl_extras.setRowHeight(r, 34)

        self.tabs.addTab(
            self.tbl_extras,
            f"Quais Aulas São Extras ({_fmt_aulas(self.rel.total_aulas_extras)} em {_fmt_registros(len(self.rel.itens_extras))})",
        )

        # Aba 3: Aulas que ficaram fora da programação
        itens = self.rel.itens_fora
        self.tbl_fora = QTableWidget(len(itens), len(COLUNAS_FORA))
        self.tbl_fora.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.tbl_fora.verticalHeader().setVisible(False)
        self.tbl_fora.setAlternatingRowColors(True)
        self.tbl_fora.setHorizontalHeaderLabels(COLUNAS_FORA)
        for col in range(len(COLUNAS_FORA)):
            modo = QHeaderView.ResizeMode.Stretch if col in (1, 3, 4) else QHeaderView.ResizeMode.ResizeToContents
            self.tbl_fora.horizontalHeader().setSectionResizeMode(col, modo)
        for r, item in enumerate(itens):
            for c, val in enumerate(linha_fora(item)):
                it = QTableWidgetItem(str(val))
                it.setToolTip(str(val))
                if c in (0, 2, 5, 6):
                    it.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                it.setBackground(QColor("#FEF3C7"))
                if c == 6:
                    it.setForeground(QColor("#B91C1C"))
                    f = it.font()
                    f.setBold(True)
                    it.setFont(f)
                self.tbl_fora.setItem(r, c, it)
            self.tbl_fora.setRowHeight(r, 34)
        total_fora = sum(i.aulas_fora for i in itens)
        self.tabs.addTab(
            self.tbl_fora,
            f"Fora da Programação ({_fmt_aulas(total_fora)} em {_fmt_registros(len(itens))})",
        )
        root.addWidget(self.tabs, 1)

        # Rodapé exportação e fechar
        foot = QHBoxLayout()
        btn_xlsx = QPushButton("Exportar Relatório Excel (.xlsx)")
        btn_xlsx.setObjectName("PrimaryBtn")
        btn_xlsx.clicked.connect(self._export_xlsx)
        btn_csv = QPushButton("Exportar CSV")
        btn_csv.clicked.connect(self._export_csv)
        foot.addWidget(btn_xlsx)
        foot.addWidget(btn_csv)
        foot.addStretch()
        btn_close = QPushButton("Fechar")
        btn_close.clicked.connect(self.accept)
        foot.addWidget(btn_close)
        root.addLayout(foot)

    @staticmethod
    def _kpi(titulo: str, valor: str, accent: str) -> QFrame:
        f = QFrame()
        f.setStyleSheet(
            f"QFrame {{ background: #FFFFFF; border: 1px solid #E4E0D6; border-left: 4px solid {accent}; border-radius: 8px; }}"
        )
        lay = QVBoxLayout(f)
        lay.setContentsMargins(12, 8, 12, 8)
        lay.setSpacing(2)
        lt = QLabel(titulo)
        lt.setStyleSheet("font-size: 8.5pt; color: #475569; font-weight: 600; border: none; background: transparent;")
        lv = QLabel(valor)
        lv.setStyleSheet(f"font-size: 13pt; color: {accent}; font-weight: 700; border: none; background: transparent;")
        lay.addWidget(lt)
        lay.addWidget(lv)
        return f

    def _export_xlsx(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self, "Exportar Relatório de Aulas (Excel)", "CEEP_Relatorio_Aulas_Extras.xlsx", "Excel (*.xlsx)"
        )
        if not path:
            return
        exportar_relatorio_carga_excel(path, self.db.get_escola().nome, self.rel)
        QMessageBox.information(self, "Relatório Exportado", f"Arquivo Excel salvo em:\n{path}")

    def _export_csv(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self, "Exportar Relatório de Aulas (CSV)", "CEEP_Relatorio_Aulas_Extras.csv", "CSV (*.csv)"
        )
        if not path:
            return
        exportar_relatorio_carga_csv(path, self.rel)
        QMessageBox.information(self, "Relatório Exportado", f"Arquivo CSV salvo em:\n{path}")
