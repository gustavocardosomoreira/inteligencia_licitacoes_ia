# Maestro: local deadlines and comparability units

Status: two focused fixes implemented and locally verified; full DEV research
acceptance remains pending. Earlier diagnostic patches are candidates, not
accepted explanations for every historical failure.

## 1. A local deadline incorrectly marked the shared provider unavailable

The captured Nemotron replay contained repeated extraction failures at exactly
30 seconds. The existing investigation recorded the provider circuit opening
after three failures and subsequent Maestro calls being skipped. A neighboring
successful extraction took 29.448 seconds. This does not establish a 429 or prove
that every interrupted extraction would succeed with more time.

The synchronous Router wraps completion in LiteLLM's hard wall-clock timer.
That wrapper previously raised the same exception type as a provider timeout,
and the Router counted it against the global provider circuit. An operation's
local budget could therefore disable unrelated work on the same model.

`566ea3d` supplies a distinct exception to the existing LiteLLM timer and records
that local failure without marking the provider unhealthy. Provider-reported
timeouts, 429s, and 503s retain the shared circuit policy. No provider setting or
timeout was changed. This fixes amplification; slow extraction can still fail.

Regression: `test_local_extraction_deadlines_do_not_disable_maestro_provider`
uses the real Router, deadline wrapper and circuit with simulated inference.
Before the fix, three expired operations produced OPEN and failed the assertion.
Afterwards the same model serves a subsequent Maestro request. Negative controls
verify that provider Timeout, RateLimitError and ServiceUnavailableError still
open the circuit. Router/circuit/config validation had 35 passes and one Windows
socket failure in an existing HTTP retry test; rerunning that failed test alone
passed. This limitation is recorded rather than treating the first run as green.

## 2. High semantic comparability was stored as less than one percent

Baseline workspace: `2abb1452-09d0-47f7-8758-fc05f9ecd2a3`.
Conversation: `099bf121-6990-4c79-b221-19254f05cfd2`.
Turn: `2c8c6192cbcf4fc49654bf811c7a4177`.

The baseline reached a Research Decision Request at 10:16:20 on November 12,
2026 (America/Sao_Paulo). It was waiting for input, not still running inference.
The request described seven extracted observations but insufficient compatible
sources. Reading the persisted assessments revealed:

| Candidate | Observation | Stored score | Stored status |
| --- | --- | --- | --- |
| 5313 | c8b1a99a-a320-49b2-ae80-59b57c01859b | 0.9 | incompatible |
| 3894 | 4ee7eb1c-6555-4943-a74e-7dbaf3bae6b1 | 0.85 | incompatible |
| 5355 | 7df76435-0480-47ec-b26c-dd9b7e48b5c4 | 0.9 | incompatible |

All three rationales described high comparability; evidence, unit and price
basis flags were true. The policy correctly interpreted the numbers on its
canonical 0–100 scale (ADR-012). The agent-facing tool exposed an unqualified
`score: float`, with no scale in its description. This made the boundary
ambiguous. The observations' economic comparability and price-basis judgments
still require assessment; this finding does not automatically validate them.

`8445167` names the required tool argument `score_percent` and describes the unit
explicitly: 90 means 90%, not 0.90. The skill uses the same terminology. The
domain/API/storage score and thresholds are unchanged. Old assessments are not
rewritten or multiplied automatically. Fresh conversations consume the new
schema; historical tool calls using the old argument are not a migration target.

Regression uses AGY's actual callable-to-schema converter. It failed before the
fix because only `score` was required. It now verifies that the required
percentage argument and its scale description reach the generated tool schema.
The schema regression and price-evidence suite passed (31 tests). A model's
correct use of the contract still requires live validation.

## Issue compatibility and acceptance

The current open issues were read from GitHub. #89 retains RouterLLM as the
single routing/circuit boundary; the fix does not introduce another router.
#98 points to the delivered price-evidence capability. #71 retains target-five,
minimum-three and decision requests when a material choice is needed. #167's
quote-verification work is explicitly a future evaluation decision, and is not
silently implemented here. Neither fix changes these contracts.

DEV deployment `865b3bb0-50c0-4fa3-a18d-441a9897fa21` reached SUCCESS. A fresh
conversation was created and the research request sent through the frontend:
`800c82a7-17da-4b9b-af07-a5aee718d846`, turn
`0aac121c00a64badaa582e7236962d6d`, started at 14:06:23 America/Sao_Paulo.
Nemotron remains the only enabled provider. The affected domain-tool, skill and
document-tool suites passed after the contract fix (31 tests).

Full acceptance requires this fresh DEV conversation using the stored provider
configuration, valid persisted price assessments, and a final research outcome.
Deployment success or a completed chat alone is insufficient. The earlier broad
patch set must not be merged under the label of a RAM-only correction.
