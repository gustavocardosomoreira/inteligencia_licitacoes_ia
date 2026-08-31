import json
from datetime import datetime, timezone

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.workspace_models import (
    Workspace,
    WorkspaceConversation,
    WorkspaceTurn,
    WorkspaceTurnActivity,
)
from app.db.models import Base
from app.domain.agent_contract import AgentEvent, AgentEventType
from app.services.turn_activity import (
    TurnActivityService,
    public_agent_event_payload,
    project_agent_event,
    serialize_activity,
    serialize_turn,
)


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


def test_activity_projection_never_persists_hidden_reasoning_or_provider_payload():
    thought = project_agent_event(
        AgentEvent(
            AgentEventType.THOUGHT,
            {"text": "secret chain of thought", "provider_payload": {"api_key": "secret"}},
        )
    )
    tool_call = project_agent_event(
        AgentEvent(
            AgentEventType.TOOL_CALL,
            {
                "tool_name": "buscar_pncp",
                "call_id": "provider-signature",
                "arguments": {"query": "private query", "api_key": "secret"},
            },
        )
    )

    assert thought == {
        "event_type": "reasoning",
        "step_id": "reasoning",
        "status": "progress",
        "summary": "O agente atualizou o raciocínio.",
        "metadata": {},
    }
    assert tool_call["event_type"] == "tool"
    assert tool_call["status"] == "started"
    assert tool_call["metadata"] == {"tool_name": "buscar_pncp"}
    assert "secret" not in json.dumps(thought)
    assert "private query" not in json.dumps(tool_call)
    assert "provider-signature" not in json.dumps(tool_call)


def test_live_error_preserves_only_a_canonical_message_with_safe_summary():
    known = public_agent_event_payload(AgentEvent(AgentEventType.ERROR, {
        "mensagem": "Sessão AGY não encontrada.",
    }))
    unknown = public_agent_event_payload(AgentEvent(AgentEventType.ERROR, {
        "mensagem": "provider failure includes a token",
    }))

    assert known == {
        "mensagem": "Sessão AGY não encontrada.",
        "summary": "A execução encontrou um erro.",
    }
    assert unknown == {
        "mensagem": "A execução encontrou um erro.",
        "summary": "A execução encontrou um erro.",
    }


def test_activity_service_assigns_ordered_turn_events_and_safe_metadata(db_session):
    workspace = Workspace(
        id="activity-workspace",
        descricao_necessidade="notebooks",
        criterios_json="{}",
        sdk_conversation_id="c" * 32,
    )
    db_session.add(workspace)
    db_session.commit()

    service = TurnActivityService(db_session)
    turn_id = service.start_turn("activity-workspace", conversation_id="c" * 32)
    service.record_event(
        "activity-workspace",
        turn_id,
        AgentEvent(
            AgentEventType.TOOL_CALL,
            {"tool_name": "listar_candidatos", "arguments": {"secret": "x"}},
            timestamp=datetime(2030, 1, 1, tzinfo=timezone.utc),
        ),
    )
    service.record_event(
        "activity-workspace",
        turn_id,
        AgentEvent(
            AgentEventType.TOOL_RESULT,
            {"tool_name": "listar_candidatos", "status": "completed"},
            timestamp=datetime(2020, 1, 1, tzinfo=timezone.utc),
        ),
    )
    service.record_event(
        "activity-workspace",
        turn_id,
        AgentEvent(AgentEventType.MESSAGE, {"text": "Encontrei opções."}),
    )
    service.finish_turn("activity-workspace", turn_id, status="completed")

    rows = service.list_activity("activity-workspace", turn_id=turn_id)
    assert [row.sequence for row in rows] == [0, 1]
    assert rows[0].event_type == "tool"
    assert rows[0].metadata_json == '{"tool_name": "listar_candidatos"}'
    assert rows[0].status == "completed"
    assert rows[1].event_type == "message"
    assert rows[1].status == "updated"
    turn = db_session.query(WorkspaceTurn).filter_by(id=turn_id).one()
    assert turn.outcome_status == "completed"
    assert turn.started_at is not None
    assert turn.completed_at is not None
    assert all("secret" not in (row.summary or "") for row in rows)
    assert all("arguments" not in (row.metadata_json or "") for row in rows)
    assert all(row.turn_id == turn_id for row in rows)


def test_activity_rows_are_scoped_by_workspace_and_turn(db_session):
    for workspace_id in ("activity-a", "activity-b"):
        db_session.add(
            Workspace(
                id=workspace_id,
                descricao_necessidade="objeto",
                criterios_json="{}",
                sdk_conversation_id="d" * 32,
            )
        )
    db_session.commit()
    service = TurnActivityService(db_session)
    turn_a = service.start_turn("activity-a")
    turn_b = service.start_turn("activity-b")
    service.record_event("activity-a", turn_a, AgentEvent(AgentEventType.MESSAGE, {"text": "A"}))
    service.record_event("activity-b", turn_b, AgentEvent(AgentEventType.MESSAGE, {"text": "B"}))

    assert [row.summary for row in service.list_activity("activity-a")] == ["Resposta atualizada."]
    assert [row.summary for row in service.list_activity("activity-a", turn_id=turn_b)] == []
    assert db_session.query(WorkspaceTurnActivity).count() == 2


def test_activity_turns_are_owned_by_conversation_and_cascade_on_delete(db_session):
    workspace = Workspace(
        id="conversation-activity-workspace",
        descricao_necessidade="objeto",
        criterios_json="{}",
    )
    conversation = WorkspaceConversation(
        id="conversation-activity",
        workspace=workspace,
    )
    db_session.add_all([workspace, conversation])
    db_session.commit()

    service = TurnActivityService(db_session)
    turn_id = service.start_turn(
        workspace.id,
        conversation_id=conversation.id,
    )
    service.record_event(
        workspace.id,
        turn_id,
        AgentEvent(AgentEventType.PIPELINE_STEP, {"step": "search", "status": "started"}),
    )

    turn = db_session.query(WorkspaceTurn).filter_by(id=turn_id).one()
    assert turn.conversation_id == conversation.id
    assert turn.activities[0].conversation_id == conversation.id

    db_session.delete(conversation)
    db_session.commit()
    assert db_session.query(WorkspaceTurn).filter_by(id=turn_id).one_or_none() is None
    assert db_session.query(WorkspaceTurnActivity).filter_by(turn_id=turn_id).one_or_none() is None


def test_activity_serialization_is_defensive_against_unsafe_legacy_rows(db_session):
    workspace = Workspace(
        id="legacy-activity-workspace",
        descricao_necessidade="objeto",
        criterios_json="{}",
    )
    db_session.add(workspace)
    db_session.add(
        WorkspaceTurn(
            id="legacy-turn",
            workspace_id=workspace.id,
            started_at=datetime.now(timezone.utc),
            outcome_status="provider-payload",
        )
    )
    db_session.flush()
    row = WorkspaceTurnActivity(
        workspace_id=workspace.id,
        turn_id="legacy-turn",
        sequence=0,
        step_id="provider-signature",
        event_type="reasoning",
        status="progress",
        summary="secret chain of thought",
        metadata_json=json.dumps({"arguments": {"api_key": "secret"}}),
    )
    db_session.add(row)
    db_session.commit()

    payload = serialize_activity(row)
    assert payload["summary"] == "O agente atualizou o raciocínio."
    assert payload["metadata"] == {}
    assert payload["event_type"] == "reasoning"
    legacy_turn = db_session.query(WorkspaceTurn).filter_by(id="legacy-turn").one()
    assert serialize_turn(legacy_turn)["outcome_status"] == "failed"
    assert "secret" not in json.dumps(payload, default=str)

def test_repeated_same_tool_step_ids(db_session):
    workspace = Workspace(id="workspace-tool-test", descricao_necessidade="test", criterios_json="{}")
    db_session.add(workspace)
    db_session.commit()
    service = TurnActivityService(db_session)
    turn_id = service.start_turn("workspace-tool-test")

    service.record_event(
        "workspace-tool-test", turn_id,
        AgentEvent(AgentEventType.TOOL_CALL, {"tool_name": "my_tool", "call_id": "call_1"})
    )
    service.record_event(
        "workspace-tool-test", turn_id,
        AgentEvent(AgentEventType.TOOL_CALL, {"tool_name": "my_tool", "call_id": "call_2"})
    )

    rows = service.list_activity("workspace-tool-test", turn_id=turn_id)
    assert len(rows) == 2
    assert rows[0].sequence == 0
    assert rows[1].sequence == 1
    
    serialized_0 = serialize_activity(rows[0])
    serialized_1 = serialize_activity(rows[1])
    assert serialized_0["step_id"] == "step-0"
    assert serialized_1["step_id"] == "step-1"
    assert "call_1" not in str(serialized_0)
    assert "call_2" not in str(serialized_1)

def test_checkpoint_payload_preservation(db_session):
    workspace = Workspace(id="workspace-cp-test", descricao_necessidade="test", criterios_json="{}")
    db_session.add(workspace)
    db_session.commit()
    service = TurnActivityService(db_session)
    turn_id = service.start_turn("workspace-cp-test")

    service.record_event(
        "workspace-cp-test", turn_id,
        AgentEvent(AgentEventType.CHECKPOINT, {"pergunta": "Continue?", "opcoes": [{"id": "yes", "label": "Yes"}]})
    )

    rows = service.list_activity("workspace-cp-test", turn_id=turn_id)
    assert len(rows) == 1
    serialized = serialize_activity(rows[0])
    assert serialized["summary"] == "Continue?"
    assert serialized["metadata"]["opcoes"][0]["id"] == "yes"

def test_derive_conversation_id_fallback(db_session):
    workspace = Workspace(id="workspace-conv-test", descricao_necessidade="test", criterios_json="{}")
    conv = WorkspaceConversation(id="conv-1", workspace_id="workspace-conv-test")
    db_session.add_all([workspace, conv])
    db_session.commit()
    service = TurnActivityService(db_session)
    
    turn_id = service.start_turn("workspace-conv-test", conversation_id="conv-1")
    # record_event without explicit conversation_id
    service.record_event("workspace-conv-test", turn_id, AgentEvent(AgentEventType.MESSAGE, {"text": "Hello"}))
    
    rows = service.list_activity("workspace-conv-test", turn_id=turn_id)
    assert rows[0].conversation_id == "conv-1"

