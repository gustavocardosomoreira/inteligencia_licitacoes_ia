# #188 — premature closure prevented research resumption

## Observed outcome

Railway DEV ran `7ed94f5`. Workspace
`2abb1452-09d0-47f7-8758-fc05f9ecd2a3`, conversation
`27435a4a-9448-4b63-b682-08ec5b650fcf`, turn
`a2d2295edc0c4bd2b6496661bfa9cc3c` completed on 2026-11-14
at 18:25:59 America/Sao_Paulo. The persisted activity contains
`consultar_pesquisa_precos -> registrar_sintese_pesquisa_precos -> completion`,
without document research. The response reported terminal-boundary tool denials.
This was not a successful effectiveness acceptance.

## Demonstrated defect

The #188 continuation treated an attempted model finish, with only the canonical
synthesis obligation outstanding, as proof that evidence gathering was complete.
It then denied every tool except `registrar_sintese_pesquisa_precos`.
Consulting state also bootstraps a Price Research Investigation, making that
synthesis obligation applicable to ordinary research turns.

A local differential probe of the production continuation/hook functions allowed
resumed document reading at `b6f7e35` and denied it at `7ed94f5`.
The runtime regression now models a premature finish followed by a state query,
document reading and canonical synthesis. Before the fix it failed because the
state query never executed; after the fix both reads and synthesis execute.
The provider is a deterministic local double; no external model is called.

## Correction and boundaries

Remove the terminal-only flag, restrictive continuation prompt and pre-tool veto.
Retain the existing continuation and mandatory canonical synthesis obligation,
including authorization, steering and explicit user tool-cardinality guards.
The agent may continue gathering evidence before recording its final synthesis.
No new planner, stopping budget, schema change or model/configuration change is
introduced.

The former test required zero state reads after a premature finish and therefore
protected the defect. Its replacement verifies actual resumed tool execution.
This proves removal of the veto, not research quality or the reason the model
initially attempted to finish. The five-observation default versus an explicit
request for seven remains a separate possible influence, not a demonstrated cause.

## Acceptance status

Local validation: 111 tests passed across `test_railway_agy_runtime.py`,
`test_maestro_antigravity_sdk.py`, `test_active_turn_steering_149.py`,
`test_price_source_tools.py` and `test_price_research_skill_contract.py`.

#188 was reopened. Local regression and Railway DEV research are separate gates.
Keep the issue open until the new real result has been assessed. Completion alone
does not establish recovery of comparable sources or correct monthly price bases.
The previous #188 final-version acceptance began with satisfied targets and did
not validate a fresh pending-target research case.
