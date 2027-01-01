"""Constantes de domínio, catálogo oficial BNCC e padrões visuais do CEEP Horário."""

from __future__ import annotations

import colorsys

DIAS_SEMANA: list[tuple[int, str, str]] = [
    (0, "Segunda-feira", "Seg"),
    (1, "Terça-feira", "Ter"),
    (2, "Quarta-feira", "Qua"),
    (3, "Quinta-feira", "Qui"),
    (4, "Sexta-feira", "Sex"),
    (5, "Sábado", "Sáb"),
    (6, "Domingo", "Dom"),
]

DIA_NOME: dict[int, str] = {idx: nome for idx, nome, _ in DIAS_SEMANA}
DIA_CURTO: dict[int, str] = {idx: curto for idx, _, curto in DIAS_SEMANA}

NIVEIS_ENSINO: list[str] = [
    "Fundamental I",
    "Fundamental II",
    "Ensino Médio",
]

# Disciplinas oficiais da Base Nacional Comum Curricular (BNCC) com cargas semanais padrão
BNCC_DISCIPLINAS_POR_NIVEL: dict[str, list[tuple[str, int]]] = {
    "Fundamental I": [
        ("Língua Portuguesa", 5),
        ("Matemática", 5),
        ("Ciências", 3),
        ("História", 3),
        ("Geografia", 3),
        ("Arte", 2),
        ("Educação Física", 2),
        ("Ensino Religioso", 1),
    ],
    "Fundamental II": [
        ("Língua Portuguesa", 4),
        ("Matemática", 4),
        ("Ciências", 3),
        ("História", 3),
        ("Geografia", 3),
        ("Língua Inglesa", 2),
        ("Arte", 2),
        ("Educação Física", 2),
        ("Ensino Religioso", 1),
    ],
    "Ensino Médio": [
        ("Língua Portuguesa", 4),
        ("Matemática", 4),
        ("Física", 2),
        ("Química", 2),
        ("Biologia", 2),
        ("História", 2),
        ("Geografia", 2),
        ("Língua Inglesa", 2),
        ("Educação Física", 2),
        ("Filosofia", 1),
        ("Sociologia", 1),
        ("Arte", 1),
    ],
}


def bncc_por_nivel(nivel: str) -> list[tuple[str, int]]:
    """Retorna a lista de (disciplina, aulas_semanais) da BNCC para o nível informado."""
    if nivel in BNCC_DISCIPLINAS_POR_NIVEL:
        return list(BNCC_DISCIPLINAS_POR_NIVEL[nivel])
    n_low = (nivel or "").lower()
    if "fundamental i" in n_low and "ii" not in n_low:
        return list(BNCC_DISCIPLINAS_POR_NIVEL["Fundamental I"])
    if "fundamental ii" in n_low or "fundamental 2" in n_low:
        return list(BNCC_DISCIPLINAS_POR_NIVEL["Fundamental II"])
    return list(BNCC_DISCIPLINAS_POR_NIVEL["Ensino Médio"])


PALETA_CORES: list[str] = [
    "#2563EB",  # Azul Royal
    "#059669",  # Esmeralda
    "#D97706",  # Âmbar
    "#7C3AED",  # Violeta
    "#DC2626",  # Vermelho
    "#0891B2",  # Ciano
    "#DB2777",  # Rosa
    "#4F46E5",  # Índigo
    "#16A34A",  # Verde
    "#EA580C",  # Laranja
    "#9333EA",  # Roxo
    "#0D9488",  # Teal
    "#CA8A04",  # Ouro
    "#E11D48",  # Carmesim
    "#0284C7",  # Azul Celeste
    "#65A30D",  # Lima
]

def proxima_cor(usadas: list[str]) -> str:
    """Primeira cor ainda não usada por outro professor."""
    ocupadas = {c.upper() for c in usadas}
    for cor in PALETA_CORES:
        if cor.upper() not in ocupadas:
            return cor
    # Paleta esgotada: gera tons novos, espalhados pelo círculo de cores.
    i = len(ocupadas)
    while True:
        r, g, b = colorsys.hsv_to_rgb((i * 0.618034) % 1.0, 0.75, 0.75)
        cor = f"#{int(r * 255):02X}{int(g * 255):02X}{int(b * 255):02X}"
        if cor not in ocupadas:
            return cor
        i += 1


TURNOS_PADRAO: list[dict] = [
    {
        "nome": "Matutino",
        "ativo": True,
        "dias_semana": [0, 1, 2, 3, 4],
        "aulas_por_dia": 5,
        "inicio": "07:30",
        "duracao_aula": 50,
        "intervalo_apos_aula": 3,
        "duracao_intervalo": 20,
    },
    {
        "nome": "Vespertino",
        "ativo": True,
        "dias_semana": [0, 1, 2, 3, 4],
        "aulas_por_dia": 5,
        "inicio": "13:00",
        "duracao_aula": 50,
        "intervalo_apos_aula": 3,
        "duracao_intervalo": 20,
    },
    {
        "nome": "Noturno",
        "ativo": False,
        "dias_semana": [0, 1, 2, 3, 4],
        "aulas_por_dia": 4,
        "inicio": "19:00",
        "duracao_aula": 45,
        "intervalo_apos_aula": 2,
        "duracao_intervalo": 15,
    },
]


def gerar_horarios_turno(
    qtd_aulas: int,
    hora_inicio: str = "07:30",
    duracao_aula_min: int = 50,
    intervalo_apos_aula: int = 3,
    duracao_intervalo_min: int = 20,
) -> list[dict]:
    """Gera lista de horários (inicio/fim) para cada aula de um turno."""
    try:
        h_str, m_str = hora_inicio.strip().split(":")
        minutos_atual = int(h_str) * 60 + int(m_str)
    except Exception:
        minutos_atual = 7 * 60 + 30

    horarios: list[dict] = []
    for aula in range(1, max(1, qtd_aulas) + 1):
        inicio = f"{(minutos_atual // 60) % 24:02d}:{minutos_atual % 60:02d}"
        fim_min = minutos_atual + max(10, duracao_aula_min)
        fim = f"{(fim_min // 60) % 24:02d}:{fim_min % 60:02d}"
        horarios.append({"aula": aula, "inicio": inicio, "fim": fim})
        minutos_atual = fim_min
        if intervalo_apos_aula > 0 and aula == intervalo_apos_aula and aula < qtd_aulas:
            minutos_atual += max(0, duracao_intervalo_min)
    return horarios


def parse_horario_minutos(hhmm: str) -> int | None:
    """Converte 'HH:MM' em minutos desde 00:00."""
    if not hhmm or ":" not in hhmm:
        return None
    try:
        h_s, m_s = hhmm.strip().split(":")
        h, m = int(h_s), int(m_s)
        if 0 <= h <= 23 and 0 <= m <= 59:
            return h * 60 + m
    except ValueError:
        return None
    return None
