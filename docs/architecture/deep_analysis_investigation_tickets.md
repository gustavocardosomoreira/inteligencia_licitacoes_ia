# Deep Analysis / Investigation implementation trail

`date`: `2026-09-12`

`parent`: [#94](https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/94)

`engineering spec`: [`deep_analysis_investigation_engineering_spec.md`](deep_analysis_investigation_engineering_spec.md)

`product E2E`: [`deep_analysis_investigation_e2e_scenarios.md`](deep_analysis_investigation_e2e_scenarios.md)

`status`: `POST-RECOVERY AUDITED — READY FOR IMPLEMENTATION`

This is the implementation order derived from the accepted engineering spec. Each
ticket is a tracer bullet with a coherent product seam; none introduces a second
top-level orchestrator or a universal Research Engine.

The recovered high-level parent and two logic scenarios were accepted by the user.
The engineering spec and this trail have completed the required consistency pass;
the order below is now implementation authority for #94.

| Order | Issue | Purpose | Depends on |
| --- | --- | --- | --- |
| 1 | [#147](https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/147) | Persist Investigation continuity, candidate-population snapshots, trajectory references and semantic checkpoints | — |
| 2 | [#148](https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/148) | Make Maestro adaptive across batch coverage, bounded reads, child trajectories, Workspace growth, successors and capability-owned admission | #147 |
| 3 | [#149](https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/149) | Add durable active-turn steering without creating a concurrent root turn | #147 |
| 4 | [#150](https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/150) | Build read-only trajectory inspection and Research Artifact UX | #147, #148 |
| 5 | [#151](https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/151) | Consolidate evals, remove superseded Deep Analysis paths and hand off to #97 | #147–#150 |

## Parallelism

After #147 establishes the durable seam, #148 and #149 can proceed in parallel: one
changes investigation/runtime planning, the other changes the active-turn interaction
transport. #150 should consume the application-owned Investigation/trajectory
projections established by #147/#148 rather than inventing frontend-only identity.
#151 is intentionally last.

#147 connects conversation deletion through a narrow injected retention port. The
Workspace Core remains independent from Investigation models/cases; deletion uses an
existing checkpoint or a deterministic application-state fallback and performs no
model/network call inside the deletion transaction. A failed retention preflight
aborts deletion atomically.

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
