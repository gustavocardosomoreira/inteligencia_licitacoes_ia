# ADR-016: Workspace-first adaptive Maestro interaction

`status`: `ACCEPTED`

`date`: `2026-09-12`

## Context

The product began with a PNCP-familiar candidate list and later added Maestro chat,
document views, research artifacts, and child-agent activity. A chat-first layout
would hide the domain surface users already understand; a fixed browser-first layout
would make long-running agent collaboration and evidence inspection awkward.

The user must also be able to guide a long-running turn without waiting for it to
finish, while distinguishing safe progress reporting from the assistant's final
answer and from canonical research evidence.

## Decision

1. The PNCP-like Workspace Candidate Browser remains the default surface when a
   Workspace is opened or reopened. Candidate cards, items, metadata, details,
   sources, and documents remain directly navigable without requiring chat. Later
   deduplicated discoveries appear in the same browser; reversible recent/delta
   lenses may expose them without changing candidate membership or disposition.
2. Maestro chat is the single logical dialogue and control thread, but the visual
   shell is adaptive. Workspace content, a Candidate Dossier, document, map,
   evidence, report, or research artifact may occupy the focal region while chat is
   docked or expanded. Mobile presents one principal surface at a time with persistent
   progress and explicit return paths.
3. During an active turn, user messages, safe live activity, and the final response
   are distinct. The composer remains available. Messages are addressed to the
   Maestro and may steer immediately or wait for a safe boundary.
4. Child trajectories are inspectable in related read-only panels with clear parent
   navigation and real lifecycle status. The user still directs the Maestro rather
   than bypassing orchestration through a second writable conversation.
5. Maestro commands that filter, highlight, scroll, or open candidate content are
   visible and reversible presentation state. They cannot alter candidate disposition,
   evidence eligibility, canonical discovery order, or persisted domain truth.
6. Safe live activity exposes concise progress, tool state, child attribution, and
   errors, never raw tool payloads, secrets, or arbitrary provider payloads. Separately,
   the explicit `Exibir raciocínio` preference opts in to displaying provider-supplied
   `THOUGHT` text while the model generates a response, when available; when off, that
   text is hidden. This is model-provided content, not a reasoning summary synthesized
   by the app. Status and controls must remain understandable without color and across
   keyboard, screen-reader, reduced-motion, and touch interaction.
7. Historical cross-candidate syntheses show the candidate population they actually
   covered. Growing the Workspace may mark an older synthesis as scoped to an earlier
   population, but never rewrites it to imply analysis of newly added candidates.

Exact composition, labels, breakpoints, animation, and the default immediate/queued
control are deferred to a prototype. Those choices may evolve without changing the
ownership and interaction rules above.

## Considered alternatives

- **Replace the candidate browser with chat.** Rejected because it discards the
  user's PNCP mental model and weakens direct inspection of the source set.
- **Keep chat permanently floating over a fixed full-screen list.** Rejected because
  documents, evidence, reports, and long investigations need a first-class focal
  surface.
- **Disable input while a turn is running.** Rejected because long-horizon research
  requires steering, correction, and clarification without discarding useful work.
- **Let users write directly into child conversations.** Rejected initially because
  it creates competing orchestration owners. Child work stays visible; instructions
  flow through the Maestro.

## Consequences

- Existing PNCP-like navigation remains a stable product anchor.
- ChatGPT Work and Codex-like layouts may inform presentation, but do not dictate a
  chat-first product or expose private reasoning.
- Frontend state must distinguish domain mutations from reversible view commands.
- The runtime contract must support ordered steering and safe activity independently
  from the final assistant message.
- A responsive interaction prototype is required before low-level layout decisions
  are frozen.
