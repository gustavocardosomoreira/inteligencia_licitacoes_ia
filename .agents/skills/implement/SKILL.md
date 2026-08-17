---
name: implement
description: "Implement a piece of work based on a spec or set of tickets."
disable-model-invocation: true
---

Implement the work described by the user in the spec or tickets. Edit only the necessary code, take no shortcuts, and respect the spec fully.

Use /tdd where possible, at pre-agreed seams.

Run typechecking regularly, single test files regularly, and the full test suite once at the end.

Once implementation is done and tests pass, you MUST spawn a Strict QA & Spec Auditor subagent using `invoke_subagent`. Prompt this subagent to relentlessly audit your work against the spec and check for ANY shortcuts or incomplete features. Interactively fix any flaws it points out. DO NOT PROCEED until this auditor subagent gives 100% unconditional approval.

After receiving the QA Auditor's approval, use /code-review to perform the final standards and architecture review, and interactively fix any mistakes it points out until it approves.

Commit your work to the current branch.
