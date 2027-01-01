from pathlib import Path

from openpyxl import load_workbook

from ceep_horario.database import Database
from ceep_horario.export.excel_exporter import exportar_excel
from ceep_horario.models import Professor, Turma, TurmaDisciplina
from ceep_horario.solver.engine import GeradorHorario


def test_excedente_vai_para_o_contraturno_a_partir_do_primeiro_horario(tmp_path: Path) -> None:
    db = Database(tmp_path / "d.db")
    turnos = {t.nome: t for t in db.list_turnos(only_active=True)}
    mat, vesp = turnos["Matutino"], turnos["Vespertino"]
    ids = [mat.id, vesp.id]
    profs = []
    for i in range(3):
        p = Professor(
            id=None, nome=f"P{i}", turnos_trabalho=ids,
            disponibilidade={t: {d: [1, 2, 3, 4, 5] for d in range(5)} for t in ids},
        )
        profs.append(db.save_professor(p))
    turma = db.save_turma(Turma(id=None, nome="1 Integral", turno_id=mat.id, contraturno_id=vesp.id))
    cap = mat.total_aulas_semana()
    cargas = [12, 12, cap - 24 + 4]
    for i, carga in enumerate(cargas):
        db.save_disciplina(TurmaDisciplina(id=None, turma_id=turma, nome=f"D{i}", aulas_semanais=carga, professor_id=profs[i]))

    args = (db.list_turnos(only_active=True), db.list_professores(), db.list_turmas(), db.list_disciplinas())
    res = GeradorHorario(tempo_limite_segundos=10.0).gerar(*args)

    assert res.sucesso_completo, res.mensagem
    principal = [s for s in res.slots if s.turno_id == mat.id]
    extra = [s for s in res.slots if s.turno_id == vesp.id]
    assert len(principal) == cap and len(extra) == 4
    assert max(s.aula for s in extra) <= 2

    # Gerar só o turno principal também traz o contraturno.
    so_mat = GeradorHorario(tempo_limite_segundos=10.0).gerar(*args, turno_filtro_id=mat.id)
    assert len(so_mat.slots) == cap + 4

    db.replace_horario(res.slots)
    db.export_backup_json(tmp_path / "b.json")
    db.import_backup_json(tmp_path / "b.json")
    assert db.list_turmas()[0].contraturno_id == vesp.id and len(db.list_horario()) == cap + 4

    exportar_excel(tmp_path / "h.xlsx", db.get_escola(), args[0], args[1], db.list_turmas(), db.list_disciplinas(), db.list_horario())
    assert any("contraturno" in n for n in load_workbook(tmp_path / "h.xlsx").sheetnames)

    sem = db.list_turmas()[0]
    sem.contraturno_id = None
    db.save_turma(sem)
    assert len(db.list_horario()) == cap


def test_gerar_um_turno_so_respeita_o_que_foi_mantido() -> None:
    horas = [{"aula": 1, "inicio": "07:00", "fim": "07:50"}, {"aula": 2, "inicio": "07:50", "fim": "08:40"}]
    from ceep_horario.models import Professor, Turma, TurmaDisciplina, Turno
    from ceep_horario.solver.engine import GeradorHorario
    from ceep_horario.models import HorarioSlot

    manha = Turno(id=1, nome="Matutino", dias_semana=[0], aulas_por_dia=2, horarios=horas)
    # "Integral" ocupa o mesmo relógio da manhã.
    integral = Turno(id=2, nome="Integral", dias_semana=[0], aulas_por_dia=2, horarios=horas)
    prof = Professor(id=1, nome="Ana", turnos_trabalho=[1, 2], dias_trabalho=[0])
    turmas = [Turma(id=1, nome="A", turno_id=1), Turma(id=2, nome="B", turno_id=2)]
    discs = [TurmaDisciplina(id=i, turma_id=i, nome="Arte", aulas_semanais=1, professor_id=1) for i in (1, 2)]
    mantida = HorarioSlot(1, 1, 1, 1, 0, 1)

    r = GeradorHorario(3).gerar([manha, integral], [prof], turmas, discs, turno_filtro_id=2, ocupados=[mantida])

    assert [(s.turno_id, s.aula) for s in r.slots] == [(2, 2)]
