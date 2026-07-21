import pytest
from unittest.mock import MagicMock
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.models import Base
from app.domain.models import ContratacaoPNCP
from app.services.workspace_service import WorkspaceService
from app.services.workspace_agent import WorkspaceAgent

@pytest.fixture
def db_session():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine)
    session = Session()
    yield session
    session.close()

@pytest.fixture
def mock_ingestion():
    mock = MagicMock()
    mock.buscar_lista_contratacoes.return_value = [
        ContratacaoPNCP(
            numero_controle_pncp="00000000000191-1-000001/2026",
            orgao_nome="Prefeitura de SP",
            title="Aquisição de Água",
            description="Fornecimento de água mineral 20L",
            valorTotalEstimado=50000.0,
            data_publicacao_pncp="2026-01-01",
            modalidade_id=1,
            uf="SP"
        )
    ]
    return mock

def test_workspace_agent_run_task(db_session, mock_ingestion):
    mock_llm = MagicMock()
    mock_res = MagicMock()
    mock_res.content = "Resumo do Agente: 1 edital analisado com sucesso."
    mock_llm.invoke.return_value = mock_res

    service = WorkspaceService(ingestion_service=mock_ingestion)
    ws = service.create_workspace(
        db=db_session,
        descricao_necessidade="Água mineral",
        criterios={"objeto": "água mineral"},
        max_pncp_results=10
    )

    agent = WorkspaceAgent(workspace_service=service, llm=mock_llm)
    events = list(agent.run_task(db_session, ws.id, "Analise os editais para ISO 9001"))

    assert len(events) >= 3
    assert events[-1]["step"] == "completed"
    assert "Resumo do Agente" in events[-1]["result"]
