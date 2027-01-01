import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QMessageBox

from ceep_horario.database import Database
from ceep_horario.ui.dialogs.atribuir_dialog import AtribuirDialog


def test_marcar_e_desmarcar_materias(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Yes)
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: None)
    db = Database(tmp_path / "t.db")
    db.load_sample_ceep_data()
    prof = db.list_professores()[0]
    dialogo = AtribuirDialog(db, prof.id)
    linhas = [f for _, f in dialogo._linhas()]
    dele = next(f for f in linhas if f.checkState(0) == Qt.CheckState.Checked)
    outro = next(f for f in linhas if f.checkState(0) == Qt.CheckState.Unchecked)
    dele.setCheckState(0, Qt.CheckState.Unchecked)
    outro.setCheckState(0, Qt.CheckState.Checked)
    dialogo.salvar()

    depois = {d.id: d.professor_id for d in db.list_disciplinas()}
    assert depois[dele.data(0, Qt.ItemDataRole.UserRole)] is None
    assert depois[outro.data(0, Qt.ItemDataRole.UserRole)] == prof.id
