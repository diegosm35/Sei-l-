"""Validador independente de zero choques, limites rígidos de dias/turnos, horários específicos e qualidade."""

from __future__ import annotations

from collections import defaultdict

from ceep_horario.constants import DIA_NOME, parse_horario_minutos
from ceep_horario.models import (
    HorarioSlot,
    Professor,
    RelatorioQualidade,
    Turma,
    TurmaDisciplina,
    Turno,
)


def horarios_se_sobrepoem(t1: Turno, a1: int, t2: Turno, a2: int) -> bool:
    """Verifica se duas aulas em turnos distintos possuem sobreposição real de relógio."""
    if t1.id == t2.id:
        return a1 == a2
    i1_s, f1_s = t1.horario_texto(a1)
    i2_s, f2_s = t2.horario_texto(a2)
    i1, f1 = parse_horario_minutos(i1_s), parse_horario_minutos(f1_s)
    i2, f2 = parse_horario_minutos(i2_s), parse_horario_minutos(f2_s)
    if None in (i1, f1, i2, f2):
        return False
    return i1 < f2 and i2 < f1


def pares_conflito_entre_turnos(turnos: list[Turno]) -> list[tuple[int, int, int, int]]:
    """Retorna lista de (turno1_id, aula1, turno2_id, aula2) com sobreposição de horário."""
    conflitos: list[tuple[int, int, int, int]] = []
    for idx_a in range(len(turnos)):
        t1 = turnos[idx_a]
        if t1.id is None:
            continue
        max_a1 = t1.max_aulas_dia()
        for idx_b in range(idx_a + 1, len(turnos)):
            t2 = turnos[idx_b]
            if t2.id is None:
                continue
            max_a2 = t2.max_aulas_dia()
            for a1 in range(1, max_a1 + 1):
                for a2 in range(1, max_a2 + 1):
                    if horarios_se_sobrepoem(t1, a1, t2, a2):
                        conflitos.append((t1.id, a1, t2.id, a2))
    return conflitos


def validar_horario(
    slots: list[HorarioSlot],
    turnos: list[Turno],
    professores: list[Professor],
    turmas: list[Turma],
    disciplinas: list[TurmaDisciplina],
) -> tuple[list[str], RelatorioQualidade]:
    """Valida rigidamente zero choques, disponibilidades, limites de dias/turnos e horários obrigatórios."""
    turnos_map = {t.id: t for t in turnos if t.id is not None}
    profs_map = {p.id: p for p in professores if p.id is not None}
    turmas_map = {tm.id: tm for tm in turmas if tm.id is not None}
    discs_map = {d.id: d for d in disciplinas if d.id is not None}

    erros: list[str] = []
    ocupacao_turma: dict[tuple[int, int, int, int], HorarioSlot] = {}
    ocupacao_prof: dict[tuple[int, int, int, int], HorarioSlot] = {}
    slots_prof_por_dia: dict[tuple[int, int], list[HorarioSlot]] = defaultdict(list)
    turnos_prof_por_dia: dict[int, dict[int, set[int]]] = defaultdict(lambda: defaultdict(set))
    aulas_por_disc: dict[int, list[HorarioSlot]] = defaultdict(list)

    for s in slots:
        turno = turnos_map.get(s.turno_id)
        turma = turmas_map.get(s.turma_id)
        prof = profs_map.get(s.professor_id)
        disc = discs_map.get(s.disciplina_id)

        if turno is None:
            erros.append(f"Turno ID {s.turno_id} inexistente no horário.")
            continue
        if (s.dia, s.aula) not in set(turno.slots_validos()):
            erros.append(
                f"Slot inválido ({DIA_NOME.get(s.dia, s.dia)} {s.aula}ª aula) fora da grade do turno {turno.nome}."
            )
        if prof is None:
            if s.professor_id is not None:
                erros.append(f"Professor ID {s.professor_id} inexistente.")
        elif not prof.esta_disponivel(s.turno_id, s.dia, s.aula):
            erros.append(
                f"Indisponibilidade violada: Prof. {prof.nome_exibicao} em {turno.nome}, "
                f"{DIA_NOME.get(s.dia, s.dia)} {s.aula}ª aula."
            )

        if turma is not None and s.turno_id not in turma.turnos_ids():
            erros.append(f"A turma {turma.nome} não tem aulas no turno {turno.nome}.")

        # Verifica especificidade de horário obrigatório da disciplina
        if disc is not None and disc.tem_horarios_especificos:
            # Os horários obrigatórios são marcados sobre o turno principal da turma.
            no_principal = turma is None or s.turno_id == turma.turno_id
            permitidos_disc = disc.slots_especificos_validos(turno) if no_principal else set()
            if (s.dia, s.aula) not in permitidos_disc:
                t_nome = turma.nome if turma else str(s.turma_id)
                erros.append(
                    f"HORÁRIO OBRIGATÓRIO VIOLADO: '{disc.nome}' ({t_nome}) alocada em "
                    f"{DIA_NOME.get(s.dia, s.dia)} {s.aula}ª aula (fora dos horários permitidos)."
                )

        chave_turma = (s.turno_id, s.turma_id, s.dia, s.aula)
        if chave_turma in ocupacao_turma:
            t_nome = turma.nome if turma else str(s.turma_id)
            erros.append(
                f"CHOQUE DE TURMA: {t_nome} com duas aulas em {turno.nome}, "
                f"{DIA_NOME.get(s.dia, s.dia)} {s.aula}ª aula."
            )
        else:
            ocupacao_turma[chave_turma] = s

        if disc is not None:
            aulas_por_disc[s.disciplina_id].append(s)
        if s.professor_id is None:
            continue  # sem professor não há choque nem limite de docente a conferir

        chave_prof = (s.turno_id, s.professor_id, s.dia, s.aula)
        if chave_prof in ocupacao_prof:
            p_nome = prof.nome_exibicao if prof else str(s.professor_id)
            erros.append(
                f"CHOQUE DE PROFESSOR: Prof. {p_nome} em duas turmas simultâneas em {turno.nome}, "
                f"{DIA_NOME.get(s.dia, s.dia)} {s.aula}ª aula."
            )
        else:
            ocupacao_prof[chave_prof] = s

        for outro in slots_prof_por_dia[(s.professor_id, s.dia)]:
            if outro.turno_id != s.turno_id:
                outro_turno = turnos_map.get(outro.turno_id)
                if outro_turno and horarios_se_sobrepoem(turno, s.aula, outro_turno, outro.aula):
                    p_nome = prof.nome_exibicao if prof else str(s.professor_id)
                    erros.append(
                        f"CHOQUE ENTRE TURNOS: Prof. {p_nome} em horários sobrepostos ({turno.nome} {s.aula}ª e "
                        f"{outro_turno.nome} {outro.aula}ª) em {DIA_NOME.get(s.dia, s.dia)}."
                    )
        slots_prof_por_dia[(s.professor_id, s.dia)].append(s)
        turnos_prof_por_dia[s.professor_id][s.dia].add(s.turno_id)

    # Verifica rigorosamente o Questionário de Limite de Dias e Turnos de Atuação por Professor
    total_turnos_ativos = max(1, len(turnos_map))
    for p_id, dias_dict in turnos_prof_por_dia.items():
        prof = profs_map.get(p_id)
        if prof is None or not prof.tem_limite_dias_turnos:
            continue
        caps = prof.caps_turnos_por_dia_ordenados(total_turnos_ativos)
        if not caps:
            continue
        if len(dias_dict) > len(caps):
            erros.append(
                f"LIMITE DE DIAS VIOLADO: Prof. {prof.nome_exibicao} atuou em {len(dias_dict)} dia(s), "
                f"mas o limite rigoroso cadastrado é de no máximo {len(caps)} dia(s)."
            )
        else:
            contagens_desc = sorted((len(tset) for tset in dias_dict.values()), reverse=True)
            for idx, qtd_turnos in enumerate(contagens_desc):
                if qtd_turnos > caps[idx]:
                    erros.append(
                        f"LIMITE DE TURNOS POR DIA VIOLADO: Prof. {prof.nome_exibicao} atuou com perfil de turnos "
                        f"{contagens_desc}, excedendo o limite rigoroso {caps}."
                    )
                    break

    # Métricas de geminação e excesso diário
    total_esperadas = 0
    pares_desejados_turma: dict[int, int] = defaultdict(int)
    pares_alcancados = 0
    dias_excesso = 0

    for d in disciplinas:
        if d.id is None:
            continue
        turma = turmas_map.get(d.turma_id)
        if turma is None or turma.turno_id not in turnos_map:
            continue
        total_esperadas += d.aulas_programadas
        if d.priorizar_geminacao and d.aulas_programadas >= 2:
            pares_desejados_turma[d.turma_id] += d.aulas_programadas // 2

        alocados = aulas_por_disc.get(d.id, [])
        por_dia: dict[int, list[int]] = defaultdict(list)
        for s in alocados:
            por_dia[s.dia].append(s.aula)

        pares_disc = 0
        for dia, aulas_dia in por_dia.items():
            aulas_ord = sorted(aulas_dia)
            if len(aulas_ord) > max(2, d.max_aulas_dia):
                dias_excesso += 1
            idx = 0
            while idx < len(aulas_ord) - 1:
                if aulas_ord[idx + 1] == aulas_ord[idx] + 1:
                    pares_disc += 1
                    idx += 2
                else:
                    idx += 1
        if d.priorizar_geminacao and d.aulas_programadas >= 2:
            pares_alcancados += min(pares_disc, d.aulas_programadas // 2)

    pares_possiveis = 0
    for tm_id, desejados in pares_desejados_turma.items():
        tm = turmas_map[tm_id]
        turno = turnos_map[tm.turno_id]
        cap_pares_turma = sum(turno.aulas_no_dia(dia) // 2 for dia in turno.dias_semana)
        pares_possiveis += min(desejados, cap_pares_turma)

    # Janelas dos professores
    janelas = 0
    prof_turno_dia: dict[tuple[int, int, int], list[int]] = defaultdict(list)
    for s in slots:
        if s.professor_id is not None:
            prof_turno_dia[(s.professor_id, s.turno_id, s.dia)].append(s.aula)
    for aulas_list in prof_turno_dia.values():
        if len(aulas_list) >= 2:
            ord_aulas = sorted(set(aulas_list))
            span = ord_aulas[-1] - ord_aulas[0] + 1
            janelas += max(0, span - len(ord_aulas))

    # Atendimento a horários preferenciais (Ranking + Dia/Turno)
    aulas_com_pref = 0
    aulas_em_pref = 0
    for s in slots:
        prof = profs_map.get(s.professor_id)
        turno = turnos_map.get(s.turno_id)
        if prof is None or turno is None:
            continue
        prefs_t = prof.slots_preferenciais_no_turno(turno)
        if prefs_t:
            aulas_com_pref += 1
            if (s.dia, s.aula) in prefs_t:
                aulas_em_pref += 1

    perc_gem = 100.0 if pares_possiveis == 0 else min(100.0, round(100.0 * pares_alcancados / pares_possiveis, 1))
    perc_pref = 100.0 if aulas_com_pref == 0 else round(100.0 * aulas_em_pref / aulas_com_pref, 1)

    qualidade = RelatorioQualidade(
        total_aulas_esperadas=total_esperadas,
        total_aulas_alocadas=len(slots),
        total_choques=len(erros),
        pares_geminados_possiveis=pares_possiveis,
        pares_geminados_alcancados=pares_alcancados,
        percentual_geminacao=perc_gem,
        total_janelas_professores=janelas,
        dias_com_excesso_disciplina=dias_excesso,
        aulas_em_horario_preferencial=aulas_em_pref,
        total_aulas_com_preferencia=aulas_com_pref,
        percentual_preferencias_atendidas=perc_pref,
    )
    return erros, qualidade


def validar_troca_manual(
    slots_atuais: list[HorarioSlot],
    turno: Turno,
    turma_id: int,
    origem: tuple[int, int],
    destino: tuple[int, int],
    turnos_map: dict[int, Turno],
    profs_map: dict[int, Professor],
    turmas_map: dict[int, Turma],
    discs_map: dict[int, TurmaDisciplina],
) -> tuple[bool, str, list[HorarioSlot]]:
    """Valida e executa troca/movimentação manual de aula sem permitir choques ou violação de regras rígidas."""
    if origem == destino:
        return False, "Origem e destino são o mesmo horário.", slots_atuais
    if turno.id is None:
        return False, "Turno inválido.", slots_atuais
    validos = set(turno.slots_validos())
    if origem not in validos or destino not in validos:
        return False, "Horário selecionado não pertence à grade válida deste turno.", slots_atuais

    dia_o, aula_o = origem
    dia_d, aula_d = destino

    slot_o = next(
        (s for s in slots_atuais if s.turno_id == turno.id and s.turma_id == turma_id and s.dia == dia_o and s.aula == aula_o),
        None,
    )
    slot_d = next(
        (s for s in slots_atuais if s.turno_id == turno.id and s.turma_id == turma_id and s.dia == dia_d and s.aula == aula_d),
        None,
    )

    if slot_o is None and slot_d is None:
        return False, "Nenhuma aula para mover nos horários selecionados.", slots_atuais

    novos: list[HorarioSlot] = []
    for s in slots_atuais:
        if s is slot_o:
            novos.append(
                HorarioSlot(
                    turno_id=s.turno_id,
                    turma_id=s.turma_id,
                    disciplina_id=s.disciplina_id,
                    professor_id=s.professor_id,
                    dia=dia_d,
                    aula=aula_d,
                    fixo=s.fixo,
                )
            )
        elif s is slot_d:
            novos.append(
                HorarioSlot(
                    turno_id=s.turno_id,
                    turma_id=s.turma_id,
                    disciplina_id=s.disciplina_id,
                    professor_id=s.professor_id,
                    dia=dia_o,
                    aula=aula_o,
                    fixo=s.fixo,
                )
            )
        else:
            novos.append(s)

    erros, _ = validar_horario(
        novos,
        list(turnos_map.values()),
        list(profs_map.values()),
        list(turmas_map.values()),
        list(discs_map.values()),
    )
    if erros:
        return False, "Troca bloqueada para evitar choque ou violação de regra:\n• " + "\n• ".join(erros[:3]), slots_atuais

    desc_o = discs_map[slot_o.disciplina_id].nome if (slot_o and slot_o.disciplina_id in discs_map) else "Horário vago"
    desc_d = discs_map[slot_d.disciplina_id].nome if (slot_d and slot_d.disciplina_id in discs_map) else "Horário vago"
    return (
        True,
        f"Troca aplicada sem choques: {desc_o} ({DIA_NOME[dia_o]} {aula_o}ª) ↔ {desc_d} ({DIA_NOME[dia_d]} {aula_d}ª).",
        novos,
    )
