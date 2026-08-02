# D5 — HITL Protocol in SDK Model

`wayfinder:grilling` · Blocked by D1, D2

## Question

How does Human-in-the-Loop work when the agent is a genuine SDK agentic loop?

Currently, HITL is implemented via `checkpoint_queue` (asyncio.Queue) in `run_analysis()` — the pipeline yields a checkpoint event and awaits a response. In the new model, the SDK drives the loop, so HITL must work differently.

Options to investigate:
1. **HITL as a blocking tool** — `solicitar_decisao_usuario(question, options)` is a registered tool. When the agent calls it, the tool implementation sends a checkpoint SSE event to the frontend, then blocks (awaits) until the user responds via a REST endpoint. The SDK's loop naturally pauses because the tool hasn't returned yet.
2. **HITL via lifecycle hooks** — Use the SDK's `PreToolUse` / `PostToolUse` hooks to intercept certain tool calls and inject user confirmation before proceeding.
3. **HITL via SDK session state** — Store HITL state in the session and resume on next `agent.chat()` call.

Key sub-decisions:
- Timeout behavior — What happens if the user doesn't respond?
- Auto-approval — How does the ≥ 0.80 similarity auto-approval bypass HITL?
- Multiple checkpoint types — Simple yes/no vs. multi-option vs. free-text user input.
