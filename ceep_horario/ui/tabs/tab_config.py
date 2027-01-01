"""Aba Configurações: opções gerais do aplicativo."""

from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

_MOTIVOS = {
    "antes_de_novo_projeto": "Antes de um novo projeto",
    "antes_do_exemplo": "Antes de carregar o exemplo",
    "antes_de_gerar_horario": "Antes de gerar o horário",
    "antes_de_importar": "Antes de importar dados",
    "antes_da_planilha": "Antes de importar planilha",
    "antes_de_substituir": "Antes de substituir pela IA",
    "antes_da_matriz": "Antes de atualizar uma matriz",
}


def descrever_copia(caminho: Path) -> str:
    """Transforma o nome do arquivo em 'data hora — motivo'."""
    achado = re.match(r"(.+?)_(\d{4}-\d\d-\d\d_\d\d-\d\d-\d\d)", caminho.stem)
    if not achado:
        return caminho.stem
    quando = datetime.strptime(achado[2], "%Y-%m-%d_%H-%M-%S")
    return f"{quando:%d/%m/%Y %H:%M}  —  {_MOTIVOS.get(achado[1], achado[1])}"


class TabConfig(QWidget):
    """Cada assunto fica num grupo próprio; novas configurações entram como novos grupos."""

    matrizes_requested = Signal()
    export_requested = Signal()
    import_requested = Signal()
    copias_requested = Signal()
    restaurar_requested = Signal(str)  # caminho da cópia

    def __init__(self) -> None:
        super().__init__()
        # Rolagem para os grupos não se sobreporem em janelas pequenas.
        externo = QVBoxLayout(self)
        externo.setContentsMargins(0, 0, 0, 0)
        rolagem = QScrollArea()
        rolagem.setWidgetResizable(True)
        rolagem.setFrameShape(QScrollArea.Shape.NoFrame)
        externo.addWidget(rolagem)
        conteudo = QWidget()
        rolagem.setWidget(conteudo)

        lay = QVBoxLayout(conteudo)
        lay.setContentsMargins(16, 16, 16, 16)
        lay.setSpacing(14)
        lay.addWidget(self._grupo_matrizes())
        lay.addWidget(self._grupo_dados())
        lay.addWidget(self._grupo_copias(), 1)

    def _grupo_matrizes(self) -> QGroupBox:
        grupo = QGroupBox("Matrizes curriculares")
        lay = QVBoxLayout(grupo)
        lay.setSpacing(10)
        texto = QLabel("Veja as matrizes guardadas e, quando um curso mudar, envie o PDF novo para atualizar.")
        texto.setWordWrap(True)
        lay.addWidget(texto)
        linha = QHBoxLayout()
        self.btn_matrizes = QPushButton("Gerenciar Matrizes...")
        self.btn_matrizes.clicked.connect(self.matrizes_requested)
        linha.addWidget(self.btn_matrizes)
        linha.addStretch()
        lay.addLayout(linha)
        return grupo

    def _grupo_dados(self) -> QGroupBox:
        grupo = QGroupBox("Compartilhar dados")
        lay = QVBoxLayout(grupo)
        lay.setSpacing(10)

        texto = QLabel(
            "Exportar salva a escola, os turnos, os professores, as turmas, as disciplinas e o horário "
            "gerado num único arquivo, que você pode enviar a outra pessoa. A chave da IA Gemini não vai "
            "no arquivo.\n\n"
            "Importar carrega um desses arquivos e substitui os dados atuais. Uma cópia deles é guardada antes."
        )
        texto.setWordWrap(True)
        lay.addWidget(texto)

        botoes = QHBoxLayout()
        self.btn_exportar = QPushButton("Exportar Dados")
        self.btn_exportar.clicked.connect(self.export_requested)
        botoes.addWidget(self.btn_exportar)
        self.btn_importar = QPushButton("Importar Dados")
        self.btn_importar.clicked.connect(self.import_requested)
        botoes.addWidget(self.btn_importar)
        botoes.addStretch()
        lay.addLayout(botoes)
        return grupo

    def _grupo_copias(self) -> QGroupBox:
        grupo = QGroupBox("Cópias automáticas")
        lay = QVBoxLayout(grupo)
        lay.setSpacing(10)

        texto = QLabel(
            "Antes de criar um novo projeto, carregar o exemplo, gerar um horário por cima de outro ou importar, "
            "o programa guarda uma cópia dos dados na pasta 'Copias de Seguranca', dentro da pasta do programa."
        )
        texto.setWordWrap(True)
        lay.addWidget(texto)

        self.lista_copias = QListWidget()
        self.lista_copias.setMinimumHeight(110)
        self.lista_copias.itemSelectionChanged.connect(self._ao_selecionar)
        lay.addWidget(self.lista_copias)

        botoes = QHBoxLayout()
        self.btn_restaurar = QPushButton("Restaurar Selecionada")
        self.btn_restaurar.setEnabled(False)
        self.btn_restaurar.clicked.connect(self._restaurar)
        botoes.addWidget(self.btn_restaurar)
        self.btn_copias = QPushButton("Abrir Pasta das Cópias")
        self.btn_copias.clicked.connect(self.copias_requested)
        botoes.addWidget(self.btn_copias)
        botoes.addStretch()
        lay.addLayout(botoes)
        return grupo

    def mostrar_copias(self, caminhos: list[Path]) -> None:
        self.lista_copias.clear()
        for caminho in caminhos:
            item = QListWidgetItem(descrever_copia(caminho))
            item.setData(Qt.ItemDataRole.UserRole, str(caminho))
            item.setToolTip(str(caminho))
            self.lista_copias.addItem(item)
        self._ao_selecionar()

    def _ao_selecionar(self) -> None:
        self.btn_restaurar.setEnabled(bool(self.lista_copias.selectedItems()))

    def _restaurar(self) -> None:
        for item in self.lista_copias.selectedItems():
            self.restaurar_requested.emit(item.data(Qt.ItemDataRole.UserRole))
