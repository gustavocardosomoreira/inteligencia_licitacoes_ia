# Philosophy 3: NotebookLM Simplification

> [!NOTE]
> **Status:** Active Architectural Pivot (Evaluating).
> This document details the third (and currently favored) architectural philosophy. It replaces the complex custom RAG pipelines (Philosophy 1) and the heavy agent-centric Map-Reduce pipelines (Philosophy 2) with a reliance on Google's NotebookLM (`notebooklm-py`).

## 1. The Philosophy

Instead of building our own heavy infrastructure to parse, chunk, embed, and semantically search 100-page PDF procurement documents, we delegate the entire "document understanding" layer to **NotebookLM (Gemini Notebook)**. NotebookLM inherently provides RAG (Retrieval-Augmented Generation), exact-quote citation, and massive context windows.

## 2. The Mechanics

1. **Pre-filtering (Status Quo):** The initial search against the PNCP API uses regex and SLMs to filter out obvious mismatches.
2. **Notebook Creation:** For a specific Research task, our backend (using `notebooklm-py`) dynamically creates a new Notebook.
3. **Source Ingestion:** The filtered candidate PDFs are uploaded as sources to this Notebook.
4. **Agentic Orchestration:** Our orchestrator agent no longer iterates through documents manually. Instead, it queries the Notebook (e.g., "Analyze these contracts. Which ones contain the requirement for ISO 9001? Return JSON.").
5. **Grounded Extraction:** NotebookLM returns the answers grounded in the sources, which the orchestrator then parses and presents in the UI.

## 3. Advantages over Philosophies 1 & 2

- **Zero Infrastructure:** No FAISS, Milvus, or PyTorch/HelBERT hosting required.
- **Cost Efficiency:** Token heavy-lifting (reading the PDFs) happens on Google's servers, not in our API bill.
- **Guaranteed Grounding:** NotebookLM naturally mitigates LLM laziness and hallucination by forcing source-grounded answers.
- **Speed to Delivery:** We can focus entirely on the Orchestrator logic and the UI (e.g., the "Deep Analyze" button) rather than building data extraction pipelines.
