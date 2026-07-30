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
            async def fake_run_analysis(db, workspace_id, candidate_ids=None, checkpoint_queue=None, cancel_event=None):
                yield {"type": "iniciando", "payload": {"mensagem": "Iniciando Varredura..."}}
                scan_res = mock_agent.executar_varredura_rapida(db, workspace_id)
                resumo = scan_res.get("resumo_potenciais", {})
                yield {
                    "type": "varredura",
                    "payload": {"total_avaliados": scan_res.get("total_avaliados", 0), "resumo_potenciais": resumo}
                }
            mock_agent.run_analysis.side_effect = fake_run_analysis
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


def test_analysis_event_generator_raciocinio_and_tool_call_routing():
    """Testa explicitamente o roteamento dos novos eventos raciocinio (thoughts) e tool_call no SSE."""
    import json
    import asyncio
    from app.api.analysis_stream import _analysis_event_generator
    from unittest.mock import MagicMock, patch

    db = TestingSessionLocal()
    ws = Workspace(id="ws_raciocinio_test", descricao_necessidade="Servidores", criterios_json=json.dumps({"objeto": "Servidores"}), status="ready")
    db.add(ws)
    db.commit()

    async def run_gen():
        events = []
        with patch("app.api.analysis_stream.MaestroAgentService") as mock_agent_cls:
            mock_agent = MagicMock()
            async def fake_run_analysis(db, workspace_id, candidate_ids=None, checkpoint_queue=None, cancel_event=None):
                yield {"type": "iniciando", "payload": {"mensagem": "Iniciando..."}}
                yield {"type": "thoughts", "payload": "Pensando sobre os requisitos do servidor..."}
                yield {"type": "raciocinio", "payload": {"thoughts": "Analisando compatibilidade da memória..."}}
                yield {
                    "type": "tool_call",
                    "payload": {
                        "tool_name": "extrair_precos",
                        "arguments": {"candidato_id": 42, "doc_id": 101}
                    }
                }
                yield {"type": "concluido", "payload": {"mensagem": "Fim"}}

            mock_agent.run_analysis.side_effect = fake_run_analysis
            mock_agent_cls.return_value = mock_agent

            async for event in _analysis_event_generator(ws.id, candidate_ids=None, db=db):
                events.append(event)
        return events

    events = asyncio.run(run_gen())
    
    # Valida presença dos eventos normalizados
    event_names = [e["event"] for e in events]
    assert "raciocinio" in event_names
    assert "tool_call" in event_names

    # Valida estrutura do payload de raciocinio (convertido de thoughts string)
    rac_string_event = next(e for e in events if e["event"] == "raciocinio" and "Pensando" in e["data"])
    rac_data_1 = json.loads(rac_string_event["data"])
    assert rac_data_1["thoughts"] == "Pensando sobre os requisitos do servidor..."

    # Valida estrutura do payload de raciocinio (dict já formatado)
    rac_dict_event = next(e for e in events if e["event"] == "raciocinio" and "compatibilidade" in e["data"])
    rac_data_2 = json.loads(rac_dict_event["data"])
    assert rac_data_2["thoughts"] == "Analisando compatibilidade da memória..."

    # Valida estrutura do payload de tool_call
    tc_event = next(e for e in events if e["event"] == "tool_call")
    tc_data = json.loads(tc_event["data"])
    assert tc_data["tool_name"] == "extrair_precos"
    assert tc_data["arguments"] == {"candidato_id": 42, "doc_id": 101}

    db.close()


def test_maestro_agent_yields_raciocinio_and_tool_call():
    """Garante que o MaestroAgentService emite eventos raciocinio e tool_call no seu gerador run_analysis."""
    import json
    import asyncio
    from app.services.maestro_agent import MaestroAgentService
    from unittest.mock import MagicMock, patch

    db = TestingSessionLocal()
    ws = Workspace(id="ws_maestro_events", descricao_necessidade="Impressoras", criterios_json=json.dumps({"objeto": "Impressoras"}), status="ready")
    db.add(ws)
    db.commit()

    cand = WorkspaceCandidate(
        workspace_id=ws.id,
        numero_controle_pncp="20001-1-000001/2025",
        title="Pregão Impressoras",
        orgao_nome="TRT",
        triagem_resultado="MATCH",
        potencial_aprofundamento="ALTO",
        analise_profunda_status="scanned"
    )
    db.add(cand)
    db.commit()

    agent = MaestroAgentService()

    async def run():
        events = []
        with patch.object(agent, "analisar_candidato_individual", return_value={"status": "concluido", "analise": {}}):
            async for event in agent.run_analysis(db, ws.id, candidate_ids=[cand.id]):
                events.append(event)
        return events

    events = asyncio.run(run())
    event_types = [e["type"] for e in events]

    assert "raciocinio" in event_types
    assert "tool_call" in event_types

    raciocinio_event = next(e for e in events if e["type"] == "raciocinio")
    assert "thoughts" in raciocinio_event["payload"]

    tool_call_event = next(e for e in events if e["type"] == "tool_call")
    assert "tool_name" in tool_call_event["payload"]
    assert "arguments" in tool_call_event["payload"]

    db.close()


