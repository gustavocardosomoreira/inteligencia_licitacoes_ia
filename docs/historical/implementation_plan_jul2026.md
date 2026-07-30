# 🤖 Plano de Implementação Completo — Comportamento Agêntico 100% (Julho 2026 - Rascunho Histórico)

> **Nota Histórica**: Este plano foi gerado durante a sessão de alinhamento inicial em Julho/2026. Ele registra o levantamento prévio de arquitetura e ADRs antes das decisões finais consolidadas no `planned_features.md` e nos specs da pasta `docs/architecture/`.

---

## 1. Visão Geral e Missão

O software é um **aplicativo híbrido agêntico** — a IA expande e melhora a interface sem substituí-la. O dashboard interativo (fila de contratações) permanece sempre visível; a IA opera lateralmente, ampliando as capacidades do comprador público sem impor janelas que obstruam o trabalho.

**Os 6 pilares a implementar:**

| # | Pilar | Status |
|---|-------|--------|
| 1 | **Maestro SDK nativo `google-antigravity` via RouterLLM** | ❌ Não implementado |
| 2 | **`@assistant-ui/react` — Custom Runtime SSE Adapter + Reasoning accordion** | ❌ Não implementado |
| 3 | **Redesign de Layout Ideia 4 (Floating Command Bar + Modal Glassmorphic)** | ❌ Não implementado |
| 4 | **Client Tool Calls bidirecional (agente ↔ UI)** | ❌ Não implementado |
| 5 | **Live Filter na Fila de Contratações** | ❌ Não implementado |
| 6 | **Quórum Art. 23 com auto-aprovação MATCH ≥ 80% e conservação incremental de dados** | ✅ Parcialmente implementado |

---

## 2. Decisões Arquiteturais (ADR)

### ADR-001: SDK `google-antigravity` Usa RouterLLM Tier `maestro` Como Fonte de Modelo
- Usar `get_router_for_tier("maestro")` para extrair o modelo e a chave do primeiro provider ativo. O tier `maestro` prioriza modelos da família Gemini Pro.

### ADR-002: `@assistant-ui/react` com Custom Runtime SSE Adapter
- Substituir a renderização manual de chat por um runtime adapter baseado em `useExternalStoreRuntime` do `@assistant-ui/react` em Modo Completo.

### ADR-003: Redesign de Layout Tri-Modal (Ideia 4 como Padrão)
- `AgentChatWindow.jsx` aceita `displayMode`: `floating` (Ideia 4), `modal` (Checkpoint HITL) e `drawer` (Ideia 1).

### ADR-004: Client Tool Calls — Agente Interagindo com o Dashboard
- Registrar ferramentas cliente no runtime cliente (`destacar_candidato`, `filtrar_lista`, `rolar_para_card`).

---

## 3. Roteiro de Tickets

- **T-01**: `MaestroAgentService` → SDK `google-antigravity` + `RouterLLM` tier `maestro`
- **T-02**: `analysis_stream.py` → Eventos SSE `raciocinio` + `tool_call`
- **T-03**: `test_maestro_antigravity_sdk.py` → Suíte TDD completa
- **T-04**: `MaestroRuntimeAdapter.js` → Custom Runtime SSE Adapter `@assistant-ui/react`
- **T-05**: `AgentChatWindow.jsx` → Integração `@assistant-ui/react` Modo Completo
- **T-06**: `WorkspacePage.jsx` → Redesign Ideia 4 + toggle layout (Ideia 1)
- **T-07**: `CandidateQueue.jsx` → Live Filter bar + scroll nativo
- **T-08**: Client Tool Calls Fire-and-Forget
- **T-09**: `index.css` → Glassmorphism + Floating + Drawer classes
- **T-10**: `DeepAnalysisView.jsx` → Tabelas Markdown
- **T-11**: Validação E2E do Quórum Art. 23 (score $\ge 0.80$ auto-aprovação)
