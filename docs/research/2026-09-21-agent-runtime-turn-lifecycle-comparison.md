# Agent runtime / turn lifecycle — implementation comparison

`date`: 2026-09-21

## Question

Should the application extract a generic turn-lifecycle module away from the Maestro/AGY runtime, or is a deeply integrated agent core normal in comparable agent products?

## Local finding

The current repository already has an intended outer seam in `backend/app/domain/agent_contract.py`: `AgentProtocol.stream_run(context)` plus `AgentInputContext` and `AgentEvent`.

The production path does not consistently stay behind that seam:

- `backend/app/api/workspace_endpoints.py` imports and instantiates `MaestroAgentService` directly in `agent-task`, non-streaming chat, and streaming chat;
- those call sites invoke `MaestroAgentService.stream_run(..., db=None, execution_context=...)`, while `AgentProtocol` only declares `stream_run(context)`;
- workspace conversation validation imports `validate_saved_agent_conversation_id` from `maestro_agent.py`;
- the HTTP paths also coordinate `TurnActivityService`, `TurnSteeringService`, `turn_execution_registry`, leases, terminal status, and cleanup themselves.

So ADR-001 currently describes a stronger plug-and-play boundary than the main execution path actually implements.

## Comparable implementations

### OpenAI Codex

Codex explicitly treats its agent runtime as the **core engine**. UI/client code communicates with Core through a submission/event protocol (`Op` / `EventMsg`), while Core owns turn start, interrupt, approvals, user-input answers, execution, and session lifecycle. The current `SessionIo` exposes high-level submission operations, and the core session loop dispatches operations until shutdown.

Sources:

- https://github.com/openai/codex/blob/main/codex-rs/docs/protocol_v1.md
- https://github.com/openai/codex/blob/main/codex-rs/core/src/session/mod.rs
- https://github.com/openai/codex/blob/main/codex-rs/core/src/session/handlers.rs
- https://github.com/openai/codex/blob/main/codex-rs/core/src/codex_thread.rs

**Pattern:** deep, product-specific agent core; thin transport-facing interface. Codex does not make the internal runtime loosely integrated merely because different frontends/transports exist.

### OpenHands Software Agent SDK / Agent Server

OpenHands makes `Conversation` the central execution object. `LocalConversation` owns persisted conversation state, execution status, cancellation, event history, hooks, run limits and the agent run loop. The Agent Server places an `EventService` around that conversation to manage the active background run task and websocket/event publication.

The repository itself states that the SDK / Agent Server owns agents, tools, conversations, workspaces, events, REST/WebSocket APIs and typed client access. `ConversationExecutionStatus` is part of conversation state, not of the HTTP router.

Sources:

- https://github.com/OpenHands/software-agent-sdk
- https://github.com/OpenHands/software-agent-sdk/blob/main/openhands-sdk/openhands/sdk/conversation/impl/local_conversation.py
- https://github.com/OpenHands/software-agent-sdk/blob/main/openhands-sdk/openhands/sdk/conversation/state.py
- https://github.com/OpenHands/software-agent-sdk/blob/main/openhands-agent-server/openhands/agent_server/README.md
- https://github.com/OpenHands/software-agent-sdk/blob/main/openhands-agent-server/openhands/agent_server/event_service.py

The split between conversation completion and the Agent Server's `_run_task` has produced real races; issue #3363 documents a message arriving while the previous run task is still wrapping up and therefore getting stranded until the next send. That is direct evidence that duplicated lifecycle ownership across layers is fragile.

Source:

- https://github.com/OpenHands/software-agent-sdk/issues/3363

**Pattern:** deeply integrated core conversation + one server-side lifecycle coordinator; routers are not expected to reproduce run-state choreography.

### OpenAI Agents SDK

The SDK keeps the run lifecycle inside `Runner` / `AgentRunner`. The run loop owns turn accounting, tool execution, handoffs, interruptions, resume state, cancellation, streaming completion and persistence semantics. The repository guidance explicitly says `run.py` is the runtime entrypoint and that growing lifecycle logic should move into `run_internal/` modules while `run.py` remains orchestration/wiring.

The lifecycle reference is explicit: new terminal or pausable behavior must not bypass the state machine with path-local completion logic, and streaming/non-streaming paths must remain behaviorally aligned.

Sources:

- https://github.com/openai/openai-agents-python/blob/main/src/agents/run.py
- https://github.com/openai/openai-agents-python/blob/main/.agents/references/runner-lifecycle.md
- https://github.com/openai/openai-agents-python/blob/main/AGENTS.md
- https://github.com/openai/openai-agents-python/blob/main/docs/streaming.md

**Pattern:** lifecycle is core runtime behavior; when the module gets large, deepen it internally instead of moving lifecycle rules into transports.

### LangGraph

LangGraph's Pregel execution loop owns checkpointing, resume/interrupt state, step transitions and lifecycle events. `interrupt()` requires persisted graph state and resume is expressed through the graph runtime (`Command(resume=...)`). Client code invokes or streams the compiled graph rather than reproducing the state machine externally.

Sources:

- https://github.com/langchain-ai/langgraph/blob/main/libs/langgraph/langgraph/pregel/_loop.py
- https://github.com/langchain-ai/langgraph/blob/main/libs/langgraph/langgraph/types.py
- https://github.com/langchain-ai/docs/blob/main/src/oss/langgraph/checkpointers.mdx

**Pattern:** the execution engine owns pause/resume/checkpoint lifecycle; application transports consume it.

### Hermes Agent

Hermes is useful because it is a product/runtime implementation, not merely an SDK surface. Its own developer documentation describes `AIAgent` as the core orchestration engine, with `run_agent.py` now acting as a facade while the actual loop lives in `agent/conversation_loop.py` and turn phases live in focused `agent/turn_*.py` modules.

The ACP adapter also separates **live process state** from **durable conversation state**. A live ACP session tracks the current agent, cancellation, running state and queued prompts, while conversation history is persisted in the shared session database and can be restored after process restart. During an active turn, a new prompt may be redirected into the running agent when supported or queued for the next turn; cleanup marks the live session idle before draining queued prompts.

Sources:

- https://github.com/NousResearch/hermes-agent/blob/main/website/docs/developer-guide/agent-loop.md
- https://github.com/NousResearch/hermes-agent/blob/main/website/docs/developer-guide/acp-internals.md
- https://github.com/NousResearch/hermes-agent/blob/main/acp_adapter/server.py
- https://github.com/NousResearch/hermes-agent/blob/main/run_agent.py

**Pattern:** a deeply integrated agent core with internal turn modules, plus a separate live-session coordinator and durable conversation store. Deep integration is not treated as a defect; lifecycle responsibilities are concentrated at deliberate seams.

### Goose

Goose is actively migrating its legacy agent loop to an explicit state-machine implementation under `crates/goose/src/agents/state_machine/`. Its repository instructions require agent-loop behavior to stay equivalent in both paths during the migration, which is a strong sign that the state machine represents product semantics rather than incidental implementation detail.

Recent Goose code and issue history also show explicit queued-steering behavior around provider-turn boundaries. In other words, steering, continuation and safe-boundary behavior are modeled directly in the agent loop/state machine rather than left to HTTP/UI callers.

Sources:

- https://github.com/aaif-goose/goose/blob/main/AGENTS.md
- https://github.com/aaif-goose/goose/tree/main/crates/goose/src/agents/state_machine
- https://github.com/aaif-goose/goose/issues/11975

**Pattern:** make lifecycle semantics explicit in one agent state machine and test parity while migrating; do not distribute those semantics across transports.

### OpenCode

OpenCode centralizes process-local execution state in its session runtime. `session/run-state.ts` owns active runners and busy/idle transitions, while the V2 session specification distinguishes durable admitted input from process-local execution and defines explicit `steer` versus FIFO `queue` semantics. Steering is promoted at the next safe provider-turn boundary; queued input waits until the session would otherwise become idle.

Sources:

- https://github.com/anomalyco/opencode/blob/dev/packages/opencode/src/session/run-state.ts
- https://github.com/anomalyco/opencode/blob/dev/specs/v2/session.md
- https://github.com/anomalyco/opencode/blob/dev/packages/opencode/src/server/routes/instance/httpapi/handlers/session.ts

**Pattern:** durable input/session state and live execution state are distinct on purpose. Queue/steer semantics belong in the session runtime, while HTTP handlers delegate to it.

### Cline

Cline's SDK architecture explicitly separates a stateless agent loop from a stateful orchestration core. `@cline/agents` owns the runtime iteration/tool loop; `@cline/core` owns session lifecycle, persistence, runtime composition, compaction policy and host-facing orchestration. Its host applications sit above that core rather than reimplementing lifecycle behavior.

Sources:

- https://github.com/cline/cline/blob/main/sdk/ARCHITECTURE.md
- https://github.com/cline/cline/blob/main/sdk/packages/core/README.md

**Pattern:** split agent-loop mechanics from stateful session/application orchestration, but keep each side deep. This is close to the role Maestro/AGY and the Workspace runtime are already trying to play locally.

## Local ADR reconciliation

The comparison has to be read together with the repository's accepted decisions:

- ADR-006 and ADR-009 require one Maestro root and explicitly reject a second top-level orchestrator;
- ADR-014 says to deepen existing seams and rejects speculative generic engines;
- ADR-016 requires ordered steering and safe activity;
- the accepted Investigation engineering spec explicitly preserves the conversation lease, `WorkspaceTurn`, `WorkspaceTurnActivity`, `WorkspaceTurnSteering`, `TurnControl` and the steering/HITL distinction.

Those concepts therefore cannot be classified as overengineering merely because several of them describe aspects of a turn. They have different lifetime and failure semantics: durable exclusion, durable execution/audit identity, durable ordered activity, durable/idempotent steering, and process-local control respectively.

## First-party consumer audit

Before extracting a lifecycle abstraction, the current duplicated HTTP paths should be treated as a compatibility/deletion question:

- the production frontend adapter posts to `/chat/stream`;
- `AgentTaskInput.jsx` posts to `/agent-task`, but no first-party frontend import of that component was found;
- no first-party frontend POST caller for the non-streaming `/chat` execution path was found in the current source search.

This is not yet proof that those endpoints are safe to delete because external or legacy consumers may exist. It is, however, enough to make deletion/compatibility auditing the next step before designing a shared lifecycle abstraction.

## Conclusion for this repository

The comparable projects do **not** support the idea that AGY should be made shallow or loosely connected to the application merely to satisfy a theoretical plug-and-play goal. They support a different separation:

1. keep one **deep core agent/runtime module** that owns the agent loop and harness-specific behavior;
2. keep one application-level conversation/turn coordination seam around it when the product has durable state, activity, steering and transport concerns;
3. keep HTTP/SSE adapters thin;
4. make replacement happen at the **outer core seam**, not by pretending the selected harness is internally interchangeable everywhere.

Therefore the earlier architecture-review recommendation should be refined. The problem is not that Maestro/AGY is deeply integrated. That is normal and often desirable. Nor is the existence of durable steering plus live control, by itself, evidence of overengineering: Hermes, Goose, OpenCode and Cline all maintain similarly deliberate runtime/session state distinctions.

The immediate architectural question is narrower: **why are lifecycle responsibilities repeated across three HTTP execution paths, and how many of those paths are actually still required?** If compatibility audit shows that `/agent-task` and/or non-streaming POST `/chat` are dead first-party paths without supported external consumers, deletion is preferable to abstracting their duplicated choreography. Only meaningful duplication that remains after that audit should motivate a deeper application-facing Maestro/Workspace seam.

So the current recommendation is deliberately conservative: do not introduce a generic `TurnLifecycleService`, do not create a second orchestrator, and do not rewrite the recently validated #149 lifecycle simply to make the code look smaller. First remove proven compatibility debt, document ownership of each live/durable state mechanism, then deepen the smallest existing seam that still has multiple real callers.

## ADR-001 implication

ADR-001 should eventually be made more precise. A realistic promise is closer to:

> The agent engine is replaceable at one explicit outer seam. The selected production engine may be deeply integrated behind that seam; replacement can require a new adapter/runtime implementation, but must not require rewriting Workspace, evidence, reports, or UI contracts.

That matches Codex, OpenHands, OpenAI Agents SDK and LangGraph more closely than the stronger interpretation of “plug-and-play” as internal interchangeability.
