"""Assistente interativo de Importação com IA (Excel, PDF, CSV e Word) para Professores e Turmas/Disciplinas."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QTabWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ceep_horario.ai.importer_service import aplicar_extracao_no_banco, extrair_documento_com_ia
from ceep_horario.ai.local_parser import extrair_lista_dias, extrair_lista_turnos, reconciliar_extracao
from ceep_horario.ai.schemas import AtribuicaoExtraida, DadosExtraidosDocumento, ProfessorExtraido
from ceep_horario.database import Database
from ceep_horario.models import Turno
from ceep_horario.ui.matrizes_ui import adicionar_matrizes
from ceep_horario.formulario import roteiro_formulario
from ceep_horario.ui.dialogs.formulario_dialog import FormularioDialog
from ceep_horario.planilhas import (
    eh_modelo,
    gerar_modelo_professores,
    gerar_modelo_turmas,
    importar_planilha,
)
from ceep_horario.ui.copias import guardar_copia


class ExtractionWorker(QThread):
    """Executa leitura e análise por IA em thread separada para não travar a janela."""

    finished_data = Signal(object)
    failed_error = Signal(str)

    def __init__(
        self,
        files: list[Path],
        turnos: list[Turno],
        api_key: str,
        usar_gemini: bool,
    ) -> None:
        super().__init__()
        self._files = files
        self._turnos = turnos
        self._api_key = api_key
        self._usar_gemini = usar_gemini

    def run(self) -> None:
        try:
            profs_all: list[ProfessorExtraido] = []
            atribs_all: list[AtribuicaoExtraida] = []
            motores: list[str] = []
            obs_all: list[str] = []

            for fpath in self._files:
                res = extrair_documento_com_ia(
                    path=fpath,
                    turnos_existentes=self._turnos,
                    api_key=self._api_key,
                    usar_gemini=self._usar_gemini,
                )
                profs_all.extend(res.professores)
                atribs_all.extend(res.atribuicoes)
                if res.motor_usado not in motores:
                    motores.append(res.motor_usado)
                for ob in res.observacoes:
                    obs_all.append(f"[{fpath.name}] {ob}")

            nomes_turnos = [t.nome for t in self._turnos if t.ativo] or [t.nome for t in self._turnos]
            consolidado = reconciliar_extracao(
                profs_brutos=profs_all,
                atribs_brutas=atribs_all,
                turnos_existentes=nomes_turnos,
                motor_usado=" + ".join(motores) if motores else "IA Local Semântica (Offline)",
                observacoes=obs_all,
            )
            self.finished_data.emit(consolidado)
        except Exception as exc:
            self.failed_error.emit(str(exc))


class ImportAIDialog(QDialog):
    """Diálogo completo para importar PDFs da Secretaria / Planilhas Excel com revisão editável."""

    def __init__(self, db: Database, parent: QWidget | None = None, contexto: str = "") -> None:
        super().__init__(parent)
        self.db = db
        self.contexto = contexto  # "professores", "turmas" ou "" (os dois modelos)
        self._files: list[Path] = []
        self._worker: ExtractionWorker | None = None
        self._dados: DadosExtraidosDocumento | None = None
        self.importacao_realizada = False

        self.setWindowTitle("Importação Inteligente com IA (Excel / PDF / CSV / Word)")
        self.resize(1040, 720)
        self.setMinimumSize(860, 580)
        self._build_ui()
        self._update_ai_status()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(10)

        # Cabeçalho explicativo
        title = QLabel("Importar Professores, Turmas e Disciplinas com IA")
        title.setObjectName("SectionTitle")
        sub = QLabel(
            "Carregue planilhas Excel (.xlsx, .xls), PDFs da Secretaria de Educação (.pdf), CSV ou Word (.docx). "
            "A IA identifica automaticamente professores, cargas horárias, rankings, turmas, turnos e disciplinas em diferentes formatos."
        )
        sub.setObjectName("SubTitle")
        sub.setWordWrap(True)
        root.addWidget(title)
        root.addWidget(sub)

        root.addWidget(self._card_modelo())
        root.addWidget(QLabel("Ou envie outro arquivo (Excel, PDF, CSV ou Word) para a IA ler:"))

        # Card de seleção de arquivo e motor de IA
        card_top = QFrame()
        card_top.setObjectName("Card")
        ct = QVBoxLayout(card_top)
        ct.setContentsMargins(14, 12, 14, 12)
        ct.setSpacing(8)

        row_file = QHBoxLayout()
        row_file.setSpacing(8)
        self.ed_arquivos = QLineEdit()
        self.ed_arquivos.setReadOnly(True)
        self.ed_arquivos.setPlaceholderText("Nenhum arquivo selecionado ainda (você pode selecionar 1 ou mais arquivos)...")
        row_file.addWidget(self.ed_arquivos, 1)

        self.btn_escolher = QPushButton("Selecionar Excel / PDF...")
        self.btn_escolher.setObjectName("PrimaryBtn")
        self.btn_escolher.clicked.connect(self._select_files)
        row_file.addWidget(self.btn_escolher)

        self.btn_analisar = QPushButton("Analisar com IA")
        self.btn_analisar.setObjectName("SuccessBtn")
        self.btn_analisar.setEnabled(False)
        self.btn_analisar.clicked.connect(self._run_extraction)
        row_file.addWidget(self.btn_analisar)
        ct.addLayout(row_file)

        row_ai = QHBoxLayout()
        row_ai.setSpacing(10)
        row_ai.addWidget(QLabel("Motor de IA:"))
        self.cmb_motor = QComboBox()
        self.cmb_motor.addItem("Automático (Gemini IA se chave ativa, senão IA Local Offline)", "auto")
        self.cmb_motor.addItem("Somente IA Local Semântica (100% Offline)", "local")
        row_ai.addWidget(self.cmb_motor)

        self.lbl_ai_badge = QLabel("")
        self.lbl_ai_badge.setObjectName("BadgeInfo")
        row_ai.addWidget(self.lbl_ai_badge)

        row_ai.addStretch()
        self.btn_config_key = QPushButton("Configurar Chave API Gemini...")
        self.btn_config_key.clicked.connect(self._configure_api_key)
        row_ai.addWidget(self.btn_config_key)
        ct.addLayout(row_ai)

        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        self.progress.setVisible(False)
        self.progress.setFormat("Analisando documento e identificando professores, turmas e disciplinas...")
        ct.addWidget(self.progress)

        root.addWidget(card_top)

        # Barra de resumo da extração
        self.lbl_resumo = QLabel("Selecione um arquivo Excel ou PDF e clique em 'Analisar com IA'.")
        self.lbl_resumo.setObjectName("SubTitle")
        self.lbl_resumo.setWordWrap(True)
        root.addWidget(self.lbl_resumo)

        # Abas de Prévia Editável
        self.tabs_preview = QTabWidget()

        # Aba Prévia 1: Professores
        w_profs = QWidget()
        vp = QVBoxLayout(w_profs)
        vp.setContentsMargins(8, 8, 8, 8)
        vp.setSpacing(6)
        p_bar = QHBoxLayout()
        p_bar.addWidget(QLabel("Revise ou edite qualquer célula diretamente na tabela antes de importar:"))
        p_bar.addStretch()
        btn_rm_p = QPushButton("Remover Linha Selecionada")
        btn_rm_p.setObjectName("DangerBtn")
        btn_rm_p.clicked.connect(self._remove_selected_prof_row)
        p_bar.addWidget(btn_rm_p)
        vp.addLayout(p_bar)

        self.tbl_profs = QTableWidget(0, 5)
        self.tbl_profs.setHorizontalHeaderLabels(
            ["Nome do Professor", "Aulas/sem", "Ranking (1-150)", "Turnos", "Dias de Trabalho"]
        )
        self.tbl_profs.verticalHeader().setVisible(False)
        self.tbl_profs.setAlternatingRowColors(True)
        self.tbl_profs.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.tbl_profs.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.tbl_profs.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.tbl_profs.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        self.tbl_profs.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        vp.addWidget(self.tbl_profs, 1)
        self.tabs_preview.addTab(w_profs, "Professores Identificados (0)")

        # Aba Prévia 2: Turmas e Disciplinas
        w_atribs = QWidget()
        va = QVBoxLayout(w_atribs)
        va.setContentsMargins(8, 8, 8, 8)
        va.setSpacing(6)
        a_bar = QHBoxLayout()
        a_bar.addWidget(QLabel("Revise as turmas, turnos, disciplinas, quantidades de aulas e professores vinculados:"))
        a_bar.addStretch()
        btn_rm_a = QPushButton("Remover Linha Selecionada")
        btn_rm_a.setObjectName("DangerBtn")
        btn_rm_a.clicked.connect(self._remove_selected_atrib_row)
        a_bar.addWidget(btn_rm_a)
        va.addLayout(a_bar)

        self.tbl_atribs = QTableWidget(0, 5)
        self.tbl_atribs.setHorizontalHeaderLabels(
            ["Turma", "Turno", "Disciplina", "Aulas/sem", "Professor Vinculado"]
        )
        self.tbl_atribs.verticalHeader().setVisible(False)
        self.tbl_atribs.setAlternatingRowColors(True)
        self.tbl_atribs.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.tbl_atribs.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.tbl_atribs.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self.tbl_atribs.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        self.tbl_atribs.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        va.addWidget(self.tbl_atribs, 1)
        self.tabs_preview.addTab(w_atribs, "Turmas e Disciplinas Identificadas (0)")

        root.addWidget(self.tabs_preview, 1)

        # Rodapé de confirmação
        foot = QHBoxLayout()
        foot.setSpacing(10)
        self.chk_substituir = QCheckBox("Substituir cadastros atuais de Professores e Turmas (desmarcado = Mesclar)")
        self.chk_substituir.setChecked(False)
        foot.addWidget(self.chk_substituir)
        foot.addStretch()

        btn_fechar = QPushButton("Cancelar")
        btn_fechar.clicked.connect(self.reject)
        foot.addWidget(btn_fechar)

        self.btn_confirmar = QPushButton("Confirmar e Preencher Abas")
        self.btn_confirmar.setObjectName("SuccessBtn")
        self.btn_confirmar.setEnabled(False)
        self.btn_confirmar.clicked.connect(self._confirm_import)
        foot.addWidget(self.btn_confirmar)
        root.addLayout(foot)

    # ------------------------------------------------------------------
    # PLANILHAS-MODELO
    # ------------------------------------------------------------------
    def _card_modelo(self) -> QFrame:
        card = QFrame()
        card.setObjectName("Card")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(14, 12, 14, 12)
        lay.setSpacing(8)

        texto = QLabel("Planilha-modelo: baixe, preencha no Excel e envie de volta. Ela acrescenta e atualiza, sem apagar.")
        texto.setWordWrap(True)
        lay.addWidget(texto)

        linha = QHBoxLayout()
        self.botoes_modelo: dict[str, QPushButton] = {}
        for tipo, rotulo in (("professores", "Professores"), ("turmas", "Turmas")):
            if self.contexto in ("professores", "turmas") and tipo != self.contexto:
                continue
            botao = QPushButton(f"Baixar Planilha de {rotulo}")
            botao.setAutoDefault(False)
            botao.clicked.connect(lambda _=False, t=tipo: self._baixar_modelo(t))
            linha.addWidget(botao)
            self.botoes_modelo[tipo] = botao
        self.btn_enviar_planilha = QPushButton("Enviar Planilha Preenchida")
        self.btn_enviar_planilha.setObjectName("SuccessBtn")
        self.btn_enviar_planilha.setAutoDefault(False)
        self.btn_enviar_planilha.clicked.connect(self._escolher_planilha)
        linha.addWidget(self.btn_enviar_planilha)
        if self.contexto != "turmas":
            self.btn_formulario = QPushButton("Formulário do Google...")
            self.btn_formulario.setAutoDefault(False)
            self.btn_formulario.setToolTip("Os professores respondem no Google e você envia a planilha de respostas aqui.")
            self.btn_formulario.clicked.connect(self._mostrar_formulario)
            linha.addWidget(self.btn_formulario)
        if self.contexto != "professores":
            self.btn_matriz = QPushButton("Adicionar Matriz do Curso (PDF)...")
            self.btn_matriz.setAutoDefault(False)
            self.btn_matriz.clicked.connect(lambda: adicionar_matrizes(self, self.db))
            linha.addWidget(self.btn_matriz)
        linha.addStretch()
        lay.addLayout(linha)
        return card

    def _baixar_modelo(self, tipo: str) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self, "Salvar Planilha-Modelo", f"modelo_{tipo}.xlsx", "Planilha do Excel (*.xlsx)"
        )
        if not path:
            return
        gerar = gerar_modelo_professores if tipo == "professores" else gerar_modelo_turmas
        try:
            gerar(self.db, path)
        except OSError as exc:
            QMessageBox.critical(
                self, "Erro ao Salvar", f"Não foi possível salvar. Feche o arquivo no Excel e tente de novo.\n\n{exc}"
            )
            return
        QMessageBox.information(self, "Planilha Salva", f"Planilha salva em:\n{path}")

    def _mostrar_formulario(self) -> None:
        FormularioDialog(roteiro_formulario(self.db), self).exec()

    def _escolher_planilha(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Enviar Planilha Preenchida", "", "Planilha do Excel (*.xlsx)"
        )
        if path:
            self._importar_modelo(path)

    def _importar_modelo(self, path: str | Path) -> None:
        try:
            resumo, copia = importar_planilha(self.db, path)
        except Exception as exc:
            QMessageBox.critical(
                self, "Planilha Não Importada", f"Nada foi alterado. Corrija e envie de novo:\n\n{exc}"
            )
            return
        self.importacao_realizada = True
        QMessageBox.information(
            self,
            "Planilha Importada",
            resumo + (f"\n\nCópia dos dados anteriores:\n{copia}" if copia else ""),
        )
        self.accept()

    def _update_ai_status(self) -> None:
        chave = self.db.get_config("gemini_api_key", "").strip()
        if chave:
            self.lbl_ai_badge.setText("● Gemini IA + Offline Ativos")
            self.lbl_ai_badge.setObjectName("BadgeOk")
        else:
            self.lbl_ai_badge.setText("IA Local Offline Pronta (Chave Gemini opcional)")
            self.lbl_ai_badge.setObjectName("BadgeInfo")
        self.lbl_ai_badge.style().unpolish(self.lbl_ai_badge)
        self.lbl_ai_badge.style().polish(self.lbl_ai_badge)

    def _configure_api_key(self) -> None:
        atual = self.db.get_config("gemini_api_key", "")
        chave, ok = QInputDialog.getText(
            self,
            "Configurar Chave API do Google Gemini",
            "Informe sua chave API do Google Gemini (opcional — usada para PDFs escaneados ou layouts muito complexos).\n"
            "Deixe em branco para usar somente a IA Local Offline.\n"
            "Você pode gerar uma chave gratuita em: aistudio.google.com/apikey",
            QLineEdit.EchoMode.Password,
            atual,
        )
        if ok:
            self.db.set_config("gemini_api_key", chave.strip())
            self._update_ai_status()

    def _select_files(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(
            self,
            "Selecionar Documentos Escolares (Excel / PDF / CSV / Word)",
            "",
            "Documentos Suportados (*.xlsx *.xls *.pdf *.csv *.docx *.txt);;"
            "Planilhas Excel (*.xlsx *.xls *.csv);;"
            "Arquivos PDF (*.pdf);;"
            "Documentos Word (*.docx);;"
            "Todos os Arquivos (*.*)",
        )
        if not paths:
            return
        modelos = [p for p in paths if eh_modelo(p)]
        if modelos:
            if len(paths) > 1:
                QMessageBox.warning(self, "CEEP Horário", "Envie a planilha-modelo sozinha, uma de cada vez.")
            else:
                self._importar_modelo(modelos[0])
            return
        self._files = [Path(p) for p in paths]
        self.ed_arquivos.setText("; ".join(p.name for p in self._files))
        self.btn_analisar.setEnabled(True)
        # Já inicia a análise automaticamente para agilidade do gestor!
        self._run_extraction()

    def _run_extraction(self) -> None:
        if not self._files:
            return
        if self._worker is not None and self._worker.isRunning():
            return

        usar_gemini = self.cmb_motor.currentData() == "auto"
        api_key = self.db.get_config("gemini_api_key", "")
        turnos = self.db.list_turnos()

        self.btn_analisar.setEnabled(False)
        self.btn_escolher.setEnabled(False)
        self.btn_confirmar.setEnabled(False)
        self.progress.setVisible(True)
        self.lbl_resumo.setText("Analisando documento(s) com IA...")

        self._worker = ExtractionWorker(self._files, turnos, api_key, usar_gemini)
        self._worker.finished_data.connect(self._on_extraction_done)
        self._worker.failed_error.connect(self._on_extraction_error)
        self._worker.start()

    def _on_extraction_done(self, dados: DadosExtraidosDocumento) -> None:
        self.progress.setVisible(False)
        self.btn_analisar.setEnabled(True)
        self.btn_escolher.setEnabled(True)
        self._dados = dados

        self._populate_preview_tables(dados)

        tem_dados = bool(dados.professores or dados.atribuicoes)
        self.btn_confirmar.setEnabled(tem_dados)

        obs_txt = ("  |  " + " ".join(dados.observacoes[:2])) if dados.observacoes else ""
        self.lbl_resumo.setText(
            f"Motor utilizado: {dados.motor_usado}  •  "
            f"Encontrados {len(dados.professores)} professor(es) e {len(dados.atribuicoes)} disciplina(s) em turmas."
            f"{obs_txt}"
        )

    def _on_extraction_error(self, msg: str) -> None:
        self.progress.setVisible(False)
        self.btn_analisar.setEnabled(True)
        self.btn_escolher.setEnabled(True)
        self.lbl_resumo.setText(f"Erro na leitura: {msg}")
        QMessageBox.warning(self, "Erro na Importação com IA", f"Não foi possível analisar o arquivo:\n{msg}")

    def _populate_preview_tables(self, dados: DadosExtraidosDocumento) -> None:
        # Tabela Professores
        self.tbl_profs.setRowCount(len(dados.professores))
        for r, p in enumerate(dados.professores):
            self.tbl_profs.setItem(r, 0, QTableWidgetItem(p.nome))
            it_ch = QTableWidgetItem(str(p.carga_horaria))
            it_ch.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.tbl_profs.setItem(r, 1, it_ch)

            it_rk = QTableWidgetItem(str(p.ranking) if p.ranking is not None else "")
            it_rk.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.tbl_profs.setItem(r, 2, it_rk)

            self.tbl_profs.setItem(r, 3, QTableWidgetItem(", ".join(p.turnos)))
            self.tbl_profs.setItem(r, 4, QTableWidgetItem(", ".join(p.dias)))
        self.tabs_preview.setTabText(0, f"Professores Identificados ({len(dados.professores)})")

        # Tabela Atribuições
        self.tbl_atribs.setRowCount(len(dados.atribuicoes))
        for r, a in enumerate(dados.atribuicoes):
            self.tbl_atribs.setItem(r, 0, QTableWidgetItem(a.turma))
            self.tbl_atribs.setItem(r, 1, QTableWidgetItem(a.turno))
            self.tbl_atribs.setItem(r, 2, QTableWidgetItem(a.disciplina))
            it_a = QTableWidgetItem(str(a.aulas_semanais))
            it_a.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.tbl_atribs.setItem(r, 3, it_a)
            self.tbl_atribs.setItem(r, 4, QTableWidgetItem(a.professor))
        self.tabs_preview.setTabText(1, f"Turmas e Disciplinas Identificadas ({len(dados.atribuicoes)})")

    def _remove_selected_prof_row(self) -> None:
        row = self.tbl_profs.currentRow()
        if row >= 0:
            self.tbl_profs.removeRow(row)
            self.tabs_preview.setTabText(0, f"Professores Identificados ({self.tbl_profs.rowCount()})")

    def _remove_selected_atrib_row(self) -> None:
        row = self.tbl_atribs.currentRow()
        if row >= 0:
            self.tbl_atribs.removeRow(row)
            self.tabs_preview.setTabText(1, f"Turmas e Disciplinas Identificadas ({self.tbl_atribs.rowCount()})")

    def _read_edited_data(self) -> DadosExtraidosDocumento:
        turnos_nomes = [t.nome for t in self.db.list_turnos()]
        profs: list[ProfessorExtraido] = []
        for r in range(self.tbl_profs.rowCount()):
            nome = (self.tbl_profs.item(r, 0).text() if self.tbl_profs.item(r, 0) else "").strip()
            if not nome:
                continue
            ch_txt = (self.tbl_profs.item(r, 1).text() if self.tbl_profs.item(r, 1) else "20").strip()
            rk_txt = (self.tbl_profs.item(r, 2).text() if self.tbl_profs.item(r, 2) else "").strip()
            tr_txt = (self.tbl_profs.item(r, 3).text() if self.tbl_profs.item(r, 3) else "").strip()
            di_txt = (self.tbl_profs.item(r, 4).text() if self.tbl_profs.item(r, 4) else "").strip()
            try:
                ch = max(1, int(ch_txt))
            except ValueError:
                ch = 20
            try:
                rk = int(rk_txt) if rk_txt else None
            except ValueError:
                rk = None
            profs.append(
                ProfessorExtraido(
                    nome=nome,
                    carga_horaria=ch,
                    ranking=rk,
                    turnos=extrair_lista_turnos(tr_txt, turnos_nomes) if tr_txt else [],
                    dias=extrair_lista_dias(di_txt) if di_txt else ["Seg", "Ter", "Qua", "Qui", "Sex"],
                )
            )

        atribs: list[AtribuicaoExtraida] = []
        for r in range(self.tbl_atribs.rowCount()):
            turma = (self.tbl_atribs.item(r, 0).text() if self.tbl_atribs.item(r, 0) else "").strip()
            turno = (self.tbl_atribs.item(r, 1).text() if self.tbl_atribs.item(r, 1) else "").strip()
            disc = (self.tbl_atribs.item(r, 2).text() if self.tbl_atribs.item(r, 2) else "").strip()
            aulas_txt = (self.tbl_atribs.item(r, 3).text() if self.tbl_atribs.item(r, 3) else "2").strip()
            prof = (self.tbl_atribs.item(r, 4).text() if self.tbl_atribs.item(r, 4) else "").strip()
            if not turma or not disc:
                continue
            try:
                aulas = max(1, int(aulas_txt))
            except ValueError:
                aulas = 2
            atribs.append(
                AtribuicaoExtraida(
                    turma=turma,
                    turno=turno,
                    disciplina=disc,
                    aulas_semanais=aulas,
                    professor=prof,
                )
            )

        return DadosExtraidosDocumento(
            professores=profs,
            atribuicoes=atribs,
            motor_usado=self._dados.motor_usado if self._dados else "IA Local",
        )

    def _confirm_import(self) -> None:
        dados_finais = self._read_edited_data()
        if not dados_finais.professores and not dados_finais.atribuicoes:
            QMessageBox.warning(self, "CEEP Horário", "Não há dados válidos para importar.")
            return

        substituir = self.chk_substituir.isChecked()
        if substituir:
            resp = QMessageBox.question(
                self,
                "Confirmar Substituição",
                "Você marcou 'Substituir cadastros atuais'. Todos os professores e turmas existentes serão substituídos.\n\nDeseja continuar?",
            )
            if resp != QMessageBox.StandardButton.Yes:
                return
            if not guardar_copia(self, self.db, "antes_de_substituir"):
                return

        resumo = aplicar_extracao_no_banco(self.db, dados_finais, substituir_existentes=substituir)
        self.importacao_realizada = True
        QMessageBox.information(
            self,
            "Importação Concluída",
            "Dados importados com sucesso para as Abas Professores e Turmas/Disciplinas!\n\n"
            f"• Professores criados: {resumo['professores_criados']}\n"
            f"• Professores atualizados: {resumo['professores_atualizados']}\n"
            f"• Turmas criadas: {resumo['turmas_criadas']}\n"
            f"• Disciplinas cadastradas: {resumo['disciplinas_criadas']}",
        )
        self.accept()
