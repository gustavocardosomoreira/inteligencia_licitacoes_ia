# Issue #68: [maestro-logic] T2: Tool Catalog - extrair_dados_documento (Quick Extraction)

## Body

## Parent

#64 — Document Intelligence System: Deep Module, Subagent Architecture & Domain Knowledge

## What to build

`extrair_tabela_de_precos_skill(candidate_id, arquivo, criterios_atuais, contexto_maestro)` — a **micro-skill** (internal LLM prompt) that extracts items with prices from a single PDF. Internally calls the `ler_documento` retrieval library for document access and `_verificar_evidencia` for verification. This replaces the old `extrair_especificacoes` stub (which returned hardcoded strings).

> **Architecture Note:** Under the new architecture, the Maestro does NOT call `ler_documento` directly as a raw text tool. Instead, it calls micro-skills like this one, which use the `ler_documento` Document Retrieval Library internally. This prevents context pollution.

### Why this exists

The orchestrator needs structured extraction from procurement documents. The old `extrair_especificacoes` was a stub — it returned hardcoded strings without actually reading PDFs. This tool implements the real extraction pipeline.

### Document reading cascade (from pesquisa_precos_skill.md)

The tool follows a priority order when choosing which document to read:

**Read first (short, high-value):**
- Ata de Registro de Preço (5-10 pages) — final negotiated prices
- Contrato (5-10 pages) — final contracted prices
- Termo Aditivo (5-10 pages) — price amendments
- Minuta do Contrato (5-10 pages) — draft contract with negotiated terms

**Fallback (if no prices found in short docs):**
- Edital (50-200 pages) — full procurement notice
- Termo de Referência (50-200 pages) — technical requirements
- Projeto Básico (50-200 pages) — basic project with cost estimates
- Estudo Técnico Preliminar (50-200 pages) — preliminary technical study

**Skip:**
- Outros — miscellaneous documents
- Termo de Apostilamento — administrative amendments (no prices)
- Termo de Rescisão — contract termination
- DOD — daily official diary

### What it delivers

This micro-skill is an **LLM extraction concern only**. All document retrieval (download, caching, text extraction, PDF persistence) is handled by the `ler_documento` Document Retrieval Library. The micro-skill:

1. Calls `ler_documento(candidate_id, arquivo=...)` which returns `{pdf_text, filepath, source_type, nome_arquivo}`
2. Passes `pdf_text` to the LLM with structured extraction prompt
3. Verifies extracted evidence quotes
4. Returns structured extraction results

### Non-hallucination rule

**Mandatory:** The LLM MUST ONLY extract prices that are explicitly written in the document text.
- Do NOT infer, estimate, or calculate prices not directly stated
- Do NOT use prices from previous analyses or external knowledge
- If a price is ambiguous or partially stated, mark as "uncertain" and cite exact text
- If no price found, state "no price found" — do not guess

### Sigiloso handling

Some candidates are marked `sigiloso=True` in the database. For these:
- If the document is accessible (metadata says `sigiloso` but file is available), proceed normally
- If the document is truly sealed (no file available), return an error with explanation
- Do NOT attempt to access sealed documents

### Extraction flow

1. Call `ler_documento(candidate_id, arquivo=arquivo)` to retrieve the document. The library handles: composite file ID parsing, source type inference from enrichment cache, PDF download via `IngestionService`, text extraction via `extrair_texto_pdf`, and raw text persistence to disk.
2. Call local LLM with structured extraction prompt (from `pesquisa_precos_skill.md`).
   - **IMPLEMENTATION DETAIL:** Use LangChain's `with_structured_output` (Pydantic) to enforce the `ItemExtraido` schema.
   - **FALLBACK MECHANISM:** Because LLMs sometimes struggle with rigid tool calls, you MUST implement a prompt-based JSON fallback. If `with_structured_output` fails or hallucinates, fall back to a raw `.invoke()` with a system prompt instructing it to return raw JSON matching the schema, and parse it manually.
3. For each extracted item, include `evidence_quote` (verbatim text from PDF).
4. Verify each `evidence_quote` via `_verificar_evidencia()` (Ticket 1).
5. If verification fails, retry with stricter prompt (max 2 attempts).
6. Save structured result to `extracoes_json` on the candidate.
7. Return structured dict with items, verification status, page numbers, and a brief `resumo_contextual` (1-2 sentences summarizing the document).

### Item extraction schema

```python
def extrair_tabela_de_precos(
    candidate_id: int,
    arquivo: Optional[str | int] = None,
    criterios_atuais: Optional[dict[str, Any]] = None,
    contexto_maestro: Optional[str] = None
) -> dict[str, Any]:
    pass

class ItemExtraido(BaseModel):
    descricao: str           # Item description as written in document
    quantidade: float        # Quantity
    unidade: str             # Unit (un, kg, m, cx, etc.)
    valor_unitario: float    # Unit price
    valor_total: float       # Total price
    modo_adjudicacao: str    # "Por Item" or "Por Lote" (Crucial for benchmarking)
    estrutura_preco: Optional[str] = None # E.g., "Locação Mensal", "Franquia 5000km", "Preço Bomba"
    perfil_equipe: Optional[str] = None   # E.g., "Engenheiro Sênior", specific certifications (cost drivers)
    evidence_quote: str      # Verbatim quote from PDF
    verificado: bool         # True if verified by _verificar_evidencia
    pagina: Optional[int] = None  # Page number
    pdf_path: Optional[str] = None # Exact file path for UI OS linking
    context_area: Optional[str] = None # Surrounding text block from PDF for rich UI preview
```

### Graceful degradation

- If `ler_documento` returns an error (download failed, empty PDF): propagate the error message, don't crash
- If LLM extraction fails: return error with message
- If all items fail verification: return items with `verificado=False`, let orchestrator decide

## Acceptance criteria

- [ ] Tool registered on the platform with correct signature
- [ ] Calls `ler_documento(candidate_id, arquivo=...)` for all document retrieval — no direct `IngestionService` or `PNCPClient` calls
- [ ] LLM returns structured items with evidence_quotes and a `resumo_contextual`
- [ ] Each evidence_quote is verified via `_verificar_evidencia()` (Ticket 1)
- [ ] Failed verification triggers retry with stricter prompt (max 2 attempts)
- [ ] Structured results saved to `extracoes_json` on the candidate
- [ ] Returns structured dict with items, verification status, page numbers
- [ ] Handles sigiloso candidates gracefully
- [ ] Graceful degradation on `ler_documento` errors
- [ ] `extrair_especificacoes` stub is deleted and references removed

## Blocked by

- Ticket 1 (Evidence Verification Helper)
- Ticket 5 (ler_documento Quick Mode — provides the retrieval library)


## Comments

### Comment 1 by @gustavocardosomoreira (2026-08-13T02:17:19Z)

**Blocked by:** #65 (T1: Evidence Verification Helper)

### Comment 2 by @gustavocardosomoreira (2026-08-15T02:30:11Z)

**Architectural correction (2026-08-14):** Micro-skills must NOT call `IngestionService`/`PNCPClient` directly. All document retrieval (download, caching, text extraction, persistence) is owned by the `ler_documento` Document Retrieval Library. Micro-skills call `ler_documento(candidate_id, arquivo=...)` and receive `{pdf_text, filepath, source_type}`. This keeps download wiring in one place and micro-skills focused on LLM concerns.


---

# Issue #69: [maestro-logic] T3: Tool Catalog - comparar_candidato (Spec Comparison)

## Body

## Parent

#64 — Document Intelligence System: Deep Module, Subagent Architecture & Domain Knowledge

## What to build

- **`comparar_candidato_skill(candidate_id: int, criterios_atuais: Optional[dict[str, Any] | list[dict[str, Any]] | str] = None, contexto_maestro: Optional[str] = None)`** — a **micro-skill** (internal LLM prompt) that evaluates compatibility. Internally calls the `ler_documento` retrieval library for document access.
  - **CoT Evaluation Requirement:** It MUST evaluate the specs item by item explicitly (like a Chain-of-Thought) *before* determining the final score, to better structurally justify the grade.
  - It returns:
    1. A numeric compatibility score (0-100%).
    2. A "Usable Item Filter" list: explicitly flagging which items are valid for benchmarking and which must be discarded (e.g., "Item 1 merged scope → INVALID. Items 2-11 → VALID").
  This replaces the old `comparar_itens` and `avaliar_compatibilidade` stubs.

> **Architecture Note:** Under the new architecture, the Maestro calls micro-skills (like `comparar_candidato_skill`), NOT raw platform tools. This micro-skill uses the `ler_documento` Document Retrieval Library internally to access candidate documents, preventing context pollution.

### Why this exists

The orchestrator needs to evaluate how similar a candidate's items are to the TR specs. The old stubs were disconnected — this tool unifies comparison into a single cache-first tool.

### Cache-first design

This tool reads from `extracoes_json` (written by `extrair_tabela_de_precos` or `perguntar_ao_documento`). It does NOT re-download or re-extract PDFs. If `extracoes_json` is empty, return an error telling the orchestrator to extract first.

### Object classification → comparison strategy

The comparison strategy depends on the object type (from D5 table):

| Object Type | Comparison Strategy |
|---|---|
| Bem Simples | Compare item-by-item (independent items) |
| Serviço | Compare item-by-item (independent items) |
| Serviço DEMO | Compare item-by-item (independent items) |
| Serviço de Engenharia (simples) | SKIP — app not meant for SINAPI/EMOP standardized |
| Serviço de Engenharia (complexo) | Treat as Contratação Integrada (whole list) |
| Obra | SKIP — app not meant for SINAPI/EMOP standardized |
| Contratação Integrada | Look at WHOLE item list for similarity |

### Similarity spectrum (Contratação Integrada)

When comparing integrated contratações, use this 5-level scale:

- **90-100%** — Virtually identical specs, quantities, matching accessories, and matching pricing structures.
- **70-89%** — Minor differences (e.g., brand varies, minor accessory missing but core item and pricing structure match).
- **40-69%** — Incomplete accessory clusters (Contratação Integrada missing key subitems) or partial scope matches.
- **1-39%** — "False Similarity" traps. For example, the reference is an integrated service but the candidate is just raw supply ("Material Elétrico"). Or the textual descriptions match 90%, but the **Unit of Measure / Pricing Structure** is incompatible (e.g., "Locação Mensal" vs "Locação Diária", or "Preço Bomba" vs "Preço Distribuidor").
- **0%** — Different object type, completely incompatible metric, or candidate is priced "Por Lote" while reference is "Por Item".

### Benchmarking dimensions (ranked by importance)

**For Contratação Integrada:**
1. Item list similarity (most important)
2. Pricing structure
3. Qualificação técnica, modalidade, consórcio, subcontratação

**For Bens, Serviços, Serviço DEMO:**
1. Is the item as specced available? (dirigido? do similar contratações exist?)
2. Pricing structure / form of payment
3. Qualificação técnica, modalidade, etc.

### Pricing structure awareness

Pricing structures are NOT comparable across types (D8):
- **Locação:** mensal, franquia, franquia ilimitada
- **Aquisição:** preço bomba, preço distribuidor
- **Serviço:** por diária, por mensal, por único (mobilização)

A locação mensal price cannot be compared to an aquisição price. The tool must detect and flag this mismatch.

### Strict Homogenization Rule
- **DO NOT** homogenize prices automatically (e.g. dividing a 3m pipe by 3 or dividing monthly cleaning by m²).
- Services have fixed overheads (equipe, mobilização, supervisão) that do NOT scale linearly.
- For bens with different units/pack sizes, simply assign a lower similarity score and note the discrepancy. Never calculate or learn automatic conversion factors.

### Dirigido flag influence

If the extraction flagged the spec as dirigido (D6), this influences comparison:
- Low item availability is expected (the spec describes one specific product)
- The tool should NOT penalize low availability — it should report it as expected
- The orchestrator uses this signal when deciding whether to relax the spec

### `criterios_atuais` semantics

The `criterios_atuais` parameter is the orchestrator's evolving understanding of what matters — NOT the static `criterios_dict` from workspace creation. The orchestrator passes refined criteria as it learns (e.g., relaxed warranty requirements, adjusted SLA thresholds). If `None`, reads original workspace criteria.

### `contexto_maestro` semantics

The `contexto_maestro` parameter is a steering context from the orchestrator — e.g., "Focus on pricing, the user cares about cost above all" or "This is a benchmarking analysis, prioritize item list similarity." The comparison tool uses this to weight its scoring.

### Two-layer persistence

- `extracoes_json` — per-file raw extractions (written by `extrair_tabela_de_precos`)
- `analisar_profunda_json` — aggregated final analysis (written by this tool or `perguntar_ao_documento` deep mode)

This tool reads from `extracoes_json` and writes the comparison result to `analisar_profunda_json`.

## Acceptance criteria

- [ ] Tool registered on the platform with correct signature
- [ ] Reads cached extractions from `extracoes_json`
- [ ] Compares extracted items against `criterios_atuais`
- [ ] Returns score 0-100 with breakdown
- [ ] Handles independent items (Bem/Serviço) with item-by-item comparison
- [ ] Handles integrated (Contratação Integrada) with whole-list comparison
- [ ] Uses similarity spectrum (90%/70%/40%/20%/0%) for integrated contratações
- [ ] Detects pricing structure mismatches (locação vs aquisição)
- [ ] Respects dirigido flag (doesn't penalize low availability)
- [ ] Score >= 80% flagged as auto-approval candidate
- [ ] `contexto_maestro` influences scoring weights
- [ ] `comparar_itens` and `avaliar_compatibilidade` stubs deleted and references removed
- [ ] Tests verify cache-first behavior and score validation

## Blocked by

- Ticket 2 (extrair_tabela_de_precos — needs extractions in `extracoes_json` to compare)


## Comments

### Comment 1 by @gustavocardosomoreira (2026-08-13T02:17:28Z)

**Blocked by:** #68 (T2: extrair_dados_documento)


---

# Issue #58: [feature] Support ZIP extraction and binary format detection for PNCP files

## Body

## Blocked by
- Blocked by #70 (`ler_documento` provides the download and extraction pipeline)

## Problem Statement

Currently, the pipeline assumes all files downloaded from PNCP are PDFs. This causes severe issues when procurements upload ZIP files (e.g. bundling the Edital, TR, and spreadsheets together):

1. **Blind Extension:** `download_e_armazenar_arquivo()` saves the file with a fallback `.pdf` extension even if the binary is a ZIP file or another format.
2. **Extraction Failure:** `extrair_texto_pdf()` expects a valid PDF format. If it receives a ZIP saved as a `.pdf`, the extraction (via `pdfplumber`) will crash or fail entirely, yielding no text.
3. **No Batch Support:** The extraction pipeline only handles single PDFs, not archives of documents containing multiple procurement files.

## Expected Behavior

1. **Format Detection**: Detect the actual MIME type or magic bytes of the downloaded file. Do not blindly rely on or append `.pdf`.
2. **ZIP Extraction**: If a ZIP is detected, safely extract and flatten its contents. Register the extracted documents into the candidate's file list with appropriate `nome_arquivo` and `source_type` routing (ADR-002, ADR-005).
3. **Graceful Fallback**: If an extracted file cannot be text-extracted or is unsupported, mark as unreadable with `valores_encontrados=False` and explanatory log rather than crashing the pipeline.

## Implementation Details

1. **MIME Detection via Magic Bytes:**
   - Detect true file format using magic bytes / file signatures (e.g., `%PDF-` `0x25 0x50 0x44 0x46` for PDF, `PK\x03\x04` for ZIP) either using `python-magic` or manual header inspections to ensure cross-platform compatibility without heavy native dependency requirements.
   - Detect mislabeled extensions (e.g., ZIP saved with a `.pdf` extension) and correct/route accordingly.

2. **ZIP Extraction & Flattening:**
   - Unzip archives safely using Python's `zipfile` module.
   - Flatten directory hierarchies to avoid nested path issues.
   - Limit extraction depth (handle nested ZIPs up to max depth 2) and file count (cap at max 20 files per archive) to prevent zip-bomb / unbounded expansion.
   - Detect format/MIME type for each individual extracted file.

3. **File Routing & Metadata Registration:**
   - Route each extracted file with proper `source_type` and sanitized `nome_arquivo`.
   - Maintain linkage to parent archive / PNCP candidate context so downstream skills (`ler_documento`) can reference them seamlessly.

4. **Graceful Fallback & Error Handling:**
   - For password-protected, encrypted, or corrupted ZIPs, log a descriptive warning and return a structured extraction error without crashing.
   - Handle unsupported binary formats (images, audio) and tabular/office formats (DOCX, XLSX) gracefully (skip with warning or route to specialized parser if available).

## Affected Files
- `backend/app/services/ingestion.py` (`download_e_armazenar_arquivo`)
- `backend/app/services/pdf_extraction.py`
- `backend/app/services/zip_extraction.py` (or new helper module if appropriate)
- `backend/app/core/tools.py` (`ler_documento` integration)

## Edge Cases

- **Non-PDF files in ZIP:** ZIP contains spreadsheets (XLSX), Word documents (DOCX), images (PNG/JPG), or audio files. Pipeline must handle gracefully (skip unsupported files with clear logging).
- **Password-protected ZIPs:** Archive requires a password / is encrypted (`zipfile.BadZipFile` or `RuntimeError: File is encrypted`). Must return a clear, structured error.
- **Corrupted ZIPs:** Truncated download or invalid ZIP headers. Must catch extraction exceptions and return a clear error.
- **Nested ZIPs:** ZIP contains another ZIP. Recursively extract up to maximum recursion depth 2.
- **Archive bombing / Massive file count:** ZIP contains hundreds of files. Impose a hard ceiling (e.g., maximum 20 files per ZIP) and ignore/log remainder.
- **Wrong file extension:** File is downloaded with a `.pdf` extension or header from PNCP, but header signature is actually a ZIP (or vice versa). Detect real type by magic bytes and re-route.

## Test Plan

1. **Unit Tests for MIME Detection:**
   - Test detecting valid PDF (`%PDF-`), valid ZIP (`PK\x03\x04`), and unknown binaries.
   - Test detecting ZIP files renamed to `.pdf`.
2. **Unit Tests for ZIP Extraction:**
   - Test extraction of standard ZIP containing single and multiple PDFs.
   - Test nested ZIP extraction up to depth 2.
   - Test extraction limit enforcement (e.g. ZIP with 30 files extracts top 20 and logs warning).
   - Test password-protected ZIP error handling.
   - Test corrupted ZIP error handling.
   - Test ZIP containing mixed files (PDF, DOCX, XLSX, images).
3. **Integration Tests with Pipeline:**
   - Test end-to-end download + extraction + routing in `download_e_armazenar_arquivo` / `ler_documento`.

## Acceptance Criteria

- [ ] MIME type detected from magic bytes, not file extension
- [ ] ZIP files extracted and contents flattened
- [ ] Each extracted file gets proper `source_type` routing
- [ ] Non-PDF files in ZIP handled gracefully (skip or convert)
- [ ] Password-protected ZIPs return clear error
- [ ] Corrupted ZIPs return clear error
- [ ] Nested ZIPs handled (max depth 2)
- [ ] Extraction limit (max 20 files per ZIP)
- [ ] Wrong-extension files detected and re-routed
- [ ] Existing tests pass
- [ ] New tests for all edge cases


*(No comments)*


---

# Issue #53: [ui-features] T8: Chain-of-Thought / Reasoning Content Accordion Display

## Body

## Parent

#64 — Document Intelligence System

## What to build

Render Chain-of-Thought (CoT) reasoning content from the agent and subagents in collapsible accordion UI components. The agent's thought process is streamed via SSE `thought` events (from #52) and displayed in expandable accordions with markdown support, source citations, and subagent attribution.

### Why this exists

The agent's reasoning is valuable for transparency and debugging, but it's noisy if shown inline. Accordions let users drill into reasoning when they want to understand *why* the agent made a decision, without cluttering the main chat flow.

### Architecture

```
SSE stream (from #52)
    ↓
thought event: {subagent: "42", text: "Reading ata__101..."}
    ↓
React state: thoughts[]
    ↓
<ReasoningAccordion>
  <summary>Agent reasoning (3 thoughts)</summary>
  <content>
    <Thought subagent="42">Reading ata__101...</Thought>
    <Thought subagent="42">Found 3 items with prices...</Thought>
    <Thought>Comparing with TR specs...</Thought>
  </content>
</ReasoningAccordion>
```

### Component design

**`ReasoningAccordion.jsx`** [NEW]:
```jsx
function ReasoningAccordion({ thoughts, subagentId }) {
  // Groups thoughts by subagent
  // Renders collapsible accordion with markdown
  // Shows subagent avatar/name for attribution
  // Default: collapsed (user clicks to expand)
  // Auto-scrolls to latest thought when expanded
}
```

**`ThoughtBubble.jsx`** [NEW]:
```jsx
function ThoughtBubble({ thought }) {
  // Renders single thought with:
  // - Timestamp (relative: "2s ago")
  // - Subagent attribution (if from subagent)
  // - Markdown content (for formatted reasoning)
  // - Source citations (page numbers, file names)
  // - Tool call context (if thought is about a tool)
}
```

### Markdown rendering

Thoughts may contain markdown (from LLM output):
- **Bold** for emphasis
- `Code` for file paths and technical terms
- > Blockquotes for document citations
- Lists for structured reasoning
- Tables for comparison data

Use `react-markdown` with `remark-gfm` for GitHub Flavored Markdown.

### Source citations

Thoughts may reference specific documents:
- `[edital.pdf, p.12]` → clickable link that opens PDF at page 12
- `[ata__101]` → clickable link that shows the ata file
- Citations rendered as `<CitationBadge>` components

### Subagent grouping

When deep mode spawns subagents, their thoughts are grouped:

```
▼ Agent reasoning (5 thoughts)
  ▼ [analyst_42] (3 thoughts)
    • Reading ata__101...
    • Found 3 items with prices
    • Cross-referencing with edital
  ▼ [analyst_43] (2 thoughts)
    • Reading contrato__5...
    • No prices found in this file
```

### Real-time updates

- New thoughts append to the accordion (not replace)
- Accordion auto-scrolls to bottom when expanded
- Badge shows unread count when collapsed
- "New thoughts" indicator when accordion is collapsed and new thoughts arrive

### Performance considerations

- Thoughts are virtualized (react-window) for long reasoning chains (>50 thoughts)
- Markdown rendering is lazy (only when accordion is expanded)
- Subagent thoughts are debounced (batch updates every 500ms)

## Edge cases

| Scenario | Behavior |
|----------|----------|
| No thoughts yet | Accordion hidden (not shown with empty state) |
| Single thought | Accordion shown, collapsed by default |
| Very long thought (>1000 chars) | Truncated with "show more" link |
| Markdown with images | Images rendered inline (from PDF screenshots) |
| Markdown with tables | Tables rendered with horizontal scroll |
| Subagent fails mid-thought | Error thought shown with retry option |
| Rapid thought stream (>10/s) | Debounced to 500ms batches |
| Browser tab backgrounded | Thoughts queue, render on tab focus |
| Mobile viewport | Accordion full-width, thoughts stack vertically |
| Dark mode | Markdown respects theme (no hardcoded colors) |

## Acceptance criteria

- [ ] `ReasoningAccordion.jsx` component created with collapsible behavior
- [ ] `ThoughtBubble.jsx` component created with markdown rendering
- [ ] Thoughts from SSE `thought` events rendered in real-time
- [ ] Subagent thoughts grouped by `subagent_id`
- [ ] Default state: collapsed (user clicks to expand)
- [ ] Unread count badge shown when collapsed
- [ ] Auto-scroll to latest thought when expanded
- [ ] Markdown rendering with `react-markdown` + `remark-gfm`
- [ ] Source citations rendered as clickable badges
- [ ] Virtualized rendering for >50 thoughts
- [ ] Debounced updates for rapid thought stream
- [ ] Mobile-responsive layout
- [ ] Dark mode support
- [ ] Error thoughts rendered with retry option
- [ ] Existing tests pass
- [ ] New tests for: accordion toggle, thought rendering, subagent grouping, markdown parsing, citation links

## Blocked by

- #52 (SSE Token Streaming — provides the `thought` event stream)

## Files to modify

| File | Change |
|------|--------|
| `frontend/src/components/ReasoningAccordion.jsx` [NEW] | Collapsible accordion for agent reasoning |
| `frontend/src/components/ThoughtBubble.jsx` [NEW] | Individual thought with markdown + citations |
| `frontend/src/components/CitationBadge.jsx` [NEW] | Clickable source citation badge |
| `frontend/src/components/AgentChatWindow.jsx` | Integrate `ReasoningAccordion` into chat flow |
| `frontend/src/components/DeepAnalysisView.jsx` | Add reasoning section for deep mode |
| `frontend/package.json` | Add `react-markdown`, `remark-gfm` dependencies |


*(No comments)*


---

# Issue #52: [ui-features] T7: SSE Token Streaming for Agent Chat & Card Accordions

## Body

## Parent

#64 — Document Intelligence System

## What to build

Enable Server-Sent Events (SSE) token-by-token streaming for the agent chat and candidate card analysis accordions. Instead of waiting for full LLM completion, the UI updates in real-time as tokens arrive.

### Why this exists

The current implementation waits for the full LLM response before rendering. For deep analysis (which can take 30-60 seconds per candidate), this creates a poor user experience. SSE streaming shows progress in real-time, keeping the user informed and engaged.

### Architecture

```
Backend (FastAPI)                    Frontend (React)
─────────────────                    ────────────────
LLM generates tokens                 
    ↓                                
EventSourceResponse                  
    ↓ SSE stream                     
event: token                         
data: {"text": "..."}         →      EventSource.onmessage
                                     ↓
event: thought                       parse event type
data: {"subagent": "42",     →      ↓
       "text": "Reading..."}         update React state
                                     ↓
event: tool_call                     re-render UI
data: {"name": "...",        →      
       "args": {...}}                

event: tool_result                   
data: {"name": "...",        →      
       "result": {...}}              
```

### Event types

```typescript
// backend/app/api/endpoints/deep_analysis.py
enum AgentEventType {
  TOKEN = "token",           // LLM text token (streaming)
  THOUGHT = "thought",       // Agent reasoning (CoT)
  TOOL_CALL = "tool_call",   // Tool invocation
  TOOL_RESULT = "tool_result", // Tool response
  CHECKPOINT = "checkpoint", // HITL checkpoint
  MESSAGE = "message",       // Complete message
  ARTIFACT = "artifact",     // Generated artifact
  ERROR = "error",           // Error event
}

interface AgentEvent {
  type: AgentEventType;
  workspace_id: string;
  candidate_id?: number;     // Present for candidate-specific events
  subagent_id?: string;      // Present for subagent events
  data: Record<string, any>; // Event-specific payload
}
```

### Frontend implementation

**`AgentChatWindow.jsx`** — existing component, needs SSE integration:
- Replace HTTP fetch with `EventSource` or `fetch` + `ReadableStream`
- Parse SSE events and update message state incrementally
- Render `<Reasoning>` accordions for `thought` events
- Render tool call/result pairs inline

**`CandidateCard.jsx`** — existing component, needs accordion updates:
- Listen for `maestro:item_extraido` events
- Update extraction accordion in real-time as items arrive
- Show progress indicator during analysis

**`api.js`** — service layer, needs SSE client:
- `createSSEStream(url, onEvent, onError)` — reusable SSE connection
- Handle reconnection on connection drop
- Handle auth tokens in SSE headers (query param or cookie)

### Backend implementation

**`deep_analysis.py`** — new endpoint:
- `GET /api/workspace/{id}/stream` — SSE stream for workspace events
- `GET /api/workspace/{id}/candidato/{candidate_id}/stream` — SSE stream for candidate events
- Uses `EventSourceResponse` from `sse-starlette`
- Wraps LLM calls with token callback for streaming

### Reconnection strategy

- Client auto-reconnects on connection drop (EventSource native behavior)
- Server sends `retry: 5000` field to set reconnect interval
- Last event ID tracked for resuming from where it left off
- Server keeps last 100 events in memory for replay

### Auth for SSE

SSE connections can't set custom headers. Options:
- **Option A:** Pass token as query param (`?token=...`)
- **Option B:** Use cookies (set on initial HTTP request)
- **Recommended:** Option B (more secure, no token in URL)

## Edge cases

| Scenario | Behavior |
|----------|----------|
| Connection drops mid-stream | Client auto-reconnects, server replays from last event ID |
| LLM generates very long response | Tokens stream continuously, no buffering |
| Multiple candidates analyzed in parallel | Events tagged with `candidate_id` for correct routing |
| Subagent spawns during analysis | `thought` events tagged with `subagent_id` |
| Browser tab in background | SSE keeps connection alive, events queued |
| Auth token expires during stream | Server sends `error` event, client re-authenticates |
| Rate limiting | Server sends `retry` field with backoff interval |
| No SSE support in browser | Fallback to polling (check every 2s) |
| Large tool result (>10KB) | Chunk into multiple `tool_result` events |
| HITL checkpoint during stream | `checkpoint` event pauses LLM, waits for user input |

## Acceptance criteria

- [ ] SSE endpoint registered in FastAPI (`GET /api/workspace/{id}/stream`)
- [ ] `AgentEvent` type system with all 8 event types
- [ ] `AgentChatWindow.jsx` renders tokens incrementally as they arrive
- [ ] `thought` events render in `<Reasoning>` accordion with subagent attribution
- [ ] `tool_call` and `tool_result` events render inline in chat
- [ ] `checkpoint` events pause stream and show HITL dialog
- [ ] `error` events render with retry option
- [ ] `CandidateCard.jsx` extraction accordion updates in real-time
- [ ] Client auto-reconnects on connection drop
- [ ] Last event ID tracking for stream resumption
- [ ] Auth handled via cookies (no token in URL)
- [ ] Fallback to polling for browsers without SSE support
- [ ] Events correctly routed by `candidate_id` and `subagent_id`
- [ ] Existing tests pass
- [ ] New tests for: SSE endpoint, event parsing, reconnection, auth, multi-candidate routing

## Blocked by

- #50 (HITL Análise Maestro — provides the analysis flow to stream)

## Files to modify

| File | Change |
|------|--------|
| `backend/app/api/endpoints/deep_analysis.py` | Add SSE endpoints with `EventSourceResponse` |
| `backend/app/api/events.py` [NEW] | `AgentEvent` type system and serialization |
| `frontend/src/services/api.js` | Add `createSSEStream` client with reconnection |
| `frontend/src/components/AgentChatWindow.jsx` | Replace HTTP fetch with SSE, render incremental tokens |
| `frontend/src/components/CandidateCard.jsx` | Add real-time accordion updates via SSE |
| `frontend/src/hooks/useSSE.js` [NEW] | Reusable SSE hook with auto-reconnect |


*(No comments)*


---

# Issue #75: [maestro-logic] T11: PNCP Quick Discard

## Body

## Parent

#64 — Document Intelligence System: Deep Module, Subagent Architecture & Domain Knowledge

## What to build

PNCP quick discard: the orchestrator can reject a contratação based on PNCP metadata alone, without opening documents. This saves analysis time by skipping obviously irrelevant candidates early.

### Why this exists

`perguntar_ao_documento` is expensive — it downloads PDFs, extracts text, calls the LLM. For candidates that are clearly irrelevant, this is wasted effort. Quick discard catches these early.

### Two signals for discard

**1. Object description clearly different domain:**
- PNCP search results include a `description` field
- If it's obviously unrelated (e.g., "Medicamentos hospitalares" when searching for "estufa agrícola"), skip
- The orchestrator uses the object classification system (Ticket 4) to assess domain match

**2. Item list descriptions clearly unrelated:**
- PNCP sometimes includes item list descriptions in search results
- If the item list is well-defined enough to assess similarity without opening the document, use it for early assessment
- Example: PNCP shows "Item 1: Notebook Dell Latitude 5540" when searching for "estufa agrícola" → clearly unrelated

### Confidence threshold

Discard decisions must be HIGH CONFIDENCE. The orchestrator should only discard when it's SURE the candidate is irrelevant. If there's any doubt, it should open the document.

**Rule of thumb:** If the object description or item list contains terms from a completely different domain (medical, IT, automotive when searching for agricultural), discard. If the terms are ambiguous or related, open the document.

### Relationship to object classification

Quick discard uses the same classification framework as Ticket 4:
- If the candidate's object type is Obra or Serviço de Engenharia simples (SINAPI/EMOP), and the TR is for Bens/Serviços, discard
- If the candidate's domain is clearly different (e.g., "medicamentos" vs "estufas"), discard
- If the candidate's object type matches but items differ, open the document to assess

1. Orchestrator fetches `candidate.itens_pncp` from DB.
2. Formats a minimal prompt for `gpt-4o-mini`: "Here is the target scope. Here is a list of items this candidate sold. Can you immediately determine if this is a 0% match? (e.g. searching for 'Notebooks', items are 'Papel Higiênico' and 'Sabonete')."
3. If `gpt-4o-mini` returns `{"discard": true, "reason": "different domain"}`, orchestrator skips downloading PDFs entirely.

**Hard Exceptions (DO NOT DISCARD):**
- **The "Non-Descript Item" Exception:** If the PNCP listing has only one item with a "non-descript name" (e.g., "Serviço"), you CANNOT trust the metadata to discard it. The document *must* be opened and read.
- **The "Engineering Vocabulary" Trap:** Terms like "serviço técnico especializado", "manutenção de ar condicionado", and "troca de portas" often trigger deep extraction unnecessarily or get discarded wrongly. These specific vocabulary terms must route explicitly to the SINAPI/EMOP standardized discard pile or be read fully if they match the user's specific non-standard target.

### Relationship to hit-rate

Discarded candidates affect the hit-rate calculation. If too many candidates are discarded, this is itself a signal:
- "15 of 20 candidates were discarded — the search may be too broad"
- "All candidates in this domain are irrelevant — consider changing search terms"

The orchestrator should report discard patterns in HITL aggregate analysis (Ticket 7).

### Logging discard decisions

Discard decisions should be logged/auditable:
- Why was this candidate discarded? (object description mismatch, item list mismatch)
- What confidence level? (high, medium)
- This information feeds into HITL reporting

### False positive handling

If a candidate is wrongly discarded:
- The user can manually override by requesting full analysis
- The orchestrator logs the override for learning
- Future similar candidates are not discarded

### `domain:nativeLLMFileFiltering` connection

Quick discard is related to the pattern where the agent receives all files annotated with `tipo_documento_nome` and makes prioritization decisions natively. Quick discard is a higher-level filter (before file-level decisions).

### `domain:documentPriority` connection

Document priority classification (SHORT_PDF, FULL_PDF, SKIP) affects whether to discard or analyze:
- SKIP documents (Outros, Termo de Apostilamento) → always discard
- SHORT_PDF documents (Atas, Contratos) → always analyze
- FULL_PDF documents (Editais, TRs) → analyze if metadata passes quick discard

### `domain:buscarPncp` relationship

Quick discard happens after `buscar_pncp` returns search results but before `perguntar_ao_documento` is called. It's a filter between search and analysis.

### PNCP item list availability

PNCP sometimes includes item list descriptions in the search API response. This is not always available — the orchestrator should check if item list data exists before attempting quick discard based on items.

## Acceptance criteria

- [ ] Orchestrator checks PNCP metadata before calling `perguntar_ao_documento`
- [ ] Skip candidates with clearly unrelated object descriptions
- [ ] Use PNCP item list descriptions for early similarity assessment when available
- [ ] If metadata is ambiguous, fall back to full document analysis
- [ ] No new platform tool — this is orchestrator-level logic
- [ ] Discard decisions logged with reason and confidence level
- [ ] Discarded candidates affect hit-rate calculation
- [ ] User can override discard decisions
- [ ] False positive handling implemented (override + logging)
- [ ] Uses object classification framework from Ticket 4
- [ ] Documented in skill prompts as a decision pattern

## Blocked by

- Ticket 4 (Domain Knowledge — needs object classification for domain matching)


## Comments

### Comment 1 by @gustavocardosomoreira (2026-08-13T02:18:30Z)

**Blocked by:** #66 (T4: Domain Knowledge)


---

# Issue #70: [maestro-logic] T5: ler_documento Quick Mode (Extraction + Q&A)

## Body

# ler_documento Quick Mode

## Summary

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

- **`full_context`** — Passes full PDF text to LLM (THIS TICKET)
- **`rag`** — Chunk + embed + retrieve relevant sections (FUTURE)
- **`notebooklm`** — Upload PDF + grounded Q&A (FUTURE)

## Key rules

- `ler_documento` is a **platform tool** in `tools.py` — micro-skills call it via tool harness
- Enrichment cache (`arquivos_json`, `atas_json`, `contratos_json`) is lazily fetched if empty
- Structural verification is mandatory — catches empty/corrupt PDFs before Phase 2
- Raw text persisted to `storage/downloads/{ncp}/extracted/{file_id}.txt`
- Future strategies receive `DocumentBundle` and must NOT re-download

## Changes

- `tools.py` — Replace `ler_documento` stub; add `DocumentBundle`, strategy dispatch, `_verificar_estrutura_pdf`
- `ingestion.py` — Add `source_type` param to `download_e_armazenar_arquivo`

## Full spec

See [`docs/architecture/ler_documento_spec.md`](../docs/architecture/ler_documento_spec.md) for the complete implementation spec including edge cases, acceptance criteria, and future strategy contracts.

## Acceptance criteria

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


## Comments

### Comment 1 by @gustavocardosomoreira (2026-08-13T02:17:36Z)

**Blocked by:** #65 (T1: Evidence Verification Helper), #68 (T2: extrair_dados_documento)

### Comment 2 by @gustavocardosomoreira (2026-08-15T02:30:14Z)

**Architectural correction (2026-08-14):** Micro-skills must NOT call `IngestionService`/`PNCPClient` directly. All document retrieval (download, caching, text extraction, persistence) is owned by the `ler_documento` Document Retrieval Library. Micro-skills call `ler_documento(candidate_id, arquivo=...)` and receive `{pdf_text, filepath, source_type}`. This keeps download wiring in one place and micro-skills focused on LLM concerns.

### Comment 3 by @gustavocardosomoreira (2026-08-15T02:35:41Z)

**Architectural update (2026-08-14):** Added _verificar_evidencia as a **mandatory step** in the ler_documento pipeline. The flow is now: get → extract text → **verify** → persist → return. Two verification layers: (1) structural verification in ler_documento (is PDF text extractable, non-empty, not corrupted) and (2) semantic verification in micro-skills (evidence quotes against source text). Both mandatory.

### Comment 4 by @gustavocardosomoreira (2026-08-15T03:40:42Z)

**Forward-compatibility update (2026-08-15):** Restructured `ler_documento` as a **two-phase pipeline** to support future RAG and NotebookLM strategies.

**Phase 1 (Get)** — shared by ALL strategies:
- Parse composite file ID → resolve candidate → lazy enrichment fetch → download PDF → extract text → structural verify → persist to disk → build `DocumentBundle`

**Phase 2 (Query)** — strategy dispatch:
- `full_context` → LLM with full text (IMPLEMENTED NOW)
- `rag` → chunk + embed + retrieve relevant sections (PLACEHOLDER)
- `notebooklm` → upload PDF + grounded Q&A (PLACEHOLDER)

**Key invariant:** All strategies return the **same payload shape**. Callers (micro-skills) don't know or care which strategy ran. RAG and NotebookLM plug into `_dispatch_strategy` without changing the interface.

**`DocumentBundle`** is the seam between phases — a dataclass containing everything any strategy needs (texto, file_path, candidate, etc.). Strategies never re-download or re-extract.

**`auto` resolution:** Small docs (<=20 pages) → `full_context`. Large docs (>20 pages) → `full_context` until RAG is available, then switches to `rag` automatically.



---

# Issue #74: [maestro-logic] T10: Cross-Candidate Comparison

## Body

## Parent

#64 — Document Intelligence System: Deep Module, Subagent Architecture & Domain Knowledge

## What to build

Cross-candidate comparison: the ability to compare specs between two candidates the user has already analyzed. Uses cached extractions (`extracoes_json`) — no re-extraction needed.

### Why this exists

The user may want to compare two promising candidates side-by-side. For example: "These two contractors have similar item lists, but which one has better pricing?" This enables benchmarking use cases.

### Two paths

**Quick path:** `comparar_candidato` already supports this — pass candidate A's extractions as "criteria" to compare against candidate B's extractions. This is a cache-first operation.

**Deep path:** The orchestrator can spawn a cross-examiner subagent that receives extractions from both candidates and does a deeper analysis:
- "These two contractors have different pricing structures but similar SLAs"
- "Candidate A has better warranty terms but Candidate B has lower prices"
- "The item lists are 70% similar — same frentes with most items"

### Scoring mechanism

Cross-candidate comparison reuses the same `similaridadeScore` (0-100) from `comparar_candidato`. The score represents how similar the two candidates are to each other, using the same similarity spectrum:
- 90% — Same "frentes de serviço" with same items
- 70% — Same "frentes" with most items, some missing/merged
- 40% — Same "frentes" with different services
- 20% — Related domain but different object type
- 0% — Completely different domain

### Object classification affects comparison

Different object types need different comparison strategies:
- **Bem/Serviço:** Compare item-by-item (independent items)
- **Contratação Integrada:** Compare whole item list (integrated)
- **Obra/Serviço de Engenharia simples:** SKIP (SINAPI/EMOP standardized)

The comparison must respect the object type of both candidates.

### Pricing structure awareness

Pricing structures are NOT comparable across types (D8):
- Locação mensal ≠ aquisição
- Franquia ≠ ilimitada
- The comparison must detect and flag pricing structure mismatches

### Cross-examiner subagent architecture

The cross-examiner subagent is a variant of the T8 subagent:
- Receives extractions from BOTH candidates (not just one)
- Uses the same micro-skill prompts
- Produces a side-by-side comparison

Parameters:
- `candidato_a_extractions`: from `extracoes_json` of candidate A
- `candidato_b_extractions`: from `extracoes_json` of candidate B
- `criterios_atuais`: the original TR specs (for context)
- `contexto_maestro`: steering context (e.g., "Focus on pricing comparison")

### Return shape

Analogous to D12 but for two candidates:
```python
{
    "candidato_a": {"especificacoes": [...], "score": 85},
    "candidato_b": {"especificacoes": [...], "score": 72},
    "comparacao": {
        "similaridade": 70,  # 70% similar
        "diferencas": [...],
        "vantagens_a": [...],
        "vantagens_b": [...]
    },
    "subagent_id": "cross_examiner_42",
    "status": "sucesso"
}
```

### Two-layer persistence

Both candidates' extractions are read from `extracoes_json`. The cross-candidate comparison result is NOT persisted (it's a transient analysis).

### Benchmarking boundary

The spec says "Benchmarking mode implementation — future feature." Cross-candidate comparison is a benchmarking capability, but it's a building block, not the full benchmarking workflow. This ticket implements the comparison tool; the full benchmarking workflow is out of scope.

## Acceptance criteria

- [ ] `comparar_candidato` accepts another candidate's extractions as `criterios_atuais`
- [ ] Cross-candidate comparison uses cached extractions (no re-download)
- [ ] Orchestrator can spawn cross-examiner subagent for deep comparison
- [ ] Cross-examiner subagent receives extractions from both candidates
- [ ] Returns side-by-side comparison (items, prices, specs, scores)
- [ ] Uses similarity spectrum (90%/70%/40%/20%/0%) for comparison
- [ ] Respects object classification (independent vs integrated)
- [ ] Detects pricing structure mismatches
- [ ] Works with both independent items and integrated contratações
- [ ] Cross-examiner subagent uses same micro-skill prompts as T8

## Blocked by

- Ticket 3 (comparar_candidato — comparison tool must exist)
- Ticket 8 (Subagent Architecture — for deep cross-candidate comparison)


## Comments

### Comment 1 by @gustavocardosomoreira (2026-08-13T02:18:23Z)

**Blocked by:** #69 (T3: comparar_candidato), #72 (T8: Subagent Architecture)


---

# Issue #73: [maestro-logic] T9: Deep Mode SSE Streaming

## Body

## Parent

#64 — Document Intelligence System: Deep Module, Subagent Architecture & Domain Knowledge

## What to build

SSE streaming for deep mode subagent thoughts. Subagent reasoning streams through the main SSE pipe as `thought` events with a `subagent` field. The frontend renders these in a `<Reasoning>` accordion (existing UI component from Issue #53).

### Why this exists

Deep mode subagents think for a long time — reading files, iterating between micro-skills, cross-referencing. Without streaming, the user sees nothing until the subagent finishes. SSE streaming shows the subagent's reasoning in real-time.

### SSE event format

```
SSE: tool_call {name: "perguntar_ao_documento", args: {candidate_id: 42, profundidade: "deep"}}
SSE: thought {subagent: "analyst_42", text: "Reading ata__101..."}
SSE: thought {subagent: "analyst_42", text: "Found 3 items, verifying prices..."}
SSE: thought {subagent: "analyst_42", text: "Cross-referencing with edital..."}
SSE: tool_result {especificacoes: [...], ...}
```

The `subagent` field distinguishes subagent thoughts from orchestrator thoughts. The `subagent` field contains the subagent conversation ID.

### Both paths must stream

- **Deep + Local:** SDK subagent streams events through the AGY SDK communication protocol
- **Deep + NotebookLM:** NotebookLM API response streams through the existing SSE infrastructure

Both paths emit the same `thought` events with `subagent` field. The frontend doesn't need to know which path is active.

### Error/failure streaming

If the subagent fails mid-stream:
- Emit a `thought` event with error message: `{"subagent": "analyst_42", "text": "Error: PDF download failed for arquivo__3"}`
- Emit a `tool_result` with error status
- The frontend renders the error in the accordion

### Frontend data contract

The frontend uses `ReasoningPart` and `useReasoning.ts` (from Issue #53). The data contract:
- `thought` events are appended to the reasoning list
- Each thought has `subagent` field (conversation ID) and `text` field
- The accordion groups thoughts by subagent conversation ID
- User can expand/collapse each subagent's reasoning

### No new infrastructure

Reuses existing:
- SSE pipe (from Issue #52)
- `ReasoningPart` component (from Issue #53)
- `useReasoning.ts` hook (from Issue #53)

## Acceptance criteria

- [ ] Subagent `thought` events appear in main SSE pipe with `subagent` field
- [ ] `subagent` field contains subagent conversation ID
- [ ] Frontend renders subagent thoughts in `<Reasoning>` accordion (existing UI)
- [ ] No new SSE infrastructure — reuses existing
- [ ] Works with both local and NotebookLM subagent paths
- [ ] Subagent thoughts are distinguishable from orchestrator thoughts
- [ ] Error events stream correctly when subagent fails
- [ ] Frontend groups thoughts by subagent conversation ID
- [ ] **UI Accordion Updates:** When an item is extracted, emit an event so the frontend "item specs accordion" (below the contratação) updates in real-time, *before* the final orchestrator report.
- [ ] **Markdown Citations:** Ensure the LLM generates markdown citations (e.g., `[Page 5]`) that map to the `pdf_path` so the frontend knows exactly where to render the hover miniature.

## Blocked by

- Ticket 8 (Subagent Architecture — needs spawned subagent to stream)
- Issue #52 (SSE Token Streaming — SSE infrastructure must exist)
- Issue #53 (CoT Accordion — frontend must render reasoning)


## Comments

### Comment 1 by @gustavocardosomoreira (2026-08-13T02:18:12Z)

**Blocked by:** #72 (T8: Subagent Architecture), #52 (SSE Token Streaming - SSE infrastructure must exist)


---
