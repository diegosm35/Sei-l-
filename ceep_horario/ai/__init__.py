"""Módulo de Inteligência Artificial para leitura e importação de Excel, PDF, CSV e Word."""

from ceep_horario.ai.importer_service import aplicar_extracao_no_banco, extrair_documento_com_ia
from ceep_horario.ai.schemas import AtribuicaoExtraida, DadosExtraidosDocumento, ProfessorExtraido

__all__ = [
    "AtribuicaoExtraida",
    "DadosExtraidosDocumento",
    "ProfessorExtraido",
    "aplicar_extracao_no_banco",
    "extrair_documento_com_ia",
]
