"""Testes da correção da Aba 1 (aulas por turno), exportação PDF/Excel/CSV e interface PySide6."""

from __future__ import annotations

import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from ceep_horario.database import Database
from ceep_horario.export.excel_exporter import exportar_csv, exportar_excel
from ceep_horario.export.pdf_exporter import exportar_pdf_completo
from ceep_horario.solver.engine import GeradorHorario
from ceep_horario.ui.dialogs.import_ai_dialog import ImportAIDialog
from ceep_horario.ui.main_window import MainWindow
from ceep_horario.ui.theme import APP_STYLESHEET


def _get_app() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
        app.setStyle("Fusion")
        app.setStyleSheet(APP_STYLESHEET)
    return app  # type: ignore[return-value]


def test_16_correcao_aba1_atualizacao_aulas_por_turno_nao_volta_para_5(tmp_path: Path) -> None:
    """Teste de regressão direto: alterar aulas por turno (5 -> 6 e 5 -> 7) e clicar Atualizar persiste de verdade."""
    app = _get_app()
    db_file = tmp_path / "aba1_fix.db"
    db = Database(db_file)
    win = MainWindow(db)
    win.show()
    app.processEvents()

    # Turno 0 (Matutino): altera de 5 para 6 aulas/dia e clica no novo botão Atualizar Escola e Turnos
    win.tab_escola.list_turnos.setCurrentRow(0)
    app.processEvents()
    win.tab_escola.ed_nome_escola.setText("CEEP Atualizado")
    win.tab_escola.sp_aulas_dia.setValue(6)
    app.processEvents()
    assert win.tab_escola.atualizar_escola_e_turnos(show_feedback=False) is True

    # Turno 1 (Vespertino): altera de 5 para 7 aulas/dia e troca direto para a Aba 2 (testa auto-commit!)
    win.tab_escola.list_turnos.setCurrentRow(1)
    app.processEvents()
    win.tab_escola.sp_aulas_dia.setValue(7)
    app.processEvents()
    win.tabs.setCurrentIndex(1)  # Trocar de aba deve salvar automaticamente!
    app.processEvents()

    # Recarrega do zero em nova instância do Database para garantir persistência real em SQLite!
    db_check = Database(db_file)
    turnos_map = {t.nome: t for t in db_check.list_turnos()}
    assert db_check.get_escola().nome == "CEEP Atualizado"
    assert turnos_map["Matutino"].aulas_por_dia == 6
    assert turnos_map["Matutino"].total_aulas_semana() == 30
    assert turnos_map["Vespertino"].aulas_por_dia == 7
    assert turnos_map["Vespertino"].total_aulas_semana() == 35

    # Volta para Aba 1 e confirma que o SpinBox mostra 6 no Matutino (não volta para 5!)
    win.tabs.setCurrentIndex(0)
    app.processEvents()
    win.tab_escola.list_turnos.setCurrentRow(0)
    app.processEvents()
    assert win.tab_escola.sp_aulas_dia.value() == 6
    win.close()


def test_17_exports_pdf_excel_csv_e_ui_completa(tmp_path: Path) -> None:
    app = _get_app()
    db = Database(tmp_path / "exp_ui.db")
    db.load_sample_ceep_data()

    res = GeradorHorario(tempo_limite_segundos=10.0).gerar(
        turnos=db.list_turnos(only_active=True),
        professores=db.list_professores(),
        turmas=db.list_turmas(),
        disciplinas=db.list_disciplinas(),
    )
    assert res.sucesso_completo is True
    db.replace_horario(res.slots)

    pdf_path = tmp_path / "horario.pdf"
    exportar_pdf_completo(
        output_path=pdf_path,
        escola=db.get_escola(),
        turnos=db.list_turnos(only_active=True),
        professores=db.list_professores(),
        turmas=db.list_turmas(),
        disciplinas=db.list_disciplinas(),
        slots=res.slots,
    )
    assert pdf_path.exists() and pdf_path.stat().st_size > 4000

    xlsx_path = tmp_path / "horario.xlsx"
    exportar_excel(
        output_path=xlsx_path,
        escola=db.get_escola(),
        turnos=db.list_turnos(only_active=True),
        professores=db.list_professores(),
        turmas=db.list_turmas(),
        disciplinas=db.list_disciplinas(),
        slots=res.slots,
    )
    assert xlsx_path.exists() and xlsx_path.stat().st_size > 4000

    csv_path = tmp_path / "horario.csv"
    exportar_csv(
        output_path=csv_path,
        turnos=db.list_turnos(only_active=True),
        professores=db.list_professores(),
        turmas=db.list_turmas(),
        disciplinas=db.list_disciplinas(),
        slots=res.slots,
    )
    assert csv_path.exists() and csv_path.read_text(encoding="utf-8-sig").count("\n") >= 120

    # Valida janela principal (4 abas) e diálogo de Importação com IA
    win = MainWindow(db)
    win.show()
    for tab_idx in range(4):
        win.tabs.setCurrentIndex(tab_idx)
        app.processEvents()
    assert win.tabs.count() == 5
    modo = win.tab_horario.cmb_modo_vis
    modo.setCurrentIndex(modo.findData("turma"))
    assert win.tab_horario.schedule_grid.table.rowCount() >= 5

    dlg = ImportAIDialog(db, parent=win)
    dlg.show()
    app.processEvents()
    assert dlg.tabs_preview.count() == 2
    dlg.close()
    win.close()
