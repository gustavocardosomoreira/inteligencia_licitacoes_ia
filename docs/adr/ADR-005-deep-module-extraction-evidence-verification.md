# ADR-005: Document Source, Agent Interpretation & Evidence Verification Boundary

`status`: `ACCEPTED`

`updated`: `2026-12-06`

The 2026-12-06 design uses qualitative comparability. Runtime migration is pending.
Numeric implementation fields remain descriptions of the existing implementation.

## Context

Pesquisa de Preços precisa transformar documentos de contratações em fatos de preço
auditáveis sem tornar uma ferramenta aparentemente determinística em um segundo loop de
inferência. O desenho anterior fazia `extrair_tabela_de_precos` chamar outra LLM dentro da
ferramenta; falhas dessa inferência interna, timeouts e parsing ficavam acoplados à própria
operação que também admitia evidência. O Maestro ou seu filho AGY já são responsáveis pela
interpretação do trabalho de pesquisa.

Ao mesmo tempo, enviar documentos inteiros indiscriminadamente ao contexto do Maestro não
é aceitável. A leitura precisa continuar limitada, retomável e vinculada a uma versão real
da fonte. OCR e extrações também podem conter ruído, e o projeto ainda não possui evidência
de eval suficiente para escolher um verificador semântico estrito. A issue #167 continua
responsável por essa decisão.

## Decision

### 1. `ler_documento` is the deep source-access module

`ler_documento` resolves the canonical file, downloads/extracts it when necessary and
publishes a durable document version. It returns `source_ref`, `passage_ids`, bounded text,
coverage and continuation cursors. Page, literal-search and cursor operations retrieve the
same source; none calls another LLM to answer the question.

The server issues `source_ref` for the version actually read. The agent cannot choose local
paths or manufacture source identity, page or version. A newer source version never silently
replaces the version supporting an existing observation.

### 2. Interpretation belongs to the AGY runtime

The Maestro interprets bounded reads directly or delegates long, multi-document or
context-risking work to an AGY child trajectory. There is no mandatory child per file and no
tool that creates its own agent loop.

`extrair_tabela_de_precos` is retired from the canonical Price Research tool catalog.
Historical extraction caches may remain readable for compatibility, but they are not the
Research Ledger and are not an admission path for new price evidence.

### 3. Admission is explicit and contains no hidden inference

After interpreting the source, Maestro or child calls `registrar_observacao_preco` for one
observation at a time. The proposal uses a real `source_ref` and `passage_ids` and states the
canonical `PriceObservation` fields, including `price_basis`. Unknown fields remain unknown;
the backend does not invent `UN`, quantity 1, zero price or another normalization.

The server resolves references, materializes the citation, validates scope and types, and
calculates idempotent identity. An incomplete row may return `needs_more_evidence` without
discarding unrelated valid observations.

### 4. Comparability is persisted per confirmed research target

`registrar_comparabilidade_preco` is the canonical path relating an observation to the
Research Referential. The target assessment uses the active qualitative scale,
semantic rationale, relevant dimensions and explicit `price_basis_relation`.
The default scale is Muito alta / Alta / Média / Baixa / Incerta. A justified
object-specific scale may replace it and must remain identifiable and consistent.
Statistical inclusion needs an explicit policy for that scale. No numeric mapping
is implied by a qualitative label.
`comparar_candidato` is retired from the canonical Price Research catalog; historical
candidate analyses are not implicitly converted into evidence.

`consultar_pesquisa_precos` provides the compact canonical state — confirmed targets,
observations, assessments, transformations, collection progress and gaps — so work can
resume without replaying OCR or treating conversation history as a ledger.

#### Historical numeric alternative

The earlier contract required `reference_target_key`, `score_percent` from 0 to
100, rationale, dimension scores and `price_basis_relation`. Preserve this method
and existing numeric assessments as a future alternative and historical data.
The qualitative agent catalog must expose the active method consistently. Numeric
helpers may remain inactive when their isolation preserves that clarity.

### 5. Evidence verification remains behind one replaceable interface

Admission and price-basis transformations depend on one verification interface. The current
runtime adapter remains deliberately permissive while #167 measures whether exact location,
fuzzy/search heuristics or an optional bounded model recovery step improves the false
acceptance/false blocking trade-off. During this period, `verified=true` means acceptance by
the current verifier, not independent proof of semantic correctness.

Exact passage location may supply page/offset provenance for UI and audit. The semantic
association between price, unit, column and commercial condition remains an agent judgment
subject to evals: a valid passage reference proves where the support is, not that every
interpretation of it is correct.

### 6. Reporting consumes only canonical state

`gerar_relatorio_art23`, UI and exports consume the same population by
`reference_target_key` and Referential Revision. Confirmed target quantity prevails over
free model text or a conflicting parameter. Homologated-search exhaustion comes from
persisted search receipts. Auxiliary report synthesis may improve prose, but malformed or
unavailable LLM output cannot alter sample sufficiency, quantity, calculations or prevent
delivery of the deterministic table.

## Consequences

- A failed document interpretation belongs to the agent doing the interpretation instead of
  opening a second retry/circuit-breaker policy inside an evidence-admission tool.
- Context remains bounded because `ler_documento` is resumable/paginated and canonical state
  is reusable through compact IDs.
- Main Maestro and child trajectories use the same interfaces; there is no competing ledger
  in `extracoes_json` and the model cannot invent an observation identity.
- `source_ref` and `passage_ids` preserve provenance across compaction or a new conversation
  as long as the document version persists.
- #167 remains necessary; this ADR separates responsibilities but does not declare the
  permissive verifier sufficient.
- RAG/NotebookLM may later be evaluated as retrieval adapters. They are not a prerequisite
  for this architecture or a presumed fix for observed extraction failures.
