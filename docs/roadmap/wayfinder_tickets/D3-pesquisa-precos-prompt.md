# D3 — Pesquisa de Preços System Prompt Design

`wayfinder:grilling` · Blocked by D2

## Question

What is the full system prompt for the Maestro agent when the workspace type is "Pesquisa de Preços"?

The prompt must teach the agent:
1. **Art. 23 protocol** — what constitutes a valid pesquisa de mercado, the quorum of 3 comparable prices, statistical calculations (média, mediana, P25/P75), when to auto-approve (score ≥ 0.80) vs. ask the user (0.50–0.80).
2. **Available tools** — what each tool does and when to use it (the SDK auto-documents tools from docstrings, but the system prompt should teach *strategy*).
3. **"Pesquisa Completa" structured behavior** — the step-by-step protocol the agent follows when the user asks for (or the agent suggests) a complete structured search. Including subagent spawning for parallel candidate analysis.
4. **Resumability** — how to orient itself when resuming a conversation mid-workflow (read workspace state, check what's already been analyzed, continue from there).
5. **Interaction style** — conversational, smart, proactive (suggest next steps), like Antigravity/Claude Code. Not robotic.
6. **Constraints** — no hallucinated prices, no fabricated specs, factual extraction only.

Existing spec to consult: `docs/architecture/maestro_agent_prompt_spec.md`.
