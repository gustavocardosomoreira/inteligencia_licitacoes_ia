import json
import pytest
from unittest.mock import MagicMock, patch
from app.services.triage import TriageService
from app.llm.router import RouterLLM
from app.domain.models import CriteriosBusca, ContratacaoPNCP, TipoClassificacao

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from app.db.models import Base

class MockModelResponse(dict):
    def __init__(self, content, model="openai/gpt-4o"):
        self.choices = [MagicMock(message=MagicMock(content=content))]
        super().__init__(choices=self.choices)
        self.model = model
    def get(self, key, default=None):
        if key == "model":
            return self.model
        return super().get(key, default)

@pytest.fixture(autouse=True)
def mock_db_session():
    """Garante que a conexão de banco de dados do RouterLLM aponte para um banco em memória vazio."""
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(bind=engine)
    TestingSessionLocal = sessionmaker(bind=engine)
    with patch("app.db.session.SessionLocal", TestingSessionLocal):
        yield

@pytest.fixture
def triage_service():
    """Instancia o TriageService utilizando um RouterLLM configurado com credenciais fictícias."""
    dummy_config = [{"model": "openai/gpt-4o", "api_key": "dummy-key"}]
    llm = RouterLLM(models_config=dummy_config)
    return TriageService(llm=llm)

@patch("litellm.completion")
def test_gerar_criterios_de_busca_success(mock_completion, triage_service):
    """Garante que gerar_criterios_de_busca envia o input do usuário ao LLM e faz o parse da resposta em CriteriosBusca."""
    mock_json = {
        "objeto": "Serviço de Nuvem",
        "sinonimos_tecnicos": ["cloud", "aws", "nuvem"],
        "tipo_classificacao": 1,
        "criterio_completo": "Hospedagem em nuvem AWS",
        "criterio_parcial": "Hospedagem em nuvem geral"
    }
    
    mock_completion.return_value = MockModelResponse(json.dumps(mock_json))
    
    res = triage_service.gerar_criterios_de_busca("Preciso de infraestrutura de nuvem AWS")
    
    assert isinstance(res, CriteriosBusca)
    assert res.objeto == "Serviço de Nuvem"
    assert res.sinonimos_tecnicos == ["cloud", "aws", "nuvem"]
    assert res.tipo_classificacao == TipoClassificacao.SIMPLES
    assert res.criterio_completo == "Hospedagem em nuvem AWS"
    
    mock_completion.assert_called_once()
    called_kwargs = mock_completion.call_args[1]
    assert called_kwargs["model"] == "openai/gpt-4o"
    assert "Preciso de infraestrutura de nuvem AWS" in called_kwargs["messages"][0]["content"]

@patch("litellm.completion")
def test_avaliar_candidatos_success(mock_completion, triage_service):
    """Garante que avaliar_candidatos envia os critérios e os dados do candidato para classificação no LLM."""
    mock_json = {
        "analysis": "A contratação atende a todos os requisitos do escopo.",
        "resultado": "MATCH"
    }
    mock_completion.return_value = MockModelResponse(json.dumps(mock_json))
    
    criterios = CriteriosBusca(
        objeto="Serviço de Nuvem",
        sinonimos_tecnicos=["cloud", "aws"],
        tipo_classificacao=TipoClassificacao.SIMPLES,
        criterio_completo="AWS Cloud",
        criterio_parcial="Cloud"
    )
    
    candidatos = [
        ContratacaoPNCP(
            numero_controle_pncp="12345-2026-0001",
            orgao_nome="Ministério da Tecnologia",
            modalidade_id=1,
            data_publicacao_pncp="2026-07-05",
            valorTotalEstimado=150000.0,
            title="Licitação Nuvem",
            description="Contratação de infraestrutura de nuvem AWS"
        )
    ]
    
    res = triage_service.avaliar_candidatos(criterios=criterios, candidatos=candidatos)
    
    assert len(res) == 1
    assert res[0]["contratacao"]["numero_controle_pncp"] == "12345-2026-0001"
    assert res[0]["triagem_ia"]["resultado"] == "MATCH"
    assert res[0]["triagem_ia"]["analysis"] == "A contratação atende a todos os requisitos do escopo."
    
    mock_completion.assert_called_once()
    called_kwargs = mock_completion.call_args[1]
    prompt_content = called_kwargs["messages"][0]["content"]
    assert "Serviço de Nuvem" in prompt_content
    assert "Contratação de infraestrutura de nuvem AWS" in prompt_content
    assert "150000" in prompt_content

@patch("litellm.completion")
def test_avaliar_candidatos_passes_reasoning_effort_none(mock_completion, triage_service):
    """Garante que a passagem de reasoning_effort='none' em avaliar_candidatos atinge o litellm.completion."""
    mock_json = {
        "analysis": "Item descartado.",
        "resultado": "DISCARD"
    }
    mock_completion.return_value = MockModelResponse(json.dumps(mock_json))
    
    criterios = CriteriosBusca(
        objeto="Serviço de Nuvem",
        sinonimos_tecnicos=["cloud"],
        tipo_classificacao=TipoClassificacao.SIMPLES,
        criterio_completo="AWS",
        criterio_parcial="Cloud"
    )
    
    candidatos = [
        ContratacaoPNCP(
            numero_controle_pncp="9999-2026-0001",
            orgao_nome="Órgão Exemplo",
            modalidade_id=1,
            data_publicacao_pncp="2026-07-05",
            valorTotalEstimado=100.0,
            title="Outro Objeto",
            description="Aquisição de cadeiras"
        )
    ]
    
    res = triage_service.avaliar_candidatos(
        criterios=criterios, 
        candidatos=candidatos, 
        reasoning_effort="none"
    )
    
    assert len(res) == 1
    assert res[0]["triagem_ia"]["resultado"] == "DISCARD"
    
    mock_completion.assert_called_once()
    called_kwargs = mock_completion.call_args[1]
    assert called_kwargs.get("reasoning_effort") == "none"

@patch("litellm.completion")
def test_reasoning_effort_levels_supported(mock_completion, triage_service):
    """Garante que todos os 4 níveis de reasoning_effort (none, low, medium, high) são suportados."""
    mock_json = {"objeto": "Teste", "sinonimos_tecnicos": [], "tipo_classificacao": 1, "criterio_completo": "", "criterio_parcial": ""}
    mock_completion.return_value = MockModelResponse(json.dumps(mock_json))
    
    for level in ["none", "low", "medium", "high"]:
        triage_service.gerar_criterios_de_busca("Descrição de teste", reasoning_effort=level)
        last_call_kwargs = mock_completion.call_args[1]
        assert last_call_kwargs.get("reasoning_effort") == level


@patch("litellm.completion")
def test_avaliar_candidatos_batch_llm_success(mock_completion, triage_service):
    """Garante que avaliar_candidatos_batch_llm agrupa candidatos em 1 só chamada LLM e faz parse das avaliações."""
    mock_batch_json = {
        "avaliacoes": [
            {
                "candidate_id": "101",
                "resultado": "MATCH",
                "analysis": "Atende totalmente ao escopo de nuvem."
            },
            {
                "candidate_id": "102",
                "resultado": "DISCARD",
                "analysis": "Fornecimento de merenda escolar não é relacionado."
            }
        ]
    }
    mock_completion.return_value = MockModelResponse(json.dumps(mock_batch_json))

    criterios = CriteriosBusca(
        objeto="Serviço de Nuvem",
        sinonimos_tecnicos=["cloud", "aws"],
        tipo_classificacao=TipoClassificacao.SIMPLES
    )

    candidates_data = [
        {"id": 101, "title": "Licitação AWS", "description": "Servidores de nuvem", "valor": 50000.0},
        {"id": 102, "title": "Aquisição de Alimentos", "description": "Merenda escolar", "valor": 12000.0}
    ]

    res_map = triage_service.avaliar_candidatos_batch_llm(
        criterios=criterios,
        candidates_data=candidates_data,
        llm_batch_size=10
    )

    assert len(res_map) == 2
    assert res_map["101"].resultado.value == "MATCH"
    assert res_map["101"].analysis == "Atende totalmente ao escopo de nuvem."
    assert res_map["102"].resultado.value == "DISCARD"
    assert res_map["102"].analysis == "Fornecimento de merenda escolar não é relacionado."

    # Deve ter chamado litellm.completion exatamente 1 vez
    mock_completion.assert_called_once()


@patch("litellm.completion")
def test_avaliar_candidatos_batch_llm_fallback(mock_completion, triage_service):
    """Garante que se a chamada em lote falhar, o fallback individual é acionado automaticamente."""
    mock_single_json = {
        "resultado": "MATCH",
        "analysis": "Avaliação via fallback individual."
    }

    # Primeira chamada (batch) gera exceção, segunda e terceira chamadas (fallback single) retornam sucesso
    mock_completion.side_effect = [
        Exception("LLM Batch error"),
        MockModelResponse(json.dumps(mock_single_json)),
        MockModelResponse(json.dumps(mock_single_json))
    ]

    criterios = CriteriosBusca(
        objeto="Serviço de Nuvem",
        sinonimos_tecnicos=["cloud"],
        tipo_classificacao=TipoClassificacao.SIMPLES
    )

    candidates_data = [
        {"id": 201, "title": "Candidato 1", "description": "Desc 1", "valor": 1000.0},
        {"id": 202, "title": "Candidato 2", "description": "Desc 2", "valor": 2000.0}
    ]

    res_map = triage_service.avaliar_candidatos_batch_llm(
        criterios=criterios,
        candidates_data=candidates_data,
        llm_batch_size=10
    )

    assert len(res_map) == 2
    assert res_map["201"].resultado.value == "MATCH"
    assert res_map["202"].resultado.value == "MATCH"
    assert mock_completion.call_count == 3  # 1 batch + 2 single fallbacks
