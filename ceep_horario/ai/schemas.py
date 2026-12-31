"""Schemas Pydantic para extração estruturada de documentos escolares por IA."""

from __future__ import annotations

from pydantic import BaseModel, Field


class ProfessorExtraido(BaseModel):
    nome: str = Field(description="Nome completo do professor sem prefixos como Prof. ou Sr.")
    carga_horaria: int = Field(default=20, description="Quantidade total de aulas semanais do professor.")
    turnos: list[str] = Field(
        default_factory=list,
        description="Lista de turnos de trabalho (ex.: ['Matutino', 'Vespertino']).",
    )
    dias: list[str] = Field(
        default_factory=list,
        description="Lista de dias de trabalho abreviados ou completos (ex.: ['Seg', 'Ter', 'Qua', 'Qui', 'Sex']).",
    )
    ranking: int | None = Field(
        default=None,
        description="Posição no ranking/classificação de prioridade de 1 a 150, se informada no documento.",
    )


class AtribuicaoExtraida(BaseModel):
    turma: str = Field(description="Nome da turma/série/curso (ex.: '1º Ano A - Informática').")
    turno: str = Field(default="", description="Turno da turma (ex.: 'Matutino', 'Vespertino', 'Noturno').")
    disciplina: str = Field(description="Nome da disciplina ou componente curricular.")
    aulas_semanais: int = Field(default=2, description="Quantidade de aulas semanais desta disciplina na turma.")
    professor: str = Field(default="", description="Nome do professor responsável por esta disciplina na turma.")


class DadosExtraidosLLM(BaseModel):
    """Schema JSON devolvido diretamente pelo Gemini Structured Output."""

    professores: list[ProfessorExtraido] = Field(
        default_factory=list,
        description="Todos os professores identificados no documento com carga horária, turnos, dias e ranking.",
    )
    atribuicoes: list[AtribuicaoExtraida] = Field(
        default_factory=list,
        description="Todas as relações Turma + Disciplina + Quantidade de Aulas + Professor encontradas.",
    )
    observacoes: list[str] = Field(
        default_factory=list,
        description="Observações breves sobre ambiguidades ou inferências feitas na leitura.",
    )


class DadosExtraidosDocumento(BaseModel):
    """Resultado consolidado e normalizado pronto para revisão e importação."""

    professores: list[ProfessorExtraido] = Field(default_factory=list)
    atribuicoes: list[AtribuicaoExtraida] = Field(default_factory=list)
    motor_usado: str = Field(default="IA Local Offline")
    observacoes: list[str] = Field(default_factory=list)
