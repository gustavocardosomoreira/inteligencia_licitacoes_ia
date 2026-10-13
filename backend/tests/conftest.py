import os
import pytest

# Set DATABASE_URL before any app modules are imported.
# This allows session.py to create a SQLite test engine.
os.environ["DATABASE_URL"] = "sqlite://"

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


@pytest.fixture(scope="session", autouse=True)
def mock_background_scheduler():
    """Prevents the background thread from running and locking the database during tests."""
    from unittest.mock import patch
    with patch("app.services.scheduler.scheduler.start"), \
         patch("app.services.scheduler.scheduler.wake"), \
         patch("app.services.scheduler.scheduler.stop"):
        yield
