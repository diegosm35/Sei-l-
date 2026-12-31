"""Ponto de entrada do aplicativo desktop CEEP Horário."""

from __future__ import annotations

from pathlib import Path
import sys

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

from ceep_horario import __app_name__
from ceep_horario.database import Database
from ceep_horario.ui.icon_factory import generate_app_icon
from ceep_horario.ui.main_window import MainWindow
from ceep_horario.ui.theme import APP_STYLESHEET


def _resource_path(relative: str) -> Path:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    return base / relative


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName(__app_name__)
    app.setStyle("Fusion")
    app.setStyleSheet(APP_STYLESHEET)

    ico_path = _resource_path("assets/ceep_horario.ico")
    if not ico_path.exists():
        # Gera automaticamente se executado via código-fonte
        local_ico = Path(__file__).resolve().parent / "assets" / "ceep_horario.ico"
        try:
            ico_path = generate_app_icon(local_ico)
        except Exception:
            ico_path = local_ico
    if ico_path.exists():
        app.setWindowIcon(QIcon(str(ico_path)))

    db = Database()
    window = MainWindow(db)
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
