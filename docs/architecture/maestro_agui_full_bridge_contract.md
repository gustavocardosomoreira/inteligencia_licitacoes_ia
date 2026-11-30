# Maestro AGY -> AG-UI -> assistant-ui integration contract

Status: authorized for productive implementation.

## Goal

Build the production bridge so the libraries own the generic conversation lifecycle:

- **AGY** owns agent execution, durable conversation identity/history, tools, native subagents, reasoning and model/harness lifecycle.
- **AG-UI** owns the typed run/event transport.
- **assistant-ui** owns the live thread runtime, transcript rendering, composer, local queue, interrupts and UI run state.
- **Maestro** owns only product-specific concerns: auth/workspace scope, procurement data and references, durable product-conversation -> AGY binding, domain authorization/audit, and narrowly proven deployment seams.

The success criterion is reduced Maestro-owned mechanisms and bug surface. LOC is a supporting metric, not the ownership criterion.

## Public seams

The productive bridge is tested at these seams:

1. workspace/conversation-scoped AG-UI run endpoint;
2. authoritative completed-history endpoint for one product conversation;
3. assistant-ui runtime for one mounted product conversation;
4. explicit user cancel;
5. frontend-tool result resume and HITL/question resume as distinct paths.

## Required behavior

- multiple conversations remain isolated while switching views;
- no prompt replay on completed cold reload;
- text/reasoning/tool/reference streaming uses AG-UI events;
- frontend ToolMessage resumes the same AGY turn;
- HITL/question resume remains distinct from tool-result resume;
- explicit user cancel stops AGY, resets the stream, waits for idle, and leaves the same conversation reusable;
- assistant-ui native queue preserves queued B when A is cancelled and later runs B before C;
- native AGY subagents execute; flat child presentation after reload is acceptable;
- queued sends capture their reference/context envelope at admission rather than rereading current UI selection later.

## Explicit non-requirements

Do not add custom machinery for these unless a later executable gate establishes a product requirement:

- active-run browser reload reattachment;
- persistence of an unsent assistant-ui queue across browser/server death;
- multi-process same-conversation admission;
- exact parent tool-call nesting for arbitrary child runs;
- rich nested child grouping after reload.

## Custom code allowed to remain

Every surviving custom mechanism must be either a Maestro product/domain responsibility or backed by a failing executable case that public AGY/AG-UI/assistant-ui cannot satisfy.

Currently justified seams:

- existing RouterLLMBridge/provider policy;
- scoped domain tools, auth and native subagent configuration;
- durable WorkspaceConversation -> AGY conversation/storage binding;
- accepted StopHook/domain completion rule;
- minimal structured-tool sidecar only where AGY history cannot reconstruct an exact AG-UI custom/frontend ToolMessage record;
- explicit-cancel adapter at the AG-UI/AGY seam.

The structured-tool sidecar must never become a second transcript, queue, reasoning store or lifecycle state machine.

## Cancellation rule

Do not treat every transport disconnect as explicit user cancellation. The bridge needs a deliberate cancel path that reaches:

assistant-ui cancel -> AG-UI abort/cancel seam -> AGY conversation.cancel() -> reset_stream() -> wait_for_idle().

The implementation must not vendor the full ag-ui-antigravity agent. If upstream still lacks the required cancel behavior, use the smallest characterized adapter/subclass seam.

## Mechanisms targeted for deletion after parity gates

- Maestro manual receive_steps/event translation loop;
- manual frontend SSE parser and message/reasoning/tool assembly;
- duplicate frontend run/activity lifecycle projection;
- duplicate frontend queue scheduler/readiness bridge;
- custom child execution loop;
- transcript/history projection that exists only to mirror assistant-ui;
- generic turn/activity state that exists only to reconstruct the chat UI.

Product audit/read models may survive if they remain independently useful and safely redacted.

## Dependency target

The initial productive cut uses the audited public line:

- google-antigravity 0.1.24;
- ag-ui-antigravity 0.2.1;
- AG-UI protocol/client packages compatible with that adapter;
- @assistant-ui/react 0.15.38;
- @assistant-ui/react-ag-ui 0.1.13.

Upgrades are allowed when they demonstrably reduce custom ownership or fix a required public contract.

## Cutover rule

Build the new path beside the old path, prove the seams above, then delete the old mechanisms. Do not preserve old orchestration merely because it already exists.
