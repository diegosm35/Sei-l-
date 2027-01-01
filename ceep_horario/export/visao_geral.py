"""PDF da visão geral: todas as turmas (ou professores) lado a lado, uma página por dia."""

from __future__ import annotations

from html import escape
from pathlib import Path

from ceep_horario.constants import DIA_NOME
from ceep_horario.export.pdf_exporter import _render_html_to_pdf
from ceep_horario.models import Escola, HorarioSlot, Professor, Turma, TurmaDisciplina, Turno, COR_SEM_PROFESSOR

CORES_FAIXA = ["#FCD34D", "#93C5FD", "#C4B5FD", "#86EFAC"]


def abreviar(nome: str) -> str:
    """Sigla curta para caber na célula."""
    partes = [p for p in nome.replace("-", " ").split() if len(p) > 2 or p.isdigit()]
    if len(partes) >= 2:
        return "".join(p[0] for p in partes[:4]).upper()
    return nome[:4]


def nome_curto(prof: Professor | None) -> str:
    """Primeiro nome (ou apelido) do professor, para aparecer dentro da célula."""
    if prof and prof.apelido.strip():
        return prof.apelido.strip()[:12]
    partes = prof.nome.split() if prof else []
    return partes[0][:9] if partes else ""


def texto_sobre(cor: str) -> str:
    """Preto ou branco, o que se lê melhor sobre a cor."""
    r, g, b = (int(cor.lstrip("#")[i : i + 2], 16) for i in (0, 2, 4))
    return "#0F172A" if (r * 299 + g * 587 + b * 114) / 1000 > 140 else "#FFFFFF"


def exportar_pdf_visao_geral(
    output_path: str | Path,
    escola: Escola,
    turnos: list[Turno],
    professores: list[Professor],
    turmas: list[Turma],
    disciplinas: list[TurmaDisciplina],
    slots: list[HorarioSlot],
    por_professor: bool = False,
) -> None:
    profs = {p.id: p for p in professores}
    turmas_map = {tm.id: tm for tm in turmas}
    discs = {d.id: d for d in disciplinas}
    usados = {i for tm in turmas for i in tm.turnos_ids()}
    turnos_usados = [t for t in turnos if t.id in usados]
    ordem = {t.id: i for i, t in enumerate(turnos)}

    if por_professor:
        ids = {s.professor_id for s in slots if s.professor_id in profs}
        linhas = [(p.id, p.nome_exibicao) for p in sorted(profs.values(), key=lambda p: p.nome.lower()) if p.id in ids]
    else:
        linhas = [(tm.id, tm.nome) for tm in turmas]
    na_grade = {
        (s.professor_id if por_professor else s.turma_id, s.turno_id, s.dia, s.aula): s for s in slots
    }

    paginas: list[str] = []
    for dia in sorted({d for t in turnos_usados for d in t.dias_semana}):
        no_dia = [t for t in turnos_usados if t.aulas_no_dia(dia)]
        titulo = "professores" if por_professor else "turmas"
        topo = "".join(
            f"<th style='color:#0F172A' colspan='{t.aulas_no_dia(dia)}' bgcolor='{CORES_FAIXA[ordem[t.id] % len(CORES_FAIXA)]}'>"
            f"{escape(t.nome)}</th>"
            for t in no_dia
        )
        numeros = "".join(
            f"<th style='color:#0F172A' bgcolor='#F1F5F9'>{a}</th>" for t in no_dia for a in range(1, t.aulas_no_dia(dia) + 1)
        )
        corpo = []
        for dono, nome in linhas:
            celulas = []
            for t in no_dia:
                for a in range(1, t.aulas_no_dia(dia) + 1):
                    s = na_grade.get((dono, t.id, dia, a))
                    if s is None:
                        tem = por_professor or t.id in turmas_map[dono].turnos_ids()
                        celulas.append(f"<td bgcolor='{'#FFFFFF' if tem else '#E2E8F0'}'>&nbsp;</td>")
                        continue
                    disc, prof = discs.get(s.disciplina_id), profs.get(s.professor_id)
                    cor = prof.cor if prof else COR_SEM_PROFESSOR
                    if por_professor:
                        alto, baixo = abreviar(turmas_map[s.turma_id].nome), abreviar(disc.nome if disc else "?")
                    else:
                        alto = abreviar(disc.nome if disc else "?")
                        baixo = nome_curto(prof) or "SEM PROF."
                    celulas.append(
                        f"<td bgcolor='{cor}' align='center' style='color:{texto_sobre(cor)}'>"
                        f"<b>{escape(alto)}</b><br><span style='font-size:10pt'><b>{escape(baixo)}</b></span></td>"
                    )
            corpo.append(f"<tr><td bgcolor='#F1F5F9'><b>{escape(nome)}</b></td>{''.join(celulas)}</tr>")
        paginas.append(
            f"<div class='school' align='center'>{escape(escola.nome)}</div>"
            f"<div class='title' align='center'>{DIA_NOME[dia]}</div>"
            f"<div class='sub' align='center'>Ano letivo {escape(escola.ano_letivo)} · Visão geral por {titulo}</div><br>"
            "<table width='100%' cellspacing='0' cellpadding='3' border='1' "
            "style='border-collapse:collapse; border-color:#475569; font-size:10.5pt'>"
            f"<thead><tr><th rowspan='2' bgcolor='#F1F5F9'>&nbsp;</th>{topo}</tr><tr>{numeros}</tr></thead>"
            f"<tbody>{''.join(corpo)}</tbody></table>"
        )
    _render_html_to_pdf(paginas or ["<p>Nenhum horário para exportar.</p>"], output_path)
