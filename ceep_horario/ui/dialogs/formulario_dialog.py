"""Janela com o passo a passo e o código que cria o formulário no Google."""

from __future__ import annotations

from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QFont
from PySide6.QtWidgets import QApplication, QDialog, QHBoxLayout, QLabel, QPlainTextEdit, QPushButton, QVBoxLayout

PASSOS = [
    "Clique em <b>Copiar código</b>.",
    "Clique em <b>Abrir o Google Apps Script</b>, entre com a conta da escola e clique em <b>Novo projeto</b>.",
    "Apague o que estiver lá, cole o código (<b>Ctrl+V</b>) e clique em <b>Salvar</b>.",
    "Clique em <b>Executar</b> e autorize. Se o Google avisar que não verificou o app, clique em "
    "<b>Avançado</b> e depois em <b>Acessar</b> o projeto.",
    "Copie do <b>Registro de execução</b> o link para enviar aos professores.",
    "Depois das respostas, baixe a planilha (<b>Arquivo &gt; Fazer download &gt; Excel</b>) e envie em "
    "<b>Enviar Planilha Preenchida</b>.",
]


class FormularioDialog(QDialog):
    def __init__(self, codigo: str, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Formulário do Google")
        self.resize(720, 640)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 16)
        layout.setSpacing(10)

        titulo = QLabel("Criar o formulário dos professores")
        titulo.setStyleSheet("font-size: 14pt; font-weight: 700; color: #16233A;")
        layout.addWidget(titulo)

        for numero, texto in enumerate(PASSOS, 1):
            linha = QHBoxLayout()
            linha.setSpacing(10)
            bola = QLabel(str(numero))
            bola.setFixedSize(24, 24)
            bola.setAlignment(Qt.AlignmentFlag.AlignCenter)
            bola.setStyleSheet("background: #1F6F6A; color: #FFFFFF; border-radius: 12px; font-weight: 700;")
            passo = QLabel(texto)
            passo.setWordWrap(True)
            linha.addWidget(bola, 0, Qt.AlignmentFlag.AlignTop)
            linha.addWidget(passo, 1)
            layout.addLayout(linha)

        self.txt_codigo = QPlainTextEdit(codigo)
        self.txt_codigo.setReadOnly(True)
        self.txt_codigo.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        fonte = QFont("Consolas", 9)
        fonte.setStyleHint(QFont.StyleHint.Monospace)
        self.txt_codigo.setFont(fonte)
        self.txt_codigo.setStyleSheet(
            "QPlainTextEdit { background: #16233A; color: #E4E0D6; border-radius: 8px; padding: 8px; }"
        )
        layout.addWidget(self.txt_codigo, 1)

        botoes = QHBoxLayout()
        self.btn_copiar = QPushButton("Copiar código")
        self.btn_copiar.setObjectName("PrimaryBtn")
        self.btn_copiar.clicked.connect(self.copiar)
        btn_abrir = QPushButton("Abrir o Google Apps Script")
        btn_abrir.clicked.connect(lambda: QDesktopServices.openUrl(QUrl("https://script.google.com")))
        btn_fechar = QPushButton("Fechar")
        btn_fechar.clicked.connect(self.accept)
        for botao in (self.btn_copiar, btn_abrir, btn_fechar):
            botao.setAutoDefault(False)
        botoes.addWidget(self.btn_copiar)
        botoes.addWidget(btn_abrir)
        botoes.addStretch(1)
        botoes.addWidget(btn_fechar)
        layout.addLayout(botoes)

    def copiar(self) -> None:
        QApplication.clipboard().setText(self.txt_codigo.toPlainText())
        self.btn_copiar.setText("Código copiado ✓")
        QTimer.singleShot(2500, self, lambda: self.btn_copiar.setText("Copiar código"))
