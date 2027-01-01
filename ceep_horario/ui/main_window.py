"""Janela principal do aplicativo desktop CEEP Horário v3.0."""

from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import QSize, Qt, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QIcon, QPainter, QPen, QPixmap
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
from ceep_horario.ui.copias import guardar_copia
from ceep_horario.ui.dialogs.import_ai_dialog import ImportAIDialog
from ceep_horario.ui.dialogs.matriz_dialog import MatrizesDialog
from ceep_horario.ui.dialogs.relatorio_aulas_dialog import RelatorioAulasDialog
from ceep_horario.ui.tabs.tab_config import TabConfig
from ceep_horario.ui.tabs.tab_escola import TabEscola
from ceep_horario.ui.tabs.tab_horario import TabHorario
from ceep_horario.ui.tabs.tab_professores import TabProfessores
from ceep_horario.ui.tabs.tab_turmas import TabTurmas


PAGINAS = (
    ("Escola e turnos", "Comece por aqui: os turnos definem o tamanho da grade."),
    ("Professores", "A ordem do ranking decide quem tem a preferência atendida primeiro."),
    ("Turmas e disciplinas", "Quem ensina o quê, e quantas aulas por semana."),
    ("Gerar horário", "Gere sem choques, confira, ajuste e exporte."),
    ("Configurações", "Matrizes, troca de dados e cópias de segurança."),
)


def _marcador(texto: str, fundo: str | None) -> QIcon:
    """Bolinha numerada do menu lateral."""
    pm = QPixmap(52, 52)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setBrush(QColor(fundo) if fundo else Qt.BrushStyle.NoBrush)
    p.setPen(Qt.PenStyle.NoPen if fundo else QPen(QColor("#4B5D7B"), 3))
    p.drawEllipse(2, 2, 48, 48)
    fonte = p.font()
    fonte.setPixelSize(24)
    fonte.setBold(True)
    p.setFont(fonte)
    p.setPen(QColor("#16233A" if fundo == "#E8A33D" else "#FFFFFF" if fundo else "#8D9BB3"))
    p.drawText(pm.rect(), Qt.AlignmentFlag.AlignCenter, texto)
    p.end()
    icone = QIcon()
    for estado in (QIcon.State.On, QIcon.State.Off):
        icone.addPixmap(pm, QIcon.Mode.Normal, estado)
    return icone


class MainWindow(QMainWindow):
    """Janela principal com menu lateral, IA Excel/PDF, Relatório de Aulas Extras e 4 passos sequenciais."""

    def __init__(self, db: Database) -> None:
        super().__init__()
        self.db = db
        self._last_tab_index = 0
        self.setWindowTitle(f"{__app_name__} v{__version__} — Construtor Inteligente de Horários Escolares")
        self.resize(1360, 850)
        self.setMinimumSize(1240, 680)

        central = QWidget()
        self.setCentralWidget(central)
        main_lay = QHBoxLayout(central)
        main_lay.setContentsMargins(0, 0, 0, 0)
        main_lay.setSpacing(0)

        # --------------------------------------------------------------
        # MENU LATERAL: PASSOS (1 -> 2 -> 3 -> 4), CONFIGURAÇÕES E AÇÕES
        # --------------------------------------------------------------
        rail = QFrame()
        rail.setObjectName("Rail")
        rail.setFixedWidth(208)
        r_lay = QVBoxLayout(rail)
        r_lay.setContentsMargins(12, 18, 12, 14)
        r_lay.setSpacing(4)

        lbl_brand = QLabel(f"{__app_name__}")
        lbl_brand.setObjectName("BrandTitle")
        self.lbl_school_sub = QLabel("")
        self.lbl_school_sub.setObjectName("BrandSubtitle")
        self.lbl_school_sub.setWordWrap(True)
        r_lay.addWidget(lbl_brand)
        r_lay.addWidget(self.lbl_school_sub)
        r_lay.addSpacing(14)

        self.nav_buttons: list[QPushButton] = []
        for indice in range(len(PAGINAS)):
            botao = QPushButton()
            botao.setObjectName("NavBtn")
            botao.setCheckable(True)
            botao.setIconSize(QSize(26, 26))
            botao.clicked.connect(lambda _=False, i=indice: self._ir_para(i))
            self.nav_buttons.append(botao)
        for botao in self.nav_buttons[:4]:
            r_lay.addWidget(botao)
        r_lay.addStretch()
        r_lay.addWidget(self.nav_buttons[4])

        def acao(texto: str, dica: str, funcao) -> QPushButton:
            botao = QPushButton(texto)
            botao.setObjectName("RailBtn")
            botao.setToolTip(dica)
            botao.clicked.connect(funcao)
            r_lay.addWidget(botao)
            return botao

        self.btn_rel_aulas = acao(
            "Relatório de aulas",
            "Exibe quantas aulas cada professor está programado, total da escola, aulas normais e aulas extras",
            self._open_relatorio_aulas,
        )
        self.btn_import_ia = acao(
            "Importar Excel / PDF (IA)",
            "Usa IA integrada para identificar professores, aulas, turmas e disciplinas em arquivos Excel ou PDF",
            lambda: self._open_import_ai_dialog(),
        )
        self.btn_demo = acao(
            "Carregar exemplo",
            "Carrega cenário demonstrativo completo com 3 turnos, 10 professores e 5 turmas",
            self._load_demo,
        )
        self.btn_novo = acao("Novo projeto", "Limpa os cadastros para começar uma escola do zero", self._new_project)
        main_lay.addWidget(rail)

        # --------------------------------------------------------------
        # CONTEÚDO: TÍTULO DA PÁGINA + ABAS (a barra de abas fica oculta)
        # --------------------------------------------------------------
        tabs_wrap = QWidget()
        tw_lay = QVBoxLayout(tabs_wrap)
        tw_lay.setContentsMargins(12, 12, 12, 4)
        tw_lay.setSpacing(0)

        self.lbl_page_title = QLabel("")
        self.lbl_page_title.setObjectName("PageTitle")
        self.lbl_page_sub = QLabel("")
        self.lbl_page_sub.setObjectName("PageSubtitle")
        for rotulo in (self.lbl_page_title, self.lbl_page_sub):
            rotulo.setContentsMargins(14, 0, 14, 0)
            tw_lay.addWidget(rotulo)

        self.tabs = QTabWidget()
        self.tabs.setObjectName("MainTabs")
        self.tabs.tabBar().hide()

        self.tab_escola = TabEscola(self.db)
        self.tab_professores = TabProfessores(self.db)
        self.tab_turmas = TabTurmas(self.db)
        self.tab_horario = TabHorario(self.db)
        self.tab_config = TabConfig()

        self.tabs.addTab(self.tab_escola, "1. Escola e Turnos")
        self.tabs.addTab(self.tab_professores, "2. Professores (Ranking)")
        self.tabs.addTab(self.tab_turmas, "3. Turmas e Disciplinas")
        self.tabs.addTab(self.tab_horario, "4. Gerar Horário")
        self.tabs.addTab(self.tab_config, "Configurações")

        self.tab_escola.data_changed.connect(self._refresh_header_summary)
        self.tab_professores.data_changed.connect(self._refresh_header_summary)
        self.tab_turmas.data_changed.connect(self._refresh_header_summary)
        self.tab_horario.data_changed.connect(self._refresh_header_summary)

        self.tab_professores.import_ai_requested.connect(lambda: self._open_import_ai_dialog("professores"))
        self.tab_turmas.import_ai_requested.connect(lambda: self._open_import_ai_dialog("turmas"))
        self.tab_professores.report_carga_requested.connect(self._open_relatorio_aulas)
        self.tab_turmas.report_carga_requested.connect(self._open_relatorio_aulas)

        self.tab_config.matrizes_requested.connect(self._open_matrizes)
        self.tab_config.export_requested.connect(self._export_backup)
        self.tab_config.import_requested.connect(self._import_backup)
        self.tab_config.copias_requested.connect(self._open_copias)
        self.tab_config.restaurar_requested.connect(self._aplicar_arquivo)

        self.tabs.currentChanged.connect(self._on_tab_changed)

        tw_lay.addWidget(self.tabs, 1)
        main_lay.addWidget(tabs_wrap, 1)

        status = QStatusBar()
        self.setStatusBar(status)
        self.lbl_status_bar = QLabel("")
        status.addPermanentWidget(self.lbl_status_bar)

        self._refresh_header_summary()
        self._atualizar_navegacao()

    def _ir_para(self, indice: int) -> None:
        self.tabs.setCurrentIndex(indice)
        self._atualizar_navegacao()

    def _atualizar_navegacao(self) -> None:
        atual = self.tabs.currentIndex()
        for i, (botao, (nome, _sub)) in enumerate(zip(self.nav_buttons, PAGINAS)):
            feito = i < atual < 4
            marca = "⚙" if i == 4 else "✓" if feito else str(i + 1)
            fundo = "#E8A33D" if i == atual else "#1F6F6A" if feito else None
            botao.setIcon(_marcador(marca, fundo))
            botao.setText(f"  {nome}")
            botao.setChecked(i == atual)
        titulo, subtitulo = PAGINAS[atual]
        self.lbl_page_title.setText(titulo)
        self.lbl_page_sub.setText(subtitulo)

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
        elif index == 4:
            self.tab_config.mostrar_copias(self.db.listar_copias())
        self._refresh_header_summary()
        self._atualizar_navegacao()

    def _refresh_header_summary(self) -> None:
        escola = self.db.get_escola()
        turnos_ativos = self.db.list_turnos(only_active=True)
        profs = self.db.list_professores()
        turmas = self.db.list_turmas()
        slots = self.db.list_horario()

        cid = f" · {escola.cidade}" if escola.cidade else ""
        self.lbl_school_sub.setText(f"{escola.nome}\n{escola.nivel_ensino} · {escola.ano_letivo}{cid}")
        self.lbl_status_bar.setText(
            f"v{__version__}  |  Nível: {escola.nivel_ensino}  |  Turnos ativos: {len(turnos_ativos)}  |  "
            f"Professores: {len(profs)}  |  Turmas: {len(turmas)}  |  "
            f"Aulas no horário: {len(slots)}  |  Banco: {self.db.db_path}"
        )

    def _open_matrizes(self) -> None:
        dialogo = MatrizesDialog(self.db, self)
        dialogo.exec()
        if dialogo.alterou:
            self._refresh_all_tabs()

    def _refresh_all_tabs(self) -> None:
        self.tab_escola.refresh()
        self.tab_professores.refresh()
        self.tab_turmas.refresh()
        self.tab_horario.refresh()
        self.tab_config.mostrar_copias(self.db.listar_copias())
        self._refresh_header_summary()

    def _open_import_ai_dialog(self, contexto: str = "") -> None:
        self.tab_escola.commit_pending_changes()
        dlg = ImportAIDialog(self.db, parent=self, contexto=contexto)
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
            "(3 turnos individualizados, 10 professores com Ranking 1–10 e 5 turmas técnicas).\n\n"
            "Uma cópia dos dados atuais será guardada antes (veja em Configurações). Deseja continuar?",
        )
        if resp == QMessageBox.StandardButton.Yes:
            self.tab_escola.commit_pending_changes()
            if not guardar_copia(self, self.db, "antes_do_exemplo"):
                return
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
            "Exportar Dados do CEEP Horário",
            f"dados_ceep_horario_{datetime.now():%Y-%m-%d}.json",
            "Dados do CEEP Horário (*.json)",
        )
        if not path:
            return
        try:
            self.db.export_backup_json(path)
        except OSError as exc:
            QMessageBox.critical(self, "Erro na Exportação", f"Não foi possível salvar o arquivo:\n{exc}")
            return
        QMessageBox.information(self, "Dados Exportados", f"Arquivo salvo em:\n{path}")

    def _import_backup(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Importar Dados do CEEP Horário",
            "",
            "Dados do CEEP Horário (*.json)",
        )
        if path:
            self._aplicar_arquivo(path)

    def _aplicar_arquivo(self, path: str) -> None:
        """Substitui os dados atuais pelos de um arquivo exportado ou de uma cópia."""
        resp = QMessageBox.question(
            self,
            "Importar Dados",
            "Os dados atuais (cadastros e horário) serão substituídos pelos do arquivo.\n\n"
            "Uma cópia dos dados atuais será guardada antes. Deseja continuar?",
        )
        if resp != QMessageBox.StandardButton.Yes:
            return
        self.tab_escola.commit_pending_changes()
        try:
            copia = self.db.salvar_copia_seguranca("antes_de_importar")
            self.db.import_backup_json(path)
        except Exception as exc:
            QMessageBox.critical(
                self,
                "Erro na Importação",
                f"Não foi possível importar o arquivo. Seus dados não foram alterados.\n\n{exc}",
            )
            return
        self._refresh_all_tabs()
        QMessageBox.information(
            self,
            "Dados Importados",
            "Dados importados com sucesso!" + (f"\n\nCópia dos dados anteriores:\n{copia}" if copia else ""),
        )

    def _open_copias(self) -> None:
        self.db.pasta_copias.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.db.pasta_copias)))

    def _new_project(self) -> None:
        resp = QMessageBox.question(
            self,
            "Novo Projeto",
            "Deseja limpar todos os cadastros atuais e iniciar uma nova escola do zero?\n\n"
            "Uma cópia dos dados atuais será guardada antes (veja em Configurações).",
        )
        if resp == QMessageBox.StandardButton.Yes:
            self.tab_escola.commit_pending_changes()
            if not guardar_copia(self, self.db, "antes_de_novo_projeto"):
                return
            self.db.reset_project()
            self._refresh_all_tabs()
            self.tabs.setCurrentIndex(0)
