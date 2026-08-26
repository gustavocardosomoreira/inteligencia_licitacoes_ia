# Architectural Analysis: LlamaIndex in the `ler_documento` Multi-Strategy Architecture

## 1. Executive Summary & Context

In `inteligencia_licitacoes_ia`, document reading is governed by **ADR-008** and **Philosophy 3 (NotebookLM Integration & Local Fallback)** via the canonical `ler_documento` platform tool.

The architecture decouples document ingestion and retrieval into a two-phase pipeline:
1. **Phase 1 (Get):** Resolves candidate, downloads the PDF from PNCP, extracts text, performs structural verification, and produces a `DocumentBundle`.
2. **Phase 2 (Query - Strategy Dispatch):** Dispatches to one of three query strategies depending on document size and operational mode:
   - `full_context`: For small documents ($\le 20$ pages), sends raw text directly to the LLM.
   - `notebooklm`: For cloud / high-accuracy mode. Uploads the PDF directly to Google NotebookLM, which utilizes Gemini's native multimodal OCR and grounding engine.
   - `rag`: Intended for local retrieval on large documents ($> 20$ pages) or as a local fallback when NotebookLM is unavailable. (Currently stubbed / unfulfilled).

This document evaluates exactly where **LlamaIndex** fits within this established contract without altering the core design or shoehorning unnecessary steps.

---

## 2. Clarifying the Technologies & Boundaries

### Google NotebookLM (Philosophy 3)
- **Role:** Primary cloud document intelligence engine.
- **Ingestion:** Native PDF upload. NotebookLM performs its own server-side layout analysis and OCR.
- **Boundary:** NotebookLM does **not** need local OCR or Markdown preprocessing. The backend simply passes the downloaded PDF to `NotebookLMService`.

### LlamaIndex (The Candidate for Local `rag`)
- **Role:** Local Retrieval-Augmented Generation (RAG) framework.
- **Where it fits:** Specifically implements the missing **`_strategy_rag(bundle, pergunta)`** handler in Phase 2 of `ler_documento`.
- **Where it does NOT fit:** It does **not** sit between the PDF and NotebookLM. NotebookLM remains completely independent.

---

## 3. Detailed Fit Analysis: Implementing `_strategy_rag`

Currently, `backend/app/domain/tools.py` stubs the `rag` strategy:
```python
if estrategia == "rag":
    return {
        "candidate_id": bundle.candidate_id,
        "estrategia_utilizada": "rag",
        "erro": "Estratégia 'rag' ainda não implementada. Use 'full_context'.",
        "status": "nao_implementado",
    }
```

### Option A: Custom FAISS/Milvus Pipeline (Philosophy 1 - Historical Ideation)
- Requires manual chunking logic, custom embeddings management, index serialization on disk/memory, and custom retriever prompts.
- Higher maintenance overhead and more moving parts in `backend/requirements.txt`.

### Option B: LlamaIndex as the `_strategy_rag` Engine
- **Direct Fit:** LlamaIndex can take the `DocumentBundle` (or local file path), build an in-memory/persisted vector index via standard embedders (e.g. Gemini Embeddings or local HuggingFace/Ollama), and execute top-k retrieval.
- **Exact Contract Compliance:** The output matches the exact shape mandated by ADR-008:
  ```python
  return {
      "candidate_id": bundle.candidate_id,
      "estrategia_utilizada": "rag",
      "resposta": response.response,
      "trechos_selecionados": [
          {"texto": node.get_text(), "score": node.get_score()}
          for node in response.source_nodes
      ],
      "paginas_processadas": bundle.paginas_processadas,
      "ocr_aplicado": bundle.ocr_aplicado,
      "metodo_extracao": bundle.metodo_extracao,
      "arquivo_id": bundle.file_id,
      "source_type": bundle.source_type,
      "raw_text_path": bundle.raw_text_path,
  }
  ```

---

## 4. Evaluation Matrix

| Capability | Current State (`full_context` / Stub) | NotebookLM (`estrategia="notebooklm"`) | LlamaIndex (`estrategia="rag"`) |
| :--- | :--- | :--- | :--- |
| **Operational Mode** | Local / Cloud LLM call | Cloud (Google NotebookLM API) | Local / BYOK |
| **Small Docs ($\le 20$ pgs)** | Excellent | High latency overhead | Unnecessary overhead |
| **Large Docs ($> 20$ pgs)** | Context overflow / Truncation | Native PDF handling & grounding | Semantic chunking & Top-K retrieval |
| **Offline / Local Fallback** | Fallback with truncation | Not available if API down/rate-limited | Fully operational local fallback |
| **Contract Alignment** | Implemented | ADR-008 compliant | Fills the `rag` stub cleanly |

---

## 5. Conclusion & Actionable Verdict

1. **Keep NotebookLM Untouched:** NotebookLM handles PDFs directly through `NotebookLMService`. Do not intercept or preprocess PDFs before NotebookLM ingestion.
2. **LlamaIndex is the Ideal Engine for the `rag` Strategy:** LlamaIndex fits directly into the existing `_strategy_rag` slot in `app/domain/tools.py`. It provides a clean, robust implementation for local RAG on $>20$ page documents without reinventing custom chunking and vector storage loops.
