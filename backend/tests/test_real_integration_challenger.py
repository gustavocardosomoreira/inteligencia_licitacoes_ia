import pytest
from unittest.mock import MagicMock, patch
from langchain_core.messages import HumanMessage, AIMessage
from app.llm.router import RouterLLM
from app.workflows.hitl import workflow_app
from app.domain.models import CriteriosBusca, ContratacaoPNCP, TipoClassificacao
from litellm.exceptions import APIError

class MockModelResponse(dict):
    def __init__(self, content, model="openai/gpt-4o"):
        self.choices = [MagicMock(message=MagicMock(content=content))]
        super().__init__(choices=self.choices)
        self.model = model
    def get(self, key, default=None):
        if key == "model":
            return self.model
        return super().get(key, default)

# ----------------- ROUTER LLM TESTS -----------------

@patch("litellm.completion")
def test_real_router_happy_path(mock_completion, temp_db):
    mock_response = MockModelResponse("Response content", "openai/gpt-4o")
    mock_completion.return_value = mock_response

    config = [
        {"model": "openai/gpt-4o", "api_key": "test-key"},
        {"model": "ollama/llama3", "api_base": "http://localhost:11434"}
    ]
    router = RouterLLM(models_config=config)
    res = router.invoke([HumanMessage(content="Hello")])
    
    assert res.content == "Response content"
    mock_completion.assert_called_once()
    called_kwargs = mock_completion.call_args[1]
    assert called_kwargs["model"] == "openai/gpt-4o"
    assert called_kwargs["messages"] == [{"role": "user", "content": "Hello"}]


@patch("litellm.completion")
def test_real_router_honors_configured_output_token_limit(mock_completion, temp_db):
    mock_completion.return_value = MockModelResponse("Bounded response", "openai/gpt-4o")
    router = RouterLLM(models_config=[{
        "model": "openai/gpt-4o",
        "api_key": "test-key",
        "output_token_limit": 321,
    }])

    res = router.invoke([HumanMessage(content="Hello")])

    assert res.content == "Bounded response"
    called_kwargs = mock_completion.call_args.kwargs
    assert called_kwargs["max_tokens"] == 321
    assert "output_token_limit" not in called_kwargs


@patch("litellm.completion")
def test_real_router_failover(mock_completion, temp_db):
    mock_response = MockModelResponse("Fallback content", "ollama/llama3")
    
    # Raise litellm.exceptions.APIError which is a fallback exception
    err = APIError(status_code=500, message="Primary Failed", llm_provider="openai", model="gpt-4o")
    mock_completion.side_effect = [err, mock_response]

    config = [
        {"model": "openai/gpt-4o", "api_key": "test-key"},
        {"model": "ollama/llama3", "api_base": "http://localhost:11434"}
    ]
    router = RouterLLM(models_config=config)
    res = router.invoke([HumanMessage(content="Hello")])
    
    assert res.content == "Fallback content"
    assert mock_completion.call_count == 2
    
    assert mock_completion.call_args_list[0][1]["model"] == "openai/gpt-4o"
    assert mock_completion.call_args_list[1][1]["model"] == "ollama/llama3"

@patch("litellm.completion")
def test_real_router_all_fail(mock_completion, temp_db):
    err1 = APIError(status_code=500, message="Err 1", llm_provider="openai", model="gpt-4o")
    err2 = APIError(status_code=500, message="Err 2", llm_provider="ollama", model="llama3")
    mock_completion.side_effect = [err1, err2]

    config = [
        {"model": "openai/gpt-4o", "api_key": "test-key"},
        {"model": "ollama/llama3", "api_base": "http://localhost:11434"}
    ]
    router = RouterLLM(models_config=config)
    
    with pytest.raises(Exception, match="Err 2"):
        router.invoke([HumanMessage(content="Hello")])

@pytest.mark.asyncio
@patch("litellm.acompletion")
async def test_real_router_async_happy_path(mock_acompletion):
    mock_response = MockModelResponse("Async Response", "openai/gpt-4o")
    mock_acompletion.return_value = mock_response

    config = [
        {"model": "openai/gpt-4o", "api_key": "test-key"}
    ]
    router = RouterLLM(models_config=config)
    res = await router.ainvoke([HumanMessage(content="Hello")])
    
    assert res.content == "Async Response"
    mock_acompletion.assert_called_once()


@pytest.mark.asyncio
@patch("litellm.acompletion")
async def test_router_yields_native_provider_deltas(mock_acompletion):
    class Chunk:
        def __init__(self, content):
            self.choices = [MagicMock(delta=MagicMock(content=content))]

    async def provider_stream():
        yield Chunk("Olá")
        yield Chunk(" mundo")

    mock_acompletion.return_value = provider_stream()
    router = RouterLLM(models_config=[{"model": "openai/gpt-4o", "api_key": "test-key"}])

    tokens = [token async for token in router.astream_tokens([HumanMessage(content="Diga olá")])]

    assert tokens == ["Olá", " mundo"]
    assert mock_acompletion.call_args.kwargs["stream"] is True


@pytest.mark.asyncio
@patch("litellm.acompletion")
async def test_router_raw_stream_preserves_provider_chunks(mock_acompletion):
    class Chunk:
        def __init__(self):
            self.choices = [{"delta": {"tool_calls": [{"index": 0, "id": "call-1"}]}, "finish_reason": "tool_calls"}]

    async def provider_stream():
        yield Chunk()

    mock_acompletion.return_value = provider_stream()
    router = RouterLLM(models_config=[{"model": "openai/gpt-4o", "api_key": "test-key"}])

    chunks = [chunk async for chunk in router.astream_raw([HumanMessage(content="Diga olá")])]

    assert len(chunks) == 1
    assert chunks[0].choices[0]["delta"]["tool_calls"][0]["id"] == "call-1"


@pytest.mark.asyncio
@patch("litellm.acompletion")
async def test_router_exposes_supported_reasoning_deltas_as_typed_events(mock_acompletion):
    class Chunk:
        def __init__(self, reasoning_content=None, content=None):
            self.choices = [MagicMock(delta=MagicMock(
                reasoning_content=reasoning_content,
                reasoning=None,
                thinking=None,
                content=content,
            ))]

    async def provider_stream():
        yield Chunk(reasoning_content="Verificando requisitos. ")
        yield Chunk(content="Resposta visível.")

    mock_acompletion.return_value = provider_stream()
    router = RouterLLM(models_config=[{"model": "openai/gpt-4o", "api_key": "test-key"}])

    events = [event async for event in router.astream_events([HumanMessage(content="Diga olá")])]

    assert events == [
        {"type": "reasoning", "content": "Verificando requisitos. "},
        {"type": "text", "content": "Resposta visível."},
    ]


@pytest.mark.asyncio
@patch("litellm.acompletion")
async def test_router_falls_back_only_before_a_visible_delta(mock_acompletion):
    class Chunk:
        def __init__(self, content):
            self.choices = [MagicMock(delta=MagicMock(content=content))]

    async def fallback_stream():
        yield Chunk("Resposta do fallback")

    primary_failure = APIError(status_code=500, message="Primary failed", llm_provider="openai", model="gpt-4o")
    mock_acompletion.side_effect = [primary_failure, fallback_stream()]
    router = RouterLLM(models_config=[
        {"model": "openai/gpt-4o", "api_key": "test-key"},
        {"model": "openai/gpt-4o-mini", "api_key": "test-key"},
    ])

    tokens = [token async for token in router.astream_tokens([HumanMessage(content="Oi")])]

    assert tokens == ["Resposta do fallback"]
    assert mock_acompletion.call_count == 2


@pytest.mark.asyncio
@patch("litellm.acompletion")
async def test_router_does_not_mix_provider_output_after_a_visible_delta(mock_acompletion):
    class Chunk:
        def __init__(self, content):
            self.choices = [MagicMock(delta=MagicMock(content=content))]

    async def partial_stream():
        yield Chunk("Parcial")
        raise APIError(status_code=500, message="Stream interrupted", llm_provider="openai", model="gpt-4o")

    mock_acompletion.return_value = partial_stream()
    router = RouterLLM(models_config=[
        {"model": "openai/gpt-4o", "api_key": "test-key"},
        {"model": "openai/gpt-4o-mini", "api_key": "test-key"},
    ])

    with pytest.raises(APIError, match="Stream interrupted"):
        _ = [token async for token in router.astream_tokens([HumanMessage(content="Oi")])]

    assert mock_acompletion.call_count == 1


# ----------------- HITL WORKFLOW INTEGRATION TESTS -----------------

def test_real_workflow_rejection_loop():
    config = {"configurable": {"thread_id": "test-rejection-loop"}}
    initial_state = {
        "descricao_necessidade": "Serviços de cloud computing AWS",
        "data_inicial": "2026-07-01",
        "criterios": None,
        "criterios_aprovados": False,
        "candidatos": [],
        "resultados_triagem": [],
        "resultados_aprovados": False,
        "mensagem_erro": None
    }
    
    mock_criterios_1 = CriteriosBusca(
        objeto="Hospedagem em nuvem",
        sinonimos_tecnicos=["cloud", "aws"],
        tipo_classificacao=TipoClassificacao.SIMPLES,
        criterio_completo="AWS Cloud",
        criterio_parcial="Cloud"
    )
    
    with patch("app.workflows.hitl.obter_llm") as mock_obter_llm, \
         patch("app.workflows.hitl.TriageService") as mock_triage_class:
         
        mock_triage_instance = MagicMock()
        mock_triage_class.return_value = mock_triage_instance
        # Return same criteria on first and second calls
        mock_triage_instance.gerar_criterios_de_busca.return_value = mock_criterios_1
        
        # 1. Run criteria generation first time
        events = list(workflow_app.stream(initial_state, config))
        
        # Verify it paused and returned criteria
        state = workflow_app.get_state(config)
        assert state.values["criterios"] == mock_criterios_1
        assert state.values["criterios_aprovados"] is False
        assert state.next == ("node_gerar_criterios",)
        
        # 2. Simulate rejection: user updates criteria_aprovados to False (or it was False) 
        # and wants to resume or regenerate.
        # Note: in real workflow, if criteria_aprovados is False, it conditional-edges back to node_gerar_criterios.
        # Let's resume the stream.
        events2 = list(workflow_app.stream(None, config))
        
        # Let's see if it called gerar_criterios_de_busca again
        assert mock_triage_instance.gerar_criterios_de_busca.call_count == 2
        
        # Let's check state after resumption
        state2 = workflow_app.get_state(config)
        assert state2.values["criterios"] == mock_criterios_1
        assert state2.values["criterios_aprovados"] is False
        assert state2.next == ("node_gerar_criterios",)
        # It's back to the exact same state and node. This is a rejection loop!


# ----------------- DATABASE INTEGRATION TESTS FOR ROUTER V2 -----------------

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from app.db.models import Base, LLMProvider

@pytest.fixture
def temp_db():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(bind=engine)
    TestingSessionLocal = sessionmaker(bind=engine)
    
    with patch("app.db.session.SessionLocal", TestingSessionLocal):
        db = TestingSessionLocal()
        yield db
        db.close()

@patch("litellm.completion")
def test_real_router_loads_from_db(mock_completion, temp_db):
    # Insert LLM providers in DB
    provider1 = LLMProvider(
        name="DB Provider 1",
        model="openai/gpt-4o",
        api_key="db-key-1",
        enabled=True,
        priority=1
    )
    provider2 = LLMProvider(
        name="DB Provider 2",
        model="ollama/llama3",
        enabled=True,
        priority=2
    )
    temp_db.add_all([provider1, provider2])
    temp_db.commit()

    mock_response = MockModelResponse("Response from DB Model", "openai/gpt-4o")
    mock_completion.return_value = mock_response

    router = RouterLLM(models_config=[{"model": "gemini-legacy"}])
    res = router.invoke([HumanMessage(content="Hello DB")])

    assert res.content == "Response from DB Model"
    mock_completion.assert_called_once()
    assert mock_completion.call_args[1]["model"] == "openai/gpt-4o"
    assert mock_completion.call_args[1]["api_key"] == "db-key-1"

@patch("litellm.completion")
def test_real_router_token_limit_skipping(mock_completion, temp_db):
    # Insert two providers:
    # 1. Primary has strict input token limit of 5 (so a 24-character/6-token prompt will exceed it)
    # 2. Secondary has larger token limit (50) and will be picked
    provider1 = LLMProvider(
        name="Strict Token Limit Model",
        model="openai/gpt-4o",
        api_key="db-key-1",
        enabled=True,
        input_token_limit=5,
        priority=1
    )
    provider2 = LLMProvider(
        name="Generous Model",
        model="ollama/llama3",
        enabled=True,
        input_token_limit=50,
        priority=2
    )
    temp_db.add_all([provider1, provider2])
    temp_db.commit()

    mock_response = MockModelResponse("Response from Generous Model", "ollama/llama3")
    mock_completion.return_value = mock_response

    router = RouterLLM(models_config=[{"model": "gemini-legacy"}])
    
    # "A prompt of twenty-four chars" is 29 chars -> estimated 7 tokens (> 5)
    res = router.invoke([HumanMessage(content="A prompt of twenty-four chars")])

    assert res.content == "Response from Generous Model"
    assert mock_completion.call_count == 1
    assert mock_completion.call_args[1]["model"] == "ollama/llama3"



@patch("litellm.completion")
def test_grok_provider_integration(mock_completion, temp_db):
    mock_response = MockModelResponse("Response from xAI Grok", "xai/grok-4.5")
    mock_completion.return_value = mock_response

    router = RouterLLM(models_config=[{"model": "xai/grok-4.5", "api_key": "test-grok-key"}])
    res = router.invoke([HumanMessage(content="Responda apenas com 'OK'.")])

    assert res.content == "Response from xAI Grok"
    mock_completion.assert_called_once()
    assert mock_completion.call_args[1]["model"] == "xai/grok-4.5"
    assert mock_completion.call_args[1]["api_key"] == "test-grok-key"




