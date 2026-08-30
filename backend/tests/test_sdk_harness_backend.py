import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.models import Base
from app.db.workspace_models import Workspace
from app.services.maestro_agent import MaestroAgentService, WorkspaceAgentRuntime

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
        sdk_conversation_id="conv-123456-abc"
    )
    db_session.add(ws)
    db_session.commit()

    retrieved = db_session.query(Workspace).filter_by(id=ws.id).first()
    assert retrieved is not None
    assert retrieved.sdk_conversation_id == "conv-123456-abc"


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
    saved_id = service.save_sdk_conversation_id(db_session, ws.id, "conv-antigravity-999")
    assert saved_id == "conv-antigravity-999"

    # Get conversation ID
    retrieved_id = service.get_sdk_conversation_id(db_session, ws.id)
    assert retrieved_id == "conv-antigravity-999"
