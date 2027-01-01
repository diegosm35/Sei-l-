from pathlib import Path

from ceep_horario.database import Database
from ceep_horario.models import HorarioSlot, Professor, Turma, TurmaDisciplina
from ceep_horario.solver import edicao


def _cenario(tmp_path: Path):
    db = Database(tmp_path / "d.db")
    turno = next(t for t in db.list_turnos() if t.nome == "Matutino")
    profs = []
    for nome in ("Ana", "Bia"):
        p = Professor(
            id=None, nome=nome, turnos_trabalho=[turno.id],
            disponibilidade={turno.id: {d: [1, 2, 3, 4, 5] for d in turno.dias_semana}},
        )
        profs.append(db.save_professor(p))
    a = db.save_turma(Turma(id=None, nome="1 A", turno_id=turno.id))
    b = db.save_turma(Turma(id=None, nome="1 B", turno_id=turno.id))
    bio = db.save_disciplina(TurmaDisciplina(id=None, turma_id=a, nome="Biologia", aulas_semanais=2, professor_id=profs[0]))
    qui = db.save_disciplina(TurmaDisciplina(id=None, turma_id=b, nome="Quimica", aulas_semanais=1, professor_id=profs[1]))
    ctx = edicao.Contexto(
        turnos={t.id: t for t in db.list_turnos(only_active=True)},
        professores={p.id: p for p in db.list_professores()},
        turmas={t.id: t for t in db.list_turmas()},
        disciplinas={d.id: d for d in db.list_disciplinas()},
    )
    slots = [HorarioSlot(turno.id, a, bio, profs[0], 0, 1), HorarioSlot(turno.id, b, qui, profs[1], 0, 2)]
    return ctx, slots, turno.id, profs, bio, qui


def test_mover_encaixar_e_pendentes(tmp_path: Path) -> None:
    ctx, slots, turno, _, bio, _ = _cenario(tmp_path)
    novos, erros = edicao.mover(slots, slots[0], (turno, 1, 3), ctx)
    assert not erros and (novos[0].dia, novos[0].aula) == (1, 3)
    assert [(d.id, n) for d, n in edicao.pendentes(slots, ctx)] == [(bio, 1)]
    novos, erros = edicao.encaixar(slots, ctx.disciplinas[bio], (turno, 0, 2), ctx)
    assert not erros and not edicao.pendentes(novos, ctx)


def test_trocar_professor_bloqueia_choque(tmp_path: Path) -> None:
    ctx, slots, turno, profs, bio, qui = _cenario(tmp_path)
    _, erros = edicao.trocar_professor(slots, bio, profs[1], ctx)
    assert not erros
    mesma_hora, _ = edicao.mover(slots, slots[0], (turno, 0, 2), ctx)
    _, erros = edicao.trocar_professor(mesma_hora, bio, profs[1], ctx)
    assert any("CHOQUE DE PROFESSOR" in e for e in erros)


def test_pdf_da_visao_geral_tem_uma_pagina_por_dia(tmp_path: Path) -> None:
    from PySide6.QtWidgets import QApplication
    import pymupdf

    from ceep_horario.export.visao_geral import exportar_pdf_visao_geral
    from ceep_horario.models import Escola

    QApplication.instance() or QApplication([])
    ctx, slots, *_ = _cenario(tmp_path)
    saida = tmp_path / "geral.pdf"
    exportar_pdf_visao_geral(
        saida, Escola(), list(ctx.turnos.values()), list(ctx.professores.values()),
        list(ctx.turmas.values()), list(ctx.disciplinas.values()), slots,
    )
    with pymupdf.open(saida) as pdf:
        assert pdf.page_count == 5


def test_trocar_professor_na_disciplina_atualiza_o_horario_e_acusa_choque(tmp_path: Path) -> None:
    ctx, slots, turno, profs, bio, qui = _cenario(tmp_path)
    db = Database(tmp_path / "d.db")
    mesma_hora, _ = edicao.mover(slots, slots[0], (turno, 0, 2), ctx)
    db.replace_horario(mesma_hora)

    disc = next(d for d in db.list_disciplinas() if d.id == bio)
    disc.professor_id = profs[1]
    db.save_disciplina(disc)

    atual = db.list_horario()
    assert {s.professor_id for s in atual if s.disciplina_id == bio} == {profs[1]}
    assert len(edicao.conflitos(atual, edicao.contexto_do_banco(db))) == 2

    disc.professor_id = None
    db.save_disciplina(disc)
    assert {s.professor_id for s in db.list_horario() if s.disciplina_id == bio} == {None}  # continua na grade


def test_banco_antigo_perde_a_trava_e_corrige_o_professor(tmp_path: Path) -> None:
    ctx, slots, _, profs, bio, _ = _cenario(tmp_path)
    db = Database(tmp_path / "d.db")
    db.replace_horario(slots)
    with db._connect() as conn:
        sql = conn.execute("SELECT sql FROM sqlite_master WHERE name = 'horario_gerado'").fetchone()[0]
        conn.execute("DROP TABLE horario_gerado")
        conn.execute(sql.rstrip().rstrip(")") + ", UNIQUE(turno_id, professor_id, dia, aula))")
    db.replace_horario(slots)
    with db._connect() as conn:
        conn.execute("UPDATE turma_disciplinas SET professor_id = ? WHERE id = ?", (profs[1], bio))

    novo = Database(tmp_path / "d.db")

    assert len(novo.list_horario()) == 2
    assert {s.professor_id for s in novo.list_horario() if s.disciplina_id == bio} == {profs[1]}
    with novo._connect() as conn:
        sql = conn.execute("SELECT sql FROM sqlite_master WHERE name = 'horario_gerado'").fetchone()[0]
    assert "professor_id, dia, aula" not in sql
