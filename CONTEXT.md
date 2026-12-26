# Domain Context — Inteligência de Licitações IA

Glossário de termos de domínio e decisões estáveis do projeto.
Atualizado conforme decisões são resolvidas via `/domain-modeling`.

---

## PNCP Integration Domain

> **`domain:tipoDocumentoId`** — Wire-format code used by the PNCP `/arquivos` API
> to identify the kind of file attached to a procurement (licitação, ata, or contrato).
> Defined in [Manual de Integração PNCP §5.12](file:///e:/gusta/Antigravity%20Projects/inteligencia_licitacoes_ia/.scratch/manual_text.txt).
> Lives in `TipoDocumentoId` enum at `backend/app/integrations/pncp_enums.py`.
>
> **Values** (from §5.12):
> `1` = Aviso de Contratação Direta, `2` = Edital, `3` = Minuta do Contrato,
> `4` = Termo de Referência, `5` = Anteprojeto, `6` = Projeto Básico,
> `7` = ETP, `8` = Projeto Executivo, `9` = Mapa de Riscos, `10` = DOD,
> `11` = Ata de Registro de Preço, `12` = Contrato, `13` = Termo de Rescisão,
> `14` = Termo Aditivo, `15` = Termo de Apostilamento, `16` = Outros
>
> ⚠️ **NOT the same** as `tipo_id` / `tipoInstrumentoConvocatorioCodigo` (the search-index
> encoding where `1 = Edital`). They are distinct code spaces.

```python
# Exemplo:
from app.integrations.pncp_enums import TipoDocumentoId
doc = TipoDocumentoId(11)  # Ata de Registro de Preço
```

---

> **`domain:tipoInstrumentoConvocatorioCodigo`** — Search-index code returned in
> `/api/search/` responses (`tipoInstrumentoConvocatorioCodigo` / `tipoInstrumentoConvocatorioNome`).
> Represents the *legal instrument type* of the procurement, NOT the file kind.
> Lives in `TipoInstrumentoConvocatorio` enum at `backend/app/integrations/pncp_enums.py`.
>
> `1` = Edital is the most common value; additional values may exist in the PNCP system
> but are not yet documented in the integration manual.
>
> ⚠️ **NOT interchangeable** with `tipoDocumentoId`. Edital = `1` here, but Edital = `2`
> in `tipoDocumentoId`. This is a known PNCP design inconsistency.

---

> **`domain:documentPriority`** — Classification of PNCP attached documents by reading
> strategy. This is a conceptual guideline for the LLM agent rather than a hardcoded backend filter.
> 
> - `SHORT_PDF` — Atas de Registro de Preço, Contratos, Termos Aditivos e
>   documentos de homologação relevantes para preço
>   (5–10 pages, prices/specs, fast scan).
> - `FULL_PDF` — Editais, Termos de Referência, Projetos Básicos, ETPs
>   (50–200 pages, full read required).
> - `SKIP` — documentos administrativos sem evidência útil para o referencial ativo.
>   Homologações nunca são descartadas apenas pelo tipo, pois podem ser fonte primária
>   de preço homologado.
> 
> *Note: Legacy agent tags ([RECOMENDADO_LEITURA]) and FiltragemArquivosService were removed in Issue #55 per ADR-001. The agent now orchestrates priority natively using `tipo_documento_nome`.*

---

> **`domain:sourceType`** — Routing discriminator for PNCP file endpoints.
> Controls which REST endpoint `PNCPClient.listar_arquivos()` and `baixar_arquivo()` call.
> Defined as `SourceType = Literal["contratacao", "ata", "contrato"]` at
> `backend/app/integrations/pncp.py`.
>
> **Values**:
> `"contratacao"` — `/orgaos/{cnpj}/compras/{ano}/{sequencial}/arquivos`
> `"ata"` — `/orgaos/{cnpj}/compras/{ano}/{sequencialCompra}/atas/{sequencialAta}/arquivos`
> `"contrato"` — `/orgaos/{cnpj}/contratos/{ano}/{sequencial}/arquivos`
>
> ⚠️ **NOT interchangeable** with `TipoDocumentoId` (wire-format file type codes)
> or `TipoInstrumentoConvocatorio` (search-index instrument codes).
> `sourceType` is a URL routing concern, not a document classification concern.

---

> **`domain:contractsByPurchase`** — Canonical acquisition route for contracts
> associated with a contratação. Contract discovery is paginated directly from
> the official PNCP subresource rather than inferred from text search.
>
> `GET /api/pncp/v1/orgaos/{cnpj}/contratos/contratacao/{anoContratacao}/{sequencialContratacao}?pagina={pagina}&tamanhoPagina={tamanho}`
>
> The returned entities retain both `numeroControlePncpCompra` and
> `numeroControlePncpAta` when PNCP supplies them, so contratação and ata
> relationships remain explicit.

---

> **`domain:canonicalProcurementCandidate`** — A Workspace candidate is identified
> by the contratação control number (`CNPJ-1-sequencialCompra/ano`). Edital and ata
> are discovery provenance, not competing candidate identities. An ata control number
> (`CNPJ-1-sequencialCompra/ano-sequencialAta`) resolves to its parent contratação;
> the full ata identity is preserved in the discovery occurrence and ata entity.
>
> A single contratação may therefore have zero, one or several edital/ata discovery
> occurrences without becoming duplicate candidates. Historical ata-shaped candidate
> rows are canonicalized in place when possible or retained as non-listable aliases
> when merging is necessary to preserve existing analyses and decisions.

---

> **`domain:pncpApiFamilies`** — The PNCP adapter intentionally spans two current API
> families. Search remains under `/api/search`; contratação metadata detail is read
> from `/api/consulta/v1/orgaos/{cnpj}/compras/{ano}/{sequencial}`; files, items,
> atas, ata parties, ata contracts and contratação contracts are read from
> `/api/pncp/v1`. Do not derive one family from another by string substitution.

---

> **`domain:generalizeWithSourceType`** — Interface design pattern: extend existing
> methods with a `source_type` routing parameter instead of creating separate methods
> per document type. Keeps the module interface deep (few methods, polymorphic routing).
>
> Example: `listar_arquivos(ncp, source_type="contratacao")` routes to contratação,
> ata, or contrato endpoints based on `source_type`. Endpoint routing is an
> implementation detail hidden from the caller.

---

> **`domain:modalidadeId`** — PNCP procurement modality code.
> [Manual §5.2](file:///e:/gusta/Antigravity%20Projects/inteligencia_licitacoes_ia/.scratch/manual_text.txt).
> Lives in `ModalidadeId` enum.
>
> `2` = Diálogo Competitivo, `3` = Concurso, `4` = Concorrência Eletrônica,
> `5` = Concorrência Presencial, `6` = Pregão Eletrônico, `7` = Pregão Presencial,
> `8` = Dispensa de Licitação, `9` = Inexigibilidade, `10` = Manifestação de Interesse,
> `11` = Pré-qualificação, `12` = Credenciamento.

---

> **`domain:modoDisputaId`** — PNCP dispute mode code.
> [Manual §5.3](file:///e:/gusta/Antigravity%20Projects/inteligencia_licitacoes_ia/.scratch/manual_text.txt).
> Lives in `ModoDisputaId` enum.
>
> `1` = Aberto, `2` = Fechado, `3` = Aberto-Fechado,
> `4` = Dispensa Com Disputa, `5` = Não se aplica.

---

## Native Agent File Orchestration

> **`domain:nativeLLMFileFiltering`** — The architectural decision (Issue #55) to pass all
> procurement files directly to the agent (annotated with exact `tipo_documento_nome`),
> rather than pre-filtering them in the Python backend. This removes heuristic brittleness
> and shifts the prioritization logic (e.g., checking Atas first) entirely to the agent's prompt.

---

## Agent Architecture

> **`domain:ADR-001`** — The Agent is a *replaceable black box* (plug-in) behind
> `AgentInputContext` + `AgentEventType`. Do not add agent-specific fields to
> these boundary types. See [ADR-001](file:///e:/gusta/Antigravity%20Projects/inteligencia_licitacoes_ia/docs/adr/ADR-001-agent-platform-boundary.md).

> **`domain:maestroOrchestrator`** — The single main agent for every workspace
> turn. It decides the research strategy, tool use, material decisions, delegation and
> synthesis. AGY owns conversation execution, tool loop, HITL continuation, compaction
> and native subagent lifecycle. Deep document analysis is a subagent trajectory.
> The Maestro uses the configured primary orchestration model. Subagents default to the
> lightest model that satisfies their capability needs and escalate only when
> task requirements or a failed attempt justify it.
> _Avoid_: direct workspace-chat orchestration by `RouterLLM`, separate deep-mode orchestrator.

> **`domain:turnActivity`** — The normalized, safe, ordered timeline associated
> with one assistant turn. It may contain public comments, tool status, progress,
> subagent attribution, timestamps, and errors, but never raw tool payloads, secrets,
> provider metadata, private reasoning, or reconstructed hidden reasoning. Public
> comments are optional and material rather than a required phase between tools.
> _Avoid_: raw Chain-of-Thought, reasoning summaries, provider event dump, global thoughts list.
>
> **`domain:agentConversation`** — The canonical AGY SDK orchestration session,
> identified by `conversation_id`. Its compactable step/message history supplies
> future model context. It is distinct from `domain:turnActivity`, which is a
> durable UI/audit projection and is never fed back into the model context.

> **`domain:investigation`** — Durable, Workspace-scoped and capability-aware line
> of inquiry centered on a question or subproblem. It tracks progress, open hypotheses,
> gaps, trajectory references and links to admitted outcomes without owning the
> capability's evidence semantics.
> _Avoid_: universal Research Engine, one record per model turn, evidence store.

> **`domain:agentTrajectory`** — One provider-managed execution and conversational
> continuity attempt used to advance an Investigation. The Maestro prefers resumption
> while useful but may create a successor or independent trajectory for context,
> specialization, verification or parallelism reasons.
> _Avoid_: permanent candidate owner, case truth, mandatory one-agent-per-candidate.

> **`domain:investigationCheckpoint`** — Compact continuation state for an
> Investigation: mission, progress, decisions, constraints, attempted paths, open
> questions, important sources and next steps. It can seed a successor trajectory
> when full conversation context is unavailable.
> _Avoid_: Research Finding, transcript dump, private Chain-of-Thought.

> **`domain:turnSteering`** — User direction sent to the Maestro while a turn is
> active. It is applied immediately when safe or queued for the next safe boundary,
> preserving order and already-useful work.
> _Avoid_: disabled composer, direct writable child channel, silent cancellation.

> **`domain:workspaceDirectory`** — Complete compact representation of the deduplicated
> Workspace candidate population and statistics, available for browsing and canonical
> tool queries. The Maestro Turn Snapshot includes counts and selected cards; the
> complete directory remains available for autonomous selection and coverage.
> _Avoid_: empty candidate index, automatic full-directory prompt injection.

> **`domain:maestroTurnSnapshot`** — Bounded projection of authorized Workspace state
> in the final native AGY system section, refreshed and replaced at each root user turn.
> It shares the Workspace and active Referential Revision binding of the scoped tools.
> It remains fixed through the tool loop and HITL continuation; receipts and canonical
> reads convey newer facts. It contains active capability, confirmed object, conditions,
> source availability, research progress, the linked question plus up to five other
> open relevant questions, up to five confirmed target cards and up to three referenced
> or focused candidate cards. It preserves all resolved explicit candidate, question and
> target IDs separately, totals, and current focus identity/origin. Focus is turn-local.
> _Avoid_: transcript copy, accumulating snapshots, synthetic user message, evidence store.

> **`domain:workspaceCandidateBrowser`** — Default PNCP-familiar browsing surface opened
> with a Workspace, presenting its complete candidate set for card, item, detail, source,
> and document navigation. Maestro filtering, highlighting, and scrolling are reversible
> presentation state, never candidate disposition, evidence eligibility, or deletion.
> _Avoid_: execution queue, chat replacement, implicit exclusion by filter.

> **`domain:candidatePopulationSnapshot`** — Immutable scope reference to the exact
> Workspace candidate population considered by a cross-candidate synthesis. It preserves
> reproducibility when later queries or pagination grow the directory without owning
> candidates, comparability, evidence, or the Research Referential.
> _Avoid_: frozen Workspace, Research Cohort, report evidence sample, copied candidates.

> **`domain:candidateDossier`** — Canonical focused record of one candidate, combining
> its useful PNCP facts, items, file and archive awareness, evidence, analyses, decisions,
> freshness, and relevant confirmed workspace knowledge. It is assembled as a read-only
> snapshot for each use; it does not own those records or have an independent write store.
> _Avoid_: independently assembled tool detail, duplicated candidate hydration, persisted
> dossier aggregate, unconfirmed learning proposal.

> **`domain:focusPacket`** — Bounded, decision-useful projection of a Candidate Dossier
> for a focused consumer, including delegated context when supplied by the runtime.
> The root-turn snapshot carries the focus reference and compact card; details are
> retrieved through canonical tools as needed.
> _Avoid_: automatic root-prompt hydration, permanent prompt expansion, raw-document replay.

> **`domain:candidateDetailProjection`** — Bounded tool/UI-oriented projection of the same
> Candidate Dossier used by focused candidate-detail callers. Its shape may differ from a
> Focus Packet, but its facts, freshness, file identity and failure state may not disagree.
> _Avoid_: second candidate record, parallel hydration path, raw persistence dump.

---

## Workspace & Prompt Modularity

> **`domain:modoOperacao`** — Mutable selector for the research capability active in a
> Workspace, controlling the skill prompt/case used for the next research run without
> defining the Workspace's permanent identity. A Workspace may remain pure Price Research
> or pure Benchmarking, or switch between them while preserving shared referential,
> candidates, documents, provenance, and user decisions. Capability-specific findings,
> evidence, samples, and reports remain separate. Stored as `modo_operacao` for compatibility
> and mapped to `AgentInputContext.workspace_type` at the API boundary. The next root
> turn selects the corresponding native AGY skill.
> Values: `"pesquisa_precos"` (default), `"benchmarking"`.
> _Avoid_: immutable workspace type, converting benchmark findings into price observations.

> **`domain:buscarPncp`** — Domain operation (`pncp_expandir`) for expanding PNCP
> discovery when the user directs it or the Maestro judges it appropriate. The agent
> crafts the query from its context (original search terms +
> evaluation learnings). The tool searches PNCP, deduplicates against existing
> candidates by `numero_controle_pncp`, and ingests new results into the workspace.
> Explicit current user direction/UI expansion is already authorization; a request for
> assessment calls for an answer before expansion. A Maestro-originated material change
> that depends on user direction uses the native Research Decision Request.
> See [ADR-004](file:///e:/gusta/Antigravity%20Projects/inteligencia_licitacoes_ia/docs/adr/ADR-004-buscar-pncp-side-effects.md).

> **`domain:researchReferential`** — Workspace-owned, user-confirmed understanding of
> the research need synthesized from free text, TR, planning documents, and later
> clarification. It contains requirements, intent, concerns, assumptions, and open questions.
> _Avoid_: contratação de referência, mutable criteria blob, conversation-owned prompt.

> **`domain:entryPreparation`** — Pre-Workspace process in which supplied text/documents
> and user corrections become one current, still-unconfirmed proposal for the research
> need. Its iterations are not Research Referential revisions.
> _Avoid_: confirmed referential, preparatory rev-01/rev-02, candidate Investigation.

> **`domain:referenceItemDescription`** — Complete description of an item in the
> research need, including its technical characteristics in one field.
> _Avoid_: short title alone, independent aesthetic alias, split technical description.

> **`domain:referentialSource`** — Original user-supplied text or document associated
> with a confirmed Research Referential, distinct from a candidate's procurement documents.
> _Avoid_: candidate document, item import table, discarded preparatory transcript, copied item specification.

> **`domain:itemImportTable`** — User-supplied structured list used to populate the
> items of the research need. The confirmed items are authoritative; the import
> file is not a document for the Maestro's referential consultation.

> **`domain:preparationAgent`** — Agent dedicated to entry preparation, with its own
> conversational history for reading, cross-checking and revising the supplied material.
> It is distinct from the Maestro that conducts research in a created Workspace.
> _Avoid_: second Workspace Maestro, initial candidate investigation, one-shot extractor.

> **`domain:referentialRevision`** — Immutable confirmed version of the Research
> Referential. Research outputs cite the revision that produced them; a material successor
> makes affected outputs stale rather than erasing them. New root turns bind both
> the Maestro Turn Snapshot and revision-sensitive tools to the current revision;
> historical references retain their original revision.

> **Referential item participation** — An item stays in the full referential even
> when deactivated. Active items are eligible as research targets in their own
> revision. A user may exceptionally activate an official-cost item through
> explicit confirmation in the shared editor. Historical evidence keeps its
> original item and revision.

> **`domain:investigationConcern`** — Question or aspect that deserves extra benchmark
> attention, such as whether technical qualification is overly restrictive. It affects
> depth and emphasis but is neither an eligibility rule nor a conclusion.

> **`domain:candidateDisposition`** — Reversible user decision to leave neutral,
> prioritize, or exclude a candidate, recorded separately from machine triage, analysis
> lifecycle, and evidence eligibility.
> _Avoid_: applicable/unapplicable as a combined machine and user flag.

> **`domain:quickViability`** — Deterministic, advisory assessment of candidate
> metadata, distinct from user disposition and evidence eligibility; it never excludes
> a candidate or establishes comparability.
> _Avoid_: automatic SLM pre-triage, terminal quick discard, blended ranking.

> **`domain:researchCohort`** — User-curated set of candidates intended for joint work.
> It is distinct from the complete directory, temporary execution queue, eligible evidence
> set, and history of issued PDF reports.

> **`domain:catalogAssistedDiscovery`** — Positive-only discovery lane that evaluates
> CATMAT/CATSER signals inside Pesquisa de Preços or Benchmarking. It may add or prioritize
> candidates but never excludes them or replaces semantic comparison.
> _Avoid_: CATMAT mode, strict catalog filter, catalog-based validity.

> **`domain:catalogSignal`** — Item-level, provenance-bearing relation between a reference
> item and candidate code: exact, related, conflicting, generic, or missing. Only positive
> signals affect focus priority; nonmatches are neutral.

---

## Document Intelligence & Evidence

> **`domain:documentSourceSnapshot`** — Preserved version of a candidate document and the
> extracted material available from that version. Later evidence can refer to it without
> silently adopting a changed source.
> _Avoid_: conversation memory, mutable extraction cache, proof of interpretation.

> **`domain:sourcePassage`** — Identifiable span within one Document Source Snapshot, with
> documentary location when known. Its presence establishes where support came from, not
> whether a proposed price, unit or quantity was interpreted correctly.

> **`domain:documentCoverage`** — Declared extent and limitations of extraction and reading
> for a Document Source Snapshot. Absence in the material read is distinct from absence in
> the whole source.

> **`domain:deepAnalysis`** — User-facing intent to investigate a candidate carefully,
> initiated by Maestro or by a user question/button. Maestro adaptively chooses bounded
> document retrieval, a resumed trajectory, a new candidate-focused trajectory, or
> controlled cross-candidate work; the name does not define a fixed processing tier.
> _Avoid_: hidden card command, unconditional child creation, permanent child per candidate.
> See [ADR-006](file:///e:/gusta/Antigravity%20Projects/inteligencia_licitacoes_ia/docs/adr/ADR-006-subagent-architecture.md).

> **`domain:evidenceQuote`** — Source text cited in support of a Price Observation or a
> transformation operand. Documentary location, semantic fidelity and comparability remain
> distinct properties of the cited support.

> **`domain:criteriosAtuais`** — Compatibility name for the normalized comparison criteria
> projected from the active Research Referential revision. It is not independently mutable.

> **`domain:dirigido`** — A spec describing a single brand/model without naming it. Handled
> as a flag, not a skip signal — search proceeds and hit-rate is learned.

> **`domain:hitRate`** — Metric `(usable_candidates / total_evaluated)` for a named
> evidence-quality population. Technical acquisition and extraction failures are excluded;
> advisory metadata signals are not rejections and belong only in explicitly named diagnostics.
> See [ADR-007](file:///e:/gusta/Antigravity%20Projects/inteligencia_licitacoes_ia/docs/adr/ADR-007-hitl-aggregation-strategy.md).

> **`domain:researchLedger`** — Durable body of evidence, findings, decisions, citations,
> freshness, and progress produced by one research capability in a Workspace.
> _Avoid_: conversation history, universal Research Engine, Experiential Memory.

> **`domain:researchArtifact`** — Human- and LLM-readable synthesis projected from an
> Investigation and admitted Research Ledger state: question, scope, sources,
> conclusions, evidence, limitations and open questions. It may organize several
> findings but is not a second truth owner.
> _Avoid_: unverified final answer, raw transcript, duplicate evidence store.

> **`domain:researchFinding`** — Evidence-linked conclusion captured during research for
> one candidate or across candidates, scoped to its capability and Referential Revision.
> _Avoid_: ungrounded model opinion, automatically trusted memory.

> **`domain:learningProposal`** — Non-blocking, workspace-owned suggestion that a supported
> Research Finding may deserve reuse as Experiential Memory; it awaits later curation.
> _Avoid_: HITL checkpoint, active instruction, automatically promoted learning.

> **`domain:experientialMemory`** — User-confirmed, reusable textual knowledge for one
> Workspace, either shared or scoped to a research capability, with preserved provenance.
> _Avoid_: Research Finding, Maestro instruction, mutable prompt blob, cross-workspace memory.

> **`domain:researchDecisionRequest`** — Material choice required to continue a live research
> path responsibly, retained while pending and resolved or expired with that operational state.
> _Avoid_: permanent learning card, non-blocking suggestion, generic chat question.

> **`domain:learningCurationPolicy`** — Future guidance derived from explicit user direction
> and recorded curation feedback about which supported findings Maestro should propose for
> reuse; it never changes evidence or bypasses explicit promotion.
> _Avoid_: legacy pre-triage prompt, evidence rule, automatic memory authority.

> **`domain:objectClassification`** — Classification of contratações by type: Bem Simples,
> Serviço, Serviço DEMO (independent items — compare item-by-item), Contratação Integrada,
> Serviço de Engenharia complexo (integrated whole), Obra/Serviço simples (SINAPI/EMOP — skip).

---

## Price Research Evidence

> **`domain:priceObservation`** — Evidence-grounded item- or lot-level price with source,
> candidate, description, unit, quantity, date, price basis, citation, and verification state.
> It is saved independently of its comparability to any Research Referential. Its source
> document is linked to a candidate, which may contribute zero, one, or several observations.
> A correction or completion keeps the observation's identity.
> _Avoid_: treating a candidate-level total as automatically usable evidence.

> **`domain:priceObservationProposal`** — Interpretation of explicit source facts for one
> item or lot, with supporting Source Passages and unknown fields left unresolved. It is
> distinct from an admitted Price Observation.

> **`domain:observationAdmission`** — Capability-owned decision to record a supported Price
> Observation or leave a proposal pending/rejected. One incomplete proposal does not
> invalidate other observations from the same source.

> **`domain:referenceTarget`** — Confirmed item or integrated scope being researched within
> one Research Referential Revision, including its description, unit, quantity and research
> participation. It is distinct from the item or lot observed in a source.

> **`domain:comparabilityAssessment`** — Revision-specific evaluation that relates a Price
> Observation to one Reference Target and records the qualitative grade and its scale,
> rationale, relevant differences, and intended use in the sample. It can change
> without overwriting the observation.

> **`domain:comparabilityScale`** — Named qualitative degrees and their meanings for a
> research/referential, with a default of Muito alta, Alta, Média, Baixa and Incerta.
> _Avoid_: percentage, numeric score, implicit selection threshold.

> **`domain:sampleUse`** — Explicit per-target decision to use a Price Observation in the
> primary sample, as complementary evidence or outside the sample.

> **`domain:issuedPriceReport`** — PDF actually issued for a Workspace, identified by ID
> and issuance date, with its original bytes preserved for subsequent consultation.
> _Avoid_: frozen evidence sample, regenerating a past report from current evidence.

> **`domain:directComparableObservation`** — Price Observation that supports a comparison
> with a Reference Target on the same price basis, with enough evidence for primary statistical use.

> **`domain:priceBasis`** — Provenance category of a Price Observation. The organizational
> default prefers `homologated`; `estimated` means an estimated value officially published
> by the source and never a model-generated estimate.

> **`domain:priceEvidencePolicy`** — Organizational or workspace policy governing evidence
> preference and supplementation. The default extends the search for homologated evidence
> before using clearly separated and disclosed published estimated observations. After one
> real homologated expansion, Maestro chooses whether to keep that route or explicitly search
> estimated prices; application state records execution facts rather than declaring market exhaustion.

> **`domain:homologatedSearchReceipt`** — Durable record of an actual bounded homologated
> search outcome for one Reference Target and revision. It establishes what expansion was
> executed under the policy, not that the entire market was exhausted.

> **`domain:collectionTarget`** — Ideal acquisition target of five directly valid Price
> Observations from distinct sources for one Reference Target, providing room for justified
> later exclusions. It is a progress goal, never a technical search cutoff.
> _Avoid_: legal quorum, guaranteed final sample size.

> **`domain:minimumUsableSample`** — Three directly valid Price Observations for one Reference Target. Research may
> proceed with an explicit limitation at three or four; below three, Maestro continues
> bounded expansion and eventually requests direction.

> **`domain:priceResearchObjective`** — Confirmed neutral, upper-oriented, lower-oriented,
> bounded, or exploratory purpose that guides search and methodology without changing
> evidence validity or hiding contrary evidence.

> **`domain:priceBasisRelation`** — Revision-specific relation between a Price Observation
> and the basis requested by the Research Referential. Values are `same_basis`,
> `derived_from_global`, `converted_basis`, and `unclear`. The relation is interpretation,
> not a factual attribute of the source observation, and remains independent from the
> qualitative comparability grade.

> **`domain:priceBasisTransformation`** — Auditable transformation that preserves an
> original Price Observation while producing a value on another explicitly stated basis.
> `derived_from_global` reveals a basis already implicit in an evidenced global value;
> `converted_basis` changes the observed commercial basis. Its result is eligible for
> primary statistics under the research's sample selection and objective eligibility rules.
> _Avoid_: overwriting the source price, treating every unit spelling difference as a
> conversion, or using one generic "normalization" label for semantically different acts.

---

## Benchmark Research

> **`domain:benchmarkReferential`** — The Research Referential as applied to benchmarking.
> Conversational planning may produce comprehensive coverage or emphasize selected
> Investigation Concerns without creating separate UI modes. Simple questions may be
> answered directly; durable questions and progress use the common Investigation
> contracts when needed. Benchmarking may record a pertinent, documented Price
> Observation using the existing evidence contract, and apply target-specific Price
> Research rules when requested. Specialized Benchmarking finding admission remains
> deferred to #100.

> **`domain:benchmarkEvidenceState`** — Per-dimension finding state: supported,
> contradicted, insufficient evidence, or not applicable. Evidence strength remains
> separate from the importance assigned to that dimension.
