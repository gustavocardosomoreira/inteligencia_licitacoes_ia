# Wave 2 — final post-merge handoff

## Gate de planejamento UX — 2026-10-15

O usuário ampliou explicitamente a integração visual #172 para todas as telas/estados
aprovados e todas as animações aplicáveis, com shells vazias/placeholder para funções
de backend ainda indisponíveis. Entrada real da Início somente textual, com atalho após
OK à confirmação final/criação. O plano mestre e o caderno registram a direção atual,
que supersede o uso de backends faltantes de painéis como bloqueio da integração visual.
Auditor Sol Medium e inventário de fontes Luna High concluídos, sem decisão de produto
bloqueante: [parecer](../roadmap/ux_integration_readiness_audit_2026-10-15.md) e
[fontes](../roadmap/ux_prototype_source_manifest_2026-10-15.md). O plano mestre contém
a sequência executável e o objetivo preparado. Primeiro reconciliar a base: #174 está
merged remotamente, mas o backend ainda não está neste checkout de integração. Preservar
todos os diffs/protótipos. Planejamento encerrado; parar para o usuário trocar o modelo
principal para Luna antes de criar o goal/iniciar implementação ampla.

## Tracker checkpoint anterior — 2026-10-12 (superado)

#161/#162 e a reconciliação #170/#171 foram integradas em main pelo PR #173
(b82e9dd5b286204bfd22b6540e3b2cf8aca63d8e), com checks backend/frontend verdes.
A próxima preparação UX está na #172; o usuário pediu primeiro uma auditoria de
completude do [plano mestre](../roadmap/ux_master_plan.md). A
[auditoria de integração](../roadmap/ux_master_plan_audit_2026-10-12.md) registra
correções documentais e contratos ausentes. A instrução mais recente do usuário
antecipou o backend da Início: backend da Início → Configurações → frontend da
Início → Workspace. A direção anterior de começar por Configurações está supersedida.
Naquele checkpoint, a [spec do backend da Início](../architecture/home_intake_backend_spec.md)
e a #174 filha da #172 ainda aguardavam implementação. O recorte de preparação foi
então supersedido como plano executável. Esse estado foi superado em 2026-10-14 pelo
fechamento da #174 descrito abaixo.

## Checkpoint atual — 2026-10-14

O backend de entrada da Início (#174) foi integrado à `main` pelo PR #176
(`4a8fb21a22708b138c680ec09096c6d05bfbf987`), com checks backend/frontend verdes;
a issue foi fechada. O deploy manual no Railway DEV foi confirmado como bem-sucedido.
Uma tentativa separada de deploy automático pelo GitHub Actions falhou por
`RAILWAY_TOKEN` inválido/vazio e não desfez o deploy DEV. A próxima fatia da #172 é
**Configurações**, depois frontend da Início e Workspace. Para a ordem UX atual,
retomar por [`ux_master_plan.md`](../roadmap/ux_master_plan.md) e issue #172; o restante
deste handoff preserva contexto histórico da Wave 2/#94.

## Checkpoint local de UX — 2026-10-15

Em `codex/ux-integration-172`, Configurações tem motion local parcial vinculado a
estados reais: seletores/botões, teste e salvamento, feedback/resultados, disclosures
de diagnóstico/detalhes e entrada do diálogo de provider. A suíte focal da página
passou (9 testes), build passou, lint não teve erros (há avisos) e `git diff --check`
passou. O checklist `../roadmap/ux_motion_implementation_checklist.md` marca A05,
A10, A11 e T20 como parciais. Não há aprovação visual ainda; não marcar concluído.
O smoke check do Maestro real no Workspace continua pendente. Não houve alteração
nas transições entre rotas nem integração visual da Início/Workspace nesta rodada.

O usuário confirmou agente AGY preparatório próprio, separado do Maestro, com
histórico e ferramentas para múltiplos arquivos/cross-check/iterações. Manter apenas
JSON atual, sem banco de rascunhos ou recuperação durável própria da preparação.
A rev-01 só nasce na confirmação final; UX de revisão posterior rev-01 → rev-02
não faz parte desta entrega. Q1/Q2 foram aprovadas: unidade obrigatória, quantidade
opcional sem total quando ausente; descartar conversa somente após criação bem-sucedida,
preservando base/fontes e conservando preparação em falha para retry. As decisões de
produto e a spec técnica foram fechadas antes da execução; três fatias TDD sequenciais na mesma issue:
preparar/interpretar → iterar/validar → confirmar/descobrir. Revisões finais Spec e
Standards sequenciais. Direção final: a primeira fatia somente configura/reutiliza
leitura documental e runtime AGY existentes, sem modificar código do Maestro ou
leitor compartilhado. Limites atuais valem também na Início, com aviso de leitura
parcial. Melhorias documentais ficam nas issues agênticas do app, não na #174.
#70/ADR-008 e #148/#94 são antecedentes; #62/#63 continuam futuras. A frase de
checkpoint que dizia “a implementação ainda não foi iniciada” descrevia apenas o
estado anterior ao início da execução e está superada pelo PR #176.

**Progresso da primeira fatia visual da #172 — 2026-10-14:** começou a integração de
Configurações no app real, na branch `codex/ux-integration-172`. A seção Aparência foi
movida para o topo; Normal/CleanPNCP e Abaixo/Lateral quando houver espaço usam
controles segmentados; Abertura do chat também expõe explicitamente as duas opções.
Os valores/defaults persistidos e setters existentes foram mantidos. Os testes
frontend (197/197), lint e build passaram. A inspeção desktop/mobile foi local; o
backend local não estava ativo, então RouterLLM apareceu em estado de erro e sua
visualização com dados reais ainda requer validação. A fatia continua local e não
está pronta para integração/publicação; semântica de Exibir raciocínio e reconciliação
com o pill Maestro/mobile seguem pendentes.

Preservar os protótipos. Reutilizar os contratos entregues na #162; não restaurar
scheduler antigo. #107/#130/#134/#141/#168 conservam escopos residuais.
Benchmarking funcional continua condicionado à #100. Integração não afirma deploy.
O checkpoint de 2026-10-10 abaixo é histórico quanto a andamento e próxima etapa.

## Tracker checkpoint histórico — 2026-10-10

#161 is closed with implementation e977ee4 and recorded validation limits. #162 is
now authorized/in execution on codex/workspace-browser-162 with the approved UX
reference 34804be; Stage 1 and cumulative acceptance/reviews are not declared complete.
Resume this work from [workspace_browser_editais_atas_spec.md](../architecture/workspace_browser_editais_atas_spec.md)
and the current #162 tracker. Before Stage 2, reconcile/include the completed scheduler
line ecbb11d (#170) and efd0a07 (#171), under closed parent #169. Do not restore the
permanent daemon or reconstruct foreground admission. Branch delivery is distinct
from merge/deployment status.

#162 plans partial coverage of #134 (browser/text search), #107 (metadata UX) and
#141 (explicit references). Their residual scopes stay open; #130 still owns remote
expansion and #168 the general cold-start/request/SSE/passive-traffic policy.
#127 stays completed under textual map #98: reuse the one Candidate Dossier.
The historical Wave 2 implementation record below is preserved.

`updated`: 2026-10-12

This is the sole authoritative Wave 2 handoff. Older case-by-case handoffs were consolidated here and removed after the `dev -> main` integration.

## Resume here

For current work, read this handoff first and then follow only the canonical references it names. Historical plans, philosophy notes, research records and old unchecked checklists do not define the current implementation order.

The accepted #94 plan is now captured in:

- [`deep_analysis_investigation.md`](../architecture/deep_analysis_investigation.md) — complete high-level behavior;
- [`deep_analysis_investigation_engineering_spec.md`](../architecture/deep_analysis_investigation_engineering_spec.md) — settled medium-level engineering contract;
- [`deep_analysis_investigation_tickets.md`](../architecture/deep_analysis_investigation_tickets.md) — executable seven-ticket tracer-bullet order;
- [ADR-006](../adr/ADR-006-subagent-architecture.md) — adaptive, resumable/replaceable child trajectories under one Maestro;
- [ADR-016](../adr/ADR-016-workspace-first-adaptive-maestro-interaction.md) — Workspace-first adaptive UX, safe activity and steering;
- [`maestro_workspace_intelligence.md`](../architecture/maestro_workspace_intelligence.md) — canonical integration with Referential, Dossier, ledgers, HITL and memory;
- [`CONTEXT.md`](../../CONTEXT.md) — canonical terminology;
- [`procurement_product_notebook.md`](../roadmap/procurement_product_notebook.md) — dated practitioner knowledge and explicitly deferred questions.

Do not reconstruct #94 from the July/August Deep Analysis drafts, the NotebookLM philosophy proposal, `PROJECT.md`, or the historical `planned_features.md` checklist.

**Recovery checkpoint cleared (2026-09-12):** after an automatic context compaction
exposed that some accepted high-level nuances were no longer active in reasoning, the
original planning conversation was recovered from `conversa_planejamento.txt` and
reconciled into `deep_analysis_investigation.md`. The user accepted that parent plan
and two logic scenarios covering adaptive 200-candidate breadth/selective depth and
incremental Workspace growth. The engineering spec then passed the Ask Matt
`/to-spec` + `/to-tickets` readiness gate: user stories and traceability were made
explicit, and the implementation trail was resized from five overloaded slices to
seven agent-sized tracer bullets. The high-level spec remains the mandatory parent;
#147 may now start from the audited trail.

## Current repository state

- **Serverless hydration trail #169–#171 (2026-09-28):** #169 is the parent
  specification. #170 is committed as `ecbb11d` on
  `codex/serverless-hydration-169-171` with the validated `wake -> drain -> idle`
  background coordinator. #171 is implemented in the dedicated worktree/branch
  `codex/issue-171-foreground-priority`, based on `ecbb11d`: foreground Procurement
  admission now pauses subsequent background resource starts while preserving
  already-running I/O, and `/api/hydration/wake` plus `/api/hydration/status`
  expose only bounded acknowledgement/lifecycle/session fields. The full backend
  suite is green locally (954 passed, 10 skipped); `pytest-xdist` is declared but
  unavailable in this environment, so that run was serial. Independent
  Spec/Standards review and final integration are still pending. Keep this trail
  separate from `main` until that review closes.

- The accepted #94 high-level architecture/UX pass, recovery and scenario decisions
  are committed on `codex/issue-94-engineering-spec`; throwaway prototype sources are
  preserved separately on `codex/issue-94-scenario-prototype` (`713c206`, `eb983a0`).
- The current engineering/audit pass is on `codex/issue-94-engineering-spec`; preserve the untracked raw `prompt agy.txt` reference capture and `.codex-remote-attachments/`.
- PR #114 integrated Wave 2 into `main`.
- PR #124 integrated the modular backend refactor (#115-#122).
- PR #125 fixed the remaining cross-platform CI blocker from #108; #108 is closed.
- PR #140 integrated the canonical Candidate Dossier (#127), implemented in `e7a362c` and merged through `53cfec5`.
- PR #142 integrated the ConfigPage visual refresh (#138), implemented in `cf60f82`.
- PR #144 integrated the synthetic AGY provider compatibility probe (#109), with the follow-up pacing correction from #145 in `e287167`.
- PR #143 integrated structured PNCP observability (#136) in `65b0d325`.
- The mobile experience (#137) was integrated directly from `d23b104` through merge `4601195`.
- PR #154 integrated Investigation continuity across conversation deletion (#152).
- PR #155 integrated focused adaptive Investigation reads and child trajectories (#148).
- PR #156 integrated durable active-turn steering (#149).
- The cumulative base used for #151 contains the completed #153 wide-investigation
  behavior and #150 Research Artifact/trajectory UX.
- #151 is implemented and validated in the dedicated
  `codex/issue-151-consolidation` branch. The independent review corrections are
  applied and final validation is green; integration/CI remain the closing gate. It
  removes the superseded parallel Deep Analysis transport, consolidates product evals
  and normalizes provider launch attribution.
- #97 is now the only remaining Railway DEV runtime cutover proof for #94 after #151
  is reviewed and integrated.
- New work should start from current `main`; the Candidate Dossier follow-up is complete and its dedicated branch is no longer needed.

Wave 2 is already contained in `main`. There is no pending Wave 2 merge.

## Final Wave 2 status

The Wave 2 behavior release gate is complete. The user manually reran the complete in-scope Railway DEV matrix against the final audited product and reported every in-scope case green:

- cases 1–10: green;
- cases 13–19: green;
- cases 11–12: deliberately deferred Deep Analysis scope.

The final isolated Chromium validator run for cases 16–19 was GitHub Actions run `34078545038`; all four passed against Railway DEV.

Issues already closed after stabilization include #84, #87, #88, #95, #99, #110, #127, #136, and #137. #138 is also complete and closed after PR #142.

## Current next order

The post-refactor decision supersedes the earlier sequencing recorded in this handoff:

1. **Candidate Dossier is complete**, with the canonical focused candidate record and bounded projections consumed by `Focus Packet` and `obter_detalhes_candidato` integrated in PR #140.
2. **#94 is the active feature; its high-level plan and post-recovery engineering audit are accepted.** Deep Analysis is an adaptive investigation intent coordinated through a durable `Investigation`; Maestro remains the sole root and evidence remains application-owned.
3. **#151 is review-ready.** The cumulative #147/#152/#148/#149/#153/#150 behavior is
   exercised as one Investigation product path; fixed Deep Analysis endpoints/stream
   transport are gone, product evidence evals hard-fail unsafe provenance, and public
   provider launch attribution is normalized even when AGY omits accepted launches
   from its ordinary step stream.
4. **#97 is the only remaining #94 runtime gate:** final end-to-end Railway DEV
   validation/cutover after #151 review/integration. It is not a second Deep Analysis
   implementation issue. RAG (#62), NotebookLM (#63) and external long-research
   harnesses remain replaceable future strategies unless separately selected by evals.

Backlog cleanup completed with this planning pass: #64 (old Document Intelligence PRD), #101 (parallel durable intent model) and #132 (ad-hoc investigation map) are superseded by #94; #62/#63/#100 are no longer `ready-for-agent`; old Benchmarking/ETP issues #5–#7 retain product ideas but must be re-specified against the current canonical architecture before implementation.

#108 is complete and closed after PR #125.

Future/planned reasoning work remains separate: #111 (provider-aware reasoning effort) and #112 (multiple interleaved reasoning spans preserved across tools/reload). The synthetic provider compatibility probe (#109) is complete.

## Settled behavior contract

1. HITL resumes the same live turn. The agent may answer a checkpoint, reason, call a real tool, ask a distinct checkpoint, and continue to one terminal response.
2. Replaying the exact same HITL question/options in that turn reuses the accepted answer and does not open another modal. A genuinely different question creates a new checkpoint.
3. Required HITL paths include simple question -> final answer, question A -> real tool -> distinct question B -> final answer, and exact replay of question A without another modal.
4. Two real calls to the same tool execute twice and create two distinct, ordered, canonical activity entries.
5. Public activity exposes canonical names and safe child identity only; it must not leak raw provider/tool payloads, secrets, private trajectory IDs, conversation IDs, parent-turn internals, checkpoint internals, or hidden chain-of-thought.
6. Same-conversation overlap produces a local conflict while the first stream continues; other conversations/workspaces remain independent.
7. Cancellation persists as `Stopped`, freezes text and elapsed time, survives reload, and creates no empty assistant bubble.
8. Reload preserves selected conversation, message/activity attribution, terminal state, timer state, and retry behavior.
9. Loops, `error in input stream`, empty completed turns, durable duplicate answers, shared-session DB errors, stale timers, and cross-conversation/workspace contamination are regressions.

The fixed welcome message is not a durable assistant answer and must be excluded from duplication oracles.

## Validation evidence retained

Final Wave-focused validation before integration:

- backend Wave-focused suite: `137 passed, 5 skipped`;
- frontend unit suite: `140 passed` across 18 files;
- frontend production build: passed;
- frontend lint: zero errors;
- `git diff --check`: clean;
- user manual Railway DEV matrix: cases 1–10 and 13–19 green.

The Vitest configuration was tightened so plain `npm test` no longer discovers Playwright E2E files under `frontend/e2e/`.

Integration CI was compared against the old `main` baseline rather than pretending pre-existing failures were introduced by Wave 2:

- old `main` backend CI: `15 failed, 608 passed, 6 skipped`;
- PR #114 backend CI after the two test-only fixes: `13 failed, 703 passed, 6 skipped`;
- frontend CI and Docker image build passed;
- post-merge `main` frontend passed; backend still failed on the same baseline cross-platform/test-environment categories, so the deploy job was skipped.

Those baseline CI failures were tracked by #108. The final remaining `AGY_STORAGE_DIR` portability failure was fixed by PR #125, and #108 is closed.

### #151 Investigation consolidation validation (2026-09-15)

The final #151 worktree validation is green and deliberately offline except for the
future #97 Railway DEV gate:

- consolidated backend Investigation/runtime/security/evidence/scope matrix, using
  the project venv and `pytest -n 4 --dist=worksteal` across the 21 canonical files
  listed in the engineering spec: **271 passed, 5 skipped, 29 warnings in 102.54s**;
- additional consolidation/module-boundary regression set
  (`test_analysis_stream.py`, `test_issue_97_legacy_paths.py`,
  `test_backend_modular_refactor_122.py`, `test_prompt_modularity.py`, and
  `test_investigation_product_evals_151.py`): **30 passed, 12 warnings**;
- isolated runtime regression for the configurable focused child budget:
  **1 passed**;
- frontend `npm test -- --maxWorkers=4`: **21 files, 163 tests passed**;
- frontend `npm run build`: passed; Vite reports only the existing >500 kB bundle
  advisory;
- frontend `npm run lint`: exit 0 with warnings only; the #151-created dead
  `emitClientToolCall` compatibility helper was removed before this final run;
- backend `python -m compileall -q -j 4 backend/app backend/tests`: passed;
- `git diff --check HEAD`: passed clean (only Git's configured LF->CRLF notices were
  emitted; no whitespace errors).

Provider limitation retained in the contract: pinned AGY `0.1.8` can accept
`START_SUBAGENT` at the public hook boundary without emitting that launch in the
ordinary provider step stream, and it exposes no application-level addressable
"send to child trajectory X" operation. The application records each accepted public
launch and materializes one synthetic application-attributed child only when the
provider stream fails to supply a matching child; private provider IDs never become
canonical provenance. Checkpoint-seeded successors remain the recovery path when
direct provider continuity is unavailable.

The #151 eval seam also makes unsupported/misattributed evidence a hard failure and
forbids pre-#100 Benchmarking synthesis from fabricating canonical admitted evidence
or Findings. Strategy provenance remains governed by ADR-006: materially adapted
ReSum/DeerFlow/Hermes/Step-DeepResearch methods retain licenses/notices and use a
distinct internal strategy identity when changed.

## Railway evidence and constraints

Historical Wave 2 Railway DEV project/environment:

- project `supportive-delight`: `7c3d5110-4b24-46f5-b80f-dcefd175b915`;
- environment `dev`: `f2d6e1e7-fc8a-46a8-b0a2-4ab6b316a369`;
- backend service: `a0583175-4721-4642-b1b8-c3b0213e602b`;
- frontend service: `fa18b42a-addf-4e80-a680-7fded595f652`;
- public DEV frontend: `https://frontend-dev-5151.up.railway.app/`.

The original final gate checkpoint had backend deployment `9c1f7c34-cac6-4b1a-8927-f30f8e13f67f` in `SUCCESS` on `e7a2dcc`, with frontend deployment `a4b29b64-4e6e-45a5-b375-9f3a67dcbc00` also `SUCCESS`.

Wave 2 deploys were produced by normal GitHub branch pushes and Railway automatic redeploys. No `railway up`, `railway redeploy`, or `railway restart` was used for the stabilization corrections.

## Consolidated engineering history worth retaining

### Case 10 — checkpoint replay/hydration regression

The backend had already completed the HITL turn, but the frontend adapter reapplied a historical checkpoint when later SSE text arrived. That changed local status back to `checkpoint`, reopened a generic modal, and reload could restore an already-answered checkpoint.

The fix resolved only the accepted checkpoint activity, resumed the local turn, and restored checkpoints on hydration only when their durable turn still had `waiting_for_input`. The resulting Railway case 10 passed, including modal closure after reload.

### Cases 11–12 — document tools and Deep Analysis lessons

Historical document-tool defects found while probing Deep Analysis included:

- RouterLLM fallbacks calling nonexistent `.chat()` instead of `.invoke()` / `AIMessage.content`;
- `ItensList` fallback validation omitting required `resumo_contextual`;
- missing `CandidateDecisionState` import in referential revision resolution;
- `ler_documento(estrategia="auto")` selecting an unimplemented RAG path for PDFs over 20 pages instead of the existing bounded full-context path.

The focused document-tool correction had `59 passed` at its checkpoint and was later incorporated into the Wave development history.

Deep Analysis testing also established several architectural constraints that remain relevant for #94:

- AGY remains owner of orchestration; do not recreate a second top-level deep-analysis orchestrator.
- Parent/child attribution must use public hooks/trajectory identity rather than private SDK transcripts.
- `start_subagent` can be accepted by a public hook even when the launch is absent from the normal received-step stream; child attribution therefore cannot depend only on that stream event.
- Frontend activity identity must include trajectory/child attribution so parent and child updates sharing a step name do not overwrite each other.
- A green UI/termination test does not prove document-analysis quality. One historical case 11 run completed with a visible child and persisted output while the model's candidate/file claims were still not independently validated. #94 must test attribution and behavior separately from substantive analysis quality.
- Model rejection via a hook does not remove a tool from the model's available menu. For direct Deep Analysis commands, the parent tool surface was narrowed so document work belongs to the child while the same AGY/RouterLLM loop remains in control.

Cases 11–12 were intentionally removed from the Wave 2 release gate and are the historical basis for #94 rather than unfinished Wave 2 blockers.

### PNCP items/cache regression diagnosis

A historical regression analysis found two backend failure modes worth keeping as regression knowledge:

1. PNCP metadata may return `itens` as a HATEOAS URL/object rather than `List[dict]`. Treating that link as item data caused Pydantic validation failure, prevented `metadata_json` from being cached, and made reopening candidate details look like repeated slow refetching.
2. Estimated-value calculation treated `meta_obj.itens` elements as objects although they are dictionaries, causing attribute access errors.

When this area is changed again, tests should cover HATEOAS `itens`, actual item enrichment, persisted metadata cache, and dictionary-based estimated-value calculation. Do not blindly reapply the old proposed patch without checking the current code first.

### File-format/runtime caution

`frontend/entrypoint.sh` must remain LF-only. CRLF previously produced `BACKEND_PORT: bad variable name` in Railway.

## Current future queue

- #94 — implementation is complete through the review-ready #151 consolidation; close
  only after #151 receives commit/test/review evidence.
- #97 — the only remaining runtime proof: end-to-end Railway DEV
  verification/cutover after #151 integration, not a competing implementation track.
- #111 — provider-aware reasoning effort / thinking level.
- #112 — preserve independently expandable reasoning spans interleaved with tool calls and reload.

Wave 2 itself is complete and merged. Future work should start from current `main`, not from the historical Wave 2 worktrees or deleted case handoffs.
