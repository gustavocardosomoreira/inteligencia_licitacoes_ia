# Wave 2 Agent Behavior Stabilization — Codex Goal Handoff

`updated`: 2026-09-08

`worktree`: `E:\gusta\Antigravity Projects\inteligencia_licitacoes_ia\.worktrees\dev-direct`

`branch`: `codex/dev-wave2-sync`

`audited origin/dev HEAD`: `94edd747b41dee578c02baf2e5a23eeb722695ca`

`historical Wave 2 gate checkpoint`: `e7a2dcc1147c79a14a3bd3a94f1a5e6f410c4cb2`

`target`: GitHub `dev` and Railway DEV only

This file is the authoritative continuation state. Read it completely before changing files or running deployments.

## Final status

The Wave 2 release gate is green on Railway DEV. All in-scope cases 1–10 and 13–19 have terminal green evidence. After the original `e7a2dcc` gate checkpoint, additional HITL/router/reasoning commits landed through `94edd74`; on 2026-09-08 the user manually reran the complete in-scope matrix against the current DEV product and reported every case green.

The embedded-browser executor became unavailable during the final validation. After recording that concrete blocker, the remaining live scenarios were executed with real Chromium Playwright from an isolated GitHub Actions validator branch against the public Railway DEV frontend. No Railway upload/redeploy/restart command was used for that fallback. The successful validator run is `34078545038` on branch `codex/wave2-live-validator`; cases 16, 17, 18, and 19 all passed there against the deployed DEV product.

Deep Analysis cases 11–12 and the full `obter_detalhes_candidato` expansion remain intentionally outside this gate.

## 2026-09-08 closure audit

The post-gate continuation through `94edd74` was audited before declaring the Wave complete. The later commits include HITL identity/continuation fixes, RouterLLM compatibility/cooldown work, and provider-visible reasoning work for #110. Future issues #109, #111, and #112 were intentionally not implemented in this closure pass.

Final validation for the audited state:

- User manual Railway DEV matrix: cases 1–10 and 13–19 all green; cases 11–12 remain out of scope.
- Wave-focused backend suite: `137 passed, 5 skipped`.
- Frontend unit suite: `140 passed` across 18 files.
- Frontend production build: passed.
- Frontend lint: zero errors; remaining warnings are non-blocking and mostly pre-existing.
- `git diff --check` for the audited Wave range: clean.

The audit found one Wave-owned test-harness defect: plain `npm test` allowed Vitest to discover Playwright files under `frontend/e2e/`, producing 17 failed suites even though all 140 unit tests passed. `frontend/vite.config.js` now restricts Vitest discovery to `src/**/*.test.{js,jsx,ts,tsx}`; the subsequent plain `npm test` run passed `140/140`.

A full backend `pytest -q` run produced `694 passed, 18 failed, 10 skipped`. Those 18 failures were classified outside this Wave rather than hidden:

- 9 `test_router_retry_policy.py` failures were full-suite state contamination from the pre-existing DB-first `_get_active_configs()` behavior (dating to July); the file passes `10/10` in isolation and the Wave-focused suite passes cleanly.
- 1 `test_run_local_database.py` failure requires `backend/venv/Scripts/python.exe`, which is absent in this worktree; it is an environment fixture issue, not a runtime regression.
- 8 `test_workspace_conversations.py` failures exercise pre-existing conversation-storage/default-sentinel behavior (`_can_pin_directory_fd`, locked-path cleanup, and legacy default sentinel). Neither `workspace_service.py` nor that test file changed from the Wave baseline to the audited HEAD.

Known future behavior remains intentionally deferred: #112 covers preserving multiple independently expandable reasoning spans interleaved with tool calls instead of the current aggregate reasoning display. It is not a Wave 2 release blocker.

**Closure conclusion:** after the Vitest discovery fix, no unresolved regression attributable to the Wave remains in the audited scope. Wave 2 can be treated as complete; planning or executing the eventual merge to `main` is a separate phase and must not begin without explicit user approval.

## Fixed scope and authorization

- Work exclusively in the worktree above. Preserve every uncommitted or untracked file that is not owned by this task.
- Use only Railway project `supportive-delight` (`7c3d5110-4b24-46f5-b80f-dcefd175b915`) and environment `dev` (`f2d6e1e7-fc8a-46a8-b0a2-4ab6b316a369`).
- Use only workspace `Motocicleta` (`58ed5062-165f-4515-8d37-eb850baba867`) for Railway behavior tests.
- Provider-token consumption and clearly named disposable E2E conversations are authorized. Preserve the workspace and all pre-existing conversations. Delete only conversations created by these tests, after their turns reach a terminal state.
- Keep `main`, production, Postgres volumes, secrets, resource sizing, and unrelated projects untouched.
- Automate local tests and read-only health checks. Railway behavior scenarios are delegated to the single `ChatGPT Web - Medium` browser subagent; never execute them through Railway CLI or through a second concurrent subagent.
- Preserve failure traces and Playwright artifacts before changing the implementation.

Deep Analysis and the complete expansion of `obter_detalhes_candidato` are outside this release gate. Record both in the future queue. Cases 11 and 12 in `frontend/e2e/railway-wave2.spec.js` cover Deep Analysis and must not block this goal.

## Settled behavior contract

1. HITL resumes the same live turn. The agent may answer a checkpoint, think, call a real tool, ask a different checkpoint, and continue to one terminal response.
2. Replaying the exact same HITL question/options in that turn reuses the accepted answer and does not open another modal. A genuinely different question creates a new checkpoint.
3. Required HITL paths are: simple question to final answer; question A to real tool to distinct question B to final answer; exact replay of question A without another modal.
4. Two real calls to the same tool execute twice and create two distinct, ordered, canonical activity entries.
5. Public activity contains canonical names and safe child identity only. It must not expose generic `ferramenta`, raw payloads/arguments/protocol frames, provider IDs, secrets, `workspace_id`, raw `trajectory_id`, `conversation_id`, `parent_turn_id`, or checkpoint internals.
6. Same-conversation overlap produces only a local conflict/409 while the first stream continues. Other conversations and workspaces remain independent.
7. Cancellation persists as `Stopped`, freezes text and elapsed time, survives reload, and leaves no empty assistant bubble.
8. Reload preserves selected conversation, exact message/activity attribution, terminal state, timer state, and retry ability.
9. Loops, `error in input stream`, empty completed turns, durable duplicate answers, shared-session database errors, stale timers, and cross-conversation/workspace contamination are release blockers.

The fixed welcome message is not a durable assistant answer. The earlier `oi` mismatch was classified as one welcome plus one real answer. E2E oracles must exclude elements with `data-message-kind="welcome"`; a raw DOM assistant count is not proof of duplication.

## Latest provider-health validation

On 2026-09-06, the user manually ran the case 13 probe in workspace `Motocicleta` after switching away from the failing OpenRouter provider:

```text
Responda somente SIM, sem usar ferramentas nem explicar o raciocínio.
```

Result: `SIM` appeared, the provider status was OK, there was no reasoning pill, no error, and no duplicate real answer. The fixed welcome message remains excluded from the duplication oracle. This validates provider availability for the next manual Railway scenarios; it does not by itself prove the full Wave 2 matrix.

## Completed implementation

Commit `0bbb1f8` (`Stabilize Wave 2 agent chat behavior`) is the committed and pushed Wave 2 baseline, fast-forwarded from `e7e1afe`. The current `origin/dev` continuation is:

```text
7d3eea9 Stabilize Wave 2 activity timer
431c42d Stabilize Wave 2 HITL tool cardinality
86a4a57 Recover empty HITL faults immediately
1f709d7 Recover malformed HITL signatures immediately
530971d Stabilize Wave 2 recovery and isolation checks
5c380c7 Recover post-HITL HTTP-0 immediately
1a74b2b Handle timezone-aware rate-limit timestamps
e0ee445 Enforce explicit per-turn tool cardinality
401e6dd Continue explicit same-turn HITL sequences
b2ea233 Separate explicit turn continuation budget
bd5195a Retry unrealized explicit tool calls
e7a2dcc Hide internal HITL replay answers
```

Together, the baseline and these follow-up commits are committed and pushed to `origin/dev`.

The implemented sequence contains:

- HITL SYSTEM-error recovery in `backend/app/services/maestro_agent.py`. Malformed replay that becomes `ask_question({"questions": []})` now reuses the exact accepted interaction and recreates/resumes the terminal AGY agent with `SessionContinuationMode.RESUME`; `SYSTEM_ERROR_RECOVERY_LIMIT` is 3.
- A regression for malformed replay followed by empty model output.
- SDK test repair in `backend/tests/test_maestro_antigravity_sdk.py`, patching `local_openai_connection.LocalOpenAIConnectionStrategy` instead of the removed `litert_connection` seam.
- Safe activity projection: `workspace_id` and raw `trajectory_id` are removed; safe child identity is returned as `subagent_id`; the frontend hydrator understands it.
- Railway Wave 2 cases 15–19: same-turn multi-stage HITL, exact replay idempotency, two real `listar_candidatos` calls with two ordered activities, conversation independence during HITL, and timer freeze/retry after reload.
- Tightened local contract oracles that exclude welcome output and intentionally hidden empty assistant placeholders.

No further product defect was proven by the four stale local contract failures. Their corrected focused rerun passed 5/5.

## Completed local validation

- Earlier broader relevant backend groups: 101 passed, 5 skipped total.
- Final focused backend regression after `e7a2dcc`: 70/70 passed.
- Final frontend unit suite: 128/128 passed across 18 files.
- Frontend production build: passed.
- Full local Playwright contract suite: 16/16 passed.
- Expected cancellation runs may log frontend `AbortError: BodyStreamBuffer was aborted`; durable state assertions still pass as `Stopped`.

Historical note: at the 2026-09-07 checkpoint, no runtime code had changed after `e7a2dcc`. That statement was superseded by the post-gate continuation audited on 2026-09-08 and documented above.

## Current worktree state

At the 2026-09-08 audit checkpoint, branch `codex/dev-wave2-sync` is aligned with `origin/dev` at `94edd74` before the closing audit commit. Preserve the unrelated dirty/untracked evidence below:

- modified `frontend/entrypoint.sh`;
- untracked `.wave2-backend-deploy.tar` and `.wave2-backend-deploy/`;
- untracked `backend/.pytest-tmp/`, `backend/Python/`, and `test-results/`;
- untracked `docs/research/reasoning-streaming-agent-pill-primary-sources.md`;
- untracked `frontend/e2e/provider-smoke.tmp.spec.js`, `frontend/e2e/railway-wave2-hitl-diagnostic.spec.js`, and `frontend/e2e/railway-wave2-ui-live.spec.js`;
- untracked `frontend/playwright.railway.tmp.config.js` and root `node_modules/`.

Preserve all of them. These evidence/scratch files are not part of the closing audit commit. `frontend/entrypoint.sh` is LF-only (`LF=30`, `CRLF=0`); CRLF previously caused `BACKEND_PORT: bad variable name` in Railway. Do not normalize it to CRLF. The only intended closing audit changes are this handoff and `frontend/vite.config.js`.

`AGENTS.md` was not changed by this task and must remain unchanged.

A normal `git fetch origin dev` may fail because the shared repository has a broken internal Codex ref under `refs/codex/turn-diffs/checkpoints/...`. `git ls-remote origin refs/heads/dev` works. Do not delete or repair that unrelated internal ref.

## Historical Railway deployment state at the original gate checkpoint

Railway CLI remained observation-only during that pass. These IDs document the original `e7a2dcc` gate checkpoint; the 2026-09-08 user-run manual matrix above is the current behavioral validation for the later audited HEAD.

- Backend service: `backend`, ID `a0583175-4721-4642-b1b8-c3b0213e602b`.
- Frontend service: `frontend`, ID `fa18b42a-addf-4e80-a680-7fded595f652`.
- Public frontend: `https://frontend-dev-5151.up.railway.app/`.
- Backend runtime deployment `9c1f7c34-cac6-4b1a-8927-f30f8e13f67f`: `SUCCESS`, commit `e7a2dcc1147c79a14a3bd3a94f1a5e6f410c4cb2` (`Hide internal HITL replay answers`).
- Frontend deployment used by that live matrix `a4b29b64-4e6e-45a5-b375-9f3a67dcbc00`: `SUCCESS`. The historical live UI matrix passed against this deployed frontend/backend combination.
- Historical failed deployments remain recorded as evidence; neither replaced the healthy deployments above.

That runtime deployment was produced by the GitHub `dev` push. No `railway up`, `railway redeploy`, or `railway restart` command was used for the correction.

## Railway matrix

The in-scope gate is cases 1–10 and 13–19; cases 11–12 remain out of scope. Earlier live validation had already established cases 1–10 and 13–15 green. Case 16 initially exposed a real public-text defect (`R1: Rapidez — REPLAY OK`), fixed by `e7a2dcc`.

After that deployment reached `SUCCESS`, the isolated GitHub Actions live validator ran real Chromium Playwright against Railway DEV. Run `34078545038` completed `SUCCESS` with all four final cases green:

- case 16: `SUCCESS` — exact HITL replay reused the accepted answer and publicly rendered only `REPLAY OK`;
- case 17: `SUCCESS` — two real `listar_candidatos` calls produced two ordered canonical tool activities;
- case 18: `SUCCESS` — concurrent conversation B remained independent while conversation A waited on HITL;
- case 19: `SUCCESS` — completed-turn timer stayed frozen across reload and retry created a clean second turn.

That validator established the original gate. On 2026-09-08 the user manually reran the complete in-scope matrix after all later commits through `94edd74`; cases 1–10 and 13–19 all remained green.

## Final acceptance gate

- [x] Cases 1–10 and 13–19 are green against `Motocicleta` on the current audited Railway DEV product.
- [x] Single and multi-stage HITL, exact replay idempotency, two real same-tool calls, activity ordering/privacy, isolation, concurrency conflict behavior, timers, reload, retry, cancellation, and no-empty-bubble behavior all pass.
- [x] There is exactly one durable assistant answer per completed turn, excluding the fixed welcome.
- [x] No blocking loop, `error in input stream`, generic activity, technical-internal leakage, stale timer, cross-contamination, or unsafe shared DB-session behavior remains in the validated matrix.
- [x] Historical deployment evidence is retained, and the later audited state has a complete user-run manual matrix green.
- [x] Failure traces, Playwright artifacts, local test evidence, deployment IDs, and the successful final validator run are retained.
- [x] This handoff records the audited `origin/dev` SHA, exact local/manual results, historical deployment IDs, and the future queue.

Future queue:

- Deep Analysis behavior and document-analysis quality.
- Full canonical `obter_detalhes_candidato` expansion: complete candidate metadata, PNCP line items, attachment files including `tipo_documento_nome`, and cached extractions, as documented in `docs/architecture/domain_and_hitl_protocol.md`.

The product gate is green. The intended closing audit commit contains only this handoff plus the Vitest discovery fix in `frontend/vite.config.js`; preserve all unrelated dirty/untracked evidence. Do not start merge-to-`main` planning or execution without explicit user approval.
