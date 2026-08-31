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

def test_checkpoint_creation_integrity(db_session):
    workspace = Workspace(id="cp-integrity", descricao_necessidade="obj", criterios_json="{}")
    db_session.add(workspace)
    db_session.commit()
    service = TurnActivityService(db_session)
    turn_id = service.start_turn("cp-integrity")

    turn = db_session.query(WorkspaceTurn).filter_by(id=turn_id).one()
    assert turn.outcome_status == "running"
    
    service.finish_turn(
        "cp-integrity", 
        turn_id, 
        status="waiting_for_input",
        checkpoint_id="chk-123",
        checkpoint_question="How to proceed?",
        checkpoint_options=[{"id": "a", "label": "A"}]
    )
    
    turn = db_session.query(WorkspaceTurn).filter_by(id=turn_id).one()
    assert turn.outcome_status == "waiting_for_input"
    assert turn.checkpoint_id == "chk-123"
    assert turn.checkpoint_question == "How to proceed?"
    assert turn.checkpoint_options_json == json.dumps([{"id": "a", "label": "A"}])

def test_missing_checkpoint_id_fails(db_session):
    workspace = Workspace(id="cp-missing", descricao_necessidade="obj", criterios_json="{}")
    db_session.add(workspace)
    db_session.commit()
    service = TurnActivityService(db_session)
    turn_id = service.start_turn("cp-missing")
    
    with pytest.raises(ValueError, match="checkpoint_id is required"):
        service.finish_turn("cp-missing", turn_id, status="waiting_for_input")

def test_active_session_guard(db_session):
    workspace = Workspace(id="cp-guard", descricao_necessidade="obj", criterios_json="{}")
    db_session.add(workspace)
    db_session.commit()
    service = TurnActivityService(db_session)
    service.start_turn("cp-guard")
    
    with pytest.raises(ValueError, match="já possui"):
        service.start_turn("cp-guard")
        
    turn_id2 = uuid.uuid4().hex
    db_session.add(WorkspaceTurn(id=turn_id2, workspace_id="cp-guard", outcome_status="waiting_for_input"))
    db_session.commit()
    
    with pytest.raises(ValueError, match="já possui"):
        service.start_turn("cp-guard")

def test_checkpoint_reload_hydration(db_session):
    workspace = Workspace(id="cp-reload", descricao_necessidade="obj", criterios_json="{}")
    turn = WorkspaceTurn(
        id="turn-xyz", 
        workspace_id="cp-reload", 
        outcome_status="waiting_for_input",
        checkpoint_id="chk-999",
        checkpoint_question="Proceed?",
        checkpoint_options_json=json.dumps([{"id": "y", "label": "Yes"}])
    )
    db_session.add(workspace)
    db_session.add(turn)
    db_session.commit()
    
    payload = serialize_turn(turn)
    assert payload["outcome_status"] == "waiting_for_input"
    assert payload["checkpoint_id"] == "chk-999"
    assert payload["checkpoint_question"] == "Proceed?"
    assert payload["checkpoint_options"] == [{"id": "y", "label": "Yes"}]

def test_legacy_awaiting_input_normalization(db_session):
    workspace = Workspace(id="cp-legacy", descricao_necessidade="obj", criterios_json="{}")
    turn = WorkspaceTurn(
        id="turn-legacy", 
        workspace_id="cp-legacy", 
        outcome_status="awaiting_input",
        checkpoint_id="chk-leg",
        checkpoint_question="Legacy?",
        checkpoint_options_json="[]"
    )
    db_session.add(workspace)
    db_session.add(turn)
    db_session.commit()
    
    payload = serialize_turn(turn)
    assert payload["outcome_status"] == "waiting_for_input"

    service = TurnActivityService(db_session)
    with pytest.raises(ValueError, match="já possui"):
        service.start_turn("cp-legacy")

    workspace2 = Workspace(id="cp-legacy-2", descricao_necessidade="obj", criterios_json="{}")
    db_session.add(workspace2)
    db_session.commit()
    t2 = service.start_turn("cp-legacy-2")
    service.finish_turn("cp-legacy-2", t2, status="awaiting_input", checkpoint_id="chk")
    turn2 = db_session.query(WorkspaceTurn).filter_by(id=t2).one()
    assert turn2.outcome_status == "waiting_for_input"

def test_legacy_resume_missing_checkpoint_id(db_session):
    workspace = Workspace(id="cp-legacy-resume", descricao_necessidade="obj", criterios_json="{}")
    turn = WorkspaceTurn(
        id="turn-legacy-resume",
        workspace_id="cp-legacy-resume",
        outcome_status="awaiting_input",
        checkpoint_id=None,
        checkpoint_question=None,
        checkpoint_options_json=None
    )
    db_session.add(workspace)
    db_session.add(turn)
    db_session.commit()

    service = TurnActivityService(db_session)

    from app.services.turn_activity import TurnStateError
    payload = serialize_turn(turn)
    assert payload["outcome_status"] == "waiting_for_input"
    assert "checkpoint_id" not in payload

    # A nullable legacy checkpoint remains visible but cannot be resumed by
    # fabricating a sentinel ID on either client or server.
    with pytest.raises(TurnStateError, match="não possui um identificador seguro"):
        service.resume_turn("cp-legacy-resume", "chk-123")
    with pytest.raises(TurnStateError, match="não possui um identificador seguro"):
        service.resume_turn("cp-legacy-resume", "legacy")

    updated = db_session.query(WorkspaceTurn).filter_by(id="turn-legacy-resume").one()
    assert updated.outcome_status == "awaiting_input"
