# Prompt: Antigravity local history synthesis

Paste everything below into Antigravity while it is opened at the repository root.

---

Act as the research-corpus analyst for this repository. Use lightweight subagents for inventory, extraction, and cross-checking; reserve your strongest reasoning for synthesis and architectural conflicts.

## Read first

Read completely before drawing conclusions:

- `CONTEXT.md`
- `PROJECT.md`
- `docs/agents/domain.md`
- `docs/architecture/maestro_workspace_intelligence.md`
- `docs/adr/ADR-010-revisioned-workspace-research-referential.md`
- `docs/adr/ADR-011-directory-focus-packet-context-assembly.md`
- `docs/adr/ADR-012-auditable-price-evidence-and-directional-objectives.md`
- `docs/research/ai-history/README.md`

Then inventory and read all supported files under:

- `data/private/ai_research_history/raw/gemini/`
- `data/private/ai_research_history/raw/provider-exports/`

Treat imported assistant answers as potentially wrong. User statements and corrections are evidence of user intent; assistant suggestions become decisions only when the user clearly accepted them.

## Objective

Recover useful knowledge from real prior work to improve:

- conversational Benchmark planning;
- Research Referential synthesis and revision;
- Pesquisa de Preços behavior;
- organizational/team/personal memory separation;
- proactive but non-annoying Maestro behavior;
- realistic regression/evaluation scenarios.

Do not edit canonical docs, code, prompts, or GitHub issues. Write only the derived private files listed below.

## Analytical rules

1. Preserve provenance to input file, record ID/conversation, and date when known.
2. Separate `organization_policy`, `price_research_team`, `etp_team`, `case_specific`, `personal_work_style`, and `application_design` knowledge.
3. Separate `user_stated`, `jointly_confirmed`, `assistant_suggestion`, `inference`, and `unresolved` material.
4. Do not promote repeated assistant phrasing into user preference.
5. Preserve contradictions, evolution, exceptions, and negative knowledge.
6. Do not expose hidden chain-of-thought, secrets, credentials, unnecessary personal data, or long raw conversation excerpts.
7. Identify where existing canonical docs already capture a finding, conflict with it, or omit it.
8. “All useful intelligence is useful” means retaining grounded structured findings and hypotheses with provenance—not raw logs or speculative prose.
9. Do not force a universal benchmark checklist when the history shows concern-led planning; also preserve evidence that a comprehensive benchmark is sometimes desired.
10. Do not treat desired high/low/bounded prices as permission to change evidence validity or hide contrary observations.

## Required outputs

Create `data/private/ai_research_history/derived/` and write exactly these files:

### `case-index.jsonl`

One case per line: case ID, source references, mode, input type, initial intent, evolved intent, concerns, evidence sought, decisions, outcome, sensitivity, and confidence.

### `benchmark-planning-patterns.md`

Document recurring benchmark dimensions, concern patterns, clarification strategies, comprehensive versus concern-weighted planning behavior, evidence expectations, completion signals, useful output forms, and anti-patterns. Cite source file/record IDs inline.

### `organizational-memory-candidates.jsonl`

One candidate memory per line with: normalized statement, proposed scope, provenance, confidence, exceptions, conflicts, sensitivity, expiry/freshness considerations, and `requires_user_confirmation`. Do not silently promote case-specific choices.

### `evaluation-scenarios.jsonl`

Create realistic evaluation cases with: initial user message/doc setup, hidden scenario facts, expected Maestro planning behavior, expected questions only when materially needed, expected referential fields, required evidence handling, forbidden behavior, and pass/fail assertions. Include both ordinary and adversarial/edge cases.

### `conflicts-and-open-questions.md`

List contradictions between sources, changes over time, ambiguous terms, missing policy decisions, and conclusions that require the user rather than an agent. Recommend a precise question for each unresolved item without answering it.

### `source-coverage.md`

List every input file inspected, parse status, covered period/provider when known, unreadable/truncated sections, duplicate detection, and major gaps. Include counts by record type, mode, scope, and confidence.

## Quality gate

Before finishing:

- verify every promoted pattern has provenance;
- verify no case-specific decision was mislabeled as organization policy;
- verify assistant-only suggestions are not described as user facts;
- verify evaluation scenarios are derived from the corpus rather than invented generic procurement trivia;
- verify all six files exist and are internally consistent;
- report only the file paths and a concise completion/limitations summary in chat.
