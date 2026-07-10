# E2E Test Infra: Inteligência de Licitações IA - Router & HITL

## Test Philosophy
- **Opaque-box & Requirement-driven**: The E2E tests target public interfaces and expected system behaviors under specified inputs/conditions without coupling to the internal code structure.
- **Methodology**: 4-Tier verification including Category-Partition (Feature Coverage), Boundary Value Analysis (Corner cases/Error handling), Pairwise Combinatorial Testing (Cross-feature interactions), and Real-World Workloads (Scenarios).

## Feature Inventory
| # | Feature | Source (requirement) | Tier 1 | Tier 2 | Tier 3 |
|---|---------|---------------------|:------:|:------:|:------:|
| 1 | LLM Router | PROJECT.md §1 & ORIGINAL_REQUEST | 5 | 5 | ✓ |
| 2 | LangGraph HITL Workflow | PROJECT.md §2 & ORIGINAL_REQUEST | 5 | 5 | ✓ |

## Test Architecture
- **Test Runner**: Pytest. Invocation: `pytest backend/tests/`
- **Directory Layout**:
  - `backend/tests/conftest.py`: Fixtures, mock providers, and workflow stubs for verification.
  - `backend/tests/test_router_e2e.py`: E2E tests for LLM Router initialization, routing, failover, boundary conditions.
  - `backend/tests/test_hitl_workflow_e2e.py`: E2E tests for HITL workflow state transitions, pauses/resumptions, and boundaries.
  - `backend/tests/test_cross_feature_e2e.py`: E2E tests for Router + HITL interaction.
  - `backend/tests/test_scenarios_e2e.py`: Real-world application scenarios.

## Real-World Application Scenarios (Tier 4)
| # | Scenario | Features Exercised | Complexity |
|---|----------|--------------------|------------|
| 1 | `scenario_tender_search_construction_materials` | HITL Workflow (Search & Triage + Approval) | Medium |
| 2 | `scenario_it_services_provider_failover` | Router Failover + HITL Workflow | High |
| 3 | `scenario_user_rejects_and_modifies_criteria` | HITL Workflow Checkpoint / User Feedback | Medium |
| 4 | `scenario_no_search_results_found` | HITL Workflow Empty State | Medium |
| 5 | `scenario_timeout_during_workflow_execution` | Router Timeout Failover + HITL Workflow | High |

## Coverage Thresholds
- Tier 1: 10 test cases (5 for Router, 5 for HITL Workflow)
- Tier 2: 10 test cases (5 for Router boundaries, 5 for HITL Workflow boundaries)
- Tier 3: 2 test cases (1 for normal Router + HITL integration, 1 for failover Router + HITL integration)
- Tier 4: 5 test cases (realistic application workloads)
- **Total Minimum**: 27 test cases
