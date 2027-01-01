"""Testes rigorosos do motor CP-SAT: zero choques, Ranking 1-150, geminação e estresse."""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path

from ceep_horario.constants import gerar_horarios_turno
from ceep_horario.database import Database
from ceep_horario.models import HorarioSlot, Professor, Turma, TurmaDisciplina, Turno
from ceep_horario.solver.engine import GeradorHorario
from ceep_horario.solver.validator import validar_horario, validar_troca_manual


def test_04_cenario_demo_ceep_zero_choques_ranking_e_geminacao(tmp_path: Path) -> None:
    db = Database(tmp_path / "demo.db")
    db.load_sample_ceep_data()

    res = GeradorHorario(tempo_limite_segundos=12.0).gerar(
        turnos=db.list_turnos(only_active=True),
        professores=db.list_professores(),
        turmas=db.list_turmas(),
        disciplinas=db.list_disciplinas(),
    )

    assert res.sucesso_completo is True
    assert res.qualidade.total_choques == 0
    assert res.qualidade.total_aulas_alocadas == res.qualidade.total_aulas_esperadas == 120
    assert res.qualidade.percentual_geminacao >= 95.0
    assert res.qualidade.percentual_preferencias_atendidas >= 85.0
    assert res.qualidade.dias_com_excesso_disciplina == 0


def test_05_ranking_1_vence_ranking_120_na_disputa_por_horario_preferencial() -> None:
    """Prof #1 e Prof #120 disputam a mesma Segunda-feira na mesma turma: #1 fica na Segunda e #120 vai para Terça."""
    turno = Turno(id=1, nome="Matutino", ativo=True, dias_semana=[0, 1], aulas_por_dia=2)
    disp_ambos = {1: {0: [1, 2], 1: [1, 2]}}
    pref_segunda = {1: {0: [1, 2]}}

    p_top = Professor(
        id=1, nome="Prof. Prioritário", ranking=1, carga_horaria=4,
        turnos_trabalho=[1], disponibilidade=disp_ambos, preferencias=pref_segunda,
    )
    p_low = Professor(
        id=2, nome="Prof. Menor Prioridade", ranking=120, carga_horaria=4,
        turnos_trabalho=[1], disponibilidade=disp_ambos, preferencias=pref_segunda,
    )
    turma = Turma(id=1, nome="1º Ano A", turno_id=1)
    discs = [
        TurmaDisciplina(id=1, turma_id=1, nome="Português", aulas_semanais=2, professor_id=1),
        TurmaDisciplina(id=2, turma_id=1, nome="História", aulas_semanais=2, professor_id=2),
    ]

    res = GeradorHorario(tempo_limite_segundos=6.0).gerar([turno], [p_top, p_low], [turma], discs)
    assert res.sucesso_completo is True
    assert res.qualidade.total_choques == 0

    dias_top = {s.dia for s in res.slots if s.professor_id == 1}
    dias_low = {s.dia for s in res.slots if s.professor_id == 2}
    assert dias_top == {0}, f"Prof #1 deveria ficar na Segunda (0), mas ficou em {dias_top}"
    assert dias_low == {1}, f"Prof #120 deveria ceder e ir para Terça (1), mas ficou em {dias_low}"


def test_06_ranking_cadeia_1_vs_50_vs_150_zero_choques() -> None:
    """Três professores (#1, #50, #150) disputam Segunda e Terça: #1 ganha Segunda, #50 ganha Terça e #150 vai para Quarta."""
    turno = Turno(id=1, nome="Vespertino", ativo=True, dias_semana=[0, 1, 2], aulas_por_dia=2)
    disp_all = {1: {0: [1, 2], 1: [1, 2], 2: [1, 2]}}

    p1 = Professor(id=1, nome="P1", ranking=1, carga_horaria=4, turnos_trabalho=[1], disponibilidade=disp_all, preferencias={1: {0: [1, 2]}})
    p50 = Professor(id=2, nome="P50", ranking=50, carga_horaria=4, turnos_trabalho=[1], disponibilidade=disp_all, preferencias={1: {0: [1, 2], 1: [1, 2]}})
    p150 = Professor(id=3, nome="P150", ranking=150, carga_horaria=4, turnos_trabalho=[1], disponibilidade=disp_all, preferencias={1: {0: [1, 2], 1: [1, 2]}})

    turma = Turma(id=1, nome="2º B", turno_id=1)
    discs = [
        TurmaDisciplina(id=1, turma_id=1, nome="D1", aulas_semanais=2, professor_id=1),
        TurmaDisciplina(id=2, turma_id=1, nome="D2", aulas_semanais=2, professor_id=2),
        TurmaDisciplina(id=3, turma_id=1, nome="D3", aulas_semanais=2, professor_id=3),
    ]
    res = GeradorHorario(tempo_limite_segundos=6.0).gerar([turno], [p1, p50, p150], [turma], discs)
    assert res.sucesso_completo is True
    assert res.qualidade.total_choques == 0
    assert {s.dia for s in res.slots if s.professor_id == 1} == {0}
    assert {s.dia for s in res.slots if s.professor_id == 2} == {1}
    assert {s.dia for s in res.slots if s.professor_id == 3} == {2}


def test_07_prioridade_geminacao_e_sobreposicao_entre_turnos() -> None:
    """Verifica splits exatos (5->2+2+1, 4->2+2, 3->2+1, 2->2) e bloqueio de choque entre turnos sobrepostos."""
    t_mat = Turno(
        id=1, nome="Matutino", ativo=True, dias_semana=[0, 1, 2, 3, 4], aulas_por_dia=5,
        horarios=gerar_horarios_turno(5, "07:30", 50, 3, 20), intervalo_apos_aula=3, duracao_intervalo=20,
    )
    t_int = Turno(
        id=2, nome="Integral", ativo=True, dias_semana=[0, 1, 2, 3, 4], aulas_por_dia=5,
        horarios=gerar_horarios_turno(5, "07:30", 50, 3, 20), intervalo_apos_aula=3, duracao_intervalo=20,
    )
    disp_m = {1: {d: [1, 2, 3, 4, 5] for d in range(5)}}
    disp_both = {1: {d: [1, 2, 3, 4, 5] for d in range(5)}, 2: {d: [1, 2, 3, 4, 5] for d in range(5)}}

    profs = [
        Professor(id=1, nome="Prof 1", ranking=1, carga_horaria=20, turnos_trabalho=[1, 2], disponibilidade=disp_both),
        Professor(id=2, nome="Prof 2", ranking=2, carga_horaria=20, turnos_trabalho=[1], disponibilidade=disp_m),
        Professor(id=3, nome="Prof 3", ranking=3, carga_horaria=20, turnos_trabalho=[1], disponibilidade=disp_m),
        Professor(id=4, nome="Prof 4", ranking=4, carga_horaria=20, turnos_trabalho=[1], disponibilidade=disp_m),
    ]
    turmas = [Turma(id=1, nome="1º Mat", turno_id=1), Turma(id=2, nome="1º Int", turno_id=2)]
    discs = [
        TurmaDisciplina(id=1, turma_id=1, nome="Mat (5)", aulas_semanais=5, professor_id=1, priorizar_geminacao=True),
        TurmaDisciplina(id=2, turma_id=1, nome="Port (4)", aulas_semanais=4, professor_id=2, priorizar_geminacao=True),
        TurmaDisciplina(id=3, turma_id=1, nome="Fis (3)", aulas_semanais=3, professor_id=3, priorizar_geminacao=True),
        TurmaDisciplina(id=4, turma_id=1, nome="Quim (2)", aulas_semanais=2, professor_id=4, priorizar_geminacao=True),
        TurmaDisciplina(id=5, turma_id=2, nome="Mat Int (4)", aulas_semanais=4, professor_id=1, priorizar_geminacao=True),
    ]

    res = GeradorHorario(tempo_limite_segundos=8.0).gerar([t_mat, t_int], profs, turmas, discs)
    assert res.sucesso_completo is True
    assert res.qualidade.total_choques == 0
    assert res.qualidade.percentual_geminacao == 100.0

    # Prof 1 jamais pode ter duas aulas no mesmo (dia, aula) entre Matutino e Integral sobrepostos!
    p1_slots = [(s.dia, s.aula) for s in res.slots if s.professor_id == 1]
    assert len(p1_slots) == len(set(p1_slots))

    por_disc_dia: dict[int, dict[int, list[int]]] = defaultdict(lambda: defaultdict(list))
    for s in res.slots:
        por_disc_dia[s.disciplina_id][s.dia].append(s.aula)
    assert sorted(len(v) for v in por_disc_dia[1].values()) == [1, 2, 2]
    assert sorted(len(v) for v in por_disc_dia[2].values()) == [2, 2]
    assert sorted(len(v) for v in por_disc_dia[3].values()) == [1, 2]
    assert sorted(len(v) for v in por_disc_dia[4].values()) == [2]


def test_08_estresse_12_turmas_300_aulas_com_ranking_zero_choques() -> None:
    """Teste de estresse pesado com 12 turmas (300 aulas semanais), 2 turnos e professores ranqueados 1..20."""
    t_m = Turno(id=1, nome="Matutino", ativo=True, dias_semana=[0, 1, 2, 3, 4], aulas_por_dia=5, horarios=gerar_horarios_turno(5, "07:30", 50, 3, 20))
    t_v = Turno(id=2, nome="Vespertino", ativo=True, dias_semana=[0, 1, 2, 3, 4], aulas_por_dia=5, horarios=gerar_horarios_turno(5, "13:00", 50, 3, 20))

    disp_both = {
        1: {d: [1, 2, 3, 4, 5] for d in range(5)},
        2: {d: [1, 2, 3, 4, 5] for d in range(5)},
    }
    profs = [
        Professor(
            id=i,
            nome=f"Docente {i:02d}",
            ranking=i * 7,  # Espalhado entre 7 e 140
            carga_horaria=25,
            turnos_trabalho=[1, 2],
            disponibilidade=disp_both,
            preferencias={1: {0: [1, 2, 3], 1: [1, 2, 3]}} if i <= 5 else {},
        )
        for i in range(1, 21)
    ]

    turmas: list[Turma] = []
    discs: list[TurmaDisciplina] = []
    did = 1
    for idx in range(12):
        tid = idx + 1
        turno_id = 1 if idx < 6 else 2
        turmas.append(Turma(id=tid, nome=f"Turma {tid:02d}", turno_id=turno_id))
        cargas = [4, 4, 4, 3, 3, 3, 2, 2]
        for k, aulas in enumerate(cargas):
            prof_id = ((idx * 3 + k * 2) % 20) + 1
            discs.append(
                TurmaDisciplina(
                    id=did,
                    turma_id=tid,
                    nome=f"Disc {k + 1}",
                    aulas_semanais=aulas,
                    professor_id=prof_id,
                    priorizar_geminacao=True,
                )
            )
            did += 1

    res = GeradorHorario(tempo_limite_segundos=15.0).gerar([t_m, t_v], profs, turmas, discs)
    assert res.sucesso_completo is True
    assert res.qualidade.total_choques == 0
    assert res.qualidade.total_aulas_alocadas == 300
    assert res.qualidade.percentual_geminacao >= 90.0


def test_09_troca_manual_bloqueia_choque_e_permite_troca_valida() -> None:
    turno = Turno(id=1, nome="Matutino", ativo=True, dias_semana=[0, 1], aulas_por_dia=2)
    disp = {1: {0: [1, 2], 1: [1, 2]}}
    p1 = Professor(id=1, nome="Prof A", ranking=1, carga_horaria=4, turnos_trabalho=[1], disponibilidade=disp)
    p2 = Professor(id=2, nome="Prof B", ranking=50, carga_horaria=4, turnos_trabalho=[1], disponibilidade=disp)
    tm1 = Turma(id=1, nome="1º A", turno_id=1)
    tm2 = Turma(id=2, nome="1º B", turno_id=1)
    d1 = TurmaDisciplina(id=1, turma_id=1, nome="Mat", aulas_semanais=1, professor_id=1)
    d2 = TurmaDisciplina(id=2, turma_id=1, nome="Port", aulas_semanais=1, professor_id=2)
    d3 = TurmaDisciplina(id=3, turma_id=2, nome="Mat", aulas_semanais=1, professor_id=1)

    slots = [
        HorarioSlot(1, 1, 1, 1, dia=0, aula=1),
        HorarioSlot(1, 1, 2, 2, dia=0, aula=2),
        HorarioSlot(1, 2, 3, 1, dia=0, aula=2),
    ]

    ok, msg, _ = validar_troca_manual(
        slots, turno, 1, (0, 1), (0, 2),
        {1: turno}, {1: p1, 2: p2}, {1: tm1, 2: tm2}, {1: d1, 2: d2, 3: d3},
    )
    assert ok is False
    assert "CHOQUE" in msg.upper()

    ok2, _, novos = validar_troca_manual(
        slots, turno, 1, (0, 1), (1, 1),
        {1: turno}, {1: p1, 2: p2}, {1: tm1, 2: tm2}, {1: d1, 2: d2, 3: d3},
    )
    assert ok2 is True
    erros, _ = validar_horario(novos, [turno], [p1, p2], [tm1, tm2], [d1, d2, d3])
    assert erros == []


def test_aulas_do_professor_ficam_em_poucos_dias_seguidos(tmp_path: Path) -> None:
    db = Database(tmp_path / "d.db")
    turno = next(t for t in db.list_turnos() if t.nome == "Matutino")
    prof = Professor(
        id=None, nome="Ana", turnos_trabalho=[turno.id],
        disponibilidade={turno.id: {d: [1, 2, 3, 4, 5] for d in turno.dias_semana}},
    )
    prof.id = db.save_professor(prof)
    for nome in ("1º A", "1º B"):
        turma = db.save_turma(Turma(id=None, nome=nome, turno_id=turno.id))
        db.save_disciplina(TurmaDisciplina(id=None, turma_id=turma, nome="Biologia", aulas_semanais=4, professor_id=prof.id))

    res = GeradorHorario(tempo_limite_segundos=12.0).gerar(
        turnos=db.list_turnos(only_active=True), professores=db.list_professores(),
        turmas=db.list_turmas(), disciplinas=db.list_disciplinas(),
    )

    # 8 aulas, no máximo 2 por turma em cada dia: cabem em 2 dias seguidos.
    dias = sorted({s.dia for s in res.slots})
    assert len(res.slots) == 8
    assert len(dias) == 2 and dias[1] - dias[0] == 1
