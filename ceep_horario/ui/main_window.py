"""Janela principal do aplicativo desktop CEEP Horário v3.0."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QStatusBar,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ceep_horario import __app_name__, __version__
from ceep_horario.database import Database
from ceep_horario.ui.dialogs.import_ai_dialog import ImportAIDialog
from ceep_horario.ui.dialogs.relatorio_aulas_dialog import RelatorioAulasDialog
from ceep_horario.ui.tabs.tab_escola import TabEscola
from ceep_horario.ui.tabs.tab_horario import TabHorario
from ceep_horario.ui.tabs.tab_professores import TabProfessores
from ceep_horario.ui.tabs.tab_turmas import TabTurmas


class MainWindow(QMainWindow):
    """Janela principal com cabeçalho, IA Excel/PDF, Relatório de Aulas Extras e 4 abas sequenciais."""

    def __init__(self, db: Database) -> None:
        super().__init__()
        self.db = db
        self._last_tab_index = 0
        self.setWindowTitle(f"{__app_name__} v{__version__} — Construtor Inteligente de Horários Escolares")
        self.resize(1360, 850)
        self.setMinimumSize(1080, 680)

        central = QWidget()
        self.setCentralWidget(central)
        main_lay = QVBoxLayout(central)
        main_lay.setContentsMargins(0, 0, 0, 0)
        main_lay.setSpacing(0)

        # --------------------------------------------------------------
        # CABEÇALHO SUPERIOR
        # --------------------------------------------------------------
        header = QFrame()
        header.setObjectName("TopHeader")
        header.setMinimumHeight(68)
        h_lay = QHBoxLayout(header)
        h_lay.setContentsMargins(16, 10, 16, 10)
        h_lay.setSpacing(8)

        brand_col = QVBoxLayout()
        brand_col.setSpacing(1)
        lbl_brand = QLabel(f"{__app_name__}")
        lbl_brand.setObjectName("BrandTitle")
        self.lbl_school_sub = QLabel("")
        self.lbl_school_sub.setObjectName("BrandSubtitle")
        brand_col.addWidget(lbl_brand)
        brand_col.addWidget(self.lbl_school_sub)
        h_lay.addLayout(brand_col)

        h_lay.addStretch()

        self.btn_rel_aulas = QPushButton("Relatório Aulas / Extras")
        self.btn_rel_aulas.setObjectName("HeaderAccentBtn")
        self.btn_rel_aulas.setToolTip(
            "Exibe quantas aulas cada professor está programado, total da escola, aulas normais e aulas extras"
        )
        self.btn_rel_aulas.clicked.connect(self._open_relatorio_aulas)
        h_lay.addWidget(self.btn_rel_aulas)

        self.btn_import_ia = QPushButton("Importar Excel / PDF (IA)")
        self.btn_import_ia.setObjectName("SuccessBtn")
        self.btn_import_ia.setToolTip(
            "Usa IA integrada para identificar professores, aulas, turmas e disciplinas em arquivos Excel ou PDF"
        )
        self.btn_import_ia.clicked.connect(self._open_import_ai_dialog)
        h_lay.addWidget(self.btn_import_ia)

        self.btn_demo = QPushButton("Exemplo CEEP")
        self.btn_demo.setObjectName("HeaderBtn")
        self.btn_demo.setToolTip("Carrega cenário demonstrativo completo com 3 turnos, 10 professores e 5 turmas")
        self.btn_demo.clicked.connect(self._load_demo)
        h_lay.addWidget(self.btn_demo)

        self.btn_backup = QPushButton("Backup")
        self.btn_backup.setObjectName("HeaderBtn")
        self.btn_backup.clicked.connect(self._export_backup)
        h_lay.addWidget(self.btn_backup)

        self.btn_import = QPushButton("Restaurar")
        self.btn_import.setObjectName("HeaderBtn")
        self.btn_import.clicked.connect(self._import_backup)
        h_lay.addWidget(self.btn_import)

        self.btn_novo = QPushButton("Novo Projeto")
        self.btn_novo.setObjectName("HeaderBtn")
        self.btn_novo.clicked.connect(self._new_project)
        h_lay.addWidget(self.btn_novo)

        main_lay.addWidget(header)

        # --------------------------------------------------------------
        # ABAS SEQUENCIAIS (1 -> 2 -> 3 -> 4)
        # --------------------------------------------------------------
        tabs_wrap = QWidget()
        tw_lay = QVBoxLayout(tabs_wrap)
        tw_lay.setContentsMargins(12, 10, 12, 8)
        tw_lay.setSpacing(0)

        self.tabs = QTabWidget()
        self.tabs.setObjectName("MainTabs")

        self.tab_escola = TabEscola(self.db)
        self.tab_professores = TabProfessores(self.db)
        self.tab_turmas = TabTurmas(self.db)
        self.tab_horario = TabHorario(self.db)

        self.tabs.addTab(self.tab_escola, "1. Escola e Turnos")
        self.tabs.addTab(self.tab_professores, "2. Professores (Ranking)")
        self.tabs.addTab(self.tab_turmas, "3. Turmas e Disciplinas")
        self.tabs.addTab(self.tab_horario, "4. Gerar Horário")

        self.tab_escola.data_changed.connect(self._refresh_header_summary)
        self.tab_professores.data_changed.connect(self._refresh_header_summary)
        self.tab_turmas.data_changed.connect(self._refresh_header_summary)
        self.tab_horario.data_changed.connect(self._refresh_header_summary)

        self.tab_professores.import_ai_requested.connect(self._open_import_ai_dialog)
        self.tab_turmas.import_ai_requested.connect(self._open_import_ai_dialog)
        self.tab_professores.report_carga_requested.connect(self._open_relatorio_aulas)
        self.tab_turmas.report_carga_requested.connect(self._open_relatorio_aulas)

        self.tabs.currentChanged.connect(self._on_tab_changed)

        tw_lay.addWidget(self.tabs, 1)
        main_lay.addWidget(tabs_wrap, 1)

        status = QStatusBar()
        self.setStatusBar(status)
        self.lbl_status_bar = QLabel("")
        status.addPermanentWidget(self.lbl_status_bar)

        self._refresh_header_summary()

    def _on_tab_changed(self, index: int) -> None:
        if self._last_tab_index == 0 and index != 0:
            self.tab_escola.commit_pending_changes()
        self._last_tab_index = index

        if index == 0:
            self.tab_escola.refresh()
        elif index == 1:
            self.tab_professores.refresh()
        elif index == 2:
            self.tab_turmas.refresh()
        elif index == 3:
            self.tab_horario.refresh()
        self._refresh_header_summary()

    def _refresh_header_summary(self) -> None:
        escola = self.db.get_escola()
        turnos_ativos = self.db.list_turnos(only_active=True)
        profs = self.db.list_professores()
        turmas = self.db.list_turmas()
        slots = self.db.list_horario()

        cid = f" • {escola.cidade}" if escola.cidade else ""
        self.lbl_school_sub.setText(
            f"{escola.nome}  |  {escola.nivel_ensino}  |  Ano Letivo {escola.ano_letivo}{cid}"
        )
        self.lbl_status_bar.setText(
            f"v{__version__}  |  Nível: {escola.nivel_ensino}  |  Turnos ativos: {len(turnos_ativos)}  |  "
            f"Professores: {len(profs)}  |  Turmas: {len(turmas)}  |  "
            f"Aulas no horário: {len(slots)}  |  Banco: {self.db.db_path}"
        )

    def _refresh_all_tabs(self) -> None:
        self.tab_escola.refresh()
        self.tab_professores.refresh()
        self.tab_turmas.refresh()
        self.tab_horario.refresh()
        self._refresh_header_summary()

    def _open_import_ai_dialog(self) -> None:
        self.tab_escola.commit_pending_changes()
        dlg = ImportAIDialog(self.db, parent=self)
        if dlg.exec() and dlg.importacao_realizada:
            self._refresh_all_tabs()

    def _open_relatorio_aulas(self) -> None:
        self.tab_escola.commit_pending_changes()
        dlg = RelatorioAulasDialog(self.db, parent=self)
        dlg.exec()

    def _load_demo(self) -> None:
        resp = QMessageBox.question(
            self,
            "Carregar Exemplo CEEP",
            "Isso substituirá os dados atuais por um exemplo demonstrativo completo "
            "(3 turnos individualizados, 10 professores com Ranking 1–10 e 5 turmas técnicas).\n\nDeseja continuar?",
        )
        if resp == QMessageBox.StandardButton.Yes:
            self.db.load_sample_ceep_data()
            self._refresh_all_tabs()
            self.tabs.setCurrentIndex(3)
            QMessageBox.information(
                self,
                "Exemplo Carregado",
                "Cenário demonstrativo carregado! Explore as abas 1, 2 e 3 ou clique em "
                "'Gerar Horário Sem Choques' na Aba 4.",
            )

    def _export_backup(self) -> None:
        self.tab_escola.commit_pending_changes()
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Salvar Backup do Projeto CEEP Horário",
            "backup_ceep_horario.json",
            "Backup JSON (*.json)",
        )
        if not path:
            return
        self.db.export_backup_json(path)
        QMessageBox.information(self, "Backup Salvo", f"Backup salvo com sucesso em:\n{path}")

    def _import_backup(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Importar Backup do CEEP Horário",
            "",
            "Backup JSON (*.json)",
        )
        if not path:
            return
        try:
            self.db.import_backup_json(path)
            self._refresh_all_tabs()
            QMessageBox.information(self, "Backup Importado", "Projeto restaurado com sucesso!")
        except Exception as exc:
            QMessageBox.critical(self, "Erro na Importação", f"Não foi possível importar o arquivo:\n{exc}")

    def _new_project(self) -> None:
        resp = QMessageBox.question(
            self,
            "Novo Projeto",
            "Deseja limpar todos os cadastros atuais e iniciar uma nova escola do zero?",
        )
        if resp == QMessageBox.StandardButton.Yes:
            self.db.reset_project()
            self._refresh_all_tabs()
            self.tabs.setCurrentIndex(0)
