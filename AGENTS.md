# Operational guardrails

- Scope all work to this repository (`inteligencia_licitacoes_ia`) and its worktrees, plus the Railway project `supportive-delight` (`7c3d5110-4b24-46f5-b80f-dcefd175b915`). If a target cannot be proven to belong to this scope, stop before changing it.
- For features and bug fixes, prefer a dedicated non-`main` branch/worktree. Implement, verify, and commit there, then merge into `main` and push `main` when the active task requests or authorizes integration.
- Avoid direct implementation commits on `main`; use them only when the user explicitly requests the exact edit and it can be made without disturbing existing work.
- Never rebase, reset, force-update, or force-push `main`.
- Preserve existing user work. Do not reset, clean, delete, or overwrite unrelated local changes or worktrees.

## Railway

- Railway `dev` (`f2d6e1e7-fc8a-46a8-b0a2-4ab6b316a369`) is the authorized development environment. Observing it and deploying/redeploying application code to it are allowed when needed for the active task.
- Preserve all existing `dev` data and state, including databases, volumes, services, and stored provider credentials. Do not delete, truncate, reset, recreate, or replace them.
- Treat Railway production (`ed70593f-6ba6-43ec-8ecf-9546e26c0e2e`) as immutable: no deploys or mutations.
- Keep billing and runtime/resource configuration unchanged unless the user explicitly authorizes the exact change. This includes plans, spend/usage limits, CPU/vCPU, memory, storage sizing, replicas/scaling, regions, networking, domains, variables/secrets, and service/deployment settings.
- Use the provider/API configuration already stored in `dev`; do not rotate, replace, or expose credentials unless the user explicitly requests that exact action.
- Do not access or modify any other Railway project visible in the account.

## Tool-call efficiency

- Before each tool phase, identify all operations that can run from the current evidence without depending on one another. Issue those calls together in the same model turn when the runtime supports parallel tool calls.
- Prefer one native call that naturally accepts multiple files, paths, patterns, or arguments over repeated micro-calls.
- Reuse results already present in context. Re-read unchanged files or ranges only when a concrete uncertainty requires it.
- Consolidate related edits before validation. Run independent checks in the same tool phase when possible, and rerun only checks affected by a later change or a failure investigation.
- Keep real dependencies sequential. Do not create extra calls or artificial parallelism merely to satisfy these rules.

## Shell execution

- Prefer efficient native commands that batch multiple files, paths, or arguments when that is one natural shell operation.
- For independent shell actions, prefer separate `exec_command` calls issued in the same tool phase when possible instead of packing unrelated work into one command string.
- Compound commands and pipelines are allowed when they express one coherent shell operation; do not combine unrelated actions with `;`, `&&`, or `||` merely to reduce model-to-tool transitions.
- If the executor rejects a command, use the failure as evidence and reformulate it into simpler independent calls rather than retrying the same blocked form.

## Subagent communication and completion

- When a subagent uses ChatGPT Web - High, ChatGPT Web - Medium, or ChatGPT Web - Instant, never interrupt its active turn. Do not send direct messages while it is running. If additional guidance is needed, queue the message for delivery after the current turn completes, or wait for the subagent to finish before sending anything. These models can be slow; elapsed time alone is not a reason to interrupt them.
- Never interrupt a subagent with `send_input`. If additional input is necessary, send it only as a queued message (`interrupt=false` or omitted) so it is delivered after the current turn completes.
- Treat a delivered final/completed subagent message or status as authoritative evidence that the turn finished. Once that final result has been received, do not call `wait_agent` again to decide whether the agent is still working.
- An empty or timed-out `wait_agent` result means only that no new final status was returned during that polling interval. It must never override a final/completed result that was already delivered earlier in the conversation.
- Call `wait_agent` only when no final result has been delivered and the next local step is actually blocked on that subagent. Do not poll repeatedly while useful non-overlapping work remains.
- After consuming a completed reviewer result, close the subagent if no further work is needed. Do not message or poll a completed reviewer merely to verify that it finished.

## Domain continuity

- Before product or domain design involving procurement practice, Pesquisa de Preços, Benchmarking, CATMAT/CATSER, statistical analysis, or Maestro behavior, read `CONTEXT.md`, the accepted ADRs, and `docs/roadmap/procurement_product_notebook.md`.
- Capture newly supplied practitioner knowledge and product ideas in that notebook with an explicit status (`DECIDIDO`, `PRÁTICA`, `HIPÓTESE`, `IDEIA`, or `PENDENTE`) so the user does not have to repeat it in later conversations. Promote settled terminology to `CONTEXT.md` and hard-to-reverse decisions to an ADR/spec without treating the notebook itself as normative.

## Documentation continuity

- Resume current product work from `docs/handoffs/wave2-final-handoff.md`. It is the sole current handoff for implementation status, sequencing and the canonical documents to read next.
- Use this authority order: the user's current instruction and current tracker; `CONTEXT.md` for terminology; accepted ADRs for hard-to-reverse decisions; active canonical specs in `docs/architecture/` for behavior; the handoff for current status/order; the product notebook for dated working knowledge. If two authoritative sources disagree, stop and reconcile or explicitly supersede one instead of silently choosing.
- Treat `docs/architecture/historical/`, `docs/historical/`, `docs/roadmap/planned_features.md`, files explicitly marked `HISTORICAL`/`SUPERSEDED`, and dated research notes as context or evidence only. They never override an accepted ADR, active spec, current tracker, or the sole current handoff.
- When a decision or implementation makes an active document stale, update its status, add a supersession pointer, or move it to historical scope in the same documentation change. Do not leave two documents presenting conflicting plans as current.
