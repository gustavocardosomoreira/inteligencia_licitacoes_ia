# ADR-012: Price evidence validity is independent from the desired estimate

`status`: `ACCEPTED`

Updated 2026-12-12 following the tool-design discussion after #193.

## Decision

A Price Observation records a referential-neutral fact from a document linked to a contratação. Prices entered in Início describe the need and serve as reference inputs. A correction or completion replaces the full observation and retains its identifier. An exceptional incomplete observation can be retained as evidence, with missing fields identified. Missing data required for the calculation prevents statistical use. Deletion is reserved for an erroneous or duplicate record.

`precos_salvar` records source facts and their assessments through one tool. Its
closed input distinguishes registration, assessment of an existing observation,
and factual correction. Registration accepts the complete factual record and
the assessments that Maestro can substantiate. New assessments are linked to the
created observation by the backend. Assessment-only writes use the observation
reference and complete judgments for the affected targets. Omitted targets retain
their assessments. Factual correction requires the exact observation reference,
the complete factual record and replacement assessments for all currently
assessed targets in the active revision. Each call persists atomically.

The versioned document must resolve to a contratação. Início documents remain readable as reference inputs. `precos_observacao_excluir_registro_indevido` requires one exact observation reference and justification. Related assessments, transformations and current findings must be handled so no finding remains supported by the deleted observation. Low comparability, incompleteness or exclusion from the sample are insufficient grounds to delete a valid fact.

Comparability is evaluated qualitatively per target and Research Referential revision. A correction replaces the affected assessment within the same revision. A confirmed change to the referential creates a successor revision. The active scale defaults to Muito alta, Alta, Média, Baixa and Incerta. The scale used for the research is available to Maestro, which can adopt a different scale with justification and use it consistently. Maestro explicitly records each assessment's use as primary, complementary or outside the sample. The backend applies the objective eligibility rules to that selection.

One observation can support several targets, each with its own assessment. Correction of its facts requires explicit replacement of affected current assessments per target, without silently reusing incompatible assessments or transformations. There is no chain of correction versions or asynchronous re-evaluation process. The active application has no numerical comparability scoring in its calculation, queries, reports or UI. Semantic judgment remains Maestro's responsibility.

Pesquisa de Preços defaults to five directly comparable observations from distinct sources and may proceed with an explicit limitation at a minimum usable sample of three. An explicit user request for a different number replaces the collection target for the affected target and turn. The minimum usable sample remains three and the collection target sets no search cutoff.

The organizational default prefers homologated prices and extends the search before supplementing with clearly identified officially published estimated prices. The application records which bounded price-basis routes were actually executed; it does not infer that the homologated market is globally exhausted. After at least one real homologated expansion for the target/revision, Maestro decides whether to reformulate homologated discovery, use another route, or explicitly search published estimated prices. A neutral, upper-oriented, lower-oriented, bounded, or exploratory user objective may guide searching and the reported methodology, but never changes comparability, suppresses contrary valid evidence, or turns a target into the answer.

## Price-basis relation

The relation between an observed price and the price basis requested by a Research Referential belongs to the revision-specific comparability assessment, not to Price Observation. The assessment uses four conceptual relations:

- `same_basis`: the observed price already expresses the same commercial basis. Merely different notation such as `UN`/`Unidade`, `M2`/`m²`, or `m3`/`m³` does not require a transformation when the meanings are equivalent in context;
- `derived_from_global`: the source provides a global price and enough evidenced quantity, period, or composition to reveal the target basis by deterministic arithmetic without changing the commercial object. Example: R$ 120,000 for 10 vehicles for 12 months may yield R$ 1,000 per vehicle/month when those operands are supported by the source;
- `converted_basis`: the transformation changes the observed commercial basis to another comparable basis, such as a box of 100 units to a per-unit price;
- `unclear`: the evidence is insufficient to establish one of the relations above safely.

This relation is independent of the qualitative comparability assessment. Unit and period are among the characteristics Maestro considers along with the object, scope, quantity and commercial conditions.

Maestro decides comparability and any transformation together for each target. The
tool receives the complete assessment and the applicable transformation inputs in
one call. A replacement explicitly reassesses whether the transformation applies
and includes its supported inputs when it does. The application computes the value
and persists the assessment and transformation together. The source observation
and the transformation retain their independent audit records.

## Derived and converted prices

A price-basis transformation is separately auditable and never overwrites Price Observation. The LLM may determine, from the document and the active referential, whether a transformation is semantically justified and identify the evidence-backed operands. Arithmetic is executed deterministically by the application and preserves the source observation, source and target bases, inputs, formula or recipe, result, rationale, evidence, provenance, and referential revision.

Operand evidence uses the same verification boundary as source extraction. The backend validates document references and arithmetic inputs. Interpreting what each operand means in the source belongs to Maestro.

`derived_from_global` is intentionally narrow: it applies only when the document itself supports the global value and the divisors needed to expose the implicit target basis. Parametric knowledge may help interpret the document, but it is not enough to invent missing quantities, periods, or payment structure.

Maestro saves a supported `converted_basis` when the document justifies the relationship and operands. The report shows the observed and converted values side by side with the transformation reason. A converted value selected for the primary sample can enter its statistics when it meets the objective eligibility rules, without a conversion-specific approval interaction. Guidance for Maestro on when to convert belongs to #192. A change in formula, supporting operands or referential revision is evaluated against the applicable facts and revision.

Generic transformations such as inflation, foreign exchange, BDI, taxes, discounts, arbitrary service franchises, or official engineering-cost-table normalization are outside this decision unless separately specified.

## Statistical and reporting consequences

Primary price statistics use the unit-price measure. Mean, median, quartiles, dispersion and the adopted reference price use comparable unit values. A global value can be shown as source evidence or supply a supported `derived_from_global` transformation. The estimated research total is the adopted unit reference price multiplied by the research quantity. Statistical populations state included observations, exclusions, method and provenance, distinguishing direct, derived and converted values.

The price table may organize rows by original, derived or converted basis and uses the qualitative label per row. The working report uses current research data. Report history keeps each issued PDF with its Workspace and date of issuance for download. This replaces the separate report sample freeze.

Both former sample-freezing mechanisms (by price evidence and by candidates) are retired. Each normally exported PDF has an ID, issuance date and Workspace and is consultable and downloadable as the original bytes, without regeneration. The working report and preview reflect subsequent corrections. Document snapshots, question and Benchmarking coverage snapshots, historical migration/data records and immutable evaluation packets retain their independent purposes.

The Art. 23 report is generated deterministically from current data. The default sample follows the registered qualitative judgments. The user may select a subset of the target's registered primary observations for a particular report, without changing those judgments. Preview and export apply the same objective admission rules to the selected subset, recalculate statistics and retain all documented evidence with explicit sample membership. Promotion of complementary or excluded evidence requires a new qualitative judgment. Issued PDF metadata preserves the actual selected observation IDs.

## Historical alternative

The earlier design used a 0–100 comparability score grounded in the comparison dimensions. It proposed a default primary sample from 80% upward, report visibility as partial evidence from 50% through 79%, and internal retention below 50%. The [November 2026 proposal](../architecture/price_research_tools_redesign_proposal.md) preserves the original method for a possible future design. The qualitative policy above governs the application, including statistics and reporting.

The former conversion rule required explicit acceptance of the exact conversion and Referential Revision before primary-statistics admission, even though calculation and display were permitted beforehand. The former report design froze the selected evidence or candidate sample. Both rules are superseded by the decisions above. General native HITL remains available independently of conversions.
