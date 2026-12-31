"""Integração oficial com Google Gemini (SDK google-genai, modelo gemini-4-hydrogen) para leitura universal de PDF/Excel."""

from __future__ import annotations

import base64
from pathlib import Path

from ceep_horario.ai.local_parser import reconciliar_extracao
from ceep_horario.ai.readers import ConteudoDocumento
from ceep_horario.ai.schemas import DadosExtraidosDocumento, DadosExtraidosLLM
from ceep_horario.models import Turno

GEMINI_MODEL_DEFAULT = "gemini-4-hydrogen"


def _montar_prompt_extracao(nomes_turnos: list[str]) -> str:
    turnos_txt = ", ".join(nomes_turnos) if nomes_turnos else "Matutino, Vespertino, Noturno"
    return (
        "Você é um assistente especialista em gestão escolar brasileira (CEEP e Secretarias Estaduais de Educação). "
        "Analise cuidadosamente o documento enviado (pode ser um PDF oficial da Secretaria de Educação, quadro de lotação, "
        "distribuição de aulas, matriz curricular ou planilha Excel em qualquer formato) e extraia TODAS as informações estruturadas:\n"
        "1. Lista de TODOS os professores (nome limpo sem 'Prof.', carga_horaria semanal em número inteiro de aulas, "
        "turnos de trabalho, dias da semana abreviados ['Seg','Ter','Qua','Qui','Sex','Sáb'] se informados, e ranking/classificação de 1 a 150 se constar).\n"
        "2. Lista de TODAS as atribuições de aulas: turma, turno, disciplina (componente curricular), aulas_semanais (inteiro) e professor responsável.\n"
        f"Turnos configurados nesta escola: {turnos_txt}. Sempre normalize os nomes de turno para coincidir com essa lista quando possível.\n"
        "Ignore linhas de totais, subtotais, rodapés e assinaturas. Se a carga horária de um professor não estiver explícita, "
        "some as aulas atribuídas a ele nas turmas."
    )


def analisar_documento_gemini(
    doc: ConteudoDocumento,
    turnos_existentes: list[Turno],
    api_key: str,
    model: str = GEMINI_MODEL_DEFAULT,
) -> DadosExtraidosDocumento:
    """Usa o SDK oficial google-genai (Interactions API + Structured Output) para extrair qualquer formato de documento."""
    from google import genai

    nomes_turnos = [t.nome for t in turnos_existentes if t.ativo] or [t.nome for t in turnos_existentes]
    prompt = _montar_prompt_extracao(nomes_turnos)
    client = genai.Client(api_key=api_key.strip())

    # Para PDFs <= 18MB, envia nativamente como documento multimodal (entende layouts complexos e até PDFs escaneados!)
    input_payload: list[dict] | str
    if doc.extensao == ".pdf" and doc.caminho.exists() and doc.caminho.stat().st_size <= 18 * 1024 * 1024:
        pdf_bytes = doc.caminho.read_bytes()
        pdf_b64 = base64.b64encode(pdf_bytes).decode("utf-8")
        input_payload = [
            {
                "type": "document",
                "data": pdf_b64,
                "mime_type": "application/pdf",
            },
            {"type": "text", "text": prompt},
        ]
    else:
        texto_envio = doc.texto_completo.strip()
        if len(texto_envio) > 120_000:
            texto_envio = texto_envio[:120_000] + "\n...[conteúdo truncado]"
        input_payload = f"{prompt}\n\n=== CONTEÚDO DO ARQUIVO ({doc.caminho.name}) ===\n{texto_envio}"

    interaction = client.interactions.create(
        model=model,
        input=input_payload,
        response_format={
            "type": "text",
            "mime_type": "application/json",
            "schema": DadosExtraidosLLM.model_json_schema(),
        },
        store=False,
    )

    raw_json = interaction.output_text or "{}"
    parsed = DadosExtraidosLLM.model_validate_json(raw_json)

    return reconciliar_extracao(
        profs_brutos=parsed.professores,
        atribs_brutas=parsed.atribuicoes,
        turnos_existentes=nomes_turnos,
        motor_usado=f"IA Gemini ({model})",
        observacoes=parsed.observacoes,
    )
