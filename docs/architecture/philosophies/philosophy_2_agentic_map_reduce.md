# Deep Document Understanding: Historical Map-Reduce Proposal

> [!WARNING]
> **Status:** HISTORICAL PROPOSAL — SUPERSEDED AS A FIXED PIPELINE.
> This document preserves an earlier Map-Reduce/GRAF design exploration. It is not an
> approved implementation blueprint and must not be used to impose mandatory criteria
> approval, fixed chunking, synchronous pauses, `instructor`, or a particular worker/auditor
> model topology. The current contract is adaptive investigation with evidence-owned truth,
> resumable agent trajectories, live activity, and immediate/queued steering, as specified in
> [`../deep_analysis_investigation.md`](../deep_analysis_investigation.md),
> [`../../adr/ADR-006-subagent-architecture.md`](../../adr/ADR-006-subagent-architecture.md), and
> [`../../adr/ADR-016-workspace-first-adaptive-maestro-interaction.md`](../../adr/ADR-016-workspace-first-adaptive-maestro-interaction.md).
> Map-Reduce and worker/auditor patterns may still be evaluated later as replaceable execution
> strategies behind that contract.

## 1. Initial Criteria Generation
Before initiating the heavy Map-Reduce batch evaluation, the system must establish the evaluation criteria:
- **Default Criteria:** The system starts with a base set of standard procurement criteria.
- **AI Auto-Draft:** The LLM evaluates the user's prompt and auto-drafts additional contextual criteria.
- **User Review:** The user is required to review, edit, and explicitly approve the complete criteria list before the batch process begins.

## 2. Synchronous HITL Interruption (Chunked Map-Reduce)
The Map-Reduce pipeline will not operate as a "fire-and-forget" batch over all 50 documents. It is designed to keep the user in control:
- **Chunked Processing:** Documents will be processed in chunks (e.g., 5, 15, 30).
- **Real-time Visualization:** The UI will update visual components via Server-Sent Events (SSE) as each document is processed.
- **Synchronous Pauses:** If the AI agent encounters ambiguity, gets confused, or fails to find matches, it will pause the batch process. It will send a synchronous chat message detailing its findings (highlighting confusing snippets) and explicitly ask the user for clarification before resuming the remaining queue. The user can also manually stop the process at any time to offer feedback.

## 3. Flexible Auditor Pipeline (GRAF Pattern)
To eliminate AI hallucination ("laziness") and guarantee grounded citations, the system will use a strict JSON schema requiring exact quotes and page numbers (`evidencias_encontradas`).
- **Instructor Library:** We will use the `instructor` Python library wrapped around LiteLLM to enforce Pydantic JSON schema validation cleanly.
- **RouterLLM Lab Modes:** The pipeline will be built modularly to support prototyping different reliability vs. cost strategies:
  - **Dual-Model Approach:** A faster, cheaper "Worker" model (e.g., Gemini Flash) extracts quotes, while a larger "Auditor" model (e.g., Gemini Pro) verifies the quotes against the original text.
  - **Auditor-on-Demand:** The Worker model performs extraction, and the heavy Auditor model is invoked *only* if the Worker reports low confidence or if the user manually flags a snippet in the UI.

## 4. Implementation Sequencing
To prevent cascading failures and ensure the Map-Reduce orchestrator has deterministic data to aggregate, the implementation will strictly follow this sequence:
1. **Phase 1: GRAF Refactoring:** Lock down the atomic extraction. Implement `instructor` JSON schemas and the Auditor logic in the `.md` skills.
2. **Phase 2: Map-Reduce HITL:** Refactor the orchestrator for isolated tasks, chunking, and synchronous chat interruptions.
3. **Phase 3: Criteria Generation:** Build the AI auto-draft and user-approval flow for the initial criteria setup.
