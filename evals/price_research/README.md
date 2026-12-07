# Price Research evaluator

This directory is an evaluation module, not part of Maestro's runtime policy.

The evaluator owns immutable JSON packets and never uses the live Workspace/database as
evaluation truth. The app is visible only through:

- `backend/app/price_research/evaluation_export.py` for one-way read-only capture;
- `backend/app/price_research/evaluation_adapter.py` for deterministic replay.

From the repository root:

```text
python -m evals.price_research.cli validate <packet.json>
python -m evals.price_research.cli replay <packet.json>
python -m evals.price_research.cli semantic-case <packet.json> [--baseline <packet.json>]
python -m evals.price_research.cli capture --workspace-id <id> --case-id <id> --run-id <id> [--conversation-id <id>] [--turn-id <id>]
```

`capture` requires the backend's normal `DATABASE_URL` environment and performs reads only.
Packets are append-only under `evals/price_research/cases/<case_id>/runs/` by default.

Use normal tests for ordinary changes, replay for relevant deterministic behavior changes,
a new focused agent execution plus semantic judging for Maestro behavior changes, and a
full live research only for meaningful integration milestones.
