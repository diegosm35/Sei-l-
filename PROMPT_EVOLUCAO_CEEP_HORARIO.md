# Prompt de Evolução — CEEP Horário v2.0 (Correção Aba 1, IA para Excel/PDF e Ranking 1–150)

Atue como um Engenheiro de Software Sênior especialista em Desktop (PySide6 + SQLite), Otimização Combinatória (Google OR-Tools CP-SAT) e Extração Documental com IA. Sua missão é evoluir o aplicativo desktop **CEEP Horário** em `C:\Users\Diego\.gemini\antigravity\scratch\ceep-horario`, aplicando correções críticas, inteligência artificial integrada para leitura de documentos escolares em múltiplos formatos, sistema de prioridade docente por ranking (1 a 150), revisão completa com 10+ testes automatizados e atualização do executável e do atalho na área de trabalho.

---

## 1. PROTOCOLO DE ALTERNÂNCIA DE MODOS DO ANTIGRAVITY

Alterne os modos do Antigravity conforme a especialidade de cada etapa para máxima eficiência e qualidade de código:

| Etapa | Escopo Técnico | Modo Antigravity Recomendado | Justificativa |
| :--- | :--- | :--- | :--- |
| **Etapa 1** | Diagnóstico da causa raiz na Aba 1, desenho da migração SQLite (Ranking 1–150 + Preferências) e arquitetura do extrator de IA híbrido (Excel/PDF) | **Planning Mode** (`/plan`) | Garante migração segura de bancos já existentes e definição exata das restrições e pesos do solver. |
| **Etapa 2** | Correção da Aba 1 (persistência real do nº de aulas por turno + botão **Atualizar Escola e Turnos** sempre visível + auto-save seguro) e atualização visual das Abas 2 e 3 | **Fast Mode** *(modelo ágil/Flash)* | Edições de UI, formulários, tabelas, badges de ranking e sincronização de widgets com baixa latência. |
| **Etapa 3** | Evolução do **Motor CP-SAT + Diagnóstico** com **Ranking 1 a 150** e prioridade máxima por dia/turno/horário sem choques | **Planning Mode** + **`/boost`** *(raciocínio profundo)* | Otimização combinatória ponderada por ranking (1 = máxima prioridade, 150 = menor prioridade) em cenários viáveis e em conflitos. |
| **Etapa 4** | Implementação da **IA Integrada para Importação de Excel e PDF** (IA Gemini via `google-genai` + IA Local Offline multi-estratégia para formatos diversos de Secretarias de Educação) + Assistente de Revisão Pré-Importação | **Agent Mode** *(ou **`/teamwork`**)* | Integra múltiplas bibliotecas (`pdfplumber`, `pymupdf`, `openpyxl`, `xlrd`, `python-docx`, `google-genai`), tratamento de formatos irregulares e interface interativa. |
| **Etapa 5** | Revisão geral do aplicativo, bateria de **10+ testes automatizados** cobrindo bugs, ranking, IA Excel/PDF, zero choques e validação visual, corrigindo qualquer falha encontrada | **Agent Mode** *(ou **`/goal`**)* | Verificação rigorosa e correção contínua até 100% de aprovação. |
| **Etapa 6** | Empacotamento do executável atualizado (`CEEP_Horario.exe`) com todas as dependências e atualização do atalho na Área de Trabalho | **Fast Mode** / **Agent Mode** | Build limpo PyInstaller e smoke test do binário final. |

**Regra de Checkpoint (para uso interativo):** Ao final de cada etapa, informe o resumo do entregue e indique ao usuário o modo recomendado para a etapa seguinte antes de prosseguir.

---

## 2. REQUISITOS TÉCNICOS E FUNCIONAIS OBRIGATÓRIOS

### 2.1. Correção Crítica da Aba 1 (Escola e Turnos) + Botão de Atualização
- **Corrigir o bug em que o número de aulas por turno permanecia sempre em 5:**
  - Garantir que `aulas_por_dia` e o mapa individual por dia sejam gravados e recarregados corretamente no SQLite (chamando `interpretText()` em todos os `QSpinBox` antes de salvar e sincronizando `aulas_por_dia` quando o gestor alterar os dias).
  - Criar um botão destacado e **sempre visível** na barra superior da Aba 1 (**"Atualizar Escola e Turnos"**) e um rodapé fixo fora da área de rolagem (**"Atualizar Turno"**) que salvam imediatamente todas as alterações feitas na Escola e no Turno selecionado, atualizando as demais abas e ajustando automaticamente a matriz de disponibilidade dos professores quando o número de aulas do turno aumentar ou diminuir.
  - Garantir persistência automática de alterações pendentes ao alternar entre turnos na lista ou ao mudar de aba, impedindo perda silenciosa de edições.

### 2.2. Importação Inteligente com IA Integrada (Excel, PDF, CSV e Word)
- Adicionar suporte para carregar arquivos **Excel (`.xlsx`, `.xls`)**, **PDF (`.pdf`)**, **CSV (`.csv`)** e **Word (`.docx`)** para preencher automaticamente a **Aba 2 (Professores)** e a **Aba 3 (Turmas e Disciplinas)** (e criar turnos detectados se necessário).
- **Motor de IA Híbrido dentro do aplicativo:**
  1. **IA Avançada (Google Gemini — SDK `google-genai` com `gemini-4-hydrogen` e Structured Output):** envia PDFs (multimodal nativo) ou conteúdo tabular/textual de planilhas e documentos em qualquer layout (relatórios da Secretaria de Educação, quadros de lotação, matrizes curriculares, planilhas livres) e extrai JSON estruturado com professores, aulas, turmas, disciplinas, turnos, dias e ranking. Permitir configurar a chave API do Gemini dentro do próprio aplicativo (armazenada localmente em configurações).
  2. **IA Local Semântica/Estrutural (100% Offline, pronta para uso sem chave):** extrai tabelas (`pdfplumber` + `pymupdf`), células mescladas do Excel (`openpyxl` + `xlrd`), cabeçalhos fuzzy em português (Docente/Professor/Servidor, Componente Curricular/Disciplina, Turma/Série, CH/Aulas/Qtd, Turno, Dias, Classificação/Ranking), blocos por seção (`TURMA: ...` ou `PROFESSOR: ...`), planilhas em formato matriz cruzada e linhas de texto livre — unificando nomes duplicados e calculando cargas horárias automaticamente.
- **Assistente de Revisão Pré-Importação:** exibir tela interativa com os Professores e Turmas/Disciplinas reconhecidos pela IA para conferência/edição rápida antes de gravar (opção **Mesclar** ou **Substituir**).

### 2.3. Sistema de Ranking de Prioridade (1 a 150) e Respeito Máximo a Dias/Turnos
- Cada professor ocupa uma posição de **Ranking de 1 a 150**:
  - **`1`** = máxima prioridade;
  - **`150`** = menor prioridade.
- Migração automática segura em bancos SQLite já existentes (`ALTER TABLE`) adicionando `ranking` e `preferencias_json` sem perder dados cadastrados.
- Na **Aba 2 (Professores)**:
  - Campo **Ranking (1 a 150)**, opção de ordenar lista por **Ranking (1→150)** ou por Nome, badge `#N` em cada professor e matriz de disponibilidade com **3 níveis**:
    - **Preferencial (Prioritário)** — horário/dia/turno de primeira escolha do professor;
    - **Disponível (Alternativo)** — horário aceito se precisar ceder o preferencial a um professor melhor ranqueado;
    - **Indisponível** — bloqueado (restrição rígida).
- No **Motor CP-SAT e Diagnóstico de Choques**:
  - **ZERO CHOQUES** continua sendo restrição rígida absoluta.
  - **Prioridade ponderada pelo Ranking (`151 - ranking`):**
    1. Na disputa por horários/dias/turnos preferenciais, professores com número menor (maior prioridade) sempre vencem a ocupação e o professor com número maior (menor prioridade) é alocado em horário alternativo sem choque.
    2. A geminação e a minimização de janelas também respeitam a ordem de prioridade do ranking em empates.
    3. Em cenários de choque/inviabilidade, o solver parcial mantém prioritariamente os horários dos professores mais bem ranqueados e o solver de sugestões recomenda alterar primeiro os horários/dias dos professores de menor prioridade (ranking mais alto).

### 2.4. Revisão Geral, 10+ Testes Automatizados e Entrega Pronta
- Instalar todas as bibliotecas necessárias (`google-genai`, `pdfplumber`, `pymupdf`, `xlrd`, `python-docx`, `pydantic`).
- Revisar todo o aplicativo, executar no mínimo **10 testes automatizados** (cobrindo correção da Aba 1, ranking 1–150 em disputa viável e inviável, importação IA de Excel tabular, Excel matriz, PDF tabular da Secretaria, PDF em blocos textuais, CSV, zero choques, geminação, estresse e UI), corrigir qualquer erro identificado, recompilar `CEEP_Horario.exe` e atualizar o atalho **CEEP Horário** na Área de Trabalho.
