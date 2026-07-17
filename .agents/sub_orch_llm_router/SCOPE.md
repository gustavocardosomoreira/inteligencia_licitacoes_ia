# Scope: LLM Router Integration

## Architecture
The LLM Router module must use LiteLLM to handle LLM requests with fallback capability.
- Integrate `litellm` into `backend/requirements.txt`.
- Add router settings in `backend/app/core/config.py`.
- Implement `RouterLLM` in `backend/app/llm/router.py`.
- Integrate into `obter_llm()` in `backend/app/llm/factory.py` so that it returns a router-backed langchain model.
- Create tests in `backend/tests/test_router.py`.

## Milestones
| # | Name | Scope | Dependencies | Status |
|---|---|---|---|---|
| 1 | LiteLLM setup and config | Add to requirements.txt, define settings in config.py | None | PLANNED |
| 2 | Router implementation | Implement RouterLLM wrapping LiteLLM | 1 | PLANNED |
| 3 | Factory integration | Update factory.py to return RouterLLM | 2 | PLANNED |
| 4 | Test validation | Implement test_router.py and verify fallback works | 3 | PLANNED |

## Interface Contracts
- `obter_llm()` must return a BaseChatModel compatible object.
- Config must accept a prioritized list of models/providers.
- Fallback must trigger automatically on api key failures, rate limits, or timeouts.
