"""IA Local Semântica e Estrutural (100% Offline) para documentos escolares de múltiplos formatos.

Reconhece automaticamente:
1. Tabelas estruturadas com cabeçalhos variados (Secretaria de Educação, lotação, distribuição de aulas).
2. Planilhas/tabelas em formato Matriz Cruzada (Turmas nas colunas × Disciplinas nas linhas).
3. PDFs / Textos organizados por seções/blocos (por Turma ou por Professor).
4. Linhas delimitadas livres (ex.: "Prof. João - Matemática - 1º A - 4 aulas - Matutino").
"""

from __future__ import annotations

from collections import defaultdict
import re
import unicodedata

from ceep_horario.ai.readers import ConteudoDocumento, TabelaBruta
from ceep_horario.ai.schemas import AtribuicaoExtraida, DadosExtraidosDocumento, ProfessorExtraido
from ceep_horario.models import Turno


def _norm(txt: str) -> str:
    s = unicodedata.normalize("NFKD", txt or "")
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    s = re.sub(r"[^a-zA-Z0-9\s/ºª°\-]", " ", s).lower()
    return re.sub(r"\s+", " ", s).strip()


def limpar_nome_professor(raw: str) -> str:
    txt = (raw or "").strip()
    txt = re.sub(
        r"^(?:prof(?:essor(?:a)?)?ª?\.?\s*[:\-]?\s+|docente\s*[:\-]\s*|dr(?:a)?\.?\s+|me\.?\s+)",
        "",
        txt,
        flags=re.IGNORECASE,
    )
    # Remove anotações finais tipo "(20h)" ou "(4 aulas)" ou "[Matutino]"
    txt = re.sub(r"\s*\(\s*\d+\s*(?:h|hs|hora|horas|a|aula|aulas)?\s*\)\s*$", "", txt, flags=re.IGNORECASE)
    txt = re.sub(r"\s*[-–]\s*\d+\s*(?:h|hs|aulas?)\s*$", "", txt, flags=re.IGNORECASE)
    txt = re.sub(r"\s+", " ", txt).strip(" -–:;|,")
    # Se estiver todo em MAIÚSCULAS, converte para Title Case elegante em PT-BR
    if txt and txt == txt.upper() and len(txt) > 3:
        preps = {"da", "de", "do", "das", "dos", "e"}
        palavras = txt.lower().split()
        txt = " ".join(w if (i > 0 and w in preps) else w.capitalize() for i, w in enumerate(palavras))
    return txt


def extrair_numero_aulas(raw: str, padrao: int | None = None) -> int | None:
    if not raw:
        return padrao
    m = re.search(r"\b(\d{1,2})\b", str(raw))
    if not m:
        return padrao
    val = int(m.group(1))
    if 1 <= val <= 60:
        return val
    return padrao


def normalizar_turno(raw: str, turnos_existentes: list[str] | None = None) -> str:
    n = _norm(raw)
    if not n:
        return ""
    if any(k in n for k in ("matutino", "manha", "manh", "mat")):
        return _match_existing("Matutino", turnos_existentes)
    if any(k in n for k in ("vespertino", "tarde", "vesp")):
        return _match_existing("Vespertino", turnos_existentes)
    if any(k in n for k in ("noturno", "noite", "not")):
        return _match_existing("Noturno", turnos_existentes)
    if any(k in n for k in ("integral", "integrado", "tempo integral")):
        return _match_existing("Integral", turnos_existentes)
    # Abreviações isoladas M / V / N
    tokens = set(re.split(r"[\s,/;+\-]+", n))
    if "m" in tokens:
        return _match_existing("Matutino", turnos_existentes)
    if "v" in tokens:
        return _match_existing("Vespertino", turnos_existentes)
    if "n" in tokens:
        return _match_existing("Noturno", turnos_existentes)
    if turnos_existentes:
        for t in turnos_existentes:
            if _norm(t) in n or n in _norm(t):
                return t
    return ""


def extrair_lista_turnos(raw: str, turnos_existentes: list[str] | None = None) -> list[str]:
    if not raw:
        return []
    achados: list[str] = []
    partes = re.split(r"[,;/+&]|\be\b", raw, flags=re.IGNORECASE)
    for parte in partes:
        t = normalizar_turno(parte, turnos_existentes)
        if t and t not in achados:
            achados.append(t)
    if not achados:
        t = normalizar_turno(raw, turnos_existentes)
        if t:
            achados.append(t)
    return achados


def extrair_lista_dias(raw: str) -> list[str]:
    n = _norm(raw)
    if not n:
        return []
    if "seg a sex" in n or "seg-sex" in n or "segunda a sexta" in n or "todos" in n:
        return ["Seg", "Ter", "Qua", "Qui", "Sex"]
    if "seg a sab" in n or "seg-sab" in n or "segunda a sabado" in n:
        return ["Seg", "Ter", "Qua", "Qui", "Sex", "Sáb"]
    mapa = [
        ("Seg", ("segunda", "seg", "2a", "2º")),
        ("Ter", ("terca", "ter", "3a", "3º")),
        ("Qua", ("quarta", "qua", "4a", "4º")),
        ("Qui", ("quinta", "qui", "5a", "5º")),
        ("Sex", ("sexta", "sex", "6a", "6º")),
        ("Sáb", ("sabado", "sab")),
        ("Dom", ("domingo", "dom")),
    ]
    encontrados: list[str] = []
    tokens = re.split(r"[\s,;:/\-]+", n)
    for sigla, chaves in mapa:
        if any(any(tok.startswith(c) for c in chaves) for tok in tokens if tok):
            if sigla not in encontrados:
                encontrados.append(sigla)
    return encontrados


def _match_existing(canonical: str, turnos_existentes: list[str] | None) -> str:
    if turnos_existentes:
        nc = _norm(canonical)
        for t in turnos_existentes:
            if _norm(t) == nc:
                return t
    return canonical


# Palavras que indicam linha de rodapé/resumo/lixo em documentos oficiais
_STOP_WORDS = {
    "total",
    "subtotal",
    "total geral",
    "soma",
    "observacao",
    "observacoes",
    "assinatura",
    "diretor",
    "diretora",
    "coordenador",
    "coordenacao",
    "secretaria",
    "pagina",
    "governo",
    "estado",
    "cnpj",
    "inep",
    "carimbo",
    "visto",
    "resumo",
}


def _eh_linha_ruido(texto: str) -> bool:
    n = _norm(texto)
    if not n or len(n) <= 1:
        return True
    if n in _STOP_WORDS:
        return True
    if any(n.startswith(sw + " ") or n.startswith(sw + ":") for sw in ("total", "subtotal", "pagina", "assinatura", "governo", "secretaria")):
        return True
    return False


# ----------------------------------------------------------------------
# CLASSIFICAÇÃO SEMÂNTICA DE CABEÇALHOS DE TABELA
# ----------------------------------------------------------------------
_COL_KEYWORDS: dict[str, tuple[str, ...]] = {
    "professor": (
        "professor",
        "professora",
        "prof",
        "docente",
        "servidor",
        "regente",
        "profissional",
        "titular",
        "educador",
        "nome do servidor",
        "nome do professor",
        "nome do docente",
    ),
    "disciplina": (
        "disciplina",
        "componente",
        "componente curricular",
        "materia",
        "unidade curricular",
        "uc",
        "area de conhecimento",
        "conteudo",
        "curso/disciplina",
    ),
    "turma": (
        "turma",
        "serie",
        "serie/turma",
        "ano/turma",
        "classe",
        "curso",
        "turma/curso",
        "agrupamento",
        "sala",
    ),
    "aulas": (
        "aulas",
        "aula",
        "qtd",
        "quant",
        "quantidade",
        "ch",
        "carga",
        "carga horaria",
        "aulas/sem",
        "aulas semanais",
        "horas",
        "h/a",
        "ha",
        "semanais",
        "n aulas",
        "num aulas",
        "numero de aulas",
    ),
    "turno": ("turno", "periodo", "turnos", "horario"),
    "dias": ("dias", "dia", "disponibilidade", "dias de trabalho", "dias letivos"),
    "ranking": ("ranking", "rank", "classificacao", "class", "posicao", "prioridade", "colocacao", "ordem"),
}


def _classificar_coluna(header_cell: str) -> str | None:
    n = _norm(header_cell)
    if not n:
        return None
    # Checa correspondência exata primeiro
    for role, keys in _COL_KEYWORDS.items():
        if n in keys:
            return role
    # Checa substring/token
    for role, keys in _COL_KEYWORDS.items():
        for k in keys:
            if len(k) >= 3 and (k in n or n.startswith(k)):
                # Evita confundir "nome da turma" com professor
                if role == "professor" and ("turma" in n or "disciplina" in n or "escola" in n):
                    continue
                if role == "aulas" and ("dia" in n and "aula" not in n):
                    continue
                return role
    if n == "nome":
        return "professor"
    return None


def _detectar_turma_no_titulo(texto: str, turnos_existentes: list[str]) -> tuple[str, str]:
    """Extrai (turma, turno) de um título de aba ou cabeçalho de seção, ex.: 'TURMA: 1º Ano A - Info (Matutino)'."""
    turno = normalizar_turno(texto, turnos_existentes)
    m = re.search(
        r"(?:turma|s[eé]rie(?:\s*/\s*turma)?|classe)\s*[:\-]\s*(.+)",
        texto,
        flags=re.IGNORECASE,
    )
    if m:
        cand = m.group(1).strip()
        cand = re.sub(r"\s*[\(\-–|]\s*(?:turno\s*[:\-]?\s*)?(?:matutino|vespertino|noturno|integral|manh[aã]|tarde|noite)\)?\s*$", "", cand, flags=re.IGNORECASE).strip(" -–:|()")
        return cand, turno
    # Padrão direto de série/turma (ex.: "1º Ano A - Informática", "2ª Série B", "3º EM A", "Subsequente Redes")
    if re.search(r"\b(?:[1-9][ºª°]|\bsubsequente\b|\bmodulo\b|\bm[oó]dulo\b|\bturma\b)", texto, flags=re.IGNORECASE):
        if len(texto.strip()) <= 65 and not _eh_linha_ruido(texto):
            cand = re.sub(r"\s*[\(\-–|]\s*(?:matutino|vespertino|noturno|integral)\)?\s*$", "", texto, flags=re.IGNORECASE).strip(" -–:|()")
            return cand, turno
    return "", turno


def _parece_nome_turma(texto: str) -> bool:
    if not texto or len(texto) > 60 or _eh_linha_ruido(texto):
        return False
    return bool(
        re.search(
            r"(?:\b[1-9]\s*[ºª°]\s*(?:ano|s[eé]rie|em|ef|t[eé]c|[a-f]\b)|\bturma\b|\bsubsequente\b|\bm[oó]dulo\s*[1-9iIvV])",
            texto,
            flags=re.IGNORECASE,
        )
    )


# ----------------------------------------------------------------------
# ESTRATÉGIA 1: TABELAS ESTRUTURADAS
# ----------------------------------------------------------------------
def _extrair_de_tabela_estruturada(
    tabela: TabelaBruta,
    turnos_existentes: list[str],
) -> tuple[list[ProfessorExtraido], list[AtribuicaoExtraida]]:
    linhas = tabela.linhas
    if len(linhas) < 2:
        return [], []

    # Procura cabeçalho nas primeiras 15 linhas
    header_idx = -1
    col_map: dict[str, int] = {}
    contexto_turma, contexto_turno = _detectar_turma_no_titulo(tabela.origem, turnos_existentes)

    for r_idx in range(min(15, len(linhas))):
        row = linhas[r_idx]
        found: dict[str, int] = {}
        for c_idx, cell in enumerate(row):
            role = _classificar_coluna(cell)
            if role and role not in found:
                found[role] = c_idx
        # Cabeçalho válido precisa ter pelo menos 2 papéis semânticos reconhecidos
        if len(found) >= 2 and (
            "professor" in found or "disciplina" in found or "turma" in found
        ):
            header_idx = r_idx
            col_map = found
            break
        # Enquanto não acha o cabeçalho, procura contexto de Turma / Turno nas linhas de título acima
        linha_junta = " ".join(c for c in row if c)
        t_ctx, tr_ctx = _detectar_turma_no_titulo(linha_junta, turnos_existentes)
        if t_ctx:
            contexto_turma = t_ctx
        if tr_ctx:
            contexto_turno = tr_ctx

    if header_idx < 0:
        return [], []

    profs: list[ProfessorExtraido] = []
    atribs: list[AtribuicaoExtraida] = []

    last_turma = contexto_turma
    last_turno = contexto_turno
    last_prof = ""

    for row in linhas[header_idx + 1 :]:
        if not any(row):
            continue
        non_empty = [c for c in row if c]
        if len(non_empty) == 1:
            # Pode ser subtítulo de nova turma/turno ou rodapé
            if _eh_linha_ruido(non_empty[0]):
                continue
            t_sub, tr_sub = _detectar_turma_no_titulo(non_empty[0], turnos_existentes)
            if t_sub:
                last_turma = t_sub
            if tr_sub:
                last_turno = tr_sub
            continue

        def get_col(role: str) -> str:
            idx = col_map.get(role)
            if idx is None or idx >= len(row):
                return ""
            return row[idx].strip()

        raw_prof = get_col("professor")
        raw_disc = get_col("disciplina")
        raw_turma = get_col("turma")
        raw_aulas = get_col("aulas")
        raw_turno = get_col("turno")
        raw_dias = get_col("dias")
        raw_rank = get_col("ranking")

        # Ignora linhas de resumo/total ou cabeçalhos repetidos entre páginas de PDF (correspondência EXATA!)
        if any(_eh_linha_ruido(v) for v in (raw_prof, raw_disc, raw_turma) if v):
            if _eh_linha_ruido(raw_prof or raw_disc or raw_turma):
                continue
        if _norm(raw_prof) in _COL_KEYWORDS["professor"] or _norm(raw_disc) in _COL_KEYWORDS["disciplina"]:
            continue

        turma_val = raw_turma or last_turma
        if raw_turma:
            last_turma = raw_turma
        turno_val = normalizar_turno(raw_turno, turnos_existentes) if raw_turno else last_turno
        if turno_val:
            last_turno = turno_val
        turnos_lista = extrair_lista_turnos(raw_turno, turnos_existentes) if raw_turno else ([turno_val] if turno_val else [])

        prof_clean = limpar_nome_professor(raw_prof) if raw_prof else ""
        if prof_clean:
            last_prof = prof_clean
        elif "professor" in col_map and raw_disc and last_prof:
            # Em relatórios agrupados por professor, células abaixo podem vir vazias
            prof_clean = last_prof

        aulas_val = extrair_numero_aulas(raw_aulas)
        rank_val = extrair_numero_aulas(raw_rank)
        if rank_val is not None and not (1 <= rank_val <= 150):
            rank_val = None
        dias_lista = extrair_lista_dias(raw_dias)

        # Caso 1: Tabela de atribuições (tem Disciplina e Turma)
        if raw_disc and turma_val:
            atribs.append(
                AtribuicaoExtraida(
                    turma=turma_val,
                    turno=turno_val,
                    disciplina=raw_disc,
                    aulas_semanais=aulas_val or 2,
                    professor=prof_clean,
                )
            )
            if prof_clean:
                profs.append(
                    ProfessorExtraido(
                        nome=prof_clean,
                        carga_horaria=aulas_val or 2,
                        turnos=turnos_lista,
                        dias=dias_lista,
                        ranking=rank_val,
                    )
                )
        # Caso 2: Tabela exclusiva de professores (Nome, CH/Aulas, Turno, Dias, Ranking)
        elif prof_clean and "disciplina" not in col_map:
            profs.append(
                ProfessorExtraido(
                    nome=prof_clean,
                    carga_horaria=aulas_val or 20,
                    turnos=turnos_lista,
                    dias=dias_lista,
                    ranking=rank_val,
                )
            )

    return profs, atribs


# ----------------------------------------------------------------------
# ESTRATÉGIA 2: PLANILHA EM FORMATO MATRIZ (TURMAS NAS COLUNAS)
# ----------------------------------------------------------------------
def _extrair_de_matriz_cruzada(
    tabela: TabelaBruta,
    turnos_existentes: list[str],
) -> tuple[list[ProfessorExtraido], list[AtribuicaoExtraida]]:
    linhas = tabela.linhas
    if len(linhas) < 2:
        return [], []

    turno_aba = normalizar_turno(tabela.origem, turnos_existentes)
    header_idx = -1
    turma_cols: dict[int, tuple[str, str]] = {}
    disc_col = 0
    aulas_col: int | None = None

    for r_idx in range(min(8, len(linhas))):
        row = linhas[r_idx]
        if len(row) < 3:
            continue
        candidatas: dict[int, tuple[str, str]] = {}
        d_col = 0
        a_col: int | None = None
        for c_idx, cell in enumerate(row):
            role = _classificar_coluna(cell)
            if role == "disciplina":
                d_col = c_idx
            elif role == "aulas":
                a_col = c_idx
            elif _parece_nome_turma(cell):
                t_nome, tr = _detectar_turma_no_titulo(cell, turnos_existentes)
                candidatas[c_idx] = (t_nome or cell.strip(), tr or turno_aba)
        if len(candidatas) >= 2:
            header_idx = r_idx
            turma_cols = candidatas
            disc_col = d_col
            aulas_col = a_col
            break

    if header_idx < 0:
        return [], []

    profs: list[ProfessorExtraido] = []
    atribs: list[AtribuicaoExtraida] = []

    for row in linhas[header_idx + 1 :]:
        if disc_col >= len(row):
            continue
        disc = row[disc_col].strip()
        if not disc or _eh_linha_ruido(disc):
            continue
        aulas_padrao = extrair_numero_aulas(row[aulas_col]) if (aulas_col is not None and aulas_col < len(row)) else None

        for c_idx, (turma_nome, turno_nome) in turma_cols.items():
            if c_idx >= len(row):
                continue
            celula = row[c_idx].strip()
            if not celula or celula in ("-", "—", "0", "x", "X"):
                continue
            aulas_cell = extrair_numero_aulas(celula, padrao=aulas_padrao or 2)
            prof_nome = limpar_nome_professor(celula)
            # Se a célula continha apenas um número (ex.: "4"), não é nome de professor
            if re.fullmatch(r"\d+", prof_nome):
                prof_nome = ""
            atribs.append(
                AtribuicaoExtraida(
                    turma=turma_nome,
                    turno=turno_nome,
                    disciplina=disc,
                    aulas_semanais=aulas_cell or 2,
                    professor=prof_nome,
                )
            )
            if prof_nome:
                profs.append(
                    ProfessorExtraido(
                        nome=prof_nome,
                        carga_horaria=aulas_cell or 2,
                        turnos=[turno_nome] if turno_nome else [],
                    )
                )
    return profs, atribs


# ----------------------------------------------------------------------
# ESTRATÉGIA 3: TEXTO LIVRE / BLOCOS POR SEÇÃO (PDFs SEM TABELA)
# ----------------------------------------------------------------------
def _extrair_de_texto_blocos(
    texto: str,
    turnos_existentes: list[str],
) -> tuple[list[ProfessorExtraido], list[AtribuicaoExtraida]]:
    if not texto.strip():
        return [], []

    profs: list[ProfessorExtraido] = []
    atribs: list[AtribuicaoExtraida] = []

    turma_atual = ""
    turno_atual = ""
    prof_atual = ""

    for raw_line in texto.splitlines():
        line = re.sub(r"\s+", " ", raw_line).strip()
        if not line or line.startswith("--- Página") or line.startswith("===") or _eh_linha_ruido(line):
            continue

        # Detecta cabeçalho de Turno
        m_tr = re.match(r"^turno\s*[:\-]\s*(.+)$", line, flags=re.IGNORECASE)
        if m_tr:
            t_det = normalizar_turno(m_tr.group(1), turnos_existentes)
            if t_det:
                turno_atual = t_det
            continue

        # Detecta cabeçalho de Turma
        m_tm = re.match(r"^(?:turma|s[eé]rie(?:\s*/\s*turma)?)\s*[:\-]\s*(.+)$", line, flags=re.IGNORECASE)
        if m_tm:
            t_nome, tr_det = _detectar_turma_no_titulo(line, turnos_existentes)
            if t_nome:
                turma_atual = t_nome
                prof_atual = ""
            if tr_det:
                turno_atual = tr_det
            continue

        # Detecta cabeçalho de Professor (ex.: "Professor: Carlos Mendes | 20 aulas | Ranking 2 | Matutino")
        m_pr = re.match(r"^(?:prof(?:essor(?:a)?)?|docente)\s*[:\-]\s*(.+)$", line, flags=re.IGNORECASE)
        if m_pr:
            resto = m_pr.group(1).strip()
            partes = [p.strip() for p in re.split(r"[|;]|(?:\s+[-–]\s+)", resto) if p.strip()]
            nome_p = limpar_nome_professor(partes[0]) if partes else ""
            if nome_p:
                prof_atual = nome_p
                ch = None
                rank = None
                turnos_p: list[str] = []
                dias_p: list[str] = []
                for p in partes[1:]:
                    np = _norm(p)
                    if any(k in np for k in ("rank", "classif", "posic", "priorid")) or p.startswith("#"):
                        rk = extrair_numero_aulas(p)
                        if rk and 1 <= rk <= 150:
                            rank = rk
                    elif any(k in np for k in ("aula", "ch", "hora", "h/a")) or re.fullmatch(r"\d{1,2}h?", np):
                        ch = extrair_numero_aulas(p)
                    else:
                        trs = extrair_lista_turnos(p, turnos_existentes)
                        if trs:
                            turnos_p.extend(t for t in trs if t not in turnos_p)
                        ds = extrair_lista_dias(p)
                        if ds:
                            dias_p.extend(d for d in ds if d not in dias_p)
                if not turnos_p and turno_atual:
                    turnos_p = [turno_atual]
                profs.append(
                    ProfessorExtraido(
                        nome=nome_p,
                        carga_horaria=ch or 20,
                        turnos=turnos_p,
                        dias=dias_p,
                        ranking=rank,
                    )
                )
            continue

        # Dentro de bloco de Turma: "Matemática - 4 aulas - Prof. Carlos Mendes" ou "Matemática (4h): Carlos Mendes"
        if turma_atual:
            m_disc = re.match(
                r"^[•\-\*\d\.\)\s]*([A-Za-zÀ-ÿ][^|;\-–\(\):]{2,55}?)\s*"
                r"(?:[\(\-\–:|;]\s*(\d{1,2})\s*(?:aulas?|h/a|h|hs)?\s*\)?)?\s*"
                r"(?:[\-\–:|;]\s*(?:prof(?:essor(?:a)?)?\.?\s*)?([A-Za-zÀ-ÿ][^|;\(\)\d]{2,55}))?"
                r"(?:\s*[\(\-\–:|;]\s*(\d{1,2})\s*(?:aulas?|h/a|h|hs)?\s*\)?)?$",
                line,
                flags=re.IGNORECASE,
            )
            if m_disc:
                d_nome = m_disc.group(1).strip(" -–:;|•*")
                a1 = m_disc.group(2)
                p_raw = m_disc.group(3) or ""
                a2 = m_disc.group(4)
                aulas = int(a1) if a1 else (int(a2) if a2 else None)
                if d_nome and (aulas is not None or p_raw):
                    p_clean = limpar_nome_professor(p_raw) if p_raw else ""
                    atribs.append(
                        AtribuicaoExtraida(
                            turma=turma_atual,
                            turno=turno_atual,
                            disciplina=d_nome,
                            aulas_semanais=aulas or 2,
                            professor=p_clean,
                        )
                    )
                    if p_clean:
                        profs.append(
                            ProfessorExtraido(
                                nome=p_clean,
                                carga_horaria=aulas or 2,
                                turnos=[turno_atual] if turno_atual else [],
                            )
                        )
                    continue

        # Dentro de bloco de Professor: "1º Ano A | Matemática | 4 aulas | Matutino"
        if prof_atual:
            partes = [p.strip() for p in re.split(r"[|;]|(?:\s+[-–]\s+)", line) if p.strip()]
            if len(partes) >= 2:
                tm_cand = partes[0].lstrip("•-*0123456789.) ")
                disc_cand = partes[1]
                aulas_c = None
                tr_c = turno_atual
                for extra in partes[2:]:
                    if aulas_c is None and re.search(r"\d", extra):
                        aulas_c = extrair_numero_aulas(extra)
                    t_try = normalizar_turno(extra, turnos_existentes)
                    if t_try:
                        tr_c = t_try
                if _parece_nome_turma(tm_cand) and disc_cand and not _eh_linha_ruido(disc_cand):
                    atribs.append(
                        AtribuicaoExtraida(
                            turma=tm_cand,
                            turno=tr_c,
                            disciplina=disc_cand,
                            aulas_semanais=aulas_c or 2,
                            professor=prof_atual,
                        )
                    )
                    continue

    return profs, atribs


# ----------------------------------------------------------------------
# RECONCILIAÇÃO E CONSOLIDAÇÃO FINAL
# ----------------------------------------------------------------------
def reconciliar_extracao(
    profs_brutos: list[ProfessorExtraido],
    atribs_brutas: list[AtribuicaoExtraida],
    turnos_existentes: list[str],
    motor_usado: str,
    observacoes: list[str] | None = None,
) -> DadosExtraidosDocumento:
    """Normaliza, deduplica professores/atribuições e calcula cargas horárias consistentes."""
    obs = list(observacoes or [])

    # 1. Deduplica atribuições por (turma_norm, disciplina_norm)
    atribs_map: dict[tuple[str, str], AtribuicaoExtraida] = {}
    soma_aulas_prof: dict[str, int] = defaultdict(int)
    turnos_prof_inferidos: dict[str, list[str]] = defaultdict(list)
    nomes_canonicos_prof: dict[str, str] = {}

    for a in atribs_brutas:
        tm = re.sub(r"\s+", " ", (a.turma or "").strip())
        dc = re.sub(r"\s+", " ", (a.disciplina or "").strip())
        if not tm or not dc or _eh_linha_ruido(tm) or _eh_linha_ruido(dc):
            continue
        tr = normalizar_turno(a.turno, turnos_existentes) if a.turno else ""
        if not tr and turnos_existentes:
            tr = turnos_existentes[0]
        pr = limpar_nome_professor(a.professor)
        aulas = max(1, min(20, int(a.aulas_semanais or 2)))

        if pr:
            pk = _norm(pr)
            if pk not in nomes_canonicos_prof or len(pr) > len(nomes_canonicos_prof[pk]):
                nomes_canonicos_prof[pk] = pr
            pr = nomes_canonicos_prof[pk]

        chave = (_norm(tm), _norm(dc))
        if chave not in atribs_map:
            atribs_map[chave] = AtribuicaoExtraida(
                turma=tm,
                turno=tr,
                disciplina=dc,
                aulas_semanais=aulas,
                professor=pr,
            )
        else:
            # Completa professor/turno se estava vazio
            ex = atribs_map[chave]
            if not ex.professor and pr:
                ex.professor = pr
            if not ex.turno and tr:
                ex.turno = tr

    atribs_finais = list(atribs_map.values())
    for a in atribs_finais:
        if a.professor:
            pk = _norm(a.professor)
            a.professor = nomes_canonicos_prof.get(pk, a.professor)
            soma_aulas_prof[pk] += a.aulas_semanais
            if a.turno and a.turno not in turnos_prof_inferidos[pk]:
                turnos_prof_inferidos[pk].append(a.turno)

    # 2. Deduplica professores e concilia carga horária, turnos, dias e ranking
    profs_map: dict[str, ProfessorExtraido] = {}
    for p in profs_brutos:
        nome = limpar_nome_professor(p.nome)
        if not nome or _eh_linha_ruido(nome) or len(nome) < 2:
            continue
        pk = _norm(nome)
        if pk in nomes_canonicos_prof and len(nomes_canonicos_prof[pk]) >= len(nome):
            nome = nomes_canonicos_prof[pk]
        else:
            nomes_canonicos_prof[pk] = nome

        turnos_norm = []
        for t in p.turnos:
            tn = normalizar_turno(t, turnos_existentes)
            if tn and tn not in turnos_norm:
                turnos_norm.append(tn)
        dias_norm = []
        for d in p.dias:
            for dn in extrair_lista_dias(d):
                if dn not in dias_norm:
                    dias_norm.append(dn)

        rk = p.ranking if (p.ranking is not None and 1 <= p.ranking <= 150) else None

        if pk not in profs_map:
            profs_map[pk] = ProfessorExtraido(
                nome=nome,
                carga_horaria=max(1, min(60, int(p.carga_horaria or 0))) if p.carga_horaria else 0,
                turnos=turnos_norm,
                dias=dias_norm,
                ranking=rk,
            )
        else:
            ex = profs_map[pk]
            if p.carga_horaria and p.carga_horaria > ex.carga_horaria:
                ex.carga_horaria = min(60, int(p.carga_horaria))
            for tn in turnos_norm:
                if tn not in ex.turnos:
                    ex.turnos.append(tn)
            for dn in dias_norm:
                if dn not in ex.dias:
                    ex.dias.append(dn)
            if ex.ranking is None and rk is not None:
                ex.ranking = rk

    # Garante que todo professor citado nas atribuições também conste na lista de professores
    for pk, nome in nomes_canonicos_prof.items():
        if pk not in profs_map:
            profs_map[pk] = ProfessorExtraido(
                nome=nome,
                carga_horaria=max(soma_aulas_prof.get(pk, 0), 20),
                turnos=list(turnos_prof_inferidos.get(pk, [])),
                dias=["Seg", "Ter", "Qua", "Qui", "Sex"],
            )

    profs_finais: list[ProfessorExtraido] = []
    for pk, p in profs_map.items():
        soma_atrib = soma_aulas_prof.get(pk, 0)
        # Se carga explícita veio menor que a soma real das disciplinas dele, ajusta automaticamente
        if soma_atrib > p.carga_horaria:
            p.carga_horaria = soma_atrib
        if p.carga_horaria <= 0:
            p.carga_horaria = 20
        for tr in turnos_prof_inferidos.get(pk, []):
            if tr not in p.turnos:
                p.turnos.append(tr)
        if not p.turnos and turnos_existentes:
            p.turnos = [turnos_existentes[0]]
        if not p.dias:
            p.dias = ["Seg", "Ter", "Qua", "Qui", "Sex"]
        profs_finais.append(p)

    # Ordena professores por ranking (quando informado) e depois por nome
    profs_finais.sort(key=lambda x: (x.ranking if x.ranking is not None else 999, x.nome.lower()))
    atribs_finais.sort(key=lambda x: (x.turno.lower(), x.turma.lower(), x.disciplina.lower()))

    return DadosExtraidosDocumento(
        professores=profs_finais,
        atribuicoes=atribs_finais,
        motor_usado=motor_usado,
        observacoes=obs,
    )


def analisar_documento_local(
    doc: ConteudoDocumento,
    turnos_existentes: list[Turno],
) -> DadosExtraidosDocumento:
    """Executa o pipeline multi-estratégia da IA Local Offline sobre o documento."""
    nomes_turnos = [t.nome for t in turnos_existentes if t.ativo] or [t.nome for t in turnos_existentes]
    profs_acc: list[ProfessorExtraido] = []
    atribs_acc: list[AtribuicaoExtraida] = []
    obs = list(doc.avisos)

    # 1. Tenta tabelas estruturadas e matriz cruzada em cada tabela extraída
    for tbl in doc.tabelas:
        p1, a1 = _extrair_de_tabela_estruturada(tbl, nomes_turnos)
        if p1 or a1:
            profs_acc.extend(p1)
            atribs_acc.extend(a1)
            continue
        p2, a2 = _extrair_de_matriz_cruzada(tbl, nomes_turnos)
        if p2 or a2:
            profs_acc.extend(p2)
            atribs_acc.extend(a2)

    # 2. Se tabelas não capturaram atribuições/professores (ex.: PDF narrativo em blocos), roda extrator textual
    if not atribs_acc or not profs_acc:
        p3, a3 = _extrair_de_texto_blocos(doc.texto_completo, nomes_turnos)
        profs_acc.extend(p3)
        atribs_acc.extend(a3)

    if not profs_acc and not atribs_acc:
        obs.append(
            "Não foram encontrados padrões tabulares ou blocos reconhecíveis offline. "
            "Se o documento tiver layout muito irregular ou for escaneado, configure a chave da IA Gemini."
        )

    return reconciliar_extracao(
        profs_brutos=profs_acc,
        atribs_brutas=atribs_acc,
        turnos_existentes=nomes_turnos,
        motor_usado="IA Local Semântica (Offline)",
        observacoes=obs,
    )
