# Agent harness prompt references for issue #94

Date: 2026-09-12

Purpose: preserve the prompt material used as behavioral precedent while designing resumable Deep Analysis/subagent behavior. These prompts are reference material, not normative product requirements by themselves.

## Preserved sources

### Antigravity (AGY) prompt capture

- Raw capture supplied by the user: `prompt agy.txt` at the repository root.
- Preserve that file verbatim as the primary local snapshot. It contains the captured AGY system prompt plus the surrounding example conversation that exposed the harness behavior.
- Relevant behaviors visible in the capture include first-class subagents, conversation identity, inter-agent messaging, locally persisted conversation transcripts, and transcript-based resumption/inspection.

The product lesson for #94 is behavioral rather than implementation-specific: a child investigator should be treated as a resumable conversation/trajectory when possible, while the Workspace-owned research state remains independent from the lifetime of that conversation.

### Codex / codex-chatgpt-web prompt and compaction behavior

- Versioned source supplied by the user: `miuuyy/codex-chatgpt-web`, commit `e85e3693fdb4e3e033348c08df0298c20fcdb612`, `src/adapters/chatgpt-web/prompt.ts`.
- Related compaction source inspected from the same codebase: the bridge mirrors native Codex local-compaction semantics and retains recent user context alongside the compacted summary where transport permits.

The compact prompt preserved there is:

```text
You are performing a CONTEXT CHECKPOINT COMPACTION. Create a handoff summary for another LLM that will resume the task.

Include:
- Current progress and key decisions made
- Important context, constraints, or user preferences
- What remains to be done (clear next steps)
- Any critical data, examples, or references needed to continue

Be concise, structured, and focused on helping the next LLM seamlessly continue the work.
```

This is the preferred precedent for #94 checkpoint semantics: compaction is a transport/resumption aid, not a replacement for the richer original investigation history and not a Research Finding.

## Behavioral conclusions already accepted in the #94 grill

- While the child conversation remains healthy, resume the conversation itself; it is richer than a prematurely serialized state object.
- A compact checkpoint becomes important when context pressure, age, cross-conversation resumption, or another boundary makes direct replay inefficient.
- The investigation must remain resumable even when the original Maestro conversation changes or disappears. Prefer the same child conversation when the harness permits it; otherwise continue through an explicitly linked successor seeded from checkpoint + trusted Workspace knowledge.
- "Live investigation state" is best treated as a view over the current child conversation, the latest checkpoint, trusted Findings/evidence, and open questions rather than as a rigid object rewritten after every thought.
- Research Findings remain auditable conclusions with source provenance. They should additionally retain provenance to the investigation/child/checkpoint that produced them so a user can inspect the originating read-only child transcript when useful.
- The user's interaction remains Maestro-first. The child transcript is inspectable in a read-only side panel, analogous to Codex/AGY, rather than becoming a second command surface.

## Related repository note

See `docs/research/2026-09-11-issue-94-subagent-context-vs-research-findings.md` for the broader distinction between conversational continuity, checkpoints, Research Findings, and capability-owned durable research state.
