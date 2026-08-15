# ADR-005: Deep Module Extraction & Evidence Verification with Fuzzy Matching

## Context

The Maestro AI needs reliable, structured data (items, quantities, units, prices, specs) to evaluate candidate contratações and generate Art. 23 reports. A naive approach would have the Maestro receive raw `pdf_text` (100K+ characters) and orchestrate extraction itself. This exhausts the LLM's context window, causes severe attention drift, and provides no protection against hallucinations.

Furthermore, raw PDF extractions and OCR text frequently suffer from minor whitespace artifacts, hyphens, line breaks, and column shifts, causing naive exact substring checks to fail.

## Decision

Document extraction is encapsulated inside deep modules (`extrair_tabela_de_precos`, `perguntar_ao_documento`):

1. **Structured Extraction with Schema Enforcement**:
   - Extraction uses `RouterLLM.with_structured_output(ExtracaoDocumento)` with a Pydantic schema and prompt-based JSON fallback.
   - Each extracted item (`ItemExtraido`) must provide a verbatim `evidence_quote` alongside standard metadata (`descricao`, `quantidade`, `unidade`, `valor_unitario`, `valor_total`, `modo_adjudicacao`, `estrutura_preco`, `perfil_equipe`).

2. **Programmatic Verification with RapidFuzz (`_verificar_evidencia`)**:
   - Verification is purely programmatic and deterministic (zero extra LLM calls).
   - Attempts exact normalized substring matching first.
   - If exact match fails, applies a sliding-window fuzzy search across page texts using **RapidFuzz** (`token_set_ratio >= 85%` or `partial_ratio >= 85%`).
   - If verification fails, populates `verificado=False` and `motivo_falha` (e.g. `"Valor R$ 1.200,00 não localizado no texto do documento"`).

3. **Rich UI Tracking & OS File Linking**:
   - The extraction populates `pagina` (1-indexed page where evidence was found), `pdf_path` (absolute local storage path so the UI can open the document or render a miniature), and `context_area` (~200–300 chars surrounding text block for hover tooltips).

4. **Persistence & Caching**:
   - Extractions are cached on `WorkspaceCandidate.extracoes_json` with timestamp `extracoes_fetched_at`.
   - Raw extracted text is saved to disk under `storage/downloads/{ncp}/extracted/{file_id}.txt` to prevent context pollution.

## Consequences

- The Maestro is permitted to use `ler_documento` (via its Micro-Skills) **only** for short documents (Fast Path). For large, multi-file analyses (e.g., Editais), the Maestro is strictly required to delegate to `iniciar_analise_profunda_subagente` (Deep Path) to preserve its context window. All text fetching must pass through `ler_documento`'s Document Retrieval Library (RAG/NotebookLM) to prevent raw text pollution. All extractions must pass through the programmatic `_verificar_evidencia` tool.
- Hallucinated or non-verifiable quotes are caught immediately before database persistence and flagged with `motivo_falha`.
- The frontend UI can reliably display hover miniatures and link directly to underlying OS PDF files using `pdf_path` and `pagina`.
