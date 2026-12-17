# Candidate Dossier: canonical focused candidate read model

`status`: `IMPLEMENTED`

`date`: `2026-09-10`

`implemented`: PR [#140](https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/pull/140), commit `e7a362c`, merged through `53cfec5`

`tracking`: [GitHub #127](https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/127)

`parent`: [GitHub #98](https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/98)

`decisions`: [ADR-011](../adr/ADR-011-directory-focus-packet-context-assembly.md), [ADR-014](../adr/ADR-014-modular-backend-and-incremental-extraction.md), [ADR-015](../adr/ADR-015-workspace-knowledge-capture-and-memory-promotion.md)

## Outcome

The Candidate Dossier is the single canonical focused-read model for one candidate in a Workspace. It composes source facts, the active Research Referential, candidate decisions, capability-owned research state, and trusted Workspace knowledge without taking ownership of those records or creating a separate write store.

The #161 extension completed on 2026-10-09 makes discovery provenance and related
PNCP entities first-class Dossier sections. `discovery` identifies the edital/ata
occurrences, query text and source rank that led to the canonical contratação;
`atas` projects each related ata together with its parties, contracts and resource
states; `contratos` projects the deduplicated contracts reached directly from the
contratação or through an ata. These sections use the same explicit
`fresh`/`stale`/`empty`/`failed`/`deferred`/`not_available` vocabulary as the rest
of the Dossier. Their presence does not change ownership: Procurement still owns
hydration/cache state and Workspace Core owns candidate membership and discovery
occurrences.

The remaining imperative language and implementation sequence below preserve the accepted #127 contract and review evidence; they are not an open task list. Current work resumes from [`wave2-final-handoff.md`](../handoffs/wave2-final-handoff.md).

The Focus Packet, the agent tool `obter_detalhes_candidato`, and the existing focused-candidate HTTP response are bounded projections of the same assembled Dossier. They may retain caller-appropriate response shapes, but they cannot disagree about candidate identity, facts, freshness, file identity, archive state, Referential Revision, research state, or partial failures.

“Canonical” means one assembly policy and one normalized read model per use. It does not mean a persisted aggregate, a second source cache, or a long-lived copy of the candidate.

## Candidate-detail presentation (2026-11-02)

The detail panel partitions the existing file projection by ownership. Documentos
shows contratação files only (including legacy files with no related-entity
source). Ata and contract files remain beside their owning entity, matched by
source type and complete PNCP entity control ID. A document sequence alone is not
an entity identity. The combined API file projection, acquisition, hydration,
agent tools and whole-dossier ZIP download remain unchanged; the ZIP control's
tooltip explicitly includes ata and contract attachments.

Each ata occupies one compact row with `numeroAtaRegistroPreco`/`anoAta` and
`dataVigenciaInicio`–`dataVigenciaFim`. Each contract occupies one compact row
with `numeroContratoEmpenho`, `nomeRazaoSocialFornecedor` and `valorGlobal`.
One file produces an Abrir arquivo link; multiple files produce one Arquivos (N)
control that reveals that entity's files. Missing files never become an invented
portal link. Existing per-resource acquisition evidence distinguishes confirmed
empty results from failed or unavailable file reads. Documentos uses the
contratação resource state when supplied, rather than a related-file failure.

## Domain boundaries

The Dossier is a read-only composition. Existing owners remain authoritative:

| Information | Owner | Dossier responsibility |
| --- | --- | --- |
| Workspace, candidate membership, active capability, Research Referential and user disposition | Workspace Core | Authorize, read a scoped snapshot, and preserve its identity |
| PNCP metadata, items, entities, files, cache state, source identity and document materialization | Procurement | Request supported hydration and project returned facts |
| Edital/ata discovery occurrences and canonical candidate identity | Workspace Core | Project provenance without treating an ata as a second candidate |
| Price Observations, Comparability Assessments, derived evidence and report participation | Price Research | Read without rewriting, converting, or reclassifying |
| Benchmark findings | Future Benchmarking capability | Project only after that capability has a real evidence model |
| Research Findings | The capability that produced them | Include only supported, provenance-bearing findings relevant to the candidate |
| Learning Proposals and memory promotion | Workspace knowledge lifecycle (#126) | Never include pending proposals as trusted context and never promote memory |
| Confirmed Experiential Memory | Workspace knowledge lifecycle | Include only relevant, confirmed entries with scope and provenance |
| Live Research Decision Requests | Agent Runtime / research workflow | Exclude; they belong to current operational HITL state |
| Focus Packet, candidate-detail and archive-page shaping | Candidate Dossier | Apply safety, consistency and bounded-projection rules |

Conversation history, UI activity, prompt instructions and hidden reasoning are not candidate knowledge. Deleting a conversation therefore cannot delete or alter the Dossier's source facts, Referential, evidence, decisions, findings or confirmed memory.

## Module and seam

Create one `candidate_dossier` module at the application seam. Its external interface is intentionally small and intent-specific:

```python
class CandidateDossierCases:
    def focus_packet(
        self,
        db: Session,
        context: ExecutionContext,
        workspace_id: str,
        candidate_id: int,
    ) -> FocusPacket: ...

    def candidate_details(
        self,
        db: Session,
        context: ExecutionContext,
        workspace_id: str,
        candidate_id: int,
    ) -> CandidateDetailProjection: ...

    def archive_manifest_page(
        self,
        db: Session,
        context: ExecutionContext,
        workspace_id: str,
        candidate_id: int,
        query: ArchiveManifestQuery,
    ) -> ArchiveManifestPage: ...
```

Names may follow repository conventions during implementation, but the interface must preserve these three cohesive cases rather than expose an assembler dependency graph or a generic bag of include/exclude flags.

The implementation builds one internal `CandidateDossier` representation and applies pure caller projections. Callers do not supply loaders, stores, PNCP clients, sanitizers, token budgets or revision policy. Those dependencies and policies stay behind the seam and are injected when the module is constructed.

This interface earns its place by hiding:

- Workspace authorization and child-scope checks;
- short-transaction snapshot and revision consistency;
- cache-aware multi-resource PNCP hydration;
- unified contratação, ata and contrato file identity;
- bounded remote archive materialization and manifest indexing;
- research-evidence and knowledge selection;
- stale, empty, failed and deferred source semantics;
- sensitive-field removal and deterministic projection budgets.

Do not add a new port merely to mock local code. Reuse the real existing seams: scoped Workspace cases, Procurement interfaces, Price Research cases, and their existing production/test adapters. Internal pure assemblers may be tested directly only where they carry substantial normalization policy; the public cases remain the principal test surface.

## Canonical Dossier content

The internal Dossier uses explicit typed sections rather than an open-ended mapping. Every optional section carries its own state, freshness/provenance metadata, warnings and truncation metadata. A section's content and health cannot be inferred from truthiness alone.

### Envelope

- Workspace ID and stable candidate ID;
- PNCP control number and normalized source identity;
- active research capability at assembly time;
- active Referential Revision ID at assembly time;
- assembly timestamp;
- overall result state derived from the section states, without hiding partial failures.

### Candidate and source facts

- title/object, description, organization, UF, modality/instrument, dates and status;
- estimated and homologated values when supplied by an authoritative source;
- secrecy flag and safe source links;
- catalog signals when present, retaining their item-level provenance and positive-only meaning;
- complete useful PNCP item or lot facts available from the supported item resource.

Source facts are capability-neutral. Switching between Pesquisa de Preços and Benchmarking must not refetch them solely because of the switch, reinterpret them, create a Referential Revision, or convert existing capability outputs.

### Research Referential

The Dossier carries the identity of the active immutable Referential Revision and the compact confirmed contents needed to interpret the candidate: the research need/object, requirements or comparison criteria, objective, relevant Investigation Concerns, assumptions and open questions. The Referential remains Workspace-owned; the Dossier neither edits nor confirms it.

### Files and archives

- one normalized identity vocabulary across contratação, ata and contrato sources;
- composite public file IDs suitable for deterministic routing to `ler_documento`;
- name, source type, source entity identity, PNCP document identity, detected/document type, URL, sizes, page count, hash and cache state when known;
- archive status, aggregate member counts, directory/type summaries, warnings and truncation state;
- bounded decision-relevant archive-member records.

Archive focus may materialize remote ZIP, RAR and 7z bytes only for metadata indexing under ADR-011 limits. It does not read ordinary PDFs or archive-member contents. Hashes, page counts and content facts are included only when already known or produced by a separately requested focused read.

### Case and research state

- reversible user disposition and independent machine/advisory, analysis-lifecycle and evidence-eligibility states;
- cached structured extractions and durable candidate analyses, with citations and lifecycle metadata where available;
- capability-owned evidence for the candidate, including immutable Price Observations and their revisioned Comparability Assessments;
- report/cohort participation when it helps the caller understand current research state;
- supported candidate and cross-candidate Research Findings relevant to this candidate, preserving capability, Referential Revision, evidence and status.

A Price Observation does not become Benchmark evidence. An assessment from an older Referential Revision remains historical/stale even when its underlying observation is still a valid source fact.

### Trusted reusable knowledge

Only confirmed Experiential Memory relevant to the Workspace, candidate and active/shared capability scope may enter the Dossier. Each entry preserves provenance and confirmation/supersession state.

Until #126 supplies the canonical lifecycle, an entry from the transitional `experiential_memory_json` envelope is not assumed to be confirmed merely because it exists. Unconfirmed direct model writes are excluded from trusted Dossier/Focus Packet memory. Likewise, a legacy analysis fragment without adequate evidence, capability and revision provenance may remain visible as analysis history but not be relabeled as a supported Research Finding.

Pending Learning Proposals use the separate Workspace curation projection. Live Research Decision Requests use the runtime/HITL projection. Neither appears in Dossier memory.

## Assembly lifecycle and consistency

One request follows this order:

1. Authorize the action with the server-created `ExecutionContext` and verify that the candidate belongs to the Workspace.
2. Read a short local snapshot containing candidate/source identity, active capability and active Referential Revision; then end the transaction before any remote wait.
3. Ask Procurement for cache-aware metadata, items, source entities and file metadata. Focus may materialize archive bytes under the configured candidate/archive limits.
4. Reopen a short transaction, revalidate Workspace/candidate scope, and assemble decisions, research state and trusted knowledge against one Referential Revision.
5. If the active revision changed during acquisition, rebuild revision-dependent sections for the new active revision without refetching mode-neutral source facts. If a coherent revision cannot be obtained, return a retryable revision-conflict error rather than a mixed-revision Dossier.
6. Apply the requested bounded projection and return a value. No model call is part of Dossier assembly.

A source acquisition failure does not authorize stale research under a new revision. Conversely, stale-but-usable cached source facts remain visible as stale, with the failed refresh attempt recorded.

## Section and error semantics

Use the shared source vocabulary where possible:

- `fresh`: usable and within the source freshness policy;
- `stale`: usable cached facts whose refresh policy has expired or whose refresh failed;
- `empty`: the authoritative source successfully returned no records;
- `failed`: no usable facts are available because acquisition or local reading failed;
- `deferred`: the operation was intentionally not attempted or stopped by a safety/policy limit;
- `not_available`: the capability or record type does not exist for this candidate.

`truncated` is independent metadata, not a freshness state. Every bounded collection reports total, included and omitted counts when the total is known.

The following are fatal for the requested projection:

- authorization denial;
- Workspace or candidate not found;
- candidate outside the requested Workspace;
- PNCP/source identity mismatch;
- inability to produce one coherent active Referential Revision for revision-dependent content.

Failures in optional metadata, item, related-file, archive, extraction, evidence, finding or memory sections produce a partial Dossier with explicit section errors. They do not silently disappear and do not overwrite a usable stale value with an unverified empty value.

## Projection contracts

### Focus Packet

The [ADR-011 refinement of 2026-12-13](../adr/ADR-011-directory-focus-packet-context-assembly.md) removes automatic detailed Focus Packet hydration solely for the root Maestro prompt. The root snapshot carries only the focus identity and compact candidate card, and canonical details are retrieved on demand. Existing focused consumers, including delegated context when supplied, retain the Dossier projection contract below.

The Focus Packet is model-safe and bounded. It includes the most decision-useful subset of the Dossier and always preserves candidate identity, active capability, Referential Revision, section states, freshness, provenance and omission counts. It excludes credentials, provider payloads, raw tool inputs/results, hidden reasoning, raw document text and unsafe arbitrary persisted keys.

The serialized byte budget is configurable inside the module. Its production default must be documented by the implementation and measured in the existing 200-candidate context smoke test. Tests also run with a deliberately small budget to prove deterministic reduction rather than relying on naturally small fixtures.

### Candidate-detail projection

`obter_detalhes_candidato` and the focused HTTP candidate endpoint consume the same typed candidate-detail projection. Thin transport adapters may retain their historical outer response shapes during migration. Existing fields remain compatible; additive sections may expose the Referential, items, decisions, research state and archive summaries, but file IDs and existing fields cannot change meaning silently.

This projection is also bounded and sanitized. “Detalhes completos” means complete useful structured facts available under the projection contract, not document bytes, raw extracted text, hidden reasoning, every archive member or every internal persistence field.

### Archive manifest page

The archive query returns a deterministic page from the indexed manifest and supports candidate/archive identity plus filters for path/name, detected type, source and status. It returns total, matched, included and omitted counts, page/cursor metadata, summaries, manifest status and truncation state. Querying a manifest does not call `ler_documento`, extract a member, or trigger model inference.

ADR-011 limits remain authoritative:

- at most 200 MiB compressed per archive;
- at most 500 MiB downloaded across one focused candidate;
- indexed manifest capped at 10,000 members or 5 MiB of metadata;
- Focus Packet and candidate-detail projections capped at 100 archive-member records across the candidate, additionally subject to their serialized budgets.

## Caching

Do not create a Dossier table or a second source cache. Initial Dossier assembly relies on the owner modules' durable caches and returns an ephemeral value. Persisted archive indexing, required for the focused page query, belongs inside Procurement's source/document cache implementation rather than becoming Dossier-owned knowledge.

The current candidate-ID-only in-memory Focus Packet cache must not survive the migration: it cannot represent Workspace scope, Referential Revision, capability, source freshness or knowledge changes safely. A later projection cache is allowed only after measurement and must key every fact that affects the projection, including Workspace/candidate identity, active revision, capability and source version/freshness fingerprints.

## Migration plan

Implement #127 as one tracker with reviewable sequential commits:

1. Introduce typed Dossier sections, the scoped cases interface and interface-level tests using existing owner adapters.
2. Move source hydration, unified files, archive materialization/indexing, sanitization and partial-failure mapping behind the module.
3. Compose Referential, decisions, Price Research state, supported findings and confirmed memory without adding write ownership.
4. Route Workspace focus/context, `obter_detalhes_candidato`, and the focused HTTP endpoint through the module while preserving their supported response shapes.
5. Move ZIP-download callers directly to the appropriate scoped Workspace and Procurement interfaces where they need file acquisition rather than a Dossier projection.
6. Remove the parallel detail loader, candidate-only Focus Packet cache, obsolete `CandidateDetailService`/`FileEnrichmentService` compatibility paths when no first-party caller remains, and replace implementation-coupled tests with tests at the new interface.
7. Add the archive-manifest page endpoint/tool seam and complete integration validation.

Do not keep the old and new assemblers indefinitely behind aliases. The migration is complete only when supported first-party focused reads cross the Candidate Dossier seam and the superseded merge logic is deleted.

## Acceptance matrix

- All focus routes (`@`, UI selection and autonomous selection) resolve the same candidate through the Dossier interface.
- Focus Packet, agent tool and HTTP projections agree on candidate facts, file IDs, archive status, freshness, active revision and partial failures.
- Cross-Workspace candidate IDs and denying authorization policies fail before candidate data is returned.
- A revision change during remote acquisition never produces mixed-revision research state.
- A capability switch preserves source facts, decisions and outputs and performs no cross-capability conversion.
- Old Price Research assessments are stale/historical under a successor revision while immutable observations remain intact.
- Conversation deletion leaves Dossier facts, Referential, evidence, findings and memory intact.
- Ordinary candidate focus downloads no PDF bytes and invokes no model; only bounded archive metadata materialization is automatic.
- Archive quotas, traversal/symlink/device/encryption safeguards, deterministic ordering, summaries and 100-member projection caps remain covered.
- Empty, failed, stale, deferred and partial acquisition states are distinguishable and consistent across projections.
- Raw document text, secrets, provider payloads, arbitrary persisted keys and hidden reasoning never cross a projection.
- Pending Learning Proposals, unresolved Research Decision Requests and unconfirmed direct model memory never appear as trusted knowledge.
- The interface can be exercised with existing in-memory/test adapters; tests do not reach through it to assert internal implementation state.
- No network or model wait holds an ORM transaction open.
- No Dossier persistence table, duplicate PNCP transport/cache, generic Research Engine or speculative Benchmarking storage is introduced.

## Out of scope

- Implementing the Learning Proposal/Experiential Memory lifecycle tracked by #126;
- implementing Benchmarking or inventing placeholder Benchmark evidence;
- changing Price Research evidence, sample or report policy;
- reading or summarizing document bodies during ordinary Dossier assembly;
- changing authentication/tenancy product policy;
- resetting databases, Railway configuration, credentials, billing or infrastructure;
- the CATMAT/CATSER dashboard and future “atas-only” source-selection policy.

## Completion evidence

The implementation handoff for #127 must record commits, focused and full test results, any environmental baseline failures, archive/context size measurements, migration/deletion evidence, and one Spec plus one Standards review. The review checks both caller agreement and the absence of a second assembly path.
