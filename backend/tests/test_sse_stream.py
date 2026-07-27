import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from main import app
from app.db.session import get_db
from app.db.models import Base
from app.db.workspace_models import Workspace, WorkspaceCandidate

engine = create_engine("sqlite:///:memory:")
TestingSessionLocal = sessionmaker(bind=engine)
Base.metadata.create_all(bind=engine)


def override_get_db():
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()


app.dependency_overrides[get_db] = override_get_db
client = TestClient(app)


def test_iniciar_analise_endpoint():
    response = client.post(
        "/api/workspace/ws_test_123/deep_analysis/iniciar",
        json={"candidate_ids": [1, 2], "apenas_potencial": "ALTO"}
    )
    assert response.status_code == 200
    data = response.json()
    assert data["workspace_id"] == "ws_test_123"
    assert "candidate_ids=1,2" in data["stream_url"]
    assert data["modo"] == "individual"


def test_responder_checkpoint_endpoint():
    response = client.post(
        "/api/workspace/ws_test_123/deep_analysis/checkpoint",
        json={"acao": "expandir", "apenas_potencial": "ALTO", "limite": 10}
    )
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"
    assert data["acao_recebida"] == "expandir"


def test_analysis_event_generator_auto_approval():
    """Garante que quando há 3+ contratações ALTO (MATCH 100%), o gerador SSE auto-aprova sem bloquear no checkpoint."""
    import json
    import asyncio
    from app.api.analysis_stream import _analysis_event_generator
    from unittest.mock import MagicMock, patch

    db = TestingSessionLocal()
    ws = Workspace(id="ws_auto_approve", descricao_necessidade="Ar condicionado", criterios_json=json.dumps({"objeto": "Ar condicionado"}), status="ready")
    db.add(ws)
    db.commit()


    cands = [
        WorkspaceCandidate(
            workspace_id=ws.id,
            numero_controle_pncp=f"1000{i}-1-000001/2025",
            title=f"Pregão Ar {i}",
            triagem_resultado="MATCH",
            potencial_aprofundamento="ALTO",
            analise_profunda_status="scanned"
        ) for i in range(1, 4)
    ]
    db.add_all(cands)
    db.commit()

    async def run_gen():
        events = []
        with patch("app.api.analysis_stream.MaestroAgentService") as mock_agent_cls:
            mock_agent = MagicMock()
            mock_agent.executar_varredura_rapida.return_value = {
                "total_avaliados": 3,
                "resumo_potenciais": {"ALTO": 3, "MÉDIO": 0, "BAIXO": 0}
            }
            mock_agent_cls.return_value = mock_agent

            async for event in _analysis_event_generator(ws.id, candidate_ids=None, db=db):


                events.append(event)
                if len(events) > 5:
                    break
        return events

    events = asyncio.run(run_gen())
    event_types = [e.get("event") for e in events]

    # Não deve ter emitido o evento de checkpoint porque auto-aprovou com 3+ candidatos ALTO
    assert "checkpoint" not in event_types
    assert "iniciando" in event_types
    assert "varredura" in event_types

    db.close()

