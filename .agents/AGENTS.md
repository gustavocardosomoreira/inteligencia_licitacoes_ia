# Inteligência de Licitações IA - Agent Rules

## Workstation Environment & Tooling Rules
This workstation has both local and global Python environments. To execute Python packages (such as `pytest`, `pip`, etc.):
* **Command Execution**: Always use the virtual environment's python interpreter directly:

  `backend\venv\Scripts\python.exe -m <package_name> <args>`

## Feature Development & Testing Rules
* **Test Coverage Expansion**: When implementing any new feature, always evaluate and verify if unit/integration test coverage needs to be expanded to cover the new functionality and edge cases.

## Documentation Rules
* **Keep Documentation Up-to-date**: When designing new workflows, implementing features, or resolving architectural decisions, always explore the `docs/` directory (especially `docs/architecture/` and `docs/roadmap/`). Integrate your new findings into the existing documents rather than creating isolated or redundant files. Ensure the project's macro-architecture and feature guidelines remain centralized and fully up-to-date.

## Subagent & Teamwork Orchestration Rules
* **Use Subagent Teams for Complex Tasks**: When executing complex feature implementations, conducting deep architectural/technical discussions, or when the user requests a comprehensively complete analysis, proactively invoke specialized subagents (`invoke_subagent`) to parallelize tasks, conduct thorough research, and execute isolated verification.

## Agent skills

### Issue & Feature Tracker

Features, tasks, and bug backlogs live in `docs/roadmap/planned_features.md`. See `docs/agents/domain.md`.

### Domain & Architecture Docs

Single-context layout with technical architecture docs in `docs/architecture/`, knowledge base in `data/knowledge_base/`, and feature roadmaps in `docs/roadmap/`. See `docs/agents/domain.md`.



