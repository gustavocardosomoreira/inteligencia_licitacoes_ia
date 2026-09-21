# ADR-005: Deep Module Extraction & Evidence Verification Boundary

## Context

The Maestro AI needs reliable, structured data (items, quantities, units, prices, specs) to evaluate candidate contratações and generate Art. 23 reports. A naive approach would have the Maestro receive raw `pdf_text` (100K+ characters) and orchestrate extraction itself. This exhausts the LLM's context window, causes severe attention drift, and provides no protection against hallucinations.

Furthermore, raw PDF extractions and OCR text may contain whitespace artifacts, hyphens, line breaks, column shifts, or formatting differences. The project does not yet have eval evidence showing which verification strategy gives the right tradeoff between false acceptance and false rejection.

## Decision

Document extraction is encapsulated inside deep modules (`extrair_tabela_de_precos`, `ler_documento`):

1. **Structured Extraction with Schema Enforcement**:
   - Extraction uses `RouterLLM.with_structured_output(ExtracaoDocumento)` with a Pydantic schema and prompt-based JSON fallback.
   - Each extracted item (`ItemExtraido`) must provide a verbatim `evidence_quote` alongside standard metadata (`descricao`, `quantidade`, `unidade`, `valor_unitario`, `valor_total`, `modo_adjudicacao`, `estrutura_preco`, `perfil_equipe`).

2. **Replaceable Evidence Verification Boundary (`_verificar_evidencia`)**:
   - Extraction and price-transformation callers depend on one verification seam rather than embedding matching heuristics.
   - The current runtime implementation is deliberately a permissive placeholder: it returns `verified=true` for every quote while #167 measures whether a stricter verifier is needed.
   - Normalized exact matching is retained only as a best-effort page locator so existing provenance remains useful when the quote is trivially found.
   - #167 owns the eval-driven decision about exact matching, fuzzy/search heuristics, or an optional bounded lightweight-model recovery step. The implementation must remain replaceable behind the same seam.

3. **Rich UI Tracking & OS File Linking**:
   - The extraction populates `pagina` (1-indexed page where evidence was found), `pdf_path` (absolute local storage path so the UI can open the document or render a miniature), and `context_area` (~200–300 chars surrounding text block for hover tooltips).

4. **Persistence & Caching**:
   - Extractions may retain a compatibility cache on `WorkspaceCandidate.extracoes_json`. The auditable price path persists item/lot facts in `PriceObservation` with source identity, citation, basis, discovery revision, and the verification state produced by the shared boundary.
   - Raw extracted text is saved to disk under `storage/downloads/{ncp}/extracted/{file_id}.txt`; it remains an internal source for verification and is not copied into the public activity projection.

## Consequences

- The Maestro may use bounded `ler_documento` retrieval when the question can be answered without importing a large source suite into its working context. Broad, multi-file, or context-risking analysis is delegated to an appropriate child trajectory. Routing is adaptive to the question and bounded by application policy; document length may be a useful heuristic, but it is not a user-facing analysis mode or an unconditional one-child-per-file rule. `ler_documento(full_context)` returns bounded grounded text to the extraction boundary; the compatibility `resposta` marker is not a model answer. Raw text is not emitted through public activity events, and all extractions pass through the shared evidence-verification seam.
- Until #167 is resolved, `verified=true` means the placeholder boundary accepted the quote; it is not proof that the quote was independently located in the source. Evals must determine whether this temporary debt is material before more verification complexity is added.
- When a quote is located exactly, page provenance remains available for previews and links. Missing exact location does not currently block the quote.
