# Handoff Report - Explorer 3

## 1. Observation
- `backend/app/llm/factory.py` contains `obter_llm()` (lines 4-38) which currently initializes a single LLM depending on `settings.LLM_PROVIDER`:
  ```python
  def obter_llm() -> BaseChatModel:
      provider = settings.LLM_PROVIDER.lower()
      model_name = settings.LLM_MODEL_NAME
      # ... logic for 'ollama', 'openai', 'anthropic' ...
  ```
- `backend/app/core/config.py` contains global settings (lines 4-28). It does not currently contain settings for the list of models/providers for routing (`LLM_ROUTER_MODELS`).
- The directory `backend/tests/` does not yet exist on the filesystem as observed from searching for files matching `*test*.py` under `backend/`.
- `PROJECT.md` defines the layout and constraints:
  - §22: "`backend/tests/test_router.py`: Integration tests for routing and fallback logic (forces first provider to fail)."
  - §27: "`class RouterLLM(BaseChatModel)`: A custom wrapper or LiteLLM-based class implementing langchain's `BaseChatModel`... Should capture `APIError`, `Timeout`, `RateLimitError` and try subsequent models in the list."
- `TEST_INFRA.md` specifies the test runner as pytest (`pytest backend/tests/`) and defines the E2E and integration tests layout.

## 2. Logic Chain
1. To integrate the `RouterLLM` wrapper with the existing logic, `obter_llm()` in `backend/app/llm/factory.py` must support a new provider value, `"router"`, which instantiates `RouterLLM()`.
2. `RouterLLM` must subclass `BaseChatModel` from `langchain_core.language_models.chat_models` so that it seamlessly implements the `BaseChatModel` interface and works within `TriageService` chains.
3. To support automatic fallback routing, `RouterLLM` will instantiate a `litellm.Router` initialized with a model list built from `settings.LLM_ROUTER_MODELS`. The `_generate` and `_agenerate` methods will call `self._router.completion` and `self._router.acompletion` respectively.
4. To test the fallback capability locally without depending on external APIs or network connectivity (which is restricted under the `CODE_ONLY` network mode), we must intercept calls to the underlying API libraries. 
5. Intercepting `litellm.completion` and `litellm.acompletion` via unit test patching (`unittest.mock.patch`) allows us to simulate different failures on the primary model (raising `AuthenticationError`, `Timeout`, or `RateLimitError`) and verify that the fallback model is subsequently invoked and its response is returned.

## 3. Caveats
- Since LiteLLM is not yet added to `backend/requirements.txt`, we must assume it will be added by the Implementer agent.
- Ollama fallback testing assumes the fallback endpoint will be mock-simulated during tests. If tests are run against a real local Ollama, the Ollama service must be running and have the targeted model downloaded. Our test design avoids this requirement by mocking all completions.

## 4. Conclusion
Integrating the new `RouterLLM` into `obter_llm()` requires:
- Dynamically importing `RouterLLM` when `settings.LLM_PROVIDER` is `"router"`.
- Defining `RouterLLM` inside `backend/app/llm/router.py` to subclass `BaseChatModel` and wrap `litellm.Router`.
- Designing `test_router.py` to patch `litellm.completion` and `litellm.acompletion` to simulate authentication, timeout, and rate limit errors in order to test all fallback paths deterministically.

## 5. Verification Method
- **Inspection**:
  - Verify that `backend/app/llm/factory.py` imports and returns `RouterLLM` when `provider == "router"`.
  - Verify that `backend/app/llm/router.py` defines `RouterLLM` as a subclass of `BaseChatModel`.
- **Command execution**:
  - Run the test suite once implemented: `pytest backend/tests/test_router.py` (from `backend` or workspace root).
  - Verify that all unit test cases (direct call, auth error fallback, timeout fallback, rate limit fallback, async fallback, and full exhaustion) pass successfully.
