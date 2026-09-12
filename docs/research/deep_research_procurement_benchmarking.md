# Deep Research for Procurement Benchmarking (Art. 23 Lei 14.133/2021)

> **Status: historical research input, not current architecture.** This early note
> predates the accepted #94 Investigation architecture. Its framework observations may
> still be useful, but its DR-Tulu-first integration proposal, fixed tier language,
> workflow prescriptions, and legal/compliance claims do not override
> `docs/architecture/deep_analysis_investigation.md`, accepted ADRs, or current
> capability evidence rules. For the current harness comparison, use
> `docs/research/2026-09-12-long-research-harness-architecture-comparison.md`.

## 1. Architectural Comparison Matrix

| Framework | Modularity | MCP Compatibility | Model Agnosticism | Integration Effort | Key Strength |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **`rlresearch/dr-tulu`** | High | Native (`dr-agent-lib`) | High (Library is agnostic) | Low-Medium | Evolving Evaluation Rubrics (RLER), open MCP library. |
| **`stepfun-ai/StepDeepResearch`** | Medium | Adaptable | Low (Tied to Qwen2.5 32B) | Medium | Efficient ReAct loop, optimized for long-horizon seeking. |
| **`bytedance/deer-flow`** | Very High | Native (Extensible Skills) | High (OpenRouter/LangGraph) | Medium-High | Docker sandbox execution, graph workflows, long-term memory. |
| **`Alibaba-NLP/DeepResearch`** | Medium | Custom Actions | Low (Tied to MoE 30B) | High | Test-time compute scaling (Heavy mode / IterResearch). |

## 2. Handling Procurement Data Modalities

### (A) Structured PNCP API Data (`/itens`, `/resultados`)
Structured API data requires high-fidelity querying and aggregation. 
- **DR-Tulu:** With its native `dr-agent-lib` MCP support, it can seamlessly plug into our `licinexus` MCP server. The agent plans the query, executes the tool, and directly receives JSON/structured data.
- **Deer-Flow:** Can leverage its Docker sandbox to write and execute ad-hoc Python scripts to query the PNCP APIs, paginate, and parse results dynamically if standard MCP tools fall short.

### (B) PDF Termo de Referência Document Deep Research
PDF extraction and deep reading of technical specs require handling massive context windows and unstructured text.
- **StepDeepResearch:** Its robust reflection and verification loop is well-suited for cross-checking extracted PDF specs against standard market definitions.
- **Deer-Flow / DR-Tulu:** Deer-Flow's persistent long-term memory helps in chunking and remembering complex clauses from a 100-page Termo de Referência. DR-Tulu can iteratively read chunks using a designated MCP tool and synthesize the technical requirements.

## 3. Integration Design: DR-Tulu (MCP) into Maestro Architecture

Based on our migration to the `google-antigravity` SDK for the Maestro orchestrator (as outlined in `docs/roadmap/planned_features.md`), integrating the **DR-Tulu** framework via MCP is the most seamless path.

**Step-by-Step Design:**
1. **Tier Separation:** Use Maestro (`Tier 1`, Gemini Pro) for high-level planning. Delegate the Deep Research loop to a `Worker` (`Tier 2`, Gemini Flash or local DR-Tulu fine-tune).
2. **MCP Tool Injection:** Expose the `licinexus` MCP tools (e.g., `search_licitacoes`, `list_licitacao_itens`, `search_atas_rp`) to the Worker agent using the `dr-agent-lib` equivalent harness.
3. **ReAct/RLER Loop:** 
   - **Plan:** Worker analyzes the Termo de Referência and plans search terms.
   - **Act:** Calls `licinexus` tools via MCP.
   - **Reflect (Evolving Rubric):** Worker evaluates if the returned items match the spec. If similarity is low or quorum is $< 3$, it triggers the `solicitar_decisao_usuario` HITL tool.
4. **Synthesis:** Worker compiles a markdown report detailing the "cesta de preços" and sends it back to Maestro for final ETP (Estudo Técnico Preliminar) assembly.

## 4. Alignment with Art. 23 Lei 14.133/2021 & TCU Audits

The framework guarantees legal compliance by strictly adhering to TCU (Tribunal de Contas da União) jurisprudence:

- **Cesta de Preços (Quorum):** The deep research agent is instructed to fetch at least 3 distinct public prices. The reflection loop ensures it does not stop until this quorum is met (or it halts and asks the user).
- **Public vs. Private Preference:** The prompt/rubric prioritizes `licinexus` endpoints querying existing public contracts (PNCP, Atas RP) over generalized web searches for private suppliers, avoiding inflated market averages (Acórdão nº 1.875/2021-Plenário).
- **Critical Analysis & Documentation:** The synthesis step automatically generates citations (data, hora de acesso, source URL/ID), satisfying the TCU requirement for documented critical analysis rather than a simple unverified arithmetic mean.
