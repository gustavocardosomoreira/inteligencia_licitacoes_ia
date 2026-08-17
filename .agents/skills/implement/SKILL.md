---
name: implement
description: "Implement a piece of work based on a spec or set of tickets."
disable-model-invocation: true
---

Implement the work described by the user in the spec or tickets. Edit only the necessary code, take no shortcuts, and respect the spec fully.

Use /tdd where possible, at pre-agreed seams.

Run typechecking regularly, single test files regularly, and the full test suite once at the end.

Once implementation and tests pass, launch a **Strict Lead QA & Architectural Auditor Subagent** with full context of the issue, spec, and conversation. The auditor must aggressively check for any shortcuts (e.g. static UI stubs, unhandled touch/mobile ergonomics, layout shifts, hardcoded mocks, or shallow tests). Interactively remediate all findings until the auditor subagent certifies 100% unconditional satisfaction.

Once the auditor subagent approves, use /code-review to review the work, and interactively fix any mistakes it points out until it approves.

Commit your work to the current branch.
