# Scope: LangGraph HITL Workflow

## Architecture
Implement the core structure of a Human-in-the-Loop (HITL) system using LangGraph.
- Create `backend/app/workflows/hitl.py`.
- Define a state schema representing the search input, generated criteria, retrieved and triaged results, and user inputs/approvals.
- Build a graph with nodes for:
  1. Criteria Generation: Calls `TriageService` to generate search criteria.
  2. Bidding Search and Triage: Uses criteria to query PNCP (via `IngestionService`) and performs triage (via `TriageService`).
  3. Finalization: Filters and formats the output.
- Intercept the execution after Criteria Generation and after Bidding Search and Triage to wait for human approval or edit of the state.
- Use a checkpointer (e.g. `MemorySaver`) to save the state.
- Create tests in `backend/tests/test_hitl_workflow.py` showing that the graph pauses at checkpoints, accepts programmatic updates (approval/editing), and finishes successfully.

## Milestones
| # | Name | Scope | Dependencies | Status |
|---|---|---|---|---|
| 1 | State and Nodes Setup | Define WorkflowState schema and node functions | None | PLANNED |
| 2 | Graph Compilation | Assemble the graph with interrupts and checkpointer | 1 | PLANNED |
| 3 | HITL Test implementation | Create test_hitl_workflow.py verifying pauses and resumption | 2 | PLANNED |
| 4 | Integration | Connect with backend services | 3 | PLANNED |

## Interface Contracts
- The graph must support `interrupt_before` or `interrupt_after` on approval steps.
- The resumption must accept state overrides (edited criteria/results) and user approval flags.
