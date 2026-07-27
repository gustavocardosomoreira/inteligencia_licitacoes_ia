# features.md

## 🚀 Planejamento de Funcionalidades Futuras

### 🔬 Otimização de Custo & Benchmark de Triagem
- [x] **Engenheirar testes de chamadas em grupo de filtragem**
- [x] Reasoning effort personalizado por chamada LLM

---

### 🛡️ Engenharia Reversa da API do PNCP
- [ ] **Suíte de Testes de Comportamento Oculto**:
  - [ ] Validar suporte nativo a operadores booleanos (`AND`, `OR`, `-termo`).
  - [ ] Mapear lematização/stemming (ex: "pavimentação" vs "pavimento").
  - [x] Testar peso de relevância de campos (Título/Descrição vs. Arquivos Anexos).
  - [x] Análise de eficácia: Elasticsearch vs. Pré-filtragem (LLM) vs. HelBERT.

---

### 🤖 Arquitetura de Agentes & Análise Profunda
- [x] **Orquestrador Maestro & Subagentes (RouterLLM Tier System com Gemini Pro + Flash Workers + Micro-Skills)**
- [ ] **Migração do Orquestrador Maestro para o SDK Nativo `google-antigravity`**:
  - Refatorar a classe `MaestroAgentService` (`backend/app/services/maestro_agent.py`) para instanciar o orquestrador via `from google.antigravity import Agent, LocalAgentConfig, CapabilitiesConfig`.
  - Conectar os eventos de raciocínio/pensamentos do SDK (`response.thoughts` e `response.tool_calls`) diretamente ao gerador SSE de `analysis_stream.py`.
- [x] **Análise Profunda dos Arquivos da Contratação**:
  - [x] Pipeline de Extração de Texto.
  - [x] Análise em 2 Fases (Varredura SLM rápida + Análise Profunda HITL).
  - [x] Micro-Skills Modulares (extrair_texto_pdf, extrair_precos, analisar_escopo, comparar_specs, avaliar_compatibilidade).
  - [x] Componente HITL, Streaming SSE & Checkpoints.
  - [x] UX de Verificação Agêntica (DeepAnalysisView, PdfCitation, Badge Desatualizada).
- [x] **Evolução da Ingestão e Buscas (Fase Inicial)**:
  - [x] Garantir o disparo simultâneo e consistente de **3 queries distintas** (baseadas na compreensão do objeto e sinônimos) no PNCP e Atas RP, integrando os resultados num pool único de candidatos.
  - [x] Enriquecimento de Metadados PNCP & Triagem Adaptativa (Top-K seleção inteligente de itens, Suporte a Resultados/Vencedores de itens, Diretriz de Ruído de Itens em Prompts e extração de prazos `dataEncerramentoProposta`).
- [x] **Integração NotebookLM & Roteamento**:
  - [x] Consolidar o acionamento híbrido: particionamento de queries (Chunked Map-Reduce) para API do NotebookLM vs. Workers Locais (Flash).
  - [x] Integração de Banco de Arquivos Filtrados (conectar os aprovados à API do NotebookLM).
  - [x] Descompactação automática e recursiva de pacotes (.zip, .7z, .rar) para extração de todos os documentos internos antes do envio ao NotebookLM / RAG Local.
  - [x] O agente ORCHESTRATOR/Maestro DEVE utilizar um modelo forte do Google (Gemini Pro).
  - [ ] Inserir os exemplos do `manual_classificacao_objetos.md` nos prompts do classificador / app.

- [x] **Orçamentação e Fechamento (Fase 3 — Relatório de Síntese Consolidado)**:
  - [x] `gerar_relatorio` — Micro-skill para síntese consolidada.
  - [x] Endpoint de geração do relatório consolidado (Excel `.xlsx` 3 abas, PDF e JSON) de Pesquisa de Mercado (Art. 23).
  - [x] Cálculo estatístico automático (média, mediana, P25, P75, desvio padrão) com base no rol de candidatos consolidados (preservando decisões de aceitação de 50%+ de similaridade pelo usuário).
  - [x] Consolidação do relatório com embasamento técnico auditável e citações literais aos documentos pesquisados.

---

### ⚡ Resiliência & Tratamento de Rate Limits
- [x] **Exponential Backoff e Circuit Breaker no Roteador**
- [x] Rastreamento de tokens e status de LLM

---

### 🎨 Frontend & UI/UX Improvements
- [ ] **Reformulação do Layout de Espaço Vertical (Maestro Agent vs Fila de Contratações)** (Doc: [ui_layout_redesign_spec.md](file:///home/gustavo/Documentos/Antigravity%20Projects/inteligencia_licitacoes_ia/docs/architecture/ui_layout_redesign_spec.md)):
  - **⭐ Ideia 4 (PRINCIPAL SELECIONADA - Modo Pesquisa de Preços)**: Widget Flutuante / Command Bar no rodapé (Raycast `Cmd+K`) + Modal Glassmorphic de Checkpoint sobrepondo a tela apenas durante decisões ativas, deixando 100% da altura para a Fila de Contratações.
  - **🛡️ Ideia 1 (OPÇÃO ALTERNATIVA PRESERVADA)**: Chat do Maestro em gaveta lateral retrátil (slide-over / overlay) sobrepondo-se à lista para interações ativas e recolhendo-se quando ocioso.
  - *Outras alternativas exploradas*: Ideia 2 (Abas de Modo), Ideia 3 (Divisor Redimensionável), Ideia 5 (Layout Colunar Lado a Lado).

- [ ] **Filtro em Tempo Real (Live Filter)**: Adicionar busca/filtro de texto dinâmico na listagem de contratações (filtro instantâneo conforme digitação no dashboard).
- [ ] **Design Responsivo (Mobile & Desktop)**: Otimizar o layout da aplicação para renderização responsiva adaptada para telas de celulares, tablets e PCs.
- [ ] **Tabela de Objetos / Especificações em Card Dropdown (Extraída via IA)**: Extrair a tabela de objetos/itens e suas especificações detalhadas utilizando IA (pipeline SLM/LLM) e exibi-la como um card expansível (dropdown/accordion) acoplado à contratação (na fase de pré-filtragem ou análise profunda).

- [x] Transformar a ordenação do RouterLLM (atualmente botões up/down) em uma interface **Drag-and-Drop**.
- [x] Atualizar o aplicativo para o **CLEAN design** (via `awesome-design-skills`), priorizando um visual mais premium e menos denso, corrigindo o desperdício de espaço vertical.
- [x] Corrigir bug de Contexto/Agente: O agente se perde na contagem total de matches do workspace (ex: responde 10 quando na verdade são 29) devido a múltiplas sessões de varredura.


---

### 🗑️ Gerenciamento de Workspaces & Lixeira Retentiva (Home Screen)
- [ ] **Seleção Multi-modal de Workspaces na Home**:
  - **Drag-to-select (Caixa de Seleção por Arrasto)**: Seleção retangular por arrasto do mouse sobre o grid de cards de workspaces.
  - **Seleção via Teclado & Teclas Modificadoras**: Suporte a `Ctrl`/`Cmd` + Clique (alternar seleção individual), `Shift` + Navegação por Setas (`ArrowKeys`) / `Space` (seleção contínua e foco).
- [ ] **Modal Obrigatório de Confirmação**:
  - Exibição de dialog/modal interativo listando a quantidade e o nome/descrição dos workspaces selecionados antes de mover para a lixeira.
- [ ] **Lixeira Retentiva de 30 Dias (Soft Delete & Auto-Purge)**:
  - **Soft Delete**: Adição do campo `deleted_at` no modelo `Workspace`. Workspaces excluídos são removidos da listagem principal e movidos para a Lixeira.
  - **Visão da Lixeira (Trash Can)**: Aba ou modal de visualização dos workspaces na lixeira com opção de **Restaurar** ou **Excluir Definitivamente**.
  - **Expurgo Automático de 30 Dias**: Worker/Cron em segundo plano que purga permanentemente workspaces com `deleted_at` superior a 30 dias.

---

### 💬 IA Chat Agent & Interatividade UI (Bugs & UX)
- [ ] **BUG: Maestro informa "nenhum edital compatível" quando a etapa de pré-filtragem não foi executada**:
  - Investigar e corrigir falha na busca/fallback do Maestro quando a pré-filtragem preliminar de metadados não foi acionada previamente no workspace.
- [ ] **BUG: A Licenciamento de software antivírus corporativo sempre continua aparecendo**:
  - Investigar e corrigir a persistência ou resurgimento indesejado do workspace/contratação "Licenciamento de software antivírus corporativo" na listagem principal.

- [ ] **Adoção de Biblioteca Open-Source de Chat UI (`assistant-ui` / Vercel AI SDK UI)**:

  - Submeter a interface do Chat a uma biblioteca React open-source dedicada (ex: `assistant-ui` ou `ai-elements`), evitando refazer a roda.
  - Oferece nativamente: container de mensagens com scroll automático sem overflow, suporte a Markdown e tabelas, componente de raciocínio colapsável (`<Reasoning />` / `Thinking` accordion), renderização de tool calls (generative UI) e histórico de conversa.
- [ ] **Overflow de Texto e Scroll**: Corrigir estouro de texto na janela do chat do agente.
- [ ] **Ocultar/Colapsar Passos do Agente**: Colapsar por padrão os passos de execução interna do agente no accordion do chat (estilo Antigravity UI / Chain-of-Thought).
- [ ] **Renderização de Tabelas Markdown**: Exibir tabelas Markdown com formatação responsiva e estilizada.
- [ ] **Respostas Diretas sem Wrapper JSON**: Ajustar o prompt/output parser do agente para que perguntas pontuais (ex: "quais veículos estão previstos? forneça a tabela") retornem a tabela/resposta limpa sem envolver em objetos JSON com metadados.
- [ ] **Persistência do Histórico de Conversas**: Implementar retenção e carregamento do histórico de conversas entre sessões do chat do agente.
- [ ] **Ações Bidirecionais Agente <-> UI (Tools/Highlight)**: Permitir que o agente interaja ativamente com o dashboard (ex: ressaltar/destacar cards de contratações específicos, aplicar filtros, rolar a página até itens citados).
- [ ] **Unificação da Interface do Agente (UX Single-Agent / Agente Maestro único)**:
  - Eliminar a duplicidade de interfaces (atualmente campo "Peça uma tarefa ao agente" e painel suspenso "Agente Maestro") unificando em uma **única janela de chat central do Agente Maestro**.
  - O acionamento da "Análise Profunda (Lote)" passa a ser uma Task disparada dentro da thread de chat única, exibindo passos recolhidos e checkpoints HITL diretamente na conversa.
- [ ] **Regra de Domínio da Pesquisa de Mercado (Art. 23) & Foco em Especificações**:
  - O foco da análise é estritamente **Especificações Técnicas** e **Preço dos Itens Iguais/Análogos**. Ruídos como prazos de entrega ou competitividade ME/EPP devem ser desconsiderados na pesquisa de mercado.
- [ ] **Lógica Simplificada de HITL no Chat (Gatilhos Específicos + 2-3 Opções + 1 Inputável)**:
  - **Aprovação Automática**: Candidatos com `MATCH 100%` ou alta similaridade (>= 80%) são aceitos automaticamente para a pesquisa sem paradas burocráticas.
  - **Gatilho 1 (Dúvida em Match Parcial/Análogo < 80%)**: Acionado quando um item tem similaridade parcial (< 80%) e a IA necessita da decisão do usuário para aceitá-lo ou não na composição do quórum do Art. 23 (ex: 2 a 3 botões: `[ Aceitar Parcial (70%) ]`, `[ Manter Apenas MATCH 100% ]`, `[ Buscar Mais ]` + 1 campo livre).
  - **Gatilho 2 (Ausência / Quórum Insuficiente de Resultados)**: Acionado quando a busca não encontra resultados ou o quórum é insuficiente, perguntando qual caminho seguir em vez de encerrar a análise de forma cega (ex: `[ Expandir Queries ]`, `[ Incluir Atas RP ]`, `[ Alterar Objeto ]` + 1 campo livre).

- [ ] **Revamp Visual dos Cards (Mais Visual & Menos Textual - Futuro)**:
  - Redesenhar os cards de contratação no dashboard para priorizar a organização visual, posição espacial e estrutura gráfica sobre texto denso.
  - Reduzir o tamanho das badges e compactar elementos textuais.
- [ ] **Comunicação Clara e Sem Textão (Linguagem Simples)**:
  - A IA deve comunicar-se com o usuário de forma direta e didática (sem blocos gigantes de texto / "textão"), respeitando o tempo do comprador.
- [ ] **Adaptação de Anglicismos (Futuro)**:
  - Manter o uso atual de termos como `MATCH` por enquanto. A localização completa para o português/dicionário licitatório fica reservada para uma etapa futura de polimento.
- [ ] **Conservação de Dados Incremental (Acúmulo Crescente de Amostras)**:
  - Garantir que nenhum candidato analisado seja apagado ou descartado ao alterar ou relaxar os critérios de aceitação.
  - O banco de dados do workspace cresce continuamente em quantidade e qualidade, preservando itens idênticos (100%) enquanto permite incorporar itens análogos para fechar quórum.

- [ ] **Onboarding Inicial do Usuário**: Criar um fluxo intuitivo de recepção e instrução de uso na primeira interação do usuário com o agente/workspace.
- Documentação técnica detalhada no artefato: [assistant_ui_architecture.md](file:///home/gustavo/.gemini/antigravity/brain/7660e0d5-0186-4b10-bb5e-671d27e097c9/assistant_ui_architecture.md).





---

### 🐛 Correções no Workflow Agêntico (Análise Profunda)
- [ ] **Bug da Análise Profunda em Lote ("0 contratações analisadas")**:
  - Investigar e corrigir falha onde o acionamento do botão "Análise Profunda (Lote)" relata `0 contratações com documentação rica` e, ao prosseguir com "Continuar / Expandir" ou "Redirecionar Foco" (ex: informando "pesquise pela tabela dos carros"), finaliza com `Análise profunda concluída: 0 contratações analisadas`.
  - Garantir varredura robusta dos documentos vinculados às contratações, suporte a fallback quando metadados de documentação rica não estiverem pré-classificados, e exibição clara dos cards analisados ou mensagens de diagnóstico explicativas.

