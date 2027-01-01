"""Disciplina sem professor também entra no horário, marcada como tal."""

from dataclasses import replace

from ceep_horario.database import Database
from ceep_horario.solver.engine import GeradorHorario


def test_disciplina_sem_professor_entra_no_horario(tmp_path):
    db = Database(tmp_path / "t.db")
    db.load_sample_ceep_data()
    disc = db.list_disciplinas()[0]
    db.save_disciplina(replace(disc, professor_id=None))

    res = GeradorHorario(tempo_limite_segundos=8).gerar(
        db.list_turnos(True), db.list_professores(), db.list_turmas(), db.list_disciplinas()
    )
    dela = [s for s in res.slots if s.disciplina_id == disc.id]
    assert len(dela) == disc.aulas_semanais
    assert all(s.professor_id is None for s in dela)
    assert any("sem professor" in s.titulo for s in res.sugestoes)

    db.replace_horario(res.slots)
    db = Database(tmp_path / "t.db")  # reabrir não pode apagar as aulas
    assert len([s for s in db.list_horario() if s.professor_id is None]) == disc.aulas_semanais


def test_excluir_professor_mantem_as_aulas(tmp_path):
    db = Database(tmp_path / "t.db")
    db.load_sample_ceep_data()
    res = GeradorHorario(tempo_limite_segundos=8).gerar(
        db.list_turnos(True), db.list_professores(), db.list_turmas(), db.list_disciplinas()
    )
    db.replace_horario(res.slots)
    prof_id = res.slots[0].professor_id
    db.delete_professor(prof_id)
    depois = db.list_horario()
    assert len(depois) == len(res.slots)
    assert not any(s.professor_id == prof_id for s in depois)


def test_disciplina_toda_fora_e_sem_professor_nao_quebra_a_geracao(tmp_path):
    db = Database(tmp_path / "t.db")
    db.load_sample_ceep_data()
    disc = db.list_disciplinas()[0]
    db.save_disciplina(replace(disc, professor_id=None, aulas_fora=disc.aulas_semanais))

    res = GeradorHorario(tempo_limite_segundos=8).gerar(
        db.list_turnos(True), db.list_professores(), db.list_turmas(), db.list_disciplinas()
    )
    assert res.slots
    assert not any(s.disciplina_id == disc.id for s in res.slots)
