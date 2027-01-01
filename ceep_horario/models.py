"""Modelos de domínio (dataclasses) do CEEP Horário v3.0."""

from __future__ import annotations

from dataclasses import dataclass, field


RANKING_MIN = 1
RANKING_MAX = 150
RANKING_PADRAO = 75

# Aula de disciplina que ainda não tem professor: entra na grade e aparece marcada.
SEM_PROFESSOR = "Sem professor"
COR_SEM_PROFESSOR = "#111827"


def clamp_ranking(valor: int | None) -> int:
    if valor is None:
        return RANKING_PADRAO
    try:
        v = int(valor)
    except (TypeError, ValueError):
        return RANKING_PADRAO
    return max(RANKING_MIN, min(RANKING_MAX, v))


@dataclass
class Escola:
    nome: str = "CEEP — Centro Estadual de Educação Profissional"
    ano_letivo: str = "2026"
    cidade: str = ""
    nivel_ensino: str = "Ensino Médio"  # "Fundamental I", "Fundamental II" ou "Ensino Médio"


@dataclass
class Turno:
    id: int | None
    nome: str
    ativo: bool = True
    dias_semana: list[int] = field(default_factory=lambda: [0, 1, 2, 3, 4])
    aulas_por_dia: int = 5
    aulas_por_dia_mapa: dict[int, int] = field(default_factory=dict)
    horarios: list[dict] = field(default_factory=list)
    intervalo_apos_aula: int = 3
    duracao_intervalo: int = 20
    ordem: int = 0

    def aulas_no_dia(self, dia: int) -> int:
        if dia not in self.dias_semana:
            return 0
        return int(self.aulas_por_dia_mapa.get(dia, self.aulas_por_dia))

    def max_aulas_dia(self) -> int:
        if not self.dias_semana:
            return self.aulas_por_dia
        return max(self.aulas_no_dia(d) for d in self.dias_semana)

    def min_aulas_dia(self) -> int:
        if not self.dias_semana:
            return self.aulas_por_dia
        return min(self.aulas_no_dia(d) for d in self.dias_semana)

    def total_aulas_semana(self) -> int:
        return sum(self.aulas_no_dia(d) for d in self.dias_semana)

    def resumo_aulas_dia(self) -> str:
        if not self.dias_semana:
            return f"{self.aulas_por_dia} aulas/dia"
        mn, mx = self.min_aulas_dia(), self.max_aulas_dia()
        if mn == mx:
            return f"{mn} aulas/dia"
        return f"{mn}-{mx} aulas/dia"

    def slots_validos(self) -> list[tuple[int, int]]:
        slots: list[tuple[int, int]] = []
        for dia in sorted(self.dias_semana):
            for aula in range(1, self.aulas_no_dia(dia) + 1):
                slots.append((dia, aula))
        return slots

    def horario_texto(self, aula: int) -> tuple[str, str]:
        for item in self.horarios:
            if int(item.get("aula", 0)) == aula:
                return str(item.get("inicio", "")), str(item.get("fim", ""))
        return "", ""


@dataclass
class Professor:
    id: int | None
    nome: str
    apelido: str = ""
    carga_horaria: int = 20
    cor: str = "#2563EB"
    # Ranking de prioridade: 1 = maior prioridade, 150 = menor prioridade
    ranking: int = RANKING_PADRAO
    dias_trabalho: list[int] = field(default_factory=lambda: [0, 1, 2, 3, 4])
    turnos_trabalho: list[int] = field(default_factory=list)
    # Mapa {turno_id: {dia: [lista de aulas disponiveis 1..N]}}
    disponibilidade: dict[int, dict[int, list[int]]] = field(default_factory=dict)
    # Mapa {turno_id: {dia: [lista de aulas PREFERENCIAIS 1..N]}} (subconjunto dos disponíveis)
    preferencias: dict[int, dict[int, list[int]]] = field(default_factory=dict)
    # Questionário de Limite Rigoroso de Atuação (Regra Rígida no CP-SAT):
    # max_dias_atuacao: None/0 = sem limite extra; 1..7 = máx. dias letivos na semana (quaisquer que sejam)
    max_dias_atuacao: int | None = None
    # perfil_turnos_dia: ex. [3, 2] -> em 1 dos dias pode atuar até 3 turnos e no outro até 2 turnos
    perfil_turnos_dia: list[int] = field(default_factory=list)
    # turnos_atuacao_permitidos: lista explícita de turno_ids permitidos no questionário (vazio = segue turnos_trabalho)
    turnos_atuacao_permitidos: list[int] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.ranking = clamp_ranking(self.ranking)
        if self.max_dias_atuacao is not None:
            v = int(self.max_dias_atuacao)
            self.max_dias_atuacao = v if 1 <= v <= 7 else None
        self.perfil_turnos_dia = [max(1, int(x)) for x in (self.perfil_turnos_dia or []) if int(x) >= 1]
        self.turnos_atuacao_permitidos = sorted(set(int(t) for t in (self.turnos_atuacao_permitidos or [])))

    @property
    def nome_exibicao(self) -> str:
        return self.apelido.strip() or self.nome.strip()

    @property
    def peso_ranking(self) -> int:
        """Retorna peso inteiro de prioridade (1..150): ranking 1 -> 150, ranking 150 -> 1."""
        return (RANKING_MAX + 1) - clamp_ranking(self.ranking)

    @property
    def tem_limite_dias_turnos(self) -> bool:
        return (self.max_dias_atuacao is not None and self.max_dias_atuacao > 0) or bool(self.perfil_turnos_dia)

    def caps_turnos_por_dia_ordenados(self, total_turnos_ativos: int) -> list[int]:
        """Retorna lista decrescente de limites de turnos por dia de atuação (ex.: [3, 2])."""
        k = self.max_dias_atuacao or len(self.perfil_turnos_dia)
        if k <= 0:
            return []
        t_cap = max(1, total_turnos_ativos)
        if self.perfil_turnos_dia:
            base = [min(t_cap, max(1, int(x))) for x in self.perfil_turnos_dia[:k]]
            while len(base) < k:
                base.append(t_cap)
            return sorted(base, reverse=True)
        return [t_cap] * k

    def turnos_efetivos(self) -> set[int]:
        base = set(self.turnos_trabalho)
        if self.turnos_atuacao_permitidos:
            return base & set(self.turnos_atuacao_permitidos)
        return base

    def esta_disponivel(self, turno_id: int, dia: int, aula: int) -> bool:
        if turno_id not in self.turnos_efetivos():
            return False
        if turno_id in self.disponibilidade:
            dias_map = self.disponibilidade[turno_id]
            return aula in dias_map.get(dia, [])
        return dia in self.dias_trabalho

    def eh_preferencial(self, turno_id: int, dia: int, aula: int) -> bool:
        if not self.esta_disponivel(turno_id, dia, aula):
            return False
        return aula in self.preferencias.get(turno_id, {}).get(dia, [])

    def slots_disponiveis_no_turno(self, turno: Turno) -> set[tuple[int, int]]:
        if turno.id is None or turno.id not in self.turnos_efetivos():
            return set()
        validos = set(turno.slots_validos())
        if turno.id in self.disponibilidade:
            dias_map = self.disponibilidade[turno.id]
            resultado: set[tuple[int, int]] = set()
            for dia, aulas in dias_map.items():
                for aula in aulas:
                    if (dia, aula) in validos:
                        resultado.add((dia, aula))
            return resultado
        return {(d, a) for (d, a) in validos if d in self.dias_trabalho}

    def slots_preferenciais_no_turno(self, turno: Turno) -> set[tuple[int, int]]:
        if turno.id is None or turno.id not in self.turnos_efetivos():
            return set()
        disp = self.slots_disponiveis_no_turno(turno)
        pref_map = self.preferencias.get(turno.id, {})
        res: set[tuple[int, int]] = set()
        for dia, aulas in pref_map.items():
            for aula in aulas:
                if (dia, aula) in disp:
                    res.add((dia, aula))
        return res

    def total_slots_disponiveis(self, turnos: list[Turno]) -> int:
        return sum(len(self.slots_disponiveis_no_turno(t)) for t in turnos if t.ativo)

    def total_slots_preferenciais(self, turnos: list[Turno]) -> int:
        return sum(len(self.slots_preferenciais_no_turno(t)) for t in turnos if t.ativo)


@dataclass
class Turma:
    id: int | None
    nome: str
    turno_id: int
    ordem: int = 0
    # Segundo turno onde entram as aulas que não cabem no turno principal.
    contraturno_id: int | None = None

    def turnos_ids(self) -> list[int]:
        if self.contraturno_id is None or self.contraturno_id == self.turno_id:
            return [self.turno_id]
        return [self.turno_id, self.contraturno_id]


@dataclass
class TurmaDisciplina:
    id: int | None
    turma_id: int
    nome: str
    aulas_semanais: int = 2
    professor_id: int | None = None
    priorizar_geminacao: bool = True
    max_aulas_dia: int = 2
    cor: str = ""
    # Especificidade de horários obrigatórios: {dia: [aulas obrigatórias 1..N]}
    tem_horarios_especificos: bool = False
    horarios_especificos: dict[int, list[int]] = field(default_factory=dict)
    # Marcação explícita quando confirmada como Aula Extra pelo gestor
    eh_aula_extra: bool = False
    # Aulas que continuam cadastradas (e na carga do professor), mas não entram na grade.
    aulas_fora: int = 0

    @property
    def aulas_programadas(self) -> int:
        return max(0, self.aulas_semanais - self.aulas_fora)

    def slots_especificos_validos(self, turno: Turno) -> set[tuple[int, int]]:
        if not self.tem_horarios_especificos:
            return set(turno.slots_validos())
        validos = set(turno.slots_validos())
        out: set[tuple[int, int]] = set()
        for dia, aulas in self.horarios_especificos.items():
            for aula in aulas:
                if (int(dia), int(aula)) in validos:
                    out.add((int(dia), int(aula)))
        return out


@dataclass
class HorarioSlot:
    turno_id: int
    turma_id: int
    disciplina_id: int
    professor_id: int | None
    dia: int
    aula: int
    fixo: bool = False


@dataclass
class SugestaoConflito:
    severidade: str  # "critico", "sugestao", "aviso"
    categoria: str   # "disponibilidade", "carga_horaria", "geminacao", "reatribuicao", "capacidade_turma", "cadastro", "ranking", "limite_dias_turnos", "horario_especifico"
    titulo: str
    descricao: str
    acao_recomendada: str
    entidade_tipo: str = ""  # "professor", "turma", "disciplina", "turno"
    entidade_id: int | None = None


@dataclass
class RelatorioQualidade:
    total_aulas_esperadas: int = 0
    total_aulas_alocadas: int = 0
    total_choques: int = 0
    pares_geminados_possiveis: int = 0
    pares_geminados_alcancados: int = 0
    percentual_geminacao: float = 100.0
    total_janelas_professores: int = 0
    dias_com_excesso_disciplina: int = 0
    aulas_em_horario_preferencial: int = 0
    total_aulas_com_preferencia: int = 0
    percentual_preferencias_atendidas: float = 100.0
    tempo_execucao_segundos: float = 0.0
    status_solver: str = ""
    avisos: list[str] = field(default_factory=list)


@dataclass
class ResultadoGeracao:
    sucesso_completo: bool
    slots: list[HorarioSlot] = field(default_factory=list)
    aulas_nao_alocadas: list[dict] = field(default_factory=list)
    sugestoes: list[SugestaoConflito] = field(default_factory=list)
    qualidade: RelatorioQualidade = field(default_factory=RelatorioQualidade)
    mensagem: str = ""


@dataclass
class ItemAulaExtra:
    professor_id: int
    professor_nome: str
    professor_ranking: int
    turma_nome: str
    turno_nome: str
    disciplina_nome: str
    aulas_disciplina: int
    aulas_extras: int
    observacao: str = ""


@dataclass
class ItemAulaFora:
    professor_nome: str
    professor_ranking: int | None  # None = sem professor
    turno_nome: str
    turma_nome: str
    disciplina_nome: str
    aulas_disciplina: int
    aulas_fora: int


@dataclass
class ResumoProfessorCarga:
    professor_id: int
    professor_nome: str
    ranking: int
    carga_cadastrada: int
    aulas_programadas: int
    aulas_normais: int
    aulas_extras: int
    saldo: int
    status: str  # "Com folga", "Limite atingido", "COM AULA EXTRA"


@dataclass
class RelatorioCargaEscola:
    total_aulas_escola: int = 0
    total_aulas_normais: int = 0
    total_aulas_extras: int = 0
    total_aulas_sem_professor: int = 0
    professores: list[ResumoProfessorCarga] = field(default_factory=list)
    itens_extras: list[ItemAulaExtra] = field(default_factory=list)
    itens_fora: list[ItemAulaFora] = field(default_factory=list)
