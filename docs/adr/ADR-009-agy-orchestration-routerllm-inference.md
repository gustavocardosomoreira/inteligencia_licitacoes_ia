# ADR-009: AGY owns orchestration; RouterLLM owns inference routing

`status`: `ACCEPTED`

`updated`: `2026-09-12`

Every Maestro workspace turn runs through one main AGY agent. Long, multi-step, or context-risking Investigations may use one or more AGY child trajectories, while bounded questions may remain in focused retrieval; this adaptive routing does not create another top-level orchestrator. `RouterLLM` remains responsible for provider priority, fallback, circuit breaking, and telemetry; it is not a second orchestrator. The platform continues to consume only the agent-agnostic `AgentProtocol` and `AgentEventType` boundary from ADR-001.

The configured primary model remains the Maestro's orchestration model. Spawned subagents use lightweight models whenever their required capabilities permit, with escalation to a stronger model reserved for capability requirements or recovery after an inadequate attempt. RouterLLM applies this role-aware policy without taking ownership of orchestration.

The installed AGY SDK (`google-antigravity` 0.1.8) does not expose a model-provider callback. Its connection strategy represents the complete agent transport, so implementing that interface directly over `RouterLLM` would recreate and bypass AGY's conversation, tool, compaction, and subagent lifecycle. We therefore use a process-private OpenAI-compatible loopback bridge bound to `127.0.0.1`: AGY's supported local harness remains the orchestrator, while the bridge delegates inference to `RouterLLM`. The bridge is an implementation adapter, not a second orchestration boundary, and must preserve streamed text, reasoning, tool calls, finish reasons, usage, and errors.

This preserves the existing multi-provider operational policy without duplicating provider configuration inside AGY. The verified SDK version is pinned, and changes to its local-harness protocol require a contract-test update before upgrading.

The AGY conversation remains the canonical, compactable orchestration context. Persisted turn activity is a separate safe UI/audit projection linked by conversation and turn identifiers; it is not replayed into AGY or included in model context.
