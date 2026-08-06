# D4 — Frontend SDK Event Adaptation
Date: 2026-08-05
Type: task

`wayfinder:grilling` · **CLOSED / RESOLVED**

## Question

How does the `@assistant-ui/react` frontend adapt from consuming the current domain-specific SSE events (`varredura`, `checkpoint`, `candidato`, `analisando`, etc.) to consuming generic SDK events (`thought`, `tool_call`, `tool_result`, `message`, `artifact`)?

## Resolution & Decisions Made

The frontend will leverage the native capabilities of `@assistant-ui/react` to render the generic SDK stream, maintaining a strict separation of concerns between Agent logic and UI rendering:

1. **Client-Side Tool Parsing (Side-Effects)**:
   The backend will *not* emit legacy domain events (like `candidato_analisado`). Instead, the frontend will use `@assistant-ui/react` tool UI hooks to intercept `tool_call` and `tool_result` events (e.g., `salvar_analise_candidato`). The React components will extract the JSON arguments from these tools to update local UI state (like the ranked candidate table) in real-time.

2. **Thought Rendering (Antigravity Style)**:
   The agent's internal `thought` stream will be rendered as a non-verbose, collapsible "Thinking..." block in the chat (similar to Antigravity or DeepSeek R1). By default, it will just show progress indicators (`. / .. / ...`), but the user can expand the block to audit the agent's full Chain-of-Thought reasoning.

3. **Inline HITL Rendering**:
   When the `solicitar_decisao_usuario` tool call is received, it will render as an interactive inline card directly in the chat stream, rather than a blocking modal. This allows the user to scroll through the chat history or review candidate PDFs in the workspace before clicking an inline button to resume the agent.
