# Deep Module PDF Extraction & Real LLM Q&A — `ler_documento` Retrieval Library

> **Superseded by #64** — This issue has been consolidated into the master spec. The body below is kept as historical reference.

**Part of #40**
**Labels:** `ready-for-agent`, `wayfinder:task`
**Blocked by:** none
**Blocks:** #49 (verification absorbed), #50 (accordion reads extracoes_json)

---

## Problem Statement

`ler_documento` is currently a stub that returns a hardcoded string. The Maestro receives no real extracted data. This blocks #49 (Non-Hallucination Verifier) which needs `pdf_text` to verify extracted values, and #50 (HITL flow) which needs structured data for the UI accordion.

**NOTE:** Under the new architecture, `ler_documento` is a **Document Retrieval Library** (not a raw tool). The Maestro calls **micro-skills** (`extrair_tabela_de_precos_skill`, `perguntar_ao_documento_skill`) which internally use the `ler_documento` library. The library handles ZIP routing, RAG/NotebookLM strategies, and returns high-signal context to prevent LLM context pollution.

## Solution

Implement `ler_documento` as a **Document Retrieval Library** that owns the full document pipeline: ZIP routing + extraction, download + persist (via `IngestionService` with `source_type`), text extraction (via `extrair_texto_pdf`), retrieval strategy execution (RAG, NotebookLM, full_context), and transparent ZIP unwrapping. Micro-skills (`extrair_tabela_de_precos_skill`, `perguntar_ao_documento_skill`) call this library internally.

## User Stories

1. As a Maestro agent, I want to call `extrair_tabela_de_precos_skill` (backed by `ler_documento` library) with a composite file ID and get structured extraction results (items, prices, evidence quotes) without seeing raw PDF text, so I can reason about candidates without context pollution.
2. As a Maestro agent, I want to call `perguntar_ao_documento_skill` (backed by `ler_documento` library) with `pergunta="qual o prazo?"` for intelligence Q&A, so I can answer user questions about documents.
3. As a Maestro agent, I want to receive `valores_encontrados=true/false` and `status` in the tool result, so I know whether to cascade to the next document (Ata→Contrato→Edital).
4. As an auditor, I want every extracted price to include a verbatim `evidence_quote` from the document, so hallucinated values can be detected programmatically.
5. As an auditor, I want unverifiable extractions to be retried with a stricter prompt before being flagged, so borderline OCR/formatting issues don't cause false rejections.
6. As a user browsing `storage/downloads/`, I want human-readable filenames (via `nome_arquivo`), so I can manually inspect downloaded files.
7. As a frontend component, I want the accordion below a contratação card to show per-file extractions from `extracoes_json`, so I can see items and prices in real time.
8. As a developer, I want `ler_documento` to persist extractions to `extracoes_json` (per-file) separately from `analisar_profunda_json` (aggregated), so the two-layer data model is clean.

## Implementation Decisions

### Deep Module Architecture (ADR-005)

`ler_documento` is the **Document Retrieval Library** that hides the full pipeline from the Maestro. The Maestro calls **micro-skills** (`extrair_tabela_de_precos_skill`, `perguntar_ao_documento_skill`) which use `ler_documento` internally. The Maestro never sees raw `pdf_text` — it receives a structured result dict via `tool_result`. This prevents context pollution when processing large documents (50-200 page Editais where `pdf_text` can be 100K+ chars).

### Signature

```python
def ler_documento(
    candidate_id: int,
    pergunta: Optional[str] = None,
    arquivo: Optional[Union[str, int]] = None,
    estrategia: str = "auto"
) -> Dict[str, Any]:
```

### Mode Branching

- `pergunta=None` → **Extraction mode**: structured output via Pydantic schema (items, prices, evidence_quotes). Used for Pesquisa de Preços (Art. 23).
- `pergunta="..."` → **Q&A mode**: freeform text answer to intelligence queries. Used for document intelligence.

### Internal Pipeline Steps

1. Resolve candidate + parse composite file ID via `_parse_composite_file_id(arquivo)`
2. Download + persist via `ingestion_svc.download_e_armazenar_arquivo(ncp, file_id, nome_arquivo, source_type)` — extended with `source_type` param
3. Extract text via `extrair_texto_pdf(filepath)` — runs once, OCR handled internally
4. Save extracted text to `storage/downloads/{ncp}/extracted/{file_id}.txt`
5. Branch: extraction mode (Pydantic structured output) vs Q&A mode (freeform)
6. Verify `evidence_quote` programmatically (normalized substring match)
7. Retry with stricter prompt if <50% verified (max 2 attempts, prompt-only — `pdf_text` unchanged)
8. Persist to `extracoes_json` column on `WorkspaceCandidate`
9. Return structured result

### Structured Output (Extraction Mode)

Uses `RouterLLM.with_structured_output(ExtracaoDocumento)` via LangChain, with prompt-based JSON fallback for models that don't support native schema enforcement.

```python
class ItemExtraido(BaseModel):
    descricao: str
    valor_unitario: float
    quantidade: Optional[float] = None
    unidade: Optional[str] = None
    evidence_quote: str  # verbatim substring from PDF
    verificado: bool

class ExtracaoDocumento(BaseModel):
    especificacoes: list[ItemExtraido]
    valores_encontrados: bool
    resumo_contextual: str  # 1-2 sentence summary for Maestro memory
```

### Evidence Verification (ADR-005)

Programmatic normalized substring matching against `pdf_text`:
- Strip accents, normalize whitespace
- Collapse numeric formatting (`R$ 4.500,00` ↔ `4500.00`)
- If verification fails → retry with stricter prompt (max 2 attempts)
- If all retries fail → `valores_encontrados=False`, `status="parcial"`

### Two-Layer Persistence

- `extracoes_json` (NEW column): per-file extractions, written by `ler_documento`, shown in UI accordion
- `analisar_profunda_json` (existing): aggregated final analysis, written by `salvar_analise`, used for Art. 23 report

### IngestionService Extension

`download_e_armazenar_arquivo` extended with:
- `source_type: str = "contratacao"` — passed through to `pncp_client.baixar_arquivo()`
- `nome_arquivo` — for human-readable filenames in `storage/downloads/`

### Return Contract (Extraction Mode)

```python
{
    "arquivo": "Ata de Registro de Preço nº 2024/001",
    "source": "ata",
    "estrategia_utilizada": "full_context",
    "especificacoes": [
        {
            "descricao": "Notebook Dell Inspiron i7, 16GB RAM",
            "valor_unitario": 4500.00,
            "quantidade": 10,
            "unidade": "un",
            "evidence_quote": "Notebook Dell Inspiron i7 - R$ 4.500,00",
            "verificado": true
        }
    ],
    "valores_encontrados": true,
    "resumo_contextual": "Ata contém 1 item homologado com preço verificado.",
    "paginas_processadas": 8,
    "ocr_aplicado": false,
    "metodo": "pdfplumber",
    "pdf_text_path": "storage/downloads/NCP-2024-001/extracted/ata__101.txt",
    "status": "sucesso"
}
```

### Return Contract (Q&A Mode)

```python
{
    "arquivo": "Edital de Pregão Eletrônico nº 001/2024",
    "source": "contratacao",
    "estrategia_utilizada": "full_context",
    "resposta": "O prazo de entrega é de 30 dias úteis.",
    "evidence_quote": "5.1 - O prazo de entrega será de 30 (trinta) dias úteis.",
    "verificado": true,
    "paginas_processadas": 45,
    "ocr_aplicado": false,
    "metodo": "pdfplumber",
    "pdf_text_path": "storage/downloads/NCP-2024-001/extracted/contratacao__1.txt",
    "status": "sucesso"
}
```

## Testing Decisions

- Test external behavior: `extrair_tabela_de_precos_skill(candidate_id, arquivo="ata__101")` returns structured extraction with verified quotes (internally calls `ler_documento` library)
- Mock PNCPClient for download, mock RouterLLM for extraction
- Test extraction mode and Q&A mode separately
- Test verification: valid quote passes, invalid quote fails, retry triggers stricter prompt
- Test legacy integer file ID fallback (source_type defaults to contratacao)
- Prior art: `test_ler_documento_routing.py`, `test_domain_tools.py`
- New file: `backend/tests/test_ler_documento_real_reading.py`

## Out of Scope

- Local RAG library integration (future issue #62)
- NotebookLM RAG integration (future issue #63)
- `salvar_analise` aggregation logic (existing, unchanged)
- ZIP extraction (Issue #58)

