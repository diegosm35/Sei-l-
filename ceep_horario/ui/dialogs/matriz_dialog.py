"""Lista das matrizes guardadas, com atualização pelo PDF novo."""

from __future__ import annotations

from html import escape

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ceep_horario.atualizar_matriz import aplicar, comparar, turmas_da_matriz
from ceep_horario.database import Database
from ceep_horario.matrizes import ErroMatriz, Matriz, ler_matriz
from ceep_horario.ui.copias import guardar_copia
from ceep_horario.ui.matrizes_ui import adicionar_matrizes


def resumo_das_mudancas(antiga: Matriz, nova: Matriz) -> str:
    """Texto em HTML com o que muda em cada série."""
    blocos = []
    for serie in dict.fromkeys(antiga.series + nova.series):
        m = comparar(antiga, nova, serie)
        if not m:
            continue
        linhas = [f"<span style='color:#2F7D4F'>+ {escape(n)} ({a} aula(s))</span>" for n, a in m.novas]
        linhas += [f"<span style='color:#DC2626'>− {escape(n)}</span>" for n in m.removidas]
        linhas += [f"<span style='color:#B45309'>• {escape(n)}: {a} → {d} aula(s)</span>" for n, a, d in m.alteradas]
        blocos.append(f"<b>{escape(serie)}</b><br>" + "<br>".join(linhas))
    return "<br><br>".join(blocos) or "Nenhuma disciplina ou carga mudou."


class ConferirMatrizDialog(QDialog):
    """Mostra o que muda e deixa escolher as turmas que serão atualizadas."""

    def __init__(self, db: Database, antiga: Matriz, nova: Matriz, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Conferir Atualização da Matriz")
        self.resize(620, 580)
        lay = QVBoxLayout(self)

        titulo = QLabel(f"<b>Matriz atual:</b> {escape(antiga.nome)}<br><b>PDF enviado:</b> {escape(nova.nome)}")
        titulo.setWordWrap(True)
        lay.addWidget(titulo)
        avisos = list(nova.avisos)
        if nova.nome != antiga.nome:
            avisos.insert(0, "O nome do curso no PDF é diferente. Confira se é a matriz certa.")
        if avisos:
            aviso = QLabel("<br>".join(escape(a) for a in avisos))
            aviso.setWordWrap(True)
            aviso.setStyleSheet("background:#FEF3C7; color:#92400E; border-radius:6px; padding:8px;")
            lay.addWidget(aviso)

        texto = QLabel(resumo_das_mudancas(antiga, nova))
        texto.setWordWrap(True)
        texto.setAlignment(Qt.AlignmentFlag.AlignTop)
        texto.setContentsMargins(8, 8, 8, 8)
        rolagem = QScrollArea()
        rolagem.setWidgetResizable(True)
        rolagem.setWidget(texto)
        lay.addWidget(rolagem, 1)

        self.turmas: list[tuple[QCheckBox, int, str]] = []
        candidatas = [(t, s) for t, s in turmas_da_matriz(db, antiga) if comparar(antiga, nova, s)]
        if candidatas:
            rotulo = QLabel(
                "Atualizar também estas turmas. Os professores são mantidos; disciplina removida sai da turma "
                "e do horário; disciplina nova entra sem professor."
            )
            rotulo.setWordWrap(True)
            lay.addWidget(rotulo)
            for turma, serie in candidatas:
                caixa = QCheckBox(f"{turma.nome}  ({serie})")
                caixa.setChecked(True)
                lay.addWidget(caixa)
                self.turmas.append((caixa, turma.id, serie))

        botoes = QHBoxLayout()
        botoes.addStretch(1)
        cancelar = QPushButton("Cancelar")
        cancelar.clicked.connect(self.reject)
        confirmar = QPushButton("Atualizar Matriz")
        confirmar.setObjectName("PrimaryBtn")
        confirmar.clicked.connect(self.accept)
        botoes.addWidget(cancelar)
        botoes.addWidget(confirmar)
        lay.addLayout(botoes)

    def turmas_escolhidas(self) -> list[tuple[int, str]]:
        return [(turma_id, serie) for caixa, turma_id, serie in self.turmas if caixa.isChecked()]


class MatrizesDialog(QDialog):
    def __init__(self, db: Database, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.db = db
        self.alterou = False
        self.setWindowTitle("Matrizes Curriculares")
        self.resize(640, 440)
        lay = QVBoxLayout(self)
        rotulo = QLabel("Quando a matriz de um curso mudar, selecione o curso e envie o PDF novo.")
        rotulo.setWordWrap(True)
        lay.addWidget(rotulo)
        self.lista = QListWidget()
        self.lista.itemSelectionChanged.connect(self._ao_selecionar)
        lay.addWidget(self.lista, 1)

        botoes = QHBoxLayout()
        self.btn_atualizar = QPushButton("Atualizar com PDF novo...")
        self.btn_atualizar.setObjectName("PrimaryBtn")
        self.btn_atualizar.clicked.connect(self._atualizar)
        adicionar = QPushButton("Adicionar Matriz (PDF)...")
        adicionar.clicked.connect(self._adicionar)
        self.btn_excluir = QPushButton("Excluir")
        self.btn_excluir.setObjectName("DangerBtn")
        self.btn_excluir.clicked.connect(self._excluir)
        fechar = QPushButton("Fechar")
        fechar.clicked.connect(self.accept)
        for botao in (self.btn_atualizar, adicionar, self.btn_excluir):
            botoes.addWidget(botao)
        botoes.addStretch(1)
        botoes.addWidget(fechar)
        lay.addLayout(botoes)
        self._carregar()

    def _carregar(self) -> None:
        self.lista.clear()
        for matriz in self.db.list_matrizes():
            totais = ", ".join(
                f"{s}: {sum(a for _, a in matriz.disciplinas_da_serie(s))} aulas" for s in matriz.series
            )
            item = QListWidgetItem(f"{matriz.nome}\n   {totais}")
            item.setData(Qt.ItemDataRole.UserRole, matriz.nome)
            self.lista.addItem(item)
        if not self.lista.count():
            self.lista.addItem("Nenhuma matriz guardada.")
        self._ao_selecionar()

    def _selecionada(self) -> Matriz | None:
        itens = self.lista.selectedItems()
        nome = itens[0].data(Qt.ItemDataRole.UserRole) if itens else None
        return next((m for m in self.db.list_matrizes() if m.nome == nome), None)

    def _ao_selecionar(self) -> None:
        tem = self._selecionada() is not None
        self.btn_atualizar.setEnabled(tem)
        self.btn_excluir.setEnabled(tem)

    def _adicionar(self) -> None:
        if adicionar_matrizes(self, self.db):
            self.alterou = True
            self._carregar()

    def _excluir(self) -> None:
        matriz = self._selecionada()
        if not matriz:
            return
        resposta = QMessageBox.question(
            self,
            "Excluir Matriz",
            f"Excluir a matriz '{matriz.nome}'?\nAs turmas já criadas continuam como estão.",
        )
        if resposta == QMessageBox.StandardButton.Yes:
            self.db.excluir_matriz(matriz.nome)
            self.alterou = True
            self._carregar()

    def _atualizar(self) -> None:
        antiga = self._selecionada()
        if not antiga:
            return
        caminho, _ = QFileDialog.getOpenFileName(self, "PDF da matriz nova", "", "PDF (*.pdf)")
        if not caminho:
            return
        try:
            nova = ler_matriz(caminho)
        except ErroMatriz as exc:
            QMessageBox.warning(self, "Matriz", str(exc))
            return
        conferir = ConferirMatrizDialog(self.db, antiga, nova, self)
        if conferir.exec() != QDialog.DialogCode.Accepted:
            return
        if not guardar_copia(self, self.db, "antes_da_matriz"):
            return
        turmas = conferir.turmas_escolhidas()
        aplicar(self.db, antiga, nova, turmas)
        self.alterou = True
        self._carregar()
        QMessageBox.information(
            self, "Matriz Atualizada", f"Matriz atualizada. Turmas atualizadas: {len(turmas)}."
        )
