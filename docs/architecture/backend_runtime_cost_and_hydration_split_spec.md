# Backend runtime cost and hydration split — implementation spec

`status`: `RAILWAY DEV VALIDATED — split active in DEV`

`date`: `2026-11-22`

`branch at audit`: `codex/fix-idle-resources-20261118`

## Purpose

Reduce the Railway cost of the application without changing product behavior. The
target shape has two independently sleepable deployables in the same Railway
project/environment:

1. the existing Python web/API process, optimized for a small cold/idle footprint and
   allowed to sleep quickly when the user is inactive; and
2. a minimal hydration runtime that can remain awake for long drains without keeping
   FastAPI, Maestro, document tooling, or the rest of the application resident.

This spec is the canonical implementation sequence for the previously discussed
actions **1–4 and 8**. It supersedes the sequencing and architecture-choice portions
of [minimal_hydrator_execution_plan.md](minimal_hydrator_execution_plan.md). That
document remains normative for the hydration compatibility matrix, failure cases,
benchmark corpus, pacing, cache semantics, foreground priority, and rollback details
unless this spec explicitly changes them.

Implementation and DEV split validation were completed after authorization on
2026-11-21. Production remains immutable. The separate PostgreSQL recovery
corrections and unverified acceptance gates are recorded in the
[validation record](../research/postgres_sleep_validation.md).

## Accepted direction

The delivered implementation followed the sequence below; it is not an open work queue.
Go remains conditional on new measurements:

1. remove avoidable import/package startup cost from the Python API;
2. narrow the oversized workspace HTTP composition and lazy-load rarely used
   implementations;
3. measure the optimized API baseline again;
4. extract hydration behind a process-independent seam with PostgreSQL coordination;
5. run a minimal Python hydrator first;
6. compare/port the hydrator to Go when the Python result or projected always-on cost
   justifies it;
7. integrate the chosen hydrator so the API can sleep independently while hydration
   continues.

The whole product is **not** being rewritten. C, C++, Rust, a replacement web stack,
and a full Go backend are outside this work. They can be reconsidered only if the
independent-sleep architecture fails to solve the measured cost problem.

The API and hydrator may share PostgreSQL as canonical storage, but they do not share
an in-process queue, lock, singleton, or Python object. The hydrator must not call the
Python API for each selection, acquisition, cache write, or completed unit; doing so
would keep the heavier API awake and defeat the economic purpose of the split.

## Implementation evidence — 2026-11-21

The local implementation now satisfies the split design. Startup/import work reduced a
fresh Windows `main` process from the audited **105.50 MiB** baseline to **92.1–92.3 MiB**.
The standalone Python hydrator imports at **39.8–39.9 MiB** and deliberately excludes FastAPI,
SQLAlchemy, Pydantic, requests, Maestro/AGY and document/report tooling from its process.

The split-runtime integration was run against a disposable database created, migrated
and dropped on the real Railway DEV PostgreSQL. With API and hydrator as separate local
processes it proved: one executor fencing token, coalesced durable wake generations,
foreground preemption of new background PNCP admissions, API termination while hydration
continued, independent drain completion, five successful cache-resource rows, and no
embedded scheduler import in external mode. In that Windows+tunnel run the hydrator used
**48.34 MiB average / 48.37 MiB peak RSS while draining**, **48.25 MiB average RSS while
idle**, **0.00335 vCPU average while draining**, and sampled **0 vCPU while idle**.

Regression gates after the implementation are green: backend **1619 passed / 11 skipped**;
frontend **43 files / 470 tests passed**, lint has warnings only, and the production build
completes.

### Railway DEV evidence

The split is active in Railway DEV. The hydrator is a separate service built from
`backend/Dockerfile.hydrator` through `RAILWAY_DOCKERFILE_PATH`, with only psycopg and
its direct dependencies installed. It shares the DEV PostgreSQL canonical state and uses
the private Railway network plus a shared bearer token for wake dispatch. Production was
not changed.

Measured Linux/Railway behavior during a real global drain:

- API while awake: about **103.0 MB** by Railway metrics; PID 1 was **101,224 kB RSS**
  with two threads.
- Hydrator: about **41.0 MB average** and **41.55 MB maximum** by Railway metrics over a
  five-minute draining window; PID 1 was about **47 MB RSS** with one thread.
- Hydrator CPU over that five-minute drain: **0.00791 vCPU average**, **0.03865 vCPU max**.
- Public `POST /api/hydration/wake` started drain session
  `8905a31c70db45ae8158c43734e726b9`.
- The backend's last HTTP request was at **03:28:30 UTC** and its last observed egress at
  **03:28:34 UTC**. It reached Railway **SLEEPING** at **03:35:50 UTC** while the hydrator
  remained active, `draining`, and renewed its executor lease at **03:35:57 UTC**.
- A subsequent foreground request woke the API; it returned the same active drain session
  while the hydrator remained running. This verifies independent sleep/wake in both
  directions.

At the current Railway rates used for this project ($10/GB-month RAM and
$20/vCPU-month CPU), keeping the measured hydrator drain awake **24/7 for an entire month**
projects to about **$0.41/month memory + $0.16/month CPU = $0.57/month compute**. The
historical user-reported backend compute was **$2.5283 memory + $1.5033 CPU = $4.0316**,
so this unattended-drain shape is about **85.9% lower** even under the deliberately
conservative assumption that the hydrator never sleeps for the whole month. When the
drain completes and Railway sleeps it, compute falls further.

These measurements do **not** justify a Go port. Python already reaches a small enough
Linux footprint and low enough measured cost that a second implementation would add
material maintenance/compatibility cost for limited economic gain. Reopen the Go gate only
if sustained Railway billing or a future soak materially misses these numbers.

### Railway service configuration — 2026-11-22

The deployable layout uses four services in the same project/environment. The
three application services can follow the same GitHub repository and branch;
PostgreSQL uses its database image and persistent volume, not a repository folder.

| Service | Root Directory | Build/configuration |
| --- | --- | --- |
| Backend/API | `/backend` | `Dockerfile`; Config File `/backend/railway.toml`. Runs the API and Alembic predeploy. |
| Frontend | `/frontend` | `Dockerfile`; Config File `/frontend/railway.toml`. Serves the built frontend. |
| Hydrator | `/` (repository root) | `RAILWAY_DOCKERFILE_PATH=backend/Dockerfile.hydrator`; do not select the API's `/backend/railway.toml`. Starts `python -m app.minimal_hydrator`. |
| PostgreSQL | Not applicable | Existing PostgreSQL service/image and durable database volume. No GitHub build. |

The hydrator Dockerfile copies `backend/requirements-hydrator.txt` and
`backend/app` relative to the repository root. Setting its Root Directory to
`/backend` would break these COPY paths. Sharing source files does not make it
share the API process or install the API's full dependencies. Railway Config File
paths are relative to the repository root, independently of Root Directory.

The API and hydrator use the same canonical PostgreSQL database. External hydration
uses `HYDRATION_RUNTIME_URL` on the API and the shared
`HYDRATION_RUNTIME_TOKEN` for wake dispatch. Keep the existing API storage volume
contract in `backend/railway.toml`; the hydrator does not run API migrations.

This table records the repository deployment contract, not a fresh inspection or
change of Railway settings. Independent API/hydrator sleep was measured above;
safe PostgreSQL sleep and total-cost acceptance remain governed by the
[PostgreSQL sleep plan](postgres_sleep_transition_plan.md). Service creation or
successful deployment alone does not certify those gates or a combined $5 budget.

## Audit completed before implementation

The audit below was performed against the current branch before writing this spec.
It is recorded so implementation can resume after context compaction without
rediscovering the original problem.

### Reproducible current memory baseline

Fresh Windows processes with the repository on `PYTHONPATH`, a non-connecting dummy
PostgreSQL `DATABASE_URL`, and `psutil` produced:

| Fresh import | RSS |
| --- | ---: |
| `psutil` baseline | 17.49 MiB |
| `fastapi` | 43.27 MiB |
| `sqlalchemy` | 46.32 MiB |
| `app.db.session` | 85.60 MiB |
| `app.services.scheduler` | 85.75 MiB |
| `app.api.endpoints` | 96.17 MiB |
| `app.api.workspace_endpoints` | 103.82 MiB |
| `main` | **105.50 MiB** |

This reproduces the Railway light-backend observation of roughly 100–105 MiB and
confirms that the baseline is a real import/composition cost rather than retained
hydration state.

The optimized global hydration index was measured separately with 5,019 candidates
and 25,095 cache states at **+15.83 MiB**. That is incremental hydration memory, not
the total process baseline.

### Action 1 audit — accidental Investigation initialization

`app.db.session` imports `app.investigation.persistence` only to register durable ORM
state with `Base`. Python necessarily executes `app.investigation.__init__` before the
submodule. That package initializer eagerly imports Investigation cases, projection,
retention, evaluation, and a broad model surface.

Prior controlled measurement of the same startup path showed approximately:

- normal DB startup path: 85.8 MiB;
- persistence loaded without executing the heavy package initializer: 75.6 MiB.

This makes roughly 10 MiB a measured avoidable cost, not a speculative estimate.

Implementation requirement: model registration must not load Investigation application
cases/evaluation. Prefer a side-effect-minimal package initializer plus concrete module
imports. Moving registration to a dedicated DB-owned model registry is acceptable only
if it preserves domain ownership and does not create a second model definition.

### Action 2 audit — broad package initializers

The following public package initializers currently pull implementation eagerly:

- `app.investigation.__init__`: cases, projection, retention, evaluation and models;
- `app.procurement.__init__`: acquisition plus documents, discovery, files, archive
  manifests and projection;
- `app.workspace_core.__init__`: execution, referential, retention, service, read ports
  and the large cases module;
- `app.candidate_dossier.__init__`: cases and models.

`app.price_research.__init__` already demonstrates the desired compatibility pattern:
it keeps one heavy export lazy through `__getattr__`.

Implementation requirement: internal callers should import the narrow concrete module
they actually use. Compatibility re-exports may remain lazy where changing all callers
at once would be noisy. Package import alone must not instantiate services or import
unrelated capability implementations.

This is import hygiene, not a new generic facade. The module interfaces and ownership
defined by ADR-014 remain unchanged.

### Action 3 audit — `workspace_endpoints.py`

`backend/app/api/workspace_endpoints.py` is currently **2,979 lines** and imports at
module load time Candidate Dossier, Investigation, Price Research, Entry Preparation,
Procurement, scheduler/hydration, workspace document/download/context machinery,
turn control/steering, and most Workspace Core cases.

In a process that already imported `app.api.endpoints`, importing
`workspace_endpoints` loaded 20 additional `app.*` modules, including eight service
modules and five Entry Preparation modules. Fresh RSS rose from about 96.17 MiB for
`app.api.endpoints` to about 103.82 MiB for `workspace_endpoints`.

Splitting a 2,979-line file into several files is **not by itself a memory optimization**:
FastAPI still imports every registered router. The implementation must also keep heavy
case/service implementations out of router-import time. Request/response schemas and
route declarations may stay lightweight; heavy implementations should be obtained via
small dependency providers or local imports at first use.

The URL contract, response models, authorization context, error semantics and SSE
behavior must remain compatible.

### Action 4 audit — remaining eager feature loading

The workspace router currently causes first-start loading of modules such as
`price_research.retention`, Entry Preparation, PDF/document services, scheduler,
workspace context/download, turn control and steering. `backend/main.py` also imports
the scheduler and Entry Preparation wake/store objects eagerly.

Some heavy AGY/LLM/report/XLSX dependencies were already made lazy in the earlier idle
resource work; do not regress that improvement.

Implementation requirement: capability implementations that are not required to
construct the FastAPI routing table or health endpoint should load on first real use.
Once loaded, Python may retain them until process exit; that is acceptable because the
economic design relies on Railway eventually sleeping/restarting the web process.

Lazy loading must not:

- defer required schema validation until an unsafe point;
- create a second singleton with different state;
- hide startup configuration errors that must prevent serving traffic;
- introduce request-time import races; or
- change authorization/transaction ownership.

### Action 8 audit — independent hydration runtime

The current scheduler cannot simply be copied into another Railway service. A fresh
`app.services.scheduler` import is about **85.75 MiB** because it imports SQLAlchemy,
`app.db.session`, broad Procurement exports and broad Workspace Core exports.

The good seam already exists in `app.hydration_selection`: it is dependency-free and
contains deterministic selection policy without SQLAlchemy, FastAPI or Pydantic.

The blocking issue is coordination. Today it is process-local:

- scheduler lifecycle/focus/session state uses `threading.Lock` and `threading.Event`;
- Procurement foreground admission uses `threading.Condition` and an in-process count;
- shared acquisition/single-flight uses an in-process dictionary of `threading.Event`;
- the default PNCP client/cooldown is protected by process-local locks.

Those mechanisms cease to coordinate once API and hydrator are different processes.
Before a split can become active, foreground admission, resource ownership/single-flight,
PNCP cooldown, wake generation and executor ownership must have a process-independent
implementation. The existing minimal-hydrator plan's PostgreSQL coordination design is
the starting point: short transactions, durable coalesced signals, leases/fencing tokens,
database-clock deadlines, canonical cache tables, and no transaction held during remote
I/O.

## Target module shape

Use a deep-module seam for hydration. Callers should need to understand only:

- request/wake generation and optional active/focused priority;
- current lifecycle/session status;
- the existing public acknowledgement semantics; and
- failure to dispatch/accept a wake.

Everything else belongs behind that interface: candidate/cache projection reads,
selection, pacing, claims, cooldown, PNCP transport, cache application, retries and
release of session memory.

The runtime has internal adapters for:

1. **selection policy** — current pure deterministic kernel;
2. **candidate/cache projection access** — bounded PostgreSQL reads, no full ORM graph;
3. **coordination** — wake generation, foreground presence, claims, lease/fencing and
   shared cooldown;
4. **PNCP transport** — metadata/list endpoints only, preserving route timeout/retry
   policy;
5. **canonical cache writer** — same envelope/state/precedence semantics used by
   Procurement.

Python and Go implementations, if both are built, satisfy the same interface and the
same trace fixtures. No second hydration policy is allowed.

## Railway process model

The desired deployed behavior is:

```text
browser/user
    |
    v
Python API  ---- short post-commit wake ---->  minimal hydrator
    |                                         |
    |                                         |
    +--------------- PostgreSQL <-------------+

API may sleep -------------------------- hydration continues
hydrator reaches idle ------------------ no polling / no keepalive traffic
both inactive -------------------------- Railway may sleep both independently
```

The durable database signal is authoritative. The private wake request is an accelerator,
not the only copy of work. A failed post-commit dispatch must be recoverable from durable
generation/signal state on the next natural wake/start.

The hydrator exposes only minimal private control/health. It does not host workspace,
Maestro, document, report, price-research or public application routes.

## Implementation phases

The following phases preserve the original implementation and validation criteria.
The delivered Python split and measured results are recorded above. Do not resume
completed phases or the conditional Go comparison as pending work.

### Phase 0 — audit and baseline — COMPLETE

Preserve the measurements and findings above. At implementation start, add a small
reproducible benchmark harness so later numbers do not depend on ad-hoc shell commands.
The harness records Python version, platform, commit and RSS after each requested import.

Exit: current baseline can be reproduced within normal run-to-run variation.

### Phase 1 — Action 1: remove accidental Investigation startup

Make Investigation package initialization side-effect-light and ensure ORM registration
does not import application cases/evaluation.

Validate focused Investigation/database tests and fresh-process RSS for `app.db.session`
and `main`.

Expected evidence: approximately 10 MiB is available from the measured path. Treat that
as a hypothesis to confirm, not a value to force by removing required behavior.

### Phase 2 — Action 2: narrow package imports

Replace broad internal imports from `app.investigation`, `app.procurement`,
`app.workspace_core` and `app.candidate_dossier` with concrete-module imports where the
caller needs only a narrow interface. Use lazy compatibility exports only where they
reduce migration risk.

Add import-smoke tests proving lightweight package imports do not pull unrelated
capability modules.

Exit: no behavior change; fresh `main` RSS is lower or equal; the import graph is
demonstrably narrower.

### Phase 3 — Action 3: deepen and split the workspace HTTP composition

Break `workspace_endpoints.py` into cohesive router modules by existing responsibility,
while preserving `/api/workspace/...` routes. Keep schemas/router registration light and
move heavy construction behind dependency providers/local first-use imports.

Do not count file splitting as success. Measure imports and RSS after router registration.

Exit: endpoint regression passes and the web startup no longer imports capability
implementations merely because unrelated routes exist.

### Phase 4 — Action 4: first-use loading of rare/heavy web capabilities

Audit `main.py` and every included router after Phase 3. Defer implementations that are
not required for health/readiness or immediate basic workspace navigation. Preserve
startup checks that genuinely must fail closed.

Measure at least:

- cold import/startup before requests;
- basic workspace navigation;
- first Investigation use;
- first Maestro/agent use;
- first document/PDF use.

This distinguishes cold/idle memory from warm feature memory. Warm memory is allowed to
increase after use; correctness and the ability to sleep remain more important than
artificially unloading Python modules.

### Phase 5 — optimized web baseline gate

Run the fresh-process harness and Railway-equivalent Linux measurement before building a
new deployable runtime.

Planning target: **75–85 MiB cold/idle web RSS**. `<= 90 MiB` is an acceptable first
gate if the remaining memory is explained by the framework/ORM/driver floor. A result
above 90 MiB requires another import graph/profile pass before proceeding.

These are engineering targets, not permission to remove features or change semantics.

### Phase 6 — process-independent hydration coordination

Implement the minimum additive PostgreSQL coordination needed to replace process-local
locks between API and hydrator. Reuse the detailed rules in the previous hydration plan.

Required properties:

- one active executor lease/fencing token;
- coalesced durable wake generation and focus/priority signals;
- foreground presence visible across processes;
- resource claim/single-flight behavior across processes;
- shared PNCP cooldown respected by foreground and background callers;
- canonical cache remains the source of facts;
- no generic durable job queue or unbounded event history;
- no transaction remains open during remote I/O.

Run the existing embedded Python coordinator through the new coordination adapter before
introducing a second language. This proves the seam without combining seam bugs and port
bugs in one step.

### Phase 7 — minimal Python hydrator

Build a standalone Python runtime using the frozen hydration interface and direct/light
adapters. It must not import FastAPI, Maestro/AGY, document/PDF/report tooling or the
workspace HTTP composition. Avoid SQLAlchemy if direct psycopg measurably lowers total
cost without duplicating domain policy.

Planning targets from the prior execution plan remain:

- ready/steady RSS: **<= 40 MiB**, stretch target **<= 30 MiB**;
- representative p95: **<= 64 MiB**;
- idle CPU effectively zero;
- normal paced CPU average **<= 1% of one core**;
- no retained response bodies or per-session sets after idle.

### Phase 8 — Go decision/benchmark

Go is the preferred alternative if the Python hydrator remains materially above the
desired always-on footprint or if measured Railway cost justifies the additional
implementation surface.

Build the Go candidate when any of these holds after Phase 7:

- Python steady RSS is above roughly 30 MiB;
- Python p95 or CPU misses the runtime targets;
- projected always-on cost reduction is material relative to the implementation cost;
- the user explicitly requests the Go candidate after seeing the Python measurement.

The Go candidate must implement the same PostgreSQL coordination, PNCP semantics, cache
codec and deterministic traces. A hello-world or pure-selector comparison is insufficient.

If both candidates pass, choose the lower **total measured cost**. A small difference
within ordinary benchmark variability favors Python/reuse; a clear persistent advantage
can justify Go. Record the decision in ADR-014 or a successor ADR before cutover.

### Phase 9 — local split integration

Run API and chosen hydrator as separate local processes against disposable PostgreSQL.
Prove:

- API can stop while hydrator continues a drain;
- hydrator never needs the API for per-unit work;
- API foreground acquisition preempts new background admissions through shared
  coordination;
- duplicate wakes do not create duplicate executors;
- crash/takeover fencing prevents stale writes;
- both processes become silent after completion;
- public `/api/hydration/*` semantics remain compatible.

### Phase 10 — Railway DEV validation — authorized execution

Only after local gates pass, provision/configure the separate runtime in the allowed DEV
environment when the active user instruction authorizes that mutation. Production remains
immutable.

Measure independent sleep behavior explicitly:

1. API awake, hydrator idle;
2. API asleep, hydrator actively draining;
3. API wakes for foreground work during a drain;
4. hydrator finishes and becomes silent;
5. both eligible for Railway sleep.

The primary economic success case is **API memory-time near zero during long unattended
background drains**, not merely a lower RSS while both services stay awake.

DEV validation on 2026-11-21 completed items 1–3 above: the API was observed awake, then
sleeping while the hydrator continued a real drain, and then waking again without
interrupting that drain. Items 4–5 are naturally deferred until the current global drain
finishes; the runtime has no recurring HTTP poll after completion, and local integration
already proved the completed/idle transition.

## Compatibility and regression contract

All requirements in the compatibility matrix of
[minimal_hydrator_execution_plan.md](minimal_hydrator_execution_plan.md#matriz-obrigatória-de-compatibilidade)
remain mandatory, especially:

- global hydration of all workspaces;
- focus and active-workspace priority;
- 70/15/15 complementary coverage semantics;
- cache states/TTL and rich Edital metadata rule;
- foreground bypass and cooldown;
- current 300 ms / 5 s / 10 s pacing;
- partial failure/deferred behavior;
- no polling in idle;
- same public wake/status acknowledgement/lifecycle semantics;
- restart reconstructibility from canonical candidate/cache state.

The optimized selection work already completed in actions 1–6 of the earlier hydration
plan is preserved. This spec must not regress batching, per-workspace invalidation,
revalidation before I/O, or idle release of reconstructible session state.

## Measurement contract

Every optimization phase records before/after numbers; never report only the final total.
Use fresh processes for import/startup measurements and distinguish:

- API cold/idle RSS;
- API warm RSS after feature use;
- hydrator ready/idle RSS;
- hydrator draining average/p95/peak;
- CPU seconds and average vCPU;
- PostgreSQL cost separately and total system cost;
- API awake time versus sleeping time during a fixed drain.

Final runtime comparison uses Linux, the same PostgreSQL version, the same simulated PNCP
responses, the same corpus and pacing. Use the benchmark cases already specified in the
prior hydration plan, including 5,000-ish candidates, 50,000-candidate scaling, failures,
foreground interruption and a sustained soak.

Do not lower pacing, truncate payloads, skip resources, shrink the corpus, or disable
compatibility work to make a memory target pass.

## Cost expectation, not acceptance fiction

The current evidence supports this planning envelope:

| Shape | Measured / current decision |
| --- | ---: |
| API, fresh Windows import | ~92.1–92.3 MiB |
| API, Railway Linux awake | ~103.0 MB billing metric |
| Minimal Python hydrator, Railway drain | ~41.0 MB avg / 41.55 MB max |
| Python hydrator CPU, Railway drain | ~0.00791 vCPU avg |
| Go hydrator | deferred; current economics do not justify a port |

The Railway figures above replace the prior planning ranges for the deployed Python
shape. The API's absolute awake RSS remains above the original stretch target, but its
memory-time during unattended hydration is near zero because independent sleep is now
demonstrated.

The desired billing shape is more important than the absolute web RSS: while unattended
hydration runs for hours or days, the heavier web/API service should be sleeping and the
only continuously billed application process should be the small hydrator. Once the drain
finishes, the hydrator should also emit no periodic traffic that prevents serverless sleep.

## Rollback

Keep the optimized embedded Python coordinator as the rollback implementation until the
split runtime has passed local and DEV soak. Only one runtime may own hydration writes at
a time; database fencing must make mixed-version overlap safe during cutover.

Rollback never deletes cache/data, resets the database, reverts to workspace-only
hydration, or disables shared cooldown. New coordination schema is additive and may remain
unused after rollback.

## Files and areas expected to change during implementation

This list is guidance, not permission to edit unrelated code:

- `backend/app/db/session.py` and model-registration imports;
- package `__init__.py` files for Investigation, Procurement, Workspace Core and Candidate
  Dossier;
- `backend/app/api/workspace_endpoints.py` and new cohesive router/schema modules;
- `backend/main.py` composition/startup;
- `backend/app/services/scheduler.py`;
- `backend/app/hydration_selection.py` only when the frozen policy/interface requires it;
- Procurement acquisition/cache/transport coordination;
- additive Alembic migration(s) for process-independent coordination;
- standalone minimal hydrator package/runtime and its conformance harness;
- Go runtime only after the Phase 8 gate;
- focused backend/frontend tests required by the public hydration/status behavior;
- these architecture docs and the active handoff.

## Resume instruction after context compaction

Start from this spec and the active handoff. Do **not** restart the design discussion or
re-audit actions 1–4/8 unless the relevant code changed since commit `394a393` or a later
implementation commit invalidates a recorded measurement.

Begin implementation at **Phase 1**, measure after every phase, and stop at any failed
gate to diagnose the measured cause before advancing. Do not provision the new Railway
service merely because the code exists; local split compatibility precedes DEV cutover.
