import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.models import Base
from app.db.workspace_models import Workspace, WorkspaceConversationLease
from app.services.maestro_agent import InvalidSavedAgentConversationError
from app.services.maestro_agent import MaestroAgentService, WorkspaceAgentRuntime
from app.services.workspace_service import WorkspaceService
from datetime import datetime, timedelta, timezone

@pytest.fixture
def db_session():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine)
    session = Session()
    yield session
    session.close()

def test_workspace_sdk_conversation_id_field(db_session):
    ws = Workspace(
        descricao_necessidade="Teste SDK Harness",
        criterios_json='{"objeto": "teste"}',
        sdk_conversation_id="c" * 32
    )
    db_session.add(ws)
    db_session.commit()

    retrieved = db_session.query(Workspace).filter_by(id=ws.id).first()
    assert retrieved is not None
    assert retrieved.sdk_conversation_id == "c" * 32


def test_workspace_persists_exact_sdk_storage_path(db_session):
    ws = Workspace(
        descricao_necessidade="Teste SDK storage",
        criterios_json='{"objeto": "teste"}',
        sdk_storage_path="/persistent/agy/workspace-1",
    )
    db_session.add(ws)
    db_session.commit()

    retrieved = db_session.query(Workspace).filter_by(id=ws.id).one()
    assert retrieved.sdk_storage_path == "/persistent/agy/workspace-1"

def test_maestro_agent_initializes_the_agy_runtime():
    service = MaestroAgentService()
    assert isinstance(service.runtime, WorkspaceAgentRuntime)

def test_maestro_agent_sdk_conversation_id_helpers(db_session):
    ws = Workspace(
        descricao_necessidade="Teste Maestro Helpers",
        criterios_json='{"objeto": "teste"}'
    )
    db_session.add(ws)
    db_session.commit()

    service = MaestroAgentService()
    # Initially None
    assert service.get_sdk_conversation_id(db_session, ws.id) is None

    # Save conversation ID
    saved_id = service.save_sdk_conversation_id(db_session, ws.id, "d" * 32)
    assert saved_id == "d" * 32

    # Get conversation ID
    retrieved_id = service.get_sdk_conversation_id(db_session, ws.id)
    assert retrieved_id == "d" * 32


def test_maestro_agent_does_not_save_an_invalid_conversation_id(db_session):
    ws = Workspace(
        descricao_necessidade="Teste de identidade inválida",
        criterios_json="{}",
    )
    db_session.add(ws)
    db_session.commit()
    service = MaestroAgentService()

    with pytest.raises(InvalidSavedAgentConversationError):
        service.save_sdk_conversation_id(db_session, ws.id, "x" * 31 + "_")

    assert db_session.query(Workspace).filter_by(id=ws.id).one().sdk_conversation_id is None


def test_workspace_conversation_lease_is_exclusive_and_refreshable(db_session):
    ws = Workspace(
        descricao_necessidade="Teste lease",
        criterios_json='{"objeto": "teste"}',
    )
    db_session.add(ws)
    db_session.commit()
    service = WorkspaceService()

    assert service.acquire_conversation_lease(db_session, ws.id, "turn-a")
    assert not service.acquire_conversation_lease(db_session, ws.id, "turn-b")
    assert service.acquire_conversation_lease(db_session, ws.id, "turn-a")
    service.release_conversation_lease(db_session, ws.id, "turn-b")
    assert service.acquire_conversation_lease(db_session, ws.id, "turn-b") is False

    lease = db_session.query(WorkspaceConversationLease).filter_by(workspace_id=ws.id).one()
    lease.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    db_session.commit()
    assert service.acquire_conversation_lease(db_session, ws.id, "turn-b")


def test_workspace_conversation_lease_can_be_renewed_by_owner(db_session):
    ws = Workspace(descricao_necessidade="Teste renewal", criterios_json="{}")
    db_session.add(ws)
    db_session.commit()
    service = WorkspaceService()

    assert service.acquire_conversation_lease(db_session, ws.id, "turn-renew", ttl_seconds=1)
    before = db_session.query(WorkspaceConversationLease).filter_by(workspace_id=ws.id).one().expires_at

    assert service.renew_conversation_lease(db_session, ws.id, "turn-renew", ttl_seconds=300)
    after = db_session.query(WorkspaceConversationLease).filter_by(workspace_id=ws.id).one().expires_at
    assert after > before
    assert not service.renew_conversation_lease(db_session, ws.id, "other-turn")
