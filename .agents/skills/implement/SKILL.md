---
name: implement
description: "Implement a piece of work based on a spec or set of tickets."
disable-model-invocation: true
---

Implement the work described by the user in the spec or tickets. Edit only the necessary code, take no shortcuts, and respect the spec fully.

Use /tdd where possible, at pre-agreed seams.

Run typechecking regularly, single test files regularly, and the full test suite once at the end.

Before triggering `/code-review`, you MUST spawn a Strict QA and Spec Auditor subagent using `invoke_subagent` (e.g., using a larger model if needed). Give it the full spec/issue requirements and instruct it to relentlessly audit your work for shortcuts, incomplete features, missing interactive states, layout shifts, or deviations from the spec. Address and fix all flaws reported by the auditor. Do not stop until the auditor is fully satisfied.

Once the auditor is satisfied, use `/code-review` to review the work, and interactively fix any mistakes it points out until it approves.

Commit your work to the current branch.
