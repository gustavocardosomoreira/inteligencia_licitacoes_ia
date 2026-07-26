# Future Roadmap: Orchestrator Skills & Market Research Walkthrough

This document outlines the implementation plan for the final two phases of the NotebookLM & Orchestrator overhaul, specifically focused on extracting deeply structured data from Termos de Referência (TRs) and actively engaging with the user to learn their specific "Pesquisa de Preços" workflow.

This plan should be consumed in a **future chat session**.

---

## 1. Context: "Pesquisa de Preços" Live Session (The "Fourth" Requirement)
Before writing static skills or hardcoding how the Agent behaves during price research (Pesquisa de Preços), the Agent needs to *observe* how the user actually performs this workflow.

**Action Plan:**
1. **Interactive Observation Session**: In a future prompt, the user will walk the Agent through a manual "Pesquisa de Preços".
2. **Analysis**: The Agent will document every step, criteria, and heuristic the user applies (e.g., how they decide which price is valid, what documents they check to validate homologation).
3. **Synthesis**: The Agent will synthesize this workflow into an actionable instruction manual (`pesquisa_precos_workflow.md`) in `docs/architecture/`.

---

## 2. Orchestrator TR Extraction Skills (The "Third" Requirement)
Once the workflow is understood, the Orchestrator will need specific skills to handle Termos de Referência (TR). The goal is to accurately pull the core specifications and prices out of a TR, so the Agent can compare it to market candidates.

**Action Plan:**
1. **Develop `analisar_tr_orgao.md`**: A skill prompt tailored to extract the "Objeto de Referência" directly from a TR PDF provided by the user.
2. **Integration into NotebookLM**: Because NotebookLM excels at processing huge documents, the Orchestrator will use `NotebookLM_DeepAnalysis_Tool` to digest the user's TR, applying the `analisar_tr_orgao.md` skill to generate the baseline `criterios_dict` automatically.
3. **Data Structuring**: Enhance the existing models (Pydantic schemas) to ensure that the TR extraction outputs a rigid, structured JSON containing the baseline prices and technical specifications needed to evaluate candidates in the market.

---

## How to Proceed in the Next Session
When opening a new chat window, provide this document as context. Ask the agent to:
1. Initialize the "Pesquisa de Preços" Observation Session.
2. Draft the new Orchestrator Skills for TR extraction based on what was learned.
