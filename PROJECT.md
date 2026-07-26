# Project: Inteligência de Licitações IA - Router & HITL

## Architecture
This project implements two key capabilities:
1. **LLM Router (LiteLLM)**: An abstraction layer that uses LiteLLM to handle request routing, provider prioritization, and automatic failover/fallback.
   - The router prioritizes free cloud providers (e.g. Google AI Studio, OpenRouter) and automatically falls back to secondary/paid providers (e.g., local Ollama, OpenAI) if the primary provider fails, times out, or triggers a rate limit.
   - It integrates into the existing codebase through an updated `obter_llm()` or a new wrapper that behaves as a LangChain-compatible model.
2. **Human-in-the-Loop (HITL) Workflow (LangGraph)**: A LangGraph state machine that manages the search and triage pipeline.
   - The graph will include distinct states for: search input, criteria generation, PNCP search & triage, and final results.
   - Checkpoints/interruption points will pause execution after criteria generation and after contract/results triage, waiting for asynchronous human validation (approval or editing).
   - Once input is injected programmatically, execution resumes from the checkpoint.

## Milestones
| # | Name | Scope | Dependencies | Status |
|---|---|---|---|---|
| M1 | E2E Test Suite | Create test infrastructure and design E2E tests (Tier 1-4) in `tests/` | None | COMPLETED |
| M2 | LLM Router Integration | Add LiteLLM, implement fallback routing, create `test_router.py` | M1 | COMPLETED |
| M3 | HITL Workflow | Implement LangGraph HITL workflow with checkpoints, create `test_hitl_workflow.py` | M2 | COMPLETED |
| M4 | Integration & Hardening | Verify all tests pass, run Phase 2 adversarial coverage hardening (Tier 5) | M3 | COMPLETED |
| M5 | GRAF Refactoring | Refactor .md skills to enforce JSON schemas (Grounded Generation) and build Auditor logic | M4 | PLANNED |
| M6 | Map-Reduce HITL | Refactor hitl.py for document-level Map-Reduce isolation and synchronous chunked HITL interruptions | M5 | PLANNED |
| M7 | Criteria Generation | AI auto-drafts initial evaluation criteria before Map-Reduce begins | M6 | PLANNED |

## Interface Contracts
### 1. LLM Router Configuration & API
- **Configuration (.env)**:
  - `LLM_ROUTER_MODELS`: JSON or list defining models, providers, and priority. E.g. `[{"model": "gemini/gemini-1.5-flash", "api_key": "..."}, {"model": "ollama/llama3", "api_base": "http://localhost:11434"}]`.
  - Fallback sequence is implicitly determined by the configuration order.
- **Factory Interface (`backend/app/llm/router.py`)**:
  - `class RouterLLM(BaseChatModel)`: A custom wrapper or LiteLLM-based class implementing langchain's `BaseChatModel`.
  - Methods: `_generate()`, `_llm_type`.
  - Should capture `APIError`, `Timeout`, `RateLimitError` and try subsequent models in the list.

### 2. HITL Workflow State & Interface (`backend/app/workflows/hitl.py`)
- **State Schema**:
  ```python
  class WorkflowState(TypedDict):
      descricao_necessidade: str
      data_inicial: str
      modo: str
      criterios: Dict[str, Any]
      candidatos: List[Dict[str, Any]]
      resultados_triados: List[Dict[str, Any]]
      criterios_aprovados: bool
      resultados_aprovados: bool
      feedback_usuario: str
  ```
- **Graph Nodes**:
  - `node_gerar_criterios`: calls LLM/TriageService to generate search criteria. Pause immediately after this.
  - `node_buscar_e_triar`: searches PNCP and triages candidates using criteria. Pause immediately after this.
  - `node_finalizar`: filters and prepares final results.
- **State Checkpoints & Interruption**:
  - Uses `MemorySaver` as the checkpoint saver.
  - Uses `interrupt_after` or compilation `interrupt_before`/`interrupt_after` on the verification/approval steps.

## Code Layout
- `backend/requirements.txt`: Updates for `litellm` and `langgraph`.
- `backend/app/core/config.py`: Add configurations for routing, fallback model list.
- `backend/app/llm/router.py`: LLM Router implementation wrapping LiteLLM.
- `backend/app/workflows/hitl.py`: LangGraph HITL state machine workflow.
- `backend/tests/test_router.py`: Integration tests for routing and fallback logic (forces first provider to fail).
- `backend/tests/test_hitl_workflow.py`: Integration tests verifying the pauses, state injection, and resumption.
