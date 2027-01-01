from ceep_horario.database import Database
from ceep_horario.solver import edicao



def test_encaixar_substituindo_tira_o_ocupante(tmp_path):
    db = Database(tmp_path / "t.db")
    db.load_sample_ceep_data()
    ctx = edicao.contexto_do_banco(db)
    turma_id = next(iter(ctx.turmas))
    disc_a, disc_b = [d for d in ctx.disciplinas.values() if d.turma_id == turma_id][:2]
    turno_id = ctx.turmas[turma_id].turno_id
    destino = (turno_id, ctx.turnos[turno_id].dias_semana[0], 1)
    slots, _ = edicao.encaixar([], disc_a, destino, ctx)

    iguais, erros = edicao.encaixar(slots, disc_b, destino, ctx)
    assert erros and iguais == slots

    novos, _ = edicao.encaixar(slots, disc_b, destino, ctx, substituir=True)
    assert [s.disciplina_id for s in novos] == [disc_b.id]
    assert any(d.id == disc_a.id for d, _ in edicao.pendentes(novos, ctx))
