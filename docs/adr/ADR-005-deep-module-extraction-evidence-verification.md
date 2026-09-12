# ADR-005: Deep Module Extraction & Evidence Verification with Fuzzy Matching

## Context

The Maestro AI needs reliable, structured data (items, quantities, units, prices, specs) to evaluate candidate contratações and generate Art. 23 reports. A naive approach would have the Maestro receive raw `pdf_text` (100K+ characters) and orchestrate extraction itself. This exhausts the LLM's context window, causes severe attention drift, and provides no protection against hallucinations.

Furthermore, raw PDF extractions and OCR text frequently suffer from minor whitespace artifacts, hyphens, line breaks, and column shifts, causing naive exact substring checks to fail.

## Decision

Document extraction is encapsulated inside deep modules (`extrair_tabela_de_precos`, `ler_documento`):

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
   - Extractions may retain a compatibility cache on `WorkspaceCandidate.extracoes_json`, but the auditable price path persists only verified item/lot facts in `PriceObservation` with source identity, citation, basis, and discovery revision.
   - Raw extracted text is saved to disk under `storage/downloads/{ncp}/extracted/{file_id}.txt`; it remains an internal source for verification and is not copied into the public activity projection.

## Consequences

- The Maestro may use bounded `ler_documento` retrieval when the question can be answered without importing a large source suite into its working context. Broad, multi-file, or context-risking analysis is delegated to an appropriate child trajectory. Routing is adaptive to the question and bounded by application policy; document length may be a useful heuristic, but it is not a user-facing analysis mode or an unconditional one-child-per-file rule. `ler_documento(full_context)` returns bounded grounded text to the extraction boundary; the compatibility `resposta` marker is not a model answer. Raw text is not emitted through public activity events, and all extractions must pass through the programmatic `_verificar_evidencia` tool.
- Hallucinated or non-verifiable quotes are caught immediately before database persistence and flagged with `motivo_falha`.
- The frontend UI can reliably display hover miniatures and link directly to underlying OS PDF files using `pdf_path` and `pagina`.
