import json
from datetime import datetime, timezone
import pytest
from sqlalchemy.orm import Session
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
import uuid

from app.db.models import Base
from app.db.workspace_models import Workspace, WorkspaceConversation, WorkspaceTurn
from app.services.turn_activity import TurnActivityService, serialize_turn

@pytest.fixture
def db_session():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    session = sessionmaker(bind=engine)()
    try:
        yield session
    finally:
        session.close()

def test_live_checkpoint_reload_and_active_guard(db_session):
    from app.domain.agent_contract import AgentEvent, AgentEventType
    workspace = Workspace(id="cp-live", descricao_necessidade="obj", criterios_json="{}")
    conversation = WorkspaceConversation(id="cp-conversation", workspace=workspace)
    db_session.add_all([workspace, conversation])
    db_session.commit()
    service = TurnActivityService(db_session)
    turn_id = service.start_turn(workspace.id, conversation_id=conversation.id)
    service.record_event(workspace.id, turn_id, AgentEvent(AgentEventType.CHECKPOINT, {
        "checkpoint_id": "chk-123", "pergunta": "Proceed?", "opcoes": [{"id": "a", "label": "A"}],
    }), conversation_id=conversation.id)
    turn = service.mark_awaiting_input(workspace.id, turn_id, conversation_id=conversation.id)
    assert turn.completed_at is None
    assert serialize_turn(turn)["outcome_status"] == "awaiting_input"
    assert "checkpoint_id" not in serialize_turn(turn)
    page = service.list_history_page(workspace.id, conversation_id=conversation.id)
    row = page["activity"][0]
    assert json.loads(row.metadata_json)["checkpoint_id"] == "chk-123"
    assert row.conversation_id == conversation.id
    with pytest.raises(ValueError, match="já possui"):
        service.start_turn(workspace.id, conversation_id=conversation.id)
    service.finish_turn(workspace.id, turn_id, status="completed", conversation_id=conversation.id)
    assert turn.completed_at is not None
