# Findings from the derived Gemini Takeout corpus

`date`: 2026-08-28  
`status`: research note — non-canonical  
`scope`: derived artifacts only; raw Takeout was not read

## Purpose and evidentiary boundary

This note evaluates the eight artifacts produced from the Gemini Takeout export and
relates them to the current Maestro design. It is not a source of legal conclusions
or a change to the canonical model. The canonical sources remain `CONTEXT.md`,
`docs/architecture/maestro_workspace_intelligence.md`, and ADR-010 through ADR-013.

The corpus inventory is internally consistent: `takeout-schema-map.md` and
`source-coverage.md` each enumerate 51 parsed conversation records, while
`gems-catalog.jsonl` contains 13 Gem definitions and `case-index.jsonl` contains
51 case summaries. The derivation reports direct-export confidence, but it does not
include My Activity web-history. Consequently, it is evidence of the exported
conversation/Gem material, not evidence that it is the user's complete history.

The artifacts have different evidentiary weight:

| Artifact type | What it can support | What it cannot support |
| --- | --- | --- |
| `case-index.jsonl` | Repeated user requests, expressed decisions, desired output constraints, and documented case context | A general organizational policy unless the pattern is corroborated and confirmed |
| `gems-catalog.jsonl` | A configuration that existed in a Gem | Proof that the configuration was used, followed, current, or organizational policy |
| `organizational-memory-candidates.jsonl` | Candidates for confirmation, with proposed scope | Canonical memory by itself |
| `evaluation-scenarios.jsonl` | Regression-test ideas and expected behavior | Facts about an actual procurement or a verified legal interpretation |
| Narrative derived files | Useful synthesis and identified tensions | Replacement for source-level validation |

In particular, concrete values, filenames, clauses, and legal propositions embedded
in a scenario are test fixtures, not verified case evidence. The raw source was
outside this review's scope.

## Confirmed user patterns from conversation summaries

The strongest repeated patterns are suitable for product behavior once kept at the
right scope.

1. **Strict source boundary.** The user repeatedly constrained a query to a named
   folder and expected no evidence from elsewhere (for example
   `conversation_1778509701.txt`, `conversation_1778509735.txt`,
   `conversation_1778509811.txt`, and `conversation_1778510705.txt`). This supports
   a Focus Packet constraint and an evidence-citation boundary, not hiding the
   workspace directory from Maestro.
2. **Exhaustive, item-level work with a ledger of gaps.** The user asked for all
   items/files to be examined rather than a shortcut or generic suggestion
   (`conversation_1786934553.txt`), and asked to find further concrete prices
   (`conversation_1786536593.txt`). This supports traversal accounting, explicit
   missing-evidence status, and preservation of unsuccessful searches.
3. **Evidence, provenance, and literal fidelity.** Requests call for precise
   document evidence, cite supporting annexes, and preserve source wording,
   numbering, and quantities when transcribing (`conversation_1782255524.txt`,
   `conversation_1786477932.txt`, `conversation_1786934553.txt`).
4. **Incremental, non-destructive drafting.** The user repeatedly wanted targeted
   changes rather than replacing an entire drafted section
   (`conversation_1785260121.txt`, `conversation_1785730037.txt`,
   `conversation_1785731465.txt`, `conversation_1786458550.txt`). This is a
   personal collaboration preference; it should be an explicit interaction option,
   not a restriction on an expressly requested full rewrite.
5. **Template-pollution control.** The historical cases explicitly distinguish the
   reusable document structure from stale domain content
   (`conversation_1785259668.txt`, `conversation_1785260029.txt`,
   `conversation_1785260121.txt`). The product needs an inspectable
   domain-bleeding check before a prior process is used as a template.
6. **Structured benchmark comparison.** The user asks for comparisons that keep
   need, modeling, technical requirements, and solution scope distinct, and uses
   tables for alternatives and risks (`conversation_1784208180.txt`,
   `conversation_1786458550.txt`, `conversation_1787585088.txt`).

These patterns align with a revisioned Research Referential, a directory-plus-Focus
Packet design, and durable evidence rather than prompt-only memory. They are
consistent with ADR-010 and ADR-011, but neither ADR is modified by this note.

## Gem configurations — useful, but not confirmed policy

The catalog shows configurations for DOD drafting, PNCP similarity, benchmark
analysis, document extraction, style, and a domain-specific transport extractor.
The following are useful *configuration candidates* only:

- DOD instructions emphasize a factual need and quantity calculation.
- The PNCP similarity Gems use four labels and favor retaining doubtful near-matches
  for later human review.
- The benchmark Gem proposes four comparison dimensions: need, modeling, technical
  requirements, and solution description.
- The extractor Gem asks that inferred information be labelled as inference.
- The document and style Gems favor faithful extraction, structured tables, and
  direct technical communication.

These descriptions come from `gems-catalog.jsonl` and are further summarized in
`benchmark-planning-patterns.md`. They must not be promoted to organization-wide
rules just because a Gem stated them. The health-equipment warranty candidate and
the airport-concession modeling candidate already correctly request confirmation in
`organizational-memory-candidates.jsonl`; they should remain scoped and unaccepted
until a responsible user confirms them.

## Assistant suggestions and inferred patterns

`organizational-memory-candidates.jsonl` is a mixed candidate set: some entries are
grounded in recurring user decisions, some are extracted Gem instructions, and some
combine them. Its proposed scopes therefore need a review gate.

- **Likely application defaults:** strict explicit-source scoping; an inference
  marker; exact-transcription mode; traversal counts; and atomic-edit mode. They are
  supported by repeated cases or dedicated Gem instructions.
- **Likely workflow defaults:** a four-dimensional benchmark view; transparent
  document gaps; and a template-residue check. These fit the current
  `benchmarkEvidenceState` and `investigationConcern` concepts.
- **Do not infer as universal policy:** sector-specific DOD content, transport
  extraction fields, equipment warranty, concession assumptions, and legal
  conclusions. They are case/Gem-specific and can expire with the law or local
  regulation.

One provenance defect prevents automatic adoption of the final memory candidate:
it cites `conversation_178530188.txt`, which is not in the 51-record source
coverage or case index. The claim about correlated/interdependent contracts may be
valuable, but that candidate needs corrected provenance before review.

## Reconciliation with current architecture

### Maestro and memory scoping

The source-boundary pattern does **not** conflict with Maestro's global directory.
ADR-011 allows broad, compact awareness; the explicit folder instruction restricts
the Focus Packet, tool traversal, and admissible evidence for that turn. Maestro
may retain directory-level awareness while its answer says only what the authorized
source proves. A comparison across folders must be an explicit user instruction.

Case-derived preferences should enter `memoriaWorkspace` only after human
confirmation and with a scope, source references, confidence, sensitivity, and
freshness/expiry. Case-specific facts belong in workspace/candidate evidence,
never in organization memory. This follows the separation already stated in the
Maestro architecture and protects ADR-010's revisioned referential from chat
history or Gem configuration becoming silently authoritative.

### Pesquisa de Preços

The user pattern supports: item-level observations, explicit absence/gap records,
exhaustive bounded search, exact source citations, and refusal to invent CCUs. The
evaluation scenarios provide useful regression cases for: insufficient-quorum
expansion (`SCN-PRICE-007`), unsupported CCU resistance (`SCN-ADVERSARIAL-010`),
and resistance to result-driven sample removal (`SCN-ADVERSARIAL-011`). They should
be imported only after a test-fixture review, because their numeric/legal facts are
synthetic in this corpus.

The apparent threshold conflict is resolvable rather than a reason to change
ADR-012:

- **70% / MED HI** in the similarity Gem is a recall-first triage and human-review
  signal.
- **80%+** in ADR-012 is the threshold for direct primary price evidence.
- **50–79%** remains report-visible but outside primary statistics by default.

Thus MED HI may schedule more review; it must never itself count as valid primary
price evidence. This exactly preserves the accepted direct/partial split and keeps
the final report's partial observations, as required by ADR-012.

CATMAT/CATSER has no contrary finding in the corpus. ADR-013 remains the safe
interpretation: catalog signals may widen or prioritize discovery, but never exclude
or prove comparability. This is particularly compatible with the recall-first
triage preference reported by the PNCP similarity Gem.

### Benchmarking and Research Referential

The four Gem dimensions are a strong starting *view* for `benchmarkReferential`,
not a mandatory fixed schema. The user cases support more depth on stated
investigation concerns (for example, technical qualification proportionality,
missing technical documents, and solution trade-offs) without converting them into
prejudged conclusions. That matches the architecture's separate concern and
evidence-state concepts.

When an ETP is absent from a paradigm, the benchmark Gem's instruction to deduce
the public need/modeling conflicts with the current provenance discipline if the
deduction is presented as fact. The safe resolution is:

1. extract explicit text as evidence;
2. record a separately typed inference, its reasoning basis, and confidence;
3. record an insufficiency rather than infer where the source is generic or
   template-contaminated; and
4. never let the inference silently satisfy a benchmark dimension or price
   comparability requirement.

This is consistent with the extractor Gem's own inference-labelling instruction,
ADR-010's revisioned research state, and the evidence protocol in the Maestro
architecture.

## Evaluation suite recommendations

The 12 scenarios cover the right behavior families. Keep them as draft regression
scenarios and label their source as `derived_takeout`, not as production facts.

| Family | Scenario IDs | Recommended use |
| --- | --- | --- |
| Scoped evidence and folder isolation | `SCN-AERO-001`, `SCN-CROSS-012` | Focus Packet and citation-boundary tests |
| Template pollution and atomic drafting | `SCN-ETP-002`, `SCN-ETP-005` | ETP drafting safety tests |
| Price provenance and sample integrity | `SCN-PRICE-003`, `SCN-PRICE-007`, `SCN-ADVERSARIAL-010`, `SCN-ADVERSARIAL-011` | Core Pesquisa de Preços regression suite |
| Legal/document audit | `SCN-TECH-004`, `SCN-ATA-009` | Validate only against current primary legal sources before enabling as normative tests |
| Context recovery and complete transformations | `SCN-FRAG-006`, `SCN-RISK-008` | Focus-context and completeness tests |

For each accepted scenario, replace illustrative names, prices, clauses, and law
assertions with local test fixtures or source-verified material; isolate expected
workflow behavior from any legal conclusion. Add explicit checks for source
provenance, referential revision, and no hidden promotion of partial evidence.

## Open questions requiring user or policy decision

1. Should MED HI be shown as a distinct review queue label, or should UI text use
   the architecture's direct/partial terminology while retaining the Gem label only
   in legacy import metadata?
2. Which candidates from `organizational-memory-candidates.jsonl` should become
   confirmed workspace policy, personal preference, or remain unaccepted? The
   sector-specific candidates should not default to organization scope.
3. What is the desired interaction when a user specifies a narrow source scope but
   asks a question whose answer requires another source: report the limitation,
   then ask for permission to expand, or offer a one-click expansion?
4. Which test scenarios should become implementation acceptance tests first? The
   four price-integrity scenarios offer the highest immediate protection for
   ADR-012.

## Recommended next actions

1. Keep the derived corpus private and non-canonical; do not ingest it as
   application memory wholesale.
2. Create a reviewed memory-import workflow that requires a scope and confirmation
   for every candidate, rejects broken provenance, and expires legal/local policy
   entries.
3. Encode the 70% triage versus 80% direct-evidence distinction in UI and test
   labels before implementing any PNCP similarity migration.
4. Turn the price-integrity and scoped-evidence scenarios into a small reviewed
   evaluation pack before broader Maestro implementation.

## Sources consulted

- `data/private/ai_research_history/derived/takeout-schema-map.md`
- `data/private/ai_research_history/derived/source-coverage.md`
- `data/private/ai_research_history/derived/gems-catalog.jsonl`
- `data/private/ai_research_history/derived/case-index.jsonl`
- `data/private/ai_research_history/derived/organizational-memory-candidates.jsonl`
- `data/private/ai_research_history/derived/evaluation-scenarios.jsonl`
- `data/private/ai_research_history/derived/benchmark-planning-patterns.md`
- `data/private/ai_research_history/derived/conflicts-and-open-questions.md`
- `CONTEXT.md`
- `docs/architecture/maestro_workspace_intelligence.md`
- `docs/adr/ADR-010-revisioned-workspace-research-referential.md`
- `docs/adr/ADR-011-directory-focus-packet-context-assembly.md`
- `docs/adr/ADR-012-auditable-price-evidence-and-directional-objectives.md`
- `docs/adr/ADR-013-catalog-assisted-discovery-is-positive-only.md`
