---
name: implement
description: "Implement a piece of work based on a spec or set of tickets."
disable-model-invocation: true
---

Implement the work described by the user in the spec or tickets. Edit only the necessary code, take no shortcuts, and respect the spec fully.

Before loading implementation internals, decide whether a bounded slice should be delegated through `/agy-delegate`. Delegate when AGY can absorb a materially token-heavy discovery or implementation slice behind clear path ownership and Codex can cheaply verify the result. Also prefer delegation for a cohesive UI-only slice. Do not delegate merely to add another opinion.

Use the AGY lanes exactly as defined by `/agy-delegate`:

- General, backend, infrastructure, data, domain, or inseparable mixed work uses Gemini 3.1 Pro High with high effort.
- Exclusively UI presentation or interaction work uses Gemini 3.5 Flash High with high effort. Split mixed tickets so Flash never owns non-UI behavior.

AGY may edit its explicitly assigned paths. Run it sequentially, preserve pre-existing worktree changes, inspect its actual diff, reject out-of-scope edits, and retain responsibility for tests, review, fixes, and the commit. If delegation would require Codex to reconstruct the same context to verify it, implement locally instead.

Use /tdd where possible, at pre-agreed seams.

Run typechecking regularly, single test files regularly, and the full test suite once at the end.

Before triggering `/code-review`, you MUST spawn a Strict QA and Spec Auditor subagent using `invoke_subagent` (e.g., using a larger model if needed). Give it the full spec/issue requirements and instruct it to relentlessly audit your work for shortcuts, incomplete features, missing interactive states, layout shifts, or deviations from the spec. Address and fix all flaws reported by the auditor. Do not stop until the auditor is fully satisfied.

Once the auditor is satisfied, use `/code-review` to review the work, and interactively fix any mistakes it points out until it approves.

Commit your work to the current branch.
