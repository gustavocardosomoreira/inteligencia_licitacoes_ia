# Price-basis transformation — canonical specification

`status`: `ACTIVE`
`tracker`: `#166`
`blocks`: `#131`
`related`: `#99`, `#128`, ADR-012

Updated 2026-12-12. The post-review decisions for #193 establish qualitative
comparability and a single price-saving tool with explicit operations.

## Purpose

Represent and execute auditable transformations between an observed price and the basis required by the active Research Referential without rewriting the original Price Observation or moving semantic comparability decisions into deterministic string/unit heuristics.

## Ownership

`PriceObservation` owns the factual price as published or evidenced by a document linked to a contratação. It remains referential-neutral. An explicit correction or completion replaces its fields and keeps its identifier. A price-basis transformation records its result separately and preserves the source value.

When the observation is corrected, affected assessments and transformations must
reflect the corrected facts. An earlier transformation cannot silently be reused
for changed operands. Assessment correction is explicit per target within the
same revision; a change to the Research Referential still creates a successor revision.

`precos_salvar` receives the qualitative assessment and any applicable
evidence-backed transformation as one decision. It accepts a new source
observation with its assessments, an assessment-only write to an existing
observation, or a factual correction with the affected assessments. Maestro
provides the applicable operands when creating or replacing an assessment. The
application validates and calculates the transformation and persists the call atomically.
The source price and the transformation retain their separate audit records.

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

Use when the result changes the commercial basis observed in the source. R$ 500 for a box documented as containing 100 units converts to R$ 5 per unit.

Maestro identifies and saves conversions supported by the document. The original value and basis, converted value and target basis, formula, reason and evidence remain visible. A converted value can enter primary statistics when its assessment selects it for the primary sample and it satisfies the objective eligibility rules. Neither saving nor using an eligible conversion requires a separate user approval. The prompt guidance for Maestro's judgment about when to convert is tracked in #192.

General native HITL remains available for research decisions. The former rule
requiring explicit acceptance of the exact conversion within its Referential
Revision is superseded; it is recorded as historical context in ADR-012.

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
- provenance/version.

The record never replaces the source Price Observation.

Several operands may point to the same evidence reference when one source excerpt supports them together. The audit model does not duplicate that evidence merely to create one record per operand.

## Evidence-verification seam

Operand evidence uses the shared evidence-verification boundary from ADR-005. The application validates source references, scope and arithmetic inputs. Maestro interprets which facts the document supports and whether the conversion is justified.

## Report projection

The report is a flexible working table with little mandatory prose. It organizes prices into three methodological groups:

1. **Preços na mesma base**;
2. **Preços calculados a partir do valor global**;
3. **Preços convertidos para a base de comparação**.

Each row shows the comparability label from the active qualitative scale. Groups 2 and 3 show the original and transformed values separately, mark the transformed value with `*`, and show a concise formula and reason.

The working report and preview use current observations, assessments and
transformations. Issued PDFs retain the original generated bytes in the Workspace
history, independently of later corrections (ADR-012). The previous percentage
display and report-sample freezing are superseded.

During preparation, the preview identifies references that satisfy the objective
requirements and references that still need resolution. Issuance uses the
validated primary selection and its canonical statistics.

In the app/Markdown visualizer, the original price keeps the existing evidence thumbnail for the place where it was found. The `*` points to a compact footnote containing the formula/reason and evidence thumbnails for the operands used in the calculation. Use one thumbnail per distinct supporting excerpt: if value, quantity, and period are evidenced together, one thumbnail is enough; if they come from different excerpts, show each relevant thumbnail.

Excel does not need evidence thumbnails. The working artifact mirrors the deterministic calculation with an editable spreadsheet formula while preserving the original value beside the suggested transformed value, and places compact textual notes/references after the price tables: contratação/documento, page/locator, formula/reason, and the verified operand excerpts. A separate evidence-only worksheet is not required. The persisted transformation still stores the backend-computed result and provenance; the spreadsheet formula is the editable projection for the user.

The detailed visual mockup of the complete price/statistics table is intentionally outside #166. This issue defines the semantics and minimum audit projection needed by that later visualization.

## Statistical seam with #131

#166 defines the semantic contract and audit record. #131 owns the deterministic statistical module and must consume these revisioned relations/transformations rather than rediscover compatibility through textual equality of unit, package, or scope fields.

#131 calculates price statistics over comparable **unit prices**. A global source value may feed `derived_from_global`. The estimated total for the research is the adopted unit price multiplied by the research quantity. The unit-price population preserves the provenance of `same_basis`, supported `derived_from_global` and supported `converted_basis` values.

## Non-goals

This specification does not define generic automatic transformations for inflation, currency, BDI, taxes, discounts, arbitrary service franchises such as unlimited km -> 2,000 km, or official engineering-cost tables. It also does not define the final visualization of #128.

## Acceptance

- Price-basis relation is revision-specific and does not become a factual Price Observation field.
- Equivalent unit notation can remain `same_basis` without a deterministic exhaustive unit dictionary.
- Global derivation records evidence for its operands. Maestro identifies the source facts and the backend produces the value by deterministic arithmetic.
- A supported conversion records original and converted values, formula, reason and evidence.
- A conversion enters primary statistics according to the qualitative selection and objective eligibility rules, without separate approval.
- No transformation silently overwrites or counts as direct evidence.
- The report shows the qualitative label in each methodological group and `*` footnotes for transformed values.
- The app visualizer can render evidence thumbnails for the original price and verified operands; Excel uses compact textual references/footnotes instead of thumbnails.
- Excel export can expose the suggested transformed value as an editable formula while retaining the deterministic persisted result for audit.
