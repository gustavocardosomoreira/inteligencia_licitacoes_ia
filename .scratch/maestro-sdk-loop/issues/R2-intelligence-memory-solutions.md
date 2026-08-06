# R2 — Intelligence Memory Solutions
Date: 2026-08-05
Type: research

`wayfinder:research` · Unblocked (frontier)

## Question

What SOTA solutions exist for storing and retrieving **agent intelligence** — structured discoveries, extracted specs with similarity scores, user decisions, and accumulated reasoning — in a way that an agentic loop can query and build upon across sessions?

The current `WorkspaceCandidate.analise_profunda_json` stores raw analysis output as a JSON blob. This is insufficient for:
- Querying "which candidates had similar specs to X?"
- Retrieving "what did the user decide about Y last time?"
- Building cumulative knowledge ("this type of service typically costs R$ X–Y in the Southeast")

Research scope:
1. **Existing solutions** — LangMem, MemGPT/Letta, Zep, Mem0, custom vector stores with metadata filtering.
2. **Academic SOTA** — What does the *Towards Long-Horizon Agents* survey say about memory architectures? (Section on cross-context memory, experiential memory, working context folding).
3. **Fit for our domain** — Which approach works best for structured procurement data (item tables, prices, specs, legal criteria)?
4. **Integration with Antigravity SDK** — Can any of these plug into the SDK's session/state model?
5. **Simplest viable approach** — What's the minimum implementation that gets us structured intelligence storage for the Pesquisa de Preços mode?
