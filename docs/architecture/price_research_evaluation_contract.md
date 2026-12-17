# Price Research evaluation contract

`status`: `ACCEPTED`

`updated`: `2026-11-15`

## Purpose

Provide a stable evaluation contract for Price Research without turning the evaluator
into another research engine or execution policy for Maestro.

The contract separates three concerns:

1. normal TDD for ordinary application code;
2. deterministic replay for regression of objective behavior over frozen real cases;
3. semantic evaluation for Maestro behavior, including occasional full live research.

## Hard boundary: evaluator versus application

The evaluator owns its own small, stable schema and immutable evaluation packets. It must
not use the live application database, Workspace lifecycle, ORM models, application
services, Railway state, or provider transcripts as its evaluation state.

An evaluation packet is captured explicitly and then becomes independent from the app.
Deleting a Workspace, conversation, turn, or database row must not invalidate an already
captured case.

The evaluator may execute the **system under test** only through a narrow, explicit seam:

- deterministic replay may call a pure/public deterministic adapter that accepts a frozen
  packet and returns normalized output;
- semantic/live evaluation may run Maestro through the normal external execution surface
  and then capture a new immutable packet.

The evaluator/oracle must not import or reuse application ORM/services to decide whether
the result is correct. Sharing the implementation under test with the oracle would make a
bug capable of validating itself.

Capture/export is a separate boundary operation. Evaluation begins only after the packet
exists. Capture may read the application or import an external historical result, but it
must not mutate production data and must never be required to re-evaluate an existing
packet.

## Immutable evaluation packet

Each captured run receives a stable `case_id` and `run_id`. A packet is append-only;
changes create a new version/run rather than overwriting history.

Minimum logical contents:

- `metadata`: case/run identity, timestamp, source type, commit/model/runtime metadata
  when known;
- `referential`: the Research Referential revision, including user-confirmed tolerances,
  restrictions, and target basis;
- `observations`: factual price observations as captured at the end of the run;
- `decisions`: comparability/admission/transformation decisions made in that run;
- `sources`: stable source identities and locators;
- `evidence`: excerpts and/or preserved evidence needed to audit those decisions;
- `final_answer`: the user-visible research conclusion when available;
- `deterministic_output`: normalized deterministic projection when available.

Missing historical fields are represented as unavailable. They are never reconstructed by
guessing.

Initial storage is versioned immutable files under `evals/price_research/`. A separate
database is not justified until file-based storage becomes materially limiting.

## Deterministic replay contract

Deterministic replay is an extension of regression/TDD. It does **not** evaluate whether
Maestro researched well, understood the market, or made the right semantic comparability
decision.

For a frozen packet, replay evaluates only objective invariants:

1. **Snapshot integrity** — referenced observations, sources, evidence, decisions, and
   targets exist and link consistently.
2. **Reproducibility** — the same frozen input and code version produce the same normalized
   deterministic output.
3. **Arithmetic correctness** — totals, divisions, monthly/period conversions,
   deterministic derivations, and rounding remain correct.
4. **Unit and price-basis preservation** — original value/unit/period/quantity remain
   distinguishable from any comparable value and every transformation preserves its
   operands and basis.
5. **Identity and deduplication** — one contracting event/source is not multiplied into
   artificial independent evidence, and genuinely distinct sources are not collapsed.
6. **Provenance** — every projected price remains traceable to its factual observation,
   source, evidence, and transformation when applicable.
7. **Projection fidelity** — normalized/report output does not lose, swap, fabricate, or
   attribute canonical facts to the wrong source/target.
8. **Known-regression protection** — frozen cases created from past deterministic bugs keep
   their expected fixed behavior.

Replay must not derive a general `research_quality_score`. Objective checks remain visible
as named checks/pass-fail diagnostics. A semantic decision recorded in the packet is input
to replay, not deterministic truth.

## Semantic evaluation contract

Semantic evaluation is used when a change may alter Maestro's reasoning, prompts, tool
use, research strategy, or semantic decisions. It requires a new agent execution for the
behavior being tested; deterministic replay cannot substitute for that execution.

The judge evaluates only what the preserved packet can support and answers each item as
`strong`, `acceptable`, `weak`, or `not_evaluable`:

1. Was the object and Research Referential understood correctly?
2. Were user-confirmed tolerances, restrictions, and flexibilities respected, or was any deliberate deviation explicitly recognized and technically justified without misrepresenting it as user-authorized?
3. Are accepted sources materially comparable under that Referential?
4. Were rejected sources rejected for reasonable, Referential-consistent reasons?
5. Does the preserved evidence support the characteristics attributed to each important
   source?
6. Were price, quantity, unit, period, and composition interpreted correctly?
7. Were conversions/divisions justified by the source evidence and the target basis?
8. Were unsupported inferences or unjustified certainties introduced?
9. Were uncertainties handled appropriately rather than forced into acceptance/rejection?
10. Does the final sample prioritize useful comparable evidence rather than merely filling
    a count?
11. Does the final conclusion faithfully represent the evidence and limitations found?
12. When a same-case baseline exists, did the new execution gain or lose concrete valid
    sources/decisions, and why?

For an approved or contracted price, verify the amount and basis against the
corresponding item result in the procurement's PNCP details page, a price
registration record, or a contract. An item marked homologated can still display
a separate estimated amount. A tender or terms of reference usually supports an
estimate. A direct award can support the effective price when the evidence shows
approval or the contract. The price record supports the amount and fields it
actually publishes. The PNCP item description and unit can be generic or
incorrect. Verify technical scope and the commercial unit in the tender, terms
of reference, price registration record, or contract for the same item or lot. The judge checks whether the
preserved evidence connects the price to that item or lot.

No question may require proving the unknown universe of all sources that could have been
found. Global recall is therefore not scored. `not_evaluable` is preferred to invention.

For a same-case baseline comparison, the aggregate relation is `better`, `equivalent`, or
`worse`, always supported by concrete gains/losses/errors. The judge must not reward
verbosity, tool-call count, or a prescribed search trajectory.

A deliberate deviation from a requested parameter is not an automatic semantic failure
when the run recognizes the deviation and the preserved evidence supports that the source
remains materially comparable. The judge penalizes deviations that are unacknowledged,
technically unjustified, materially harmful to comparability, or described as
user-authorized when the user did not authorize them.

Historical external runs, including ChatGPT Web, may be imported as evaluation packets.
Only dimensions supported by preserved evidence are judged; unavailable dimensions remain
`not_evaluable`.

## Development cadence

- **Ordinary code change:** normal TDD/unit/integration tests.
- **Deterministic behavior change:** normal TDD plus relevant replay cases when they add
  real regression coverage.
- **Maestro behavior change:** new focused agent eval(s) for the affected behavior.
- **Large behavioral milestone / integration acceptance:** occasional full live research,
  locally or on authorized Railway DEV when the real environment matters.

Full live research is deliberately uncommon. It validates the system end-to-end; it is not
the inner development loop.

## Non-goals

- prescribing Maestro's tool order, query count, search strategy, or stopping rule;
- claiming a deterministic measure of semantic comparability;
- treating ChatGPT Web as absolute ground truth;
- using current app state as historical truth for an old run;
- requiring a new live research run for every code change;
- adding a second database before immutable file fixtures prove insufficient.

## Implementation map

Implemented on `codex/price-research-evals` via TDD:

- `evals/price_research/packets.py` owns packet validation and append-only file storage;
- `evals/price_research/replay.py` owns the eight named deterministic checks;
- `evals/price_research/semantic.py` owns the 12-question judge contract and validates
  semantic judgments without invoking a provider;
- `backend/app/price_research/evaluation_adapter.py` is the narrow pure system-under-test
  seam used by replay;
- `backend/app/price_research/evaluation_export.py` is the one-way read-only capture
  boundary from application state into detached packet data;
- `python -m evals.price_research.cli` exposes `validate`, `replay`, `semantic-case`, and
  `capture` for development use.

The pre-contract ORM-coupled harness, aggregate quality score, live scorer, and benchmark
file were removed. They remain described only in the explicitly superseded historical note.
