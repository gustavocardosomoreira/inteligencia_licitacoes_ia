# Issue #47: `ler_documento` Routing for Atas and Contratos

**Part of #40**
**Labels:** `wayfinder:map`, `ready-for-agent` → `CLOSED`
**Blocked by:** #46
**Blocks:** #49

## Status: CLOSED

**Commits:**
- `01a4e02` feat(#47): ler_documento routing for atas and contratos
- `88b1629` fix(#47): propagate PNCPClient download error to caller

**Files changed:**
- `backend/app/domain/tools.py` (routing logic)
- `backend/tests/test_ler_documento_routing.py` (10 tests, all passing)

**Remaining:** PDF extraction pipeline (placeholder, deferred to future issue)

---

## Objective

Extend the `ler_documento` domain tool to support reading files from Atas and Contratos endpoints. The agent calls `ler_documento` with a file ID, and the tool infers the source type from cached metadata to route to the correct PNCPClient method.

## Design Decision

**Deep Module Choice (Grilling Session):** File ID only. Agent interface stays simple (`arquivo=file_id`). Routing is hidden behind the tool seam, inferred from `FileEnrichmentService` cache. The agent doesn't need to know source type.

## File Targets

- `backend/app/domain/tools.py`
- `backend/app/services/pdf_service.py`
- `backend/tests/test_ler_documento_routing.py` *(NEW)*

## Detailed Technical Requirements

### 1. Updated Signature

```python
def ler_documento(
    candidate_id: int,
    pergunta: str = None, 
    arquivo: str | int | list[int] = None,  # Supports single file or list for ZIP sub-files
    estrategia: str = "auto" # rag, notebooklm, full_context
) -> dict:
```

### 2. Internal Routing (source type inference)

1. Agent calls `ler_documento(candidate_id, pergunta, arquivo=123)`
2. Tool looks up file ID `123` in enrichment cache:
   - `arquivos_json` → `source_type="contratacao"`
   - `atas_json` → `source_type="ata"`
   - `contratos_json` → `source_type="contrato"`
3. Tool calls `pncp_client.baixar_arquivo(ncp, doc_id, source_type=source_type)`
4. Pass retrieved PDF binary to PDF text extraction service (`pdf_service.py`)
5. Route to LLM for Q&A

### 2.5. Transparent ZIP & Binary Handling

- If the requested file is a ZIP:
  - If < 20MB: Extract into sub-files (e.g., `1_1`, `1_2`), update the DB marking the ZIP as extracted, and return a graceful warning to the orchestrator: *"This is a ZIP file. It has been extracted. New file IDs available: 1_1, 1_2. Please call ler_documento on these new IDs."*
  - If > 20MB: **FAIL** and explicitly ask the LLM for permission before extracting.
- If the files are PDFs (or extracted sub-files), they are ingested into the chosen retrieval strategy (e.g., indexed by the RAG library).

**Note on Strategy Implementations:** The original specifications for `notebooklm`, `rag`, and `full_context` in Section 4 are kept as historical/stub requirements. `ler_documento` acts as the document retrieval library executing these strategies under the hood to prevent LLM context pollution. A separate subagent task will be spawned to research and integrate a suitable GitHub RAG library.

### 3. PDF Extraction

- After downloading the PDF binary, pass it to `pdf_service.py` for text extraction
- Extraction must work identically regardless of document source (compra, ata, contrato)

### 4. Fallback Strategies

Fallback strategies must work identically regardless of document source:
- `"notebooklm"` — NotebookLM-based extraction
- `"rag"` — RAG-based extraction
- `"full_context"` — Full context extraction
- `"auto"` — Automatic strategy selection

### 5. Error Handling

- If file ID not found in enrichment cache, return clear error
- If PNCPClient download fails, return clear error with retry guidance

## Seams and Contracts

- **External seam:** `ler_documento(candidate_id, pergunta, arquivo)` — unchanged interface
- **Internal seam:** Source type inference from cache — hidden implementation detail
- **ADR-001 compliance:** No agent-specific logic. Routing is internal to the tool.
- **ADR-002 compliance:** Uses `pncp_enums.py` for type constants if needed.

## Acceptance Criteria

- [ ] `ler_documento` successfully downloads and answers questions over Ata PDFs
- [ ] `ler_documento` successfully downloads and answers questions over Contrato PDFs
- [ ] Fallback strategies (`notebooklm`, `rag`, `full_context`) work identically regardless of document source
- [ ] File ID routing correctly infers source type from enrichment cache

## Testing Plan

- Run `pytest backend/tests/test_ler_documento_routing.py`
- Mock PNCPClient → assert correct `source_type` passed for ata files
- Mock PNCPClient → assert correct `source_type` passed for contrato files
- Mock PNCPClient → assert correct `source_type` passed for contratação files
- Assert fallback strategies work regardless of source type
- Assert error handling when file ID not found

## Out of Scope

- Prompt design (handled by #48)
- Verification logic (handled by #49)
- File enrichment (handled by #46b)
