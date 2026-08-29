# Catalog-Assisted Discovery (CATMAT/CATSER)

`date`: `2026-08-28`
`status`: `ACTIVE CANONICAL REFERENCE`

CATMAT/CATSER can improve discovery for simple, consistently cataloged objects, but missing, generic, or incorrect catalog codes are common—especially in integrated and complex scopes. Catalog data is therefore a positive discovery signal, never an automatic exclusion or comparability rule.

## 1. Not a separate workspace mode

Catalog-assisted discovery is a search lane available inside Pesquisa de Preços and Benchmarking. Conversational planning may enable it when reference items contain plausible catalog codes or the user supplies one. The UI may expose a temporary catalog lens, but the workspace remains in its existing operational mode.

The lane operates as a union with text/semantic discovery:

```text
semantic/text candidates UNION catalog-signal candidates -> shared directory and triage
```

An exact code match may prioritize a candidate for inspection. A related, conflicting, missing, or generic code never discards it and never proves that its scope is comparable.

## 2. Current data availability

PNCP item payloads already expose raw catalog-related fields such as `catalogo`, `categoriaItemCatalogo`, and `catalogoCodigoItem`, plus the material/service classification. The current application stores item lists as untyped JSON and uses descriptions, quantities, units, and prices; it does not model, index, search, filter, rank, or test CATMAT/CATSER signals.

Codes are generally available only after per-candidate item metadata enrichment. Consequently, the first implementation can inspect, filter, highlight, and reorder the already discovered candidate pool. It cannot claim broad code-first PNCP recall without an external code-search endpoint or a local index accumulated across ingested procurement items.

## 3. Catalog signal

For each reference/candidate item, preserve:

- catalog system (`CATMAT`, `CATSER`, unknown/raw);
- catalog code and source label/raw fields;
- where the code came from: API field, planning document, candidate file, user, or inferred mapping;
- signal state: `exact`, `related`, `conflicting`, `generic`, or `missing`;
- reference item and candidate item identities;
- evidence location and freshness.

The signal affects focus priority only:

| Signal | Default effect |
| --- | --- |
| Exact, label consistent | Strong positive priority for semantic comparison |
| Exact, label conflicts | Inspect promptly; flag likely miscoding |
| Related family/category | Weak positive priority |
| Generic | Informational only |
| Missing or different | No penalty and no exclusion |

Final semantic triage, Comparability Assessment, and Price Observation eligibility remain evidence-driven.

## 4. Object-sensitive use

Maestro estimates catalog reliability from the Research Referential and observed market data:

- simple commodities or well-standardized services may give exact codes substantial discovery weight;
- multi-item, integrated, bundled, innovative, or complex services treat codes as weak hints;
- a reference with several items evaluates signals item by item rather than seeking one code for the entire contratação;
- a code that repeatedly conflicts with item descriptions becomes a workspace intelligence finding, not a discard rule.

The user may temporarily view only exact-code candidates, but this is a reversible UI filter. It never deletes candidates, narrows the authoritative research cohort, or hides the existence/count of nonmatching and uncoded results from Maestro.

## 5. Search in files and future index

Focused document/file search may look for literal catalog codes and labels and cite where they occur. A literal occurrence is provenance for the catalog signal, not proof of item comparability.

A future accumulated catalog index may map catalog codes to ingested procurement/item identities and enable a genuine secondary discovery lane beyond the current text result pool. Its interface should return catalog signals and provenance into the same Workspace Directory rather than create a second orchestrator or candidate model.

## 6. Safety and evaluation

Measure catalog coverage, null/generic rate, label conflict rate, additional relevant candidates found, and relevant candidates that a hypothetical strict filter would have lost. The strict-filter counterfactual is an evaluation metric only; production discovery defaults to the union/no-negative rule.

This strategy was confirmed on 2026-08-28. See ADR-013. Implementation remains pending.
