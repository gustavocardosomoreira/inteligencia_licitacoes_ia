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

A `PriceBasisTransformation` is the conceptual audit record for an actual derived/converted value. The implementation may evolve or replace the existing `NormalizationProposal` / `DerivedComparableObservation` storage model; those names are not requirements of this specification.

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

### `unclear`

Use when the available evidence is insufficient to classify or transform the price safely. The original observation remains available; no derived value is fabricated.

## Transformation record

An executed transformation preserves at least:

- source Price Observation identity;
- referential revision;
- relation (`derived_from_global` or `converted_basis`);
- source and target price bases;
- evidence-backed inputs;
- deterministic formula/recipe;
- calculated result;
- concise rationale and evidence references;
- provenance/version;
- statistical-admission state when acceptance is required.

The record never replaces the source Price Observation.

## Report projection

The report is a flexible working table with little mandatory prose. It organizes prices into three methodological groups:

1. **Preços na mesma base**;
2. **Preços calculados a partir do valor global**;
3. **Preços convertidos para a base de comparação**.

High/Medium/Low remains a row-level comparability signal inside these groups. Groups 2 and 3 show the original and transformed values, mark the transformed value with `*`, and show a concise formula/reason so the user can keep, edit, or remove the suggested cell in the exported working artifact.

## Statistical seam with #131

#166 defines the semantic contract and audit record. #131 owns the deterministic statistical module and must consume these revisioned relations/transformations rather than rediscover compatibility through textual equality of unit, package, or scope fields.

#131 may calculate statistics only over an explicitly named population and measure. `same_basis`, supported `derived_from_global`, and accepted `converted_basis` values remain distinguishable in provenance even if a future/report policy combines them into a broader sensitivity population.

## Non-goals

This specification does not define generic automatic transformations for inflation, currency, BDI, taxes, discounts, arbitrary service franchises such as unlimited km -> 2,000 km, or official engineering-cost tables. It also does not define the final visualization of #128.

## Acceptance

- Price-basis relation is revision-specific and does not become a factual Price Observation field.
- Equivalent unit notation can remain `same_basis` without a deterministic exhaustive unit dictionary.
- Global derivation requires evidenced operands; LLM semantic judgment selects them and backend arithmetic produces the value.
- Converted basis preserves original and converted values plus reason/evidence and requires explicit acceptance for primary-statistics admission.
- Transformation creation/display is separate from statistical admission.
- No transformation silently overwrites or counts as direct evidence.
- Report projection exposes the three methodological groups with comparability score inside each group.
