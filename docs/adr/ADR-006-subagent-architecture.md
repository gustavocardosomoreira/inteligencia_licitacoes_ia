# ADR-006: Subagent Architecture for Deep Document Analysis

## Context

Complex procurements often bundle multiple lengthy documents (Edital, Termo de Referência, Ata de Registro de Preços, Contrato). Performing comprehensive multi-file semantic analysis, scope divergence checks, and cross-file reconciliation in a single LLM prompt blows out context limits and leads to degraded reasoning.

The Maestro orchestrator needs a mechanism to conduct multi-step deep document analysis on candidates without cluttering its top-level working memory.

## Decision

We introduce `iniciar_analise_profunda_subagente(candidate_id)` which spawns **one persistent SDK subagent per candidate**:

1. **Subagent Execution Model**:
   - Each subagent is dedicated to analyzing a single candidate's full document suite.
   - It iterates through micro-skills (`backend/app/skills/`) as internal LLM calls to perform specific analytical steps (reading full text, semantic item mapping, scope divergence verification, price extraction).
   - Returns a layered JSON report containing per-file findings and a consolidated candidate evaluation.

2. **Dual-Engine Architecture (NotebookLM + Local Fallback)**:
   - **NotebookLM Path (Preferred)**: Ingests multiple candidate PDFs simultaneously into NotebookLM, leveraging multi-document grounding.
   - **Local SDK Subagent Path (Fallback)**: Orchestrates local micro-skills over pre-extracted text.

3. **Persistent Subagent Lifecycle & Communication**:
   - The subagent conversation persists. The Maestro can send follow-up messages or spawn a specialized cross-examiner subagent for cross-candidate comparisons via the AGY SDK communication protocol.

4. **Real-time SSE Streaming**:
   - Subagent reasoning thoughts stream via Server-Sent Events (`thought` events with `subagent: "<conversation_id>"`) directly into the frontend `<Reasoning>` accordion in real time.

## Consequences

- Clear division of responsibility: Maestro handles macro-orchestration (candidate comparison, quorum calculations, Art. 23 reports); subagents handle micro-analysis over 100+ page documents.
- Real-time transparency: Users observe subagent reasoning as it happens rather than waiting for opaque batch operations.
- Modular skill evolution: Subagent skills live as prompt templates in `backend/app/skills/` and can be upgraded independently of platform tool code.
