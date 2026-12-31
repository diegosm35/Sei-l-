# CEEP Horário v3.0

Aplicativo desktop para construção inteligente de horários escolares sem choques, com **regras rígidas de dias/turnos por docente**, **horários obrigatórios por disciplina**, **pré-preenchimento BNCC por nível de ensino**, **controle e relatório de Aulas Extras**, **IA integrada para importação de Excel e PDF**, **Ranking de Prioridade (1 a 150)** e **prioridade máxima para aulas geminadas**.

## Novidades da Versão 3.0

- **Questionário Rígido de Dias e Turnos por Professor (Aba 2 + Motor CP-SAT):**
  - Mantém integralmente todos os campos, turnos, dias e a matriz 3-níveis existentes.
  - Adiciona um questionário configurável de **em quantos dias na semana o professor poderá atuar** (quaisquer que sejam entre os dias disponíveis), **quais turnos poderá atuar** e **quantos turnos em cada dia de atuação** (ex.: 2 dias livres quaisquer, sendo até 3 turnos em um dia e até 2 turnos no outro).
  - Cumprido rigorosamente como restrição rígida no motor CP-SAT (inclusive acoplando turnos distintos) e no validador independente — zero violações e zero choques.
- **Disciplinas com Horário Específico Obrigatório (Aba 3 + Motor CP-SAT):**
  - Caixa de seleção `Disciplina com horário específico obrigatório` que abre uma grade interativa (`Aulas × Dias`) para marcar os horários exatos em que a disciplina deve ser ofertada.
  - Restrição rígida garantida pelo solver e protegida contra trocas manuais inválidas.
- **Nível da Escola (Aba 1) e Pré-preenchimento BNCC (Aba 3):**
  - Seletor do nível de ensino na Aba 1: **Fundamental I**, **Fundamental II** ou **Ensino Médio**.
  - Pré-preenchimento automático das disciplinas oficiais da BNCC correspondentes ao nível ao criar novas turmas, botão `+ Carregar BNCC` na Aba 3 (sem duplicar disciplinas) e autocompletar de disciplinas da BNCC.
- **Controle de Limite de Aulas, Confirmação de Aula Extra e Relatório Completo da Escola:**
  - Alerta automático quando o professor atinge o limite cadastrado e diálogo explícito de **Confirmação de Aula Extra** para qualquer aula acima do limite.
  - Botão **Relatório Aulas / Extras** (no cabeçalho superior, Aba 2 e Aba 3) apresentando:
    - Total de aulas da escola, aulas cadastradas normalmente, aulas extras e aulas sem professor;
    - Tabela por professor com limite cadastrado, aulas programadas, normais, extras, saldo e status;
    - Detalhamento exato de **quantas e quais** aulas (professor, turno, turma e disciplina) são **Aulas Extras**, com exportação para Excel (`.xlsx`) e CSV.

## Recursos Consolidados (v1.0 + v2.0)

- **Aba 1 (Escola e Turnos):** persistência individualizada por turno e por dia da semana, com botões sempre visíveis **Atualizar Escola e Turnos** e **Atualizar Este Turno**.
- **Importação Inteligente com IA (Excel `.xlsx`/`.xls`, PDF `.pdf`, CSV e Word `.docx`):** modo híbrido 100% offline + suporte opcional à IA Google Gemini (`gemini-4-hydrogen`).
- **Sistema de Ranking de Prioridade (1 a 150)** e matriz 3-níveis (**Preferencial** / **Livre** / **Indisponível**).
- **Motor CP-SAT (Google OR-Tools) + Validador Independente:** zero choques, prioridade máxima para aulas geminadas, edição manual assistida e exportação em PDF, Excel e CSV.

## Execução, Testes e Empacotamento

```powershell
# Executar pelo código-fonte
.\.venv\Scripts\python.exe app.py

# Executar os 25 testes automatizados
$env:QT_QPA_PLATFORM='offscreen'; .\.venv\Scripts\python.exe -m pytest -v

# Gerar executável desktop e atalho na Área de Trabalho
.\.venv\Scripts\python.exe build_exe.py
```
