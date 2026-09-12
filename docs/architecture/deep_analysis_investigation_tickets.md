# Deep Analysis / Investigation implementation trail

`date`: `2026-09-12`

`parent`: [#94](https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/94)

`engineering spec`: [`deep_analysis_investigation_engineering_spec.md`](deep_analysis_investigation_engineering_spec.md)

`product E2E`: [`deep_analysis_investigation_e2e_scenarios.md`](deep_analysis_investigation_e2e_scenarios.md)

`status`: `PAUSED — REAUDIT AFTER HIGH-LEVEL RECOVERY ACCEPTANCE`

This is the implementation order derived from the accepted engineering spec. Each
ticket is a tracer bullet with a coherent product seam; none introduces a second
top-level orchestrator or a universal Research Engine.

The order below is preserved as the current candidate trail, but it is not execution
authority until the recovered high-level parent specification has been accepted and
the engineering spec/tickets have completed the post-recovery consistency pass.

| Order | Issue | Purpose | Depends on |
| --- | --- | --- | --- |
| 1 | [#147](https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/147) | Persist Investigation continuity, trajectory references and semantic checkpoints | — |
| 2 | [#148](https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/148) | Make Maestro adaptive across bounded reads, child trajectories, successors and capability-owned admission | #147 |
| 3 | [#149](https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/149) | Add durable active-turn steering without creating a concurrent root turn | #147 |
| 4 | [#150](https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/150) | Build read-only trajectory inspection and Research Artifact UX | #147, #148 |
| 5 | [#151](https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/151) | Consolidate evals, remove superseded Deep Analysis paths and hand off to #97 | #147–#150 |

## Parallelism

After #147 establishes the durable seam, #148 and #149 can proceed in parallel: one
changes investigation/runtime planning, the other changes the active-turn interaction
transport. #150 should consume the application-owned Investigation/trajectory
projections established by #147/#148 rather than inventing frontend-only identity.
#151 is intentionally last.

The #151 consolidation must execute/score the product E2E narratives in
`deep_analysis_investigation_e2e_scenarios.md`, not only the lower-level runtime and
persistence test matrix.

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
