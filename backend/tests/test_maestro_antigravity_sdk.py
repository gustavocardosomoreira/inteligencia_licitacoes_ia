import pytest
import asyncio
from unittest.mock import AsyncMock, MagicMock, patch
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.models import Base
from app.db.workspace_models import Workspace, WorkspaceCandidate
from app.domain.agent_contract import AgentInputContext, AgentEventType
from app.domain.hitl import HitlCheckpointInterrupt, HitlState
from app.services.maestro_agent import MaestroAgentService


@pytest.fixture
def db_session():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine)
    session = Session()
    yield session
    session.close()


def test_build_system_prompt(db_session):
    ws = Workspace(
        id="ws-prompt-1",
        descricao_necessidade="Estufas Agrícolas",
        criterios_json='{"objeto": "estufa"}',
        maestro_instructions="Instrução do usuário: ignorar marca X"
    )
    db_session.add(ws)
    db_session.commit()

    context = AgentInputContext(
        workspace_id=ws.id,
        workspace_type="pesquisa_precos",
        descricao_necessidade=ws.descricao_necessidade,
        criterios={"objeto": "estufa"},
        maestro_instructions=ws.maestro_instructions,
        user_message="Iniciar pesquisa completa"
    )

    service = MaestroAgentService()
    prompt = service.build_system_prompt(context)

    assert "Estufas Agrícolas" in prompt
    assert "Instrução do usuário: ignorar marca X" in prompt
    assert "Art. 23" in prompt or "Maestro" in prompt


@pytest.mark.asyncio
async def test_stream_run_catches_hitl_interrupt(db_session):
    ws = Workspace(
        id="ws-hitl-stream",
        descricao_necessidade="Licitação servidor",
        criterios_json='{"objeto": "servidor"}'
    )
    db_session.add(ws)
    db_session.commit()

    context = AgentInputContext(
        workspace_id=ws.id,
        workspace_type="pesquisa_precos",
        descricao_necessidade=ws.descricao_necessidade,
        criterios={"objeto": "servidor"},
        maestro_instructions="",
        user_message="Executar pesquisa"
    )

    service = MaestroAgentService()

    # Moca a chamada do chat do SDK para disparar um HitlCheckpointInterrupt
    async def mock_chat(*args, **kwargs):
        raise HitlCheckpointInterrupt(
            pergunta="Aprovar contratação parcial?",
            opcoes=["sim", "não"],
            checkpoint_id="cp_test_99",
            conversation_history=[{"role": "user", "content": "Executar pesquisa"}],
            pending_tool_call_id="call_tool_1"
        )
        yield  # make it an async generator

    service.agent_harness.chat = mock_chat

    events = []
    async for event in service.stream_run(context, db=db_session):
        events.append(event)

    assert len(events) == 1
    assert events[0].event_type == AgentEventType.CHECKPOINT
    assert events[0].payload["checkpoint_id"] == "cp_test_99"

    # Confirma que o estado foi persistido na tabela Workspaces
    db_ws = db_session.query(Workspace).filter_by(id=ws.id).first()
    assert db_ws.hitl_state_json is not None
    restored_state = HitlState.model_validate_json(db_ws.hitl_state_json)
    assert restored_state.pergunta == "Aprovar contratação parcial?"


def test_build_resume_history(db_session):
    hitl_state = HitlState(
        checkpoint_id="cp_test_99",
        pergunta="Aprovar?",
        opcoes=["sim", "não"],
        conversation_history=[{"role": "user", "content": "Executar"}],
        pending_tool_call_id="call_tool_1"
    )
    ws = Workspace(
        id="ws-resume-1",
        descricao_necessidade="Servidor",
        criterios_json="{}",
        hitl_state_json=hitl_state.model_dump_json()
    )
    db_session.add(ws)
    db_session.commit()

    service = MaestroAgentService()
    resumed_history = service.build_resume_history(db_session, ws.id, "sim")

    assert len(resumed_history) == 2
    assert resumed_history[1]["role"] == "tool"
    assert resumed_history[1]["tool_call_id"] == "call_tool_1"
    assert "sim" in resumed_history[1]["content"]

    # Confirma que o hitl_state_json no banco foi limpo
    db_ws = db_session.query(Workspace).filter_by(id=ws.id).first()
    assert db_ws.hitl_state_json is None
