"""Motor inteligente de geração, validação e diagnóstico de horários escolares."""

from ceep_horario.solver.engine import GeradorHorario
from ceep_horario.solver.validator import (
    horarios_se_sobrepoem,
    validar_horario,
    validar_troca_manual,
)

__all__ = [
    "GeradorHorario",
    "horarios_se_sobrepoem",
    "validar_horario",
    "validar_troca_manual",
]
