# ADR-008: Deterministic document retrieval with durable source references

`date`: `2026-08-15`
`status`: `ACCEPTED`
`updated`: `2026-11-12`
`relates_to`: Issue #70, ADR-005, document-extraction-coverage.md

The accepted two-phase acquisition/retrieval seam remains, but `ler_documento`
now returns bounded attributable source material rather than generating a document
answer with an internal LLM. Maestro or a native AGY child interprets the returned
material under ADR-005. The original #70 delivery spec is retained as historical
implementation context.

## Decision

### Phase 1: acquire, extract and preserve

Resolve the candidate and canonical file identity, materialize the source through
Procurement, extract text/OCR, verify structure and publish a durable snapshot in
the existing downloads storage. The snapshot contains the extracted material,
known coverage and a frozen documentary proof. Its `source_hash` must match the
source bytes; old hashless cached extraction must be refreshed before publication.

`source_ref` identifies the exact Workspace/candidate/document snapshot that was
read. Extending extraction coverage may publish a new `source_ref` for the same
document bytes. Earlier references stay readable and never silently adopt new
coverage or a changed published file.

Composite file IDs such as `contratacao__1`, `ata__101` and `contrato__5`
continue routing acquisition to the appropriate PNCP source.

### Phase 2: select grounded text without inference

| Strategy | Current contract |
| --- | --- |
| `full_context` | Return bounded extracted text, passages, coverage and continuation state. No LLM call. |
| `auto` | Resolve to an implemented, policy-enabled strategy; currently `full_context`. |
| `rag` | Future and unevaluated; never selected automatically today. |
| `notebooklm` | Future and unevaluated; never selected automatically today. |

An optional dependency or credential does not activate a strategy.

The first call resolves candidate/file identity. Later calls may use `source_ref`
directly. A caller can select at most one of:

- `paginas`: explicit positive physical pages, when page identity is known;
- `cursor`: the previous `next_cursor`, bound to its source/version/selection;
- `busca_literal`: literal search over text already extracted.

Without a selector, reading advances sequentially within a bounded character
budget. `pergunta` remains a compatibility hint and does not trigger an internal
answering model.

Reading missing PDF ranges uses the frozen original document. A continuation that
extends extraction coverage returns the new `source_ref`; its passages and cursor
belong to that returned snapshot.

### Result and resolution

A successful read returns at least `source_ref`, `source_hash`,
`candidate_id`, bounded `texto`, `trechos_selecionados` with
`passage_id`, `cobertura` and `next_cursor`. Headers supplied as context retain
their own passage references. Page/member identity is reported only when known.

The internal source resolver accepts a `source_ref` plus its `passage_ids` and
materializes literal support, canonical source identity, known page and frozen
proof path. It rejects invalid cross-source or cross-Workspace references and
rechecks version integrity. Public source/reference errors distinguish unavailable,
changed, invalid-source and invalid-passage cases.

## Consequences

Extraction coverage, selected-read coverage and semantic interpretation are
separate. A text budget, unread page, empty OCR result or literal search without
matches cannot establish absence from the complete document.

Main Maestro and AGY child trajectories share the same retrieval contract and can
resume from persisted snapshots after compaction or a new conversation while the
downloads storage is retained. Download/OCR work does not hold a database
transaction open, and raw source text is not emitted as public turn activity.

Durable source binding establishes where evidence came from; it does not prove
that a number, unit, column association or commercial basis was interpreted
correctly. ADR-005 and the eval tracks #167/#165 retain that distinction.
