# planned_features.md

## 🚀 Planejamento de Funcionalidades Imediatas (MVP Pesquisa de Preços - Art. 23### 🤖 Arquitetura Agêntica & Backend (`google-antigravity` SDK)
- [x] **29/07 - Arquitetura Agêntica SDK Nativo `google-antigravity` L2**:
  - Mapeamento e testes com `LocalOpenAIAgentConfig` para roteamento multi-provedor (LiteLLM/RouterLLM) preservando fluxo agêntico completo (pensamentos, ferramentas, subagentes e compactação de 50k tokens). (Doc: [sdk_integration.md](file:///c:/Users/gusta/Documents/Antigravity%20Projects/inteligencia_licitacoes_ia/docs/architecture/sdk_integration.md)).
- [x] **29/07 - Consolidação e Manifest de Skills (`backend/app/skills/_registry.yaml`)**:
  - Consolidação de todas as 9 micro-skills no diretório do backend com manifest estruturado `_registry.yaml`.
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
---

## 🐛 Bugs Ativos & Ajustes Imediatos em Andamento (Sprint Atual)
- [x] **30/07 - Array de Itens Único por Contratação (`candidate.metadata_json`)**:
  - Garantir que cada candidate card processe e exiba rigorosamente seu próprio `item_list` único da API do PNCP extraído do seu `metadata_json`, eliminando fallbacks genéricos duplicados entre cards.
- [ ] **BUG - Estilo Visual Contínuo da Folha 2 Expandida (Sheet 2)**:
  - Refinar o CSS/transição da Folha 2 (Sheet 2) para que, ao expandir, permaneça visualmente grudada e contínua à Folha 1 (Sheet 1) sem parecer um elemento "separado" ou desconectado.
- [x] **30/07 - Fila Híbrida de Pré-busca de Itens do PNCP (`PNCPQueueEngine`)**:
  - Pré-busca em background: 1 candidato a cada 1s para as 3 primeiras contratações do workspace, desacelerando para 1 a cada 4s para os demais, com busca instantânea on-demand sob clique do usuário.
- [ ] **FEATURE - Thread Única do Maestro por Workspace (`sdk_conversation_id`)**:
  - Manter a memória da conversa (`sdk_conversation_id`) vinculada ao workspace inteiro, permitindo que o Maestro preserve o contexto da conversa entre múltiplos editas.
- [ ] **FEATURE - Exibição de Valores Brutos + Badges de Outliers no Relatório Art. 23**:
  - Exibir todos os preços brutos obtidos no PNCP no relatório de pesquisa de preços e destacar inconsistências estatísticas (outliers via $1.5 \times \text{IQR}$) com badges de alerta para decisão do usuário.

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

---

## 📜 Funcionalidades Antigas / Históricas (Oldly Implemented)

### 🛡️ Roteamento & Infraestrutura LLM
- [x] **Old - Roteador Híbrido de LLMs (LLM Router)**:
  - Roteamento e abstração via LiteLLM em [router.py](file:///c:/Users/gusta/Documents/Antigravity%20Projects/inteligencia_licitacoes_ia/backend/app/llm/router.py) com fallback automático, Exponential Backoff e Circuit Breaker.
- [x] **Old - Telemetria e Rastreamento de Tokens**:
  - Registro auditável de logs de chamadas (`LLMCallLog`) e estatísticas de uso.
- [x] **Old - Interface Drag-and-Drop do Router**:
  - Painel de reordenação dinâmica de prioridade de provedores LLM no frontend.
- [x] **Old - Suíte de Testes E2E (Tier 1 a Tier 4)**:
  - Infraestrutura de testes unitários e de integração em [backend/tests/](file:///c:/Users/gusta/Documents/Antigravity%20Projects/inteligencia_licitacoes_ia/backend/tests/).

### 📊 Ingestão PNCP, SLM & Relatório Art. 23
- [x] **Old - Disparo Simultâneo de 3 Queries Distintas**:
  - Derivação automática de termos correlatos para ampliação da amostragem PNCP e Atas RP em [workspace_service.py](file:///c:/Users/gusta/Documents/Antigravity%20Projects/inteligencia_licitacoes_ia/backend/app/services/workspace_service.py).
- [x] **Old - Pré-filtragem Preliminar via SLM**:
  - Classificação inicial de metadados por modelos leves (Gemini Flash) para ranqueamento (MATCH / PARTIAL / DISCARD).
- [x] **Old - Emissão do Relatório Consolidado de Pesquisa de Mercado (Art. 23)**:
  - Endpoint de geração do relatório em Excel `.xlsx` (3 abas), PDF e JSON, incluindo cálculo estatístico (média, mediana, P25, P75, desvio padrão).
- [x] **Old - Pipeline de Extração de Texto de PDFs**:
  - Módulo de leitura inteligente e extração de texto de anexos licitatórios.
- [x] **Old - Backup Autônomo com Sincronização Dupla no Google Drive**:
  - Módulo em [backup.py](file:///c:/Users/gusta/Documents/Antigravity%20Projects/inteligencia_licitacoes_ia/backend/app/services/backup.py) para proteção dos bancos SQLite e cache de PDFs.
