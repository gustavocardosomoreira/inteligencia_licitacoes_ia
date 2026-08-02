# T3 — Frontend Implementation

`wayfinder:task` · Blocked by D4, T2

## Question

Wire the `@assistant-ui/react` frontend to consume the new generic SDK event stream and react to domain-specific tool calls.

Scope:
1. **SSE adapter** — Replace or adapt `MaestroRuntimeAdapter.js` to consume generic SDK events instead of domain-specific event types.
2. **Thought rendering** — Display `thought` events as collapsible reasoning blocks in the chat thread.
3. **Tool call rendering** — Display `tool_call` events inline with tool name, arguments, and status.
4. **Domain reactions** — When specific tool calls are observed (`destacar_candidato`, `rolar_para_card`, `filtrar_lista`), trigger the corresponding UI animations/actions.
5. **HITL rendering** — When `solicitar_decisao_usuario` tool call is observed, render the checkpoint modal or inline decision buttons.
6. **Artifact rendering** — When `artifact` events are received, render structured outputs (tables, reports) in the chat or in dedicated panels.
7. **Candidate card updates** — When `salvar_analise` tool results arrive, update the corresponding candidate card in-place.
