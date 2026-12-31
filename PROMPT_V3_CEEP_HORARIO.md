# Prompt de Evolução — CEEP Horário v3.0 (Limites Rigorosos de Dias/Turnos, Horários Obrigatórios por Disciplina, BNCC por Nível e Controle de Aulas Extras)

Atue como um Arquiteto de Software Sênior e Especialista em Otimização Combinatória (Google OR-Tools CP-SAT) e Aplicações Desktop (PySide6 + SQLite). Sua missão é implementar 4 grandes evoluções no aplicativo desktop **CEEP Horário** (`C:\Users\Diego\.gemini\antigravity\scratch\ceep-horario`), preservando **100% de garantia matemática de ZERO CHOQUES e ZERO ERROS** na geração de horários, mantendo todos os recursos já existentes (cadastro individualizado por turno, Ranking 1–150, IA para Excel/PDF e exportação PDF/Excel/CSV) e entregando o executável atualizado com atalho na Área de Trabalho.

---

## 1. PROTOCOLO DE ALTERNÂNCIA DE MODOS NO ANTIGRAVITY

Utilize o modo mais habilitado do Antigravity em cada etapa para maximizar eficiência, rigor algorítmico e qualidade visual:

| Etapa | Escopo Técnico | Modo Antigravity Recomendado | Por que usar este modo? |
| :--- | :--- | :--- | :--- |
| **Etapa 1** | Modelagem de dados, migrações SQLite retrocompatíveis (`ALTER TABLE`), catálogo oficial da BNCC (Fundamental I, Fundamental II e Ensino Médio) e contrato de cálculo de Aulas Extras | **Planning Mode** (`/plan`) | Garante integridade de bancos existentes (v1/v2 → v3), sem perda de dados e com regras matemáticas claras antes de codificar. |
| **Etapa 2** | **Motor CP-SAT + Validador Independente + Diagnóstico:** restrições rígidas de quantidade máxima de dias e perfil de turnos por dia do professor (com acoplamento automático entre turnos!), horários obrigatórios por disciplina e zero choques | **Planning Mode** + **`/boost`** *(raciocínio profundo)* | Modelagem formal de restrições lineares exatas (alocação de dias a perfis de turnos `[3, 2]`, acoplamento entre turnos não-sobrepostos quando há limite de dias do docente e verificação estrita anti-erro). |
| **Etapa 3** | **Interface das Abas 1, 2 e 3:** seletor de Nível da Escola (Aba 1), questionário de limite de dias/turnos na Aba 2 (sem remover nada existente), caixa + seletor visual de horários obrigatórios por disciplina, pré-preenchimento BNCC e confirmação de Aula Extra na Aba 3 | **Fast Mode** *(modelo ágil/Flash)* | Implementação ágil de formulários, diálogos interativos, badges visuais e validações assistivas. |
| **Etapa 4** | **Relatório Completo de Carga e Aulas Extras:** botão dedicado e janela de relatório exibindo programação por professor, total de aulas da escola, aulas normais, aulas extras e lista exata de quais disciplinas/turmas compõem as aulas extras (com exportação Excel/CSV) | **Agent Mode** *(ou **`/teamwork`**)* | Integra serviço de cálculo, diálogo de relatório, exportação e sincronização com as abas. |
| **Etapa 5** | Revisão geral, bateria completa de testes automatizados (20+ testes cobrindo todas as 4 novas regras, cenários impossíveis, zero choques, estresse e inspeção visual de telas), corrigindo qualquer erro encontrado | **Agent Mode** *(ou **`/goal`**)* | Execução rigorosa até 100% de aprovação sem choques nem falhas. |
| **Etapa 6** | Empacotamento do executável Windows (`CEEP_Horario.exe`), smoke test do binário congelado e atualização do atalho na Área de Trabalho | **Fast Mode** / **Agent Mode** | Build limpo PyInstaller e verificação real de inicialização. |

---

## 2. ESPECIFICAÇÃO DETALHADA DAS 4 ALTERAÇÕES OBRIGATÓRIAS

### 2.1. Questionário Rigoroso de Dias e Turnos de Atuação do Professor (Aba 2 + CP-SAT)
- **NÃO remover nenhum recurso existente** da Aba 2 (manter nome, apelido, carga horária, Ranking 1–150, cor, checkboxes de turnos/dias e matriz interativa de 3 níveis).
- **Adicionar o Questionário de Limite Rigoroso de Atuação:**
  - Perguntar **em quantos dias da semana** o professor poderá atuar no máximo (ex.: `2 dias`, quaisquer que sejam dentre os dias livres do docente; `0 = Sem limite`).
  - Perguntar **quantos turnos** o professor poderá atuar em cada dia de trabalho (perfil individual por dia de atuação — ex.: *Dia de atuação 1: até 3 turnos; Dia de atuação 2: até 2 turnos*) e **quais turnos** o professor poderá atuar.
- **Cumprimento RIGOROSO (Restrição Rígida no CP-SAT e no Validador Independente):**
  - Se um professor tem todos os 5 dias e 3 turnos livres, mas seu questionário define **máximo 2 dias**, com **até 3 turnos em um dia e até 2 turnos no outro**, o solver escolhe automaticamente os 2 melhores dias (quaisquer que sejam) e **JAMAIS** aloca aulas em um 3º dia nem viola o perfil `[3, 2]` de turnos por dia.
  - Garantir o acoplamento automático entre turnos no motor CP-SAT sempre que qualquer docente possuir restrição de limite de dias ou turnos/dia cruzando múltiplos turnos.
  - Pré-validar e diagnosticar com sugestões claras caso o limite de dias/turnos definido impeça encaixar todas as aulas atribuídas ao docente.

### 2.2. Horários Específicos Obrigatórios por Disciplina (Aba 3 + CP-SAT)
- Na **Aba 3 (Turmas e Disciplinas)**, incluir uma caixinha (checkbox):
  - **`[ ] Disciplina possui especificidade de horários obrigatórios`**
- Ao marcar a caixinha (ou clicar no botão de configuração ao lado), abrir uma janela de marcação com a **grade exata de Dias × Aulas do turno daquela turma**, permitindo ao gestor selecionar exatamente em quais horários a disciplina deverá obrigatoriamente ser ofertada.
- **Cumprimento RIGOROSO no CP-SAT e no Validador:**
  - A disciplina só pode ser alocada dentro dos horários específicos marcados; nunca fora deles.
  - Se o professor atribuído estiver indisponível nos horários obrigatórios da disciplina, ou se duas disciplinas da mesma turma exigirem o mesmo horário único, emitir diagnóstico claro e sugestões concretas sem gerar choques.

### 2.3. Nível da Escola (Aba 1) e Pré-Preenchimento Automático da BNCC (Aba 3)
- Na **Aba 1 (Cadastro da Escola)**, adicionar o questionamento do **Nível da Escola**:
  - **Fundamental I** (Anos Iniciais — 1º ao 5º ano)
  - **Fundamental II** (Anos Finais — 6º ao 9º ano)
  - **Ensino Médio** (1º ao 3º ano / CEEP)
- De acordo com o nível cadastrado na escola, disponibilizar automaticamente as disciplinas oficiais da **Base Nacional Comum Curricular (BNCC)** correspondentes:
  - **Fundamental I:** Língua Portuguesa, Matemática, Ciências, História, Geografia, Arte, Educação Física, Ensino Religioso.
  - **Fundamental II:** Língua Portuguesa, Matemática, Ciências, História, Geografia, Língua Inglesa, Arte, Educação Física, Ensino Religioso.
  - **Ensino Médio:** Língua Portuguesa, Matemática, Física, Química, Biologia, História, Geografia, Filosofia, Sociologia, Língua Inglesa, Arte, Educação Física.
- Ao criar uma nova turma na Aba 3, oferecer opção (marcada por padrão) para já **pré-preencher as disciplinas da BNCC** do nível da escola, além de um botão rápido **`+ Carregar BNCC`** para turmas já criadas e autocompletar de disciplinas.

### 2.4. Limite de Aulas do Professor, Confirmação de Aula Extra e Relatório Completo
- Na **Aba 3 (Turmas e Disciplinas)**, monitorar continuamente a soma de aulas atribuídas a cada professor frente à sua carga horária cadastrada na Aba 2:
  - Indicar visualmente quando o professor **alcançar exatamente** seu limite programado (`20/20 aulas — Limite atingido`).
  - Ao tentar incluir ou atribuir aulas que ultrapassem o limite cadastrado do professor, **exigir confirmação explícita de Aula Extra** em diálogo claro (permitindo confirmar e registrar como Aula Extra ou cancelar).
  - Todas as aulas que excederem a quantidade cadastrada do professor devem ser contabilizadas e acusadas como **Aulas Extras**.
- Criar um **botão de Relatório de Aulas Programadas e Aulas Extras** (acessível no cabeçalho e nas Abas 2 e 3) que exibe:
  1. Tabela com **quantas aulas cada professor está programado** (Limite Cadastrado, Programadas, Aulas Normais, Aulas Extras, Saldo e Status);
  2. **Resumo geral da escola:**
     - **Quantidade total de aulas existentes na escola**;
     - **Quantidade de aulas cadastradas normalmente** (dentro do limite dos professores);
     - **Quantidade de aulas programadas como Aulas Extras** (e eventuais aulas sem professor);
  3. **Lista detalhada de QUAIS aulas estão programadas como Aulas Extras** (Professor, Turma, Turno, Disciplina, Qtd. de Aulas Extras), com opção de exportação para **Excel (.xlsx)** e **CSV**.

---

## 3. CRITÉRIOS ABSOLUTOS DE QUALIDADE
- **ZERO CHOQUES e ZERO ERROS** validados por um verificador independente após cada geração (choques de turma, choques de professor, sobreposição de relógio entre turnos, indisponibilidades, limites de dias/turnos do professor e horários obrigatórios de disciplinas).
- Migração automática segura em bancos SQLite já existentes.
- Bateria de testes automatizados cobrindo todas as regras e cenários extremos, seguida de compilação PyInstaller e atualização do atalho desktop.
