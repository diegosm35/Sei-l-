"""Testes de diagnóstico inteligente de choques e preservação de professores melhor ranqueados."""

from __future__ import annotations

from ceep_horario.models import Professor, Turma, TurmaDisciplina, Turno
from ceep_horario.solver.engine import GeradorHorario
from ceep_horario.solver.validator import validar_horario


def test_10_diagnostico_ranking_preserva_prof_2_e_altera_prof_145_em_choque() -> None:
    """Quando Prof #2 e Prof #145 disputam rigidamente a mesma Segunda-feira, #2 ocupa o horário e #145 é alterado."""
    turno = Turno(id=1, nome="Matutino", ativo=True, dias_semana=[0, 1], aulas_por_dia=2)
    disp_so_segunda = {1: {0: [1, 2]}}

    p_alta = Professor(
        id=1, nome="Prof. Senior", ranking=2, carga_horaria=4,
        turnos_trabalho=[1], dias_trabalho=[0], disponibilidade=disp_so_segunda,
    )
    p_baixa = Professor(
        id=2, nome="Prof. Junior", ranking=145, carga_horaria=4,
        turnos_trabalho=[1], dias_trabalho=[0], disponibilidade=disp_so_segunda,
    )
    turma = Turma(id=1, nome="1º Ano A", turno_id=1)
    discs = [
        TurmaDisciplina(id=1, turma_id=1, nome="Matemática", aulas_semanais=2, professor_id=1),
        TurmaDisciplina(id=2, turma_id=1, nome="Arte", aulas_semanais=2, professor_id=2),
    ]

    res = GeradorHorario(tempo_limite_segundos=6.0).gerar([turno], [p_alta, p_baixa], [turma], discs)
    assert res.sucesso_completo is False
    assert res.qualidade.total_choques == 0

    # No horário parcial sem choques, Prof #2 (Senior) DEVE ocupar a Segunda-feira (2 aulas) e #145 fica pendente!
    aloc_senior = [s for s in res.slots if s.professor_id == 1]
    aloc_junior = [s for s in res.slots if s.professor_id == 2]
    assert len(aloc_senior) == 2
    assert len(aloc_junior) == 0

    # E a sugestão de relaxamento DEVE sugerir ajustar o horário do Prof #145 (Junior), preservando #2 (Senior)!
    sug_relax = [s for s in res.sugestoes if s.categoria == "ranking"]
    assert len(sug_relax) >= 1
    assert "Junior" in sug_relax[0].titulo
    assert "#145" in sug_relax[0].titulo
    assert "Terça-feira" in sug_relax[0].acao_recomendada


def test_11_diagnostico_combinatorio_concorrencia_pura_zero_choques_parcial() -> None:
    """Concorrência combinatória pura entre 3 professores: parcial sem choques e sugestão priorizando ranking."""
    turno = Turno(id=1, nome="Noturno", ativo=True, dias_semana=[0, 1], aulas_por_dia=2)
    disp_seg = {1: {0: [1, 2]}}
    disp_all = {1: {0: [1, 2], 1: [1, 2]}}

    profs = [
        Professor(id=1, nome="Prof X", ranking=5, carga_horaria=4, turnos_trabalho=[1], disponibilidade=disp_seg),
        Professor(id=2, nome="Prof Y", ranking=15, carga_horaria=4, turnos_trabalho=[1], disponibilidade=disp_seg),
        Professor(id=3, nome="Prof Z", ranking=130, carga_horaria=4, turnos_trabalho=[1], disponibilidade=disp_seg),
        Professor(id=4, nome="Prof Livre", ranking=40, carga_horaria=10, turnos_trabalho=[1], disponibilidade=disp_all),
    ]
    tm_a = Turma(id=1, nome="Turma A", turno_id=1)
    tm_b = Turma(id=2, nome="Turma B", turno_id=1)
    discs = [
        TurmaDisciplina(id=1, turma_id=1, nome="Disc X", aulas_semanais=1, professor_id=1),
        TurmaDisciplina(id=2, turma_id=1, nome="Disc Y", aulas_semanais=1, professor_id=2),
        TurmaDisciplina(id=3, turma_id=1, nome="Disc Z", aulas_semanais=1, professor_id=3),
        TurmaDisciplina(id=4, turma_id=1, nome="Disc W", aulas_semanais=1, professor_id=4),
        TurmaDisciplina(id=5, turma_id=2, nome="Disc X", aulas_semanais=1, professor_id=1),
        TurmaDisciplina(id=6, turma_id=2, nome="Disc Y", aulas_semanais=1, professor_id=2),
        TurmaDisciplina(id=7, turma_id=2, nome="Disc Z", aulas_semanais=1, professor_id=3),
        TurmaDisciplina(id=8, turma_id=2, nome="Disc W", aulas_semanais=1, professor_id=4),
    ]

    res = GeradorHorario(tempo_limite_segundos=6.0).gerar([turno], profs, [tm_a, tm_b], discs)
    assert res.sucesso_completo is False
    assert res.qualidade.total_choques == 0
    assert res.qualidade.total_aulas_alocadas == 6
    erros, _ = validar_horario(res.slots, [turno], profs, [tm_a, tm_b], discs)
    assert erros == []

    # Prof Z (#130, menor prioridade) deve ser o primeiro sugerido para ceder e abrir Terça-feira!
    sug_ranking = [s for s in res.sugestoes if s.categoria == "ranking"]
    assert len(sug_ranking) >= 1
    assert "Prof Z" in sug_ranking[0].titulo
    assert "Terça-feira" in sug_ranking[0].acao_recomendada
