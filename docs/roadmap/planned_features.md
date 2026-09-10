# planned_features.md

> **Arquivo histórico.** Os marcadores abaixo retratam momentos diferentes do produto e
> não são a fonte canônica do backlog atual. A auditoria de 2026-09-10, com o destino de
> cada ideia ainda aberta, está em
> [`planned_features_audit_2026-09-10.md`](planned_features_audit_2026-09-10.md).
> Use as issues vinculadas naquela matriz para planejamento e implementação.

[x] completely implemented
[-] partially implemented
[ ] not implemented
[!] pending discussion before implementation

## 🚀 Planejamento de Funcionalidades Imediatas (MVP Pesquisa de Preços - Art. 23### 🤖 Arquitetura Agêntica & Backend (`google-antigravity` SDK)
- [x] **29/07 - Arquitetura Agêntica SDK Nativo `google-antigravity` L2**:
  - Mapeamento e testes com `LocalOpenAIAgentConfig` para roteamento multi-provedor (LiteLLM/RouterLLM) preservando fluxo agêntico completo (pensamentos, ferramentas, subagentes e compactação de 50k tokens). (Doc: [sdk_integration.md](file:///c:/Users/gusta/Documents/Antigravity%20Projects/inteligencia_licitacoes_ia/docs/architecture/sdk_integration.md)).
- [x] **29/07 - Consolidação e Manifest de Skills (`backend/app/skills/_registry.yaml`)**:
  - Consolidação de todas as 9 micro-skills no diretório do backend com manifest estruturado `_registry.yaml`
- [x] **30/07 - Especificação do System Prompt do Maestro (Via `/grill-me`)**:
  - Definição do protocolo de extração factual e compilação de auditoria, entrega de payloads via `salvar_analise_candidato`, regra de não-alucinação em preços e exclusão de itens incompletos do cálculo estatístico do Art. 23. (Doc: [maestro_agent_prompt_spec.md](file:///c:/Users/gusta/Documents/Antigravity%20Projects/inteligencia_licitacoes_ia/docs/architecture/maestro_agent_prompt_spec.md)).
- [x] **30/07 - Botão Pill do Maestro (`💬 Maestro AI`) & Painel Lateral Oculto por Padrão**:
  - Launcher do Maestro como cute pill button fixo no canto inferior direito com animação de pulso e transição suave.
- [x] **30/07 - Tipografia Raleway & Esquema Autêntico PNCP (5 Linhas Raleway, Rótulos em Negrito, Sem Emojis)**:
  - Importação global da fonte `'Raleway'`, remoção de emoticons nos cards, cabeçalho de 5 linhas com rótulos em negrito e painel lateral direito de botões `[ Análise Maestro ]` e `[ Detalhes & Arquivos ]`.
- [x] **30/07 - Link Direto para o PNCP no Modal de Detalhes**:
  - Botão com link externo direto para a página oficial do edital no portal do PNCP (`https://pncp.gov.br/app/editais/{numero_controle_pncp}`) no modal de Detalhes.
- [x] **30/07 - Descrição em Parágrafo Contínuo com Clamp de 3 Linhas (`line-clamp-3`)**:
  - Descrição do objeto iniciando na mesma linha do rótulo `Objeto:`, limitada a 3 linhas com clique para expandir/recolher in-place.
- [x] **30/07 - Integração com a API de Itens do PNCP (`list_licitacao_itens`)**:
  - Mapeamento e consumo das rotas oficiais `/api/pncp/v1/orgaos/{cnpj}/compras/{ano}/{sequencial}/itens` e `/consulta/v1`.
- [x] **30/07 - Unificação Visual do Sistema de Design PNCP no App Integrado**:
  - Aplicação global da fonte `'Raleway'`, padronização de rótulos em negrito, cards em fundo slate neutro (`#f8fafc`), remoção de emoticons/emojis e alinhamento em todos os painéis (`PreviewPanel`, `ReportModal`, `WorkspacePage`, `CriteriaPanel`, `AgentChatWindow`, `BatchControls`).
- [ ] **30/07 Context to the AI Orchestrator**
  - The agent has the following global metrics, and no tools/skils!!!! This feature is a long-horizon planning feature to discuss the tools/skills/mcp the agent will have access to.
    total_candidatos: int
    total_avaliados: int
    total_pendentes: int
    total_matches: int
    contagem_triagem: int
    contagem_sinalizacoes_usuario: int
    From these, we will only keep total_candidatos. I want you to read what is currently available in the database and the PNCP API and help me design/choose tools/skills
- [ ] Make all UI thingies antigravity has (tools, ., .., ..., a user message - a Worked for 9s - response feature a cool, presented cool markdown feature)
- [ ] Make Deep Analysis 'Análise Maestro' work
- [ ] **30/07 Enable editing chat history**
  - Enable editing any previous message in chat history, enable clearing chat history
- [ ] UI update, more to be closer to multiple chats.
---

## 🐛 Bugs Ativos & Ajustes Imediatos em Andamento (Sprint Atual)
- [x] **30/07 - Thread Única do Maestro por Workspace (`sdk_conversation_id`)**:
  - Preservação e hidratação da memória da conversa (`sdk_conversation_id`) vinculada ao workspace no backend SQLite e `MaestroRuntimeAdapter.js`, permitindo que o Maestro mantenha contexto entre múltiplos editas e sessões.
- [x] **30/07 - Consolidação do Cabeçalho em Linha Única (`CandidateQueue.jsx`, `BatchControls.jsx`)**:
  - Removida a barra de 'Triagem Lote' redundante de `BatchControls.jsx`. Consolidados em **1 única linha de cabeçalho**: contador de resultados `Todos (200)` à esquerda, botão `Baixar Anexos ZIP` e campo de `Busca Instantânea` alinhados à direita. Removidos os seletores legados de triagem por lote.
- [x] **30/07 - Remoção Total de Reordenação/Pré-filtro & Preservação da Ordem de Relevância PNCP**:
  - Reordenação (pré-filtragem) totalmente removida do codebase. As contratações são mantidas estritamente na ordem de busca por relevância do PNCP, com resultados do termo principal (`objeto`) posicionados em primeiro lugar, seguidos pelos resultados dos sinônimos técnicos em sua ordem de busca, com deduplicação ativa por número de controle PNCP.  
- [x] **30/07 - Sincronização Global da Interface com Design System & TypeUI (`typeui-fundamentals`)**:
  - Sincronização completa de todas as páginas da aplicação (`HomePage`, `WorkspacePage`, `ConfigPage`, `LLMStatusBar`, modais e cards) para o sistema de design unificado. Padronizadas a tipografia (`Raleway` para títulos, `Inconsolata` para metadados/rótulos, `Raleway` para corpo), tokens de cores PNCP, hierarquia de cards `.codex-card` e botões `.codex-pill-btn`.  
- [x] **30/07 - Fila Híbrida de Pré-busca de Itens e Metadados do PNCP (`PNCPQueueEngine`)**:
  - Arquitetura de 3 Camadas de Temporização (1s para Top 3, 4s para 4-15, e 7s para cauda longa até a última contratação), correção de rota endpoint FastAPI (`/candidate/{id}` eliminando sufixo `/detail` que gerava 404 Not Found), com auto-início consistente ao abrir/reabrir workspaces, otimização de requisições de fundo (`fetch_files=False`), limpeza e reset de fila ao sair do workspace, busca instantânea on-demand e retentativas com backoff exponencial (1s, 2s, 4s, 7s).  
- [x] **Integração do Chat Maestro ao NotebookLM via MCP/API Direct**:
  - Conectar a thread principal de chat do Maestro (`AgentChatWindow.jsx`) diretamente à API/MCP do NotebookLM para Q&A e análise profunda de anexos PDF.
- [x] **30/07 - Estabilização de Viewport e Hidratação In-Place de Cards**:
  - Atualizações de informações nos cards (metadados, valores e análise profunda) preenchem os dados estritamente *in-place*, desativando animações FLIP em re-renders de estado e travando a posição do scroll da viewport.  
- [x] **30/07 - Três Estados de Valor Estimado & Exibição de Valor Homologado**:
  - `Valor Estimado`: Padronizado nos 3 estados válidos (`Valor capturado`, `Sigiloso`, ou `Não capturado`).
  - `Valor Homologado`: Adicionado campo dedicado exibindo o valor capturado (ou `R$ 0,00` quando ainda não homologado) ou `Não capturado`.  
- [ ] **FEATURE - Exibição de Valores Brutos + Badges de Outliers no Relatório Art. 23**:
  - Exibir todos os preços brutos obtidos no PNCP no relatório de pesquisa de preços e destacar inconsistências estatísticas (outliers via $1.5 \times \text{IQR}$) com badges de alerta para decisão do usuário.
- [ ] **Busca Instantânea em Todos os Metadados (Alternável)**:
  - Permitir alternar a busca instantânea para pesquisar em todos os campos de metadados dos editas.
- [x] **30/07 Bug: PNCP link not working**:
	- Parsing de `numero_controle_pncp` corrigido (ex: `91553966000101-1-000052/2026` para `https://pncp.gov.br/app/editais/91553966000101/2026/52`) no frontend e backend.
- [ ] 30/07 Reasoning content is not showing as specced in this document
- [ ] 30/07 Enable streaming for all LLM interactions
- [ ] Make the chat window alway come to bottom

---

## 🔮 Funcionalidades Futuras / Backlog de Inovação (Pós-MVP de Pesquisa de Preços)

### 🎨 Micro-Animações & Flare Visual (Backlog)
- [ ] **Animações Fluidas & Integração Framer Motion**:
  - Micro-animações avançadas de elevação fisica, transição morphing do pill para o chat e badges dinâmicos.
- [ ] **Consolidação Futura da Interface em Botões Primários Simplificados**.

---

### 🤖 Inteligência Agêntica & Comportamento Proativo (Doc: `agent_behavior_and_ui_roadmap.md`)
- [ ] **Adopção Nativa do SDK `google.antigravity` Layer 2 (`Conversation`)**:
  - Migrar a execução do Maestro para o `Conversation` do SDK nativo (gestão de pensamento, auto-compactação de 50k tokens e retomada via `sdk_conversation_id`).
- [ ] **Pesquisa Profunda Agnóstica de Modelo (Deep Research ReAct Loop)**:
  - Loop ReAct nativo agnóstico a modelos (Gemini Flash/Pro, Claude, GPT-4o) utilizando ferramentas locais e PNCP sobre metadados estruturados (`/itens` e `/resultados`) e arquivos anexos.
- [ ] **Modo Benchmarking & ETP (Estudos Técnicos Preliminares)** (Doc: [wayfinder_benchmarking_map.md](file:///c:/Users/gusta/Documents/Antigravity%20Projects/inteligencia_licitacoes_ia/docs/roadmap/wayfinder_benchmarking_map.md)):
  - Dossiê empírico com 3 cards de alto nível, chips proativos de 1-clique e geração de minuta de ETP (.docx / PDF).
- [ ] **Modo Memória (Domain Clustering no NotebookLM Pro)**:
  - Alternador de escopo de busca para até 200 fontes por caderno no acervo temático.
  - [ ] **Seleção Multi-modal de Workspaces & Lixeira Retentiva (30 Dias)**:
  - Expurgo retentivo de 30 dias para workspaces excluídos.
- [ ] **Nome do Agente Maestro**
  - Encontrar um nome mais legal para o agente que ajuda o usuário
  - Pensar em umas formas de interação proativa, tipo umas dicas (notifications), tipo o antigo Clippy do Word 97.

---

### Data collection
- [ ] Implement a debug mode, callable via run_local.py
- [ ] In debug mode, log PNCP API requests with time of request, and fails, as to be able to perform a profiling of rates.

## 📜 Funcionalidades Antigas / Históricas (Oldly Implemented)

- [x] **30/07 - Array de Itens Único por Contratação (`candidate.metadata_json`)**:
  - Garantir que cada candidate card processe e exiba rigorosamente seu próprio `item_list` único da API do PNCP extraído do seu `metadata_json`, eliminando fallbacks genéricos duplicados entre cards.
- [x] **30/07 - Arquitetura de Card Único & Expansão via Clique no Card (`CandidateCard.jsx`)**:
  - Unificação da estrutura do card em contêiner único (`single-card-container`), remoção completa do elemento de barra de puxador (`handlebar`), e expansão simultânea do texto do objeto e da tabela de itens ao clicar em qualquer lugar do card.

### 🛡️ Roteamento & Infraestrutura LLM
- [x] **Old - Roteador Híbrido de LLMs (LLM Router)**:
  - Roteamento e abstração via LiteLLM em [router.py](file:///c:/Users/gusta/Documents/Antigravity%20Projects/inteligencia_licitacoes_ia/backend/app/llm/router.py) com fallback automático, Exponential Backoff e Circuit Breaker.
- [x] **Old - Telemetria e Rastreamento de Tokens**:
  - Registro auditável de logs de chamadas (`LLMCallLog`) e estatísticas de uso.
- [x] **Old - Interface Drag-and-Drop do Router**:
  - Painel de reordenação dinâmica de prioridade de provedores LLM no frontend.
- [x] **Old - Suíte de Testes E2E (Tier 1 a Tier 4)**:
  - Infraestrutura de testes unitários e de integração em [backend/tests/](file:///c:/Users/gusta/Documents/Antigravity%20Projects/inteligencia_licitacoes_ia/backend/tests/).
- [ ] Migrate from using RouterLLM to LiteLLM Gateway or LiteLLM Proxy

### 📊 Ingestão PNCP, SLM & Relatório Art. 23
- [x] **Old - Disparo Simultâneo de 3 Queries Distintas**:
  - Derivação automática de termos correlatos para ampliação da amostragem PNCP e Atas RP em [workspace_service.py](file:///c:/Users/gusta/Documents/Antigravity%20Projects/inteligencia_licitacoes_ia/backend/app/services/workspace_service.py).
- [x] **30/07 - Simplificação da Barra de Triagem (`BatchControls.jsx`)**:
  - Removidos os botões legados `Lote LLM: OFF`, `Auto: OFF`, `Triar 20`, `Triar 50` e `Auto-100`, mantendo a barra de ferramentas limpa com o botão primário `Baixar Anexos ZIP`.
- [x] **Old - Pré-filtragem Preliminar via SLM**:
  - Classificação inicial de metadados por modelos leves (Gemini Flash) para ranqueamento (MATCH / PARTIAL / DISCARD).
- [x] **Old - Emissão do Relatório Consolidado de Pesquisa de Mercado (Art. 23)**:
  - Endpoint de geração do relatório em Excel `.xlsx` (3 abas), PDF e JSON, incluindo cálculo estatístico (média, mediana, P25, P75, desvio padrão).
- [x] **Old - Pipeline de Extração de Texto de PDFs**:
  - Módulo de leitura inteligente e extração de texto de anexos licitatórios.
- [x] **Old - Backup Autônomo com Sincronização Dupla no Google Drive**:
  - Módulo em [backup.py](file:///c:/Users/gusta/Documents/Antigravity%20Projects/inteligencia_licitacoes_ia/backend/app/services/backup.py) para proteção dos bancos SQLite e cache de PDFs.
