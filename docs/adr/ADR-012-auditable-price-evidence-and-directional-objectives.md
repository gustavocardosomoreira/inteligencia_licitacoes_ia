# ADR-012: Price evidence validity is independent from the desired estimate

`status`: `ACCEPTED`

`updated`: `2026-12-07`

The qualitative design below is approved. The existing runtime still implements
numeric assessments until the tool and policy migration is delivered.

## Decision

Every grounded Price Observation is persisted as a referential-neutral fact. Comparability assessments, report visibility, statistical inclusion, and any transformation of the observed price are separate revisioned decisions. Pesquisa de Preços uses five directly comparable observations from distinct sources as its default acquisition target and may proceed with an explicit limitation at a minimum usable sample of three. When the user explicitly requests a different number of references, that cardinality replaces the default acquisition target for the affected target/turn; it does not change the minimum usable sample or impose a search cutoff.

Comparability uses the active qualitative scale, defaulting to Muito alta / Alta /
Média / Baixa / Incerta. Muito alta expresses near identity in the relevant aspects.
A justified object-specific scale may be adopted and remains identifiable to Maestro.
Assessments preserve their rationale and material differences. Maestro explicitly
records and justifies each assessment's use as primary sample, complementary reference
or outside the sample. The application validates record membership, required calculation
data, evidence references and required transformation acceptance, then calculates over
the recorded primary selection. An unmet requirement returns an actionable impediment
for correction. The application does not silently reclassify comparability or change
that selection. Qualitative labels do not imply numeric scores or automatic inclusion.

The organizational default prefers homologated prices and extends the search before supplementing with clearly identified officially published estimated prices. The application records which bounded price-basis routes were actually executed; it does not infer that the homologated market is globally exhausted. After at least one real homologated expansion for the target/revision, Maestro decides whether to reformulate homologated discovery, use another route, or explicitly search published estimated prices. A neutral, upper-oriented, lower-oriented, bounded, or exploratory user objective may guide searching and the reported methodology, but never changes comparability, suppresses contrary valid evidence, or turns a target into the answer.

## Price-basis relation

The relation between an observed price and the price basis requested by a Research Referential belongs to the revision-specific comparability assessment, not to Price Observation. The assessment uses four conceptual relations:

- `same_basis`: the observed price already expresses the same commercial basis. Merely different notation such as `UN`/`Unidade`, `M2`/`m²`, or `m3`/`m³` does not require a transformation when the meanings are equivalent in context;
- `derived_from_global`: the source provides a global price and enough evidenced quantity, period, or composition to reveal the target basis by deterministic arithmetic without changing the commercial object. Example: R$ 120,000 for 10 vehicles for 12 months may yield R$ 1,000 per vehicle/month when those operands are supported by the source;
- `converted_basis`: the transformation changes the observed commercial basis to another comparable basis, such as a box of 100 units to a per-unit price;
- `unclear`: the evidence is insufficient to establish one of the relations above safely.

This relation is independent of the qualitative comparability assessment. Unit and
period are dimensions to interpret alongside the object's other relevant characteristics.

## Derived and converted prices

A price-basis transformation is separately auditable and never overwrites Price Observation. The LLM may determine, from the document and the active referential, whether a transformation is semantically justified and identify the evidence-backed operands. Arithmetic is executed deterministically by the application and preserves the source observation, source and target bases, inputs, formula or recipe, result, rationale, evidence, provenance, and referential revision.

Operand evidence goes through the same replaceable evidence-verification boundary used by grounded source extraction. The current runtime adapter is deliberately permissive and accepts every quote while #167 measures hallucinated quotes and legitimate OCR/layout mismatches. Normalized exact matching is currently only a best-effort locator; #167 will decide whether a stricter exact/fuzzy/recovery strategy is justified by evals.

`derived_from_global` is intentionally narrow: it applies only when the document itself supports the global value and the divisors needed to expose the implicit target basis. Parametric knowledge may help interpret the document, but it is not enough to invent missing quantities, periods, or payment structure.

`converted_basis` may be proposed, calculated, and displayed automatically when useful. The report shows the observed and converted values side by side with the transformation reason. Explicit user acceptance is required before a `converted_basis` value enters the primary statistical population. Creating or displaying the proposal itself does not require prior approval. Acceptance applies to that exact transformation under that Research Referential revision; a materially different formula/operand set or a new revision is a distinct transformation. This decision does not require a separate heavyweight approval workflow when the product's existing suggestion interaction can record the acceptance explicitly.

Generic transformations such as inflation, foreign exchange, BDI, taxes, discounts, arbitrary service franchises, or official engineering-cost-table normalization are outside this decision unless separately specified.

## Statistical and reporting consequences

Primary price statistics use the unit-price measure. Mean, median, quartiles, dispersion and the adopted reference price never use row-level global totals. A global value may be preserved and displayed as source evidence or used by a supported `derived_from_global` transformation; after the unit reference price is adopted, the estimated total for the research is calculated as unit reference price × research quantity. Statistical populations still state included observations, exclusions, method/version, and transformation status. Direct same-basis unit values, unit values derived from a supported global total, and accepted values converted to the comparison basis remain distinguishable in provenance.

Reports are working artifacts rather than final prose. The price table may organize
rows into prices on the same basis, prices calculated from a global value, and prices
converted to the comparison basis. Each row presents its qualitative comparability
assessment and preserves the basis and transformation provenance.

## Historical numeric alternative

The earlier method used a 0–100 score presented as a percentage within each
methodological group. Assessments from 50% through 79% remained visible with their
mismatches and were excluded from primary statistics by default. The implemented
direct-comparability threshold was 80%. Lower scores remained available for research.
Preserve this methodology and the existing numeric history as a future alternative.
Numeric functions may remain inactive when clearly isolated from the active agent
catalog and qualitative policy. Migration must preserve the substantive comparison
guidance rather than discarding it with the percentage representation.

This separation trades a simpler candidate-level price field for reproducibility, resistance to selection bias, and explicit control over how transformed prices enter statistical analysis.
