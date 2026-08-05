# 🏗️ Visão Macro: Sistema Agêntico de Análise Profunda e Pesquisa de Preços

> Documento consolidado e evoluído refletindo a arquitetura agêntica com o SDK `google.antigravity`, o frontend unificado `@assistant-ui/react` (Redesign Ideia 4) e a integração do NotebookLM com fallback local.

---

## 1. Filosofia de Design e Dinâmica do App

```
"O agente orquestra e aprofunda via NotebookLM (ou Fallback Local), o dashboard exibe em tempo real, o humano direciona."
```

O aplicativo combina a potência da inteligência agêntica com um dashboard interativo não intrusivo. Os *cards* das contratações no painel do workspace mantêm o usuário sincronizado e empoderado. A pesquisa de mercado ranqueia e analisa candidatos sequencialmente, perseguindo autonomamente o quórum de 3 preços do Art. 23 da Lei 14.133/2021.

---

## 2. Arquitetura Macro do Fluxo Agêntico

```mermaid
flowchart TB
    subgraph FASE_INICIAL ["Fase 1: Triagem & Pré-filtragem"]
        U["Usuário insere TR ou Texto"] --> O["Maestro gera CriteriosBusca"]
        O --> B["Busca PNCP e Atas RP<br/>(3 queries simultâneas)"]
        B --> T["Pré-filtragem SLM / Metadados<br/>(Reordena por relevância: MATCH/PARTIAL/DISCARD)"]
        T --> L["Fila de Contratações (100vh)<br/>no Dashboard"]
    end

    subgraph FASE_PROFUNDA ["Fase 2: Análise Profunda (SDK google.antigravity)"]
        L -->|"Análise Profunda em Lote<br/>ou Botão Individual no Card"| M["🎯 MAESTRO (google.antigravity SDK)<br/>sdk_conversation_id + compaction_threshold (50k)"]
        
        M -->|Analista Primário| NL["NotebookLMDeepAnalysisTool<br/>(Google RPC)"]
        M -->|Fallback Transparente| WK["LocalDeepAnalysisTool<br/>(PyPDF + Flash Workers)"]
        
        NL --> EVAL
        WK --> EVAL
        
        EVAL{"Avaliação de Score & Quórum"}
        EVAL -->|Score >= 0.80| AUTO["Auto-Aprovação Silenciosa<br/>Salva tabela no card accordion"]
        EVAL -->|Score < 0.80 ou Quorum < 3| HITL["Tool solicitar_decisao_usuario<br/>Modal Glassmorphic HITL"]
        
        AUTO --> SSE["📡 Streaming SSE & Client Tools<br/>(destacar_candidato, filtrar_lista)"]
        HITL --> SSE
    end
```

---

## 3. Dinâmica HITL, Auto-Aprovação e Conservação de Dados

1. **Auto-Aprovação Silenciosa ($\ge 0.80$ / MATCH 100%)**:
   Contratações avaliadas com similaridade $\ge 80\%$ (incluindo pontuação $1.0$ / MATCH 100%) são **auto-aprovadas silenciosamente**. O sistema extrai a tabela de especificações técnicas/preços, acopla no accordion do card do candidato e prossegue automaticamente para atingir o quórum de 3 preços do Art. 23.
2. **HITL Agêntico Autônomo**:
   O Agente Maestro chama a ferramenta `solicitar_decisao_usuario(motivo, opcoes)` apenas quando encontra similaridade parcial ($50\% \le \text{score} < 80\%$) ou quando os candidatos da lista se esgotam sem atingir o quórum legal de 3 preços.
3. **Conservação Incremental de Dados**:
   Nenhuma contratação pesquisada é descartada ou apagada do SQLite. Relaxar critérios amplia a amostragem sem remover itens idênticos já salvos.
4. **Client Tool Calls (Fire-and-Forget)**:
   Ações visuais como `destacar_candidato`, `filtrar_lista` e `rolar_para_card` são emitidas via SSE de forma unidirecional (sem travar a IA).

---

## 4. O Frontend em Ação (Redesign Ideia 4 & `@assistant-ui/react`)

- **`AgentChatWindow.jsx`**: Desenvolvido sobre `@assistant-ui/react` em Modo Completo. Histórico de chat hidratado via `GET/PUT /api/workspaces/{workspace_id}/chat`. Passos de pensamento recolhidos no accordion `<Reasoning>`.
- **`CandidateQueue.jsx`**: Listagem em altura total (100vh) com suporte a layout Ideia 4 (Floating Command Bar + Modal Glassmorphic) e seletor para Ideia 1 (Drawer Retrátil).
- **`CandidateCard.jsx` & `DeepAnalysisView.jsx`**: Exibe o accordion de itens/especificações extraídos por IA em formato Markdown e o botão individual `🔬 Análise`.

---

## 5. Soluções Implementadas & Arquitetura Atualizada (Julho 2026)

- **Unificação dos Agentes no SDK `google.antigravity`**: `MaestroAgentService` instanciado via SDK nativo, com `thoughts`, `tool_calls`, `compaction_threshold` (50k) e `sdk_conversation_id`.
- **Persistência de Conversa**: Histórico de chat persistido no SQLite (`workspace_chats`) e associado ao workspace.
- **Roteamento `RouterLLM`**: Tiers `maestro` (Pro) e `worker` (Flash) mantendo circuit breaker e retry exponencial.
- **Resiliência NotebookLM**: Ingestão primária via NotebookLM com fallback transparente para `LocalDeepAnalysisTool`.
