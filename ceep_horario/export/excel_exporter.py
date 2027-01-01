"""Exportação de horários para Excel (.xlsx) e CSV."""

from __future__ import annotations

import csv
from pathlib import Path
import re

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from ceep_horario.constants import DIA_NOME
from ceep_horario.models import Escola, HorarioSlot, Professor, Turma, TurmaDisciplina, Turno, SEM_PROFESSOR


def _safe_sheet_name(name: str, existing: set[str]) -> str:
    clean = re.sub(r"[\[\]:*?/\\]", "_", name).strip() or "Planilha"
    base = clean[:28]
    cand = base
    idx = 2
    while cand in existing:
        cand = f"{base[:25]}_{idx}"
        idx += 1
    existing.add(cand)
    return cand


def exportar_excel(
    output_path: str | Path,
    escola: Escola,
    turnos: list[Turno],
    professores: list[Professor],
    turmas: list[Turma],
    disciplinas: list[TurmaDisciplina],
    slots: list[HorarioSlot],
) -> None:
    """Exporta planilha Excel (.xlsx) com abas formatadas por turma e resumo por professor."""
    wb = Workbook()
    # Remove folha padrão
    wb.remove(wb.active)

    turnos_map = {t.id: t for t in turnos if t.id is not None}
    profs_map = {p.id: p for p in professores if p.id is not None}
    turmas_map = {tm.id: tm for tm in turmas if tm.id is not None}
    discs_map = {d.id: d for d in disciplinas if d.id is not None}

    header_fill = PatternFill("solid", fgColor="1E3A8A")
    header_font = Font(name="Segoe UI", size=10, bold=True, color="FFFFFF")
    title_font = Font(name="Segoe UI", size=13, bold=True, color="1E3A8A")
    sub_font = Font(name="Segoe UI", size=10, color="475569")
    aula_fill = PatternFill("solid", fgColor="F1F5F9")
    gem_fill = PatternFill("solid", fgColor="EFF6FF")
    thin = Side(border_style="thin", color="CBD5E1")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)

    used_names: set[str] = set()

    # 1. Uma aba por Turma
    folhas = [
        (tm, turno_id)
        for tm in turmas
        for turno_id in tm.turnos_ids()
        if turno_id == tm.turno_id or any(s.turma_id == tm.id and s.turno_id == turno_id for s in slots)
    ]
    for tm, turno_id in folhas:
        turno = turnos_map.get(turno_id)
        if not turno or tm.id is None:
            continue
        contra = turno_id != tm.turno_id
        nome_folha = f"{tm.nome[:18]} contraturno" if contra else tm.nome
        ws = wb.create_sheet(title=_safe_sheet_name(nome_folha, used_names))
        dias = sorted(turno.dias_semana)
        max_aulas = turno.max_aulas_dia()

        ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=len(dias) + 1)
        ws["A1"] = f"{escola.nome} — {tm.nome} ({turno.nome})"
        ws["A1"].font = title_font

        ws.merge_cells(start_row=2, start_column=1, end_row=2, end_column=len(dias) + 1)
        ws["A2"] = f"Ano Letivo: {escola.ano_letivo} | Gerado por CEEP Horário"
        ws["A2"].font = sub_font

        ws.cell(row=4, column=1, value="Aula").fill = header_fill
        ws.cell(row=4, column=1).font = header_font
        ws.cell(row=4, column=1).alignment = Alignment(horizontal="center", vertical="center")
        ws.cell(row=4, column=1).border = border

        for c_idx, dia in enumerate(dias, start=2):
            c = ws.cell(row=4, column=c_idx, value=DIA_NOME[dia])
            c.fill = header_fill
            c.font = header_font
            c.alignment = Alignment(horizontal="center", vertical="center")
            c.border = border

        slots_tm = {(s.dia, s.aula): s for s in slots if s.turma_id == tm.id and s.turno_id == turno_id}
        gem_set: set[tuple[int, int]] = set()
        for dia in dias:
            for a in range(1, max_aulas):
                s1, s2 = slots_tm.get((dia, a)), slots_tm.get((dia, a + 1))
                if s1 and s2 and s1.disciplina_id == s2.disciplina_id:
                    gem_set.add((dia, a))
                    gem_set.add((dia, a + 1))

        for aula in range(1, max_aulas + 1):
            r = 4 + aula
            ini, fim = turno.horario_texto(aula)
            lbl = f"{aula}ª Aula\n{ini}-{fim}" if ini and fim else f"{aula}ª Aula"
            c0 = ws.cell(row=r, column=1, value=lbl)
            c0.fill = aula_fill
            c0.font = Font(name="Segoe UI", size=9, bold=True)
            c0.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
            c0.border = border
            ws.row_dimensions[r].height = 38

            for c_idx, dia in enumerate(dias, start=2):
                cell = ws.cell(row=r, column=c_idx)
                cell.border = border
                cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
                if aula > turno.aulas_no_dia(dia):
                    cell.value = "—"
                    continue
                s = slots_tm.get((dia, aula))
                if not s:
                    cell.value = "Livre"
                    cell.font = Font(name="Segoe UI", size=9, italic=True, color="94A3B8")
                else:
                    dc = discs_map.get(s.disciplina_id)
                    pr = profs_map.get(s.professor_id)
                    tag = " [GEM]" if (dia, aula) in gem_set else ""
                    cell.value = f"{dc.nome if dc else ''}{tag}\n{pr.nome_exibicao if pr else SEM_PROFESSOR}"
                    cell.font = Font(name="Segoe UI", size=9, bold=True)
                    if (dia, aula) in gem_set:
                        cell.fill = gem_fill

        ws.column_dimensions["A"].width = 16
        for c_idx in range(2, len(dias) + 2):
            ws.column_dimensions[get_column_letter(c_idx)].width = 24

    # 2. Aba consolidada de Professores
    ws_p = wb.create_sheet(title=_safe_sheet_name("Professores (Lista)", used_names))
    headers = ["Professor", "Turno", "Dia", "Aula", "Horário", "Turma", "Disciplina"]
    for c_idx, h in enumerate(headers, start=1):
        c = ws_p.cell(row=1, column=c_idx, value=h)
        c.fill = header_fill
        c.font = header_font
        c.alignment = Alignment(horizontal="center", vertical="center")
        c.border = border

    slots_ord = sorted(
        slots,
        key=lambda s: (
            profs_map[s.professor_id].nome.lower() if s.professor_id in profs_map else "",
            s.turno_id,
            s.dia,
            s.aula,
        ),
    )
    for r_idx, s in enumerate(slots_ord, start=2):
        pr = profs_map.get(s.professor_id)
        tr = turnos_map.get(s.turno_id)
        tm = turmas_map.get(s.turma_id)
        dc = discs_map.get(s.disciplina_id)
        ini, fim = tr.horario_texto(s.aula) if tr else ("", "")
        vals = [
            pr.nome_exibicao if pr else SEM_PROFESSOR,
            tr.nome if tr else "",
            DIA_NOME.get(s.dia, str(s.dia)),
            f"{s.aula}ª Aula",
            f"{ini} - {fim}" if ini and fim else "",
            tm.nome if tm else "",
            dc.nome if dc else "",
        ]
        for c_idx, val in enumerate(vals, start=1):
            c = ws_p.cell(row=r_idx, column=c_idx, value=val)
            c.font = Font(name="Segoe UI", size=9)
            c.border = border

    for c_idx, width in enumerate([26, 14, 16, 10, 15, 26, 26], start=1):
        ws_p.column_dimensions[get_column_letter(c_idx)].width = width

    wb.save(str(output_path))


def exportar_csv(
    output_path: str | Path,
    turnos: list[Turno],
    professores: list[Professor],
    turmas: list[Turma],
    disciplinas: list[TurmaDisciplina],
    slots: list[HorarioSlot],
) -> None:
    """Exporta tabela completa do horário em CSV UTF-8 com BOM (compatível com Excel PT-BR)."""
    turnos_map = {t.id: t for t in turnos if t.id is not None}
    profs_map = {p.id: p for p in professores if p.id is not None}
    turmas_map = {tm.id: tm for tm in turmas if tm.id is not None}
    discs_map = {d.id: d for d in disciplinas if d.id is not None}

    with Path(output_path).open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f, delimiter=";")
        writer.writerow(["Turno", "Turma", "Dia", "Aula", "Horario", "Disciplina", "Professor"])
        for s in sorted(slots, key=lambda x: (x.turno_id, x.turma_id, x.dia, x.aula)):
            tr = turnos_map.get(s.turno_id)
            tm = turmas_map.get(s.turma_id)
            dc = discs_map.get(s.disciplina_id)
            pr = profs_map.get(s.professor_id)
            ini, fim = tr.horario_texto(s.aula) if tr else ("", "")
            writer.writerow([
                tr.nome if tr else "",
                tm.nome if tm else "",
                DIA_NOME.get(s.dia, str(s.dia)),
                f"{s.aula}ª",
                f"{ini}-{fim}" if ini and fim else "",
                dc.nome if dc else "",
                pr.nome_exibicao if pr else SEM_PROFESSOR,
            ])
