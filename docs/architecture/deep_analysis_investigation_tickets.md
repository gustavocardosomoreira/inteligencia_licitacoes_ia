# Deep Analysis / Investigation implementation trail

`date`: `2026-09-15`

`parent`: [#94](https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/94)

`engineering spec`: [`deep_analysis_investigation_engineering_spec.md`](deep_analysis_investigation_engineering_spec.md)

`product E2E`: [`deep_analysis_investigation_e2e_scenarios.md`](deep_analysis_investigation_e2e_scenarios.md)

`status`: `IMPLEMENTED THROUGH #151 — REVIEW READY; #97 RAILWAY DEV GATE REMAINS`

This is the implementation order derived from the accepted engineering spec. Each
ticket is a tracer bullet with a coherent product seam; none introduces a second
top-level orchestrator or a universal Research Engine.

The recovered high-level parent and two logic scenarios were accepted by the user.
The engineering spec was then checked against the `/to-spec` and `/to-tickets`
contracts. Two overloaded slices were split so that each implementation ticket fits a
fresh context window and leaves a behaviorally verifiable product seam.

| Order | Issue | Purpose | Depends on |
| --- | --- | --- | --- |
| 1 | [#147](https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/147) | Establish Investigation identity, immutable candidate-population snapshots, trajectory references and semantic checkpoints | — |
| 2 | [#152](https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/152) | Preserve Investigation continuity when its originating conversation is deleted | #147 |
| 3 | [#148](https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/148) | Make focused Deep Analysis adaptive across bounded reads, resumable/successor child trajectories and capability-owned admission | #147 |
| 4 | [#149](https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/149) | Add durable active-turn steering without creating a concurrent root turn | #147 |
| 5 | [#153](https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/153) | Investigate wide candidate sets with batch-before-fan-out and incremental Workspace growth | #147, #148 |
| 6 | [#150](https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/150) | Build read-only trajectory inspection and Research Artifact UX | #147, #148, #153 |
| 7 | [#151](https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/151) | Consolidate evals, remove superseded Deep Analysis paths and hand off to #97 | #147, #148, #149, #150, #152, #153 |

## Parallelism

After #147 establishes the durable seam, #152, #148 and #149 can proceed independently.
#153 then adds wide coverage and growth behavior on top of #148. #150 consumes the
application-owned Investigation/trajectory/scope projections after wide-scope behavior
is settled. #151 is intentionally last.

Implementation checkpoint (2026-09-15): the cumulative #147/#152/#148/#149/#153/#150
behavior is present in the #151 consolidation worktree, and #151 has completed its
offline/runtime/product-eval consolidation and legacy-path removal. The independent
review corrections are applied; branch integration/CI are the remaining closing gate.
After that integration, #97 is the only remaining Railway DEV runtime cutover proof
for #94.

#152 owns the conversation-deletion integration through a narrow injected retention
port. The Workspace Core remains independent from Investigation models/cases;
deletion uses an existing checkpoint or a deterministic application-state fallback and
performs no model/network call inside the deletion transaction. A failed retention
preflight aborts deletion atomically.

The #151 consolidation must execute/score the product E2E narratives in
`deep_analysis_investigation_e2e_scenarios.md`, not only the lower-level runtime and
persistence test matrix.

The validated throwaway logic prototypes remain primary sources on
`codex/issue-94-scenario-prototype` at commits `713c206` and `eb983a0`. Production
implementation absorbs their decisions; it does not merge the prototype HTML shell.

## Deferred on purpose

- [#62](https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/62)
  local RAG and [#63](https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/63)
  NotebookLM remain future evaluated retrieval strategies, not #94 dependencies.
- [#100](https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/100)
  remains the future Benchmarking capability and still needs its own evidence/coverage
  contract before implementation.
- [#126](https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/126)
  remains the independent Learning Proposal / Experiential Memory lifecycle.
- [#97](https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/97)
  is the post-#94 Railway DEV integration/cutover gate, not another Deep Analysis
  implementation ticket.
