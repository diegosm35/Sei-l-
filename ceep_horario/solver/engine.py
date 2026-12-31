"""Motor de Geração Automática de Horários Escolares usando Google OR-Tools CP-SAT (v3.0).

Garantias Rígidas (Hard Constraints — ZERO CHOQUES e ZERO ERROS):
1. ZERO choques de turma e ZERO choques de professor (no mesmo turno e entre turnos com relógio sobreposto).
2. Respeito estrito à disponibilidade do professor e à grade individual de cada turno.
3. Cumprimento rigoroso do Questionário de Limite de Dias e Turnos por Dia do professor (ex.: máx. 2 dias
   quaisquer, com perfil [3, 2] turnos/dia), acoplando automaticamente turnos compartilhados!
4. Cumprimento rigoroso dos Horários Específicos Obrigatórios de cada disciplina marcada pelo gestor.

Otimização Multi-Critério (Soft Constraints):
1. Prioridade máxima pelo Ranking (1 = maior prioridade .. 150 = menor) nos horários/dias/turnos preferenciais.
2. Máxima geminação das aulas de cada professor (preferindo blocos sem quebrar no intervalo).
3. Distribuição pedagógica saudável (evitando > max_aulas_dia e aulas separadas no mesmo dia).
4. Minimização de janelas de professores (ponderado pelo Ranking) e compactação das turmas.
"""

from __future__ import annotations

from collections import defaultdict, deque
import os
import time

from ortools.sat.python import cp_model

from ceep_horario.models import (
    HorarioSlot,
    Professor,
    ResultadoGeracao,
    SugestaoConflito,
    Turma,
    TurmaDisciplina,
    Turno,
)
from ceep_horario.solver.diagnostics import (
    adicionar_restricoes_limite_dias_turnos,
    diagnosticar_inviabilidade_e_sugerir,
    pre_validar_dados,
)
from ceep_horario.solver.validator import pares_conflito_entre_turnos, validar_horario


class GeradorHorario:
    """Orquestra pré-validação, decomposição de componentes acoplados, CP-SAT e diagnóstico."""

    def __init__(self, tempo_limite_segundos: float = 12.0) -> None:
        self.tempo_limite_segundos = max(1.0, float(tempo_limite_segundos))

    def gerar(
        self,
        turnos: list[Turno],
        professores: list[Professor],
        turmas: list[Turma],
        disciplinas: list[TurmaDisciplina],
        turno_filtro_id: int | None = None,
        slots_fixos: list[HorarioSlot] | None = None,
    ) -> ResultadoGeracao:
        inicio = time.perf_counter()

        turnos_alvo = [
            t for t in turnos
            if t.ativo and t.id is not None and (turno_filtro_id is None or t.id == turno_filtro_id)
        ]
        turnos_ids = {t.id for t in turnos_alvo if t.id is not None}
        turmas_alvo = [tm for tm in turmas if tm.turno_id in turnos_ids and tm.id is not None]
        turmas_ids = {tm.id for tm in turmas_alvo if tm.id is not None}
        discs_alvo = [d for d in disciplinas if d.turma_id in turmas_ids and d.id is not None and d.aulas_semanais > 0]

        # 1. Pré-validação estrutural global
        sugestoes_pre, bloqueio_critico = pre_validar_dados(
            turnos=turnos_alvo,
            professores=professores,
            turmas=turmas_alvo,
            disciplinas=discs_alvo,
        )

        if bloqueio_critico:
            slots_parciais, nao_alocadas, sugestoes_extra = ([], [], [])
            if turnos_alvo and turmas_alvo and any(d.professor_id is not None for d in discs_alvo):
                slots_parciais, nao_alocadas, sugestoes_extra = diagnosticar_inviabilidade_e_sugerir(
                    turnos=turnos_alvo,
                    professores=professores,
                    turmas=turmas_alvo,
                    disciplinas=discs_alvo,
                    tempo_limite_segundos=min(6.0, self.tempo_limite_segundos),
                )
            _, qualidade = validar_horario(slots_parciais, turnos_alvo, professores, turmas_alvo, discs_alvo)
            qualidade.tempo_execucao_segundos = round(time.perf_counter() - inicio, 2)
            qualidade.status_solver = "BLOQUEIO_ESTRUTURAL"
            return ResultadoGeracao(
                sucesso_completo=False,
                slots=slots_parciais,
                aulas_nao_alocadas=nao_alocadas,
                sugestoes=self._deduplicar_sugestoes(sugestoes_pre + sugestoes_extra),
                qualidade=qualidade,
                mensagem=(
                    "Foram detectadas inconsistências estruturais que impedem fechar 100% do horário sem choques. "
                    "Confira as sugestões abaixo para corrigir rapidamente."
                ),
            )

        # 2. Decomposição por componentes conectados (acoplando turnos com sobreposição OU docente com limite multi-turno!)
        componentes = self._agrupar_turnos_acoplados(turnos_alvo, professores, turmas_alvo, discs_alvo)
        tempo_por_comp = max(3.0, self.tempo_limite_segundos / max(1, len(componentes)))

        todos_slots: list[HorarioSlot] = []
        todas_nao_alocadas: list[dict] = []
        todas_sugestoes: list[SugestaoConflito] = list(sugestoes_pre)
        tudo_completo = True
        status_comp_list: list[str] = []

        for comp_turnos in componentes:
            comp_t_ids = {t.id for t in comp_turnos if t.id is not None}
            comp_turmas = [tm for tm in turmas_alvo if tm.turno_id in comp_t_ids]
            if not comp_turmas:
                continue
            comp_tm_ids = {tm.id for tm in comp_turmas if tm.id is not None}
            comp_discs = [d for d in discs_alvo if d.turma_id in comp_tm_ids]
            if not comp_discs:
                continue
            comp_fixos = [sf for sf in (slots_fixos or []) if sf.turno_id in comp_t_ids]

            ok_c, slots_c, nao_c, sug_c, st_c = self._resolver_componente(
                turnos_comp=comp_turnos,
                professores=professores,
                turmas_comp=comp_turmas,
                discs_comp=comp_discs,
                slots_fixos=comp_fixos,
                tempo_limite=tempo_por_comp,
            )
            todos_slots.extend(slots_c)
            todas_nao_alocadas.extend(nao_c)
            todas_sugestoes.extend(sug_c)
            status_comp_list.append(st_c)
            if not ok_c:
                tudo_completo = False

        # 3. Verificação independente rigorosa (ZERO choques e ZERO erros permitidos!)
        erros, qualidade = validar_horario(todos_slots, turnos_alvo, professores, turmas_alvo, discs_alvo)
        qualidade.tempo_execucao_segundos = round(time.perf_counter() - inicio, 2)
        if erros:
            qualidade.avisos.extend(erros)
            tudo_completo = False

        if tudo_completo:
            qualidade.status_solver = (
                "OTIMO" if all(s == "OTIMO" for s in status_comp_list) else "VIAVEL"
            )
            if qualidade.dias_com_excesso_disciplina > 0:
                todas_sugestoes.append(
                    SugestaoConflito(
                        severidade="aviso",
                        categoria="geminacao",
                        titulo="Alguma disciplina excedeu o limite ideal de aulas no mesmo dia",
                        descricao=(
                            f"Em {qualidade.dias_com_excesso_disciplina} ocorrência(s), foi necessário concentrar "
                            "mais de 2 aulas da mesma disciplina no mesmo dia devido às restrições cadastradas."
                        ),
                        acao_recomendada="Se desejar distribuir melhor, libere mais dias de trabalho para o(s) professor(es) envolvido(s).",
                    )
                )
            status_txt = "ótimo" if qualidade.status_solver == "OTIMO" else "otimizado"
            pref_txt = (
                f" | Preferências (Ranking): {qualidade.percentual_preferencias_atendidas:.1f}%"
                if qualidade.total_aulas_com_preferencia > 0
                else ""
            )
            msg = (
                f"Horário {status_txt} gerado com ZERO choques em {qualidade.tempo_execucao_segundos:.2f}s! "
                f"Geminação: {qualidade.percentual_geminacao:.1f}% "
                f"({qualidade.pares_geminados_alcancados}/{qualidade.pares_geminados_possiveis} pares)"
                f"{pref_txt} | Janelas: {qualidade.total_janelas_professores}."
            )
            return ResultadoGeracao(
                sucesso_completo=True,
                slots=todos_slots,
                aulas_nao_alocadas=[],
                sugestoes=self._deduplicar_sugestoes(todas_sugestoes),
                qualidade=qualidade,
                mensagem=msg,
            )

        qualidade.status_solver = (
            "INVIAVEL" if "INVIAVEL" in status_comp_list else "TEMPO_EXCEDIDO"
        )
        sug_finais = self._deduplicar_sugestoes(todas_sugestoes)
        if not sug_finais:
            sug_finais.append(
                SugestaoConflito(
                    severidade="sugestao",
                    categoria="disponibilidade",
                    titulo="Amplie a disponibilidade dos professores com maior carga",
                    descricao="Não foi possível concluir o horário no tempo limite com as restrições atuais.",
                    acao_recomendada="Aumente o tempo de busca ou libere mais horários na Aba 2 (Professores).",
                )
            )
        faltantes = sum(item["aulas_faltando"] for item in todas_nao_alocadas)
        return ResultadoGeracao(
            sucesso_completo=False,
            slots=todos_slots,
            aulas_nao_alocadas=todas_nao_alocadas,
            sugestoes=sug_finais,
            qualidade=qualidade,
            mensagem=(
                f"Não foi possível completar 100% do horário sem choques ({faltantes} aula(s) pendente(s)). "
                f"Geramos o melhor horário parcial sem choques ({qualidade.total_aulas_alocadas}/{qualidade.total_aulas_esperadas} aulas) "
                "e listamos sugestões objetivas para resolver o impasse."
            ),
        )

    @staticmethod
    def _agrupar_turnos_acoplados(
        turnos: list[Turno],
        professores: list[Professor],
        turmas: list[Turma],
        disciplinas: list[TurmaDisciplina],
    ) -> list[list[Turno]]:
        """Agrupa turnos que se sobrepõem no relógio OU compartilham professor com limite rígido de dias/turnos."""
        t_map = {t.id: t for t in turnos if t.id is not None}
        profs_map = {p.id: p for p in professores if p.id is not None}
        turmas_map = {tm.id: tm for tm in turmas if tm.id is not None}

        adj: dict[int, set[int]] = {tid: set() for tid in t_map}

        # 1. Acoplamento por sobreposição de horário de relógio entre turnos
        for t1_id, _, t2_id, _ in pares_conflito_entre_turnos(turnos):
            adj[t1_id].add(t2_id)
            adj[t2_id].add(t1_id)

        # 2. Acoplamento por professor com limite rigoroso de dias/turnos atuando em múltiplos turnos!
        turnos_por_prof: dict[int, set[int]] = defaultdict(set)
        for d in disciplinas:
            if d.professor_id is None or d.professor_id not in profs_map:
                continue
            tm = turmas_map.get(d.turma_id)
            if tm and tm.turno_id in t_map:
                turnos_por_prof[d.professor_id].add(tm.turno_id)

        for p_id, tids in turnos_por_prof.items():
            prof = profs_map[p_id]
            if prof.tem_limite_dias_turnos and len(tids) > 1:
                tlist = sorted(tids)
                for i in range(len(tlist)):
                    for j in range(i + 1, len(tlist)):
                        adj[tlist[i]].add(tlist[j])
                        adj[tlist[j]].add(tlist[i])

        visitados: set[int] = set()
        grupos: list[list[Turno]] = []
        for tid in t_map:
            if tid in visitados:
                continue
            fila = deque([tid])
            visitados.add(tid)
            comp: list[Turno] = []
            while fila:
                atual = fila.popleft()
                comp.append(t_map[atual])
                for viz in adj[atual]:
                    if viz not in visitados:
                        visitados.add(viz)
                        fila.append(viz)
            grupos.append(comp)
        return grupos

    def _resolver_componente(
        self,
        turnos_comp: list[Turno],
        professores: list[Professor],
        turmas_comp: list[Turma],
        discs_comp: list[TurmaDisciplina],
        slots_fixos: list[HorarioSlot],
        tempo_limite: float,
    ) -> tuple[bool, list[HorarioSlot], list[dict], list[SugestaoConflito], str]:
        turnos_map = {t.id: t for t in turnos_comp if t.id is not None}
        profs_map = {p.id: p for p in professores if p.id is not None}
        turmas_map = {tm.id: tm for tm in turmas_comp if tm.id is not None}

        model = cp_model.CpModel()
        x: dict[tuple[int, int, int], cp_model.IntVar] = {}
        disc_vars: dict[int, list[cp_model.IntVar]] = defaultdict(list)
        disc_day_vars: dict[tuple[int, int], list[cp_model.IntVar]] = defaultdict(list)
        turma_slot_vars: dict[tuple[int, int, int, int], list[cp_model.IntVar]] = defaultdict(list)
        prof_slot_vars: dict[tuple[int, int, int, int], list[cp_model.IntVar]] = defaultdict(list)

        for d in discs_comp:
            turma = turmas_map[d.turma_id]
            turno = turnos_map[turma.turno_id]
            prof = profs_map[d.professor_id]  # type: ignore[index]
            slots_disp = prof.slots_disponiveis_no_turno(turno)
            # Restrição Rígida de Horários Específicos Obrigatórios da Disciplina!
            if d.tem_horarios_especificos:
                slots_disp = slots_disp & d.slots_especificos_validos(turno)

            for dia, aula in sorted(slots_disp):
                v = model.NewBoolVar(f"x_{d.id}_{dia}_{aula}")
                x[(d.id, dia, aula)] = v  # type: ignore[index]
                disc_vars[d.id].append(v)  # type: ignore[index]
                disc_day_vars[(d.id, dia)].append(v)  # type: ignore[index]
                turma_slot_vars[(turno.id, turma.id, dia, aula)].append(v)  # type: ignore[index]
                prof_slot_vars[(turno.id, prof.id, dia, aula)].append(v)  # type: ignore[index]

        # Restrição Rígida 1: Carga semanal exata de cada disciplina
        for d in discs_comp:
            model.Add(sum(disc_vars.get(d.id, [])) == d.aulas_semanais)  # type: ignore[arg-type]

        # Restrição Rígida 2: ZERO choque de turma
        for vars_slot in turma_slot_vars.values():
            if len(vars_slot) > 1:
                model.Add(sum(vars_slot) <= 1)

        # Restrição Rígida 3: ZERO choque de professor no mesmo turno
        for vars_slot in prof_slot_vars.values():
            if len(vars_slot) > 1:
                model.Add(sum(vars_slot) <= 1)

        # Restrição Rígida 4: ZERO choque de professor entre turnos com sobreposição de relógio
        for t1_id, a1, t2_id, a2 in pares_conflito_entre_turnos(turnos_comp):
            dias_comuns = set(turnos_map[t1_id].dias_semana) & set(turnos_map[t2_id].dias_semana)
            for p_id in profs_map:
                for dia in dias_comuns:
                    v1 = prof_slot_vars.get((t1_id, p_id, dia, a1), [])
                    v2 = prof_slot_vars.get((t2_id, p_id, dia, a2), [])
                    if v1 and v2:
                        model.Add(sum(v1) + sum(v2) <= 1)

        # Restrição Rígida 5: Questionário de Limite de Dias e Turnos por Dia de cada professor
        profs_usados_ids = {d.professor_id for d in discs_comp if d.professor_id is not None}
        adicionar_restricoes_limite_dias_turnos(
            model=model,
            professores=[profs_map[pid] for pid in profs_usados_ids if pid in profs_map],
            turnos_map=turnos_map,
            prof_slot_vars=prof_slot_vars,
            prefix="lim",
        )

        # Restrição Rígida 6: Aulas fixadas manualmente
        for sf in slots_fixos:
            if sf.fixo and (sf.disciplina_id, sf.dia, sf.aula) in x:
                model.Add(x[(sf.disciplina_id, sf.dia, sf.aula)] == 1)

        # ------------------------------------------------------------------
        # FUNÇÃO OBJETIVO MULTI-CRITÉRIO
        # ------------------------------------------------------------------
        obj_terms = []

        for d in discs_comp:
            turma = turmas_map[d.turma_id]
            turno = turnos_map[turma.turno_id]
            prof = profs_map[d.professor_id]  # type: ignore[index]
            peso_rank = prof.peso_ranking
            prefs_set = prof.slots_preferenciais_no_turno(turno)
            limite_dia = max(2, d.max_aulas_dia)

            if prefs_set:
                bonus_pref = 120 + 6 * peso_rank
                for dia, aula in prefs_set:
                    v_pref = x.get((d.id, dia, aula))  # type: ignore[arg-type]
                    if v_pref is not None:
                        obj_terms.append(bonus_pref * v_pref)

            for dia in turno.dias_semana:
                vars_dia = disc_day_vars.get((d.id, dia), [])  # type: ignore[arg-type]
                if not vars_dia:
                    continue

                max_a = turno.aulas_no_dia(dia)
                pares_dia_vars: list[cp_model.IntVar] = []

                for a in range(1, max_a):
                    v1 = x.get((d.id, dia, a))  # type: ignore[arg-type]
                    v2 = x.get((d.id, dia, a + 1))  # type: ignore[arg-type]
                    if v1 is not None and v2 is not None:
                        pv = model.NewBoolVar(f"pair_{d.id}_{dia}_{a}")
                        model.Add(pv <= v1)
                        model.Add(pv <= v2)
                        model.Add(pv >= v1 + v2 - 1)
                        pares_dia_vars.append(pv)

                        if d.priorizar_geminacao and d.aulas_semanais >= 2:
                            cruza_intervalo = turno.intervalo_apos_aula > 0 and a == turno.intervalo_apos_aula
                            peso_par = (340 if cruza_intervalo else 420) + (peso_rank // 2)
                            obj_terms.append(peso_par * pv)

                if len(vars_dia) > limite_dia:
                    exc = model.NewIntVar(0, len(vars_dia), f"exc_{d.id}_{dia}")
                    model.Add(exc >= sum(vars_dia) - limite_dia)
                    obj_terms.append(-3000 * exc)

                if len(vars_dia) >= 2:
                    split = model.NewIntVar(0, len(vars_dia), f"split_{d.id}_{dia}")
                    model.Add(split >= sum(vars_dia) - sum(pares_dia_vars) - 1)
                    obj_terms.append(-260 * split)

        # Minimização de janelas e compactação dos professores (ponderado pelo Ranking!)
        for p_id in profs_usados_ids:
            prof_obj = profs_map[p_id]
            peso_rank = prof_obj.peso_ranking
            penalidade_janela = 40 + (peso_rank // 3)
            penalidade_dia = 8 + (peso_rank // 30)

            for t_id, turno in turnos_map.items():
                for dia in turno.dias_semana:
                    max_a = turno.aulas_no_dia(dia)
                    busy: dict[int, cp_model.IntVar] = {}
                    for a in range(1, max_a + 1):
                        vlist = prof_slot_vars.get((t_id, p_id, dia, a), [])
                        if vlist:
                            b = model.NewBoolVar(f"pb_{p_id}_{t_id}_{dia}_{a}")
                            model.Add(b == sum(vlist))
                            busy[a] = b

                    if not busy:
                        continue

                    dia_ativo = model.NewBoolVar(f"pday_{p_id}_{t_id}_{dia}")
                    model.AddMaxEquality(dia_ativo, list(busy.values()))
                    obj_terms.append(-penalidade_dia * dia_ativo)

                    for a in range(1, max_a):
                        if a in busy and (a + 1) in busy:
                            p_adj = model.NewBoolVar(f"padj_{p_id}_{t_id}_{dia}_{a}")
                            model.Add(p_adj <= busy[a])
                            model.Add(p_adj <= busy[a + 1])
                            obj_terms.append((10 + peso_rank // 30) * p_adj)

                    if len(busy) >= 2 and max_a >= 3:
                        has_before: dict[int, cp_model.IntVar] = {}
                        has_after: dict[int, cp_model.IntVar] = {}
                        for a in range(1, max_a + 1):
                            hb = model.NewBoolVar(f"phb_{p_id}_{t_id}_{dia}_{a}")
                            if a == 1:
                                model.Add(hb == 0)
                            else:
                                prev_inputs = [has_before[a - 1]]
                                if (a - 1) in busy:
                                    prev_inputs.append(busy[a - 1])
                                model.AddMaxEquality(hb, prev_inputs)
                            has_before[a] = hb
                        for a in range(max_a, 0, -1):
                            ha = model.NewBoolVar(f"pha_{p_id}_{t_id}_{dia}_{a}")
                            if a == max_a:
                                model.Add(ha == 0)
                            else:
                                next_inputs = [has_after[a + 1]]
                                if (a + 1) in busy:
                                    next_inputs.append(busy[a + 1])
                                model.AddMaxEquality(ha, next_inputs)
                            has_after[a] = ha
                        for a in range(2, max_a):
                            gap = model.NewBoolVar(f"pgap_{p_id}_{t_id}_{dia}_{a}")
                            if a in busy:
                                model.Add(gap >= has_before[a] + has_after[a] - busy[a] - 1)
                            else:
                                model.Add(gap >= has_before[a] + has_after[a] - 1)
                            obj_terms.append(-penalidade_janela * gap)

        # Evitar buracos internos na grade das turmas com carga menor que a capacidade do turno
        for tm in turmas_comp:
            turno = turnos_map[tm.turno_id]
            total_tm = sum(d.aulas_semanais for d in discs_comp if d.turma_id == tm.id)
            if total_tm >= turno.total_aulas_semana():
                continue
            for dia in turno.dias_semana:
                max_a = turno.aulas_no_dia(dia)
                t_busy: dict[int, cp_model.IntVar] = {}
                for a in range(1, max_a + 1):
                    vlist = turma_slot_vars.get((turno.id, tm.id, dia, a), [])  # type: ignore[arg-type]
                    if vlist:
                        tb = model.NewBoolVar(f"tb_{tm.id}_{dia}_{a}")
                        model.Add(tb == sum(vlist))
                        t_busy[a] = tb
                if max_a >= 3 and t_busy:
                    hb_t: dict[int, cp_model.IntVar] = {}
                    ha_t: dict[int, cp_model.IntVar] = {}
                    for a in range(1, max_a + 1):
                        v_hb = model.NewBoolVar(f"thb_{tm.id}_{dia}_{a}")
                        if a == 1:
                            model.Add(v_hb == 0)
                        else:
                            inp = [hb_t[a - 1]] + ([t_busy[a - 1]] if (a - 1) in t_busy else [])
                            model.AddMaxEquality(v_hb, inp)
                        hb_t[a] = v_hb
                    for a in range(max_a, 0, -1):
                        v_ha = model.NewBoolVar(f"tha_{tm.id}_{dia}_{a}")
                        if a == max_a:
                            model.Add(v_ha == 0)
                        else:
                            inp = [ha_t[a + 1]] + ([t_busy[a + 1]] if (a + 1) in t_busy else [])
                            model.AddMaxEquality(v_ha, inp)
                        ha_t[a] = v_ha
                    for a in range(2, max_a):
                        tgap = model.NewBoolVar(f"tgap_{tm.id}_{dia}_{a}")
                        if a in t_busy:
                            model.Add(tgap >= hb_t[a] + ha_t[a] - t_busy[a] - 1)
                        else:
                            model.Add(tgap >= hb_t[a] + ha_t[a] - 1)
                        obj_terms.append(-32 * tgap)

        if obj_terms:
            model.Maximize(sum(obj_terms))

        solver = cp_model.CpSolver()
        solver.parameters.max_time_in_seconds = tempo_limite
        solver.parameters.num_search_workers = min(8, os.cpu_count() or 4)
        solver.parameters.relative_gap_limit = 0.01
        status = solver.Solve(model)

        if status in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            fixos_set = {(sf.disciplina_id, sf.dia, sf.aula) for sf in slots_fixos if sf.fixo}
            slots_gerados: list[HorarioSlot] = []
            for d in discs_comp:
                turma = turmas_map[d.turma_id]
                for (d_id, dia, aula), var in x.items():
                    if d_id == d.id and solver.Value(var) == 1:
                        slots_gerados.append(
                            HorarioSlot(
                                turno_id=turma.turno_id,
                                turma_id=d.turma_id,
                                disciplina_id=d.id,  # type: ignore[arg-type]
                                professor_id=d.professor_id,  # type: ignore[arg-type]
                                dia=dia,
                                aula=aula,
                                fixo=(d.id, dia, aula) in fixos_set,
                            )
                        )
            st_lbl = "OTIMO" if status == cp_model.OPTIMAL else "VIAVEL"
            return True, slots_gerados, [], [], st_lbl

        slots_parciais, nao_alocadas, sugestoes_diag = diagnosticar_inviabilidade_e_sugerir(
            turnos=turnos_comp,
            professores=professores,
            turmas=turmas_comp,
            disciplinas=discs_comp,
            tempo_limite_segundos=min(6.0, tempo_limite),
        )
        st_err = "INVIAVEL" if status == cp_model.INFEASIBLE else "TEMPO_EXCEDIDO"
        return False, slots_parciais, nao_alocadas, sugestoes_diag, st_err

    @staticmethod
    def _deduplicar_sugestoes(sugestoes: list[SugestaoConflito]) -> list[SugestaoConflito]:
        vistos: set[tuple[str, str]] = set()
        saida: list[SugestaoConflito] = []
        ordem_sev = {"critico": 0, "sugestao": 1, "aviso": 2}
        for s in sorted(sugestoes, key=lambda x: ordem_sev.get(x.severidade, 9)):
            chave = (s.titulo, s.acao_recomendada)
            if chave not in vistos:
                vistos.add(chave)
                saida.append(s)
        return saida
