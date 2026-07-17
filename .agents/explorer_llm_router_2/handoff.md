# Handoff Report - explorer_llm_router_2

## 1. Observation

*   **`PROJECT.md` Interface Contract (Lines 21-29)**:
    ```markdown
    ### 1. LLM Router Configuration & API
    - **Configuration (.env)**:
      - `LLM_ROUTER_MODELS`: JSON or list defining models, providers, and priority. E.g. `[{"model": "gemini/gemini-1.5-flash", "api_key": "..."}, {"model": "ollama/llama3", "api_base": "http://localhost:11434"}]`.
      - Fallback sequence is implicitly determined by the configuration order.
    - **Factory Interface (`backend/app/llm/router.py`)**:
      - `class RouterLLM(BaseChatModel)`: A custom wrapper or LiteLLM-based class implementing langchain's `BaseChatModel`.
      - Methods: `_generate()`, `_llm_type`.
      - Should capture `APIError`, `Timeout`, `RateLimitError` and try subsequent models in the list.
    ```
*   **`backend/requirements.txt` (Lines 1-14)**: Lacks `litellm` in the dependency lists:
    ```text
    fastapi
    uvicorn
    pydantic
    sqlalchemy
    alembic
    langchain
    langgraph
    langchain-core
    langchain-community
    py7zr
    rarfile
    pdfplumber
    google-api-python-client
    requests
    ```
*   **`backend/app/core/config.py`**: Defines the `Settings` class using `pydantic_settings`. It contains legacy parameters like `LLM_PROVIDER`, `LLM_MODEL_NAME`, `OLLAMA_BASE_URL` but lacks `LLM_ROUTER_MODELS` and `LLM_ROUTER_TIMEOUT`.
*   **`backend/app/llm/factory.py` (Lines 4-38)**: Currently returns direct imports of `ChatOllama`, `ChatOpenAI`, or `ChatAnthropic` in an if-else block.
*   **Workspace LangChain and Pydantic versions** (from CLI check output):
    *   LangChain (via `langchain_core` import): `1.4.9`
    *   Pydantic: `2.13.4`
*   **`TriageService` Usage (`backend/app/services/triage.py` Lines 23-24)**:
    ```python
    self.chain_criterios = self.prompt_criterios | self.llm | parser_criterios
    self.chain_triagem = self.prompt_triagem | self.llm | parser_triagem
    ```

---

## 2. Logic Chain

*   **Subclass Compatibility**: Since `TriageService` relies heavily on LangChain Expression Language (LCEL) pipelines (as observed in `backend/app/services/triage.py`), the custom model returned by the factory must be fully LangChain compatible. Subclassing `BaseChatModel` and overriding `_generate` and `_agenerate` is confirmed to compile and instantiate cleanly (tested against the workspace environment via dummy model verification).
*   **Routing Logic Preference**: Rather than introducing the stateful `litellm.Router` class, a custom sequential python loop wrapping `litellm.completion()` is selected because:
    1.  It is stateless across calls, which ensures mock/test cases running in parallel or sequence do not trigger cool-down lockouts (which is standard behavior for LiteLLM's `Router` state machine).
    2.  It allows dynamic dictionary kwargs to be passed directly to `litellm.completion` or `litellm.acompletion` without strict schema conversion.
*   **Prioritization & Error Rollover**: Prioritization matches the configuration list index. The try-except block explicitly handles `litellm.exceptions.Timeout`, `litellm.exceptions.RateLimitError`, `litellm.exceptions.APIConnectionError`, and `litellm.exceptions.APIError`, logging failure and rolling over to index $N+1$.
*   **Backward Compatibility**: To maintain existing local development paths, a settings property (`router_models_list`) is designed to reconstruct a fallback router list using legacy configuration keys if `LLM_ROUTER_MODELS` is absent.

---

## 3. Caveats

*   **LiteLLM Installation**: `litellm` is not currently installed in the workspace environment, so syntax validation of the router file will fail until `litellm` is added to `backend/requirements.txt` and installed.
*   **API Credentials**: LiteLLM relies on standard environment variable keys (e.g. `GEMINI_API_KEY`, `OPENAI_API_KEY`) if they are not explicitly embedded in each JSON configuration dictionary. These must be declared in `.env`.

---

## 4. Conclusion

A custom sequential-loop wrapper `RouterLLM` inheriting from `BaseChatModel` and wrapping `litellm.completion` provides the most reliable, testable, and robust implementation of fallback routing. The design seamlessly integrates with the existing LCEL pipelines and maintains backward compatibility.

---

## 5. Verification Method

To independently verify the implementation:
1.  **Dependency Verification**: Add `litellm>=1.40.0` to `backend/requirements.txt`, install it, and check that `import litellm` works.
2.  **Configuration Tests**: Run settings parsing test:
    ```powershell
    $env:LLM_ROUTER_MODELS='[{"model": "gemini/gemini-1.5-flash", "api_key": "test_key"}]'
    python -c "from app.core.config import settings; print(settings.router_models_list)"
    ```
3.  **Mocked Unit Tests**: Implement `backend/tests/test_router.py` using `pytest` and mock `litellm.completion` to verify success, timeout fallback, and total exhaustion error behavior as specified in the testing plan of the `analysis.md` report.
