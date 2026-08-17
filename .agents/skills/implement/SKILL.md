---
name: implement
description: "Implement a piece of work based on a spec or set of tickets."
disable-model-invocation: true
---

Implement the work described by the user in the spec or tickets. Edit only the necessary code, take no shortcuts, and respect the spec fully.

Use /tdd where possible, at pre-agreed seams.

Run typechecking regularly, single test files regularly, and the full test suite once at the end.

### Mandatory Multi-Stage Review & Strict QA Audit Loop
1. **Parallel Code Review**: Use `/code-review` to run parallel Standards and Spec subagents on the git diff.
2. **Strict QA & Spec Auditor Subagent**: Spawn a dedicated **Strict Lead QA & Architectural Auditor Subagent** with full context of the issue, spec, and user conversation.
   - Instruct the subagent to actively scrutinize for:
     - **Shortcuts & Gaps**: Fake/static UI elements, unhandled touch/mobile gestures, missing safe-area insets, layout shifts (CLS).
     - **Spec Fidelity**: Missing dynamic backend options, hardcoded stubs, unhandled edge cases.
     - **Test Thoroughness**: Shallow mocks, missing user interaction assertions.
   - **Iterative Fix Loop**: The implementer MUST fix every single finding raised by the auditor subagent and re-run tests until the auditor grants **100% unconditional approval / full satisfaction**.

Commit your work to the current branch.
