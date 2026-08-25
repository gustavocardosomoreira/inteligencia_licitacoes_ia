import pytest
from unittest.mock import patch, MagicMock
from app.llm.router import RouterLLM
from app.db.models import LLMProvider

def test_xiaomi_mimo_provider_priority():
    """Verifica se o Xiaomi MiMo é carregado na lista de provedores ativos quando configurado."""
    mock_provider = MagicMock()
    mock_provider.model = "xiaomi_mimo/mimo-v2.5"
    mock_provider.api_key = "sk-test-mimo-key"
    mock_provider.api_base = None

    with patch("app.db.session.SessionLocal") as mock_session_cls:
        mock_db = MagicMock()
        mock_session_cls.return_value = mock_db
        mock_db.query.return_value.filter.return_value.order_by.return_value.all.return_value = [mock_provider]

        router = RouterLLM(models_config=[{"model": "xiaomi_mimo/mimo-v2.5"}])
        active_configs = router._get_active_configs()

        assert len(active_configs) > 0
        mimo_configs = [c for c in active_configs if "xiaomi_mimo" in c["model"].lower() or "mimo" in c["model"].lower()]
        assert len(mimo_configs) > 0
        primary_config = mimo_configs[0]
        assert primary_config["model"] == "xiaomi_mimo/mimo-v2.5"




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
    
    with (
        patch("litellm.completion", return_value=mock_response) as mock_litellm,
        patch("app.llm.router.circuit_breaker.should_allow_request", return_value=(True, "closed", None)),
        patch("app.llm.router.check_model_rate_limit", return_value=(False, None, None)),
    ):
        router = RouterLLM(models_config=config)
        with patch.object(router, "_get_active_configs", return_value=config):
            res = router.invoke("Olá Xiaomi")
            
            assert res.content == "Response from Xiaomi MiMo"
            assert mock_litellm.called
            kwargs = mock_litellm.call_args[1]
            assert kwargs["model"] == "xiaomi_mimo/mimo-v2.5"
            assert kwargs["api_key"] == "sk-test-key"
