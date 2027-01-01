"""Edição manual do horário: mover, encaixar, retirar aulas e trocar professor."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, replace

from ceep_horario.models import HorarioSlot, Professor, Turma, TurmaDisciplina, Turno
from ceep_horario.solver.validator import horarios_se_sobrepoem, validar_horario

Destino = tuple[int, int, int]  # (turno_id, dia, aula)


@dataclass
class Contexto:
    turnos: dict[int, Turno]
    professores: dict[int, Professor]
    turmas: dict[int, Turma]
    disciplinas: dict[int, TurmaDisciplina]

    def erros(self, slots: list[HorarioSlot]) -> list[str]:
        erros, _ = validar_horario(
            slots,
            list(self.turnos.values()),
            list(self.professores.values()),
            list(self.turmas.values()),
            list(self.disciplinas.values()),
        )
        return erros


def _novos_erros(antes: list[str], depois: list[str]) -> list[str]:
    """Só o que a mudança causou: problemas que já existiam não travam a edição."""
    return list((Counter(depois) - Counter(antes)).elements())


def contexto_do_banco(db) -> Contexto:
    turnos = {t.id: t for t in db.list_turnos(only_active=True)}
    turmas = {tm.id: tm for tm in db.list_turmas() if tm.turno_id in turnos}
    return Contexto(
        turnos=turnos,
        professores={p.id: p for p in db.list_professores()},
        turmas=turmas,
        disciplinas={d.id: d for d in db.list_disciplinas() if d.turma_id in turmas},
    )


Posicao = tuple[int, int, int, int]  # (turma_id, turno_id, dia, aula)


def conflitos(slots: list[HorarioSlot], ctx: Contexto) -> dict[Posicao, str]:
    """Aulas com problema de professor: em duas turmas ao mesmo tempo ou fora da disponibilidade."""
    achados: dict[Posicao, str] = {}
    por_prof_dia: dict[tuple[int, int], list[HorarioSlot]] = {}
    for s in slots:
        por_prof_dia.setdefault((s.professor_id, s.dia), []).append(s)
    for s in slots:
        prof, turno = ctx.professores.get(s.professor_id), ctx.turnos.get(s.turno_id)
        if prof is None or turno is None:
            continue
        posicao = (s.turma_id, s.turno_id, s.dia, s.aula)
        for outro in por_prof_dia[(s.professor_id, s.dia)]:
            turno_outro = ctx.turnos.get(outro.turno_id)
            if outro is s or turno_outro is None or not horarios_se_sobrepoem(turno, s.aula, turno_outro, outro.aula):
                continue
            turma = ctx.turmas.get(outro.turma_id)
            achados[posicao] = f"Choque: {prof.nome_exibicao} também está em {turma.nome if turma else 'outra turma'} nesse horário."
            break
        else:
            if not prof.esta_disponivel(s.turno_id, s.dia, s.aula):
                achados[posicao] = f"{prof.nome_exibicao} não está disponível nesse horário."
    return achados


def chave(s: HorarioSlot) -> Destino:
    return (s.turno_id, s.dia, s.aula)


def aula_da_turma(slots: list[HorarioSlot], turma_id: int, destino: Destino) -> HorarioSlot | None:
    return next((s for s in slots if s.turma_id == turma_id and chave(s) == destino), None)


def turma_usa(ctx: Contexto, turma_id: int, destino: Destino) -> bool:
    """Indica se a turma tem aula possível nesse turno/dia/horário."""
    turno_id, dia, aula = destino
    turma = ctx.turmas.get(turma_id)
    turno = ctx.turnos.get(turno_id)
    return bool(turma and turno and turno_id in turma.turnos_ids() and 1 <= aula <= turno.aulas_no_dia(dia))


def mover(
    slots: list[HorarioSlot], origem: HorarioSlot, destino: Destino, ctx: Contexto
) -> tuple[list[HorarioSlot], list[str]]:
    """Leva a aula ao destino; se a turma já tem aula lá, as duas trocam de lugar."""
    if not turma_usa(ctx, origem.turma_id, destino):
        return slots, ["A turma não tem aula nesse horário."]
    ocupante = aula_da_turma(slots, origem.turma_id, destino)
    novos = []
    for s in slots:
        if s is origem:
            s = replace(s, turno_id=destino[0], dia=destino[1], aula=destino[2])
        elif s is ocupante:
            s = replace(s, turno_id=origem.turno_id, dia=origem.dia, aula=origem.aula)
        novos.append(s)
    return novos, _novos_erros(ctx.erros(slots), ctx.erros(novos))


def encaixar(
    slots: list[HorarioSlot], disc: TurmaDisciplina, destino: Destino, ctx: Contexto, substituir: bool = False
) -> tuple[list[HorarioSlot], list[str]]:
    """Coloca na grade uma aula de fora. Com ``substituir``, quem ocupava a vaga sai da grade."""
    if not turma_usa(ctx, disc.turma_id, destino):
        return slots, ["A turma não tem aula nesse horário."]
    ocupante = aula_da_turma(slots, disc.turma_id, destino)
    if ocupante and not substituir:
        return slots, ["A turma já tem aula nesse horário."]
    if ocupante and ocupante.disciplina_id == disc.id:
        return slots, ["Essa matéria já está nesse horário."]
    novo = HorarioSlot(destino[0], disc.turma_id, disc.id, disc.professor_id, destino[1], destino[2])
    novos = [s for s in slots if s is not ocupante] + [novo]
    return novos, _novos_erros(ctx.erros(slots), ctx.erros(novos))


def pendentes(slots: list[HorarioSlot], ctx: Contexto) -> list[tuple[TurmaDisciplina, int]]:
    """Disciplinas com menos aulas na grade do que a carga semanal."""
    postas = Counter(s.disciplina_id for s in slots)
    return [
        (d, d.aulas_programadas - postas[d.id])
        for d in ctx.disciplinas.values()
        if d.turma_id in ctx.turmas and d.aulas_programadas > postas[d.id]
    ]


def trocar_professor(
    slots: list[HorarioSlot], disc_id: int, prof_id: int, ctx: Contexto
) -> tuple[list[HorarioSlot], list[str]]:
    """Troca o professor da disciplina em todas as aulas dela, sem mudar os horários."""
    disciplinas = dict(ctx.disciplinas)
    disciplinas[disc_id] = replace(disciplinas[disc_id], professor_id=prof_id)
    depois = replace(ctx, disciplinas=disciplinas)
    novos = [replace(s, professor_id=prof_id) if s.disciplina_id == disc_id else s for s in slots]
    return novos, _novos_erros(ctx.erros(slots), depois.erros(novos))
