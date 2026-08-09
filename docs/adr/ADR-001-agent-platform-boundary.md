# ADR 001: Agent as Replaceable Black Box

`date`: `2026-08-08`
`status`: `ACCEPTED`

## Context
The platform currently uses the Maestro (via the `google.antigravity` SDK) as its autonomous agent for tasks like *Pesquisa de Preços* (Art. 23). However, AI agent paradigms evolve rapidly. We need the ability to swap the Maestro for a different orchestration engine (e.g., LangGraph, CrewAI, or a future framework) without rewriting the core platform (UI, DB, Document Extraction, APIs).

Currently, the domain tools (`tools.py`) and the FastAPI endpoints are cleanly separated from the agent. However, there is a risk that over time, developers or automated agents will add agent-specific logic into the tools or widen the contract to accommodate specific Maestro quirks.

## Decision
1. **The Agent is a Plug-in:** The platform exposes Layer 1 Domain Tools and consumes a generic event stream. The agent is a replaceable black box that implements `AgentProtocol`.
2. **Contract Freeze:** The `AgentInputContext` and `AgentEventType` dataclasses/enums define the absolute boundary. They must remain **agent-agnostic**.
3. **No Agent Logic in Tools:** Domain tools (e.g., `obter_detalhes_candidato`) must not assume *why* the agent is calling them or *how* the agent works internally.
4. **Guard Rail Rule:** Any task or ticket that changes `AgentProtocol`, `AgentEventType`, or `AgentInputContext` fields requires explicit human review against the maestro-sdk-loop decisions to avoid accidentally widening the contract.

## Consequences
* **Negative:** Feature development might feel slightly slower if a developer wants to pass a Maestro-specific flag through the platform. They are forbidden from doing so; they must find an agent-agnostic way or handle it in Layer 2 (the prompt/agent layer).
* **Positive:** We can confidently build new tools and UI features knowing they will work with any future agent implementation. The platform remains stable.
* **Enforcement:** This boundary is mechanically enforced by `test_agent_contract_freeze.py`. Any PR or change that breaks this test requires explicit architectural review to ensure we aren't leaking agent internals into the platform.
