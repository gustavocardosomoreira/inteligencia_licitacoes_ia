# Project: Inteligência de Licitações IA — Arquitetura Agêntica Híbrida & Roteamento (Art. 23)

> [!WARNING]
> **Status: HISTORICAL SNAPSHOT.** This file preserves an earlier architecture and
> milestone description. Its fixed layout, NotebookLM-first engine, reasoning-event
> wording and milestone statuses are not current authority. Resume from
> [`docs/handoffs/wave2-final-handoff.md`](docs/handoffs/wave2-final-handoff.md), then
> read `CONTEXT.md`, accepted ADRs and active specs listed there. Do not implement
> from the sections below without reconciling them with those sources.

## Visão Geral & Arquitetura Macro
O **Inteligência de Licitações IA** é uma plataforma híbrida projetada para automatizar, acelerar e estruturar o processo de **Pesquisa de Mercado (Art. 23 da Lei 14.133/2021)** e **Benchmarking de Estudos Técnicos Preliminares (ETP)** a partir do Portal Nacional de Contratações Públicas (PNCP) e Atas de Registro de Preços.

### 1. Harness Agêntico Native (`google-antigravity` SDK) & Roteamento (`RouterLLM`)
- **SDK Native `google.antigravity`**: O backend utiliza o SDK nativo como *harness agêntico* de alto nível para gerenciar conversa, ferramentas, compactação, interações suportadas e trajetórias filhas. Somente atividade segura e normalizada é projetada para a aplicação.
- **LLM Router (`RouterLLM`)**: Todas as chamadas reais aos modelos passam pelo `RouterLLM`, preservando tiers por papel (`maestro` para planejamento/orquestração e `worker` para tarefas leves), fallback, circuit breaker e telemetria. O modelo primário pode ser Flash-class; workers usam o modelo mais leve que satisfaça a tarefa.

### 2. Interface Híbrida Agêntica (`assistant-ui` & Redesign Ideia 4)
- **Engine `@assistant-ui/react` (Modo Completo)**: O frontend utiliza a biblioteca `@assistant-ui/react` em Modo Completo (`<Thread>`, `<Composer>`, `<AssistantRuntimeProvider>`) estilizada com CSS customizado (Glassmorphism), oferecendo scroll automático sem overflow, suporte a tabelas Markdown e passos de raciocínio colapsáveis (`<Reasoning>`).
- **Redesign de Espaço Vertical (Ideia 4)**:
  - *Fila de Contratações em Altura Total (100vh)*: Visualização sem contenções de scroll.
  - *Barra de Comando Flutuante (`Floating Command Bar`)*: Pílula central no rodapé (estilo Raycast / Cursor `Cmd+K`) para entrada contínua de comandos ao Agente Maestro.
  - *Modal Glassmorphic de Checkpoint*: Modal central com efeito de vidro fosco (`backdrop-filter: blur(12px)`) ativado para decisões HITL.
  - *Seletor de Layout*: Opção para alternar para a Ideia 1 (Gaveta Lateral / Slide-over Overlay Drawer).

### 3. Persistência de Conversa & Estado do Workspace
- **Thread Completa Persistida**: O histórico de conversas é mantido de forma persistente cross-session. Ao carregar um workspace, a thread de mensagens é hidratada do backend.
- **Modelo de Dados**: O modelo `Workspace` armazena o `sdk_conversation_id` para retomar sessões do SDK. As mensagens são sincronizadas na tabela `workspace_chats` através dos endpoints REST `GET/PUT /api/workspaces/{workspace_id}/chat`.

### 4. Regras de Domínio, Quórum Art. 23 e HITL Agêntico
- **Preservação do Rank Natural PNCP**: A origem e a posição natural retornadas pelo PNCP são preservadas após deduplicação. A agenda de trabalho pode priorizar intenção explícita, prioridade do usuário e avaliações atuais da pesquisa sem reescrever esse rank de origem ou descartar candidatos irreversivelmente. A pré-triagem automática por SLM e o ranking legado são retirados conforme ADR-014; quick viability permanece determinística e consultiva.
- **Análise Profunda & Evidência Válida**: O agente compara itens contra a revisão ativa do Referencial da Pesquisa. Observações com evidência verificável e similaridade $\ge 0.8$ podem integrar o conjunto elegível; um candidato não equivale automaticamente a um preço válido.
- **Meta 5 / Mínimo 3**: A aquisição busca idealmente 5 observações diretamente válidas de fontes distintas. Com 3 ou 4, pode gerar relatório com limitação explícita; abaixo de 3, expande a busca de forma limitada e solicita direção quando as rotas razoáveis se esgotam.
- **Homologado Primeiro**: A política organizacional prefere preços homologados e estende a busca antes de complementar com preços estimados oficialmente publicados, sempre preservando e divulgando a base de cada observação.
- **Objetivo Direcional Auditável**: Objetivos centrais, superiores, inferiores ou em faixa podem orientar busca e metodologia, mas nunca alteram validade nem ocultam evidência contrária.
- **Client Tool Calls (Unidirecionais / Fire-and-Forget)**: Ações emitidas pela IA para interagir com a tela (`destacar_candidato`, `filtrar_lista`, `rolar_para_card`) são enviadas via SSE e executadas pelo cliente sem bloquear o raciocínio do agente.
- **Análise Sob Demanda**: O botão individual (`🔬 Análise`) cria a mesma intenção visível e auditável que uma instrução equivalente no chat, priorizando a contratação sem criar um orquestrador separado.

### 5. Engine Primária de Documentos (NotebookLM) & Fallback Local
- **Google NotebookLM (`NotebookLMDeepAnalysisTool`)**: Engine primária para leitura e extração de editais massivos em PDF/ZIP/7z. A UI exibe o status de execução da ferramenta enquanto a chamada RPC em lote é executada no Google.
- **Fallback Local (`LocalDeepAnalysisTool`)**: Acionado automaticamente se a API do NotebookLM falhar ou expirar. Utiliza extração PyPDF e subagentes locais Gemini Flash (workers) para manter 100% de disponibilidade.

---

## Marcos de Desenvolvimento (Milestones)

| # | Nome | Escopo | Dependências | Status |
|---|---|---|---|---|
| M1 | Suíte de Testes E2E | Infraestrutura de testes e suíte E2E em `backend/tests/` | Nenhum | CONCLUÍDO |
| M2 | Roteador LLM | `RouterLLM` via LiteLLM, fallback resilience e provedores em `backend/app/llm/router.py` | M1 | CONCLUÍDO |
| M3 | Workflow HITL Base | Grafo de estados e checkpoints SQLite em `backend/app/workflows/hitl.py` | M2 | CONCLUÍDO |
| M4 | Stream SSE & Varredura | Streaming de análise em tempo real e fallback de "0 contratações" em `analysis_stream.py` | M3 | CONCLUÍDO |
| M5 | Agente Maestro SDK (`google.antigravity`) | Refatoração para SDK nativo `google.antigravity` com `thoughts`, `tool_calls` e `compaction_threshold` | M4 | EM ANDAMENTO |
| M6 | UI Agêntica `@assistant-ui/react` | Integração em Modo Completo, Ideia 4 Layout (Floating Bar + Modal Glassmorphic) e persistência `workspace_chats` | M5 | EM ANDAMENTO |
| M7 | Relatório Síntese Art. 23 | Micro-skill de orçamentação, cálculo estatístico (média/mediana/P25/P75) e exportação Excel/PDF | M6 | CONCLUÍDO |

---

## Layout de Código e Módulos Principais

- `backend/app/services/maestro_agent.py`: Serviço do Agente Maestro utilizando o SDK nativo `google.antigravity` e `RouterLLM`.
- `backend/app/api/analysis_stream.py`: Gerador SSE de streaming em tempo real, repassando eventos de `thoughts`, `tool_calls` e `checkpoint`.
- `backend/app/services/notebooklm_service.py`: Serviço de integração com NotebookLM e análise profunda.
- `backend/app/llm/router.py`: Roteador LiteLLM com tiers `maestro` (Pro) e `worker` (Flash), circuit breaker e telemetria.
- `backend/app/api/workspace_endpoints.py`: Endpoints REST para gerenciamento de workspaces, upload de TR e persistência da thread de chat (`GET/PUT /api/workspaces/{id}/chat`).
- `frontend/src/components/AgentChatWindow.jsx`: Janela de chat agêntica unificada utilizando `@assistant-ui/react`.
- `frontend/src/components/CandidateQueue.jsx`: Fila de contratações em 100vh com live filter, accordion de tabela de itens e suporte a layout Ideia 4 / Ideia 1.
- `frontend/src/store/workspaceStore.js`: Gerenciador de estado do React acoplado ao EventSource SSE e persistência local/remota.
