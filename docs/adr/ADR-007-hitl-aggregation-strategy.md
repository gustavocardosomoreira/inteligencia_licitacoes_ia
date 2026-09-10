# ADR-007: HITL Aggregation Strategy & Pattern Reporting

## Context

Interrupting human procurement analysts after every low-similarity candidate or unhelpful document leads to severe alert fatigue and poor user experience. Conversely, allowing the AI to run unchecked without human alignment when hit-rates drop risks generating invalid price research.

## Decision

The Maestro evaluates candidates autonomously in batches, aggregating its findings before prompting the user:

1. **Aggregation Threshold**:
   - The Maestro evaluates candidates without interruption for **~15 candidate evaluations** (or until the search pool is exhausted).
   - Human-In-The-Loop (HITL) checkpoints are triggered only after this batch completes, or if severe systematic patterns emerge.

2. **Hit-Rate Tracking & Denominator Rules**:
   - The system tracks `hit_rate = (usable_candidates / total_evaluated)`.
   - **Critical Rule**: Technical failures (e.g. PNCP timeouts, unparseable corrupt PDFs) are explicitly **excluded from the denominator** so they do not falsely skew hit-rate statistics.
   - PNCP Quick Viability results are deterministic advisory market signals. They may be included in diagnostic denominators when that metric explicitly calls for them, but they are not rejections: they do not remove candidates, create user exclusions, or decide report eligibility.

3. **Pattern-Based Insights & Actionable Options**:
   - The HITL prompt synthesizes common failure patterns across the batch (e.g. *"Item 'garantia 36 meses' not found in 12 of 15 candidates"*).
   - Proactively presents actionable options: (a) relax specific non-critical requirements, (b) broaden PNCP search filters, or (c) change the procurement approach.
   - Provides a "tip" with clickable drill-downs to the source PDF pages with hover miniatures.

4. **Workspace Memory Persistence**:
   - Insights and cross-cutting market patterns discovered during evaluation are persisted to the database (`Workspace.maestro_instructions` or structured memory) via `salvar_aprendizado(insight, categoria)`.

## Consequences

- Human analysts are only interrupted with high-signal, aggregated insights.
- The system prevents alert fatigue while maintaining full user control over specification relaxations.
