# ADR-006: Subagent Architecture for Deep Document Analysis

## Context

Complex procurements often bundle multiple lengthy documents (Edital, Termo de Referência, Ata de Registro de Preços, Contrato). Performing comprehensive multi-file semantic analysis, scope divergence checks, and cross-file reconciliation in a single LLM prompt blows out context limits and leads to degraded reasoning.

The Maestro orchestrator needs a mechanism to conduct multi-step deep document analysis on candidates without cluttering its top-level working memory.

## Decision

We configure AGY with one static `deep-document-analysis` child and expose it only through the SDK's supported `start_subagent` capability:

1. **Subagent Execution Model**:
   - The Maestro starts the child for the explicitly selected candidate's document suite.
   - The child receives only the bounded document/evidence tools needed for deep analysis and cannot start nested subagents.
   - It returns structured findings and limitations to the parent trajectory; durable price facts and comparability assessments are written by the domain tools.

2. **Dual-Engine Architecture (NotebookLM + Local Fallback)**:
   - **AGY SDK Path**: The supported runtime owns the child trajectory and orchestrates the repository micro-skills over grounded source documents.
   - NotebookLM remains an optional domain-tool strategy, not a second subagent lifecycle.

3. **Persistent Subagent Lifecycle & Communication**:
   - The child trajectory is attributed to its parent and settled with the parent turn. Nested child creation and cross-examiner trajectories are intentionally unsupported.

4. **Real-time SSE Streaming**:
   - Normalized AGY activity events stream through the platform contract with safe trajectory identifiers; provider-private tool payloads and hidden reasoning are not exposed.

## Consequences

- Clear division of responsibility: Maestro handles macro-orchestration (candidate comparison, revisioned quorum calculations, Art. 23 reports); the child handles grounded micro-analysis over long document suites.
- Real-time transparency: Users observe subagent reasoning as it happens rather than waiting for opaque batch operations.
- Modular skill evolution: Subagent skills live as prompt templates in `backend/app/skills/` and can be upgraded independently of platform tool code.
