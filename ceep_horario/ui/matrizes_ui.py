"""Envio de matrizes curriculares em PDF, usado em mais de uma tela."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import QFileDialog, QMessageBox, QWidget

from ceep_horario.database import Database
from ceep_horario.matrizes import ErroMatriz, ler_matriz


def adicionar_matrizes(parent: QWidget, db: Database) -> list[str]:
    """Pede os PDFs, guarda as matrizes lidas e retorna os nomes dos cursos."""
    caminhos, _ = QFileDialog.getOpenFileNames(parent, "Adicionar Matrizes Curriculares", "", "PDF (*.pdf)")
    if not caminhos:
        return []
    lidas: list[str] = []
    problemas: list[str] = []
    for caminho in caminhos:
        try:
            matriz = ler_matriz(caminho)
        except ErroMatriz as exc:
            problemas.append(f"{Path(caminho).name}: {exc}")
            continue
        db.salvar_matriz(matriz)
        lidas.append(matriz.nome)
        problemas.extend(f"{matriz.nome}: {aviso}" for aviso in matriz.avisos)

    texto = f"{len(lidas)} matriz(es) adicionada(s)."
    if lidas:
        texto += "\n" + "\n".join(lidas[:10]) + "\n\nAgora clique em '+ Nova Turma' e escolha o curso e a série."
    if problemas:
        QMessageBox.warning(parent, "Matrizes", texto + "\n\n" + "\n".join(problemas[:10]))
    else:
        QMessageBox.information(parent, "Matrizes", texto)
    return lidas
