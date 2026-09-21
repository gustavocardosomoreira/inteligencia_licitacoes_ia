# Handoff — #131 paused for #166 price-basis transformation

`updated`: 2026-09-19
`status`: #166 implemented and under final stabilization; #131 remains paused until this branch is integrated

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

- a single explicit statistical measure: **unit price**. Global totals remain source/display values and transformation inputs, never values for mean/median/quartiles/CV;
- a single deterministic statistics module shared by report and future #128;
- mean, median, quartiles, sample standard deviation, CV, and STJ diagnostic/sanitation kept distinct from the raw population;
- included/excluded observation IDs, method/version, diagnostics, and provenance;
- frozen reports persist the exact statistical population/result;
- report labels the unit-price statistical measure and calculates the final estimated total only after choosing the unit reference: `preço unitário adotado × quantidade da pesquisa`;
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

The current `NormalizationProposal` / `DerivedComparableObservation` model came from #99 as future infrastructure and was never used. It is now explicitly superseded: remove it and replace it with a single `PriceBasisTransformation` audit record. No compatibility layer or historical-data migration is required for those unused models.

Acceptance of `converted_basis` is scoped to the exact transformation and referential revision, but #166 should not invent a heavyweight approval workflow. Reuse the existing suggestion/acceptance behavior; the only hard rule is that an unaccepted converted value stays outside the primary statistical population.

## Report contract

The report remains a flexible working table with little mandatory prose. Use three methodological groups:

1. prices on the same basis;
2. prices calculated from a global value;
3. prices converted to the comparison basis.

The 0–100 comparability score is displayed as a percentage inside the rows/groups. `direct`/`partial` remain internal workflow/eligibility states and are not parallel user-facing score labels. Groups 2 and 3 expose original plus transformed value, mark the transformed value with `*`, and show concise formula/reason.

Keep the evidence presentation compact. In the app/Markdown visualizer, the original price retains its existing evidence thumbnail; the `*` footnote shows the formula/reason and one thumbnail per distinct evidence excerpt used by the operands. Multiple operands supported by the same excerpt reuse one thumbnail. Excel does not need thumbnails: mirror the deterministic calculation as an editable formula and place compact textual references/notes after the price tables, including contratação/documento, page/locator, formula/reason and verified excerpts. Do not create a separate evidence-only worksheet merely to hold those references.

Do not spend #166 on the final visual mockup of the complete price/statistics report. This issue defines the semantic and audit projection; the richer table/report mockup belongs to the later visualization step after #166 and #131 are stable.

## Decisions locked after #166 review — carry into #131

- Mean, median and every other price statistic are calculated from **unit prices only**. Never fall back row by row from unit price to global total.
- A source with only a global value contributes to statistics only after an evidenced `derived_from_global` produces the requested unit basis.
- Once #131 chooses the unit reference price, the research total is calculated separately as `unit reference × requested quantity`.
- `PriceEvidenceService` still contains legacy/provisional statistical projection code because #166 had to feed transformed values into the existing seam. This ownership is temporary. #131 must move deterministic population selection/calculation into one statistics module shared by reports/future #128; do not preserve duplicate statistical logic in `PriceEvidenceService` and `ReportService`.
- The current sensitivity paths are part of that provisional code and are known to be unsafe to preserve as-is: one live path can use an untransformed `unit_price` for partial/estimated rows, while the frozen-report path still prefers `total_price` before `unit_price`. #131 must rebuild sensitivity populations from the same target-basis unit statistical value used by the primary population, never from raw row totals or an unconverted commercial basis.
- Final report layout should preserve the user's three-table mental model: (1) same-basis rows can show unit and global source fields normally; (2) global-derived rows keep the original global and show the calculated unit value with `*` in the unit-price position, because no original unit value existed; (3) converted/homogenized rows show original unit price and homogenized unit price side by side. The final complete mockup/layout remains #131/#128 work, not a reason to reopen #166 semantics.
- Revisit the report as a whole in #131 instead of patching the legacy PDF piecemeal. The legacy `semantic_similarity` presentation should disappear from the new price report; comparability is the 0–100 score. The Maestro/report narrative must also be redesigned so it does not collapse rows that contain both original and transformed values into one ambiguous `Valor` field. The tables are the authoritative working representation; narrative should consume the same unit-basis statistical projection and make original/global versus transformed/unit values explicit only when useful.
- References/footnotes belong after the price tables in the Excel working artifact; the app visualizer may use clickable evidence thumbnails. A reference can identify the contratação/documento (for example PE/ARP + órgão), full source link when available, and page/locator.
- ADR-005 now defines a replaceable evidence-verification boundary. The current runtime implementation is deliberately a permissive placeholder that returns `verified=true`, with exact normalized matching used only as a best-effort page locator. #167 owns evals and any future exact/fuzzy/lightweight-model verifier. Do not reintroduce verification heuristics inside #131.

## #166 non-goals

Do not generalize this issue into automatic inflation, FX, BDI, taxes, discounts, arbitrary service franchises such as unlimited km -> 2,000 km, or official engineering-cost-table normalization. #128 final visualization also remains separate.

## Suggested implementation order for the new conversation

1. Read AGENTS.md, this handoff, ADR-012, the #166 spec, #166/#131/#99, and the current price evidence model/service.
2. Create/use a dedicated `codex/issue-166-price-basis-transformation` worktree without modifying or discarding the staged #131 WIP.
3. Implement the revisioned relation on comparability plus the auditable `PriceBasisTransformation` contract; remove the unused `NormalizationProposal` and `DerivedComparableObservation` paths rather than adapting them.
4. Make report projection expose the three groups and keep transformation creation separate from statistical admission.
5. Test evidence-backed global derivation, same-basis notation variants, box->unit conversion, explicit acceptance for primary-statistical use, and unclear/unsupported derivation.
6. Review #166 independently. After it is stable/integrated, return to the #131 WIP, remove the obsolete semantic-clustering path, and adapt the retained statistics work to #166.

## Integration caution

#166 and the staged #131 WIP touch the same price evidence models/services. Do not merge them mechanically. Preserve the current #131 worktree as an audit/reference copy; after #166 stabilizes, reconcile #131 deliberately against the new contract and rerun the focused statistics/report/evidence suites.
