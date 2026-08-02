# Inteligência de Licitações IA - Agent Rules

## Docs Navigation
Backlog & Features: `docs/roadmap/planned_features.md` (see `docs/agents/domain.md`).
Docs Structure: Technical docs in `docs/architecture/`. Keep `docs/` updated as decisions evolve.

## Subagent & Orchestration Rules
Use specialized subagents per domain/role for clear ownership boundaries, safer tool permissions, isolated testing, and easier iteration. 
Use a single subagent only for small, stable scopes or initial MVPs.

## Agent Skills

### Issue Tracker
Issues and PRDs live as GitHub issues (using the `gh` CLI). See [issue-tracker.md](file:///c:/Users/gusta/Documents/Antigravity%20Projects/inteligencia_licitacoes_ia/docs/agents/issue-tracker.md).

### Triage Labels
Standard 5-label triage vocabulary (needs-triage, ready-for-agent, etc.). See [triage-labels.md](file:///c:/Users/gusta/Documents/Antigravity%20Projects/inteligencia_licitacoes_ia/docs/agents/triage-labels.md).

### Domain Docs
Single-context documentation layout rules for glossary and ADRs. See [domain.md](file:///c:/Users/gusta/Documents/Antigravity%20Projects/inteligencia_licitacoes_ia/docs/agents/domain.md).

