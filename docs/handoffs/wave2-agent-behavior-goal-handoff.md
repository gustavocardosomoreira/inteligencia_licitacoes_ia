# Wave 2 Agent Behavior Stabilization — Codex Goal Handoff

`date`: 2026-09-05  
`workspace`: `E:\gusta\Antigravity Projects\inteligencia_licitacoes_ia\.worktrees\dev-direct`  
`branch`: `codex/dev-wave2-sync`  
`baseline HEAD`: `dd1ce77ca3502223800055e04481b44e8e781a51` (`origin/dev`)  
`target`: GitHub `dev` and Railway environment `dev` only

## Mandatory first action in the new Codex task

The user explicitly requested a Codex goal. Call `create_goal` with this objective before changing code:

> Stabilize all in-scope Wave 2 agent/chat behavior on Railway DEV: reproduce each failure, implement narrow tested fixes, deploy every affected service, and autonomously verify the complete Railway regression matrix until green, while preserving user work and leaving Deep Analysis and the full obter_detalhes_candidato expansion queued for future work.

Do not mark the goal complete until all in-scope Railway scenarios are green and the final deployment is `SUCCESS`.

## User decisions — settled

Current release gate:

1. HITL must resume the same turn. After an answer the agent may think, call tools, emit text, ask a genuinely different HITL question, and continue again until the turn reaches a real terminal state.
2. An exact replay of the same HITL question/options in the same turn must reuse the accepted answer without another modal. A different question must open a new checkpoint.
3. Required HITL trajectories:
   - one question -> answer -> final response;
   - question A -> simple/fully implemented tool -> different question B -> final response;
   - exact replay of question A -> no repeated modal -> continuation.
4. Two calls to the same tool must execute twice and produce two distinct ordered canonical activity entries. No generic `ferramenta` entry and no raw provider identifiers/payloads.
5. Loops, empty completed turns, `error in input stream`, database/session errors, duplicate messages, cross-conversation contamination, and stale timers are blocking bugs.
6. The agent must run the Railway tests itself. The user authorized disposable DEV workspaces/conversations and real provider token consumption.

Explicitly future, outside this goal's release gate:

- Expanding `obter_detalhes_candidato` to its complete canonical contract.
- Deep Analysis behavior and document-analysis quality.

The canonical contract is documented in `docs/architecture/domain_and_hitl_protocol.md`: full candidate metadata, PNCP line items, attachment files including `tipo_documento_nome`, and cached extractions. The implementation in `backend/app/domain/tools.py` currently returns only basic fields, enriched files, and `analise_profunda_json`; record this gap in the future queue instead of silently treating the limited payload as complete.

For current repeated-tool tests, use a deterministic test stub or a simple tool known to be fully implemented. Do not use the incomplete richness of `obter_detalhes_candidato` as the oracle.

## Authorized Railway test workspace selected by the user

- Workspace ID: `58ed5062-165f-4515-8d37-eb850baba867`
- Name: `Motocicleta`
- Created by the user on 2026-09-05.
- Status: `ready`
- Candidate count: `200`
- The user explicitly requested that all subsequent Railway behavior tests use this workspace.
- Preserve the workspace and its existing conversations. Create/delete only clearly identifiable E2E conversations made by the goal.
- Playwright marker: `E2E_WORKSPACE_MARKER=Motocicleta`

Do not use the earlier Codex-created workspace `f559084d-3e19-4ddb-8f60-b2327d5530ab` for subsequent tests.

## Access checks completed

- Railway CLI authenticated as the user and linked to project `supportive-delight` (`7c3d5110-4b24-46f5-b80f-dcefd175b915`).
- Railway environment `dev` (`f2d6e1e7-fc8a-46a8-b0a2-4ab6b316a369`).
- Frontend, backend, and Postgres reported online.
- Frontend URL: `https://frontend-dev-5151.up.railway.app/`.
- Frontend HTTP `/`: 200.
- `/api/llm/status`: enabled `Nemotron Super`, circuit closed, not rate limited, latest call successful.
- GitHub CLI authenticated with `repo` and `workflow`; read access to `origin/dev` and `origin/main` confirmed.
- Playwright Railway runner starts and reaches the real provider successfully.

The `/api/health` path through the frontend proxy returned 404; do not use it as the Railway readiness oracle without first confirming the intended public route. `/api/llm/status`, app UI, deployment status, and E2E identity when enabled are usable checks.

## Railway smoke test discrepancy: welcome classification after reload

Fresh Railway smoke command:

```powershell
$env:E2E_BASE_URL='https://frontend-dev-5151.up.railway.app/'
$env:E2E_WORKSPACE_ID='58ed5062-165f-4515-8d37-eb850baba867'
$env:E2E_WORKSPACE_MARKER='Motocicleta'
$env:E2E_ALLOW_WORKSPACE_MUTATION='1'
$env:E2E_AGENT_TIMEOUT_MS='180000'
npx playwright test e2e/railway-wave2.spec.js --project=railway-chromium --grep '2\. oi produz'
```

The earlier runner observed this count mismatch twice:

- user sends one `oi`;
- the real provider returns a valid assistant response;
- before reload the basic response assertions pass;
- after reload, one user message hydrates with two DOM nodes matched by the assistant-message locator;
- expected assistant count 1, received 2;
- the captured UI snapshot visibly contains one fixed Maestro welcome message and one real answer to `oi`, not two real answers.

Therefore this is **not confirmed as a product-level duplicate response**. First determine whether the hydrated welcome message lost `id === "welcome"` / `data-message-kind="welcome"`, causing the Playwright locator to count it as conversation output. Fix the product only if durable/API evidence proves a real duplicate; otherwise fix the welcome classification or E2E oracle.

Artifacts (latest run overwrote the same case directory):

`frontend/test-results/e2e-artifacts/railway-wave2-Railway-Wave-985f3--eco-nem-resposta-duplicada-railway-chromium/`

Start diagnosis by comparing the durable `/chat` payload, adapter hydration, welcome-message injection, and assistant placeholder/final replacement. Do not label this a response duplication until the durable payload proves it, and do not merely loosen the E2E count.

## User-reproduced blockers

### HITL

Prompt:

> Me pergunte entre mandar "QUATRO", "CINCO" ou "SEIS" usando a interface HITL, depois responda apenas com o que eu escolhi.

Observed variants:

- same HITL modal opens repeatedly and appears to loop;
- after answer, turn can terminate without assistant text;
- after reload, `error in input stream` appears;
- in a fresh chat, multiple repeated HITLs occur; after the second answer the model emits the question rather than the selected answer, continues typing, and asks HITL again.

Installed SDK evidence:

- `google.antigravity.connections.local.event_processor.handle_question_request()` calls the interaction hook and sends its `QuestionHookResult` back over the same live harness input channel.
- `QuestionResponse(selected_option_ids=[...])` is the documented shape.
- The response/stream, websocket/input channel, response consumer, and process-local `TurnControl` registration must remain alive until the entire turn terminates, not merely until a checkpoint is answered.
- `TurnControl` already keeps an ephemeral map keyed by normalized question plus option IDs/labels. Exact repeats should return the saved result without publishing a new checkpoint. Diagnose why the real Railway path still loops or reaches `error in input stream`.

Do not force every post-HITL turn to stop after the first response; multi-step continuation is a required contract.

### Repeated tools/activity

The user asked for two candidate detail calls. The model returned plausible card-level fields for both, but only one tool pill appeared. Because those fields are already in normal context and `obter_detalhes_candidato` is contract-incomplete, this does not prove two executions.

Required test boundary:

- deterministic simple tool invoked twice with distinct provider call IDs;
- exactly two ordered public entries with the same canonical tool name;
- each TOOL_CALL pairs with its TOOL_RESULT;
- no synthetic generic `ferramenta` row;
- no raw JSON, arguments, protocol frames, secrets, provider IDs, workspace IDs, or trajectory IDs;
- same projection before and after reload.

Also retain a concurrency test proving DB-bound tool invocations do not share one unsafe SQLAlchemy session. Prefer per-invocation sessions; otherwise serialize only DB-bound calls. Do not infer success from the model's prose.

## Existing uncommitted work — preserve and review

At handoff time:

- `backend/app/services/maestro_agent.py`
- `backend/app/services/turn_activity.py`
- `backend/tests/test_maestro_antigravity_sdk.py`
- `backend/tests/test_turn_activity.py`
- `frontend/src/adapters/MaestroRuntimeAdapter.js`
- `frontend/src/adapters/MaestroRuntimeAdapter.test.js`
- `frontend/src/components/AgentChatWindow.jsx`
- `frontend/src/components/AgentChatWindow.test.jsx`

These changes include work for safe repeated-tool identities, suppressing generic tool fallback, local same-conversation conflict UX, cross-workspace stream isolation, and hiding empty assistant bubbles while preserving turn activity. Treat them as deliberate user work; inspect and test before editing.

`frontend/entrypoint.sh` may appear clean after LF normalization. Preserve LF-only bytes; mixed CRLF previously made Railway fail with `BACKEND_PORT: bad variable name`.

Local evidence already obtained before this handoff:

- `AgentChatWindow.test.jsx`: 25/25 passed after hiding empty assistant bubbles.
- frontend production build passed.
- earlier focused `MaestroRuntimeAdapter.test.js`: 45/45 passed.
- focused backend repeated-tool/privacy tests passed.

The latest manual frontend deployment containing the current frontend snapshot was `db1b1352-593f-4de3-81d8-0b4d87c8ff3a`, `SUCCESS`. Backend uncommitted changes were not deployed with it. Always deploy every affected service after fixes.

## Execution order for the goal

1. Preserve and inspect the current dirty worktree; capture a full diff and confirm no unrelated user changes are overwritten.
2. Diagnose the `oi` reload count discrepancy first. Distinguish a real durable duplicate from a hydrated welcome-message classification bug, then create the correct tight red test and fix only the proven cause.
3. Build production-like HITL tests at the actual runtime/harness seam:
   - single checkpoint -> final;
   - checkpoint A -> simple tool -> distinct checkpoint B -> final;
   - identical checkpoint replay -> cached answer, no new UI event;
   - original SSE continues and final assistant output persists once;
   - reload never introduces `error in input stream` or moves a pill before the welcome message.
4. Add a deterministic repeated-tool scenario and verify two executions/two public entries. Keep `obter_detalhes_candidato` expansion out of scope.
5. Verify same-workspace conflict, cross-workspace independence, conversation selection after reload, cancellation -> `Stopped`, no empty assistant bubble, timer freezing, privacy redaction, retry after completion, and no activity migration.
6. Run focused tests after every red/green, then broader backend/frontend suites and production build.
7. Commit only intended changes on `codex/dev-wave2-sync`, push to `origin/dev`.
8. Deploy every affected service to Railway DEV; poll to terminal `SUCCESS` and record deployment IDs.
9. Run the full autonomous Railway matrix against the fresh workspace. Preserve traces for every failure, fix narrowly, redeploy, and repeat until green.
10. Do not touch `main`, production, database volumes, resource sizing, or unrelated Railway projects. Do not delete user workspaces/conversations. Test conversations created by the goal may be deleted after their turns are terminal.
11. Update this handoff with final SHA, test evidence, deployments, remaining future queue, and manual checklist.

## Final acceptance matrix

- selected conversation survives hard reload;
- one user turn persists exactly one assistant answer;
- no-activity reply has no fake pill;
- activity never migrates between messages/conversations/workspaces;
- cancel ends as durable `Stopped`, freezes text/time, and leaves no empty bubble;
- all three required HITL trajectories pass in the same turn semantics;
- repeated identical HITL is idempotent; distinct HITL is shown;
- repeated same tool produces exactly two ordered canonical entries;
- no generic `ferramenta` and no private payload;
- concurrent DB tool calls do not fail from shared-session use;
- same-conversation overlap yields only a local conflict warning while the first stream continues;
- another conversation/workspace can run independently;
- refresh after success, tool, checkpoint, cancellation, and conflict preserves exact attribution with no duplication;
- retry after terminal completion succeeds;
- frontend/backend builds and relevant suites pass;
- all affected Railway DEV deployments finish `SUCCESS`;
- full Railway autonomous matrix is green on the fresh workspace.

Only after all of the above may the goal be marked complete. Repository history cleanup/squash into `main` remains a later operation after the user's manual acceptance.
