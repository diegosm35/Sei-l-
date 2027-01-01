"""Exportação de horários formatados para impressão em PDF via Qt6 QPrinter."""

from __future__ import annotations

from collections import defaultdict
import html
from pathlib import Path

from PySide6.QtCore import QMarginsF
from PySide6.QtGui import QPageLayout, QPageSize, QPainter, QPdfWriter, QTextDocument

from ceep_horario.constants import DIA_NOME
from ceep_horario.models import Escola, HorarioSlot, Professor, Turma, TurmaDisciplina, Turno, COR_SEM_PROFESSOR, SEM_PROFESSOR


def _cell_style_geminada(is_gem: bool, cor: str) -> str:
    borda = cor or "#2563EB"
    bg = "#EFF6FF" if is_gem else "#FFFFFF"
    return f"border: 1px solid #475569; border-left: 4px solid {borda}; background-color: {bg}; padding: 6px; vertical-align: middle;"


def _build_turma_html(
    escola: Escola,
    turno: Turno,
    turma: Turma,
    slots_turma: list[HorarioSlot],
    profs_map: dict[int, Professor],
    discs_map: dict[int, TurmaDisciplina],
) -> str:
    grid: dict[tuple[int, int], HorarioSlot] = {(s.dia, s.aula): s for s in slots_turma}
    dias = sorted(turno.dias_semana)
    max_aulas = turno.max_aulas_dia()

    # Identifica pares geminados
    geminados: set[tuple[int, int]] = set()
    for dia in dias:
        for a in range(1, max_aulas):
            s1 = grid.get((dia, a))
            s2 = grid.get((dia, a + 1))
            if s1 and s2 and s1.disciplina_id == s2.disciplina_id:
                geminados.add((dia, a))
                geminados.add((dia, a + 1))

    cab_dias = "".join(f"<th>{html.escape(DIA_NOME[d])}</th>" for d in dias)
    linhas_html = []
    for aula in range(1, max_aulas + 1):
        ini, fim = turno.horario_texto(aula)
        h_lbl = f"<br><span class='hora'>{html.escape(ini)} - {html.escape(fim)}</span>" if ini and fim else ""
        tds = [f"<td class='col-aula'><strong>{aula}ª Aula</strong>{h_lbl}</td>"]
        for dia in dias:
            if aula > turno.aulas_no_dia(dia):
                tds.append("<td class='inativo'>—</td>")
                continue
            slot = grid.get((dia, aula))
            if not slot:
                tds.append("<td class='vazio'>Livre</td>")
            else:
                disc = discs_map.get(slot.disciplina_id)
                prof = profs_map.get(slot.professor_id)
                d_nome = html.escape(disc.nome if disc else "Disciplina")
                p_nome = html.escape(prof.nome_exibicao if prof else SEM_PROFESSOR)
                cor = prof.cor if prof else COR_SEM_PROFESSOR
                is_gem = (dia, aula) in geminados
                tds.append(
                    f"<td style='{_cell_style_geminada(is_gem, cor)}'>"
                    f"<div class='disc'>{d_nome}</div>"
                    f"<div class='prof'>{p_nome}</div>"
                    f"</td>"
                )
        linhas_html.append("<tr>" + "".join(tds) + "</tr>")

        if turno.intervalo_apos_aula > 0 and aula == turno.intervalo_apos_aula and aula < max_aulas:
            linhas_html.append(
                f"<tr class='intervalo'><td colspan='{len(dias) + 1}'>"
                f"INTERVALO / RECREIO ({turno.duracao_intervalo} min)</td></tr>"
            )

    cidade_txt = f" — {html.escape(escola.cidade)}" if escola.cidade else ""
    return f"""
    <div class='page-block'>
      <div class='header'>
        <div class='school' align='center'>{html.escape(escola.nome)}</div>
        <div class='sub' align='center'>Ano Letivo {html.escape(escola.ano_letivo)}{cidade_txt} &nbsp;|&nbsp; Turno: <strong>{html.escape(turno.nome)}</strong></div>
        <div class='title' align='center'>Horário da Turma: {html.escape(turma.nome)}{' (contraturno)' if turno.id != turma.turno_id else ''}</div>
      </div>
      <table width='100%' cellspacing='0'>
        <thead>
          <tr><th style='width: 110px;'>Aula</th>{cab_dias}</tr>
        </thead>
        <tbody>
          {''.join(linhas_html)}
        </tbody>
      </table>
      <div class='footer'>Gerado pelo aplicativo CEEP Horário • Zero Choques</div>
    </div>
    """


def _build_professor_html(
    escola: Escola,
    professor: Professor,
    turnos_map: dict[int, Turno],
    slots_prof: list[HorarioSlot],
    turmas_map: dict[int, Turma],
    discs_map: dict[int, TurmaDisciplina],
) -> str:
    por_turno: dict[int, list[HorarioSlot]] = defaultdict(list)
    for s in slots_prof:
        por_turno[s.turno_id].append(s)

    blocos_turno = []
    for t_id in sorted(por_turno.keys()):
        turno = turnos_map.get(t_id)
        if not turno:
            continue
        grid = {(s.dia, s.aula): s for s in por_turno[t_id]}
        dias = sorted(turno.dias_semana)
        max_aulas = turno.max_aulas_dia()
        cab_dias = "".join(f"<th>{html.escape(DIA_NOME[d])}</th>" for d in dias)
        linhas = []
        for aula in range(1, max_aulas + 1):
            ini, fim = turno.horario_texto(aula)
            h_lbl = f"<br><span class='hora'>{html.escape(ini)} - {html.escape(fim)}</span>" if ini and fim else ""
            tds = [f"<td class='col-aula'><strong>{aula}ª Aula</strong>{h_lbl}</td>"]
            for dia in dias:
                if aula > turno.aulas_no_dia(dia):
                    tds.append("<td class='inativo'>—</td>")
                    continue
                slot = grid.get((dia, aula))
                if not slot:
                    tds.append("<td class='vazio'>—</td>")
                else:
                    tm = turmas_map.get(slot.turma_id)
                    dc = discs_map.get(slot.disciplina_id)
                    tds.append(
                        f"<td style='{_cell_style_geminada(False, professor.cor)}'>"
                        f"<div class='disc'>{html.escape(tm.nome if tm else 'Turma')}</div>"
                        f"<div class='prof'>{html.escape(dc.nome if dc else 'Disciplina')}</div>"
                        f"</td>"
                    )
            linhas.append("<tr>" + "".join(tds) + "</tr>")
        blocos_turno.append(
            f"<h3>Turno: {html.escape(turno.nome)} ({len(por_turno[t_id])} aulas)</h3>"
            f"<table width='100%' cellspacing='0'><thead><tr><th style='width:110px;'>Aula</th>{cab_dias}</tr></thead>"
            f"<tbody>{''.join(linhas)}</tbody></table>"
        )

    cidade_txt = f" — {html.escape(escola.cidade)}" if escola.cidade else ""
    return f"""
    <div class='page-block'>
      <div class='header'>
        <div class='school' align='center'>{html.escape(escola.nome)}</div>
        <div class='sub' align='center'>Ano Letivo {html.escape(escola.ano_letivo)}{cidade_txt} &nbsp;|&nbsp; Total alocado: <strong>{len(slots_prof)} aulas/semana</strong></div>
        <div class='title' align='center'>Horário Individual do(a) Professor(a): {html.escape(professor.nome_exibicao)}</div>
      </div>
      {''.join(blocos_turno) if blocos_turno else '<p>Nenhuma aula alocada para este professor.</p>'}
      <div class='footer'>Gerado pelo aplicativo CEEP Horário • Zero Choques</div>
    </div>
    """


def _render_html_to_pdf(body_blocks: list[str], output_path: str | Path) -> None:
    css = """
    <style>
      body { font-family: 'Segoe UI', Arial, sans-serif; color: #0F172A; font-size: 12pt; }
      .page-block { page-break-after: always; }
      .page-block:last-child { page-break-after: auto; }
      .header { border-bottom: 2px solid #1E3A8A; padding-bottom: 8px; margin-bottom: 12px; }
      .school { font-size: 22pt; font-weight: 700; color: #1E3A8A; }
      .sub { font-size: 12pt; color: #475569; margin-top: 2px; }
      .title { font-size: 17pt; font-weight: 700; color: #0F172A; margin-top: 6px; }
      h3 { font-size: 13pt; color: #1E40AF; margin: 10px 0 6px 0; }
      table { width: 100%; border-collapse: collapse; margin-bottom: 10px; }
      th { background-color: #1E3A8A; color: #FFFFFF; padding: 7px 6px; text-align: center; border: 1px solid #CBD5E1; font-size: 12pt; }
      td { border: 1px solid #475569; text-align: left; }
      td.col-aula { background-color: #F1F5F9; text-align: center; padding: 6px; }
      td.vazio { text-align: center; color: #94A3B8; padding: 6px; font-style: italic; }
      td.inativo { text-align: center; background-color: #F8FAFC; color: #CBD5E1; padding: 6px; }
      tr.intervalo td { background-color: #FEF3C7; color: #92400E; font-weight: 700; text-align: center; padding: 4px; font-size: 10.5pt; }
      .hora { font-size: 9.5pt; color: #475569; }
      .disc { font-weight: 700; font-size: 12.5pt; color: #0F172A; }
      .prof { font-size: 11.5pt; color: #334155; margin-top: 2px; }
      .gem { background-color: #2563EB; color: #FFFFFF; font-size: 8pt; padding: 1px 4px; border-radius: 3px; font-weight: 700; }
      .footer { font-size: 8pt; color: #64748B; text-align: right; margin-top: 8px; }
    </style>
    """
    writer = QPdfWriter(str(output_path))
    writer.setResolution(150)
    layout = QPageLayout(
        QPageSize(QPageSize.PageSizeId.A4),
        QPageLayout.Orientation.Landscape,
        QMarginsF(10, 10, 10, 10),
        QPageLayout.Unit.Millimeter,
    )
    writer.setPageLayout(layout)
    largura, altura = writer.width(), writer.height()

    painter = QPainter(writer)
    for i, bloco in enumerate(body_blocks):
        if i:
            writer.newPage()
        doc = QTextDocument()
        doc.documentLayout().setPaintDevice(writer)
        doc.setDocumentMargin(0)
        doc.setHtml(f"<html><head><meta charset='utf-8'>{css}</head><body>{bloco}</body></html>")
        doc.setTextWidth(largura)
        # Se não couber na folha, reduz tudo por igual em vez de quebrar em duas.
        escala = min(1.0, altura / doc.size().height())
        painter.save()
        painter.translate(largura * (1 - escala) / 2, 0)
        painter.scale(escala, escala)
        doc.drawContents(painter)
        painter.restore()
    painter.end()


def exportar_pdf_completo(
    output_path: str | Path,
    escola: Escola,
    turnos: list[Turno],
    professores: list[Professor],
    turmas: list[Turma],
    disciplinas: list[TurmaDisciplina],
    slots: list[HorarioSlot],
    incluir_turmas: bool = True,
    incluir_professores: bool = True,
    turma_unica_id: int | None = None,
    professor_unico_id: int | None = None,
) -> None:
    """Gera PDF formatado em paisagem A4 com horários de turmas e/ou professores."""
    turnos_map = {t.id: t for t in turnos if t.id is not None}
    profs_map = {p.id: p for p in professores if p.id is not None}
    turmas_map = {tm.id: tm for tm in turmas if tm.id is not None}
    discs_map = {d.id: d for d in disciplinas if d.id is not None}

    blocos: list[str] = []

    if incluir_turmas:
        turmas_filtradas = [
            tm for tm in turmas
            if tm.id is not None and (turma_unica_id is None or tm.id == turma_unica_id)
        ]
        for tm in turmas_filtradas:
            for turno_id in tm.turnos_ids():
                turno = turnos_map.get(turno_id)
                slots_tm = [s for s in slots if s.turma_id == tm.id and s.turno_id == turno_id]
                # O contraturno só ganha página quando tem aula.
                if not turno or (turno_id != tm.turno_id and not slots_tm):
                    continue
                blocos.append(_build_turma_html(escola, turno, tm, slots_tm, profs_map, discs_map))

    if incluir_professores:
        profs_filtrados = [
            p for p in professores
            if p.id is not None and (professor_unico_id is None or p.id == professor_unico_id)
        ]
        for prof in profs_filtrados:
            slots_p = [s for s in slots if s.professor_id == prof.id]
            if slots_p or professor_unico_id is not None:
                blocos.append(_build_professor_html(escola, prof, turnos_map, slots_p, turmas_map, discs_map))

    if not blocos:
        blocos.append("<div class='page-block'><h2>Nenhum horário gerado para exportar.</h2></div>")

    _render_html_to_pdf(blocos, output_path)
