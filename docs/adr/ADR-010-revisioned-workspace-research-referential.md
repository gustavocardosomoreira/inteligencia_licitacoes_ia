# ADR-010: The workspace owns a revisioned research referential

`status`: `ACCEPTED`

The authoritative understanding of a research need is a workspace-owned, immutable sequence of confirmed referential revisions synthesized from free text, a TR, planning documents, and user clarification. Conversations may propose changes but do not own this state; deleting chat cannot delete the referential. Every triage, analysis, evidence observation, and report records the revision and source hashes that produced it, and a material revision marks affected results stale instead of overwriting them. This costs additional versioning and freshness logic, but preserves collaborative evolution, reproducibility, and research state across conversations.
