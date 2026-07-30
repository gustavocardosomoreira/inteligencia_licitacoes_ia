# Philosophy 3: NotebookLM Integration & Local RAG Fallback

> [!NOTE]
> **Status:** Active Core Architectural Pillar.
> This document details the third architectural philosophy. It replaces complex local vector databases with Google's NotebookLM (`notebooklm-py`) as the primary document analysis engine, backed by an automatic fallback to local PyPDF extraction and Flash worker agents.

## 1. The Philosophy

Instead of building heavy infrastructure to parse, chunk, embed, and semantically search 100-page PDF procurement documents, we delegate the primary "document understanding" layer to **Google NotebookLM (Gemini Notebook)**. NotebookLM inherently provides RAG (Retrieval-Augmented Generation), exact-quote citation, and massive context windows without local token overhead.

---

## 2. The Mechanics

1. **Pre-filtering (SLM Ranking):** The initial search against the PNCP API uses regex and SLMs (Gemini Flash) to reorder and rank candidates (`MATCH`, `PARTIAL`, `DISCARD`).
2. **Notebook Creation & Ingestion:** For a specific Research task, our backend (`NotebookLMService` / `NotebookLMDeepAnalysisTool`) uploads candidate PDFs to a Google Notebook.
3. **Agentic Orchestration (SDK `google.antigravity`):** O `MaestroAgentService` processa candidatos **sequencialmente**.
4. **Primary Tool Execution (`NotebookLMDeepAnalysisTool`):** O Maestro aciona o NotebookLM para extrair especificações técnicas e tabela de preços. A UI exibe um indicador visual de execução enquanto o RPC síncrono é processado no Google.
5. **Fallback Transparente (`LocalDeepAnalysisTool`):** Se a API do NotebookLM falhar, expirar ou atingir limite de cota, o sistema faz fallback transparente para a extração local via PyPDF + subagentes locais Gemini Flash via `RouterLLM`.
6. **Auto-Aprovação Silenciosa:** Se a pontuação de similaridade extraída for $\ge 0.80$ (incluindo $1.0$ / MATCH idêntico), o candidato é **auto-aprovado silenciosamente**. A tabela de itens é gravada no card do candidato (accordion).
7. **HITL Agêntico Tool:** Se a similaridade for parcial ($< 80\%$) ou se faltarem candidatos para o quórum de 3 preços do Art. 23, o Maestro chama a ferramenta `solicitar_decisao_usuario(motivo, opcoes)`, exibindo o modal de decisão na UI.

---

## 3. Advantages

- **Zero Vector Database Maintenance:** Nenhum banco vetorial local pesado (FAISS, Milvus) como pré-requisito.
- **Guaranteed Grounding:** NotebookLM mitiga alucinações forçando citações literais com indicação de páginas dos PDFs.
- **Resiliência Máxima:** O fallback local garante 100% de disponibilidade caso a integração com o NotebookLM enfrente instabilidade.
