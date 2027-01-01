import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from ceep_horario.database import Database
from ceep_horario.ui.tabs.tab_escola import TabEscola


def test_mudar_o_inicio_refaz_os_horarios(tmp_path):
    app = QApplication.instance() or QApplication([])
    db = Database(tmp_path / "t.db")
    aba = TabEscola(db)
    turno_id = aba._current_turno_id

    aba.ed_hora_inicio.setText("7h")
    aba._mark_dirty_turno()
    assert aba._save_current_turno(show_feedback=False)

    assert db.get_turno(turno_id).horario_texto(1) == ("07:00", "07:50")
    assert aba.ed_hora_inicio.text() == "07:00"

    aba.sp_duracao_aula.setValue(45)
    assert aba._save_current_turno(show_feedback=False)
    assert db.get_turno(turno_id).horario_texto(1) == ("07:00", "07:45")
    assert aba.sp_duracao_aula.value() == 45
