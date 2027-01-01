"""Cópia automática dos dados antes de ações que apagam ou refazem o trabalho."""

from __future__ import annotations

from PySide6.QtWidgets import QMessageBox, QWidget

from ceep_horario.database import Database


def guardar_copia(parent: QWidget, db: Database, motivo: str) -> bool:
    """Retorna False se a cópia falhar; nesse caso a ação não deve continuar."""
    try:
        db.salvar_copia_seguranca(motivo)
    except OSError as exc:
        QMessageBox.critical(
            parent,
            "Cópia de Segurança",
            f"Não foi possível guardar a cópia dos dados atuais, então nada foi alterado.\\n\\n{exc}",
        )
        return False
    return True
