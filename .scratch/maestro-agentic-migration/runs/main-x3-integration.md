# Maestro X3 main integration

- Integration worktree: `codex/maestro-x3-main-integration`, based on `origin/main`
  `5474ced31638c2872fed42c1d0171131d3a89267`.
- X3 source: `8f3a87ab9fca3603a5e991165759e197f58b6c5f`.
- Kept the existing deployed Alembic chain through `f181b8c9d0e1`; added readiness
  and queue migrations on the parallel X3 chain and a no-op merge revision
  `f182c3d4e5f6`. A regression test was first run red on Alembic `MultipleHeads`,
  then green after adding the merge revision.
- Conflict resolution preserved the main/runtime lazy-import changes, T00 finalizer
  behavior, X3 readiness/queue behavior, and both sides' lease tests as separate
  modules. Two endpoint consumers now retain and close their guarded iterator so an
  exception still records successful cleanup before the durable finalizer releases
  the lease.
- Validation on the combined candidate: 101 focused backend tests passed, 5 skipped;
  514 frontend tests passed; frontend production build passed; Oxlint completed with
  warnings; `git diff --check` passed. A disposable local PostgreSQL 16 database
  upgraded from empty schema to the merged Alembic head, and two independent processes
  racing to acquire one conversation produced exactly one lease owner.
- Railway DEV schema was not directly queried: the Railway SSH tunnel disconnected
  before a read-only version query could complete. The current deployment is based on
  `5474ced`; no Railway migration, deployment, or data/configuration change has yet
  occurred. Main's primary checkout remains untouched because it has unrelated dirty
  work; this integration branch is ready for explicit commit/push/deploy steps.
