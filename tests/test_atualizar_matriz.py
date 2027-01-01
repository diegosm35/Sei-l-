"""Atualizar a matriz acerta as turmas, mantendo professores e disciplinas feitas à mão."""

from ceep_horario import atualizar_matriz as am
from ceep_horario.database import Database
from ceep_horario.matrizes import Matriz
from ceep_horario.models import Professor, Turma, TurmaDisciplina


def test_atualizar_matriz(tmp_path):
    db = Database(tmp_path / "t.db")
    turno = db.list_turnos(True)[0]
    prof = db.save_professor(Professor(id=None, nome="Ana", turnos_trabalho=[turno.id]))
    turma = db.save_turma(Turma(id=None, nome="1A", turno_id=turno.id))
    for nome, aulas in [("Matemática", 3), ("Química", 2), ("Biologia", 2), ("Física", 2), ("Reforço", 1)]:
        db.save_disciplina(TurmaDisciplina(id=None, turma_id=turma, nome=nome, aulas_semanais=aulas, professor_id=prof))

    antiga = Matriz("Curso", "", ["1ª Série"], [("Matemática", [3]), ("Química", [2]), ("Biologia", [2]), ("Física", [2])])
    nova = Matriz("Curso", "", ["1ª Série"], [("Matemática", [4]), ("Química", [2]), ("Biologia", [2]), ("Robótica", [2])])
    db.salvar_matriz(antiga)

    achadas = am.turmas_da_matriz(db, antiga)
    assert [(t.id, s) for t, s in achadas] == [(turma, "1ª Série")]
    am.aplicar(db, antiga, nova, [(turma, "1ª Série")])

    discs = {d.nome: (d.aulas_semanais, d.professor_id) for d in db.list_disciplinas(turma_id=turma)}
    assert discs == {
        "Matemática": (4, prof),
        "Química": (2, prof),
        "Biologia": (2, prof),
        "Robótica": (2, None),
        "Reforço": (1, prof),
    }
    assert db.list_matrizes() == [nova]
