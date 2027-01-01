"""Troca uma matriz curricular pela versão nova e acerta as turmas que usavam a antiga.

A turma não guarda de qual matriz veio: a série é reconhecida pelas disciplinas em comum.
Professores são mantidos; disciplinas cadastradas à mão (fora da matriz antiga) não são tocadas.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from ceep_horario.database import Database
from ceep_horario.matrizes import Matriz, _norm
from ceep_horario.models import Turma, TurmaDisciplina

# Parte das disciplinas da série que a turma precisa ter para ser reconhecida.
MINIMO_EM_COMUM = 0.7


@dataclass
class Mudancas:
    novas: list[tuple[str, int]] = field(default_factory=list)
    removidas: list[str] = field(default_factory=list)
    alteradas: list[tuple[str, int, int]] = field(default_factory=list)  # (nome, antes, depois)

    def __bool__(self) -> bool:
        return bool(self.novas or self.removidas or self.alteradas)


def _por_nome(matriz: Matriz, serie: str) -> dict[str, tuple[str, int]]:
    if serie not in matriz.series:
        return {}
    return {_norm(nome): (nome, aulas) for nome, aulas in matriz.disciplinas_da_serie(serie)}


def comparar(antiga: Matriz, nova: Matriz, serie: str) -> Mudancas:
    antes, depois = _por_nome(antiga, serie), _por_nome(nova, serie)
    return Mudancas(
        novas=[v for k, v in depois.items() if k not in antes],
        removidas=[v[0] for k, v in antes.items() if k not in depois],
        alteradas=[(v[0], antes[k][1], v[1]) for k, v in depois.items() if k in antes and antes[k][1] != v[1]],
    )


def turmas_da_matriz(db: Database, antiga: Matriz) -> list[tuple[Turma, str]]:
    """Turmas que parecem ter sido criadas com a matriz, cada uma com a sua série."""
    discs = db.list_disciplinas()
    achadas: list[tuple[Turma, str]] = []
    for turma in db.list_turmas():
        dela = {_norm(d.nome): d.aulas_semanais for d in discs if d.turma_id == turma.id}
        melhor: tuple[float, int, str] | None = None
        for serie in antiga.series:
            da_serie = _por_nome(antiga, serie)
            if not da_serie:
                continue
            comuns = set(dela) & set(da_serie)
            nota = (len(comuns) / len(da_serie), sum(dela[k] == da_serie[k][1] for k in comuns), serie)
            if nota[0] >= MINIMO_EM_COMUM and (melhor is None or nota[:2] > melhor[:2]):
                melhor = nota
        if melhor:
            achadas.append((turma, melhor[2]))
    return achadas


def atualizar_turma(db: Database, turma_id: int, mudancas: Mudancas) -> None:
    dela = {_norm(d.nome): d for d in db.list_disciplinas(turma_id=turma_id)}
    for nome in mudancas.removidas:
        if _norm(nome) in dela:
            db.delete_disciplina(dela[_norm(nome)].id)
    for nome, _, aulas in mudancas.alteradas:
        disc = dela.get(_norm(nome))
        if disc:
            disc.aulas_semanais = aulas
            db.save_disciplina(disc)
            db.cortar_aulas_excedentes(disc.id, disc.aulas_programadas)
    for nome, aulas in mudancas.novas:
        if _norm(nome) not in dela:
            db.save_disciplina(TurmaDisciplina(id=None, turma_id=turma_id, nome=nome, aulas_semanais=aulas))


def aplicar(db: Database, antiga: Matriz, nova: Matriz, turmas: list[tuple[int, str]]) -> None:
    """Guarda a matriz nova no lugar da antiga e atualiza as turmas escolhidas [(id, série)]."""
    for turma_id, serie in turmas:
        atualizar_turma(db, turma_id, comparar(antiga, nova, serie))
    if nova.nome != antiga.nome:
        db.excluir_matriz(antiga.nome)
    db.salvar_matriz(nova)
