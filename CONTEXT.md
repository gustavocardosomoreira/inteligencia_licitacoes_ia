# Domain Context — Inteligência de Licitações IA

Glossário de termos de domínio e decisões estáveis do projeto.
Atualizado conforme decisões são resolvidas via `/domain-modeling`.

---

## PNCP Integration Domain

> **`domain:tipoDocumentoId`** — Wire-format code used by the PNCP `/arquivos` API
> to identify the kind of file attached to a procurement (licitação, ata, or contrato).
> Defined in [Manual de Integração PNCP §5.12](file:///e:/gusta/Antigravity%20Projects/inteligencia_licitacoes_ia/.scratch/manual_text.txt).
> Lives in `TipoDocumentoId` enum at `backend/app/integrations/pncp_enums.py`.
>
> **Values** (from §5.12):
> `1` = Aviso de Contratação Direta, `2` = Edital, `3` = Minuta do Contrato,
> `4` = Termo de Referência, `5` = Anteprojeto, `6` = Projeto Básico,
> `7` = ETP, `8` = Projeto Executivo, `9` = Mapa de Riscos, `10` = DOD,
> `11` = Ata de Registro de Preço, `12` = Contrato, `13` = Termo de Rescisão,
> `14` = Termo Aditivo, `15` = Termo de Apostilamento, `16` = Outros
>
> ⚠️ **NOT the same** as `tipo_id` / `tipoInstrumentoConvocatorioCodigo` (the search-index
> encoding where `1 = Edital`). They are distinct code spaces.

```python
# Exemplo:
from app.integrations.pncp_enums import TipoDocumentoId
doc = TipoDocumentoId(11)  # Ata de Registro de Preço
```

---

> **`domain:tipoInstrumentoConvocatorioCodigo`** — Search-index code returned in
> `/api/search/` responses (`tipoInstrumentoConvocatorioCodigo` / `tipoInstrumentoConvocatorioNome`).
> Represents the *legal instrument type* of the procurement, NOT the file kind.
> Lives in `TipoInstrumentoConvocatorio` enum at `backend/app/integrations/pncp_enums.py`.
>
> `1` = Edital is the most common value; additional values may exist in the PNCP system
> but are not yet documented in the integration manual.
>
> ⚠️ **NOT interchangeable** with `tipoDocumentoId`. Edital = `1` here, but Edital = `2`
> in `tipoDocumentoId`. This is a known PNCP design inconsistency.

---

> **`domain:documentPriority`** — Classification of PNCP attached documents by reading
> strategy. This is a conceptual guideline for the LLM agent rather than a hardcoded backend filter.
> 
> - `SHORT_PDF` — Atas de Registro de Preço, Contratos, Termos Aditivos
>   (5–10 pages, prices/specs, fast scan).
> - `FULL_PDF` — Editais, Termos de Referência, Projetos Básicos, ETPs
>   (50–200 pages, full read required).
> - `SKIP` — Homologações, Apostilamentos, Outros
>   (bureaucratic noise, no value for market research).
> 
> *Note: Legacy agent tags ([RECOMENDADO_LEITURA]) and FiltragemArquivosService were removed in Issue #55 per ADR-001. The agent now orchestrates priority natively using `tipo_documento_nome`.*

---

> **`domain:sourceType`** — Routing discriminator for PNCP file endpoints.
> Controls which REST endpoint `PNCPClient.listar_arquivos()` and `baixar_arquivo()` call.
> Defined as `SourceType = Literal["contratacao", "ata", "contrato"]` at
> `backend/app/integrations/pncp.py`.
>
> **Values**:
> `"contratacao"` — `/orgaos/{cnpj}/compras/{ano}/{sequencial}/arquivos`
> `"ata"` — `/orgaos/{cnpj}/compras/{ano}/atas/{sequencial}/arquivos`
> `"contrato"` — `/orgaos/{cnpj}/contratos/{ano}/{sequencial}/arquivos`
>
> ⚠️ **NOT interchangeable** with `TipoDocumentoId` (wire-format file type codes)
> or `TipoInstrumentoConvocatorio` (search-index instrument codes).
> `sourceType` is a URL routing concern, not a document classification concern.

---

> **`domain:searchFirstFallback`** — Discovery pattern: try the search API first
> (richer data, deduplication built-in), then fall back to direct REST endpoint
> when search returns empty. Used in `buscar_contratos_por_compra()`.
>
> Primary: `GET /api/search/?q={cnpj}-1-{sequencial}/{ano}&tipos_documento=contrato`
> Fallback: `GET /pncp-api/v1/orgaos/{cnpj}/compras/{ano}/{sequencial}/contratos`
>
> Rationale: The search API aggregates cross-entity results and handles deduplication,
> but may miss recent entities not yet indexed. The direct REST endpoint is always
> current but lacks search-time enrichment.

---

> **`domain:generalizeWithSourceType`** — Interface design pattern: extend existing
> methods with a `source_type` routing parameter instead of creating separate methods
> per document type. Keeps the module interface deep (few methods, polymorphic routing).
>
> Example: `listar_arquivos(ncp, source_type="contratacao")` routes to contratação,
> ata, or contrato endpoints based on `source_type`. Endpoint routing is an
> implementation detail hidden from the caller.
>
> Contrast: Creating `listar_arquivos_contratacao()`, `listar_atas_arquivos()`,
> `listar_contratos_arquivos()` would produce a shallow interface (many methods,
> thin routing logic each).

---

> **`domain:modalidadeId`** — PNCP procurement modality code.
> [Manual §5.2](file:///e:/gusta/Antigravity%20Projects/inteligencia_licitacoes_ia/.scratch/manual_text.txt).
> Lives in `ModalidadeId` enum.
>
> `2` = Diálogo Competitivo, `3` = Concurso, `4` = Concorrência Eletrônica,
> `5` = Concorrência Presencial, `6` = Pregão Eletrônico, `7` = Pregão Presencial,
> `8` = Dispensa de Licitação, `9` = Inexigibilidade, `10` = Manifestação de Interesse,
> `11` = Pré-qualificação, `12` = Credenciamento.

---

> **`domain:modoDisputaId`** — PNCP dispute mode code.
> [Manual §5.3](file:///e:/gusta/Antigravity%20Projects/inteligencia_licitacoes_ia/.scratch/manual_text.txt).
> Lives in `ModoDisputaId` enum.
>
> `1` = Aberto, `2` = Fechado, `3` = Aberto-Fechado,
> `4` = Dispensa Com Disputa, `5` = Não se aplica.

---

## Native Agent File Orchestration

> **`domain:nativeLLMFileFiltering`** — The architectural decision (Issue #55) to pass all
> procurement files directly to the agent (annotated with exact `tipo_documento_nome`),
> rather than pre-filtering them in the Python backend. This removes heuristic brittleness
> and shifts the prioritization logic (e.g., checking Atas first) entirely to the agent's prompt.

---

## Agent Architecture

> **`domain:ADR-001`** — The Agent is a *replaceable black box* (plug-in) behind
> `AgentInputContext` + `AgentEventType`. Do not add agent-specific fields to
> these boundary types. See [ADR-001](file:///e:/gusta/Antigravity%20Projects/inteligencia_licitacoes_ia/docs/adr/ADR-001-agent-platform-boundary.md).

---

## Workspace & Prompt Modularity

> **`domain:modoOperacao`** — Workspace-level setting that controls which skill
> prompt the Maestro agent loads. Stored as `modo_operacao` on the `Workspace`
> model and mapped to `AgentInputContext.workspace_type` at the API boundary.
> Values: `"pesquisa_precos"` (default), `"benchmarking"` (future).
> The agent's system prompt is loaded from `backend/app/skills/{modo}_skill.md`.
> _Avoid_: `workspace_type`, `prompt_mode` (use `modo_operacao` in backend, `workspace_type` at the contract boundary)

> **`domain:buscarPncp`** — Domain tool that performs expanded PNCP search when
> the workspace's initial candidates are exhausted without reaching the Art. 23
> quorum. The agent crafts the query from its context (original search terms +
> evaluation learnings). The tool searches PNCP, deduplicates against existing
> candidates by `numero_controle_pncp`, and ingests new results into the workspace.
> See [ADR-004](file:///e:/gusta/Antigravity%20Projects/inteligencia_licitacoes_ia/docs/adr/ADR-004-buscar-pncp-side-effects.md).
> _Avoid_: `expandir_busca`, `search_pncp` (use `buscar_pncp` consistently)

---

## Document Extraction & Verification

> **`domain:lerDocumentoDeepModule`** — `ler_documento` is a deep module that owns the
> full document pipeline: download + persist (via `IngestionService` with `source_type`),
> text extraction (via `extrair_texto_pdf`), internal LLM call for structured extraction
> or Q&A, programmatic verification of `evidence_quote`, and persistence to `extracoes_json`.
> The Maestro never sees raw `pdf_text` — it receives a structured result dict via `tool_result`.
> This prevents context pollution when processing large documents (50-200 page Editais).
> See [ADR-005](file:///e:/gusta/Antigravity%20Projects/inteligencia_licitacoes_ia/docs/adr/ADR-005-deep-module-extraction-evidence-verification.md).
> _Avoid_: breaking `ler_documento` into separate download/extract/verify steps for the Maestro to orchestrate.

> **`domain:extracoesJson`** — Per-file extraction storage on `WorkspaceCandidate`.
> Written by `ler_documento` on each document read. Contains a JSON list of extraction
> results, each with structured specs, `evidence_quote`, and verification status.
> Separate from `analisar_profunda_json` (aggregated final analysis written by `salvar_analise`).
> The UI accordion reads from `extracoes_json` to show per-file item extractions.
> _Avoid_: storing per-file extractions in `analisar_profunda_json` (that field is for aggregated output only).

> **`domain:evidenceQuote`** — Verbatim substring from the source document that proves
> an extracted item (spec + value) exists in the text. Produced by the LLM during structured
> extraction, then verified programmatically via normalized substring matching against `pdf_text`.
> If `evidence_quote` cannot be verified, the extraction is flagged as unverified and retried
> with a stricter prompt (max 2 attempts). This is the primary hallucination resistance mechanism.
> _Avoid_: trusting LLM-extracted values without textual grounding.

> **`domain:verificacaoProgramatica`** — Deterministic verification of `evidence_quote`
> against `pdf_text`. Uses normalized substring matching (strip accents, normalize whitespace,
> collapse numeric formatting like `R$ 4.500,00` ↔ `4500.00`). No second LLM call required.
> If verification fails after retry, `valores_encontrados` is set to `False`.
> _Avoid_: using a second LLM call for verification (double-hallucination risk).

> **`domain:twoLayerPersistence`** — Two-layer data model for extractions on `WorkspaceCandidate`:
> - `extracoes_json`: raw per-file extractions, written by `ler_documento`, shown in UI accordion
> - `analisar_profunda_json`: aggregated final analysis, written by `salvar_analise`, used for Art. 23 report
> The Maestro bridges them by reasoning over tool results and calling `salvar_analise` with the final payload.
> _Avoid_: mixing per-file and aggregated data in a single field.

> **`domain:lerDocumentoExtractionVsQA`** — `ler_documento` supports two modes via `pergunta` parameter:
> - `pergunta=None` → **Extraction mode**: structured output (items, prices, evidence_quotes) via Pydantic schema
> - `pergunta="..."` → **Q&A mode**: freeform text answer to intelligence queries (e.g., "qual o prazo?")
> Both modes share the same download → extract → LLM pipeline. The difference is the LLM prompt/schema.
> Extraction mode is used for Pesquisa de Preços (Art. 23). Q&A mode is used for document intelligence.

---

> **`domain:profundidade`** — Parameter on `ler_documento` that controls analysis depth.
> - `"quick"` — Single local LLM call. Fast, focused. For short documents (Atas, Contratos).
> - `"deep"` — Spawns SDK subagent with all candidate PDFs. Subagent uses micro-skill prompts
>   as internal LLM calls, iterates between steps, cross-references files. Prefers NotebookLM
>   when available, falls back to local LLM. Subagent conversation persists for follow-up messages.
> The Maestro controls depth explicitly. Default is `"quick"`.

> **`domain:criteriosAtuais`** — Parameter on comparison tools representing the orchestrator's current
> understanding of what matters for evaluation. Not the static `criterios_dict` from workspace creation.
> The orchestrator passes refined criteria as it learns (e.g., relaxed warranty requirements, adjusted
> SLA thresholds). Tools accept `Optional[dict]` — if `None`, reads original workspace criteria.

> **`domain:dirigido`** — A spec that describes exactly one product without naming it — the text reads
> like a product page copied verbatim. The law forbids mentioning brands/models, but authors describe
> the exact characteristics of a single product. Detection via LLM parametric knowledge: "Is this spec
> dirigido?" is a reliable heuristic. Dirigido is a flag, not a skip signal — still search for items
> and track hit-rate.

> **`domain:hitRate`** — Metric tracking how many candidates have usable prices vs total evaluated.
> The Maestro aggregates evaluations across ~15 candidates before interrupting the user with a HITL
> checkpoint. When hit-rate is low, the Maestro reports patterns (e.g., "warranty 36 months not found
> in 12 of 15 candidates") and suggests spec relaxation options. The user decides: relax spec, search
> more candidates, or change approach.

> **`domain:memoriaWorkspace`** — Database-backed memory on the `Workspace` table. Written via
> `salvar_aprendizado(insight, categoria)`. For cross-cutting market patterns, not per-candidate
> evaluations (those are in `extracoes_json`). The existing `maestro_instructions` (Text) column
> is the evolved prompt — memory can be stored there or in a new structured column.
> Categories: `"especificacao"`, `"modelagem"`, `"modalidade"`, `"geral"`.

> **`domain:similaridadeScore`** — Numeric score (0-100) representing how similar a candidate's items
> are to the TR specs. Used by `comparar_candidato`. Score >= 80% triggers auto-approval in HITL.
> Score is produced by comparing cached extractions (`extracoes_json`) against `criterios_atuais`.

> **`domain:objectClassification`** — Classification of contratações by type that determines analysis
> strategy: Bem Simples, Serviço, Serviço com Dedicação Exclusiva (independent items — compare
> item-by-item), Contratação Integrada, Serviço de Engenharia complexo (integrated whole — look at
> the WHOLE item list), Obra, Serviço de Engenharia simples (SINAPI/EMOP standardized — skip).

> **`domain:similaritySpectrum`** — Similarity levels for Contratação Integrada:
> 90% = same "frentes de serviço" with same items, 70% = same frentes with most items,
> 40% = same frentes with different services, 20% = related domain, 0% = completely different.

> **`domain:sinapiEmopFilter`** — Filter that skips analysis for standardized items (SINAPI/EMOP):
> Obra civil comum, Serviço de engenharia simples (troca de portas, manutenção AC, elevador).
> Does NOT skip Serviço de engenharia complexo with mixed items, non-SINAPI (e.g., limpeza de
> fios + plataforma SaaS).
