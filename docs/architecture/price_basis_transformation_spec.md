# Price-basis transformation — canonical specification

`status`: `ACTIVE`
`tracker`: `#166`
`blocks`: `#131`
`related`: `#99`, `#128`, ADR-012

## Purpose

Represent and execute auditable transformations between an observed price and the basis required by the active Research Referential without rewriting the original Price Observation or moving semantic comparability decisions into deterministic string/unit heuristics.

## Ownership

`PriceObservation` owns the factual price as published or evidenced by the source. It remains referential-neutral and immutable.

The revision-specific comparability assessment owns the relation between that observation and the requested price basis:

- `same_basis`;
- `derived_from_global`;
- `converted_basis`;
- `unclear`.

A `PriceBasisTransformation` is the single audit record for an actual derived/converted value. The unused `NormalizationProposal` / `DerivedComparableObservation` model is superseded by this contract and should be removed rather than carried forward behind a compatibility layer.

## Relation semantics

### `same_basis`

The observed value already represents the requested commercial basis. Equivalent notation does not itself create a transformation: `UN` and `Unidade`, `M2` and `m²`, `m3` and `m³` may be the same basis when the document context supports that reading.

### `derived_from_global`

Use only when the source gives a global value and also supplies the structure needed to reveal the target basis. The LLM decides that the decomposition is semantically supported and identifies the evidence-backed operands; application code performs the arithmetic.

Examples:

- global R$ 100,000 for 10 vehicles -> R$ 10,000/vehicle;
- global R$ 120,000 for 12 months -> R$ 10,000/month;
- global R$ 120,000 for 10 vehicles over 12 months -> R$ 1,000/vehicle/month;
- global R$ 200,000 explicitly covering 2,000 m² -> R$ 100/m².

Missing period, quantity, composition, or payment structure cannot be invented merely because it is common in similar contracts.

### `converted_basis`

Use when the result changes the commercial basis observed in the source. Example: R$ 500 per box containing 100 units -> proposed R$ 5 per unit.

The system may calculate and display this proposal automatically. The original value, original basis, converted value, target basis, formula/recipe, reason, and evidence remain visible. A converted value requires explicit user acceptance before inclusion in the primary statistical population.

That acceptance is scoped to the exact transformation and Research Referential revision. Changing the revision or the evidence-backed operands/formula creates a distinct transformation that is not covered by an earlier acceptance. The implementation does not need a new heavyweight approval workflow: the existing suggestion/acceptance interaction is sufficient as long as unaccepted converted values remain outside the primary statistical population.

### `unclear`

Use when the available evidence is insufficient to classify or transform the price safely. The original observation remains available; no derived value is fabricated.

## Transformation record

An executed transformation preserves at least:

- source Price Observation identity;
- referential revision;
- relation (`derived_from_global` or `converted_basis`);
- source and target price bases;
- evidence-backed inputs, with each operand linked to the evidence reference that supports it;
- deterministic formula/recipe;
- calculated result;
- concise rationale and evidence references;
- provenance/version;
- statistical-admission state when acceptance is required.

The record never replaces the source Price Observation.

Several operands may point to the same evidence reference when one source excerpt supports them together. The audit model does not duplicate that evidence merely to create one record per operand.

## Evidence-verification seam

Every operand evidence reference is routed through the shared evidence-verification module from ADR-005. For #166 the runtime implementation is intentionally a permissive placeholder that returns `verified=true`; it may locate an exact normalized page on a best-effort basis, but a failure to locate the text does not block the transformation.

Issue #167 owns the eval-driven decision about replacing that placeholder with exact matching, fuzzy/search heuristics, an optional lightweight recovery model, or no additional verifier at all. #166 must depend on the seam, not on one hard-coded matching strategy.

## Report projection

The report is a flexible working table with little mandatory prose. It organizes prices into three methodological groups:

1. **Preços na mesma base**;
2. **Preços calculados a partir do valor global**;
3. **Preços convertidos para a base de comparação**.

The row-level comparability signal is the numeric 0–100 score displayed as a percentage inside these groups. Internal eligibility/status fields may still govern workflow, but `direct`/`partial` and High/Medium/Low are not parallel user-facing score labels. Groups 2 and 3 show the original and transformed values, mark the transformed value with `*`, and show a concise formula/reason so the user can keep, edit, or remove the suggested cell in the exported working artifact.

In the app/Markdown visualizer, the original price keeps the existing evidence thumbnail for the place where it was found. The `*` points to a compact footnote containing the formula/reason and evidence thumbnails for the operands used in the calculation. Use one thumbnail per distinct supporting excerpt: if value, quantity, and period are evidenced together, one thumbnail is enough; if they come from different excerpts, show each relevant thumbnail.

Excel does not need evidence thumbnails. The working artifact mirrors the deterministic calculation with an editable spreadsheet formula while preserving the original value beside the suggested transformed value, and places compact textual notes/references after the price tables: contratação/documento, page/locator, formula/reason, and the verified operand excerpts. A separate evidence-only worksheet is not required. The persisted transformation still stores the backend-computed result and provenance; the spreadsheet formula is the editable projection for the user.

The detailed visual mockup of the complete price/statistics table is intentionally outside #166. This issue defines the semantics and minimum audit projection needed by that later visualization.

## Statistical seam with #131

#166 defines the semantic contract and audit record. #131 owns the deterministic statistical module and must consume these revisioned relations/transformations rather than rediscover compatibility through textual equality of unit, package, or scope fields.

#131 must calculate price statistics over the **unit-price measure only**. Mean, median, quartiles, dispersion and the adopted reference price never use row-level global totals. A global source value may feed `derived_from_global`; after a unit reference price is chosen, the estimated total for the research is calculated as adopted unit price × research quantity. `same_basis`, supported `derived_from_global`, and accepted `converted_basis` values remain distinguishable in provenance within that unit-price population.

## Non-goals

This specification does not define generic automatic transformations for inflation, currency, BDI, taxes, discounts, arbitrary service franchises such as unlimited km -> 2,000 km, or official engineering-cost tables. It also does not define the final visualization of #128.

## Acceptance

- Price-basis relation is revision-specific and does not become a factual Price Observation field.
- Equivalent unit notation can remain `same_basis` without a deterministic exhaustive unit dictionary.
- Global derivation records operand evidence references; LLM semantic judgment selects them and backend arithmetic produces the value. The current evidence-verification adapter is the permissive placeholder documented in ADR-005/#167.
- Converted basis preserves original and converted values plus reason/evidence and requires explicit acceptance for primary-statistics admission.
- Acceptance is scoped to the exact transformation/referential revision without requiring a new dedicated approval workflow.
- Transformation creation/display is separate from statistical admission.
- No transformation silently overwrites or counts as direct evidence.
- Report projection exposes the three methodological groups with the 0–100 comparability percentage inside each group and `*` footnotes for transformed values.
- The app visualizer can render evidence thumbnails for the original price and verified operands; Excel uses compact textual references/footnotes instead of thumbnails.
- Excel export can expose the suggested transformed value as an editable formula while retaining the deterministic persisted result for audit.
