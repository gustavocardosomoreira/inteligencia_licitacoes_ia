# 📜 SPEC: Aplicativo Híbrido Agêntico de Pesquisa de Mercado (`@assistant-ui/react` & Agente Maestro)

## Problem Statement

O usuário (comprador/pregoeiro público) necessita de uma interface agêntica moderna e fluida para pesquisa de mercado do Art. 23 da Lei 14.133/2021:
1. A interface de chat anterior sofria com estouro de texto (text overflow) sem scroll adequado, exibindo logs em texto bruto e objetos JSON em vez de tabelas visualmente formatadas.
2. Existia duplicidade visual entre caixas de entrada de tarefas do agente e modais do Maestro.
3. Checkpoints HITL eram acionados de forma excessiva e burocrática, inclusive para contratações idênticas.
4. As especificações técnicas das contratações precisavam ser extraídas e exibidas como tabelas expansíveis diretamente nos cards do dashboard.

## Solution

Criar uma experiência unificada e fluida de aplicativo híbrido (Chat Agêntico + Dashboard Interativo + Botões HITL):
1. Adotar a biblioteca open-source **`@assistant-ui/react` em Modo Completo** (`<Thread>`, `<Composer>`, `<AssistantRuntimeProvider>`) estilizada com CSS customizado Glassmorphism.
2. Implementar a **Ideia 4 Layout** (Floating Command Bar no rodapé central + Modal Glassmorphic de Checkpoint HITL) com seletor visual no topo para alternar dinamicamente para a **Ideia 1** (Gaveta Lateral / Slide-over Overlay Drawer).
3. Backend orquestrado pelo SDK nativo **`google.antigravity`** (`MaestroAgentService`), gerenciando raciocínio (`thoughts`), acionamento de ferramentas (`tool_calls`), compactação de contexto (50k tokens) e ID de sessão (`sdk_conversation_id`).
4. Persistência de chat completa restaurada via `GET/PUT /api/workspaces/{workspace_id}/chat` gravando na tabela `workspace_chats`.
5. **Auto-Aprovação Silenciosa** para similaridade $\ge 80\%$ (incluindo $100\%$ / MATCH idêntico). A tabela de especificações extraída é salva diretamente no card do candidato (exibida no accordion).
6. **HITL Agêntico Autônomo**: A ferramenta `solicitar_decisao_usuario(motivo, opcoes)` é chamada pelo Maestro apenas se a similaridade for parcial ($50\% \le \text{score} < 80\%$) ou se os candidatos se esgotarem antes do quórum de 3 preços do Art. 23.
7. **Client Tool Calls (Fire-and-Forget)**: Ferramentas visuais (`destacar_candidato`, `filtrar_lista`, `rolar_para_card`) executadas assincronamente via SSE.
8. **Análise Individual Sob Demanda**: Botão `🔬 Análise` em cada card de candidato para avaliação profunda isolada.
9. **Engine Primária de Documentos (NotebookLM)**: `NotebookLMDeepAnalysisTool` como analista primário de editais em PDF, com fallback automático para `LocalDeepAnalysisTool` (PyPDF + workers locais Flash).

---

## User Stories

1. **As a** comprador público, **I want** uma única janela de chat com o Agente Maestro, **so that** eu não precise alternar entre caixas de texto ou modais separados para fazer perguntas ou acionar análises.
2. **As a** comprador público, **I want** que contratações com similaridade $\ge 80\%$ (incluindo MATCH 100%) sejam aceitas automaticamente na pesquisa de mercado, **so that** eu não seja interrompido por paradas burocráticas inúteis.
3. **As a** comprador público, **I want** receber um checkpoint HITL simplificado apenas quando houver dúvida em matches parciais ($<80\%$) ou falta de resultados para o quórum de 3 preços, **so that** eu tome decisões rápidas.
4. **As a** comprador público, **I want** visualizar a tabela de itens e especificações técnicas de um edital como um card expansível (accordion) no próprio dashboard, **so that** eu possa comparar especificações instantaneamente.
5. **As a** comprador público, **I want** poder acionar a análise profunda individual de um card específico via botão `🔬 Análise`, **so that** eu possa reanalisar uma contratação sob demanda.
6. **As a** comprador público, **I want** que o histórico da conversa permaneça salvo quando eu sair e retornar ao workspace, **so that** eu não perca o contexto de análises anteriores.

---

## Implementation Decisions

### 1. Frontend Engine & Layout
- Integrar `@assistant-ui/react` em Modo Completo (`<Thread>`, `<Composer>`, `<AssistantRuntimeProvider>`).
- Implementar CSS customizado para o layout **Ideia 4** (Floating Command Bar + Modal Glassmorphic) e seletor para **Ideia 1** (Drawer Lateral).
- Conectar o runtime adapter ao EventSource SSE (`analysis_stream.py`).

### 2. Backend SDK Harness & Persistência
- `MaestroAgentService` instanciado via `from google.antigravity import Agent, LocalAgentConfig`.
- Configuração de `compaction_threshold = 50000` para compactação automática de contexto.
- Salvamento e leitura do `sdk_conversation_id` no modelo `Workspace`.
- Persistência das mensagens de chat na tabela `workspace_chats` via endpoints `GET/PUT /api/workspaces/{id}/chat`.

### 3. Engine de Análise & Fallback
- `NotebookLMDeepAnalysisTool` como analista primário de editais em PDF.
- Fallback gracioso transparente para `LocalDeepAnalysisTool` (PyPDF + Gemini Flash via `RouterLLM`).

---

## Testing Decisions

1. **Testes Unitários & Integração de Backend (Pytest)**:
   - `test_maestro_antigravity_sdk.py`: Testar o orquestrador SDK, geração de thoughts, tool_calls e fallback.
   - `test_hitl_workflow_e2e.py`: Testar auto-aprovação $\ge 0.80$ e acionamento do `solicitar_decisao_usuario`.
   - `test_sse_stream.py`: Testar streaming SSE real sem interrupções indevidas.
