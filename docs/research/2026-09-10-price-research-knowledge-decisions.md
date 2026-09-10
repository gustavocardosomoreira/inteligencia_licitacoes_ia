# Historical product decisions: Price Research knowledge, evidence, learning, and HITL

Date: 2026-09-10

Scope: historical recovery and reconciliation only. This note does not change normative architecture or implementation.

## Executive finding

The project already has a strong separation between factual price evidence, research conclusions, reusable learning, and blocking user decisions. The user's concern about redundancy is valid only for a narrow class of Learning Proposals: a proposal that merely repeats a `PriceObservation` or its `ComparabilityAssessment` is redundant and should not be created. A Learning Proposal remains useful in Price Research when it captures a supported, reusable interpretation that is not already represented by the price-evidence schema, such as a recurring specification mismatch, a market/search pattern, a catalog-quality pattern, a pricing-structure constraint, or a proven search tactic. Its role should be proportionally smaller in `pesquisa_precos` than in future `benchmarking`, where the evidence model will necessarily be broader and more qualitative.

The historical search also confirmed that the user had already discussed richer rules for seeking lower/higher prices, limits/ranges, and object-specific search behavior. The exact earlier conversation containing all of those details was not recovered through the accessible Codex task history in this run. The repository does, however, preserve much of the resulting product decision in #64/#66, ADR-012, ADR-013, the canonical architecture, and `CONTEXT.md`. Where the historical human wording was not recovered, this report marks the result as repository-confirmed rather than pretending it was re-read from a user conversation.

## Primary historical conversation evidence recovered

The main accessible Codex task was titled literally **“O agents.md tem instrução sobre comandos?”**, threadId `01a085a5-6d4f-71a1-b9a8-4d90ab7453f8`. Within it, the user stated several product directives that are directly relevant here:

- The AI should save useful information and conclusions without becoming intrusive, and should ask the user when uncertainty affects how research should advance. The user intentionally did not define a fixed cadence or threshold for asking whether knowledge should become memory.
- Learning Proposals may live persistently in the frontend (for example, a list/cards/idea cloud) and can also appear as dismissible conversational suggestions. Decisions such as expanding the candidate pool, trying other keywords, abandoning a path, or otherwise changing how a live research proceeds are state-dependent and should use blocking HITL.
- The user explicitly recalled prior decisions about searching for fewer/more prices, upper/lower limits or ranges, and different approaches for works, services, goods/purchases, Serviço DEMO, and integrated/aggregated contracting. That confirms the discussions existed, but the detailed source conversation was not recovered from the accessible task list during this research.
- The user raised, as a hypothesis to evaluate rather than a settled decision, that Learning Proposals might be more redundant in Price Research because that mode has structured evidence such as Price Observations, while they could be especially valuable in Benchmarking.

No public task URL was exposed by `list_threads/read_thread`; the stable evidence available here is the literal task title and threadId. A second recovered ChatGPT conversation, **“Explicar coortes e amostras congeladas”**, conversation id `6aa22e04-3934-83e9-86b6-445100b07ab3`, clarified that cohorts/frozen samples are durable research state rather than AI memory; it did not add the missing historical object/price-search rules.

The shared conversation `https://chatgpt.com/s/cx_6aa22870ae148191bdf9902225ed66f4` had been opened successfully in a prior task for Candidate Dossier decisions, but its price-research passages were not available as a retrievable source in this research run. It therefore is not used as authority for any reconstructed detail below.

## Confirmed decisions from current primary project sources

### Evidence and the price objective are separate

ADR-012 makes the strongest current statement: every grounded `PriceObservation` is stored as a referential-neutral item/lot fact; comparability, report visibility, and statistical inclusion are separate revisioned decisions. The same ADR defines five directly comparable observations as the acquisition target and three as the minimum usable sample, while allowing neutral, upper-oriented, lower-oriented, bounded, and exploratory objectives to guide search and methodology without changing validity or suppressing contrary evidence. See `docs/adr/ADR-012-auditable-price-evidence-and-directional-objectives.md:1-5` and issue #99: https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/99.

The canonical architecture restates the operational behavior: target 5, proceed with explicit limitation at 3 or 4, continue bounded expansion below 3, and eventually request direction when reasonable routes are exhausted (`docs/architecture/maestro_workspace_intelligence.md:183-192`). It also states that the price objective may affect search priority, sample-selection methodology and the statistic emphasized, but never evidence validity or silent suppression of inconvenient observations (`docs/architecture/maestro_workspace_intelligence.md:202-206`). The same invariants appear in `docs/architecture/domain_and_hitl_protocol.md:68-89` and `CONTEXT.md:330-340`.

The current Price Research prompt implements the same behavior: homologated-first bounded expansion, 5 as target, 3 as minimum, and a blocking question only when the bounded search returns `input_required` below 3 (`backend/app/skills/pesquisa_precos_skill.md:12-18`, `31-42`, `115-122`).

### Object-specific research strategy was explicitly designed

Issue #66 is the clearest preserved historical product specification: https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/66. It records an object-classification-to-strategy matrix:

- **Bem Simples** — independent items; Price Research compares item by item.
- **Serviço** — independent items; Price Research compares item by item.
- **Serviço DEMO** — independent items; Price Research compares item by item.
- **Serviço de Engenharia simples / Obra comum standardized by SINAPI/EMOP** — skip for this application.
- **Serviço de Engenharia complexo** — treat like an integrated contracting scope.
- **Contratação Integrada** — compare the whole set/frentes for similarity; individual item reuse can still be valid when that item's specific scope has not been merged or expanded.
- **Concessões** appeared as a Benchmarking-oriented complex case rather than a Price Research target.

Issue #64 preserves the same design and its reasoning: https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/64. It also records pricing-structure patterns that must not be silently mixed (for example, monthly rental versus acquisition, franchise versus unlimited, daily versus monthly versus mobilization). It explicitly says directed specifications are a flag, not a reason to stop searching, and that complex engineering scopes mixing services/software/materials should not be discarded merely because simple engineering works use SINAPI/EMOP.

The current glossary retains the taxonomy in `CONTEXT.md:296-298`. This means the object classification is still canonical vocabulary even though portions of the old prompt implementation were later retired with the automatic pre-triage pipeline.

### CATMAT/CATSER is a discovery signal, not evidence or a hard filter

ADR-013 confirms that exact, label-consistent CATMAT/CATSER codes may add a candidate to the discovery union or increase its priority, while missing, generic, conflicting, or different codes never exclude or penalize it and never prove comparability (`docs/adr/ADR-013-catalog-assisted-discovery-is-positive-only.md:1-5`). The detailed architecture says catalog signals can have substantial weight for simple commodities and standardized services, while multi-item, integrated, bundled, innovative, or complex services treat them as weaker hints; several items are evaluated item by item (`docs/architecture/catalog_assisted_discovery.md:49-58`).

This directly supports the user's newer dashboard idea: CATMAT/CATSER and keywords are useful navigational/visual lenses over a potentially very large PNCP result space. They should not become a separate research mode, a validity rule, or an authoritative filter.

## Matrix: contracting type × price objective

The historical conversation containing every detailed heuristic was not recovered, so the matrix below combines only confirmed repository decisions with conservative implications. Cells marked **open detail** are areas where the user's remembered historical instructions should still be recovered or re-specified before becoming a normative prompt.

| Contracting type | Neutral / central | Lower-oriented | Upper-oriented | Bounded range / threshold | Exploratory | Confidence/source |
| --- | --- | --- | --- | --- | --- | --- |
| Bem / compra simples | Compare item by item. Prefer homologated observations, target 5/min 3. CATMAT may strongly help discovery when reliable. | Prioritize valid lower-price observations/search routes, while retaining higher valid evidence and using an evidence-grounded estimator. | Prioritize upper-side evidence/search routes without suppressing lower valid evidence. | Search around/against the confirmed bound, but compute the grounded estimate independently and expose sensitivity. | Broaden discovery/keywords/catalog signals to understand market spread and availability. | Confirmed general objective rules: ADR-012; item strategy: #66; CATMAT: ADR-013. Exact historical lower/upper query heuristics: **open detail**. |
| Serviço | Compare independent items item by item; pricing structure matters (daily/monthly/single mobilization are not automatically comparable). | Same directional rule; favor search paths likely to reveal defensible lower comparables, preserving contrary evidence. | Same directional rule on the upper side. | Bound can guide discovery and estimator emphasis, never validity. | Explore alternative pricing structures and specification equivalences. | #64/#66 + ADR-012. Exact user heuristics: **open detail**. |
| Serviço DEMO | Treat items as independent and compare item by item, even when one procurement groups many service items. | Direction applies per reusable item/lot observation rather than blindly to candidate total. | Same. | Bound should be evaluated at the appropriate item/lot basis. | Explore which independent items actually have comparables and which need new search terms/spec reasoning. | #66 and `CONTEXT.md:296-298`; objective behavior from ADR-012. |
| Contratação Integrada / agregada | Compare the whole/frentes for overall similarity. Reuse an individual item only if its scope has not merged/expanded materially. | A lower objective may guide which comparable whole contracts/items to inspect, but cannot make structurally different bundled scopes comparable. | Same on upper side. | Bound may guide search, but whole-scope composition and pricing structure must remain explicit. | Strong use case for broader semantic discovery and identifying alternative composition/modeling. | #64/#66. “Agregada” is treated here as the user's remembered adjacent concept; exact historical boundary between integrada/agregada is **open detail**. |
| Serviço de Engenharia complexo | Treat like integrated whole; do not apply the simple SINAPI/EMOP skip merely because engineering is involved. | Directional objective applies only after evidence is made comparable to the mixed/integrated scope. | Same. | Same. | Explore whole + components and mixed custom/SINAPI aspects. | #64/#66. |
| Obra / Serviço de Engenharia simples standardized by SINAPI/EMOP | Current product decision is to skip this app's specialized analysis path. | Same. | Same. | Same. | Same unless the product scope is deliberately expanded. | #64/#66 and `CONTEXT.md:296-298`. |

Across every non-skipped type, ADR-012 imposes one invariant: desired direction or budget fit may influence search and reporting methodology but cannot alter comparability, hide valid contrary observations, or turn the desired threshold into the answer.

## Where each kind of knowledge belongs

The present domain model separates the following concepts clearly:

| Concept | What it represents | Owner/storage direction | Should it create a Learning Proposal? |
| --- | --- | --- | --- |
| Procedural / structured research knowledge | Stable instructions such as object-classification strategy, evidence policy, query/search strategy, CATMAT treatment, pricing-structure rules, and future curation policy | Application prompt/policy/domain documentation; versioned as product behavior, not learned evidence | Usually no. It is instruction/policy. A newly discovered repeated tactic may first be a finding/proposal before the user accepts it as future policy. |
| `PriceObservation` | Immutable factual price at item/lot level with source, description, quantity, unit, price basis, citation, verification and discovery revision | Price Research ledger/database (`backend/app/db/price_evidence_models.py:21-80`) | No, if the proposal merely repeats these fields. |
| `ComparabilityAssessment` | Revision-specific interpretation of whether an observation matches the Research Referential | Price Research ledger/database (`backend/app/db/price_evidence_models.py:84-120`) | No, if it merely repeats the score/status/mismatches. Potentially yes if several assessments support a reusable cross-candidate pattern. |
| `ResearchFinding` | Evidence-linked conclusion about one or multiple candidates, scoped to capability and Referential Revision | Capability-owned Research Ledger (`CONTEXT.md:271-277`) | Only when supported and plausibly reusable. |
| `LearningProposal` | Non-blocking suggestion that a supported finding may deserve reuse | Workspace-owned curation projection (`CONTEXT.md:279-281`; ADR-015) | It is the proposal itself. |
| `ExperientialMemory` | User-confirmed reusable textual knowledge, with provenance and capability scope | Workspace memory (`CONTEXT.md:283-285`; target lifecycle ADR-015) | Created only through explicit promotion. |

ADR-015 defines the lifecycle explicitly: useful facts/findings are captured without interrupting the user; a reusable conclusion becomes a non-blocking Learning Proposal; acceptance creates Experiential Memory while preserving the source finding (`docs/adr/ADR-015-workspace-knowledge-capture-and-memory-promotion.md:9-15`). It also keeps future Learning Curation Policy as a replaceable prompt/policy seam influenced by explicit guidance and accept/edit/reject feedback (`ADR-015:13`).

Current code is intentionally behind that target: `salvar_aprendizado` still sends arbitrary model text directly to the Workspace memory envelope (`backend/app/domain/tools.py:288-310`), and `WorkspaceCoreService.append_experiential_memory` stores only category, insight and timestamp in `experiential_memory_json` (`backend/app/workspace_core/service.py:222-257`). The canonical architecture explicitly calls this transitional (`docs/architecture/maestro_workspace_intelligence.md:238-242`).

## Learning Proposal vs Price Observation: redundancy test

Learning Proposals are **redundant** in Price Research when the candidate proposal can be losslessly represented by existing structured evidence or assessment fields. Examples:

- “Candidate X has homologated unit price R$ Y for item Z.” → `PriceObservation`.
- “The unit is vehicle/month and quantity is 12.” → `PriceObservation`.
- “Observation O scored 86% against rev-3 and is directly comparable.” → `ComparabilityAssessment`.
- “This observation is partial and excluded from primary statistics.” → assessment/report eligibility state.

Learning Proposals are **not redundant** when several observations/findings support a higher-order reusable conclusion whose meaning is not a single evidence row. Examples consistent with existing decisions:

- “In this market, contracts priced per vehicle/month are only meaningfully comparable when mileage/franchise terms are aligned.”
- “This CATMAT code is repeatedly inconsistent with the actual item descriptions; use it only as a weak discovery hint in this workspace.” The catalog architecture already says repeated code/description conflict becomes a workspace intelligence finding (`docs/architecture/catalog_assisted_discovery.md:51-58`).
- “The requested specification appears unusually restrictive: comparable procurements repeatedly use requirement Y instead.”
- “After several bounded searches, keyword family B consistently recovers directly comparable homologated observations while keyword family A does not.”
- “Integrated scopes that merge fronts X and Y produce totals that should not be reused as item-X evidence without decomposition.”

This boundary gives Price Research a deliberately sparse Learning Proposal surface. Most of the mode's information remains structured in its evidence ledger. Benchmarking can legitimately produce more proposals because qualitative recurring patterns (qualification requirements, guarantees/SLAs, parceling, contracting models, document structures, risk allocations) will not all reduce to a single price-evidence schema.

## Save silently vs ask the user

The recovered human conversation and current architecture agree closely here.

Automatically persist without interrupting:

- grounded Price Observations and their audit data;
- candidate and cross-candidate Research Findings worth retaining;
- a pending Learning Proposal when a supported finding appears reusable.

Do not treat speculative prose, repeated logs, raw tool payloads or hidden reasoning as domain intelligence (`docs/architecture/maestro_workspace_intelligence.md:180-181`).

Use a blocking Research Decision Request when the user's answer changes the live research path: expand the pool, change search terms, stop below a usable sample, change procurement/research approach, or confirm a material Referential revision. This separation is documented in `docs/architecture/domain_and_hitl_protocol.md:107-132`, ADR-007, and ADR-015.

The exact timing/ranking heuristic for Learning Proposals remains deliberately open. Issue #126 explicitly treats the final model rubric for “what counts as useful” as a non-goal: https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/126.

## Draft Learning Curation Policy — pesquisa_precos

This is a draft policy seam, not a new domain rule.

1. Persist every grounded price fact in the Price Research evidence model first. Never create a Learning Proposal solely to duplicate a `PriceObservation`, a comparability score/status, a source count, or a report statistic.
2. Create a Research Finding when evidence supports an interpretation that matters to the current research: recurring specification mismatch, recurring pricing-structure incompatibility, repeated catalog miscoding, item availability pattern, repeated failure/success of a search path, or cross-candidate pattern.
3. Propose a finding for learning only when reuse beyond the immediate evidence row is plausible. Favor conclusions that can change future search strategy, comparability reasoning, specification investigation, or the questions Maestro asks.
4. Prefer proposals supported by more than one independent observation/candidate when the conclusion is cross-market. A single candidate may still justify a proposal when the lesson is procedural and strongly evidenced, but the proposal should preserve that limited provenance.
5. Keep proposals capability-scoped to `pesquisa_precos` unless the content is genuinely mode-independent.
6. Do not promote automatically. Accept/edit/reject/defer feedback may later tune the ranking/prompt policy.
7. Use blocking HITL only when continuing research requires a decision. Proposal curation remains non-blocking.

Still dependent on the user: the prompt/rubric for what the user personally considers “useful”; how much support is enough before a proposal is shown; whether repeated acceptance/rejection can adapt the policy automatically; and the detailed historical search heuristics for lower/higher/range objectives that were not recovered here.

## Draft Learning Curation Policy — benchmarking

This is also a draft seam pending the future Benchmarking evidence model.

1. Persist source-grounded candidate findings in Benchmarking's own Research Ledger before proposing reuse.
2. Create Learning Proposals more readily than in Price Research for supported cross-candidate qualitative patterns: dominant guarantees/SLAs, qualification practices, parceling/adjudication models, pricing structures, risk allocation, contract/document structures, common market alternatives, and repeated indicators of restrictive specifications.
3. A dashboard aggregation or statistic is not automatically a learning. Propose it when the interpretation is likely to guide a later research or procurement decision.
4. Preserve provenance, capability scope and Referential Revision, and distinguish “observed in this sample/workspace” from a broader market rule.
5. Keep proposed learning non-blocking and visible in the Workspace learning projection; use Research Decision Request only when the current benchmark investigation cannot responsibly proceed without user direction.
6. Do not reuse Price Observations as Benchmarking findings merely because they exist in the same Workspace. Cross-mode reuse should occur only through confirmed shared Experiential Memory or explicit source projections consistent with each capability's semantics.

Still dependent on the user: the future Benchmarking evidence schema; what qualitative findings deserve persistence versus transient synthesis; the user's preferred usefulness rubric; and thresholds/cadence for surfacing proposals.

## Contradictions and historical drift

1. **Old memory path vs ADR-015 target.** Historical #64 allowed `salvar_aprendizado` to write memory directly, possibly into `maestro_instructions` or a new column. ADR-015 now requires the intermediate Learning Proposal and explicit promotion. Current code still reflects the old direct-write shape, which is documented as transitional.
2. **Old fixed ~15-candidate HITL vs adaptive HITL.** #64/#66 and the older ADR-007 design used approximately 15 evaluated candidates as the natural checkpoint. The current ADR-007 makes that a heuristic and elevates actual research state (exhaustion, conflicting evidence, material uncertainty) over a fixed count.
3. **Old pre-triage prompts vs current policy seam.** Some object-classification knowledge originated in the historical prompt-driven pre-triage work. The automatic light-LLM pre-triage pipeline has since been retired, but the object taxonomy and research-strategy knowledge survived as domain vocabulary. A future Learning Curation Policy must not treat the four-type legacy pre-triage prompts as its authority (`CONTEXT.md:291-298`; issue #126).
4. **Historical “skip bureaucratic noise” vs homologation-first evidence.** Older prompt text treated some document types broadly as low-value/noise. Current ADR-012/#99 explicitly recognize homologation records/documents as potential primary evidence and forbid categorical skipping based solely on type.
5. **Detailed remembered price-search heuristics remain unrecovered.** The current objective model records neutral/upper/lower/bounded/exploratory intent, but the precise conversational heuristics the user remembers for “seek less/more/between limits” were not found in accessible historical tasks. They should remain an explicit knowledge-recovery gap rather than be recreated by inference.

## Product implications for the proposed Price Research dashboard

The user's idea of a visual price dashboard is compatible with the current architecture and does not need Learning Proposals to function. A useful dashboard can project large numbers of PNCP candidates/observations through reversible views based on keywords, CATMAT/CATSER signals, item/lot identity, price basis, comparability, price distribution and Research Referential context. Clicking a plotted/listed price should navigate to the candidate/source evidence behind that observation. ADR-013 already supports CATMAT/CATSER as a reversible discovery lens, and the Price Observation model already preserves the source identity/citation needed for drill-down.

The previous operational choice of limiting a visible/ingested pool to roughly 200 candidates should be treated separately from the PNCP's possible result volume and separately from the number of observations sent to the model. The canonical directory/focus architecture already assumes that the model should not eagerly read every candidate in full. A future dashboard can therefore expose far more raw/discovered results visually while keeping Maestro context bounded through directory summaries, focus selection, evidence retrieval, and sampling. No historical source recovered in this run establishes “200” as a domain invariant.

## Gaps to carry forward

- Recover, if possible, the original conversation(s) containing the user's detailed query/search heuristics for lower, upper and bounded price objectives.
- Recover the exact intended distinction between “Contratação Integrada” and the user's remembered “agregada” cases, if they were defined separately.
- Decide later whether the object-strategy matrix belongs entirely to static procedural policy, partly to user-configurable policy, or can itself evolve from accepted learning. The current evidence supports static defaults plus a future learning seam, but not automatic mutation of procedure.
- Define the Benchmarking evidence model before making its Learning Curation Policy normative.
- Issue #126 remains the implementation tracker for durable Learning Proposal + Experiential Memory lifecycle.

## Source index

- Codex task: **“O agents.md tem instrução sobre comandos?”**, threadId `01a085a5-6d4f-71a1-b9a8-4d90ab7453f8`.
- ChatGPT conversation: **“Explicar coortes e amostras congeladas”**, id `6aa22e04-3934-83e9-86b6-445100b07ab3`.
- Shared conversation attempted: https://chatgpt.com/s/cx_6aa22870ae148191bdf9902225ed66f4.
- ADR-012: `docs/adr/ADR-012-auditable-price-evidence-and-directional-objectives.md:1-5`.
- ADR-013: `docs/adr/ADR-013-catalog-assisted-discovery-is-positive-only.md:1-5`.
- ADR-015: `docs/adr/ADR-015-workspace-knowledge-capture-and-memory-promotion.md:1-29`.
- Canonical architecture: `docs/architecture/maestro_workspace_intelligence.md:13-33`, `180-210`, `238-242`.
- HITL/evidence protocol: `docs/architecture/domain_and_hitl_protocol.md:68-89`, `107-132`.
- Catalog-assisted discovery: `docs/architecture/catalog_assisted_discovery.md:1-70`.
- Domain glossary: `CONTEXT.md:271-298`, `302-344`.
- Price Research prompt: `backend/app/skills/pesquisa_precos_skill.md:12-18`, `31-42`, `106-122`.
- Price evidence models: `backend/app/db/price_evidence_models.py:21-120`.
- Transitional memory implementation: `backend/app/workspace_core/service.py:222-257`; `backend/app/domain/tools.py:288-310`.
- Issue #64: https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/64.
- Issue #66: https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/66.
- Issue #99: https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/99.
- Issue #126: https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/126.
