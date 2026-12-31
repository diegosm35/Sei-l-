"""Testes da IA de importação para múltiplos formatos: Excel tabular, Excel matriz, PDF Secretaria, PDF blocos, CSV e Gemini."""

from __future__ import annotations

import os
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from openpyxl import Workbook
import pymupdf

from ceep_horario.ai.gemini_parser import analisar_documento_gemini
from ceep_horario.ai.importer_service import aplicar_extracao_no_banco, extrair_documento_com_ia
from ceep_horario.ai.readers import ler_documento
from ceep_horario.database import Database


def _write_table_pdf(title: str, rows: list[list[str]], out_path: Path) -> None:
    """Gera um PDF real com tabela desenhada com bordas e texto selecionável (padrão Secretaria de Educação)."""
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    page.insert_text((36, 48), title, fontsize=12, fontname="helv")

    col_xs = [36, 136, 206, 316, 356, 490, 558]
    y = 74
    row_h = 26
    for row in rows:
        for idx, cell in enumerate(row):
            rect = pymupdf.Rect(col_xs[idx], y, col_xs[idx + 1], y + row_h)
            page.draw_rect(rect, color=(0.2, 0.2, 0.2), width=0.8)
            page.insert_text((col_xs[idx] + 4, y + 17), str(cell), fontsize=9, fontname="helv")
        y += row_h
    doc.save(str(out_path))
    doc.close()


def _write_lines_pdf(lines: list[str], out_path: Path) -> None:
    """Gera um PDF real com texto corrido por blocos/seções (sem linhas de grade)."""
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    y = 54
    for line in lines:
        page.insert_text((42, y), line, fontsize=10, fontname="helv")
        y += 22
    doc.save(str(out_path))
    doc.close()


def test_12_ia_importacao_excel_tabular_secretaria_com_mescladas(tmp_path: Path) -> None:
    """Planilha Excel estilo Secretaria de Educação com título no topo, células mescladas, ranking e total."""
    xlsx = tmp_path / "lotacao_secretaria.xlsx"
    wb = Workbook()
    ws = wb.active
    ws.title = "Lotacao 2026"
    ws.append(["GOVERNO DO ESTADO — SECRETARIA DA EDUCAÇÃO"])
    ws.append(["QUADRO DE DISTRIBUIÇÃO DE AULAS — CEEP"])
    ws.append([])
    ws.append(["Turma", "Turno", "Componente Curricular", "Aulas/Sem", "Docente", "Classificação"])
    ws.append(["1º Ano A - Informática", "Matutino", "Língua Portuguesa", 4, "PROF. ANA PAULA SILVA", 1])
    ws.append([None, None, "Matemática", 4, "Prof. Carlos Mendes", 2])
    ws.append([None, None, "Lógica de Programação", 4, "Diego Nascimento", 5])
    ws.append(["2º Ano B - Enfermagem", "Vespertino", "Anatomia", 4, "Juliana Ferreira", 12])
    ws.append(["TOTAL GERAL", "", "", 16, "", ""])
    ws.merge_cells("A5:A7")
    ws.merge_cells("B5:B7")
    wb.save(str(xlsx))

    db = Database(tmp_path / "db_xlsx.db")
    dados = extrair_documento_com_ia(xlsx, db.list_turnos(), usar_gemini=False)

    assert len(dados.atribuicoes) == 4
    assert len(dados.professores) == 4
    # Verifica limpeza de prefixo "PROF." e preservação do Ranking
    ana = next(p for p in dados.professores if "Ana Paula" in p.nome)
    assert ana.ranking == 1
    jul = next(p for p in dados.professores if "Juliana" in p.nome)
    assert jul.ranking == 12

    # Grava no SQLite e valida que preencheu Aba 2 e Aba 3
    resumo = aplicar_extracao_no_banco(db, dados, substituir_existentes=True)
    assert resumo["professores_criados"] == 4
    assert resumo["turmas_criadas"] == 2
    assert resumo["disciplinas_criadas"] == 4


def test_13_ia_importacao_excel_formato_matriz_cruzada(tmp_path: Path) -> None:
    """Planilha Excel onde as Turmas são colunas e as Disciplinas são linhas com 'Professor (aulas)' nas células."""
    xlsx = tmp_path / "matriz_cruzada.xlsx"
    wb = Workbook()
    ws = wb.active
    ws.title = "Matutino"
    ws.append(["Disciplina", "1º Ano A", "2º Ano A", "3º Ano A"])
    ws.append(["Matemática", "Carlos Mendes (4)", "Carlos Mendes (4)", "Roberto Alves (4)"])
    ws.append(["Português", "Ana Paula (4)", "Ana Paula (4)", "Fernanda Costa (3)"])
    ws.append(["Física", "Roberto Alves (2)", "Roberto Alves (2)", "Roberto Alves (2)"])
    wb.save(str(xlsx))

    db = Database(tmp_path / "db_mat.db")
    dados = extrair_documento_com_ia(xlsx, db.list_turnos(), usar_gemini=False)

    assert len(dados.atribuicoes) == 9
    assert len(dados.professores) == 4
    carlos = next(p for p in dados.professores if "Carlos Mendes" in p.nome)
    assert carlos.carga_horaria >= 8  # 4 + 4 somados automaticamente!


def test_14_ia_importacao_pdf_tabular_secretaria_e_pdf_blocos(tmp_path: Path) -> None:
    """Testa dois PDFs reais completamente diferentes: (A) tabular Secretaria e (B) blocos textuais livres."""
    db = Database(tmp_path / "db_pdf.db")

    # PDF A: Tabela oficial da Secretaria de Educação
    pdf_tab = tmp_path / "secretaria_tabela.pdf"
    _write_table_pdf(
        "SECRETARIA DE EDUCACAO - RELATORIO DE LOTACAO DOCENTE",
        [
            ["Turma", "Turno", "Disciplina", "CH", "Professor", "Ranking"],
            ["1o Ano A Info", "Matutino", "Algoritmos", "4", "Marcos Silva", "3"],
            ["1o Ano A Info", "Matutino", "Banco de Dados", "4", "Luciana Souza", "7"],
            ["2o Ano A Adm", "Noturno", "Contabilidade", "4", "Rafael Lima", "15"],
        ],
        pdf_tab,
    )
    dados_a = extrair_documento_com_ia(pdf_tab, db.list_turnos(), usar_gemini=False)
    assert len(dados_a.atribuicoes) == 3
    assert len(dados_a.professores) == 3
    assert any(p.nome == "Marcos Silva" and p.ranking == 3 for p in dados_a.professores)

    # PDF B: Formato narrativo por seções/blocos sem tabela
    pdf_blk = tmp_path / "relatorio_blocos.pdf"
    _write_lines_pdf(
        [
            "DISTRIBUICAO POR TURMA - CEEP",
            "Turma: 1o Ano C - Redes (Noturno)",
            "Redes de Computadores - 4 aulas - Prof. Andre Luiz",
            "Sistemas Operacionais - 4 aulas - Prof. Beatriz Rocha",
            "Seguranca da Informacao - 2 aulas - Prof. Andre Luiz",
        ],
        pdf_blk,
    )
    dados_b = extrair_documento_com_ia(pdf_blk, db.list_turnos(), usar_gemini=False)
    assert len(dados_b.atribuicoes) == 3
    andre = next(p for p in dados_b.professores if "Andre Luiz" in p.nome)
    assert andre.carga_horaria >= 6  # 4 + 2 aulas somadas!
    assert "Noturno" in andre.turnos


def test_15_ia_importacao_csv_e_gemini_structured_output(tmp_path: Path) -> None:
    """Testa CSV PT-BR (;) e valida integração oficial google-genai (gemini-4-hydrogen + Structured Output)."""
    db = Database(tmp_path / "db_csv.db")

    csv_file = tmp_path / "professores_turmas.csv"
    csv_file.write_text(
        "Turma;Turno;Disciplina;Aulas;Professor;Ranking\n"
        "1º Ano A;Matutino;Biologia;2;Patrícia Gomes;4\n"
        "1º Ano A;Matutino;Química;2;Eduardo Matos;9\n",
        encoding="latin-1",
    )
    dados_csv = extrair_documento_com_ia(csv_file, db.list_turnos(), usar_gemini=False)
    assert len(dados_csv.atribuicoes) == 2
    assert any(p.nome == "Patrícia Gomes" and p.ranking == 4 for p in dados_csv.professores)

    # Valida chamada oficial do SDK google-genai com Structured Output e PDF multimodal
    pdf_fake = tmp_path / "documento_complexo.pdf"
    _write_lines_pdf(["Quadro Irregular CEEP"], pdf_fake)
    doc = ler_documento(pdf_fake)

    fake_json = (
        '{"professores": [{"nome": "Mariana Costa", "carga_horaria": 16, "turnos": ["Matutino"], '
        '"dias": ["Seg", "Ter", "Qua"], "ranking": 2}], '
        '"atribuicoes": [{"turma": "1º Ano A", "turno": "Matutino", "disciplina": "Química Orgânica", '
        '"aulas_semanais": 4, "professor": "Mariana Costa"}], "observacoes": ["Lido via Gemini multimodal"]}'
    )
    captured_kwargs: dict = {}

    class _FakeInteractions:
        def create(self, **kwargs):
            captured_kwargs.update(kwargs)
            return SimpleNamespace(output_text=fake_json)

    class _FakeClient:
        def __init__(self, api_key: str) -> None:
            self.api_key = api_key
            self.interactions = _FakeInteractions()

    with patch("google.genai.Client", _FakeClient):
        res_gem = analisar_documento_gemini(doc, db.list_turnos(), api_key="FAKE-KEY-TEST")

    assert captured_kwargs["model"] == "gemini-4-hydrogen"
    assert captured_kwargs["response_format"]["mime_type"] == "application/json"
    assert isinstance(captured_kwargs["input"], list)
    assert captured_kwargs["input"][0]["type"] == "document"
    assert captured_kwargs["input"][0]["mime_type"] == "application/pdf"
    assert len(res_gem.professores) == 1
    assert res_gem.professores[0].nome == "Mariana Costa"
    assert res_gem.professores[0].ranking == 2
    assert len(res_gem.atribuicoes) == 1
