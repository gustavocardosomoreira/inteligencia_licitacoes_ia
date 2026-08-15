title:	[wayfinder:map] Maestro AI PNCP Integration & Business Logic Spec
state:	OPEN
author:	gustavocardosomoreira (Gustavo Cardoso Moreira)
labels:	wayfinder:map
comments:	0
assignees:	
projects:	
milestone:	
issue-type:	
parent:	
sub-issues:	
sub-issues-completed:	
blocked-by:	
blocking:	
number:	40
--
# Spec: Maestro AI PNCP Integration & Orchestration

**Status:** `ready-for-agent`
**Epic:** Maestro AI Business Logic, Tool Visibility & PNCP Shortcuts

## Problem Statement

The Maestro AI currently extracts pricing and technical specifications by reading full Edital PDFs (100+ pages), which consumes excessive LLM tokens, increases latency, and often degrades reasoning quality. Furthermore, the agent lacks a unified, strongly-typed view of document priorities and cannot route its file reads dynamically. Without strict hallucination checks and a deterministic fallback cascade, the agent might give up when a short PDF lacks prices or hallucinate prices into the Art. 23 statistical report.

## Solution

Empower the Maestro AI to identify and prioritize much shorter, high-value documents (Atas de Registro de Preços and Contratos) directly from the PNCP API. 
Provide the agent with native `tipo_documento_nome` strings, a mandatory fallback cascade rule (read Atas/Contratos first; if `valores_encontrados` is false, fall through to Editais/TRs before concluding a candidate has no price), and implement a strict retry-or-reject verification loop to ensure all extracted prices are explicitly grounded in document text.

> **Design Note (post-#41/#55):** The original spec proposed `SHORT_PDF`/`FULL_PDF`/`SKIP` priority tags injected by the backend. After ADR-001 (Agent-Platform Boundary) and the deletion of `FiltragemArquivosService` in #55, the backend now returns raw `tipo_documento_nome` strings. Priority logic lives entirely in the Maestro's system prompt (#48), not in the domain tools.

## User Stories

1. As the system, I want to eagerly fetch metadata for linked Atas and Contratos when a candidate is known to have a result (`tem_resultado=True`), so that the context is ready before analysis begins.
2. As the system, I want to route PNCP requests through a load-balancer queue (70% contratacoes, 15% atas, 15% contratos) so that I respect PNCP rate limits.
3. As the system, I want to parse the official PNCP Swagger MHTML to generate source-of-truth enums for document types, so that file filtering is robust and typed. *(Done: #41, ADR-002)*
4. As the Maestro AI, I want to receive a unified list of files in `obter_detalhes_candidato` that includes Atas and Contratos, so I can see all available documents in one place.
5. As the Maestro AI, I want each file in the payload to carry its official `tipo_documento_nome` (e.g., "Ata de Registro de Preço", "Edital"), so I can reason about which documents to read first.
6. As the Maestro AI, I must follow a **mandatory fallback cascade**: read Atas and Contratos first (short, 5-10 pages, contain final negotiated prices). If `valores_encontrados` is false, I MUST read available Editais and Termos de Referência (50-200 pages) before marking a candidate as having no price.
7. As the Maestro AI, I want to call Micro-Skills (like `extrair_tabela_de_precos_skill`), which in turn use the `ler_documento` retrieval library to automatically route to the correct PNCP endpoint (ata, contrato, or contratação) based on cached metadata.
8. As an auditor, I want the system to force the Maestro to retry extraction with a different strategy if it hallucinates a price, and auto-reject the candidate if all retries fail, so that no hallucinated data enters the Art. 23 report.
9. As a developer, I want the Maestro's system prompt to be dynamically loaded based on the `Workspace.modo_operacao` flag, so that future benchmarking workflows don't conflict with the current Pesquisa de Preços rules.

## Implementation Decisions

### Deep Design Decisions (Grilling Session 2026-08-09)

- **PNCPClient Interface (W1 / #43):** Generalize existing methods with `source_type` parameter (`"contratacao"`, `"ata"`, `"contrato"`). Endpoint routing is an implementation detail. Discovery methods (`buscar_atas_por_compra`, `buscar_contratos_por_compra`) remain separate. Interface grows from 8 to ~10 methods.

- **FileEnrichmentService (NEW — not in original issue set):** New deep module at `backend/app/services/file_enrichment.py`. Single method `enrich_candidate_files(candidate) → list[dict]`. Hides cache-check, PNCP fetch, merge, and `tipo_documento_nome` derivation behind one seam. Dependencies: PNCPClient (injected), DB session (injected).

- **DB Caching (T4 / #45):** Separate `atas_json`/`contratos_json` columns with raw PNCP data. Consistent with existing `arquivos_json` pattern (stores raw `model_dump()`, enriches at read time). `tipo_documento_nome` derived at read time by `FileEnrichmentService`.

- **`ler_documento` Routing (W5 / #47):** File ID only. The Retrieval Library infers source type from cached metadata. Agent doesn't need to know source type — routing is hidden behind the library seam.

- **Prompt Design (W6 / #48):** Natural language priority concepts + explicit document names. Prompt teaches the *why* (short docs have prices, full docs are fallback) alongside the *what* (document names). No dependency on `DocumentPriority` enum in the prompt — enum is developer reference only.

### Original Decisions (pre-grilling)

- **W1 / T4 (Caching/Loading):** `tem_resultado=True` is the strong prior. Eagerly check for atas/contratos only when this is True. Implement a load balancer queue for metadata fetching to avoid rate limits.
- **W4 (Merged File Lists):** Merge ata/contrato files via `FileEnrichmentService` into a unified list when `obter_detalhes_candidato` is called.
- **W5 (Routing `ler_documento`):** Extend `ler_documento` with file ID-based routing. Routing logic is internal to the retrieval library, inferred from cached metadata.
- **W6 (Prompt Modularity & Mandatory Cascade Rule):** Add `modo_operacao` (e.g., `"pesquisa_precos"`, `"benchmarking"`) to the `Workspace` model. Dynamically load system prompts from `backend/app/skills/`. Prompt explicitly enforces binding rule using `tipo_documento_nome` names.
- **W7 (Hallucination Verifier vs Unhelpful Doc):** Differentiate between (a) unhelpful doc with no price (trigger W6 cascade to next doc) vs (b) hallucinated price missing text grounding (trigger verification retry with fallback strategy like `"full_context"` before auto-rejecting from Art. 23).

## Testing Decisions

- **Testing Strategy:** Tests should verify external behavior — mocking the PNCP API responses for Atas and Contratos and asserting that `obter_detalhes_candidato` returns the correctly merged file list with `tipo_documento_nome`, and verifying system prompt contains the mandatory cascade rule.
- **Modules to Test:** `PNCPClient` (generalized `source_type`), `FileEnrichmentService`, `tools.py` (`obter_detalhes_candidato`, `ler_documento`), `MaestroAgentService`, and `verification_service.py`.
- **Prior Art:** Refer to existing mock-based tests in `backend/tests/test_domain_tools.py` and `backend/tests/test_services.py`.

## Out of Scope

- Implementing the actual "Benchmarking" (ETP) workflow or prompt. This spec only adds the modular `modo_operacao` switch to support it later.
- UI redesign of the Chat Window (handled in a separate UI sprint).

## Decisions so far

- **T1 / W2 (PNCP Enums):** Resolved via #41. Extracted source-of-truth PNCP enums (`TipoDocumentoId`, `TipoDocumentoNome`, etc.) into `integrations/pncp_enums.py` and strictly typed them, adhering to ADR-002.
- **T2 / W2 (File Filtering):** Resolved via #55. We decided to delete the legacy heuristic filter (`FiltragemArquivosService`) entirely. The LLM agent is now natively provided with all files annotated with their exact `tipo_documento_nome`, stripping away hardcoded filtering logic and removing custom agent tags to comply with ADR-001.
- **W3 (FiltragemArquivosService Refactoring):** Rendered obsolete by #55. Closed.
- **PNCPClient Interface:** Generalize with `source_type` parameter. Endpoint routing is implementation detail.
- **FileEnrichmentService:** New deep module in `backend/app/services/`. Single method, hides cache + fetch + merge + enum derivation.
- **DB Caching:** Separate `atas_json`/`contratos_json` with raw PNCP data. Enrichment at read time.
- **`ler_documento` Routing:** File ID only. Source type inferred from cached metadata.
- **Prompt Design:** Natural language priority concepts + explicit document names. No enum dependency in prompt.

## Implementation Sequence

| Step | Issue | Name | Key Action |
|:---|:---|:---|:---|
| **1** | #42 | T3: Fix Obsolete Tests | Redirect test imports for the current architecture. |
| **2** | #43 | W1: PNCPClient Generalization | Add `source_type` param to `list_arquivos`, `baixar_arquivo`. Add `buscar_atas_por_compra`, `buscar_contratos_por_compra`. |
| **3** | #45 | T4: DB Cache Columns | Add `atas_json`/`contratos_json` to `WorkspaceCandidate`. |
| **4** | — | NEW: FileEnrichmentService | Create `backend/app/services/file_enrichment.py`. Single method `enrich_candidate_files`. |
| **5** | #46 | W4: Enrich `obter_detalhes_candidato` | Call `FileEnrichmentService` to merge ata/contrato files. |
| **6** | #47 | W5: `ler_documento` Routing | File ID-based routing, source type inferred from cache. Transparent ZIP extraction. |
| **7** | #48 | W6: Update System Prompt | `tipo_documento_nome` cascade rule with natural language priority concepts. |
| **8** | #49 | W7: Non-Hallucination Verifier | Create `analise_verifier.py` to validate extraction grounding. |
| **9** | #50 | W8: HITL Button | Wire up "🔬 Análise Maestro" in `CandidateCard.jsx`. |
| **10** | #51 | T5: `buscar_pncp` Stub | Un-stub the break-glass tool to use `IngestionService`. |
| **11** | #52 | T7: Streaming | Implement SSE token streaming in `AgentChatWindow`. |
| **12** | #53 | T8: Reasoning Display | Render `<thinking>` tags in an accordion. |

## Dependency Graph

```mermaid
graph TD
    W1(43: PNCPClient generalize source_type) --> FE(FileEnrichmentService)
    T4(45: DB cache atas_json/contratos_json) --> FE
    FE --> W4(46: obter_detalhes_candidato calls FE)
    W4 --> W5(47: ler_documento infers source_type)
    W4 --> W6(48: Prompt with tipo_documento_nome cascade)
    W5 --> W7(49: Verifier)
    W8(50: HITL) --> W7
    T3(42: Fix Tests) -.->|standalone| T3
```

## Definition of Done

- All issues (#42-#53) are implemented and closed.
- `FileEnrichmentService` is implemented and tested.
- `pytest backend/tests/test_agent_contract_freeze.py` still passes.
- The Maestro successfully reads an "Ata de Registro de Preço" before looking at the "Edital" during a manual test run.

