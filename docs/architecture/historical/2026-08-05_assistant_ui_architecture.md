# 🏗️ Arquitetura de Integração: UI de Agentes (`assistant-ui`) & Unificação de Agentes

> Este documento detalha a estratégia arquitetural para adoção da biblioteca `@assistant-ui/react` em Modo Completo no frontend React e a unificação do Agente Maestro orquestrado pelo SDK `google.antigravity`.

---

## 1. Visão Geral da Arquitetura

O sistema adota uma arquitetura unificada de agentes, combinando o **SDK nativo `google.antigravity` no Backend** com o **`@assistant-ui/react` (Modo Completo) no Frontend React**.

```
┌─────────────────────────────────────────────────────────────────────────────────┐
│                                FRONTEND (React)                                 │
│                                                                                 │
│   ┌─────────────────────────────────────────────────────────────────────────┐   │
│   │                 PAINEL UNIFICADO DE CHAT / AGENTE MAESTRO               │   │
│   │                 (Powered by @assistant-ui/react Full Mode)               │   │
│   │                                                                         │   │
│   │  • Floating Command Bar (Rodapé Central - Layout Ideia 4)               │   │
│   │  • Modal Glassmorphic de Checkpoint HITL (Pop-up Central)               │   │
│   │  • Accordion <Reasoning> (Passos de pensamento do agente colapsados)    │   │
│   │  • Respostas limpas com tabelas Markdown (sem JSON bruto)               │   │
│   │  • Histórico de conversa hidratado (via GET/PUT /api/workspaces/id/chat)│   │
│   │  • Client Tool Calls (Fire-and-Forget: destaque, filtros ao vivo, scroll)│   │
│   └────────────────────────────────────┬────────────────────────────────────┘   │
│                                        │                                        │
│   ┌────────────────────────────────────┴────────────────────────────────────┐   │
│   │                      FILA DE CONTRATAÇÕES (100vh)                         │   │
│   │                                                                         │   │
│   │  • Accordion Tabela de Itens/Especificações Extraída por IA (Card)      │   │
│   │  • Botão de Análise Profunda Sob Demanda (🔬 Análise no Card)            │   │
│   └─────────────────────────────────────────────────────────────────────────┘   │
└────────────────────────────────────────┬────────────────────────────────────────┘
                                         │  (SSE Streaming & REST)
                                         ▼
┌─────────────────────────────────────────────────────────────────────────────────┐
│                                BACKEND (FastAPI)                                │
│                                                                                 │
│   ┌─────────────────────────────────────────────────────────────────────────┐   │
│   │                 HARNESS AGÊNTICO SDK google.antigravity                     │   │
│   │                                                                         │   │
│   │  • MaestroAgentService (compaction_threshold: 50k, sdk_conversation_id) │   │
│   │  • RouterLLM (Tiers: maestro para Gemini Pro, worker para Gemini Flash) │   │
│   │  • Auto-aprovação Silenciosa (Score >= 0.80 / MATCH 100%)               │   │
│   │  • Tool HITL Agêntica (solicitar_decisao_usuario para < 80% ou escassez) │   │
│   │  • NotebookLMDeepAnalysisTool (Analista Primário)                       │   │
│   │  • LocalDeepAnalysisTool (Fallback PyPDF + Workers Locais Flash)         │   │
│   └─────────────────────────────────────────────────────────────────────────┘   │
└─────────────────────────────────────────────────────────────────────────────────┘
```

---

## 2. Unificação da Interface (UX Single-Agent)

### Solução Arquitetural
Unificar toda a experiência em uma **interface única do Agente Maestro**:
- O usuário possui **uma única janela de conversa/chat** com o Agente Maestro no Workspace.
- Ao acionar a *"Análise Profunda (Lote)"*, o evento de varredura/análise roda dentro do próprio chat do Maestro como uma **Task Agêntica**, exibindo os passos de raciocínio recolhidos em um accordion `<Reasoning>` e os checkpoints HITL inline ou no Modal Glassmorphic.
- Pergunta individual ou comandos livres usam o mesmo histórico e a mesma sessão do agente.

---

## 3. Componentes Frontend (`@assistant-ui/react`)

### 3.1. Chat do Agente Maestro (`AgentChatWindow.jsx`)
- **Modo Completo (Full Mode)**: Utiliza os componentes nativos `<AssistantRuntimeProvider>`, `<Thread>` e `<Composer>` da biblioteca, estilizados via CSS customizado com efeito Glassmorphism.
- **`ReasoningContent` / Chain of Thought**: Exibe o log interno de pensamento (`thoughts`) em um accordion colapsado por padrão.
- **GFM Markdown Parser**: Renderiza tabelas de preços e especificações com visual limpo.
- **Persistência da Thread**: Hidrata o histórico completo de mensagens ao carregar o workspace via `GET /api/workspaces/{workspace_id}/chat`.
- **Interactive Checkpoints (HITL)**: Exibe os cartões de decisão do checkpoint com botões clicáveis inline ou no modal central.

### 3.2. Accordion de Especificações nos Cards (`CandidateCard.jsx` / `DeepAnalysisView.jsx`)
- Exibe a **Tabela de Itens e Especificações Técnicas extraída por IA** como um card expansível acoplado ao edital.
- Renderização via Markdown.

### 3.3. Client Tool Calls (Fire-and-Forget)
Ferramentas registradas no runtime cliente que a IA invoca via SSE sem travar a execução backend:
- `destacar_candidato(id)`: Aplica classe visual de destaque no card do edital.
- `filtrar_lista(texto)`: Filtra a lista de contratações ao vivo conforme comando da IA.
- `rolar_para_card(id)`: Executa scroll suave no contêiner da lista até o card citado.

---

## 4. Matriz de Responsabilidade: Antigravity SDK vs `@assistant-ui/react`

| Camada | Tecnologia | Responsabilidade |
| :--- | :--- | :--- |
| **Backend & Orquestração** | **`google.antigravity` SDK** | Roteamento de modelos (`RouterLLM`), gerenciamento de `thoughts`, `tool_calls`, `compaction_threshold` (50k tokens), `sdk_conversation_id`, auto-aprovação ($\ge 0.80$), ferramenta de HITL agêntico (`solicitar_decisao_usuario`), integração NotebookLM e cálculo estatístico do Art. 23. |
| **Frontend & Interface** | **`@assistant-ui/react` (Full Mode)** | Renderização da janela de chat, layout Ideia 4 (Floating Command Bar + Modal Glassmorphic), auto-scroll sem overflow, accordion `<Reasoning>`, tabelas Markdown responsivas, botões HITL e Client Tool Calls no browser. |

---

## 5. Diretrizes de Domínio e HITL Agêntico

1. **Auto-Aprovação Silenciosa (MATCH 100% ou $\ge 80\%$)**:
   - Contratações com `score >= 0.80` (incluindo `score = 1.0` / MATCH 100%) são **auto-aprovadas silenciosamente**. A IA salva a tabela de especificações no card e prossegue sem interromper o usuário.
2. **HITL Agêntico Autônomo**:
   - O Agente Maestro chama autonomamente a ferramenta `solicitar_decisao_usuario(motivo, opcoes)` quando detecta similaridade parcial ($0.50 \le \text{score} < 0.80$) ou quando a lista de candidatos se esgota sem atingir o quórum de 3 preços válidos.
3. **UX de Decisão Simplificada (2-3 Opções + 1 Campo Livre)**:
   - Apresenta no máximo 2 a 3 botões/chips de decisão simples + 1 campo de texto para instrução livre no modal glassmorphic ou inline.
4. **Conservação de Dados Incremental**:
   - Nenhuma amostragem analisada é apagada ao relaxar critérios. O banco cresce continuamente em quantidade e qualidade.
