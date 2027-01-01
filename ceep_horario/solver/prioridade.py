"""Professores com prioridade no gerador. Regra interna: não aparece no programa.

Para eles, além do ranking, o gerador procura:
- deixar as aulas de cada matéria geminadas (lado a lado);
- começar no 1º horário do turno nos dias em que vêm, sem janelas;
- atender os horários que marcaram como preferenciais.
Choques e horários indisponíveis continuam proibidos.

Para mudar quem tem prioridade, edite a lista abaixo (nome completo do cadastro).
Lista vazia desliga a regra.
"""

from __future__ import annotations

import unicodedata

from ceep_horario.models import Professor

PROFESSORES_PRIORITARIOS = ("Lucas Santana do Nascimento",)

PESO_GEMINADA = 8000
PESO_VAGO_ANTES = 3000  # cada horário vago antes da última aula do dia
BONUS_PREFERIDO = 2000


def _simples(nome: str) -> str:
    sem_acento = "".join(c for c in unicodedata.normalize("NFD", nome) if not unicodedata.combining(c))
    return " ".join(sem_acento.lower().split())


def eh_prioritario(prof: Professor) -> bool:
    return _simples(prof.nome) in {_simples(n) for n in PROFESSORES_PRIORITARIOS}
