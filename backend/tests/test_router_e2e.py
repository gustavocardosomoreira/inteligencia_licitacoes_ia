import pytest
import logging
from tests.mocks import RouterLLM, APIError, RateLimitError, Timeout, RouterAllProvidersFailedError

def test_router_initialization_valid_config():
    config = [
        {"model": "gemini/gemini-1.5-flash", "api_key": "gemini-key"},
        {"model": "ollama/llama3", "api_base": "http://localhost:11434"}
    ]
    router = RouterLLM(models_config=config)
    assert router.models_config == config
    assert len(router.models_config) == 2
    assert router.models_config[0]["model"] == "gemini/gemini-1.5-flash"
    assert router.models_config[1]["model"] == "ollama/llama3"

def test_router_successful_routing_primary(mock_router):
    res = mock_router.invoke("Hello world")
    assert res.content == "Response from gemini/gemini-1.5-flash"
    assert len(mock_router.attempts) == 1
    assert mock_router.attempts[0]["model"] == "gemini/gemini-1.5-flash"

def test_router_failover_single_failure(mock_router):
    mock_router.failures[0] = APIError("API Error details", model="gemini/gemini-1.5-flash", status_code=500)
    res = mock_router.invoke("Hello world")
    assert res.content == "Response from ollama/llama3"
    assert len(mock_router.attempts) == 2
    assert mock_router.attempts[0]["model"] == "gemini/gemini-1.5-flash"
    assert mock_router.attempts[1]["model"] == "ollama/llama3"

def test_router_failover_multiple_failures(mock_router):
    mock_router.failures[0] = APIError("Error 1")
    mock_router.failures[1] = APIError("Error 2")
    res = mock_router.invoke("Hello world")
    assert res.content == "Response from openai/gpt-4o"
    assert len(mock_router.attempts) == 3
    assert mock_router.attempts[0]["model"] == "gemini/gemini-1.5-flash"
    assert mock_router.attempts[1]["model"] == "ollama/llama3"
    assert mock_router.attempts[2]["model"] == "openai/gpt-4o"

def test_router_failover_on_timeout(mock_router):
    mock_router.simulate_timeout = "gemini/gemini-1.5-flash"
    res = mock_router.invoke("Hello world")
    assert res.content == "Response from ollama/llama3"
    assert len(mock_router.attempts) == 2
    assert mock_router.attempts[0]["model"] == "gemini/gemini-1.5-flash"
    assert mock_router.attempts[1]["model"] == "ollama/llama3"

def test_router_empty_config_error():
    # Attempting to initialize with empty config
    with pytest.raises(ValueError):
        RouterLLM(models_config=[])

def test_router_all_providers_fail(mock_router):
    mock_router.failures[0] = APIError("Err 1")
    mock_router.failures[1] = APIError("Err 2")
    mock_router.failures[2] = APIError("Err 3")
    with pytest.raises(RouterAllProvidersFailedError):
        mock_router.invoke("Hello world")
    assert len(mock_router.attempts) == 3

def test_router_invalid_model_config_format():
    with pytest.raises(ValueError):
        RouterLLM(models_config="not a list")
    with pytest.raises(ValueError):
        RouterLLM(models_config=[{"invalid_key": "val"}])

def test_router_rate_limit_failover(mock_router):
    mock_router.failures["gemini/gemini-1.5-flash"] = RateLimitError("Rate limit reached")
    res = mock_router.invoke("Hello")
    assert res.content == "Response from ollama/llama3"
    assert len(mock_router.attempts) == 2
    assert mock_router.attempts[0]["model"] == "gemini/gemini-1.5-flash"
    assert mock_router.attempts[1]["model"] == "ollama/llama3"

def test_router_recovery_and_logging(mock_router, caplog):
    mock_router.failures[0] = APIError("Database Connection Failed")
    with caplog.at_level(logging.WARNING):
        res = mock_router.invoke("Hello log")
    assert res.content == "Response from ollama/llama3"
    assert any("Simulating failure on model gemini/gemini-1.5-flash" in record.message for record in caplog.records)
