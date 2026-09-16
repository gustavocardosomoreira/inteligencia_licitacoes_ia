# ADR-008: ler_documento Strategy Dispatch for Document Retrieval

`date`: `2026-08-15`
`status`: `ACCEPTED`
`updated`: `2026-09-12`
`relates_to`: Issue #70, ler_documento_spec.md

> **Current interpretation:** this ADR accepts the two-phase retrieval seam and a
> normalized strategy contract. It does not select NotebookLM, local RAG, or a
> provider-priority policy. `full_context` is currently the only implemented query
> strategy; `auto` therefore resolves to it. A future strategy must be evaluated and
> explicitly enabled before `auto` may select it. See
> [`../architecture/deep_analysis_investigation.md`](../architecture/deep_analysis_investigation.md).

## Context

Procurement documents range from 5-page Atas to 200-page Editais. A single retrieval strategy (passing full text to the LLM) works for small documents but wastes context window and may exceed token limits for large ones. Future capabilities (local RAG, NotebookLM integration) require a pluggable retrieval architecture that doesn't break existing callers.

## Decision

`ler_documento` is split into two phases with a strategy dispatch pattern:

### Phase 1: Get (shared by all strategies)

A shared pipeline that resolves, enriches, downloads, extracts, verifies, and persists the document. The output is a `DocumentBundle` dataclass — the seam between Phase 1 and Phase 2.

```
resolve file ID → infer source type → enrich from cache → download via PNCP →
extract text → structural verify → persist raw text → return DocumentBundle
```

### Phase 2: Query (strategy-dispatched)

A strategy map dispatches to the appropriate retrieval method:

| Strategy | When | What it does |
|----------|------|--------------|
| `full_context` | Small docs (≤20 pages), explicit request | Passes `bundle.texto` directly to LLM |
| `rag` | Future, only if separately evaluated and enabled | Would chunk, embed, and retrieve relevant sections |
| `notebooklm` | Future, only if separately evaluated and enabled | Would use an external grounded-document adapter |
| `auto` (default) | Caller doesn't specify | Resolves only to an implemented, policy-enabled strategy |

### Auto-resolution policy

```
current: full_context
future: best evaluated and policy-enabled strategy → full_context fallback
```

Merely finding a credential or optional dependency must never activate a strategy.
NotebookLM and RAG remain replaceable possibilities, not architectural primaries.

### Interface contract

All strategies accept `(DocumentBundle, pergunta)` and return the same payload shape:

```python
{
    "resposta": str,           # LLM answer
    "trechos_selecionados": list[dict],  # Evidence passages with pdf_path, pagina, char_offset
    "confianca": float,        # 0-1 confidence
    "estrategia_utilizada": str,  # "full_context" | "rag" | "notebooklm"
    # Strategy-specific observability fields (optional)
}
```

### Composite file IDs

Files are addressed as `"{source_type}__{id}"` (e.g., `"ata__101"`, `"contratacao__1"`). The library parses these to route downloads to the correct PNCP endpoint.

## Consequences

- **Positive:** Micro-skills and subagents call `ler_documento` without knowing which strategy is used. Adding an evaluated future strategy doesn't require changing any caller code.
- **Positive:** `DocumentBundle` is a clean seam that can be tested in isolation.
- **Negative:** Strategy dispatch adds a layer of indirection. Mitigated by keeping the dispatch map simple (4 entries).
- **Breaking:** None — `ler_documento` was a stub before this ADR. No existing callers to break.
