from openpyxl import load_workbook

from ceep_horario.database import Database
from ceep_horario.reports import (
    calcular_relatorio_carga_aulas,
    exportar_relatorio_carga_csv,
    exportar_relatorio_carga_excel,
)


def test_relatorio_lista_aulas_fora_sem_mudar_os_totais(tmp_path):
    db = Database(tmp_path / "t.db")
    db.load_sample_ceep_data()
    antes = calcular_relatorio_carga_aulas(db)
    assert antes.itens_fora == []

    parte, toda = db.list_disciplinas()[:2]
    parte.aulas_fora = 1
    toda.aulas_fora = toda.aulas_semanais
    toda.professor_id = None
    db.save_disciplina(parte)
    db.save_disciplina(toda)

    rel = calcular_relatorio_carga_aulas(db)
    assert [i.aulas_fora for i in rel.itens_fora] == [1, toda.aulas_semanais]
    assert rel.itens_fora[-1].professor_ranking is None
    assert rel.total_aulas_escola == antes.total_aulas_escola

    exportar_relatorio_carga_excel(tmp_path / "r.xlsx", "Escola", rel)
    assert load_workbook(tmp_path / "r.xlsx")["Fora da Programação"].max_row == 3
    exportar_relatorio_carga_csv(tmp_path / "r.csv", rel)
    assert "AULAS FORA DA PROGRAMAÇÃO" in (tmp_path / "r.csv").read_text(encoding="utf-8-sig")
