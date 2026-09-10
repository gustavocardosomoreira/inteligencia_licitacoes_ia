# CATMAT/CATSER + Price Exploration Dashboard

Date: 2026-09-10  
Status: research note; recommendations only  
Scope: price exploration in `Pesquisa de Preços`; no implementation or normative change

## Executive conclusion

The proposed price dashboard fits the current product best as a **live discovery/exploration projection over workspace-owned data**, not as the Research Ledger itself and not as the final price-research report. It should let a user see a broad, progressively loaded market picture while preserving a hard distinction between (a) prices merely exposed by PNCP discovery/item data and (b) grounded `PriceObservation`s whose comparability has been assessed against the current Research Referential. The final report remains the frozen, auditable projection built from the latter. [ADR-012, decision](../adr/ADR-012-auditable-price-evidence-and-directional-objectives.md#decision); [canonical architecture, Price Research Evidence Protocol](../architecture/maestro_workspace_intelligence.md#price-research-evidence-protocol); `backend/app/services/price_evidence_service.py:1177-1315`.

CATMAT/CATSER belongs in this surface as a **positive signal and reversible visual lens**. Exact, label-consistent catalog matches may add or prioritize discoveries and may be highlighted or temporarily isolated in the UI; absent, generic, conflicting, or different codes must never remove or penalize a candidate, and an equal code never proves price comparability. That rule is already accepted architecture and is especially important for integrated or complex objects. [ADR-013, decision](../adr/ADR-013-catalog-assisted-discovery-is-positive-only.md#decision); [Catalog-Assisted Discovery](../architecture/catalog_assisted_discovery.md#decision).

The current `200` is an application-level operational bound, not an architectural statement about the PNCP result universe. Workspace creation defaults `max_pncp_results` to 200; procurement discovery honors that caller-supplied maximum; the frontend also requests at most 200 candidates even though the candidate endpoint itself supports offset pagination and up to 500 records per request. The ingestion service already knows how to fetch successive PNCP search pages in chunks of at most 50 until a caller-defined target is reached. `backend/app/workspace_core/cases.py:68-95`; `backend/app/procurement/discovery.py:153-196`; `backend/app/services/ingestion.py:129-183`; `backend/app/integrations/pncp.py:210-238`; `frontend/src/store/workspaceStore.js:409-449`; `backend/app/api/workspace_endpoints.py:466-479`.

The smallest useful seam is therefore a read model, tentatively called `PriceExplorationProjection`, which consumes discovery/catalog signals plus the Price Research evidence ledger and returns chart-ready aggregates, point provenance, completeness metadata, and the current user reference. It should initially own no independent facts and no parallel price database.

## Sources and confidence

This note uses accepted ADRs and the current canonical architecture as the highest-authority product sources, then current code, then historical/product experiments. That ordering matters because the repository explicitly contains older designs that predate the current evidence and comparability model.

Primary repository sources inspected:

- [ADR-013 — Catalog-assisted discovery is a positive-only search lane](../adr/ADR-013-catalog-assisted-discovery-is-positive-only.md), especially its decision on exact/related/missing/conflicting codes.
- [Catalog-Assisted Discovery](../architecture/catalog_assisted_discovery.md), especially current-state limitations and the proposed `CatalogSignal` provenance.
- [ADR-012 — Auditable price evidence and directional objectives](../adr/ADR-012-auditable-price-evidence-and-directional-objectives.md), which separates factual observations from revisioned comparability and report/statistical eligibility.
- [Canonical Maestro / Workspace Intelligence architecture](../architecture/maestro_workspace_intelligence.md), including Workspace Directory, Research Ledger, mode ownership, catalog lane, and Price Research Evidence Protocol.
- [CONTEXT.md](../../CONTEXT.md), definitions of `catalogAssistedDiscovery`, `catalogSignal`, `priceObservation`, `comparabilityAssessment`, collection target and minimum usable sample.
- Current code in `workspace_core`, `procurement/discovery.py`, `services/ingestion.py`, PNCP integration, `price_evidence_service.py`, the price-evidence migration, candidate endpoints, frontend workspace store and `PreviewPanel.jsx`.

Conversation evidence was checked through the current Codex task (`01a085a5-6d4f-71a1-b9a8-4d90ab7453f8`). The accessible history confirms the broader product direction that the agent operates over persistent workspace state and that recent architecture decisions should supersede older pre-triage designs. It did not expose a separate older Codex task devoted specifically to this dashboard in the 50 most recent task summaries, so this report does not claim that a prior dashboard spec exists.

The requested AI Studio prototype was directly accessible on 2026-09-10 at <https://aistudio.google.com/apps/0379a805-07f7-4af9-b87d-9f93f4613561>. Observations below are limited to UI and app history that were actually rendered; claims made by Gemini inside that prototype are not treated as authoritative PNCP or repository facts.

## What is already decided

### Catalog data is a discovery signal, not a gate

The current domain decision is unusually well aligned with the proposed visualization. CATMAT/CATSER may operate item by item inside both `Pesquisa de Preços` and future `Benchmarking`, without becoming a third workspace mode. Exact code plus consistent label is a strong positive signal; related codes are weaker positive evidence. Missing, generic, conflicting or different codes carry no negative semantics. A reversible exact-code lens is explicitly allowed, while Maestro retains awareness of the full directory. [ADR-013, decision](../adr/ADR-013-catalog-assisted-discovery-is-positive-only.md#decision); `CONTEXT.md:217-222`; `docs/architecture/maestro_workspace_intelligence.md:125`.

This means a chart can safely encode catalog information as color, shape, facet, highlight, ordering or an optional lens. For a complex object, the visualization must preserve an obvious “uncoded / different / uncertain catalog” population instead of silently dropping it. Using CATMAT/CATSER as a SQL-style exclusion filter would violate the accepted architecture. [Catalog-Assisted Discovery, reliability and UI](../architecture/catalog_assisted_discovery.md#reliability-and-ui); `docs/architecture/catalog_assisted_discovery.md:51-58`.

### Price fact and comparability are separate concepts

A `PriceObservation` is a referential-neutral grounded fact: source identity, candidate, item/lot description, unit, quantity, price, price basis, evidence quote/locator and verification state are persisted independently of whether the observation is later judged comparable. Comparability is a separate assessment tied to a Research Referential revision and controls status, report visibility and statistical eligibility. [ADR-012, decision](../adr/ADR-012-auditable-price-evidence-and-directional-objectives.md#decision); `CONTEXT.md:302-338`; `backend/alembic/versions/b7d4e6f8a9c1_add_price_evidence_ledger.py:30-70,142-170`.

The code enforces this distinction in the report projection. Only observations with suitable current assessments enter the report-visible sets; partial comparables remain visible outside primary statistics by default, and estimated-price fallback is gated by exhaustion of the preferred homologated search. `backend/app/services/price_evidence_service.py:1177-1258`. The returned methodology explicitly describes primary statistics as verified, revisioned, direct, distinct-source evidence and sets `legacy_candidate_values_excluded` to true. `backend/app/services/price_evidence_service.py:1285-1315`.

Therefore the dashboard may show a broader price cloud than the final statistical sample, but the two strata must be visually and semantically distinguishable. A PNCP price discovered in an item record is useful exploration data; it does not become an audited comparable merely because it can be plotted.

### The final sample is deliberately small compared with discovery

Price Research targets five directly comparable observations from distinct sources and can proceed at three with an explicit limitation. Scores 50–79 may remain visible as partial evidence while staying outside primary statistics by default. [ADR-012, decision](../adr/ADR-012-auditable-price-evidence-and-directional-objectives.md#decision); `CONTEXT.md:330-334`.

That sample policy should not constrain the exploration dashboard to five points. It constrains the **audited primary statistic**, not the discovery population. Conversely, thousands of discoverable PNCP records should never be presented as thousands of comparable observations unless they actually pass the current evidence and comparability protocol.

## What exists in current code

### The 200-candidate bound is operational and duplicated in two layers

On workspace creation, `WorkspaceLifecycleCases` derives search terms from the object plus up to three technical synonyms and defaults `max_pncp_results` to `200`. It passes that number into `ProcurementDiscovery.discover`. `backend/app/workspace_core/cases.py:68-95`.

`ProcurementDiscovery.discover` deduplicates by PNCP identity, limits each term to at most 100 acquired results, stops when the caller's `max_results` is reached and slices the final union to that maximum. `backend/app/procurement/discovery.py:153-196`. This is an application discovery budget.

Separately, the frontend currently loads candidates through `...?limit=200` in both normal and silent reload paths. `frontend/src/store/workspaceStore.js:409-449`. The backend candidate list endpoint is already offset-paginated, defaults to 50 and accepts up to 500 per call. `backend/app/api/workspace_endpoints.py:466-479`. This makes the frontend's 200 another presentation/loading choice rather than a database or endpoint invariant.

The ingestion layer supports multi-page PNCP retrieval whenever `max_resultados` is provided: it repeatedly fetches pages, caps an individual fetch at 50, advances the page and stops at the requested target or when no new valid items arrive. `backend/app/services/ingestion.py:129-183`. The PNCP adapter itself clamps search page size to 50. `backend/app/integrations/pncp.py:210-238`.

No evidence inspected supports treating 200 as a PNCP hard maximum. This report intentionally does **not** assert that PNCP has an “unlimited” result set; the architectural conclusion only requires the narrower fact demonstrated by current code: PNCP search is paginated and the application's 200 is caller imposed.

### Catalog fields are available after item enrichment but are not a first-class index yet

The canonical catalog architecture records that PNCP item payloads expose catalog-related raw fields such as `catalogo`, `categoriaItemCatalogo` and `catalogoCodigoItem` alongside material/service classification. Current application storage keeps item lists as untyped JSON and uses descriptions, quantities, units and prices, but does not yet model, index, search, rank or test CATMAT/CATSER as first-class signals. `docs/architecture/catalog_assisted_discovery.md:22`.

That same document notes a practical constraint: catalog codes are generally known only after per-candidate item enrichment. With today's interfaces, the first implementation can highlight, reorder or filter the **already discovered pool**; broad code-first recall would require either a suitable external search endpoint or a locally accumulated index over hydrated items. `docs/architecture/catalog_assisted_discovery.md:24,64`.

This is why the dashboard should not promise “all PNCP records with CATMAT X” based solely on the current workspace pipeline. It can truthfully say “among the records/items currently discovered or indexed for this workspace…” and expose completeness metadata.

### Existing click-through primitives are reusable

The frontend candidate preview already generates an official PNCP edital URL and exposes “Ver Edital no PNCP”. `frontend/src/components/PreviewPanel.jsx:1-3,112-116`; `frontend/src/services/pncpUrl.js`. Price observations already carry `evidence_page`, `evidence_locator` and `evidence_pdf_path`, and those fields are emitted in the service payload. `backend/app/services/price_evidence_service.py:302-307,360-386,1097-1108`.

The proposed point click therefore does not require inventing a new ownership model. A point backed only by discovery can open the candidate/item or official PNCP record; a grounded observation can open the richer candidate/evidence view and, when available, the exact evidence locator/page.

## What was observed in the AI Studio prototype

The prototype has two main product surfaces visible in the rendered preview: “Busca & Raspagem de Editais/TR” and “Banco de Preços Públicos”. The search surface accepts a technical specification, offers a deep TR/items checkbox, PNCP scope/UF controls, an exact-match toggle, advanced filters, and card/table result views. Direct observation: AI Studio app, 2026-09-10, <https://aistudio.google.com/apps/0379a805-07f7-4af9-b87d-9f93f4613561>.

The “Banco de Preços Públicos” surface I could inspect is an aggregate reference panel. For the sample notebook query it displayed metric cards for national estimated average, minimum, reference average and maximum, followed by “Distribuição média de preço por estado (UF)” as horizontal bars. Direct observation: same AI Studio app, “Banco de Preços Públicos” preview, 2026-09-10.

In the portion rendered and inspected, I did **not** observe an individual price scatter/cloud with per-point click-through to the underlying contratação or evidence. I also did not observe visual labeling that separates merely discovered source prices from audited comparable evidence under the current repository's ADR-012 model. The prototype therefore supplies a useful visual/product precedent, while the proposed clickable evidence map is a meaningful extension.

The prototype's own conversation history also contains an earlier design discussion around a 200-record input set, PNCP relevance ordering, item details and the tradeoff between pre-filtering and agentic TR inspection. Those statements are useful provenance for the user's design evolution, but they are not used here as factual claims about current PNCP behavior because they were generated by the prototype's Gemini assistant rather than by the current repository or official documentation. Direct observation: same AI Studio app assistant history, 2026-09-10.

## Recommended product role

The dashboard should be a **Price Exploration** module inside the live workspace experience. It is best understood as a projection, like a map over research state:

```text
PNCP discovery + hydrated items + CatalogSignal
                    │
                    ├──── broad exploration population ────┐
                    │                                      │
                    ▼                                      ▼
             Price Research                     PriceExplorationProjection
                    │                                      │
        grounded PriceObservation ─────────────────────────┤
                    │                                      │
        ComparabilityAssessment ───────────────────────────┤
                    │                                      ▼
                    └──────────────> live chart / drill-down
                                      │
                                      └── click → candidate/evidence

Current-revision comparable observations
                    │
                    └──────────────> frozen final report
```

This placement follows existing ownership. Workspace/Procurement own discovery and source data; Price Research owns observations and their assessments; the Research Ledger owns research findings/progress; the final report freezes a selected auditable result. The visualization reads these sources and helps navigate them. [Canonical architecture, workspace intelligence and Price Research](../architecture/maestro_workspace_intelligence.md); [ADR-012](../adr/ADR-012-auditable-price-evidence-and-directional-objectives.md).

It should not persist a second canonical “dashboard price” record. If performance eventually requires cached bins or materialized projections, those can remain derived/read-model state that is reconstructible from canonical facts.

## Small seam between discovery, comparable observations and visualization

A narrow interface is enough:

1. `ProcurementDiscovery` continues to yield stable source/candidate identities in natural discovery order. It does not decide price validity. `backend/app/procurement/discovery.py:153-196`.
2. Item hydration yields source-level price facts plus `CatalogSignal` metadata. At this stage they are **discovery signals**: useful for plotting and deciding where to investigate, but not part of primary statistics merely by existing. [Catalog-Assisted Discovery](../architecture/catalog_assisted_discovery.md).
3. `PriceResearch` continues to create immutable `PriceObservation`s and revisioned `ComparabilityAssessment`s when evidence is grounded and assessed. [ADR-012](../adr/ADR-012-auditable-price-evidence-and-directional-objectives.md); `backend/alembic/versions/b7d4e6f8a9c1_add_price_evidence_ledger.py:30-70,142-170`.
4. A read-only `PriceExplorationProjection` accepts workspace id, active referential revision, optional catalog/keyword lens, chart viewport/bins and pagination cursor. It returns:
   - aggregate bins/counts for the discovered/hydrated population;
   - individual records only where useful for the current viewport or drill-down;
   - grounded observation points with `comparability_status`, `report_visibility`, `eligible_for_statistics`, `price_basis` and verification state;
   - the user's current reference value/range as an overlay rather than as another market observation;
   - a provenance target (`candidate_id`, PNCP identity, item key, optional `observation_id`, evidence locator/page);
   - completeness metadata: total discoveries known, number hydrated/indexed, number with price signals, number grounded as observations, number assessed in current revision, and whether the view is partial/truncated.

This seam keeps the chart cheap to query while preserving audit semantics. It also allows the frontend to show two layers: a broad “market/discovery cloud” and an emphasized “validated comparable sample”.

## Pagination, progressive loading and sampling

The key scaling rule is to stop using one number for three different things.

| Population | Meaning | Recommended treatment |
|---|---|---|
| Discovery universe | Results PNCP can yield for the active queries/search iterations | Page/cursor progressively; do not assume 200 is complete |
| Operational exploration set | Candidates/items persisted or hydrated enough to plot cheaply | Budgeted and expandable; expose coverage/completeness |
| Audited comparable sample | Grounded observations accepted by current-revision comparability policy | Target 5 direct distinct sources; minimum 3 with limitation |

The existing ingestion code already fetches PNCP pages progressively, while the candidate endpoint already supports offset pagination. `backend/app/services/ingestion.py:143-183`; `backend/app/api/workspace_endpoints.py:466-479`. A scalable visualization should build on that rather than loading a 200-element array as its permanent API contract.

For very large result sets, the frontend does not need every point at once and the LLM definitely should not receive them all. The canonical architecture already demonstrates why: in the local 200-candidate simulation, a compact directory with only three items per candidate was about 66k tokens, ten items per candidate about 110k, and raw full ORM JSON over 1.15M tokens. `docs/architecture/maestro_workspace_intelligence.md:60-67`. The visual surface can operate server-side over structured data while Maestro receives compact aggregates, salient outliers and focused candidate details.

Recommended progressive behavior:

- fetch/ingest discovery pages independently of model context;
- hydrate item/catalog/price fields progressively and deduplicate by stable PNCP identity/item key;
- update histogram/scatter aggregates as coverage grows;
- for dense charts, return server-side bins/clusters first and individual records only for a selected bin/range;
- show a visible coverage marker such as “1,240 discovered; 400 hydrated; 37 grounded observations; 5 in primary comparable sample” so the user never mistakes a partial chart for the complete market;
- retain natural PNCP discovery rank and query provenance, so an exploration subset remains explainable;
- preserve the current Price Research stopping rule for the audited sample even when the exploratory population is much larger.

The current 200 default can remain temporarily as an operational hydration/focus budget, but it should eventually be configurable or cursor-extendable and should no longer define “all candidates” in frontend state. `backend/app/workspace_core/cases.py:75`; `frontend/src/store/workspaceStore.js:411,439`.

## CATMAT/CATSER and keywords in the visual model

The most useful visual combination is not `CATMAT OR keyword` as competing filters. Keywords explain **how the candidate entered the discovery union**; catalog signals describe an additional item-level relation. The UI can expose both provenance dimensions simultaneously.

For example, a scatter/histogram may encode price on the x-axis and use point appearance or facets for:

- exact CATMAT/CATSER + label-consistent signal;
- related catalog signal;
- uncoded/generic/conflicting catalog state;
- keyword/query iteration that discovered the candidate;
- grounded `PriceObservation` versus discovery-only source price;
- current comparability status for grounded observations.

An “exact catalog code” lens may temporarily isolate exact matches because ADR-013 explicitly allows a reversible UI lens. The chart should retain a visible count of excluded-from-view uncoded/nonmatching records and offer one action to restore the full view. [ADR-013, decision](../adr/ADR-013-catalog-assisted-discovery-is-positive-only.md#decision); `docs/architecture/catalog_assisted_discovery.md:51-58`.

This is particularly valuable for complex procurements: a code can help the user notice a coherent cluster without asserting that records outside the cluster are irrelevant or that records inside it are comparable.

## What the user reference should mean

The user's reference price or expected range should be rendered as a line/band overlay with explicit provenance (“user reference”, “current planning estimate”, etc.). It should never be inserted into the distribution as if it were a PNCP observation. This follows ADR-012's broader rule that research objectives and planning direction may change search priority or estimator choice without changing evidence validity or suppressing contrary evidence. [ADR-012, decision](../adr/ADR-012-auditable-price-evidence-and-directional-objectives.md#decision); `docs/architecture/maestro_workspace_intelligence.md:204`.

A useful interaction is to click an outlier relative to that line and immediately open why it is high/low: candidate metadata, item description, quantity/unit, price basis, CATMAT/CATSER signal, comparability assessment and evidence citation. This turns the chart into an investigation surface rather than a decorative statistic.

## Relationship to Learning Proposals / useful knowledge

This dashboard does not make `PriceObservation` and Learning Proposal redundant. A `PriceObservation` answers “what price fact was observed, where, for which item/lot, with what evidence?”. A Learning Proposal answers “what reusable lesson might the agent carry forward?”. The former is structured evidence; the latter is proposed knowledge.

Price Research will often generate fewer Learning Proposals than a flexible Benchmarking mode because many useful price-research facts already have structured homes: `PriceObservation`, `ComparabilityAssessment`, Research Referential, query/discovery provenance and Research Ledger findings. A statement such as “R$ 4,980 was homologated for item X in source Y” belongs in `PriceObservation`; “for this object, 36-month onsite warranty consistently separates a materially more expensive market segment” is a cross-candidate finding and may become a Learning Proposal only if it is useful beyond the immediate research. This boundary is consistent with the current knowledge lifecycle, which treats research findings as capability-owned state and Learning Proposals as a later promotion path. `docs/architecture/maestro_workspace_intelligence.md:25,43`; [ADR-015](../adr/ADR-015-workspace-knowledge-capture-and-memory-promotion.md).

The visualization can help the agent discover such patterns, but it should not auto-promote correlations from the chart into experiential memory.

## Recommendations

1. Treat the dashboard as a live `Price Exploration` projection in the workspace, backed by Procurement discovery/item data plus Price Research evidence state.
2. Show broad discovery prices and audited comparable observations as visibly different layers. Only the current revision's eligible direct observations feed the canonical primary statistics.
3. Keep CATMAT/CATSER positive-only. Use it for highlighting, grouping, focus priority and a reversible exact-code lens; preserve uncoded/different-code records for complex objects.
4. Replace the semantic meaning of “200 candidates” with explicit operational coverage. Keep a temporary budget if useful, but page/extend discovery and chart data independently.
5. Use server-side aggregation/clustering for large populations, with point/bin drill-down. Avoid sending the full discovery population to the LLM context.
6. Make every plotted record explainable: discovery query/rank, candidate identity, item identity, catalog provenance and, for grounded observations, assessment/evidence provenance.
7. Render the user's reference as an overlay, never as a market observation.
8. Reuse the existing candidate/PNCP click-through and Price Observation evidence locators for point navigation.
9. Do not create a second canonical price store for the dashboard. Add derived cache/materialized read state later only if measurement shows it is required.

## Questions that are genuinely still open

The following choices are not settled by the current ADRs/code and matter before implementation:

1. **Discovery retention:** when a query yields far more than 200 results, should the workspace persist compact identities/summary facts for every page reached, or keep only a bounded operational set plus a resumable PNCP search cursor? This determines storage and the meaning of “coverage”.
2. **Hydration policy:** how far should item/catalog/price enrichment run automatically before the agent decides that further pages have low expected value? The current architecture defines the safety semantics but not the cost/stop heuristic.
3. **Chart population default:** should the first view show all discovery-level price signals with validated observations emphasized, or start with validated observations and let the user expand to discovery-only signals? The former gives market breadth; the latter is harder to misread.
4. **Price normalization for visual exploration:** when raw PNCP items use different units, package sizes or lot structures, should non-normalized values be plotted in separate facets only, or can the exploration layer display proposed normalizations before HITL approval? ADR-012 already requires derived normalized observations to be separately auditable, but the UI treatment is not specified.
5. **User reference source:** which planning/reference values may be overlaid (manual value, current ETP/TR estimate, prior frozen report, interval), and which source is the default when several exist?
6. **Catalog index horizon:** should a future local CATMAT/CATSER index be workspace-local, reusable across workspaces, or delegated to an external catalog/search service? Current catalog architecture deliberately leaves the broad code-first recall mechanism open.
7. **Learning curation:** which chart-derived cross-candidate patterns are merely Research Ledger findings and which are useful enough to become Learning Proposals? The lifecycle seam is now defined by ADR-015, but the mode-specific curation prompt/heuristic remains intentionally open.

None of these open questions requires changing the accepted invariants: evidence remains auditable, comparability remains revisioned, catalog signals remain positive-only, and visualization remains a projection over canonical state.
