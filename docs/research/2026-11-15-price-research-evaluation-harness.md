# Price Research evaluation harness — SUPERSEDED DESIGN NOTE

Date: 2026-11-15
Branch: `codex/price-research-evals`

> **Status: SUPERSEDED.** This note documents the first prototype and its validation.
> The authoritative contract is now
> [`docs/architecture/price_research_evaluation_contract.md`](../architecture/price_research_evaluation_contract.md).
> In particular, direct ORM/service coupling, workspace-snapshot replay, the aggregate
> deterministic "quality" score, and the live adapter described below are not the target
> architecture.
> The prototype code and benchmark file described below were removed after the accepted
> contract was implemented. Paths in this note are historical references only.

## Objective

Measure whether Price Research produces a useful, auditable result without turning the
evaluation into a new execution policy for Maestro. The harness observes canonical app
state after a run; it does not prescribe tool order, number of searches, provider, or
research trajectory.

This is the evaluation seam required by ADR-006: alternative research strategies can be
compared against the same application-owned contract.

## Contract

`PriceResearchEvaluationHarness` exposes two paths with the same scorer:

- `evaluate_persisted(...)` replays a benchmark over already-persisted canonical state.
- `evaluate_live(...)` delegates execution to a small `PriceResearchLiveRunner`, then
  evaluates the resulting persisted state through the same replay path.

`HttpPriceResearchLiveRunner` is the concrete live adapter over the existing workspace
chat endpoint. The evaluator requires a clean Price Research evidence state for live
gold-benchmark runs, discovers the one new root Maestro turn created by that call, and
scores the resulting canonical workspace snapshot. Pre-existing prices therefore cannot
make a weak live run pass or interfere with source deduplication.

The evaluator is intentionally independent of AGY and provider-specific transcripts.
Canonical app state remains the source of truth: confirmed referential targets,
Price Observations, target-scoped comparability assessments, accepted price-basis
transformations, search receipts, turn/activity state, and report projections.

The live adapter returns only a `PriceResearchRunRef`. It does not duplicate Maestro's
lifecycle or introduce another agent runtime.

## Deterministic v1 quality metrics

Each benchmark target exposes, separately:

1. `sample_coverage`: direct observations versus the benchmark minimum;
2. `source_coverage`: distinct sources versus the benchmark minimum;
3. `evidence_auditability`: proportion of the primary sample with verified evidence,
   source identity/locator, supporting quote, and satisfied evidence assessment;
4. `basis_auditability`: proportion of the primary sample with an understood and
   accepted price basis, a comparable unit/value, and an auditable transformation when
   the source and target bases differ.

The aggregate score is the simple mean of the visible components. Pass/fail is stricter:
all benchmark minima and required auditability conditions must be satisfied. A high
component cannot hide a failure in another component.

Turn outcome, activity-event counts, and homologated/estimated search receipts are
diagnostics only. A `completed` turn is therefore not a quality acceptance criterion.

Every result also carries a deterministic `state_fingerprint`. Replay can optionally
require an expected fingerprint and fails if the persisted state has drifted. The linked
turn is diagnostic metadata; exact quality is defined by the canonical workspace snapshot
identified by the fingerprint.

## Elevator gold benchmark v1

`backend/app/price_research/benchmarks/elevators_gold_v1.json` encodes the current gold
case used in the ChatGPT Web comparison:

- target ordinal 3;
- target description must still identify an elevator in the 600/630 kg class;
- at least seven direct observations;
- at least seven distinct sources;
- auditable evidence for the primary sample;
- auditable monthly/comparable price basis (`MÊS`/equivalent).

The benchmark explicitly accepts elevators of similar capacity and does not require
literal product-spec identity. The maintenance scope must support the confirmed target,
including parts when applicable.

The app's current collection target of five observations remains an internal collection
policy. It does not redefine the benchmark: a persisted run with five valid observations
can satisfy the app collection target while still failing this seven-source gold
benchmark. This separation is covered by regression tests.

## Deliberate v1 limits

The scorer trusts the app's canonical admission decisions. It does not independently
re-read every source document to decide whether a quote is semantically faithful or
whether the model's comparability judgment is correct. That is deliberate: the first
goal is to obtain a reproducible effectiveness ruler over the product's own durable
contract, without adding another hidden LLM judge.

If later evidence shows that canonical admission can pass bad evidence, the harness can
add an orthogonal recall/ground-truth corpus or an auxiliary semantic evaluator. Such an
addition should remain diagnostic or separately scored until its reliability is proven.

Langfuse, if adopted, should consume this contract as an optional experiment runner or
visualization sink. It must not become the authoritative definition of Price Research
quality.

## Validation completed

- 10 dedicated evaluation tests pass, including replay/live schema equivalence, concrete
  HTTP live execution, clean-live-state enforcement, replay drift detection,
  score-relevant fingerprint coverage, monthly-basis enforcement, and the explicit
  five-versus-seven independence case.
- Focused Price Research regressions: 56 passed.
- Transformation payload fields used by basis auditability (`formula`, `result`,
  `provenance`, `evidence`) were verified against the canonical service payload.
- Final backend suite: 1601 passed, 12 skipped.
- Independent Standards/correctness and Spec reviews found no remaining material issues.

The implementation is ready for one organized commit. No Railway deployment or push is
part of this change.
