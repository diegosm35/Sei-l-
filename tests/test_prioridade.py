from ceep_horario.database import Database
from ceep_horario.solver import prioridade
from ceep_horario.solver.engine import GeradorHorario


def test_professor_prioritario_fica_com_aulas_geminadas(tmp_path, monkeypatch):
    db = Database(tmp_path / "t.db")
    db.load_sample_ceep_data()
    prof = db.list_professores()[0]
    monkeypatch.setattr(prioridade, "PROFESSORES_PRIORITARIOS", (prof.nome.upper(),))

    r = GeradorHorario(5).gerar(
        db.list_turnos(only_active=True), db.list_professores(), db.list_turmas(), db.list_disciplinas()
    )

    assert r.sucesso_completo
    dele = [s for s in r.slots if s.professor_id == prof.id]
    for disc_id in {s.disciplina_id for s in dele}:
        aulas = [s for s in dele if s.disciplina_id == disc_id]
        if len(aulas) >= 2:
            pares = sum(a.dia == b.dia and b.aula == a.aula + 1 for a in aulas for b in aulas)
            assert pares >= len(aulas) // 2
