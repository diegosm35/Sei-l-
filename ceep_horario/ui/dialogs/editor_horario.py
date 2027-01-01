"""Editor visual do horário: todas as turmas (ou professores) na semana, com edição à mão."""

from __future__ import annotations

from dataclasses import replace
from html import escape

from PySide6.QtCore import QEvent, QRect, QSize, Qt, QTimer
from PySide6.QtGui import QAction, QColor, QFont, QFontMetrics, QKeySequence, QPainter, QPen, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QMessageBox,
    QPushButton,
    QStyledItemDelegate,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ceep_horario.constants import DIA_NOME
from ceep_horario.database import Database
from ceep_horario.export.visao_geral import abreviar, exportar_pdf_visao_geral, nome_curto, texto_sobre
from ceep_horario.models import HorarioSlot, TurmaDisciplina, COR_SEM_PROFESSOR
from ceep_horario.solver import edicao
from ceep_horario.ui.copias import guardar_copia

VERDE = "#BBF7D0"
VERMELHO = "#FECACA"


# Cor de cada turno, na ordem cadastrada: faixa do topo e fundo das vagas.
CORES_TURNO = [("#FCD34D", "#FFFFFF"), ("#93C5FD", "#EFF6FF"), ("#C4B5FD", "#F5F3FF"), ("#86EFAC", "#F0FDF4")]


COM_CHOQUE = Qt.ItemDataRole.UserRole + 1
LARGURA_MIN, ALTURA_MIN, ALTURA_MAX = 22, 30, 48


def _cortar(texto: str, medida: QFontMetrics, largura: int) -> str:
    """Encurta até caber na célula, sem reticências."""
    while len(texto) > 1 and medida.horizontalAdvance(texto) > largura:
        texto = texto[:-1]
    return texto


class CabecalhoSemana(QHeaderView):
    """Topo em três faixas: dia da semana, turno e número da aula."""

    FAIXA = 22

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(Qt.Orientation.Horizontal, parent)
        # (dia, nome do turno, número da aula, cor do turno)
        self.colunas: list[tuple[int, str, int, str]] = []
        # Coluna -> cor do número, enquanto há uma aula pega.
        self.marcas: dict[int, str] = {}

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(super().sizeHint().width(), self.FAIXA * 3)

    def _faixa(self, p: QPainter, inicio: int, fim: int, linha: int, texto: str, cor: str) -> None:
        x = self.sectionViewportPosition(inicio)
        largura = self.sectionViewportPosition(fim) + self.sectionSize(fim) - x
        if x + largura < 0 or x > self.viewport().width():
            return
        ret = QRect(x, linha * self.FAIXA, largura, self.FAIXA)
        p.fillRect(ret, QColor(cor))
        p.setPen(QColor("#64748B"))
        p.drawRect(ret.adjusted(0, 0, -1, -1))
        # Mantém o rótulo à vista quando parte da faixa rolou para fora.
        visivel = ret.intersected(QRect(0, ret.y(), self.viewport().width(), ret.height()))
        if p.fontMetrics().horizontalAdvance(texto) > visivel.width() - 4:
            texto = texto[:3]
        p.setPen(QColor("#FFFFFF" if linha == 0 else "#16233A"))
        p.drawText(visivel, Qt.AlignmentFlag.AlignCenter, texto)

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self.viewport())
        fonte = QFont(self.font())
        fonte.setBold(True)
        p.setFont(fonte)
        total = min(len(self.colunas), self.count())
        inicio_dia = inicio_turno = 0
        for i in range(total):
            dia, turno, aula, cor = self.colunas[i]
            self._faixa(p, i, i, 2, str(aula), self.marcas.get(i, "#F1EEE6"))
            prox = self.colunas[i + 1] if i + 1 < total else None
            if prox is None or prox[:2] != (dia, turno):
                self._faixa(p, inicio_turno, i, 1, turno, cor)
                inicio_turno = i + 1
            if prox is None or prox[0] != dia:
                self._faixa(p, inicio_dia, i, 0, DIA_NOME[dia], "#16233A")
                inicio_dia = i + 1
        p.setPen(QPen(QColor("#16233A"), 3))
        for i in range(1, total):
            if self.colunas[i][0] != self.colunas[i - 1][0]:
                x = self.sectionViewportPosition(i)
                p.drawLine(x, 0, x, self.FAIXA * 3)
        p.end()


class DivisoriaDias(QStyledItemDelegate):
    """Linha grossa onde começa um dia e fina onde muda o turno."""

    def __init__(self, cabecalho: CabecalhoSemana) -> None:
        super().__init__(cabecalho)
        self.cabecalho = cabecalho

    def paint(self, painter, option, index) -> None:
        super().paint(painter, option, index)
        if index.data(COM_CHOQUE):
            painter.save()
            painter.setPen(QPen(QColor("#DC2626"), 4))
            painter.drawRect(option.rect.adjusted(2, 2, -3, -3))
            painter.restore()
        c, colunas = index.column(), self.cabecalho.colunas
        if c <= 0 or c >= len(colunas) or colunas[c][:2] == colunas[c - 1][:2]:
            return
        novo_dia = colunas[c][0] != colunas[c - 1][0]
        painter.save()
        painter.setPen(QPen(QColor("#16233A" if novo_dia else "#475569"), 3 if novo_dia else 1))
        painter.drawLine(option.rect.topLeft(), option.rect.bottomLeft())
        painter.restore()


class EditorHorario(QDialog):
    def __init__(self, db: Database, parent: QWidget | None = None, somente_ver: bool = False) -> None:
        super().__init__(parent)
        self.db = db
        # Mesma grade embutida na aba 4, só para consulta.
        self.somente_ver = somente_ver
        self.setWindowTitle("Editar Horário")
        self.setWindowFlag(Qt.WindowType.WindowMaximizeButtonHint, True)
        self.resize(1300, 720)
        self.alterado = False
        self._copia_feita = False
        self._historico: list[tuple[list[HorarioSlot], TurmaDisciplina | None]] = []
        # Aula "na mão": HorarioSlot (está na grade) ou TurmaDisciplina (está de fora).
        self._pegada: HorarioSlot | TurmaDisciplina | None = None
        self._destinos: dict[tuple[int, int], tuple[list[HorarioSlot], list[str]]] = {}
        self._linhas: list[int] = []
        self._colunas: list[edicao.Destino] = []
        self._celulas: dict[tuple[int, int], HorarioSlot] = {}
        self._conflitos: dict[edicao.Posicao, str] = {}

        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 6, 6, 6)
        barra = QHBoxLayout()
        self.btn_voltar = QPushButton("← Voltar")
        self.btn_voltar.setAutoDefault(False)
        self.btn_voltar.clicked.connect(self.accept)
        barra.addWidget(self.btn_voltar)
        barra.addWidget(QLabel("Ver por:"))
        self.cmb_ver = QComboBox()
        self.cmb_ver.addItem("Turmas", "turma")
        self.cmb_ver.addItem("Professores", "professor")
        self.cmb_ver.currentIndexChanged.connect(self._soltar)
        barra.addWidget(self.cmb_ver)
        barra.addWidget(QLabel("Turnos:"))
        self.chk_turnos: dict[int, QCheckBox] = {}
        self._barra_turnos = QHBoxLayout()
        barra.addLayout(self._barra_turnos)
        self.btn_desfazer = QPushButton("Desfazer (Ctrl+Z)")
        self.btn_desfazer.setAutoDefault(False)
        self.btn_desfazer.clicked.connect(self.desfazer)
        barra.addWidget(self.btn_desfazer)
        self.btn_pdf = QPushButton("Salvar em PDF...")
        self.btn_pdf.setAutoDefault(False)
        self.btn_pdf.clicked.connect(self.salvar_pdf)
        barra.addWidget(self.btn_pdf)
        ajuda = QLabel("Clique numa aula para pegá-la (os números do topo mostram onde ela cabe): verde pode, ↔ troca as duas, vermelho ou × não pode. Para tirar da grade: clique na aula e depois na caixa de baixo. Botão direito: mais opções.")
        ajuda.setObjectName("SubTitle")
        ajuda.setWordWrap(True)
        barra.addWidget(ajuda, 1)
        lay.addLayout(barra)

        self.tbl = QTableWidget()
        self.cabecalho = CabecalhoSemana(self.tbl)
        self.tbl.setHorizontalHeader(self.cabecalho)
        self.tbl.setItemDelegate(DivisoriaDias(self.cabecalho))
        self.tbl.setMouseTracking(True)
        self.tbl.setWordWrap(False)
        self.tbl.setTextElideMode(Qt.TextElideMode.ElideNone)
        self._medidas_desenhadas = (0, 0)
        self.tbl.cellEntered.connect(self.passar_mouse)
        self.tbl.horizontalScrollBar().valueChanged.connect(lambda _: self.cabecalho.viewport().update())
        self.tbl.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.tbl.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.tbl.setStyleSheet("QTableWidget { gridline-color: #94A3B8; } QTableWidget::item { padding: 0px; }")
        self.tbl.cellClicked.connect(self.clicar)
        self.tbl.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tbl.customContextMenuRequested.connect(self._menu)
        lay.addWidget(self.tbl, 1)

        rodape = QHBoxLayout()
        quadro = QFrame()
        quadro.setObjectName("Card")
        quadro.setFixedSize(430, 120)
        ql = QHBoxLayout(quadro)
        self.lbl_cor = QLabel("")
        self.lbl_cor.setFixedSize(64, 64)
        self.lbl_cor.setAlignment(Qt.AlignmentFlag.AlignCenter)
        ql.addWidget(self.lbl_cor, 0, Qt.AlignmentFlag.AlignTop)
        self.lbl_info = QLabel("")
        self.lbl_info.setWordWrap(True)
        self.lbl_info.setAlignment(Qt.AlignmentFlag.AlignTop)
        ql.addWidget(self.lbl_info, 1)
        rodape.addWidget(quadro)
        fora = QVBoxLayout()
        topo_fora = QHBoxLayout()
        lbl_fora = QLabel("Aulas fora da grade (clique para pegar):")
        topo_fora.addWidget(lbl_fora, 1)
        self.btn_tirar = QPushButton("↓ Tirar da grade (Delete)")
        self.btn_tirar.setAutoDefault(False)
        self.btn_tirar.setEnabled(False)
        self.btn_tirar.clicked.connect(self.tirar_pegada)
        topo_fora.addWidget(self.btn_tirar)
        fora.addLayout(topo_fora)
        self.lst_fora = QListWidget()
        self.lst_fora.setMaximumHeight(96)
        self.lst_fora.itemClicked.connect(self._pegar_de_fora)
        self.lst_fora.viewport().installEventFilter(self)
        fora.addWidget(self.lst_fora)
        rodape.addLayout(fora, 1)
        lay.addLayout(rodape)

        if somente_ver:
            self.setWindowFlags(Qt.WindowType.Widget)
            lay.setContentsMargins(0, 0, 0, 0)
            for w in (self.btn_voltar, self.btn_desfazer, self.btn_pdf, self.lst_fora, lbl_fora, self.btn_tirar):
                w.hide()
            ajuda.setText("Passe o mouse sobre uma aula para ver os detalhes. Para mudar, use 'Editar Horário'.")
        else:
            QShortcut(QKeySequence.StandardKey.Undo, self, activated=self.desfazer)
            QShortcut(QKeySequence.StandardKey.Delete, self, activated=self.tirar_pegada)
        self._carregar()
        self._mostrar(None)
        self.tbl.viewport().installEventFilter(self)

    # ------------------------------------------------------------------
    def _medidas(self) -> tuple[int, int]:
        """Largura e altura de cada célula para a grade ocupar a janela sem rolar."""
        largura = self.tbl.viewport().width() // max(1, len(self._colunas))
        altura = self.tbl.viewport().height() // max(1, len(self._linhas))
        return max(LARGURA_MIN, largura), max(ALTURA_MIN, min(ALTURA_MAX, altura))

    def eventFilter(self, obj, event) -> bool:  # noqa: N802
        if event.type() == QEvent.Type.Resize and obj is self.tbl.viewport():
            QTimer.singleShot(0, self._reajustar)
        # Com uma aula da grade na mão, clicar num vazio da caixa de baixo a guarda lá.
        elif (
            event.type() == QEvent.Type.MouseButtonRelease
            and obj is self.lst_fora.viewport()
            and isinstance(self._pegada, HorarioSlot)
            and self.lst_fora.itemAt(event.position().toPoint()) is None
        ):
            QTimer.singleShot(0, self.tirar_pegada)
            return True
        return super().eventFilter(obj, event)

    def _reajustar(self) -> None:
        if self._medidas() == self._medidas_desenhadas:
            return
        if self._pegada is None:
            self._desenhar()
        else:
            self._pegar(self._pegada)

    def recarregar(self) -> None:
        self._carregar()
        self._mostrar(None)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if self.somente_ver:
            event.ignore()  # Esc não pode esconder a grade embutida
            return
        if event.key() == Qt.Key.Key_Escape and self._pegada is not None:
            self._soltar()
            return
        super().keyPressEvent(event)

    def salvar_pdf(self) -> None:
        caminho, _ = QFileDialog.getSaveFileName(self, "Salvar Visão Geral", "Visao_Geral.pdf", "PDF (*.pdf)")
        if not caminho:
            return
        ctx = self.ctx
        exportar_pdf_visao_geral(
            caminho, self.db.get_escola(), list(ctx.turnos.values()), list(ctx.professores.values()),
            list(ctx.turmas.values()), list(ctx.disciplinas.values()), self.slots,
            por_professor=self.cmb_ver.currentData() == "professor",
        )
        QMessageBox.information(self, "CEEP Horário", f"PDF salvo:\n{caminho}")

    def _carregar(self) -> None:
        turnos = {t.id: t for t in self.db.list_turnos(only_active=True)}
        turmas = {tm.id: tm for tm in self.db.list_turmas() if tm.turno_id in turnos}
        self.ctx = edicao.Contexto(
            turnos=turnos,
            professores={p.id: p for p in self.db.list_professores()},
            turmas=turmas,
            disciplinas={d.id: d for d in self.db.list_disciplinas() if d.turma_id in turmas},
        )
        self.slots = [s for s in self.db.list_horario() if s.turma_id in turmas and s.turno_id in turnos]
        self._montar_filtro()
        self._desenhar()

    def _montar_filtro(self) -> None:
        """Uma caixa por turno em uso; o que foi desmarcado continua desmarcado."""
        usados = {tid for tm in self.ctx.turmas.values() for tid in tm.turnos_ids()}
        for turno in self.ctx.turnos.values():
            if turno.id in usados and turno.id not in self.chk_turnos:
                caixa = QCheckBox(turno.nome)
                caixa.setChecked(True)
                caixa.toggled.connect(self._filtrar_turnos)
                self.chk_turnos[turno.id] = caixa
                self._barra_turnos.addWidget(caixa)

    def _filtrar_turnos(self, marcado: bool) -> None:
        if not marcado and not any(c.isChecked() for c in self.chk_turnos.values()):
            self.sender().setChecked(True)  # pelo menos um turno fica na tela
            return
        self._soltar()

    def _desenhar(self) -> None:
        ctx = self.ctx
        usados = {tid for tm in ctx.turmas.values() for tid in tm.turnos_ids()}
        turnos = [
            t for t in ctx.turnos.values()
            if t.id in usados and (t.id not in self.chk_turnos or self.chk_turnos[t.id].isChecked())
        ]
        dias = sorted({d for t in turnos for d in t.dias_semana})
        self._colunas = [
            (t.id, dia, aula) for dia in dias for t in turnos for aula in range(1, t.aulas_no_dia(dia) + 1)
        ]
        por_turma = self.cmb_ver.currentData() == "turma"
        if por_turma:
            visiveis = {t.id for t in turnos}
            self._linhas = [i for i, tm in ctx.turmas.items() if visiveis & set(tm.turnos_ids())]
            nomes = [ctx.turmas[i].nome for i in self._linhas]
        else:
            ids = {d.professor_id for d in ctx.disciplinas.values() if d.professor_id in ctx.professores}
            self._linhas = sorted(ids, key=lambda i: ctx.professores[i].nome.lower())
            nomes = [ctx.professores[i].nome_exibicao for i in self._linhas]

        barra_h, barra_v = self.tbl.horizontalScrollBar().value(), self.tbl.verticalScrollBar().value()
        self.tbl.clear()
        self.tbl.setRowCount(len(self._linhas))
        self.tbl.setColumnCount(len(self._colunas))
        self.tbl.setVerticalHeaderLabels(nomes)
        ordem = {tid: i for i, tid in enumerate(ctx.turnos)}
        self.cabecalho.marcas = {}
        self.cabecalho.viewport().update()
        self.cabecalho.colunas = [
            (dia, ctx.turnos[tid].nome, aula, CORES_TURNO[ordem[tid] % len(CORES_TURNO)][0])
            for tid, dia, aula in self._colunas
        ]
        largura, altura = self._medidas_desenhadas = self._medidas()
        self.tbl.horizontalHeader().setMinimumSectionSize(LARGURA_MIN)
        self.tbl.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.tbl.verticalHeader().setMinimumSectionSize(ALTURA_MIN)
        self.tbl.verticalHeader().setDefaultSectionSize(altura)
        for r in range(len(self._linhas)):
            self.tbl.setRowHeight(r, altura)

        no_lugar = {}
        for s in self.slots:
            dono = s.turma_id if por_turma else s.professor_id
            no_lugar[(dono, (s.turno_id, s.dia, s.aula))] = s
        negrito = QFont()
        negrito.setBold(True)
        negrito.setPointSizeF(10.0 if largura >= 70 else 8.5 if largura >= 48 else 7.5 if largura >= 34 else 6.5)
        medida = QFontMetrics(negrito)
        cabe = largura - 5
        self._celulas = {}
        self._conflitos = edicao.conflitos(self.slots, ctx)
        for r, dono in enumerate(self._linhas):
            for c, coluna in enumerate(self._colunas):
                s = no_lugar.get((dono, coluna))
                if s:
                    disc = ctx.disciplinas.get(s.disciplina_id)
                    prof = ctx.professores.get(s.professor_id)
                    turma = ctx.turmas[s.turma_id]
                    materia = abreviar(disc.nome if disc else "?")
                    alto = materia if por_turma else abreviar(turma.nome)
                    baixo = (nome_curto(prof) or "SEM PROF.") if por_turma else materia
                    cadeado = "🔒" if s.fixo and largura >= 40 else ""
                    item = QTableWidgetItem(f"{cadeado}{_cortar(alto, medida, cabe)}\n{_cortar(baixo, medida, cabe)}")
                    cor = prof.cor if prof else COR_SEM_PROFESSOR
                    item.setBackground(QColor(cor))
                    item.setForeground(QColor(texto_sobre(cor)))
                    item.setFont(negrito)
                    if (s.turma_id, s.turno_id, s.dia, s.aula) in self._conflitos:
                        if largura >= 40:
                            item.setText("! " + item.text())
                        item.setData(COM_CHOQUE, True)
                    self._celulas[(r, c)] = s
                else:
                    tem = not por_turma or edicao.turma_usa(ctx, dono, coluna)
                    item = QTableWidgetItem("" if tem else "×")
                    fundo = CORES_TURNO[ordem[coluna[0]] % len(CORES_TURNO)][1]
                    item.setBackground(QColor(fundo if tem else "#E4E0D6"))
                    item.setForeground(QColor("#94A3B8"))
                item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                self.tbl.setItem(r, c, item)
        self.tbl.horizontalScrollBar().setValue(barra_h)
        self.tbl.verticalScrollBar().setValue(barra_v)

        self.lst_fora.clear()
        for disc, faltam in edicao.pendentes(self.slots, ctx):
            prof = ctx.professores.get(disc.professor_id)
            item = QListWidgetItem(
                f"{ctx.turmas[disc.turma_id].nome} — {disc.nome} — "
                f"{prof.nome_exibicao if prof else 'sem professor'}: {faltam} aula(s)"
            )
            item.setData(Qt.ItemDataRole.UserRole, disc.id)
            self.lst_fora.addItem(item)
        self.btn_desfazer.setEnabled(bool(self._historico))
        self.btn_tirar.setEnabled(False)

    def _mostrar(self, aula: HorarioSlot | TurmaDisciplina | None, aviso: str = "") -> None:
        """Quadro fixo no rodapé com matéria, turma e professor."""
        if isinstance(aula, HorarioSlot) and not aviso:
            aviso = self._conflitos.get((aula.turma_id, aula.turno_id, aula.dia, aula.aula), "")
        if aula is None:
            if not aviso and self._conflitos:
                aviso = f"{len(self._conflitos)} aula(s) com choque, marcadas com borda vermelha."
            self.lbl_cor.setText("")
            self.lbl_cor.setStyleSheet("background: transparent; border: none;")
            self.lbl_info.setText(aviso or "Passe o mouse sobre uma aula para ver os detalhes.")
            return
        na_grade = isinstance(aula, HorarioSlot)
        disc = self.ctx.disciplinas.get(aula.disciplina_id) if na_grade else aula
        prof = self.ctx.professores.get(aula.professor_id)
        cor = prof.cor if prof else COR_SEM_PROFESSOR
        nome = disc.nome if disc else "?"
        self.lbl_cor.setText(abreviar(nome))
        self.lbl_cor.setStyleSheet(
            f"background: {cor}; color: {texto_sobre(cor)}; font-weight: 700; border: 1px solid #475569;"
        )
        quando = "Fora da grade"
        if na_grade:
            turno = self.ctx.turnos[aula.turno_id]
            ini, fim = turno.horario_texto(aula.aula)
            hora = f" ({ini}–{fim})" if ini else ""
            quando = f"{DIA_NOME[aula.dia]} · {turno.nome} · {aula.aula}ª aula{hora}"
        linhas = [
            f"<b style='font-size:13pt'>{escape(nome)}</b>",
            f"<b>Turma:</b> {escape(self.ctx.turmas[aula.turma_id].nome)}",
            f"<b>Professor:</b> {escape(prof.nome_exibicao if prof else 'sem professor')}",
            quando,
        ]
        if aviso:
            linhas.append(f"<span style='color:#B91C1C'><b>{escape(aviso)}</b></span>")
        self.lbl_info.setText("<br>".join(linhas))

    def passar_mouse(self, r: int, c: int) -> None:
        aula = self._celulas.get((r, c))
        resultado = self._destinos.get((r, c))
        aviso = f"Não pode: {resultado[1][0]}" if resultado and resultado[1] else ""
        if aula is not None:
            self._mostrar(aula, aviso)
        elif self._pegada is not None:
            self._mostrar(self._pegada, aviso)

    # ------------------------------------------------------------------
    # PEGAR E SOLTAR
    # ------------------------------------------------------------------
    def _soltar(self, *_: object) -> None:
        self._pegada = None
        self._destinos = {}
        self._mostrar(None)
        self._desenhar()

    def _pegar(self, pegada: HorarioSlot | TurmaDisciplina) -> None:
        self._pegada = None
        self._desenhar()
        self._pegada = pegada
        por_turma = self.cmb_ver.currentData() == "turma"
        no_grid = isinstance(pegada, HorarioSlot)
        self.btn_tirar.setEnabled(no_grid)
        dono = pegada.turma_id if por_turma else pegada.professor_id
        self._destinos = {}
        if dono not in self._linhas:
            return
        r = self._linhas.index(dono)
        # Em célula estreita o sinal espremeria o texto; a cor do número no topo já avisa.
        largo = self._medidas_desenhadas[0] >= 40
        for (linha, col), aula in self._celulas.items():
            if aula is pegada:
                self.tbl.item(linha, col).setBackground(QColor("#FDE047"))
                self.tbl.item(linha, col).setForeground(QColor("#16233A"))
        for c, coluna in enumerate(self._colunas):
            if no_grid:
                if coluna == edicao.chave(pegada):
                    self.cabecalho.marcas[c] = "#FDE047"
                if coluna == edicao.chave(pegada) or not edicao.turma_usa(self.ctx, pegada.turma_id, coluna):
                    continue
                resultado = edicao.mover(self.slots, pegada, coluna, self.ctx)
            else:
                if not edicao.turma_usa(self.ctx, pegada.turma_id, coluna):
                    continue
                resultado = edicao.encaixar(self.slots, pegada, coluna, self.ctx, substituir=por_turma)
            self._destinos[(r, c)] = resultado
            item = self.tbl.item(r, c)
            ocupada = (r, c) in self._celulas
            self.cabecalho.marcas[c] = "#F87171" if resultado[1] else "#4ADE80"
            if not resultado[1]:
                if ocupada:
                    if largo:
                        item.setText("↔" + item.text())
                else:
                    item.setBackground(QColor(VERDE))
            else:
                if ocupada:
                    if largo:
                        item.setText("×" + item.text())
                else:
                    item.setBackground(QColor(VERMELHO))

    def clicar(self, r: int, c: int) -> None:
        if self.somente_ver:
            return
        aula = self._celulas.get((r, c))
        if self._pegada is not None:
            if aula is self._pegada:
                self._soltar()
                return
            destino = self._destinos.get((r, c))
            if destino is not None:
                novos, erros = destino
                if erros:
                    self._mostrar(self._pegada, "Não pode: " + erros[0])
                else:
                    self._aplicar(novos)
                return
        if aula is not None:
            self._pegar(aula)
            self._mostrar(aula)
        else:
            self._soltar()

    def _pegar_de_fora(self, item: QListWidgetItem) -> None:
        disc = self.ctx.disciplinas[item.data(Qt.ItemDataRole.UserRole)]
        self._pegar(disc)
        self._mostrar(disc)

    # ------------------------------------------------------------------
    # MUDANÇAS
    # ------------------------------------------------------------------
    def _aplicar(self, novos: list[HorarioSlot], disc: TurmaDisciplina | None = None) -> bool:
        """Grava a nova grade. ``disc`` é a disciplina já com o professor novo, se ele mudou."""
        if not self._copia_feita:
            if not guardar_copia(self, self.db, "antes_de_editar_horario"):
                return False
            self._copia_feita = True
        self._historico.append((self.slots, self.ctx.disciplinas[disc.id] if disc else None))
        self._gravar(novos, disc)
        return True

    def _gravar(self, slots: list[HorarioSlot], disc: TurmaDisciplina | None) -> None:
        if disc is not None:
            # Retira a grade antes, para o professor novo não colidir com o registro antigo.
            self.db.save_disciplina(disc)
        self.db.replace_horario(slots)
        self.alterado = True
        self._pegada = None
        self._destinos = {}
        self._carregar()
        self._mostrar(None, "Alteração salva.")

    def desfazer(self) -> None:
        if not self._historico:
            return
        slots, disc = self._historico.pop()
        self._gravar(slots, disc)

    def _menu(self, pos) -> None:
        if self.somente_ver:
            return
        idx = self.tbl.indexAt(pos)
        aula = self._celulas.get((idx.row(), idx.column())) if idx.isValid() else None
        if aula is None:
            self._soltar()
            return
        menu = QMenu(self)
        for texto, funcao in (
            ("Desfixar aula" if aula.fixo else "Fixar aula (não muda ao gerar de novo)", self.alternar_fixo),
            ("Tirar da grade", self.tirar),
            ("Trocar professor desta disciplina...", self._escolher_professor),
        ):
            acao = QAction(texto, self)
            acao.triggered.connect(lambda _=False, f=funcao: f(aula))
            menu.addAction(acao)
        menu.exec(self.tbl.viewport().mapToGlobal(pos))

    def alternar_fixo(self, aula: HorarioSlot) -> None:
        self._aplicar([replace(s, fixo=not s.fixo) if s is aula else s for s in self.slots])

    def tirar(self, aula: HorarioSlot) -> None:
        self._aplicar([s for s in self.slots if s is not aula])

    def tirar_pegada(self) -> None:
        if isinstance(self._pegada, HorarioSlot):
            self.tirar(self._pegada)

    def _escolher_professor(self, aula: HorarioSlot) -> None:
        profs = sorted(self.ctx.professores.values(), key=lambda p: (p.ranking, p.nome.lower()))
        nomes = [f"{p.nome_exibicao} (#{p.ranking})" for p in profs]
        atual = next((i for i, p in enumerate(profs) if p.id == aula.professor_id), 0)
        escolhido, ok = QInputDialog.getItem(
            self, "Trocar professor", "Vale para todas as aulas desta disciplina na turma:", nomes, atual, False
        )
        if ok:
            erros = self.trocar(aula.disciplina_id, profs[nomes.index(escolhido)].id)
            if erros:
                self._mostrar(aula, "Não pode trocar: " + erros[0])

    def trocar(self, disc_id: int, prof_id: int) -> list[str]:
        novos, erros = edicao.trocar_professor(self.slots, disc_id, prof_id, self.ctx)
        if not erros:
            self._aplicar(novos, replace(self.ctx.disciplinas[disc_id], professor_id=prof_id))
        return erros
