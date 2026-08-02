# Inteligência de Licitações IA - Agent Rules

## Docs Navigation
Backlog & Features: `docs/roadmap/planned_features.md` (see `docs/agents/domain.md`).
Docs Structure: Technical docs in `docs/architecture/`. Keep `docs/` updated as decisions evolve.

## Subagent & Orchestration Rules
Use specialized subagents per domain/role for clear ownership boundaries, safer tool permissions, isolated testing, and easier iteration. 
Use a single subagent only for small, stable scopes or initial MVPs.

## Agent skills

### Issue tracker

Local Markdown files under `.scratch/`. See `docs/agents/issue-tracker.md`.

### Triage labels

Default canonical labels. See `docs/agents/triage-labels.md`.

### Domain docs

Single-context layout. See `docs/agents/domain.md`.
