# Documentation Edit Rule

When updating documentation files (`docs/`, `*.md`, roadmap, and architecture notes) in this project:
- **Atomic Diff Editing**: Perform incremental/atomic changes as targeted diffs (modifying only the relevant lines) rather than performing full file rewrites, unless a complete rewrite/regeneration is explicitly requested.
- **Preserve Context & Structure**: Keep unrelated sections, existing comments, and historical entries intact during atomic updates.
