# D4 — Frontend SDK Event Adaptation

`wayfinder:grilling` · Blocked by D1

## Question

How does the `@assistant-ui/react` frontend adapt from consuming the current domain-specific SSE events (`varredura`, `checkpoint`, `candidato`, `analisando`, etc.) to consuming generic SDK events (`thought`, `tool_call`, `tool_result`, `message`, `artifact`)?

Key sub-decisions:
1. **Event mapping** — Which SDK events trigger which UI behaviors? (e.g., `tool_call` with name `destacar_candidato` → highlight card animation)
2. **Reasoning display** — How are `thought` events rendered? Collapsible reasoning blocks in `@assistant-ui/react`?
3. **Tool call display** — How are `tool_call` events rendered? Tool name + args shown inline? Progress indicators?
4. **HITL rendering** — When the agent calls `solicitar_decisao_usuario`, how does the checkpoint modal/inline buttons appear?
5. **Artifact rendering** — How are structured outputs (reports, tables, analysis cards) displayed?
6. **Backward compatibility** — Does the frontend need to support both old and new event formats during migration, or is it a clean cut?
