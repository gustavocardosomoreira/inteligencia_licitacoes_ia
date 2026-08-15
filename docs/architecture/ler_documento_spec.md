# Spec: `ler_documento` — Document Retrieval Library

> Issue: [#70](https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/70) (ler_documento Quick Mode)
> Parent: [#64](https://github.com/gustavocardosomoreira/inteligencia_licitacoes_ia/issues/64) — Document Intelligence System

## 1. Problem

Micro-skills (`extrair_tabela_de_precos_skill`, `perguntar_ao_documento_skill`) need to read procurement documents from PNCP. Today, the `ler_documento` stub in `tools.py` returns hardcoded strings. There is no working download → extract → verify pipeline.

**This ticket implements the full pipeline with strategy dispatch.** The `full_context` strategy is implemented now. `rag` and `notebooklm` are placeholder strategies that will be implemented in future tickets — but the dispatch architecture is designed so they can be plugged in without changing the caller's contract or the return payload shape.

## 2. Signature

```python
def ler_documento(
    candidate_id: Union[int, List[int]],
    pergunta: str,                              # question (Q&A mode) or None (extraction mode)
    arquivo: Optional[Union[str, int]] = None,  # composite file ID: "ata__101"
    estrategia: str = "auto"                    # "auto"|"full_context"|"rag"|"notebooklm"
) -> Dict[str, Any]:
```

`ler_documento` is a **platform tool** registered in `tools.py`. Micro-skills call it via the tool harness. Other harnesses (e.g., direct Python calls, subagents) can also use it. The Maestro does **not** call it directly — it calls micro-skills.

## 3. Architecture: Two-phase pipeline

The pipeline has two phases. **Phase 1 (Get)** is shared by all strategies. **Phase 2 (Query)** is where strategies diverge. This separation is the key to forward compatibility.

```
                    ┌─────────────────────────────────────────┐
                    │           PHASE 1: GET (shared)         │
                    │                                         │
  arquivo ──────►   │  parse ID → resolve candidate →         │
  candidate_id ──►  │  lazy enrichment → find file meta →     │
                    │  download PDF → extract text →           │
                    │  structural verify → persist to disk     │
                    │                                         │
                    │  Returns: DocumentBundle                 │
                    └──────────────┬──────────────────────────┘
                                   │
                    ┌──────────────▼──────────────────────────┐
                    │      PHASE 2: QUERY (strategy)          │
                    │                                         │
  estrategia ────►  │  ┌─ full_context → LLM call with full   │
                    │  │   text (implemented NOW)              │
                    │  │                                       │
                    │  ├─ rag → chunk + embed + retrieve       │
                    │  │   relevant sections (FUTURE)          │
                    │  │                                       │
                    │  └─ notebooklm → upload to NotebookLM    │
                    │      grounded Q&A (FUTURE)               │
                    │                                         │
                    │  All strategies return the same payload  │
                    └─────────────────────────────────────────┘
```

### 3a. DocumentBundle (Phase 1 output)

Phase 1 produces a `DocumentBundle` — the common intermediate representation that all strategies consume. This is the seam between Get and Query.

```python
@dataclass
class DocumentBundle:
    """Intermediate result from Phase 1. All strategies receive this."""
    candidate_id: int
    arquivo_id: int
    source_type: str            # "contratacao" | "ata" | "contrato"
    nome_arquivo: str
    file_path: str              # PDF on disk
    raw_text_path: str          # Extracted .txt on disk
    texto: str                  # Full extracted text
    paginas_processadas: int
    ocr_aplicado: bool
    metodo_extracao: str        # "pdfplumber" | "gcp_vision" | "tesseract"
    verificacao: dict           # {"ok": bool, "reason": str|None}
    candidate: WorkspaceCandidate  # DB model for downstream context
```

**Design invariant:** The `DocumentBundle` contains everything any strategy needs. Strategies never re-download or re-extract. If Phase 1 fails (download error, empty PDF, verification failure), Phase 2 is never reached — the error is returned directly.

### 3b. Strategy dispatch (Phase 2)

```python
def _dispatch_strategy(bundle: DocumentBundle, pergunta: str, estrategia: str) -> Dict[str, Any]:
    """Route to the appropriate strategy handler. All handlers receive the same input."""
    
    if estrategia == "auto":
        estrategia = _resolve_auto_strategy(bundle)
    
    handlers = {
        "full_context": _strategy_full_context,
        "rag": _strategy_rag,              # FUTURE — raises NotImplementedError for now
        "notebooklm": _strategy_notebooklm, # FUTURE — raises NotImplementedError for now
    }
    
    handler = handlers.get(estrategia)
    if not handler:
        return {"erro": f"Estratégia desconhecida: {estrategia}", "status": "erro"}
    
    return handler(bundle, pergunta)
```

**`auto` resolution logic:**
```python
def _resolve_auto_strategy(bundle: DocumentBundle) -> str:
    """Decide which strategy to use when estrategia='auto'."""
    # Small docs (≤20 pages): full_context is efficient
    if bundle.paginas_processadas <= 20:
        return "full_context"
    # Large docs (>20 pages): prefer RAG if available, else full_context
    # Future: check if RAG/NotebookLM services are configured
    return "full_context"  # Default until RAG/NotebookLM are implemented
```

### 3c. Strategy: `full_context` (IMPLEMENTED NOW)

Passes the full extracted text to the LLM for extraction or Q&A.

```python
def _strategy_full_context(bundle: DocumentBundle, pergunta: str) -> Dict[str, Any]:
    """Simple path: full PDF text in the LLM context window."""
    if pergunta:
        # Q&A mode — stub for now
        return {
            **_base_payload(bundle),
            "estrategia_utilizada": "full_context",
            "resposta": f"[stub] Resposta para '{pergunta}' sobre {bundle.nome_arquivo}",
        }
    else:
        # Extraction mode — returns text for the micro-skill to process
        return {
            **_base_payload(bundle),
            "estrategia_utilizada": "full_context",
        }
```

### 3d. Strategy: `rag` (PLACEHOLDER — FUTURE)

```python
def _strategy_rag(bundle: DocumentBundle, pergunta: str) -> Dict[str, Any]:
    """
    FUTURE IMPLEMENTATION (separate ticket):
    1. Chunk bundle.texto into overlapping segments
    2. Embed chunks via embedding model
    3. Store in vector DB (per-workspace or per-candidate)
    4. Retrieve top-K chunks relevant to pergunta
    5. Pass retrieved chunks (not full text) to LLM
    
    Returns same payload shape as full_context.
    The caller (micro-skill) doesn't know or care which strategy ran.
    """
    raise NotImplementedError("RAG strategy not yet implemented. Use estrategia='full_context'.")
```

**Future interface contract for RAG:**
- Input: `DocumentBundle` + `pergunta`
- Must return the same payload shape (§3f)
- May add `"chunks_retrieved"` and `"chunks_total"` to the payload for observability
- Must NOT re-download or re-extract — uses `bundle.texto` and `bundle.raw_text_path`

### 3e. Strategy: `notebooklm` (PLACEHOLDER — FUTURE)

```python
def _strategy_notebooklm(bundle: DocumentBundle, pergunta: str) -> Dict[str, Any]:
    """
    FUTURE IMPLEMENTATION (separate ticket):
    1. Upload bundle.file_path (PDF) to NotebookLM
    2. Create notebook with grounded Q&A
    3. Ask pergunta against the notebook
    4. Return grounded answer with citations
    
    Returns same payload shape as full_context.
    The caller (micro-skill) doesn't know or care which strategy ran.
    """
    raise NotImplementedError("NotebookLM strategy not yet implemented. Use estrategia='full_context'.")
```

**Future interface contract for NotebookLM:**
- Input: `DocumentBundle` + `pergunta`
- Must return the same payload shape (§3f)
- May add `"notebooklm_notebook_id"` to the payload for follow-up queries
- May use `bundle.file_path` (PDF) directly instead of `bundle.texto`
- Must NOT re-download — uses `bundle.file_path`

### 3f. Return payload (same for ALL strategies)

```python
def _base_payload(bundle: DocumentBundle) -> Dict[str, Any]:
    """Common fields in every response, regardless of strategy."""
    return {
        "candidate_id": bundle.candidate_id,
        "arquivo_id": bundle.arquivo_id,
        "source_type": bundle.source_type,
        "nome_arquivo": bundle.nome_arquivo,
        "file_path": bundle.file_path,
        "raw_text_path": bundle.raw_text_path,
        "texto": bundle.texto,                 # Full text (micro-skill uses this)
        "paginas_processadas": bundle.paginas_processadas,
        "ocr_aplicado": bundle.ocr_aplicado,
        "metodo_extracao": bundle.metodo_extracao,
        "verificacao": bundle.verificacao,
        "status": "sucesso" if bundle.verificacao["ok"] else "falha_extracao",
    }
```

**The Maestro never sees `texto`** — it receives this payload via `tool_result` which is intercepted by the micro-skill. The micro-skill does the LLM work. The `texto` field is for the micro-skill's internal use.

## 4. Phase 1 details: Get (shared pipeline)

### Step 1: Parse composite file ID

```python
source_type, file_id = _parse_composite_file_id(arquivo)
# "ata__101"   → ("ata", 101)
# "contrato__5" → ("contrato", 5)
# 42           → (None, 42)   # legacy int → defaults to "contratacao"
# None         → (None, None) # no specific file → use cascade logic
```

If `arquivo` is `None`, return error for now. (Cascade logic is deep-mode concern, not this ticket.)

### Step 2: Resolve candidate + enrichment cache

```python
cand = db.query(WorkspaceCandidate).filter_by(id=cand_id, workspace_id=workspace_id).first()
if not cand:
    return {"erro": f"Candidato {cand_id} não encontrado."}
```

Determine which enrichment cache to read based on `source_type`:

| `source_type`  | Cache column        | PNCP download key                     |
|----------------|---------------------|---------------------------------------|
| `"contratacao"` | `arquivos_json`     | `(cand.numero_controle_pncp, file_id)` |
| `"ata"`         | `atas_json`         | `(cand.numero_controle_pncp, file_id)` |
| `"contrato"`    | `contratos_json`    | `(cand.numero_controle_pncp, file_id)` |

### Step 3: Lazy enrichment fetch

If the target cache column is empty/None, trigger `FileEnrichmentService.enrich_candidate_files(cand)` to populate all three caches before proceeding.

```python
cache_json = getattr(cand, cache_column[source_type])
if not cache_json:
    enrichment_service.enrich_candidate_files(cand)
    db.refresh(cand)
    cache_json = getattr(cand, cache_column[source_type])
```

### Step 4: Find file metadata in cache

```python
files = json.loads(cache_json) if cache_json else []
file_meta = next((f for f in files if f.get("id") == file_id), None)
if not file_meta:
    return {"erro": f"Arquivo {file_id} não encontrado no cache {source_type} do candidato {cand_id}."}
nome_arquivo = file_meta.get("titulo") or file_meta.get("nomeArquivo")
```

### Step 5: Download PDF via IngestionService

```python
file_path = ingestion_service.download_e_armazenar_arquivo(
    numero_controle_pncp=cand.numero_controle_pncp,
    id_documento=file_id,
    nome_arquivo=nome_arquivo,
    url_direta=file_meta.get("url"),
    source_type=source_type,  # NEW PARAM
)
```

**Changes to `IngestionService.download_e_armazenar_arquivo`:**

Add `source_type: str = "contratacao"` and pass to `baixar_arquivo`:
```python
conteudo_binario = self.pncp_client.baixar_arquivo(
    numero_controle_pncp, id_documento,
    source_type=source_type, url_direta=url_direta
)
```

### Step 6: Extract text

```python
extraction = extrair_texto_pdf(file_path)  # pdfplumber → OCR fallback
texto = extraction.get("texto", "")
```

### Step 7: Structural verification (mandatory)

```python
def _verificar_estrutura_pdf(texto: str, extraction_result: dict) -> dict:
    if not texto or len(texto.strip()) < 50:
        return {"ok": False, "reason": "Texto extraído vazio ou insuficiente (< 50 chars)"}
    if extraction_result.get("metodo") == "erro_arquivo_nao_encontrado":
        return {"ok": False, "reason": "Arquivo PDF não encontrado no disco"}
    return {"ok": True, "reason": None}
```

If verification fails, return error directly — do NOT proceed to Phase 2.

### Step 8: Persist raw text to disk

```python
extracted_dir = os.path.join(STORAGE_DIR, safe_pncp, "extracted")
os.makedirs(extracted_dir, exist_ok=True)
raw_path = os.path.join(extracted_dir, f"{file_id}.txt")
with open(raw_path, "w", encoding="utf-8") as f:
    f.write(texto)
```

Path: `storage/downloads/{numero_controle_pncp_sanitized}/extracted/{file_id}.txt`

### Step 9: Build DocumentBundle → dispatch to Phase 2

```python
bundle = DocumentBundle(
    candidate_id=cand_id, arquivo_id=file_id, source_type=source_type,
    nome_arquivo=nome_arquivo, file_path=file_path, raw_text_path=raw_path,
    texto=texto, paginas_processadas=extraction["paginas_processadas"],
    ocr_aplicado=extraction["ocr_aplicado"], metodo_extracao=extraction["metodo"],
    verificacao=verificacao, candidate=cand,
)
return _dispatch_strategy(bundle, pergunta, estrategia)
```

## 5. Edge cases

| Scenario | Behavior |
|----------|----------|
| `arquivo=None` | Return error: `"arquivo é obrigatório. Use formato 'source__id' (ex: 'ata__101')."` |
| Candidate not found | Return error with candidate_id |
| Enrichment cache empty after fetch | Return error: `"Arquivo {file_id} não encontrado nos metadados do candidato."` |
| File download fails | Return error: `"Erro ao baixar arquivo: {exception}"` |
| PDF is empty (0 bytes) | Return error: `"PDF vazio (0 bytes)."` |
| PDF text < 50 chars | Structural verification fails → `status: "falha_extracao"` |
| OCR failure (no text after all methods) | Structural verification fails → `status: "falha_extracao"` |
| File already on disk (cache hit) | Skip download, go straight to extract |
| `source_type` unknown | Default to `"contratacao"` |
| `estrategia="rag"` (not yet implemented) | Return `{"erro": "RAG strategy not yet implemented", "status": "erro"}` |
| `estrategia="notebooklm"` (not yet implemented) | Return `{"erro": "NotebookLM strategy not yet implemented", "status": "erro"}` |
| `estrategia="auto"` with large doc (>20 pages) | Falls back to `full_context` until RAG is available |

## 6. What this ticket does NOT include

- ❌ RAG implementation (chunking, embedding, vector DB) — placeholder only
- ❌ NotebookLM implementation (upload, grounded Q&A) — placeholder only
- ❌ Cascade logic (try multiple files if first yields no prices)
- ❌ `_verificar_evidencia` semantic verification (that's micro-skill responsibility)
- ❌ LLM extraction (that's micro-skill responsibility)
- ❌ Deep mode / subagent spawning

## 7. Files to modify

| File | Change |
|------|--------|
| `backend/app/domain/tools.py` | Replace `ler_documento` stub with real implementation; add `DocumentBundle`, `_dispatch_strategy`, strategy handlers, `_verificar_estrutura_pdf` |
| `backend/app/services/ingestion.py` | Add `source_type` param to `download_e_armazenar_arquivo` |
| `backend/app/domain/tools.py` | Inject `FileEnrichmentService` + `IngestionService` into tool closure |

## 8. Acceptance criteria

- [ ] `ler_documento("ata__101")` downloads PDF, extracts, verifies, persists, returns payload via `full_context` strategy
- [ ] `ler_documento("contrato__5")` routes to contrato PNCP endpoint
- [ ] `ler_documento("contratacao__1")` routes to contratacao PNCP endpoint
- [ ] Enrichment cache lazy-fetches when empty
- [ ] `download_e_armazenar_arquivo` passes `source_type` to `baixar_arquivo`
- [ ] Raw text persisted to `storage/downloads/{ncp}/extracted/{file_id}.txt`
- [ ] Structural verification catches empty/corrupt PDFs and short-circuits before Phase 2
- [ ] `estrategia="auto"` selects `full_context` (default until RAG/NotebookLM available)
- [ ] `estrategia="rag"` returns clear "not yet implemented" error
- [ ] `estrategia="notebooklm"` returns clear "not yet implemented" error
- [ ] `DocumentBundle` dataclass exists as the seam between Phase 1 and Phase 2
- [ ] `_dispatch_strategy` routes to correct handler based on `estrategia`
- [ ] Return payload shape is identical regardless of strategy
- [ ] Cache hit: if file already on disk, skip download
- [ ] Existing tests pass
- [ ] New tests for: cache hit, cache miss with lazy fetch, structural verification, source_type routing, strategy dispatch, auto resolution

## 9. Design notes for future implementations

### RAG strategy
1. Receive `DocumentBundle` (never re-download)
2. Read `bundle.texto` or `bundle.raw_text_path` for chunking
3. Return the **same payload shape** (§3f) — the caller doesn't know RAG was used
4. May add extra fields for observability (`chunks_retrieved`, `chunks_total`, etc.)

### NotebookLM strategy
1. Receive `DocumentBundle` (never re-download)
2. Use `bundle.file_path` (original PDF) for upload
3. Return the **same payload shape** (§3f) — the caller doesn't know NotebookLM was used
4. May add extra fields (`notebooklm_notebook_id`, etc.)
