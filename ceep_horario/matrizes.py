"""Leitura offline (sem IA) das matrizes curriculares em PDF no modelo SUPROT/SEC-BA.

A tabela do PDF tem, para cada série (ou módulo/semestre), uma coluna SEMANAL.
Cada linha com número nessas colunas é um componente curricular.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

import pdfplumber


class ErroMatriz(ValueError):
    """O PDF não pôde ser lido como matriz curricular."""


@dataclass
class Matriz:
    curso: str
    modalidade: str
    series: list[str]
    # (componente, [aulas semanais em cada série])
    componentes: list[tuple[str, list[int]]] = field(default_factory=list)
    avisos: list[str] = field(default_factory=list)

    @property
    def nome(self) -> str:
        return f"{self.curso} ({self.modalidade})" if self.modalidade else self.curso

    def disciplinas_da_serie(self, serie: str) -> list[tuple[str, int]]:
        i = self.series.index(serie)
        return [(nome, aulas[i]) for nome, aulas in self.componentes if aulas[i] > 0]


def _norm(texto: object) -> str:
    base = unicodedata.normalize("NFKD", str(texto or ""))
    return " ".join("".join(c for c in base if not unicodedata.combining(c)).upper().split())


def _limpar(texto: object) -> str:
    # Junta linhas quebradas, inclusive palavras hifenizadas ("Afro-\nbrasileira").
    return " ".join(re.sub(r"-\n\s*", "-", str(texto or "")).split())


_PERIODO = re.compile(r"(\d)\s*[ªºA°O.]*\s*(SERIE|ANO|MODULO|SEMESTRE|ETAPA|TEMPO FORMATIVO)")
_TOTAIS = re.compile(r"^(SUB)?\W*TOTAL|TOTAL\s*(FTP|FGB|EIXO|GERAL)|^PARCIAL\b|^CARGA HORARIA")


def _numero(celula: object) -> int | None:
    texto = str(celula or "").strip()
    if texto in ("-", "–", "—"):
        return 0
    if re.fullmatch(r"\d{1,2}", texto):
        return int(texto)
    # Às vezes o nome invade a coluna no PDF e o número fica no meio do texto ("Afro-br1asileira").
    achado = re.fullmatch(r"[^\W\d][^\d]*(\d)[^\d]*", texto)
    return int(achado[1]) if achado else None


def _ler_tabelas(path: str | Path) -> tuple[list[list[str | None]], str]:
    try:
        with pdfplumber.open(str(path)) as pdf:
            linhas = [linha for pagina in pdf.pages for tabela in pagina.extract_tables() for linha in tabela]
            texto = "\n".join(pagina.extract_text() or "" for pagina in pdf.pages)
    except Exception as exc:
        raise ErroMatriz("Não foi possível abrir o PDF.") from exc
    return linhas, texto


def ler_matriz(path: str | Path) -> Matriz:
    linhas, texto = _ler_tabelas(path)

    inicio = next(
        (i for i, linha in enumerate(linhas) if sum(_norm(c) == "SEMANAL" for c in linha) >= 1), None
    )
    if inicio is None:
        raise ErroMatriz("Não encontrei a tabela com as colunas 'SEMANAL' neste PDF.")
    colunas = [i for i, c in enumerate(linhas[inicio]) if _norm(c) == "SEMANAL"]

    # Nome de cada série: rótulo mais próximo à esquerda, nas linhas de cabeçalho acima.
    series: list[str] = []
    for coluna in colunas:
        rotulo = ""
        for linha in reversed(linhas[max(0, inicio - 4) : inicio + 1]):
            for i in range(min(coluna, len(linha) - 1), max(coluna - 3, -1), -1):
                achado = _PERIODO.search(_norm(linha[i]))
                if achado:
                    tipo = {"SERIE": "ª Série", "ANO": "º Ano", "MODULO": "º Módulo", "SEMESTRE": "º Semestre"}
                    rotulo = achado[1] + tipo.get(achado[2], "ª Etapa")
                    break
            if rotulo:
                break
        series.append(rotulo or f"{len(series) + 1}ª Série")

    componentes: list[tuple[str, list[int]]] = []
    total_documento: list[int] | None = None
    bloco: list[list[int]] = []  # aulas desde o último subtotal
    for linha in linhas[inicio + 1 :]:
        if len(linha) <= colunas[-1]:
            continue
        valores = [_numero(linha[i]) for i in colunas]
        if all(v is None for v in valores):
            continue
        textos = [_limpar(c) for c in linha[: colunas[0]] if _limpar(c)]
        nome = textos[-1] if textos else ""
        aulas = [v or 0 for v in valores]
        # Há PDFs em que o subtotal vem sem a palavra "TOTAL": reconhece pela soma.
        soma_do_bloco = len(bloco) >= 5 and aulas == [sum(c) for c in zip(*bloco)]
        if not nome or soma_do_bloco or any(_TOTAIS.search(_norm(t)) for t in textos):
            bloco = []
            # O maior total da tabela é o total geral.
            if total_documento is None or sum(aulas) > sum(total_documento):
                total_documento = aulas
            continue
        if _norm(nome).startswith("ESTACAO DE APROFUNDAMENTO"):
            nome = "Estação de Aprofundamento de Saberes"
        if any(aulas):
            componentes.append((nome, aulas))
            bloco.append(aulas)

    if not componentes:
        raise ErroMatriz("Não encontrei disciplinas com aulas semanais neste PDF.")

    avisos: list[str] = []
    soma = [sum(aulas[i] for _, aulas in componentes) for i in range(len(series))]
    if total_documento and soma != total_documento:
        avisos.append(
            f"A soma lida por série ({', '.join(map(str, soma))}) difere do total do PDF "
            f"({', '.join(map(str, total_documento))}). Confira as disciplinas."
        )

    curso = ""
    achado = re.search(r"CURSO\s+T[ÉE]CNICO\s*(?:EM|:)?\s*:?\s*(.+)", texto, re.IGNORECASE)
    if achado:
        curso = re.split(r"\s+-\s*(?:CH|C\.H)|\s+CH\s*[:\d]|\s{3,}", achado[1])[0].strip(" -:")
    if not curso:
        curso = re.split(r"\s+-\s*", Path(path).stem)[0].strip()

    # O nome do arquivo é mais confiável: "PARCIAL" aparece dentro de qualquer matriz (PARCIAL FGB).
    nome_arquivo, cabecalho = _norm(Path(path).stem), _norm(texto[:600])
    modalidades = (("PROEJA", "PROEJA"), ("PROSUB", "PROSUB"), ("INTEGRAL", "Tempo Integral"), ("PARCIAL", "Tempo Parcial"))
    modalidade = next((nome for chave, nome in modalidades if chave in nome_arquivo), "") or next(
        (nome for chave, nome in modalidades if (chave if chave.startswith("PRO") else f"TEMPO {chave}") in cabecalho),
        "",
    )
    if "ALTERNANCIA" in nome_arquivo:
        modalidade = f"{modalidade} Alternância".strip()
    return Matriz(_nome_do_curso(curso), modalidade, series, componentes, avisos)


def _nome_do_curso(texto: str) -> str:
    palavras = re.sub(r"^EM\s+", "", texto.strip(), flags=re.IGNORECASE).lower().split()
    menores = {"a", "da", "das", "de", "do", "dos", "e", "em"}
    return " ".join(p if i and p in menores else p[:1].upper() + p[1:] for i, p in enumerate(palavras))
