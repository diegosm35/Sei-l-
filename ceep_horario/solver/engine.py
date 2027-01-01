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
from dataclasses import replace
import os
import time

from ortools.sat.python import cp_model

from ceep_horario.models import (
    SEM_PROFESSOR,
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
from ceep_horario.solver.prioridade import (
    BONUS_PREFERIDO,
    PESO_GEMINADA,
    PESO_VAGO_ANTES,
    eh_prioritario,
)
from ceep_horario.solver.validator import horarios_se_sobrepoem, pares_conflito_entre_turnos, validar_horario


def turnos_da_turma(turma: Turma, disc: TurmaDisciplina, turnos_map: dict[int, Turno]) -> list[Turno]:
    """Turnos onde a disciplina pode cair. Horários obrigatórios valem só no turno principal."""
    ids = [turma.turno_id] if disc.tem_horarios_especificos else turma.turnos_ids()
    return [turnos_map[i] for i in ids if i in turnos_map]


def turnos_ligados(turno_id: int, turmas: list[Turma]) -> set[int]:
    """O turno escolhido e os que precisam ser gerados junto por causa de contraturnos."""
    ligados = {turno_id}
    mudou = True
    while mudou:
        mudou = False
        for tm in turmas:
            ids = set(tm.turnos_ids())
            if ids & ligados and not ids <= ligados:
                ligados |= ids
                mudou = True
    return ligados


def _sem_horarios_ocupados(
    professores: list[Professor],
    turnos: list[Turno],
    turnos_alvo: list[Turno],
    mantidos: list[HorarioSlot],
) -> list[Professor]:
    """Ao gerar só alguns turnos, o professor fica indisponível onde os turnos mantidos já o ocupam."""
    turnos_map = {t.id: t for t in turnos}
    ajustados: list[Professor] = []
    for prof in professores:
        dele = [s for s in mantidos if s.professor_id == prof.id and s.turno_id in turnos_map]
        if not dele:
            ajustados.append(prof)
            continue
        dias_usados = {s.dia for s in dele}
        lotado = bool(prof.max_dias_atuacao) and len(dias_usados) >= prof.max_dias_atuacao
        disponibilidade = dict(prof.disponibilidade)
        for turno in turnos_alvo:
            if turno.id not in prof.turnos_efetivos():
                continue
            livres: dict[int, list[int]] = {}
            for dia, aula in sorted(prof.slots_disponiveis_no_turno(turno)):
                if lotado and dia not in dias_usados:
                    continue
                if any(
                    s.dia == dia and horarios_se_sobrepoem(turno, aula, turnos_map[s.turno_id], s.aula)
                    for s in dele
                ):
                    continue
                livres.setdefault(dia, []).append(aula)
            disponibilidade[turno.id] = livres
        ajustados.append(replace(prof, disponibilidade=disponibilidade))
    return ajustados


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
        turno_filtro_id: int | set[int] | None = None,  # um turno, vários ou todos
        slots_fixos: list[HorarioSlot] | None = None,
        ocupados: list[HorarioSlot] | None = None,
    ) -> ResultadoGeracao:
        """Gera o horário; disciplina sem professor também entra na grade, com professor_id vazio."""
        conhecidos = {p.id for p in professores}
        ids_turnos = [t.id for t in turnos if t.id is not None]
        dias = sorted({d for t in turnos for d in t.dias_semana})
        provisorios: list[Professor] = []
        ajustadas: list[TurmaDisciplina] = []
        for d in disciplinas:
            if d.id is not None and d.aulas_programadas > 0 and d.professor_id not in conhecidos:
                provisorios.append(
                    Professor(
                        id=-d.id,
                        nome=SEM_PROFESSOR,
                        carga_horaria=d.aulas_programadas,
                        turnos_trabalho=ids_turnos,
                        dias_trabalho=dias,
                    )
                )
                d = replace(d, professor_id=-d.id)
            ajustadas.append(d)

        resultado = self._gerar(
            turnos, professores + provisorios, turmas, ajustadas, turno_filtro_id, slots_fixos, ocupados
        )

        resultado.slots = [
            replace(s, professor_id=None) if s.professor_id is not None and s.professor_id < 0 else s
            for s in resultado.slots
        ]
        nomes_turmas = {tm.id: tm.nome for tm in turmas}
        gerados = {s.disciplina_id for s in resultado.slots}
        # Disciplina toda fora da grade fica sem professor (None): não entra nesta lista.
        faltando = [d for d in ajustadas if d.id in gerados and (d.professor_id or 0) < 0]
        if faltando:
            lista = ", ".join(f"{d.nome} ({nomes_turmas.get(d.turma_id, '?')})" for d in faltando[:8])
            extra = f" e mais {len(faltando) - 8}" if len(faltando) > 8 else ""
            resultado.sugestoes.append(
                SugestaoConflito(
                    severidade="aviso",
                    categoria="cadastro",
                    titulo=f"{len(faltando)} disciplina(s) no horário sem professor",
                    descricao=f"Aparecem marcadas como '{SEM_PROFESSOR}': {lista}{extra}.",
                    acao_recomendada="Escolha o professor no Editar Horário ou na aba de Turmas e Disciplinas.",
                    entidade_tipo="disciplina",
                )
            )
        return resultado

    def _gerar(
        self,
        turnos: list[Turno],
        professores: list[Professor],
        turmas: list[Turma],
        disciplinas: list[TurmaDisciplina],
        turno_filtro_id: int | set[int] | None = None,  # um turno, vários ou todos
        slots_fixos: list[HorarioSlot] | None = None,
        ocupados: list[HorarioSlot] | None = None,
    ) -> ResultadoGeracao:
        inicio = time.perf_counter()

        if isinstance(turno_filtro_id, int):
            turno_filtro_id = {turno_filtro_id}
        filtro = None if turno_filtro_id is None else set().union(*(turnos_ligados(i, turmas) for i in turno_filtro_id))
        turnos_alvo = [
            t for t in turnos
            if t.ativo and t.id is not None and (filtro is None or t.id in filtro)
        ]
        turnos_ids = {t.id for t in turnos_alvo if t.id is not None}
        if ocupados and filtro is not None:
            mantidos = [s for s in ocupados if s.turno_id not in turnos_ids]
            professores = _sem_horarios_ocupados(professores, turnos, turnos_alvo, mantidos)
        turmas_alvo = [tm for tm in turmas if tm.turno_id in turnos_ids and tm.id is not None]
        turmas_ids = {tm.id for tm in turmas_alvo if tm.id is not None}
        discs_alvo = [d for d in disciplinas if d.turma_id in turmas_ids and d.id is not None and d.aulas_programadas > 0]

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

        # Turma com contraturno: os dois turnos precisam ser resolvidos juntos.
        for tm in turmas:
            ids = [i for i in tm.turnos_ids() if i in t_map]
            if len(ids) == 2:
                adj[ids[0]].add(ids[1])
                adj[ids[1]].add(ids[0])

        # 2. Acoplamento por professor com limite rigoroso de dias/turnos atuando em múltiplos turnos!
        turnos_por_prof: dict[int, set[int]] = defaultdict(set)
        for d in disciplinas:
            if d.professor_id is None or d.professor_id not in profs_map:
                continue
            tm = turmas_map.get(d.turma_id)
            if tm:
                turnos_por_prof[d.professor_id].update(i for i in tm.turnos_ids() if i in t_map)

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
        exigir_geminadas: bool = True,  # só vale para os professores prioritários
    ) -> tuple[bool, list[HorarioSlot], list[dict], list[SugestaoConflito], str]:
        turnos_map = {t.id: t for t in turnos_comp if t.id is not None}
        profs_map = {p.id: p for p in professores if p.id is not None}
        turmas_map = {tm.id: tm for tm in turmas_comp if tm.id is not None}

        model = cp_model.CpModel()
        x: dict[tuple[int, int, int, int], cp_model.IntVar] = {}
        disc_vars: dict[int, list[cp_model.IntVar]] = defaultdict(list)
        disc_day_vars: dict[tuple[int, int], list[cp_model.IntVar]] = defaultdict(list)
        turma_slot_vars: dict[tuple[int, int, int, int], list[cp_model.IntVar]] = defaultdict(list)
        prof_slot_vars: dict[tuple[int, int, int, int], list[cp_model.IntVar]] = defaultdict(list)
        contra_terms = []

        for d in discs_comp:
            turma = turmas_map[d.turma_id]
            prof = profs_map[d.professor_id]  # type: ignore[index]
            for turno in turnos_da_turma(turma, d, turnos_map):
                slots_disp = prof.slots_disponiveis_no_turno(turno)
                # Restrição Rígida de Horários Específicos Obrigatórios da Disciplina!
                if d.tem_horarios_especificos:
                    slots_disp = slots_disp & d.slots_especificos_validos(turno)

                for dia, aula in sorted(slots_disp):
                    v = model.NewBoolVar(f"x_{d.id}_{turno.id}_{dia}_{aula}")
                    x[(d.id, turno.id, dia, aula)] = v  # type: ignore[index]
                    disc_vars[d.id].append(v)  # type: ignore[index]
                    disc_day_vars[(d.id, dia)].append(v)  # type: ignore[index]
                    turma_slot_vars[(turno.id, turma.id, dia, aula)].append(v)  # type: ignore[index]
                    prof_slot_vars[(turno.id, prof.id, dia, aula)].append(v)  # type: ignore[index]
                    if turno.id != turma.turno_id:
                        # Contraturno só recebe o que não cabe no turno, a partir do 1º horário.
                        contra_terms.append(-(3000 + 20 * aula) * v)

        # Restrição Rígida 1: Carga semanal exata de cada disciplina
        for d in discs_comp:
            model.Add(sum(disc_vars.get(d.id, [])) == d.aulas_programadas)  # type: ignore[arg-type]

        # Restrição Rígida 2: ZERO choque de turma
        for vars_slot in turma_slot_vars.values():
            if len(vars_slot) > 1:
                model.Add(sum(vars_slot) <= 1)

        # Turma com contraturno: nunca em dois lugares ao mesmo tempo.
        for t1_id, a1, t2_id, a2 in pares_conflito_entre_turnos(turnos_comp):
            for tm in turmas_comp:
                for dia in set(turnos_map[t1_id].dias_semana) & set(turnos_map[t2_id].dias_semana):
                    v1 = turma_slot_vars.get((t1_id, tm.id, dia, a1), [])
                    v2 = turma_slot_vars.get((t2_id, tm.id, dia, a2), [])
                    if v1 and v2:
                        model.Add(sum(v1) + sum(v2) <= 1)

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
            chave_fixa = (sf.disciplina_id, sf.turno_id, sf.dia, sf.aula)
            if sf.fixo and chave_fixa in x:
                model.Add(x[chave_fixa] == 1)

        # ------------------------------------------------------------------
        # FUNÇÃO OBJETIVO MULTI-CRITÉRIO
        # ------------------------------------------------------------------
        obj_terms = list(contra_terms)

        for d in discs_comp:
            turma = turmas_map[d.turma_id]
            prof = profs_map[d.professor_id]  # type: ignore[index]
            peso_rank = prof.peso_ranking
            limite_dia = max(2, d.max_aulas_dia)
            turnos_d = turnos_da_turma(turma, d, turnos_map)
            pares_por_dia: dict[int, list[cp_model.IntVar]] = defaultdict(list)

            for turno in turnos_d:
                prefs_set = prof.slots_preferenciais_no_turno(turno)
                if prefs_set:
                    bonus_pref = 120 + 6 * peso_rank
                    if eh_prioritario(prof):
                        bonus_pref += BONUS_PREFERIDO
                    for dia, aula in prefs_set:
                        v_pref = x.get((d.id, turno.id, dia, aula))  # type: ignore[arg-type]
                        if v_pref is not None:
                            obj_terms.append(bonus_pref * v_pref)

                for dia in turno.dias_semana:
                    for a in range(1, turno.aulas_no_dia(dia)):
                        v1 = x.get((d.id, turno.id, dia, a))  # type: ignore[arg-type]
                        v2 = x.get((d.id, turno.id, dia, a + 1))  # type: ignore[arg-type]
                        if v1 is None or v2 is None:
                            continue
                        pv = model.NewBoolVar(f"pair_{d.id}_{turno.id}_{dia}_{a}")
                        model.Add(pv <= v1)
                        model.Add(pv <= v2)
                        model.Add(pv >= v1 + v2 - 1)
                        pares_por_dia[dia].append(pv)

                        if d.priorizar_geminacao and d.aulas_programadas >= 2:
                            cruza_intervalo = turno.intervalo_apos_aula > 0 and a == turno.intervalo_apos_aula
                            peso_par = (340 if cruza_intervalo else 420) + (peso_rank // 2)
                            obj_terms.append(peso_par * pv)
                        if eh_prioritario(prof):
                            obj_terms.append(PESO_GEMINADA * pv)

            if exigir_geminadas and eh_prioritario(prof) and d.aulas_programadas >= 2:
                model.Add(sum(pv for pares in pares_por_dia.values() for pv in pares) >= d.aulas_programadas // 2)

            for dia in sorted({dia for turno in turnos_d for dia in turno.dias_semana}):
                vars_dia = disc_day_vars.get((d.id, dia), [])  # type: ignore[arg-type]
                if len(vars_dia) > limite_dia:
                    exc = model.NewIntVar(0, len(vars_dia), f"exc_{d.id}_{dia}")
                    model.Add(exc >= sum(vars_dia) - limite_dia)
                    obj_terms.append(-3000 * exc)

                if len(vars_dia) >= 2:
                    split = model.NewIntVar(0, len(vars_dia), f"split_{d.id}_{dia}")
                    model.Add(split >= sum(vars_dia) - sum(pares_por_dia[dia]) - 1)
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

        # Juntar as aulas de cada professor em menos dias, sem dia vazio no meio da semana.
        # Os pesos ficam abaixo do de uma aula geminada, que continua tendo prioridade.
        for p_id in profs_usados_ids:
            peso_rank = profs_map[p_id].peso_ranking
            aulas_por_dia: dict[int, list] = defaultdict(list)
            for (_, pid, dia, _aula), vlist in prof_slot_vars.items():
                if pid == p_id:
                    aulas_por_dia[dia].extend(vlist)
            dias = sorted(aulas_por_dia)
            vem: list[cp_model.IntVar] = []
            for dia in dias:
                v = model.NewBoolVar(f"vem_{p_id}_{dia}")
                model.AddMaxEquality(v, aulas_por_dia[dia])
                vem.append(v)
                obj_terms.append(-(200 + peso_rank // 3) * v)
            for i in range(1, len(dias) - 1):
                antes = model.NewBoolVar(f"antes_{p_id}_{i}")
                depois = model.NewBoolVar(f"depois_{p_id}_{i}")
                model.AddMaxEquality(antes, vem[:i])
                model.AddMaxEquality(depois, vem[i + 1 :])
                vazio = model.NewBoolVar(f"vazio_{p_id}_{i}")
                model.Add(vazio >= antes + depois - vem[i] - 1)
                obj_terms.append(-60 * vazio)

        # Professor prioritário: o dia começa no 1º horário e segue sem janelas.
        for p_id in profs_usados_ids:
            if not eh_prioritario(profs_map[p_id]):
                continue
            for t_id, turno in turnos_map.items():
                for dia in turno.dias_semana:
                    depois: list[cp_model.IntVar] = []  # aulas dele deste horário em diante
                    for a in range(turno.aulas_no_dia(dia), 0, -1):
                        aqui = prof_slot_vars.get((t_id, p_id, dia, a), [])
                        depois.extend(aqui)
                        if not depois:
                            continue
                        vago = model.NewBoolVar(f"vago_{p_id}_{t_id}_{dia}_{a}")
                        model.AddMaxEquality(vago, depois)
                        falta = model.NewBoolVar(f"falta_{p_id}_{t_id}_{dia}_{a}")
                        model.Add(falta >= vago - sum(aqui))
                        obj_terms.append(-PESO_VAGO_ANTES * falta)

        # Evitar buracos internos na grade das turmas com carga menor que a capacidade do turno
        for tm in turmas_comp:
            turno = turnos_map[tm.turno_id]
            total_tm = sum(d.aulas_programadas for d in discs_comp if d.turma_id == tm.id)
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
            fixos_set = {(sf.disciplina_id, sf.turno_id, sf.dia, sf.aula) for sf in slots_fixos if sf.fixo}
            slots_gerados: list[HorarioSlot] = []
            for d in discs_comp:
                for (d_id, turno_id, dia, aula), var in x.items():
                    if d_id == d.id and solver.Value(var) == 1:
                        slots_gerados.append(
                            HorarioSlot(
                                turno_id=turno_id,
                                turma_id=d.turma_id,
                                disciplina_id=d.id,  # type: ignore[arg-type]
                                professor_id=d.professor_id,  # type: ignore[arg-type]
                                dia=dia,
                                aula=aula,
                                fixo=(d.id, turno_id, dia, aula) in fixos_set,
                            )
                        )
            st_lbl = "OTIMO" if status == cp_model.OPTIMAL else "VIAVEL"
            return True, slots_gerados, [], [], st_lbl

        if exigir_geminadas and any(eh_prioritario(profs_map[d.professor_id]) for d in discs_comp):  # type: ignore[index]
            # Se a exigência impede fechar o horário, tenta de novo deixando a geminação só como preferência.
            return self._resolver_componente(
                turnos_comp, professores, turmas_comp, discs_comp, slots_fixos, tempo_limite, exigir_geminadas=False
            )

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
