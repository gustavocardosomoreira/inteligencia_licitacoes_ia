# ler_documento Quick Mode

## Summary

`status`: `IMPLEMENTED / HISTORICAL DELIVERY SPEC`

> Current behavior extends this historical delivery with durable `source_ref`, bounded
> passage/cursor reads and no hidden document-answer LLM. ADR-005 and
> `price_research_tools_redesign_proposal.md` are authoritative for the current seam.

`delivered_by`: issue #70, commit `44df7d8`

> This file preserves the implementation contract used to deliver issue #70. Its
> unchecked boxes are archival acceptance-criteria formatting, not open work. For
> current strategy policy, use ADR-008 and the current code. RAG and NotebookLM are
> still unimplemented, unevaluated possibilities and are not prerequisites for #94.

Implement the `ler_documento` document retrieval library as the single entry point for reading procurement documents from PNCP. Micro-skills (price extraction, Q&A, etc.) delegate document access to this library. The Maestro never downloads documents directly.

**Two-phase pipeline architecture:**
- **Phase 1 (Get)** — shared by all strategies: parse file ID → resolve candidate → lazy enrichment → download PDF → extract text → structural verify → persist to disk → build `DocumentBundle`
- **Phase 2 (Query)** — strategy dispatch: `full_context` (now), `rag` (future), `notebooklm` (future). All strategies return the same payload shape.

## Composite file IDs

`ler_documento` uses composite file IDs to route to the correct PNCP endpoint:

```python
_parse_composite_file_id("ata__101")    # → source_type="ata", file_id=101
_parse_composite_file_id("contrato__5")  # → source_type="contrato", file_id=5
_parse_composite_file_id(42)             # → source_type="contratacao", file_id=42 (legacy)
```

| `source_type`  | PNCP endpoint           | Cache column        |
|----------------|-------------------------|---------------------|
| `"contratacao"` | `/contratacao/{id}/arquivo` | `arquivos_json`     |
| `"ata"`         | `/atas/{id}/arquivo`       | `atas_json`         |
| `"contrato"`    | `/contratos/{id}/arquivo`  | `contratos_json`    |

## Pipeline

```python
def ler_documento(candidate_id, pergunta, arquivo, estrategia="auto"):
    # --- Phase 1: Get (shared) ---
    source_type, file_id = _parse_composite_file_id(arquivo)
    cand = db.query(WorkspaceCandidate).filter_by(id=cand_id).first()
    cache_json = _get_enrichment_cache(cand, source_type)  # lazy fetch if empty
    file_meta = _find_file_in_cache(cache_json, file_id)
    file_path = ingestion_service.download_e_armazenar_arquivo(
        cand.numero_controle_pncp, file_id, source_type=source_type
    )
    extraction = extrair_texto_pdf(file_path)
    verificacao = _verificar_estrutura_pdf(extraction)
    if not verificacao["ok"]:
        return {"erro": verificacao["reason"], "status": "falha_extracao"}
    raw_path = _persist_raw_text(cand.numero_controle_pncp, file_id, extraction["texto"])
    bundle = DocumentBundle(...)
    
    # --- Phase 2: Query (strategy) ---
    return _dispatch_strategy(bundle, pergunta, estrategia)
```

## Strategy dispatch

All strategies return the **same payload shape**. Callers don't know which strategy ran.

```python
def _dispatch_strategy(bundle, pergunta, estrategia):
    if estrategia == "auto":
        estrategia = "full_context" if bundle.paginas_processadas <= 20 else "full_context"
        # Future: auto selects "rag" for large docs when RAG is available
    handlers = {
        "full_context": _strategy_full_context,
        "rag": _strategy_rag,          # FUTURE
        "notebooklm": _strategy_notebooklm,  # FUTURE
    }
    return handlers[estrategia](bundle, pergunta)
```

- **`full_context`** — Uses the delivered bounded extracted-document path (DELIVERED)
- **`rag`** — Chunk + embed + retrieve relevant sections (FUTURE)
- **`notebooklm`** — Upload PDF + grounded Q&A (FUTURE)

## Key rules

- `ler_documento` is a **platform tool** in `tools.py` — micro-skills call it via tool harness
- Enrichment cache (`arquivos_json`, `atas_json`, `contratos_json`) is lazily fetched if empty
- Structural verification is mandatory — catches empty/corrupt PDFs before Phase 2
- Raw text persisted to `storage/downloads/{ncp}/extracted/{file_id}.txt`
- Future strategies receive `DocumentBundle` and must NOT re-download

## Delivered changes

- `tools.py` — Replace `ler_documento` stub; add `DocumentBundle`, strategy dispatch, `_verificar_estrutura_pdf`
- `ingestion.py` — Add `source_type` param to `download_e_armazenar_arquivo`

## Archived acceptance criteria

- [ ] `ler_documento("ata__101")` downloads PDF, extracts, verifies, persists, returns payload
- [ ] `ler_documento("contrato__5")` routes to contrato PNCP endpoint
- [ ] Enrichment cache lazy-fetches when empty
- [ ] `download_e_armazenar_arquivo` passes `source_type` to `baixar_arquivo`
- [ ] Structural verification catches empty/corrupt PDFs
- [ ] `estrategia="rag"` and `estrategia="notebooklm"` return clear "not yet implemented" errors
- [ ] `DocumentBundle` is the seam between Phase 1 and Phase 2
- [ ] Return payload shape is identical regardless of strategy
- [ ] Existing tests pass
- [ ] New tests for all edge cases

## Micro-skills

See:
- #68 — `extrair_tabela_de_precos_skill` (price extraction)
- #69 — `perguntar_ao_documento_skill` (document Q&A)

