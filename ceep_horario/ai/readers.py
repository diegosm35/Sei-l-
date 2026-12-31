"""Leitores multi-formato (PDF, Excel .xlsx/.xls, CSV, Word .docx e TXT) com tratamento de células mescladas."""

from __future__ import annotations

import csv
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class TabelaBruta:
    origem: str  # Nome da aba Excel ou "Página X" do PDF
    linhas: list[list[str]] = field(default_factory=list)


@dataclass
class ConteudoDocumento:
    caminho: Path
    extensao: str
    tabelas: list[TabelaBruta] = field(default_factory=list)
    texto_completo: str = ""
    avisos: list[str] = field(default_factory=list)


def _clean_cell(val: object) -> str:
    if val is None:
        return ""
    text = str(val).replace("\r\n", "\n").replace("\r", "\n")
    lines = [ln.strip() for ln in text.split("\n") if ln.strip()]
    return " ".join(lines).strip()


def ler_documento(path: str | Path) -> ConteudoDocumento:
    """Extrai tabelas estruturadas e texto bruto de PDF, Excel (.xlsx/.xls), CSV, DOCX ou TXT."""
    p = Path(path)
    ext = p.suffix.lower()
    if ext in (".xlsx", ".xlsm"):
        return _ler_xlsx(p)
    if ext == ".xls":
        return _ler_xls(p)
    if ext == ".pdf":
        return _ler_pdf(p)
    if ext == ".csv":
        return _ler_csv(p)
    if ext == ".docx":
        return _ler_docx(p)
    return _ler_txt(p)


def _ler_xlsx(p: Path) -> ConteudoDocumento:
    from openpyxl import load_workbook

    wb = load_workbook(filename=str(p), data_only=True)
    tabelas: list[TabelaBruta] = []
    blocos_txt: list[str] = []

    for sheet_name in wb.sheetnames:
        ws = wb[sheet_name]
        max_r = ws.max_row or 0
        max_c = ws.max_column or 0
        if max_r == 0 or max_c == 0:
            continue

        # Mapeia células mescladas para propagar o valor do topo-esquerdo a todo o intervalo
        merged_val: dict[tuple[int, int], object] = {}
        for mr in ws.merged_cells.ranges:
            top_val = ws.cell(mr.min_row, mr.min_col).value
            for r in range(mr.min_row, mr.max_row + 1):
                for c in range(mr.min_col, mr.max_col + 1):
                    merged_val[(r, c)] = top_val

        linhas: list[list[str]] = []
        blocos_txt.append(f"=== ABA: {sheet_name} ===")
        for r in range(1, max_r + 1):
            row_vals: list[str] = []
            for c in range(1, max_c + 1):
                raw = merged_val.get((r, c), ws.cell(r, c).value)
                row_vals.append(_clean_cell(raw))
            if any(row_vals):
                # Remove colunas vazias à direita
                while row_vals and not row_vals[-1]:
                    row_vals.pop()
                linhas.append(row_vals)
                blocos_txt.append(" | ".join(v for v in row_vals if v))
        if linhas:
            tabelas.append(TabelaBruta(origem=sheet_name, linhas=linhas))

    wb.close()
    return ConteudoDocumento(caminho=p, extensao=".xlsx", tabelas=tabelas, texto_completo="\n".join(blocos_txt))


def _ler_xls(p: Path) -> ConteudoDocumento:
    import xlrd

    wb = xlrd.open_workbook(str(p))
    tabelas: list[TabelaBruta] = []
    blocos_txt: list[str] = []

    for sheet in wb.sheets():
        linhas: list[list[str]] = []
        blocos_txt.append(f"=== ABA: {sheet.name} ===")
        for r in range(sheet.nrows):
            row_vals = [_clean_cell(sheet.cell_value(r, c)) for c in range(sheet.ncols)]
            if any(row_vals):
                while row_vals and not row_vals[-1]:
                    row_vals.pop()
                linhas.append(row_vals)
                blocos_txt.append(" | ".join(v for v in row_vals if v))
        if linhas:
            tabelas.append(TabelaBruta(origem=sheet.name, linhas=linhas))

    return ConteudoDocumento(caminho=p, extensao=".xls", tabelas=tabelas, texto_completo="\n".join(blocos_txt))


def _ler_pdf(p: Path) -> ConteudoDocumento:
    tabelas: list[TabelaBruta] = []
    paginas_txt: list[str] = []
    avisos: list[str] = []

    # 1. pdfplumber: excelente para tabelas com bordas e tabelas alinhadas da Secretaria de Educação
    try:
        import pdfplumber

        with pdfplumber.open(str(p)) as pdf:
            for idx, page in enumerate(pdf.pages, start=1):
                txt = page.extract_text(layout=True) or page.extract_text() or ""
                if txt.strip():
                    paginas_txt.append(f"--- Página {idx} ---\n{txt.strip()}")

                raw_tables = page.extract_tables() or []
                if not raw_tables:
                    # Tenta modo baseado em texto/alinhamento para PDFs sem linhas de grade
                    raw_tables = (
                        page.extract_tables(
                            table_settings={
                                "vertical_strategy": "text",
                                "horizontal_strategy": "text",
                                "snap_tolerance": 4,
                            }
                        )
                        or []
                    )

                for t_idx, tbl in enumerate(raw_tables, start=1):
                    linhas: list[list[str]] = []
                    for row in tbl:
                        if not row:
                            continue
                        cleaned = [_clean_cell(c) for c in row]
                        if any(cleaned):
                            linhas.append(cleaned)
                    if len(linhas) >= 2:
                        tabelas.append(TabelaBruta(origem=f"Página {idx} (Tabela {t_idx})", linhas=linhas))
    except Exception as exc:
        avisos.append(f"Aviso pdfplumber: {exc}")

    # 2. Fallback / complemento com PyMuPDF se texto ficou vazio ou curto
    texto_joined = "\n\n".join(paginas_txt).strip()
    if len(texto_joined) < 40:
        try:
            import pymupdf

            doc = pymupdf.open(str(p))
            fitz_pages = []
            for idx, page in enumerate(doc, start=1):
                t = page.get_text("text") or ""
                if t.strip():
                    fitz_pages.append(f"--- Página {idx} ---\n{t.strip()}")
            doc.close()
            if fitz_pages:
                texto_joined = "\n\n".join(fitz_pages)
        except Exception as exc:
            avisos.append(f"Aviso PyMuPDF: {exc}")

    if not texto_joined and not tabelas:
        avisos.append(
            "O PDF parece ser uma imagem digitalizada (sem texto selecionável). "
            "Configure a chave da IA Gemini para leitura visual (OCR multimodal) deste arquivo."
        )

    return ConteudoDocumento(
        caminho=p,
        extensao=".pdf",
        tabelas=tabelas,
        texto_completo=texto_joined,
        avisos=avisos,
    )


def _ler_csv(p: Path) -> ConteudoDocumento:
    raw_text = ""
    for enc in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            raw_text = p.read_text(encoding=enc)
            break
        except UnicodeDecodeError:
            continue

    sample = raw_text[:4096]
    delimiter = ";"
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=";,\t|")
        delimiter = dialect.delimiter
    except Exception:
        if sample.count(";") >= sample.count(","):
            delimiter = ";"
        else:
            delimiter = ","

    linhas: list[list[str]] = []
    for row in csv.reader(raw_text.splitlines(), delimiter=delimiter):
        cleaned = [_clean_cell(c) for c in row]
        if any(cleaned):
            linhas.append(cleaned)

    tabelas = [TabelaBruta(origem=p.name, linhas=linhas)] if linhas else []
    return ConteudoDocumento(caminho=p, extensao=".csv", tabelas=tabelas, texto_completo=raw_text)


def _ler_docx(p: Path) -> ConteudoDocumento:
    from docx import Document

    doc = Document(str(p))
    tabelas: list[TabelaBruta] = []
    partes_txt = [par.text.strip() for par in doc.paragraphs if par.text.strip()]

    for idx, tbl in enumerate(doc.tables, start=1):
        linhas: list[list[str]] = []
        for row in tbl.rows:
            cleaned = [_clean_cell(cell.text) for cell in row.cells]
            if any(cleaned):
                linhas.append(cleaned)
                partes_txt.append(" | ".join(v for v in cleaned if v))
        if linhas:
            tabelas.append(TabelaBruta(origem=f"Tabela Word {idx}", linhas=linhas))

    return ConteudoDocumento(
        caminho=p,
        extensao=".docx",
        tabelas=tabelas,
        texto_completo="\n".join(partes_txt),
    )


def _ler_txt(p: Path) -> ConteudoDocumento:
    raw_text = ""
    for enc in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            raw_text = p.read_text(encoding=enc)
            break
        except UnicodeDecodeError:
            continue
    return ConteudoDocumento(caminho=p, extensao=".txt", tabelas=[], texto_completo=raw_text)
