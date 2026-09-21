# ADR-012: Price evidence validity is independent from the desired estimate

`status`: `ACCEPTED`

## Decision

Every grounded Price Observation is persisted as a referential-neutral fact. Comparability assessments, report visibility, statistical inclusion, and any transformation of the observed price are separate revisioned decisions. Pesquisa de Preços targets five directly comparable observations from distinct sources and may proceed with an explicit limitation at a minimum of three. Observations assessed from 50% through 79% remain visible in the final report with their mismatches but stay outside primary statistics by default; lower-scoring observations remain available in workspace intelligence.

The organizational default prefers homologated prices and extends the search before supplementing with clearly identified officially published estimated prices. A neutral, upper-oriented, lower-oriented, bounded, or exploratory user objective may guide searching and the reported methodology, but never changes comparability, suppresses contrary valid evidence, or turns a target into the answer.

## Price-basis relation

The relation between an observed price and the price basis requested by a Research Referential belongs to the revision-specific comparability assessment, not to Price Observation. The assessment uses four conceptual relations:

- `same_basis`: the observed price already expresses the same commercial basis. Merely different notation such as `UN`/`Unidade`, `M2`/`m²`, or `m3`/`m³` does not require a transformation when the meanings are equivalent in context;
- `derived_from_global`: the source provides a global price and enough evidenced quantity, period, or composition to reveal the target basis by deterministic arithmetic without changing the commercial object. Example: R$ 120,000 for 10 vehicles for 12 months may yield R$ 1,000 per vehicle/month when those operands are supported by the source;
- `converted_basis`: the transformation changes the observed commercial basis to another comparable basis, such as a box of 100 units to a per-unit price;
- `unclear`: the evidence is insufficient to establish one of the relations above safely.

This relation is orthogonal to the overall comparability score. A candidate may have a high, medium, or low score inside any methodological group because unit/period is only one dimension of comparability.

## Derived and converted prices

A price-basis transformation is separately auditable and never overwrites Price Observation. The LLM may determine, from the document and the active referential, whether a transformation is semantically justified and identify the evidence-backed operands. Arithmetic is executed deterministically by the application and preserves the source observation, source and target bases, inputs, formula or recipe, result, rationale, evidence, provenance, and referential revision.

`derived_from_global` is intentionally narrow: it applies only when the document itself supports the global value and the divisors needed to expose the implicit target basis. Parametric knowledge may help interpret the document, but it is not enough to invent missing quantities, periods, or payment structure.

`converted_basis` may be proposed, calculated, and displayed automatically when useful. The report shows the observed and converted values side by side with the transformation reason. Explicit user acceptance is required before a `converted_basis` value enters the primary statistical population. Creating or displaying the proposal itself does not require prior approval.

Generic transformations such as inflation, foreign exchange, BDI, taxes, discounts, arbitrary service franchises, or official engineering-cost-table normalization are outside this decision unless separately specified.

## Statistical and reporting consequences

No statistical series mixes unit and global measures row by row. Statistical populations must state their measure, included observations, exclusions, method/version, and transformation status. Direct same-basis values, values derived from a supported global total, and values converted to the comparison basis remain distinguishable even when a later policy allows them to participate in a broader population.

Reports are working artifacts rather than final prose. The price table may organize rows into three methodological groups — prices on the same basis, prices calculated from a global value, and prices converted to the comparison basis — while keeping High/Medium/Low comparability as a row-level signal instead of multiplying the report into separate score tables.

This separation trades a simpler candidate-level price field for reproducibility, resistance to selection bias, and explicit control over how transformed prices enter statistical analysis.
