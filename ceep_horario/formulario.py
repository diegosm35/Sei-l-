"""Formulário do Google para os professores preencherem.

O programa gera um roteiro (Google Apps Script) que monta o formulário com os turnos
da escola. A planilha de respostas baixada em .xlsx é importada direto por `planilhas`.
"""

from __future__ import annotations

import json

from ceep_horario.constants import DIAS_SEMANA
from ceep_horario.database import Database

# Os títulos das perguntas viram os cabeçalhos da planilha: é por eles que a importação reconhece.
P_NOME = "Nome completo"
P_APELIDO = "Nome curto (como vai aparecer no horário)"
P_AULAS = "Quantas aulas por semana você tem?"
P_TURNOS = "Em quais turnos você trabalha?"
P_DIAS = "Em quais dias você pode dar aula?"
P_PREFERIDOS = "Dias de preferência (opcional)"
PERGUNTAS = [P_NOME, P_APELIDO, P_AULAS, P_TURNOS, P_DIAS, P_PREFERIDOS]


def roteiro_formulario(db: Database) -> str:
    ativos = db.list_turnos(only_active=True)
    turnos = [t.nome for t in ativos]
    dias = [nome for i, nome, _ in DIAS_SEMANA if any(i in t.dias_semana for t in ativos)]
    escola = db.get_escola().nome

    def js(valor: object) -> str:
        return json.dumps(valor, ensure_ascii=False)

    return f"""function criarFormulario() {{
  var form = FormApp.create({js("Dados do professor — " + escola)});
  form.setDescription("Preencha uma única vez. Os dados serão usados para montar o horário.");

  form.addTextItem().setTitle({js(P_NOME)}).setRequired(true);
  form.addTextItem().setTitle({js(P_APELIDO)}).setRequired(true);
  form.addTextItem().setTitle({js(P_AULAS)}).setRequired(true)
      .setValidation(FormApp.createTextValidation()
          .requireNumberBetween(1, 80)
          .setHelpText("Digite um número de 1 a 80.")
          .build());
  form.addCheckboxItem().setTitle({js(P_TURNOS)}).setChoiceValues({js(turnos)}).setRequired(true);
  form.addCheckboxItem().setTitle({js(P_DIAS)}).setChoiceValues({js(dias)}).setRequired(true);
  form.addCheckboxItem().setTitle({js(P_PREFERIDOS)}).setChoiceValues({js(dias)});

  var planilha = SpreadsheetApp.create({js("Respostas dos professores — " + escola)});
  form.setDestination(FormApp.DestinationType.SPREADSHEET, planilha.getId());

  Logger.log("Link para enviar aos professores: " + form.getPublishedUrl());
  Logger.log("Editar o formulário: " + form.getEditUrl());
  Logger.log("Planilha de respostas: " + planilha.getUrl());
}}
"""
