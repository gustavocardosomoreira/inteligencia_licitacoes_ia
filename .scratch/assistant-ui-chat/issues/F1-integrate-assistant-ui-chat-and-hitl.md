# F1 — Integrate assistant-ui Chat, Reasoning Accordion and Proactive HITL
Date: 2026-08-05
Type: feature

**What to build:**
Unify the agent chat interface into a single `AgentChatWindow.jsx` component using `@assistant-ui/react`. Render agent execution steps as collapsed `Reasoning` accordions, format Markdown tables cleanly, persist conversation thread history per workspace, and display interactive HITL checkpoints inline with 2-3 decision buttons plus 1 custom text input.

**Blocked by:** Fix Deep Analysis Zero Candidates Bug

**Status:** completed

- [x] Create `AgentChatWindow.jsx` replacing `AgentTaskInput.jsx` using `@assistant-ui/react` design principles and React Markdown rendering.
- [x] Implement runtime adapter subscribing to SSE events (`iniciando`, `varredura`, `checkpoint`, `analisando`, `candidato`, `concluido`).
- [x] Render execution logs as collapsed `<Reasoning>` accordions.
- [x] Implement inline HITL decision cards (max 3 buttons + 1 text input field) for partial match doubts (<80%) or zero results.
- [x] Retain chat conversation history in state.
