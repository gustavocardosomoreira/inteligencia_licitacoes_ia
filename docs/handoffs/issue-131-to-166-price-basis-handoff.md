# Handoff — #131 paused for #166 price-basis transformation

`updated`: 2026-09-19
`status`: #131 implementation paused at the semantic population seam; #166 should be implemented first

This is a task-scoped handoff. `docs/handoffs/wave2-final-handoff.md` remains the repository-wide current handoff and authority for global sequencing/context.

## Resume objective

Implement GitHub issue #166, **Implementar transformações auditáveis de base de preço**, then return to #131 and finish the deterministic statistics module against the new price-basis contract.

Canonical decision documents for this work:

- `docs/adr/ADR-012-auditable-price-evidence-and-directional-objectives.md`;
- `docs/architecture/price_basis_transformation_spec.md`;
- `CONTEXT.md` — `priceBasisRelation` and `priceBasisTransformation`;
- `docs/roadmap/procurement_product_notebook.md`;
- GitHub #166 and #131.

## Current #131 worktree

- worktree: `E:\gusta\Antigravity Projects\inteligencia_licitacoes_ia\.worktrees\issue-131-statistics`
- branch: `codex/issue-131-statistics`
- HEAD before the documentation checkpoint: `3cf845accedd75dc0d8ec5d537e35c118739d318`
- the #131 implementation is still staged WIP; do not discard, reset, clean, or silently commit it as the #166 implementation.

The staged #131 WIP currently touches 17 backend/test files and is roughly 5k added lines. It contains useful work but also architecture that the #166 decision supersedes.

## Audit result: keep from #131

Keep/adapt these ideas when #131 resumes:

- explicit statistical measure `unit` versus `global`, with no row-by-row fallback;
- a single deterministic statistics module shared by report and future #128;
- mean, median, quartiles, sample standard deviation, CV, and STJ diagnostic/sanitation kept distinct from the raw population;
- included/excluded observation IDs, method/version, diagnostics, and provenance;
- frozen reports persist the exact statistical population/result;
- report labels the selected measure;
- homologated-search exhaustion and estimated fallback remain query-scoped as already corrected;
- CV=25% behavior stays unchanged.

## Audit result: remove/rework from #131

Do not keep the current semantic clustering design as the price-basis contract:

- `PriceObservation.package_scope`;
- `PriceObservation.comparison_scope`;
- `PriceObservation.global_composition_scope`;
- extraction requirements for those fields;
- text/marker grounding heuristics that try to manufacture those values;
- statistical cluster selection by textual equality of unit/package/scope;
- `PriceCompatibilityAnchor` logic that encodes those textual clusters.

Reason: Price Observation is factual evidence. Unit/period/quantity/composition meaning relative to the research need belongs to the revision-specific comparability assessment. #166 now owns that semantic contract.

## Settled #166 domain model

The revision-specific relation is:

- `same_basis` — same commercial price basis; spelling variants such as `UN`/`Unidade`, `M2`/`m²`, `m3`/`m³` do not by themselves create a transformation;
- `derived_from_global` — the source gives a global value and enough evidenced quantity/period/composition to reveal the target basis by deterministic arithmetic;
- `converted_basis` — the operation changes the observed commercial basis, such as box of 100 -> unit;
- `unclear` — evidence is insufficient.

The LLM decides semantic validity and identifies evidence-backed operands. Application code performs arithmetic deterministically.

`derived_from_global` is intentionally narrow. Missing quantity, period, composition, or payment structure cannot be invented from custom/parametric knowledge alone.

`converted_basis` may be proposed/calculated/displayed automatically. The report shows original and converted values plus formula/reason. Explicit user acceptance is required before the converted value enters the primary statistical population; approval is not required merely to create/show the proposal.

The current `NormalizationProposal` / `DerivedComparableObservation` model came from #99 as future infrastructure and may be evolved or replaced. Do not preserve it merely because the tables/classes already exist.

## Report contract

The report remains a flexible working table with little mandatory prose. Use three methodological groups:

1. prices on the same basis;
2. prices calculated from a global value;
3. prices converted to the comparison basis.

High/Medium/Low comparability stays inside the rows/groups. Do not create nine sections. Groups 2 and 3 expose original plus transformed value, mark the transformed value with `*`, and show concise formula/reason.

## #166 non-goals

Do not generalize this issue into automatic inflation, FX, BDI, taxes, discounts, arbitrary service franchises such as unlimited km -> 2,000 km, or official engineering-cost-table normalization. #128 final visualization also remains separate.

## Suggested implementation order for the new conversation

1. Read AGENTS.md, this handoff, ADR-012, the #166 spec, #166/#131/#99, and the current price evidence model/service.
2. Create/use a dedicated `codex/issue-166-price-basis-transformation` worktree without modifying or discarding the staged #131 WIP.
3. Implement the revisioned relation on comparability plus the auditable transformation contract; evolve/remove `NormalizationProposal` and `DerivedComparableObservation` only as the final model requires.
4. Make report projection expose the three groups and keep transformation creation separate from statistical admission.
5. Test evidence-backed global derivation, same-basis notation variants, box->unit conversion, explicit acceptance for primary-statistical use, and unclear/unsupported derivation.
6. Review #166 independently. After it is stable/integrated, return to the #131 WIP, remove the obsolete semantic-clustering path, and adapt the retained statistics work to #166.

## Integration caution

#166 and the staged #131 WIP touch the same price evidence models/services. Do not merge them mechanically. Preserve the current #131 worktree as an audit/reference copy; after #166 stabilizes, reconcile #131 deliberately against the new contract and rerun the focused statistics/report/evidence suites.
