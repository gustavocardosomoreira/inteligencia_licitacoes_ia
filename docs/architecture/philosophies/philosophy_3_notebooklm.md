# Historical Philosophy 3: NotebookLM Integration & Local RAG Fallback

> [!NOTE]
> **Status:** HISTORICAL PROPOSAL — SUPERSEDED AS AN ACTIVE PILLAR.
> This file preserves an earlier NotebookLM-first proposal. NotebookLM, local RAG and
> other long-research systems are now optional replaceable strategies; none is the
> selected primary engine for #94. Current authority is
> [`deep_analysis_investigation.md`](../deep_analysis_investigation.md), ADR-006 and
> ADR-008. Do not implement the mechanics below unless a later evaluated decision
> explicitly selects them.

## 1. Earlier proposal

The earlier proposal was to delegate the primary "document understanding" layer to
**Google NotebookLM (Gemini Notebook)** instead of first building local parsing,
chunking, embedding, and semantic retrieval infrastructure. This is retained only as
design history; its product and provider assumptions have not been selected.

---

## 2. Mechanics proposed at the time

1. **Recall-first semantic triage:** The initial search uses metadata and lightweight models to advise scheduling without irreversibly removing candidates.
2. **Notebook Creation & Ingestion:** For a specific Research task, our backend (`NotebookLMService` / `NotebookLMDeepAnalysisTool`) uploads candidate PDFs to a Google Notebook.
3. **Agentic Orchestration (SDK `google.antigravity`):** O `MaestroAgentService` processa candidatos **sequencialmente**.
4. **Proposed primary execution (`NotebookLMDeepAnalysisTool`):** O desenho sugeria acionar o NotebookLM para extrair especificações técnicas e tabela de preços, com indicador visual enquanto o RPC síncrono fosse processado no Google.
5. **Fallback Transparente (`LocalDeepAnalysisTool`):** Se a API do NotebookLM falhar, expirar ou atingir limite de cota, o sistema faz fallback transparente para a extração local via PyPDF + subagentes locais Gemini Flash via `RouterLLM`.
6. **Validade de Observação:** Evidência item/lote verificável com comparabilidade $\ge 0.80$ pode integrar automaticamente o conjunto elegível; o candidato isolado não é o quórum.
7. **Meta e HITL:** Maestro busca idealmente 5 observações diretas de fontes distintas, pode prosseguir com limitação explícita a partir de 3 e chama `solicitar_decisao_usuario` após busca expandida razoável ou diante de decisão material.

---

## 3. Advantages claimed by the earlier proposal

- **Zero Vector Database Maintenance:** Nenhum banco vetorial local pesado (FAISS, Milvus) como pré-requisito.
- **Grounding goal:** O desenho esperava reduzir alucinações por meio de citações literais; isso não constitui garantia de produto sem avaliação própria.
- **Resiliência Máxima:** O fallback local garante 100% de disponibilidade caso a integração com o NotebookLM enfrente instabilidade.
