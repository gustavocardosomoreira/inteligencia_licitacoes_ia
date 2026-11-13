# Maestro: local deadlines and comparability units

Status: two focused fixes implemented and locally verified; the DEV research
stopped at a decision request without producing new observations. Earlier diagnostic patches are candidates, not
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

## DEV outcome observed at 14:27, November 12

The new turn reached `waiting_for_input` at 14:20:53. Its checkpoint said the
extractor was failing and requested a decision. The application chat additionally
stored `Erro: network error` at 14:21:23; that message is not a completed report.
The same deployment instance remained active. No new observations were added:
the workspace contained the same 12 observation IDs before and after the run.
No comparability tool event occurred, so the percentage-contract fix has not
received live behavioral validation.

A read-only query of DEV LLM logs for 17:06:23–17:21:24 UTC found 31 calls, all
using Nemotron: 19 succeeded and 12 failed. Eleven failures were explicitly
`LocalCompletionDeadlineExceeded` at approximately 30 seconds; one was an
OpenRouter/NVIDIA 503 reporting temporarily unavailable content safety screening.
There were no circuit-breaker skip rows or recorded 429 failures in that window.
At inspection, the circuit was closed with failure count zero. This supports the
local-deadline classification fix under real repeated failures, but does not
validate the overall research flow or establish rate limiting as the cause.

The extraction log also records `itens.0.unidade` as null, rejected because
`ItemExtraido.unidade` requires a string. This was visible repeatedly at 14:14:52
and 14:15:19. Rejecting the whole extraction for an unknown item unit is a separate
contract boundary to examine; any correction must preserve unknown data and must
not invent a unit or admit an observation into statistics without understanding
its commercial basis. The existing unimplemented `with_structured_output` path
continued to fall back to raw JSON.

Next work should address extraction itself: its local total-duration deadline
and the handling of incomplete model outputs. Use the captured document/payload
to validate a focused change rather than rerunning the entire research to
rediscover these failures. No further code changes or automatic research run were
made during this observation. The heartbeat is paused after reporting this
outcome; research acceptance remains unsuccessful.

## Local incomplete-unit correction and its limits

The user authorized extraction work and required questioning the design and its
premises before treating local fixes as root-cause resolution. The extractor
currently selects up to 15,000 source characters, prioritizing price passages.
Lack of RAG alone does not establish a context-window failure for this request.

A local patch now preserves an absent unit as null in `ItemExtraido`, including
the final returned item, rather than rejecting the complete response. Existing
PriceResearch admission still rejects unitless observations with a per-item
warning and admits complete items independently. No unit is invented. Two
end-to-end tool tests (one incomplete item; a mixed complete/incomplete response)
were red before the patch and green afterwards. The affected document extraction,
verification, tool and price-evidence suites passed: 57 tests. This patch has not
been deployed or tested with a live provider and is a tolerance correction.

Next, compare the original document, actual selected passages and output for
failed cases. Selection may have lost a unit/header or needed relationships;
this remains a hypothesis. Fixing the parser alone cannot restore omitted
information. Evaluate preserving source structure, additional retrieval and
simplifying nested inference based on that comparison.

## Source comparison: candidate 5347, proposal document 4

Read-only inspection of the same DEV AGY conversation found the extraction's
structured-error result at SDK step 25. Step 28 contains the subsequent document
read for candidate 5347, `contrato__4`, source
`pncp:00394494000136-1-000593/2023:contrato:00394494000136-2-000751/2023:4`.
The proposal is a one-page scanned PDF. Native pdfplumber extraction yields no
text; the preserved OCR text has 1,914 characters and contains the complete
commercial table: R$3,200.00 monthly, R$38,400.00 annually, R$96,000.00 over
30 months, for two elevators.

Reconstructing the existing 15,000-character selector from that preserved OCR
text yields 2,038 characters including source labels, zero pending passages, and
all three prices, the monthly heading, the 30-month period and the two-elevator
description. Do not reconstruct this OCR request from pdfplumber's empty text.
This is a reconstruction of the selection, not a captured internal HTTP payload.
The full internal model response was not persisted; the schema error establishes
a null unit, but its exact reasoning or complete JSON cannot be recovered.

Therefore oversized input, lack of RAG and lost passages do not explain this
particular structured-extraction failure. Other documents still require their
own evidence. Unit interpretation also concerns commercial basis: a monthly
price for two elevators is not automatically a price per elevator/month.

Step 33 subsequently associates the same candidate/document with a different
contract and R$280/R$385 monthly prices, neither present in the preserved source.
This proves an association inconsistency in the attempted tool arguments; it
does not establish whether the origin is model interpretation or tool/result
attribution. No such prices were persisted during this run. The supplied
`contexto_maestro` is currently not used by the internal extraction prompt, so
passing more narrative to the same tool is not a demonstrated repair path.

The live issue #167 was read again. It explicitly documents that quote
verification accepts all quotes and requires eval evidence before replacing that
placeholder. This is not a demonstrated cause of the 30-second deadlines. It is
a material limit on safely admitting source facts and on claiming that a price
has been grounded. Quote matching alone would also not establish that every
structured amount/unit correctly corresponds to the quoted text.

Proposed execution change, announced to the user but not implemented: let the
Maestro interpret source material through AGY and submit structured source facts
to a deterministic, source-bound tool reusing PriceResearchCases admission,
idempotency and eligibility. Evaluate quote/source binding against the real
cross-candidate example and OCR cases under #167 before enabling this path.
The proposal removes the mandatory second inference rather than adding retry
layers. It does not authorize silently weakening evidence rules, auto-converting
prices or implementing broad RAG. No application code, provider setting, live
model call or deployment was changed during this comparison.

## ADR review supersedes the preliminary architecture recommendation

The user asked whether the proposed arrangement was already intended by the
ADRs. Reading ADR-005 in full establishes that extraction inside deep tools is
intentional: it explicitly specifies RouterLLM structured output with Pydantic
and prompt-based JSON fallback, and seeks to avoid importing large documents
into the parent Maestro's working context. ADR-009 assigns orchestration to AGY;
that is distinct from prohibiting specialized inference inside a tool. ADR-014
also retains lightweight-model grounded extraction.

The current flow already has Maestro orchestration, specialized tool extraction
and deterministic capability-owned admission. The preliminary proposal changes
who interprets the document, not whether the application owns persistence.
Transferring all extraction to the Maestro would require an explicit architecture
decision and comparative evidence. That proposal is suspended as the recommended
implementation; no such application change was made.

The Router currently does not implement `with_structured_output`, so the primary
path named by ADR-005 always reaches its permitted JSON fallback. Evaluate this
capability gap and the observed operation deadline/data-contract failures within
the existing extraction boundary first. Absence of native structured output is
not itself proof that it caused a particular missing unit or timeout.

Issue #167 changes the verification seam after extraction output is generated
and parsed. The current timeout and null-unit failures occur earlier. #167 can
address false evidence quotes under either architecture, but it explicitly
excludes validating every structured numeric operand against the quoted text.
It therefore cannot be presented as a direct remedy for earlier execution
failures or as a complete fix for cross-candidate amount attribution.

Recommendation: preserve the accepted extraction architecture while validating
its execution/contract corrections, and assess #167 with the captured source/OCR
cases as evidence-quality work. No defensible numerical probability ranks #167
against the architecture proposal because they target different failure modes.
