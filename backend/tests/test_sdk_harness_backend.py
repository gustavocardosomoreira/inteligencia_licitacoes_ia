import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.models import Base
from app.db.workspace_models import Workspace, WorkspaceConversation, WorkspaceConversationLease
from app.services.maestro_agent import MaestroAgentService, WorkspaceAgentRuntime
from app.workspace_core.service import WorkspaceCoreService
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

def test_workspace_conversation_lease_is_exclusive_and_refreshable(db_session):
    ws = Workspace(
        descricao_necessidade="Teste lease",
        criterios_json='{"objeto": "teste"}',
    )
    db_session.add(ws)
    db_session.commit()
    service = WorkspaceCoreService()
    conversation_a = service.ensure_initial_conversation(db_session, ws.id)
    conversation_b = WorkspaceConversation(workspace_id=ws.id, title="Conversa B")
    db_session.add(conversation_b)
    db_session.commit()

    assert service.acquire_conversation_lease(db_session, ws.id, "turn-a", conversation_a.id)
    assert not service.acquire_conversation_lease(db_session, ws.id, "turn-b", conversation_a.id)
    assert service.acquire_conversation_lease(db_session, ws.id, "turn-a", conversation_a.id)
    assert service.acquire_conversation_lease(db_session, ws.id, "turn-b", conversation_b.id)
    service.release_conversation_lease(
        db_session, ws.id, "turn-b", conversation_id=conversation_a.id
    )
    assert db_session.query(WorkspaceConversationLease).filter_by(
        workspace_id=ws.id,
        conversation_id=conversation_b.id,
        lease_token="turn-b",
    ).one_or_none() is not None
    assert service.acquire_conversation_lease(
        db_session, ws.id, "turn-b", conversation_a.id
    ) is False

    lease = db_session.query(WorkspaceConversationLease).filter_by(
        workspace_id=ws.id,
        conversation_id=conversation_a.id,
    ).one()
    lease.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    db_session.commit()
    assert service.acquire_conversation_lease(db_session, ws.id, "turn-b", conversation_a.id)


def test_workspace_conversation_lease_can_be_renewed_by_owner(db_session):
    ws = Workspace(descricao_necessidade="Teste renewal", criterios_json="{}")
    db_session.add(ws)
    db_session.commit()
    service = WorkspaceCoreService()
    conversation = service.ensure_initial_conversation(db_session, ws.id)
    db_session.commit()

    assert service.acquire_conversation_lease(
        db_session, ws.id, "turn-renew", conversation.id, ttl_seconds=1
    )
    before = db_session.query(WorkspaceConversationLease).filter_by(
        workspace_id=ws.id,
        conversation_id=conversation.id,
    ).one().expires_at

    assert service.renew_conversation_lease(
        db_session,
        ws.id,
        "turn-renew",
        ttl_seconds=300,
        conversation_id=conversation.id,
    )
    after = db_session.query(WorkspaceConversationLease).filter_by(
        workspace_id=ws.id,
        conversation_id=conversation.id,
    ).one().expires_at
    assert after > before
    assert not service.renew_conversation_lease(
        db_session,
        ws.id,
        "other-turn",
        conversation_id=conversation.id,
    )


def test_workspace_conversation_lease_cannot_be_renewed_after_expiry(db_session):
    ws = Workspace(descricao_necessidade="Teste renewal expiry", criterios_json="{}")
    db_session.add(ws)
    db_session.commit()
    service = WorkspaceCoreService()
    conversation = service.ensure_initial_conversation(db_session, ws.id)
    db_session.commit()

    assert service.acquire_conversation_lease(
        db_session, ws.id, "turn-expired-renew", conversation.id
    )
    lease = db_session.query(WorkspaceConversationLease).filter_by(
        workspace_id=ws.id,
        conversation_id=conversation.id,
    ).one()
    lease.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    db_session.commit()

    assert not service.renew_conversation_lease(
        db_session,
        ws.id,
        "turn-expired-renew",
        conversation_id=conversation.id,
    )
