import pytest
from unittest.mock import patch, MagicMock
from app.llm.router import RouterLLM
from app.db.models import LLMProvider

def test_xiaomi_mimo_provider_priority():
    """Verifica se o Xiaomi MiMo é carregado como a primeira opção (priority=0)."""
    router = RouterLLM()
    active_configs = router._get_active_configs()
    
    assert len(active_configs) > 0
    primary_config = active_configs[0]
    assert "xiaomi_mimo" in primary_config["model"].lower() or "mimo" in primary_config["model"].lower()
    assert primary_config["model"] == "xiaomi_mimo/mimo-v2.5"
    assert primary_config.get("api_key") is not None

def test_xiaomi_mimo_routing_execution():
    """Testa se a invocação via RouterLLM direciona corretamente para a litellm com xiaomi_mimo."""
    config = [
        {"model": "xiaomi_mimo/mimo-v2.5", "api_key": "sk-test-key"},
        {"model": "ollama/llama3", "api_base": "http://localhost:11434"}
    ]
    
    mock_response = MagicMock()
    mock_response.choices = [MagicMock()]
    mock_response.choices[0].message.content = "Response from Xiaomi MiMo"
    mock_response.get.side_effect = lambda key, default=None: {
        "model": "xiaomi_mimo/mimo-v2.5",
        "usage": {"prompt_tokens": 10, "completion_tokens": 5}
    }.get(key, default)
    
    with patch("litellm.completion", return_value=mock_response) as mock_litellm:
        router = RouterLLM(models_config=config)
        with patch.object(router, "_get_active_configs", return_value=config):
            res = router.invoke("Olá Xiaomi")
            
            assert res.content == "Response from Xiaomi MiMo"
            assert mock_litellm.called
            kwargs = mock_litellm.call_args[1]
            assert kwargs["model"] == "xiaomi_mimo/mimo-v2.5"
            assert kwargs["api_key"] == "sk-test-key"
