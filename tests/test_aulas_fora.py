"""Aulas marcadas como fora do horário continuam cadastradas, mas não entram na grade."""

from dataclasses import replace

from ceep_horario.database import Database
from ceep_horario.solver import edicao
from ceep_horario.solver.engine import GeradorHorario


def _gerar(db):
    return GeradorHorario(tempo_limite_segundos=8).gerar(
        db.list_turnos(True), db.list_professores(), db.list_turmas(), db.list_disciplinas()
    )


def test_aulas_fora_nao_entram_na_grade(tmp_path):
    db = Database(tmp_path / "t.db")
    db.load_sample_ceep_data()
    uma, toda = [d for d in db.list_disciplinas() if d.aulas_semanais >= 2][:2]
    carga = db.aulas_atribuidas_por_professor()
    db.save_disciplina(replace(uma, aulas_fora=1))
    db.save_disciplina(replace(toda, aulas_fora=toda.aulas_semanais))

    slots = _gerar(db).slots
    assert sum(s.disciplina_id == uma.id for s in slots) == uma.aulas_semanais - 1
    assert not any(s.disciplina_id == toda.id for s in slots)
    assert db.aulas_atribuidas_por_professor() == carga  # continua na carga do professor
    pendentes = {d.id for d, _ in edicao.pendentes(slots, edicao.contexto_do_banco(db))}
    assert not pendentes & {uma.id, toda.id}

    assert Database(tmp_path / "t.db").list_disciplinas()  # reabrir mantém a marcação
    assert {d.id: d.aulas_fora for d in db.list_disciplinas()}[uma.id] == 1


def test_marcar_depois_de_gerar_tira_da_grade(tmp_path):
    db = Database(tmp_path / "t.db")
    db.load_sample_ceep_data()
    db.replace_horario(_gerar(db).slots)
    disc = next(d for d in db.list_disciplinas() if d.aulas_semanais >= 2)
    db.save_disciplina(replace(disc, aulas_fora=1))
    assert sum(s.disciplina_id == disc.id for s in db.list_horario()) == disc.aulas_semanais - 1
