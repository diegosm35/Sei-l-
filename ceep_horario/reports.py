"""Cálculo contábil exato e exportação do Relatório de Aulas Programadas, Normais e Aulas Extras."""

from __future__ import annotations

from collections import defaultdict
import csv
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from ceep_horario.database import Database
from ceep_horario.models import (
    ItemAulaExtra,
    ItemAulaFora,
    RelatorioCargaEscola,
    ResumoProfessorCarga,
)


COLUNAS_FORA = ["Rank", "Professor", "Turno", "Turma", "Disciplina", "Total de aulas", "Aulas fora"]


def linha_fora(item: ItemAulaFora) -> list:
    rank = "—" if item.professor_ranking is None else f"#{item.professor_ranking}"
    return [rank, item.professor_nome, item.turno_nome, item.turma_nome, item.disciplina_nome,
            item.aulas_disciplina, item.aulas_fora]


def calcular_relatorio_carga_aulas(db: Database) -> RelatorioCargaEscola:
    """Calcula a programação completa de aulas da escola: normais, extras e detalhamento exato das extras."""
    turnos_ativos = {t.id: t for t in db.list_turnos(only_active=True) if t.id is not None}
    turmas_ativas = {tm.id: tm for tm in db.list_turmas() if tm.id is not None and tm.turno_id in turnos_ativos}
    professores = db.list_professores(order_by="ranking")
    discs = [d for d in db.list_disciplinas() if d.turma_id in turmas_ativas and d.aulas_semanais > 0]

    discs_por_prof: dict[int, list] = defaultdict(list)
    total_escola = 0
    total_sem_prof = 0

    for d in discs:
        total_escola += d.aulas_semanais
        if d.professor_id is None:
            total_sem_prof += d.aulas_semanais
        else:
            discs_por_prof[d.professor_id].append(d)

    resumos_prof: list[ResumoProfessorCarga] = []
    itens_extras: list[ItemAulaExtra] = []
    total_normais = 0
    total_extras = 0

    for p in professores:
        assert p.id is not None
        # Disciplinas normais preenchem o limite primeiro; disciplinas marcadas como aula extra ficam no excedente
        discs_p = sorted(
            discs_por_prof.get(p.id, []),
            key=lambda d: (1 if d.eh_aula_extra else 0, d.id or 0),
        )
        acumulado = 0
        for d in discs_p:
            vagas_normais = max(0, p.carga_horaria - acumulado)
            normais_d = min(d.aulas_semanais, vagas_normais)
            extras_d = d.aulas_semanais - normais_d
            acumulado += d.aulas_semanais

            if extras_d > 0:
                tm = turmas_ativas[d.turma_id]
                tr = turnos_ativos[tm.turno_id]
                obs = (
                    "Disciplina integralmente em Aula Extra"
                    if extras_d == d.aulas_semanais
                    else f"{extras_d} de {d.aulas_semanais} aulas excedem o limite cadastrado ({p.carga_horaria} aulas)"
                )
                itens_extras.append(
                    ItemAulaExtra(
                        professor_id=p.id,
                        professor_nome=p.nome,
                        professor_ranking=p.ranking,
                        turma_nome=tm.nome,
                        turno_nome=tr.nome,
                        disciplina_nome=d.nome,
                        aulas_disciplina=d.aulas_semanais,
                        aulas_extras=extras_d,
                        observacao=obs,
                    )
                )

        extras_p = max(0, acumulado - p.carga_horaria)
        normais_p = acumulado - extras_p
        total_normais += normais_p
        total_extras += extras_p

        if extras_p > 0:
            status = "COM AULA EXTRA"
        elif acumulado == p.carga_horaria:
            status = "Limite atingido"
        else:
            status = "Com folga"

        resumos_prof.append(
            ResumoProfessorCarga(
                professor_id=p.id,
                professor_nome=p.nome,
                ranking=p.ranking,
                carga_cadastrada=p.carga_horaria,
                aulas_programadas=acumulado,
                aulas_normais=normais_p,
                aulas_extras=extras_p,
                saldo=p.carga_horaria - acumulado,
                status=status,
            )
        )

    # Aulas marcadas para ficar fora da programação (só listagem: os totais acima não mudam)
    profs_por_id = {p.id: p for p in professores}
    itens_fora: list[ItemAulaFora] = []
    for d in discs:
        if d.aulas_fora <= 0:
            continue
        p = profs_por_id.get(d.professor_id)
        tm = turmas_ativas[d.turma_id]
        itens_fora.append(
            ItemAulaFora(
                professor_nome=p.nome if p else "Sem professor",
                professor_ranking=p.ranking if p else None,
                turno_nome=turnos_ativos[tm.turno_id].nome,
                turma_nome=tm.nome,
                disciplina_nome=d.nome,
                aulas_disciplina=d.aulas_semanais,
                aulas_fora=min(d.aulas_fora, d.aulas_semanais),
            )
        )
    itens_fora.sort(
        key=lambda i: (i.professor_ranking is None, i.professor_ranking or 0, i.turno_nome, i.turma_nome, i.disciplina_nome)
    )

    return RelatorioCargaEscola(
        total_aulas_escola=total_escola,
        total_aulas_normais=total_normais,
        total_aulas_extras=total_extras,
        total_aulas_sem_professor=total_sem_prof,
        professores=resumos_prof,
        itens_extras=itens_extras,
        itens_fora=itens_fora,
    )


def exportar_relatorio_carga_excel(
    output_path: str | Path,
    escola_nome: str,
    rel: RelatorioCargaEscola,
) -> None:
    """Exporta relatório de aulas por professor e detalhamento de aulas extras para Excel (.xlsx)."""
    wb = Workbook()
    header_fill = PatternFill("solid", fgColor="1E3A8A")
    header_font = Font(name="Segoe UI", size=10, bold=True, color="FFFFFF")
    extra_fill = PatternFill("solid", fgColor="FEF3C7")
    thin = Side(border_style="thin", color="CBD5E1")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)

    # Aba 1: Resumo e Professores
    ws1 = wb.active
    ws1.title = "Resumo por Professor"
    ws1["A1"] = f"{escola_nome} — Relatório de Aulas Programadas e Aulas Extras"
    ws1["A1"].font = Font(name="Segoe UI", size=13, bold=True, color="1E3A8A")

    ws1["A3"] = "Total de Aulas na Escola:"
    ws1["B3"] = rel.total_aulas_escola
    ws1["C3"] = "Aulas Normais:"
    ws1["D3"] = rel.total_aulas_normais
    ws1["E3"] = "Aulas Extras:"
    ws1["F3"] = rel.total_aulas_extras
    ws1["G3"] = "Sem Professor:"
    ws1["H3"] = rel.total_aulas_sem_professor
    for col in ("A3", "C3", "E3", "G3"):
        ws1[col].font = Font(name="Segoe UI", size=10, bold=True)

    headers1 = [
        "Ranking",
        "Professor",
        "Limite Cadastrado",
        "Aulas Programadas",
        "Aulas Normais",
        "Aulas Extras",
        "Saldo",
        "Status",
    ]
    for c_idx, h in enumerate(headers1, start=1):
        c = ws1.cell(row=5, column=c_idx, value=h)
        c.fill = header_fill
        c.font = header_font
        c.alignment = Alignment(horizontal="center", vertical="center")
        c.border = border

    for r_idx, p in enumerate(rel.professores, start=6):
        vals = [
            f"#{p.ranking}",
            p.professor_nome,
            p.carga_cadastrada,
            p.aulas_programadas,
            p.aulas_normais,
            p.aulas_extras,
            p.saldo,
            p.status,
        ]
        for c_idx, v in enumerate(vals, start=1):
            cell = ws1.cell(row=r_idx, column=c_idx, value=v)
            cell.border = border
            cell.font = Font(name="Segoe UI", size=9.5, bold=(p.aulas_extras > 0 and c_idx in (6, 8)))
            if c_idx != 2:
                cell.alignment = Alignment(horizontal="center")
            if p.aulas_extras > 0:
                cell.fill = extra_fill

    for idx, w in enumerate([10, 30, 18, 18, 15, 14, 10, 18], start=1):
        ws1.column_dimensions[get_column_letter(idx)].width = w

    # Aba 2: Detalhamento de Aulas Extras
    ws2 = wb.create_sheet(title="Detalhamento Aulas Extras")
    headers2 = ["Ranking", "Professor", "Turno", "Turma", "Disciplina", "Aulas da Disciplina", "Aulas Extras", "Observação"]
    for c_idx, h in enumerate(headers2, start=1):
        c = ws2.cell(row=1, column=c_idx, value=h)
        c.fill = header_fill
        c.font = header_font
        c.alignment = Alignment(horizontal="center", vertical="center")
        c.border = border

    for r_idx, item in enumerate(rel.itens_extras, start=2):
        vals = [
            f"#{item.professor_ranking}",
            item.professor_nome,
            item.turno_nome,
            item.turma_nome,
            item.disciplina_nome,
            item.aulas_disciplina,
            item.aulas_extras,
            item.observacao,
        ]
        for c_idx, v in enumerate(vals, start=1):
            cell = ws2.cell(row=r_idx, column=c_idx, value=v)
            cell.border = border
            cell.font = Font(name="Segoe UI", size=9.5)
            if c_idx in (1, 6, 7):
                cell.alignment = Alignment(horizontal="center")

    for idx, w in enumerate([10, 28, 14, 26, 26, 18, 14, 42], start=1):
        ws2.column_dimensions[get_column_letter(idx)].width = w

    # Aba 3: Aulas fora da programação
    ws3 = wb.create_sheet(title="Fora da Programação")
    for c_idx, h in enumerate(COLUNAS_FORA, start=1):
        c = ws3.cell(row=1, column=c_idx, value=h)
        c.fill = header_fill
        c.font = header_font
        c.alignment = Alignment(horizontal="center", vertical="center")
        c.border = border
    for r_idx, item in enumerate(rel.itens_fora, start=2):
        for c_idx, v in enumerate(linha_fora(item), start=1):
            cell = ws3.cell(row=r_idx, column=c_idx, value=v)
            cell.border = border
            cell.fill = extra_fill
            cell.font = Font(name="Segoe UI", size=9.5, bold=c_idx == 7, color="B91C1C" if c_idx == 7 else "000000")
            if c_idx in (1, 6, 7):
                cell.alignment = Alignment(horizontal="center")
    for idx, w in enumerate([10, 32, 14, 28, 28, 16, 14], start=1):
        ws3.column_dimensions[get_column_letter(idx)].width = w

    wb.save(str(output_path))


def exportar_relatorio_carga_csv(output_path: str | Path, rel: RelatorioCargaEscola) -> None:
    """Exporta relatório de aulas e extras em CSV UTF-8 com BOM."""
    with Path(output_path).open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["RESUMO DA ESCOLA"])
        w.writerow(["Total de Aulas na Escola", rel.total_aulas_escola])
        w.writerow(["Aulas Normais", rel.total_aulas_normais])
        w.writerow(["Aulas Extras", rel.total_aulas_extras])
        w.writerow(["Aulas Sem Professor", rel.total_aulas_sem_professor])
        w.writerow([])
        w.writerow(["Ranking", "Professor", "Limite Cadastrado", "Programadas", "Normais", "Extras", "Saldo", "Status"])
        for p in rel.professores:
            w.writerow([
                f"#{p.ranking}",
                p.professor_nome,
                p.carga_cadastrada,
                p.aulas_programadas,
                p.aulas_normais,
                p.aulas_extras,
                p.saldo,
                p.status,
            ])
        w.writerow([])
        w.writerow(["DETALHAMENTO DE AULAS EXTRAS"])
        w.writerow(["Ranking", "Professor", "Turno", "Turma", "Disciplina", "Aulas Disciplina", "Qtd Extra", "Observacao"])
        for it in rel.itens_extras:
            w.writerow([
                f"#{it.professor_ranking}",
                it.professor_nome,
                it.turno_nome,
                it.turma_nome,
                it.disciplina_nome,
                it.aulas_disciplina,
                it.aulas_extras,
                it.observacao,
            ])
        w.writerow([])
        w.writerow(["AULAS FORA DA PROGRAMAÇÃO"])
        w.writerow(COLUNAS_FORA)
        for item in rel.itens_fora:
            w.writerow(linha_fora(item))
