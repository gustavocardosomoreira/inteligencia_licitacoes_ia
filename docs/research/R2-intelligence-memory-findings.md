# Research Report: Ticket R2 — Agent Intelligence Storage & Retrieval Architectures

**Projeto:** Inteligência de Licitações IA  
**Status:** ✅ Pesquisa concluída  
**Data:** 2026-08-01

---

## 1. Executive Summary

Ticket **R2** investigates state-of-the-art (SOTA) solutions for storing and retrieving agent intelligence — including structured discoveries, extracted specifications with similarity scores, user decisions, and accumulated reasoning — so that an agentic loop (e.g., the Maestro research agent) can query and build upon information across multi-turn sessions and background executions.

Based on our analysis of existing memory frameworks, academic SOTA (*Dong et al., July 2026*), Brazilian procurement requirements (Law 14.133/2021, Art. 23 price research quorums), and Google Antigravity SDK integration patterns, **we recommend a hybrid Relational + Metadata-Filtered Vector memory architecture (Minimum Viable Intelligence Storage - MVIS)**. Pure graph or unstructured memory solutions (like Mem0 or Zep) add unnecessary extraction latency and struggle with precise tabular price/spec comparisons, whereas a hybrid PostgreSQL (`pgvector`) / SQLite model seamlessly aligns with existing database structures (`WorkspaceCandidate`, `analise_profunda_json`) and Google Antigravity SDK session management.

---

## 2. Existing Memory Frameworks (State of the Art)

We evaluated five prominent memory storage and retrieval solutions across the industry:

| Framework | Core Memory Model | Key Strengths | Weaknesses / Overhead | Fit for Procurement Agent |
| :--- | :--- | :--- | :--- | :--- |
| **LangMem** (LangChain) | Modular memory primitives (Semantic, Episodic, Procedural) + background extraction | Native integration with LangGraph stores; hot-path memory tools (`create_manage_memory_tool`); storage-agnostic primitives. | Tightly coupled with LangChain paradigms; abstractions add overhead for direct SQL table queries. | **Moderate** — Good conceptual model for memory primitives. |
| **MemGPT / Letta** | Two-tier OS memory paging: Core Memory (in-context blocks) vs. External (Recall/Archival) | Self-editing core memory; autonomous paging via agentic loops and heartbeats; persistent agent microservice. | High architectural complexity; requires running dedicated Letta server; heavy for raw tabular data. | **Moderate/Low** — Excellent for persona/instruction evolution (`maestro_instructions`), heavy for candidates. |
| **Zep & Graphiti** | Bi-temporal Knowledge Graph (Valid Time vs. Ingestion Time) | Automatic fact invalidation when state updates; tracks historical truth vs current truth; hybrid vector/graph/BM25. | Complex entity extraction pipeline; graph schema overhead; weak on SQL aggregation & price quorum queries. | **Low** — Procurement data is relational/tabular, not node-edge network graph. |
| **Mem0** | Layered hybrid Vector + Knowledge Graph with conflict resolution | Scoped memory levels (User, Session, Agent); automatic deduplication; turn-key Python SDK. | SaaS dependency (Mem0 Cloud) or multi-db management (Qdrant + Graph DB); extra API cost/latency. | **Moderate** — Fast to prototype, but external cloud dependency is undesirable. |
| **Custom Vector Store + Metadata Filtering** (e.g., `pgvector`) | Single unified database combining relational tables, JSON metadata, and vector embeddings | Zero operational complexity; exact SQL metadata filters (`WHERE workspace_id = X AND status = 'MATCH'`); ACID compliance; fast vector distance search. | Requires self-authored memory extraction/consolidation logic (which we build into our agent harness). | **HIGH (Recommended)** — Native fit for procurement tables, price estimates, and candidate flags. |

---

## 3. Academic SOTA: *Towards Long-Horizon Agents: A Survey* (Dong et al., July 2026)

The survey paper *"Towards Long-Horizon Agents: A Survey"* (Guanting Dong et al., July 2026) provides an authoritative taxonomy and architectural blueprint for persistent, multi-session autonomous agents.

### Key Insights & Taxonomy from Dong et al. (2026):

1. **Task Horizon & Capability Levels:**
   * **H1 (Intra-context reasoning / C1):** Short tasks contained entirely within a single context window.
   * **H2 (Cross-context state & memory / C2):** Extended tasks outgrowing a single window/session, requiring externalized state persistence, session checkpointing, and structured memory recall. **(This is the exact operating domain of our Procurement Research Agent)**.
   * **H3 (Cross-task experience / C3):** Continuous agent streams accumulating knowledge across distinct tasks.

2. **Experiential Memory vs. Episodic Memory:**
   * Dong et al. highlight **Experiential Memory** as the mechanism by which an agent stores *what it has learned* across prior trajectories — successful search directives, prompt variations that yielded high-precision candidates, failure lessons, and legal reasoning templates. This avoids "repeated rediscovery" in long-horizon tasks.

3. **Working Context Folding (State Compaction):**
   * To prevent **Context Rot** (degradation of model reasoning as prompt context grows over long execution streams), agents must periodically "fold" or compact active working context into structured summaries or updated instructions (such as `Workspace.maestro_instructions`) before initiating new sub-tasks.

4. **Critique of Hybrid Semantic Graphs:**
   * The survey specifically notes that while hybrid semantic graph architectures are popular, they introduce **massive computational overhead** (LLM entity extraction calls, graph schema management, multi-hop query latency). Instead, the paper emphasizes **Externalized Harness Engineering** — designing task-aligned storage structures in the execution harness rather than forcing unstructured graph representations.

---

## 4. Fit for Structured Procurement Data (PNCP / Editais / Atas / Art. 23 Law 14.133)

Procurement research for public bidding in Brazil has unique structural characteristics:
* **Itemized Tables & Prices:** A single tender (Edital/Ata) contains dozens of items with detailed specifications, reference prices, winner prices, and quantities.
* **Legal Criteria & Quorum Rules:** Law 14.133/2021 (Art. 23 § 1º/2º) mandates a minimum quorum of valid price sources (at least 3 valid market prices/atas) to validate a price estimate.
* **Exact Relational Filtering:** Queries frequently combine semantic search ("notebook i7 16GB") with strict relational constraints (`uf = 'SP'`, `valor_estimado <= 150000`, `data_publicacao >= 2026-01-01`).

### Why Pure Vector/Graph Memory Fails:
* Graph databases struggle to execute numerical comparisons (`COUNT(price_sources) >= 3` or `AVG(unit_price)`).
* Vector databases without metadata filtering suffer from poor recall when filtered post-retrieval.

### Why Hybrid Relational + Metadata-Filtered Vector Wins:
* PostgreSQL with `pgvector` (or SQLite with `embedding_json` / `sqlite-vec` + JSON filters) allows performing vector similarity search *inside* standard SQL queries (`WHERE workspace_id = :id AND user_flag = 'applicable' ORDER BY embedding <=> :query_vec LIMIT 10`).

---

## 5. Integration with Google Antigravity SDK

Our audit of the Google Antigravity Python SDK (`google.antigravity`) reveals:
* **Lifecycle & Session Model:** Antigravity operates via `async with Agent(config) as agent:` where execution state and streaming deltas (`response.thoughts`, `response.tool_calls`) are managed during the session lifecycle.
* **Session Identifier:** Sessions are tracked via `sdk_conversation_id`, which is already stored on `Workspace.sdk_conversation_id` in our database.
* **Harness-Driven Memory Persistence:** Antigravity does **not** lock agents into a proprietary database. Long-term memory is externalized into the application harness:
  1. **Context Hydration:** On agent launch, `Workspace.maestro_instructions` (Experiential Memory) and relevant structured candidates are injected into `system_instructions` or the initial turn.
  2. **Custom Agent Tools:** Tools exposed to the Antigravity agent allow the agent to query database intelligence (`query_intelligence`), save deep analysis discoveries (`save_discovery`), or evolve instructions (`evolve_instructions`).

---

## 6. Audit of Existing Backend Database Models (`backend/app/db/`)

We audited `backend/app/db/models.py` and `workspace_models.py`:

* **`Workspace` Table:**
  * Has `id`, `descricao_necessidade`, `criterios_json`, `status`.
  * Already includes **`maestro_instructions`** (Text) and **`maestro_instructions_updated_at`** (DateTime)! This provides an existing slot for **Experiential / Core Memory**.
  * Includes **`sdk_conversation_id`** (String) for Antigravity session tracking.

* **`WorkspaceCandidate` Table:**
  * Stores `numero_controle_pncp`, `title`, `description`, `valor_estimado`, `valor_homologado`, `permite_adesao`.
  * Stores `semantic_similarity` (Float) and `embedding_json` (Text vector).
  * Stores `triagem_resultado`, `triagem_justificativa`, and `user_flag` ("applicable"/"unapplicable").
  * Stores **`analise_profunda_json`** (Text containing serialized `ResultadoPesquisaMercado`) and `analise_profunda_status`.

* **`WorkspaceChat` Table:**
  * Stores session message logs (`workspace_id`, `candidate_id`, `role`, `content`).

### Gaps Identified:
1. `embedding_json` is currently stored as a raw JSON string without vector indexing.
2. Item-level price research tables and Art. 23 quorum metrics are embedded inside `analise_profunda_json` rather than exposed as queryable child entities or structured fields.
3. No explicit agent tool interface yet exists for the agent to perform multi-candidate spec cross-referencing.

---

## 7. Recommended Architecture: Minimum Viable Intelligence Storage (MVIS)

To provide SOTA structured intelligence storage with minimal operational complexity, we propose the **Minimum Viable Intelligence Storage (MVIS)** model:

```
+-----------------------------------------------------------------------------------+
|                            MAESTRO AGENT (Antigravity SDK)                        |
+-----------------------------------------------------------------------------------+
       |                                      |                                  |
       | 1. Hydrate Core Memory               | 2. Execute Hybrid Tools          | 3. Evolve Experiential Memory
       v                                      v                                  v
+-----------------------+   +------------------------------------+   +-----------------------+
|  Tier 1: Core Memory  |   | Tier 2: Relational Working Memory   |   | Tier 3: Experiential  |
|                       |   |                                    |   |          Memory       |
| Workspace System      |   | WorkspaceCandidate &               |   |                       |
| Prompt + Directives   |   | analise_profunda_json              |   | maestro_instructions  |
| (Criteria & Params)   |   | (Items, Prices, Art. 23 Quorums)   |   | (Learned rules/notes) |
+-----------------------+   +------------------------------------+   +-----------------------+
                                              |
                                              v
                            +------------------------------------+
                            | PostgreSQL (pgvector) / SQLite DB  |
                            +------------------------------------+
```

### Three-Tier Storage Breakdown:

1. **Tier 1: Core Memory (In-Context):**
   * Loaded at session start into Antigravity `system_instructions`.
   * Includes active `criterios_json`, budget constraints, and current search task phase.

2. **Tier 2: Relational Working Memory (SQL + Structured Discoveries):**
   * Stored in `WorkspaceCandidate` and child JSON schemas.
   * Holds extracted specs, unit price tables, winner names, and Law 14.133 Art. 23 quorum status (`quorum_valid_prices_count >= 3`).
   * Indexed by `workspace_id`, `triagem_resultado`, and vector embedding.

3. **Tier 3: Experiential & Semantic Memory (Cross-Session):**
   * **`maestro_instructions`**: Updated by the agent when it discovers user preferences or key domain insights (e.g., "User strictly rejects refurbished IT items; focus on 3-year warranty Atas").
   * **Vector Search**: Embeddings stored in `WorkspaceCandidate.embedding_json` (or `pgvector`) for cross-candidate similarity ranking.

### Agent Tools for Intelligence Storage & Retrieval:
We recommend implementing three core tools in the agent harness:
1. `query_intelligence(workspace_id, search_text, min_similarity, flags)`: Performs hybrid SQL + vector retrieval over candidates and extracted specs.
2. `save_discovery(workspace_id, candidate_id, spec_data, quorum_analysis)`: Writes extracted item specs, price tables, and legal compliance directly to Tier 2 memory.
3. `evolve_instructions(workspace_id, updated_directives)`: Compacts working context and updates `maestro_instructions` in Tier 3 memory.
