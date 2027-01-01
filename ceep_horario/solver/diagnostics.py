"""Diagnóstico estrutural e análise de relaxamento CP-SAT (Ranking 1-150, Limites Dias/Turnos e Horários Obrigatórios)."""

from __future__ import annotations

from collections import defaultdict
import os

from ortools.sat.python import cp_model

from ceep_horario.constants import DIA_CURTO, DIA_NOME
from ceep_horario.models import (
    HorarioSlot,
    Professor,
    SugestaoConflito,
    Turma,
    TurmaDisciplina,
    Turno,
)
from ceep_horario.solver.validator import pares_conflito_entre_turnos


def adicionar_restricoes_limite_dias_turnos(
    model: cp_model.CpModel,
    professores: list[Professor],
    turnos_map: dict[int, Turno],
    prof_slot_vars: dict[tuple[int, int, int, int], list[cp_model.IntVar]],
    prefix: str = "lim",
) -> None:
    """Adiciona restrições rígidas lineares de máximo de dias e perfil de turnos/dia (ex.: 2 dias [3, 2])."""
    total_turnos = max(1, len(turnos_map))
    dias_todos = sorted({d for t in turnos_map.values() for d in t.dias_semana})
    turnos_ids = sorted(turnos_map.keys())

    for prof in professores:
        if prof.id is None or not prof.tem_limite_dias_turnos:
            continue
        caps = prof.caps_turnos_por_dia_ordenados(total_turnos)
        if not caps:
            continue
        k_slots = len(caps)
        assign_vars: dict[tuple[int, int], cp_model.IntVar] = {}
        dias_com_vars: list[int] = []

        for dia in dias_todos:
            turnos_ativos_dia: list[cp_model.IntVar] = []
            for t_id in turnos_ids:
                turno = turnos_map[t_id]
                if dia not in turno.dias_semana:
                    continue
                vars_dt: list[cp_model.IntVar] = []
                for aula in range(1, turno.aulas_no_dia(dia) + 1):
                    vars_dt.extend(prof_slot_vars.get((t_id, prof.id, dia, aula), []))
                if vars_dt:
                    w_dt = model.NewBoolVar(f"{prefix}_w_{prof.id}_{dia}_{t_id}")
                    model.AddMaxEquality(w_dt, vars_dt)
                    turnos_ativos_dia.append(w_dt)

            if not turnos_ativos_dia:
                continue

            dias_com_vars.append(dia)
            active_d = model.NewBoolVar(f"{prefix}_act_{prof.id}_{dia}")
            model.AddMaxEquality(active_d, turnos_ativos_dia)

            dia_assigns: list[cp_model.IntVar] = []
            for j in range(k_slots):
                a_dj = model.NewBoolVar(f"{prefix}_asg_{prof.id}_{dia}_{j}")
                assign_vars[(dia, j)] = a_dj
                dia_assigns.append(a_dj)

            # Se o professor leciona neste dia, este dia ocupa exatamente 1 slot j do seu perfil
            model.Add(sum(dia_assigns) == active_d)
            # Quantidade de turnos distintos trabalhados neste dia <= cap do slot j atribuído
            model.Add(sum(turnos_ativos_dia) <= sum(caps[j] * assign_vars[(dia, j)] for j in range(k_slots)))

        # Cada slot j do perfil (ex.: j=0 até 3 turnos, j=1 até 2 turnos) só pode ser usado por no máximo 1 dia!
        if dias_com_vars:
            for j in range(k_slots):
                model.Add(sum(assign_vars[(d, j)] for d in dias_com_vars) <= 1)


def _capacidade_maxima_perfil_professor(prof: Professor, turnos_alvo: list[Turno]) -> int:
    """Calcula teto superior de aulas semanais possíveis sob o limite de dias e turnos/dia do professor."""
    caps = prof.caps_turnos_por_dia_ordenados(len(turnos_alvo))
    if not caps:
        return prof.total_slots_disponiveis(turnos_alvo)

    dias_todos = sorted({d for t in turnos_alvo for d in t.dias_semana})
    # Para cada dia, lista decrescente de quantas aulas livres o professor tem em cada turno
    aulas_por_dia_turnos: dict[int, list[int]] = {}
    for d in dias_todos:
        por_turno: list[int] = []
        for t in turnos_alvo:
            if t.id is None:
                continue
            disp = prof.slots_disponiveis_no_turno(t)
            cnt = sum(1 for (dia, _a) in disp if dia == d)
            if cnt > 0:
                por_turno.append(cnt)
        por_turno.sort(reverse=True)
        aulas_por_dia_turnos[d] = por_turno

    # Ordena os dias pela melhor capacidade para alocar aos slots de maior cap primeiro (limite superior seguro)
    usados: set[int] = set()
    total_cap = 0
    for cap in sorted(caps, reverse=True):
        melhor_d = None
        melhor_val = -1
        for d, lst in aulas_por_dia_turnos.items():
            if d in usados:
                continue
            val = sum(lst[:cap])
            if val > melhor_val:
                melhor_val = val
                melhor_d = d
        if melhor_d is not None and melhor_val > 0:
            usados.add(melhor_d)
            total_cap += melhor_val
    return total_cap


def pre_validar_dados(
    turnos: list[Turno],
    professores: list[Professor],
    turmas: list[Turma],
    disciplinas: list[TurmaDisciplina],
) -> tuple[list[SugestaoConflito], bool]:
    """Executa pré-validação estrutural completa.

    Retorna (lista_sugestoes, tem_bloqueio_critico).
    """
    sugestoes: list[SugestaoConflito] = []
    bloqueio_critico = False

    turnos_map = {t.id: t for t in turnos if t.id is not None}
    profs_map = {p.id: p for p in professores if p.id is not None}
    turmas_map = {tm.id: tm for tm in turmas if tm.id is not None and tm.turno_id in turnos_map}

    if not turnos_map:
        sugestoes.append(
            SugestaoConflito(
                severidade="critico",
                categoria="cadastro",
                titulo="Nenhum turno ativo selecionado",
                descricao="Não há turnos ativos cadastrados para gerar o horário.",
                acao_recomendada="Vá à Aba 1 (Escola e Turnos) e ative pelo menos um turno com dias e aulas configurados.",
                entidade_tipo="turno",
            )
        )
        return sugestoes, True

    if not turmas_map:
        sugestoes.append(
            SugestaoConflito(
                severidade="critico",
                categoria="cadastro",
                titulo="Nenhuma turma cadastrada nos turnos selecionados",
                descricao="Não existem turmas vinculadas aos turnos selecionados para geração.",
                acao_recomendada="Vá à Aba 3 (Turmas e Disciplinas) e cadastre pelo menos uma turma e suas disciplinas.",
                entidade_tipo="turma",
            )
        )
        return sugestoes, True

    discs_validas = [d for d in disciplinas if d.turma_id in turmas_map and d.aulas_programadas > 0]
    if not discs_validas:
        sugestoes.append(
            SugestaoConflito(
                severidade="critico",
                categoria="cadastro",
                titulo="Nenhuma disciplina cadastrada nas turmas",
                descricao="As turmas cadastradas ainda não possuem disciplinas com aulas semanais.",
                acao_recomendada="Vá à Aba 3 (Turmas e Disciplinas) e adicione as disciplinas e seus professores.",
                entidade_tipo="disciplina",
            )
        )
        return sugestoes, True

    # 1. Disciplinas sem professor vinculado
    sem_prof = [d for d in discs_validas if d.professor_id is None or d.professor_id not in profs_map]
    if sem_prof:
        bloqueio_critico = True
        exemplos = ", ".join(f"{d.nome} ({turmas_map[d.turma_id].nome})" for d in sem_prof[:5])
        extra = f" e mais {len(sem_prof) - 5}" if len(sem_prof) > 5 else ""
        sugestoes.append(
            SugestaoConflito(
                severidade="critico",
                categoria="cadastro",
                titulo=f"{len(sem_prof)} disciplina(s) sem professor atribuído",
                descricao=f"As seguintes disciplinas ainda não possuem professor selecionado: {exemplos}{extra}.",
                acao_recomendada="Acesse a Aba 3 (Turmas e Disciplinas) e escolha livremente um professor para cada disciplina pendente.",
                entidade_tipo="disciplina",
            )
        )

    # 2. Capacidade semanal de cada turma vs turno
    aulas_por_turma: dict[int, int] = defaultdict(int)
    for d in discs_validas:
        aulas_por_turma[d.turma_id] += d.aulas_programadas

    for turma_id, total_turma in aulas_por_turma.items():
        turma = turmas_map[turma_id]
        turno = turnos_map[turma.turno_id]
        cap = turno.total_aulas_semana()
        if turma.contraturno_id in turnos_map and turma.contraturno_id != turma.turno_id:
            cap += turnos_map[turma.contraturno_id].total_aulas_semana()
        if total_turma > cap:
            bloqueio_critico = True
            excesso = total_turma - cap
            sugestoes.append(
                SugestaoConflito(
                    severidade="critico",
                    categoria="capacidade_turma",
                    titulo=f"Turma '{turma.nome}' excede a capacidade do turno {turno.nome}",
                    descricao=(
                        f"A soma das disciplinas da turma é de {total_turma} aulas/semana, mas o turno "
                        f"{turno.nome} possui apenas {cap} horários semanais (sobram {excesso} aula(s))."
                    ),
                    acao_recomendada=(
                        f"Reduza {excesso} aula(s) nas disciplinas da turma '{turma.nome}' (Aba 3) ou "
                        f"aumente a quantidade de aulas/dias do turno {turno.nome} (Aba 1)."
                    ),
                    entidade_tipo="turma",
                    entidade_id=turma.id,
                )
            )

    # 3. Horários específicos obrigatórios das disciplinas
    for d in discs_validas:
        if not d.tem_horarios_especificos:
            continue
        turma = turmas_map[d.turma_id]
        turno = turnos_map[turma.turno_id]
        espec = d.slots_especificos_validos(turno)
        if len(espec) < d.aulas_programadas:
            bloqueio_critico = True
            sugestoes.append(
                SugestaoConflito(
                    severidade="critico",
                    categoria="horario_especifico",
                    titulo=f"Horários obrigatórios insuficientes para '{d.nome}' ({turma.nome})",
                    descricao=(
                        f"A disciplina exige {d.aulas_programadas} aula(s) semanais, mas possui apenas "
                        f"{len(espec)} horário(s) específico(s) marcado(s)."
                    ),
                    acao_recomendada=(
                        f"Na Aba 3, marque pelo menos {d.aulas_programadas} horário(s) específico(s) para '{d.nome}' "
                        "ou desmarque a opção de horário específico."
                    ),
                    entidade_tipo="disciplina",
                    entidade_id=d.id,
                )
            )
            continue

        if d.professor_id is not None and d.professor_id in profs_map:
            prof = profs_map[d.professor_id]
            intersec = espec & prof.slots_disponiveis_no_turno(turno)
            if len(intersec) < d.aulas_programadas:
                bloqueio_critico = True
                slots_txt = ", ".join(f"{DIA_CURTO[dia]} {a}ª" for dia, a in sorted(espec)[:6])
                sugestoes.append(
                    SugestaoConflito(
                        severidade="critico",
                        categoria="horario_especifico",
                        titulo=f"Prof. {prof.nome_exibicao} indisponível nos horários obrigatórios de '{d.nome}' ({turma.nome})",
                        descricao=(
                            f"A disciplina '{d.nome}' exige {d.aulas_programadas} aula(s) nos horários [{slots_txt}], "
                            f"mas o(a) Prof. {prof.nome_exibicao} só tem {len(intersec)} horário(s) livre(s) nessa janela."
                        ),
                        acao_recomendada=(
                            f"Libere os horários [{slots_txt}] para Prof. {prof.nome_exibicao} na Aba 2, amplie os horários "
                            f"permitidos da disciplina na Aba 3 ou escolha outro professor."
                        ),
                        entidade_tipo="professor",
                        entidade_id=prof.id,
                    )
                )

    # 4. Disponibilidade por turno e limite rigoroso de dias/turnos dos professores
    aulas_prof_turno: dict[tuple[int, int], int] = defaultdict(int)
    discs_prof_turno: dict[tuple[int, int], list[TurmaDisciplina]] = defaultdict(list)
    aulas_prof_total: dict[int, int] = defaultdict(int)

    for d in discs_validas:
        if d.professor_id is None or d.professor_id not in profs_map:
            continue
        turma = turmas_map[d.turma_id]
        # Com contraturno a aula tem dois turnos possíveis: não dá para cobrar tudo do principal.
        if len(turma.turnos_ids()) == 1 or d.tem_horarios_especificos:
            aulas_prof_turno[(d.professor_id, turma.turno_id)] += d.aulas_programadas
            discs_prof_turno[(d.professor_id, turma.turno_id)].append(d)
        aulas_prof_total[d.professor_id] += d.aulas_programadas

    for (prof_id, turno_id), qtd_necessaria in aulas_prof_turno.items():
        prof = profs_map[prof_id]
        turno = turnos_map[turno_id]
        slots_disp = prof.slots_disponiveis_no_turno(turno)
        qtd_disp = len(slots_disp)

        if turno_id not in prof.turnos_efetivos() or qtd_disp == 0:
            bloqueio_critico = True
            discs_nomes = ", ".join(
                f"{d.nome} ({turmas_map[d.turma_id].nome})" for d in discs_prof_turno[(prof_id, turno_id)][:3]
            )
            candidatos = _encontrar_professores_candidatos(
                turno, qtd_necessaria, prof_id, professores, aulas_prof_turno, aulas_prof_total
            )
            dica_cand = (
                f" Candidatos com folga no turno {turno.nome}: {', '.join(candidatos[:3])}."
                if candidatos
                else ""
            )
            sugestoes.append(
                SugestaoConflito(
                    severidade="critico",
                    categoria="disponibilidade",
                    titulo=f"Prof. {prof.nome_exibicao} não atua no turno {turno.nome}",
                    descricao=(
                        f"O(a) professor(a) está atribuído(a) a {qtd_necessaria} aula(s) no turno {turno.nome} "
                        f"({discs_nomes}), porém esse turno não está habilitado na sua atuação."
                    ),
                    acao_recomendada=(
                        f"Ative o turno {turno.nome} no cadastro/questionário do(a) Prof. {prof.nome_exibicao} (Aba 2) ou "
                        f"reatribua essas disciplinas na Aba 3.{dica_cand}"
                    ),
                    entidade_tipo="professor",
                    entidade_id=prof.id,
                )
            )
        elif qtd_necessaria > qtd_disp:
            bloqueio_critico = True
            faltam = qtd_necessaria - qtd_disp
            dias_ocupados = {dia for (dia, _) in slots_disp}
            dias_livres_turno = [DIA_NOME[d] for d in turno.dias_semana if d not in dias_ocupados]
            dica_dias = (
                f" Considere liberar disponibilidade em: {', '.join(dias_livres_turno)}."
                if dias_livres_turno
                else " Libere horários bloqueados na matriz de disponibilidade ou redistribua aulas."
            )
            candidatos = _encontrar_professores_candidatos(
                turno, faltam, prof_id, professores, aulas_prof_turno, aulas_prof_total
            )
            dica_cand = (
                f" Outra opção é transferir parte das aulas para: {', '.join(candidatos[:3])}."
                if candidatos
                else ""
            )
            sugestoes.append(
                SugestaoConflito(
                    severidade="critico",
                    categoria="disponibilidade",
                    titulo=f"Prof. {prof.nome_exibicao} com horários insuficientes no turno {turno.nome}",
                    descricao=(
                        f"Precisa lecionar {qtd_necessaria} aula(s) no turno {turno.nome}, mas possui apenas "
                        f"{qtd_disp} horário(s) disponível(is) (faltam {faltam} horário(s))."
                    ),
                    acao_recomendada=f"Ajuste a disponibilidade na Aba 2.{dica_dias}{dica_cand}",
                    entidade_tipo="professor",
                    entidade_id=prof.id,
                )
            )

    # 5. Checagem do limite rigoroso de dias e turnos/dia do professor
    for prof_id, total_atrib in aulas_prof_total.items():
        prof = profs_map[prof_id]
        if prof.tem_limite_dias_turnos:
            cap_perfil = _capacidade_maxima_perfil_professor(prof, list(turnos_map.values()))
            caps = prof.caps_turnos_por_dia_ordenados(len(turnos_map))
            if total_atrib > cap_perfil:
                bloqueio_critico = True
                sugestoes.append(
                    SugestaoConflito(
                        severidade="critico",
                        categoria="limite_dias_turnos",
                        titulo=f"Limite de dias/turnos de Prof. {prof.nome_exibicao} impede alocar {total_atrib} aulas",
                        descricao=(
                            f"Com a regra rigorosa de no máximo {len(caps)} dia(s) e turnos por dia {caps}, "
                            f"cabem no máximo {cap_perfil} aula(s), mas há {total_atrib} aula(s) atribuídas."
                        ),
                        acao_recomendada=(
                            f"Na Aba 2 (Questionário de Atuação de {prof.nome_exibicao}), amplie o número de dias/turnos "
                            f"ou redistribua {total_atrib - cap_perfil} aula(s) na Aba 3."
                        ),
                        entidade_tipo="professor",
                        entidade_id=prof.id,
                    )
                )

    # 6. Aviso informativo de Aula Extra (não bloqueia geração sem choques!)
    for prof_id, total_atrib in aulas_prof_total.items():
        prof = profs_map[prof_id]
        if total_atrib > prof.carga_horaria:
            sugestoes.append(
                SugestaoConflito(
                    severidade="aviso",
                    categoria="carga_horaria",
                    titulo=f"Prof. {prof.nome_exibicao} com {total_atrib - prof.carga_horaria} Aula(s) Extra(s)",
                    descricao=(
                        f"Foram programadas {total_atrib} aula(s), superando o limite normal de "
                        f"{prof.carga_horaria} aula(s) cadastrado na Aba 2."
                    ),
                    acao_recomendada=(
                        "Consulte o botão 'Relatório de aulas', no menu lateral, para ver o detalhamento ou ajuste a carga/atribuições."
                    ),
                    entidade_tipo="professor",
                    entidade_id=prof.id,
                )
            )

    return sugestoes, bloqueio_critico


def _encontrar_professores_candidatos(
    turno: Turno,
    aulas_necessarias: int,
    excluir_prof_id: int | None,
    professores: list[Professor],
    aulas_prof_turno: dict[tuple[int, int], int],
    aulas_prof_total: dict[int, int],
) -> list[str]:
    if turno.id is None:
        return []
    candidatos: list[tuple[int, str]] = []
    for p in professores:
        if p.id is None or p.id < 0 or p.id == excluir_prof_id:
            continue
        if turno.id not in p.turnos_efetivos():
            continue
        disp_turno = len(p.slots_disponiveis_no_turno(turno))
        usadas_turno = aulas_prof_turno.get((p.id, turno.id), 0)
        folga_slots = disp_turno - usadas_turno
        folga_ch = p.carga_horaria - aulas_prof_total.get(p.id, 0)
        if folga_slots >= aulas_necessarias:
            score = min(folga_slots, max(0, folga_ch)) * 10 + folga_slots
            etiqueta = f"{p.nome_exibicao} (#{p.ranking}, {folga_slots} slots livres"
            if folga_ch >= aulas_necessarias:
                etiqueta += f", saldo {folga_ch}a"
            etiqueta += ")"
            candidatos.append((score, etiqueta))
    candidatos.sort(key=lambda item: item[0], reverse=True)
    return [label for _, label in candidatos]


def diagnosticar_inviabilidade_e_sugerir(
    turnos: list[Turno],
    professores: list[Professor],
    turmas: list[Turma],
    disciplinas: list[TurmaDisciplina],
    tempo_limite_segundos: float = 8.0,
) -> tuple[list[HorarioSlot], list[dict], list[SugestaoConflito]]:
    """Gera o melhor horário parcial SEM CHOQUES (respeitando limites rígidos e Ranking 1-150) e sugere soluções."""
    turnos_map = {t.id: t for t in turnos if t.id is not None}
    profs_map = {p.id: p for p in professores if p.id is not None}
    turmas_map = {tm.id: tm for tm in turmas if tm.id is not None and tm.turno_id in turnos_map}
    discs = [
        d for d in disciplinas
        if d.id is not None and d.turma_id in turmas_map and d.professor_id in profs_map and d.aulas_programadas > 0
    ]

    conflitos_turnos = pares_conflito_entre_turnos(list(turnos_map.values()))
    sugestoes: list[SugestaoConflito] = []

    # ------------------------------------------------------------------
    # ETAPA A: Melhor Horário Parcial SEM CHOQUES (cumprindo TODAS as regras rígidas)
    # ------------------------------------------------------------------
    model_parcial = cp_model.CpModel()
    x: dict[tuple[int, int, int, int], cp_model.IntVar] = {}
    placed_vars: dict[int, list[cp_model.IntVar]] = defaultdict(list)
    turma_slot_vars: dict[tuple[int, int, int, int], list[cp_model.IntVar]] = defaultdict(list)
    prof_slot_vars: dict[tuple[int, int, int, int], list[cp_model.IntVar]] = defaultdict(list)

    def turnos_de(d: TurmaDisciplina) -> list[Turno]:
        turma = turmas_map[d.turma_id]
        ids = [turma.turno_id] if d.tem_horarios_especificos else turma.turnos_ids()
        return [turnos_map[i] for i in ids if i in turnos_map]

    for d in discs:
        turma = turmas_map[d.turma_id]
        prof = profs_map[d.professor_id]  # type: ignore[index]
        for turno in turnos_de(d):
            slots_permitidos = prof.slots_disponiveis_no_turno(turno)
            if d.tem_horarios_especificos:
                slots_permitidos = slots_permitidos & d.slots_especificos_validos(turno)

            for dia, aula in sorted(slots_permitidos):
                v = model_parcial.NewBoolVar(f"px_{d.id}_{turno.id}_{dia}_{aula}")
                x[(d.id, turno.id, dia, aula)] = v  # type: ignore[index]
                placed_vars[d.id].append(v)  # type: ignore[index]
                turma_slot_vars[(turno.id, turma.id, dia, aula)].append(v)  # type: ignore[index]
                prof_slot_vars[(turno.id, prof.id, dia, aula)].append(v)  # type: ignore[index]

    for d in discs:
        vars_d = placed_vars.get(d.id, [])  # type: ignore[arg-type]
        if vars_d:
            model_parcial.Add(sum(vars_d) <= d.aulas_programadas)

    for vars_slot in turma_slot_vars.values():
        if len(vars_slot) > 1:
            model_parcial.Add(sum(vars_slot) <= 1)

    for vars_slot in prof_slot_vars.values():
        if len(vars_slot) > 1:
            model_parcial.Add(sum(vars_slot) <= 1)

    for t1_id, a1, t2_id, a2 in conflitos_turnos:
        dias_comuns = set(turnos_map[t1_id].dias_semana) & set(turnos_map[t2_id].dias_semana)
        for p_id in profs_map:
            for dia in dias_comuns:
                v1 = prof_slot_vars.get((t1_id, p_id, dia, a1), [])
                v2 = prof_slot_vars.get((t2_id, p_id, dia, a2), [])
                if v1 and v2:
                    model_parcial.Add(sum(v1) + sum(v2) <= 1)

    # Mesmo no horário parcial, respeita rigidamente o limite de dias/turnos de cada professor!
    adicionar_restricoes_limite_dias_turnos(
        model=model_parcial,
        professores=list(profs_map.values()),
        turnos_map=turnos_map,
        prof_slot_vars=prof_slot_vars,
        prefix="plim",
    )

    obj_terms = []
    for d in discs:
        prof = profs_map[d.professor_id]  # type: ignore[index]
        peso_rank = prof.peso_ranking
        peso_aula = 10000 + 25 * peso_rank
        for v in placed_vars.get(d.id, []):  # type: ignore[arg-type]
            obj_terms.append(peso_aula * v)
        turma = turmas_map[d.turma_id]
        for turno in turnos_de(d):
            if turno.id != turma.turno_id:
                for chave, v in x.items():
                    if chave[0] == d.id and chave[1] == turno.id:
                        obj_terms.append(-(3000 + 20 * chave[3]) * v)
            for dia, aula in prof.slots_preferenciais_no_turno(turno):
                vp = x.get((d.id, turno.id, dia, aula))  # type: ignore[arg-type]
                if vp is not None:
                    obj_terms.append((10 + peso_rank) * vp)
            if d.priorizar_geminacao and d.aulas_programadas >= 2:
                for dia in turno.dias_semana:
                    for a in range(1, turno.aulas_no_dia(dia)):
                        v1 = x.get((d.id, turno.id, dia, a))  # type: ignore[arg-type]
                        v2 = x.get((d.id, turno.id, dia, a + 1))  # type: ignore[arg-type]
                        if v1 is not None and v2 is not None:
                            pv = model_parcial.NewBoolVar(f"pp_{d.id}_{turno.id}_{dia}_{a}")
                            model_parcial.Add(pv <= v1)
                            model_parcial.Add(pv <= v2)
                            obj_terms.append(80 * pv)

    if obj_terms:
        model_parcial.Maximize(sum(obj_terms))

    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = max(2.0, tempo_limite_segundos * 0.5)
    solver.parameters.num_search_workers = min(8, os.cpu_count() or 4)
    status_parcial = solver.Solve(model_parcial)

    slots_parciais: list[HorarioSlot] = []
    nao_alocadas: list[dict] = []

    if status_parcial in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        aloc_count: dict[int, int] = defaultdict(int)
        for (d_id, turno_id, dia, aula), v in x.items():
            if solver.Value(v) == 1:
                d_obj = next(item for item in discs if item.id == d_id)
                slots_parciais.append(
                    HorarioSlot(
                        turno_id=turno_id,
                        turma_id=d_obj.turma_id,
                        disciplina_id=d_id,
                        professor_id=d_obj.professor_id,  # type: ignore[arg-type]
                        dia=dia,
                        aula=aula,
                    )
                )
                aloc_count[d_id] += 1

        for d in discs:
            colocadas = aloc_count.get(d.id, 0)  # type: ignore[arg-type]
            if colocadas < d.aulas_programadas:
                turma = turmas_map[d.turma_id]
                turno = turnos_map[turma.turno_id]
                prof = profs_map[d.professor_id]  # type: ignore[index]
                nao_alocadas.append(
                    {
                        "disciplina_id": d.id,
                        "disciplina": d.nome,
                        "turma_id": turma.id,
                        "turma": turma.nome,
                        "turno": turno.nome,
                        "turno_id": turno.id,
                        "professor_id": prof.id,
                        "professor": prof.nome_exibicao,
                        "professor_ranking": prof.ranking,
                        "aulas_esperadas": d.aulas_programadas,
                        "aulas_alocadas": colocadas,
                        "aulas_faltando": d.aulas_programadas - colocadas,
                        "tem_horarios_especificos": d.tem_horarios_especificos,
                        "prof_tem_limite_dias": prof.tem_limite_dias_turnos,
                    }
                )

    # ------------------------------------------------------------------
    # ETAPA B: Solver de Relaxamento Mínimo (respeitando Ranking 1-150)
    # ------------------------------------------------------------------
    model_relax = cp_model.CpModel()
    rx: dict[tuple[int, int, int, int], cp_model.IntVar] = {}
    r_turma_slot: dict[tuple[int, int, int, int], list[cp_model.IntVar]] = defaultdict(list)
    r_prof_slot: dict[tuple[int, int, int, int], list[cp_model.IntVar]] = defaultdict(list)
    unlock_day_vars: dict[tuple[int, int, int], cp_model.IntVar] = {}
    unlock_slot_vars: dict[tuple[int, int, int, int], cp_model.IntVar] = {}
    unlock_disc_spec_vars: dict[int, list[cp_model.IntVar]] = defaultdict(list)

    for d in discs:
        turma = turmas_map[d.turma_id]
        prof = profs_map[d.professor_id]  # type: ignore[index]
        vars_d = []

        # Horários obrigatórios fora do turno principal não existem: ali o relaxamento usa só ele.
        for turno in turnos_de(d):
            disp_set = prof.slots_disponiveis_no_turno(turno)
            spec_set = d.slots_especificos_validos(turno) if d.tem_horarios_especificos else None

            for dia, aula in turno.slots_validos():
                v = model_relax.NewBoolVar(f"rx_{d.id}_{turno.id}_{dia}_{aula}")
                rx[(d.id, turno.id, dia, aula)] = v  # type: ignore[index]
                vars_d.append(v)
                r_turma_slot[(turno.id, turma.id, dia, aula)].append(v)  # type: ignore[index]
                r_prof_slot[(turno.id, prof.id, dia, aula)].append(v)  # type: ignore[index]

                if (dia, aula) not in disp_set:
                    u_slot_key = (prof.id, turno.id, dia, aula)  # type: ignore[misc]
                    if u_slot_key not in unlock_slot_vars:
                        unlock_slot_vars[u_slot_key] = model_relax.NewBoolVar(
                            f"us_{prof.id}_{turno.id}_{dia}_{aula}"
                        )
                    model_relax.Add(v <= unlock_slot_vars[u_slot_key])

                    u_day_key = (prof.id, turno.id, dia)  # type: ignore[misc]
                    if u_day_key not in unlock_day_vars:
                        unlock_day_vars[u_day_key] = model_relax.NewBoolVar(
                            f"ud_{prof.id}_{turno.id}_{dia}"
                        )
                    model_relax.Add(unlock_slot_vars[u_slot_key] <= unlock_day_vars[u_day_key])

                if spec_set is not None and (dia, aula) not in spec_set:
                    unlock_disc_spec_vars[d.id].append(v)  # type: ignore[index]

        model_relax.Add(sum(vars_d) == d.aulas_programadas)

    for vars_slot in r_turma_slot.values():
        if len(vars_slot) > 1:
            model_relax.Add(sum(vars_slot) <= 1)
    for vars_slot in r_prof_slot.values():
        if len(vars_slot) > 1:
            model_relax.Add(sum(vars_slot) <= 1)

    for t1_id, a1, t2_id, a2 in conflitos_turnos:
        dias_comuns = set(turnos_map[t1_id].dias_semana) & set(turnos_map[t2_id].dias_semana)
        for p_id in profs_map:
            for dia in dias_comuns:
                v1 = r_prof_slot.get((t1_id, p_id, dia, a1), [])
                v2 = r_prof_slot.get((t2_id, p_id, dia, a2), [])
                if v1 and v2:
                    model_relax.Add(sum(v1) + sum(v2) <= 1)

    penalidades = []
    for (p_id, t_id, dia), u_day in unlock_day_vars.items():
        prof = profs_map[p_id]
        base_dia = 100 if t_id in prof.turnos_efetivos() else 260
        custo_dia = base_dia + 12 * prof.peso_ranking
        penalidades.append(custo_dia * u_day)
    for (p_id, _t_id, _dia, _aula), u_slot in unlock_slot_vars.items():
        prof = profs_map[p_id]
        penalidades.append((10 + prof.peso_ranking // 5) * u_slot)
    for d_id, vlist in unlock_disc_spec_vars.items():
        for v in vlist:
            penalidades.append(450 * v)

    if penalidades:
        model_relax.Minimize(sum(penalidades))

    solver_relax = cp_model.CpSolver()
    solver_relax.parameters.max_time_in_seconds = max(2.0, tempo_limite_segundos * 0.5)
    solver_relax.parameters.num_search_workers = min(8, os.cpu_count() or 4)
    status_relax = solver_relax.Solve(model_relax)

    if status_relax in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        desbloqueios: dict[tuple[int, int], dict[int, list[int]]] = defaultdict(lambda: defaultdict(list))
        for (p_id, t_id, dia, aula), u_slot in unlock_slot_vars.items():
            if solver_relax.Value(u_slot) == 1:
                desbloqueios[(p_id, t_id)][dia].append(aula)

        itens_ord = sorted(desbloqueios.items(), key=lambda kv: profs_map[kv[0][0]].ranking, reverse=True)
        for (p_id, t_id), dias_map in itens_ord:
            prof = profs_map[p_id]
            turno = turnos_map[t_id]
            partes_dias = []
            total_slots_novos = 0
            for dia in sorted(dias_map.keys()):
                aulas = sorted(dias_map[dia])
                total_slots_novos += len(aulas)
                aulas_txt = ", ".join(f"{a}ª" for a in aulas)
                partes_dias.append(f"{DIA_NOME[dia]} ({aulas_txt} aula)")
            sugestoes.append(
                SugestaoConflito(
                    severidade="sugestao",
                    categoria="ranking",
                    titulo=f"Ajustar horário de Prof. {prof.nome_exibicao} (Ranking #{prof.ranking}) no turno {turno.nome}",
                    descricao=(
                        f"Respeitando a prioridade do Ranking (1–150), os professores melhor posicionados mantiveram seus horários. "
                        f"Liberar {total_slots_novos} horário(s) para Prof. {prof.nome_exibicao} (#{prof.ranking}) resolve o choque."
                    ),
                    acao_recomendada=(
                        f"Na Aba 2 (Professores), libere para {prof.nome_exibicao} (#{prof.ranking}) no turno {turno.nome}: "
                        + "; ".join(partes_dias)
                        + "."
                    ),
                    entidade_tipo="professor",
                    entidade_id=prof.id,
                )
            )

        # Verifica se alguma disciplina com horário obrigatório precisou ser flexibilizada
        for d_id, vlist in unlock_disc_spec_vars.items():
            if any(solver_relax.Value(v) == 1 for v in vlist):
                d_obj = next(item for item in discs if item.id == d_id)
                tm_obj = turmas_map[d_obj.turma_id]
                sugestoes.append(
                    SugestaoConflito(
                        severidade="sugestao",
                        categoria="horario_especifico",
                        titulo=f"Flexibilizar horário obrigatório de '{d_obj.nome}' ({tm_obj.nome})",
                        descricao=(
                            "Os horários obrigatórios marcados para esta disciplina conflitam com outros compromissos "
                            "simultâneos da turma ou do professor."
                        ),
                        acao_recomendada=(
                            f"Na Aba 3, amplie os horários permitidos de '{d_obj.nome}' ({tm_obj.nome}) ou "
                            "verifique conflitos com outras disciplinas de horário fixo na mesma turma."
                        ),
                        entidade_tipo="disciplina",
                        entidade_id=d_obj.id,
                    )
                )

        # Verifica se o relaxamento ignorou limite de dias/turnos (indicando que o limite do questionário foi o gargalo)
        if not desbloqueios and not any(
            any(solver_relax.Value(v) == 1 for v in vlist) for vlist in unlock_disc_spec_vars.values()
        ):
            profs_lim = [profs_map[item["professor_id"]] for item in nao_alocadas if item["prof_tem_limite_dias"]]
            vistos_p: set[int] = set()
            for p_lim in profs_lim:
                if p_lim.id in vistos_p or p_lim.id is None:
                    continue
                vistos_p.add(p_lim.id)
                caps = p_lim.caps_turnos_por_dia_ordenados(len(turnos_map))
                sugestoes.append(
                    SugestaoConflito(
                        severidade="sugestao",
                        categoria="limite_dias_turnos",
                        titulo=f"Revisar limite de dias/turnos do Prof. {p_lim.nome_exibicao} (#{p_lim.ranking})",
                        descricao=(
                            f"O questionário rigoroso ({len(caps)} dia(s), turnos por dia {caps}) impediu o encaixe "
                            "simultâneo de todas as aulas sem gerar choque com outras turmas."
                        ),
                        acao_recomendada=(
                            f"Na Aba 2, amplie em +1 dia ou +1 turno o limite de atuação do(a) Prof. {p_lim.nome_exibicao} "
                            "ou redistribua parte das disciplinas na Aba 3."
                        ),
                        entidade_tipo="professor",
                        entidade_id=p_lim.id,
                    )
                )
    else:
        sugestoes.append(
            SugestaoConflito(
                severidade="critico",
                categoria="capacidade_turma",
                titulo="Conflito estrutural rígido entre turmas/turnos",
                descricao=(
                    "Mesmo expandindo toda a disponibilidade dos professores nos turnos atuais, "
                    "não foi possível alocar todas as aulas sem choques."
                ),
                acao_recomendada=(
                    "Verifique se a carga de algum professor no mesmo turno excede o total de aulas da semana "
                    "ou se há sobreposição de relógio entre turnos na Aba 1."
                ),
                entidade_tipo="turno",
            )
        )

    # ------------------------------------------------------------------
    # ETAPA C: Sugestões de Reatribuição de Professores para Aulas Pendentes
    # ------------------------------------------------------------------
    aulas_prof_turno: dict[tuple[int, int], int] = defaultdict(int)
    aulas_prof_total: dict[int, int] = defaultdict(int)
    for d in discs:
        tm = turmas_map[d.turma_id]
        aulas_prof_turno[(d.professor_id, tm.turno_id)] += d.aulas_programadas  # type: ignore[index]
        aulas_prof_total[d.professor_id] += d.aulas_programadas  # type: ignore[index]

    for item in nao_alocadas[:6]:
        turno = turnos_map[item["turno_id"]]
        candidatos = _encontrar_professores_candidatos(
            turno=turno,
            aulas_necessarias=item["aulas_esperadas"],
            excluir_prof_id=item["professor_id"],
            professores=professores,
            aulas_prof_turno=aulas_prof_turno,
            aulas_prof_total=aulas_prof_total,
        )
        if candidatos:
            sugestoes.append(
                SugestaoConflito(
                    severidade="sugestao",
                    categoria="reatribuicao",
                    titulo=f"Reatribuir '{item['disciplina']}' da turma '{item['turma']}'",
                    descricao=(
                        f"Faltaram {item['aulas_faltando']} de {item['aulas_esperadas']} aula(s) para "
                        f"Prof. {item['professor']} (#{item['professor_ranking']}) sem causar choque no turno {turno.nome}."
                    ),
                    acao_recomendada=(
                        f"Na Aba 3 (Turmas e Disciplinas), considere atribuir '{item['disciplina']}' ({item['turma']}) "
                        f"a um professor livre no turno {turno.nome}: "
                        + ", ".join(candidatos[:3])
                        + "."
                    ),
                    entidade_tipo="disciplina",
                    entidade_id=item["disciplina_id"],
                )
            )

    return slots_parciais, nao_alocadas, sugestoes
