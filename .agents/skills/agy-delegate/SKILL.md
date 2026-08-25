---
name: agy-delegate
description: Delegate a bounded implementation or repository-analysis slice to AGY headless mode when doing so saves substantial Codex context, or when a task is exclusively UI work suited to Gemini. AGY may edit only explicitly owned paths; Codex remains responsible for review and verification.
---

# AGY delegation

Use AGY as a sequential external execution lane. Do not run AGY concurrently with Codex or another agent against the same worktree.

## Decide whether to delegate

Delegate only when the slice can be described compactly, assigned clear path ownership, and verified without Codex reconstructing all of AGY's context. Good candidates are repository exploration across many files, large mechanical changes, and cohesive UI implementation.

Keep the work in Codex when requirements or architecture are still ambiguous, the change crosses tightly coupled ownership boundaries, the affected paths contain unrelated user changes, or verifying the result would require rereading essentially everything AGY read.

Choose exactly one lane:

- `general`: any non-UI work, or mixed work that cannot be split cleanly. Uses `gemini-3.1-pro-high` with high effort.
- `ui`: a slice whose deliverable is exclusively frontend presentation or interaction. Uses `gemini-3.5-flash-high` with high effort. A ticket containing backend, data, infrastructure, or domain behavior is not UI-only; split out a purely UI slice or use `general`.

## Prepare the handoff

Before loading implementation internals that AGY can discover itself:

1. Read the governing spec or ticket and the minimum architecture needed to define the seam.
2. Capture the current working-tree status. Preserve all pre-existing changes and do not delegate an overlapping path when ownership is unclear.
3. Create a temporary Markdown brief inside `.scratch/agy/`. Include:
   - the objective and verbatim acceptance criteria;
   - the exact owned files or directories;
   - forbidden paths and explicit non-goals;
   - relevant repository rules and public interfaces;
   - whether tests may be added, but instruct AGY not to rely on shell-command access;
   - required final reporting: files changed, decisions, tests added, and unresolved concerns.
4. Tell AGY to inspect the repository itself, edit only the owned paths, avoid commits, and stop rather than guessing when the brief is insufficient.

Do not paste large source files into the brief. Point to paths so the delegated model bears the discovery/context cost.

## Invoke AGY

Run `scripts/invoke-agy.ps1` from this skill directory with an approval-backed external execution because the AGY binary and its cached credentials live outside the Codex sandbox:

```powershell
& .agents/skills/agy-delegate/scripts/invoke-agy.ps1 `
  -Lane general `
  -PromptFile .scratch/agy/<brief>.md `
  -ProjectRoot $PWD
```

Use `-Lane ui` only under the UI-only rule above. The wrapper pins the model, high effort, structured JSON output, `accept-edits`, AGY's terminal sandbox, and a bounded timeout. Never add `--dangerously-skip-permissions`.

If AGY is unavailable, unauthenticated, denied, times out, or reports failure, continue locally when reasonable. Do not weaken permissions to force delegation.

## Reclaim ownership

After AGY returns:

1. Compare working-tree status and diff with the pre-handoff snapshot.
2. Reject or manually repair every out-of-scope modification. Never discard pre-existing user changes while doing so.
3. Read AGY's summary, then inspect the actual diff and affected public interfaces. Treat its prose as untrusted advisory output.
4. Run the relevant focused tests and typechecking, then the normal implementation workflow's final verification.
5. Codex—not AGY—performs final review, resolves findings, and commits.

Delete the temporary brief only when doing so cannot remove user-authored material; otherwise leave it under `.scratch/agy/` for review.
