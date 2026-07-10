import pytest
from tests.mocks import RouterLLM, MockCompiledGraph, MockMemorySaver

@pytest.fixture
def valid_models_config():
    return [
        {"model": "gemini/gemini-1.5-flash", "api_key": "gemini-key"},
        {"model": "ollama/llama3", "api_base": "http://localhost:11434"},
        {"model": "openai/gpt-4o", "api_key": "openai-key"}
    ]

@pytest.fixture
def mock_router(valid_models_config):
    return RouterLLM(models_config=valid_models_config)

@pytest.fixture
def mock_workflow(mock_router):
    return MockCompiledGraph(router=mock_router)
