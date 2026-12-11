import json
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.api.execution_dependencies import get_authorization_policy
from app.db.models import Base
from app.db.session import get_db
from app.db.workspace_models import (
    Workspace,
    WorkspaceCandidate,
    WorkspaceConversationLease,
    WorkspaceTurn,
)
from app.domain.agent_contract import AgentEvent, AgentEventType, AgentInputContext
from app.domain.tools import create_scoped_domain_tools
from app.services.maestro_agent import MaestroAgentService
from app.services.scheduler import MetadataScheduler
from app.workspace_core import (
    AuthorizationDenied,
    ExecutionContext,
    ExecutionOrigin,
    WorkspaceCoreService,
)


class _RecordingDenyPolicy:
    def __init__(self):
        self.calls = []

    def authorize(self, context, **kwargs):
        self.calls.append((context, kwargs))
        raise AuthorizationDenied("negado pelo teste #121")


class _AgentToolOnlyDenyPolicy:
    def __init__(self):
        self.calls = []

    def authorize(self, context, **kwargs):
        self.calls.append((context, kwargs))
        if kwargs.get("action") == "agent_tool.invoke":
            raise AuthorizationDenied("agent tool negada")


class _ActiveWorkspaceOnlyPolicy:
    def __init__(self, workspace_id):
        self.workspace_id = workspace_id
        self.calls = []

    def authorize(self, context, **kwargs):
        self.calls.append((context, kwargs))
        if kwargs.get("workspace_id") != self.workspace_id:
            raise AuthorizationDenied("fallback global negado")


@pytest.fixture()
def database(tmp_path):
    engine = create_engine(
        f"sqlite:///{(tmp_path / 'scoped-execution-121.db').as_posix()}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(bind=engine)
    factory = sessionmaker(bind=engine)
    try:
        yield factory
    finally:
        Base.metadata.drop_all(bind=engine)


@pytest.mark.parametrize(
    ("method", "path", "payload"),
    [
        ("POST", "/api/workspace/ws-121-deny/chat/stream", {"message": "pesquise", "conversation_id": "conversation-121-deny", "client_message_id": "message-121"}),
        ("POST", "/api/workspace/ws-121-deny/turns/missing/cancel", {}),
        (
            "POST",
            "/api/workspace/ws-121-deny/investigations/missing/finish",
            {"status": "cancelled", "completion_reason": "Pedido do usuário."},
        ),
        (
            "POST",
            "/api/workspace/ws-121-deny/turns/missing/input",
            {"checkpoint_id": "checkpoint-121", "answer": "sim"},
        ),
        ("GET", "/api/workspace/ws-121-deny/activity?conversation_id=conversation-121-deny", None),
    ],
)
def test_http_and_sse_turn_entry_deny_before_effects(database, method, path, payload):
    from main import app

    db = database()
    db.add(
        Workspace(
            id="ws-121-deny",
            descricao_necessidade="Aquisição de notebooks",
            criterios_json=json.dumps({"objeto": "notebook"}),
        )
    )
    db.commit()
    db.close()

    policy = _RecordingDenyPolicy()

    def override_get_db():
        session = database()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_authorization_policy] = lambda: policy
    try:
        response = TestClient(app).request(method, path, json=payload)
        assert response.status_code == 403
        assert policy.calls
        assert policy.calls[0][0].origin is ExecutionOrigin.HTTP

        verify = database()
        try:
            assert verify.query(WorkspaceTurn).count() == 0
            assert verify.query(WorkspaceConversationLease).count() == 0
        finally:
            verify.close()
    finally:
        app.dependency_overrides.pop(get_authorization_policy, None)
        app.dependency_overrides.pop(get_db, None)


def test_agent_tool_denial_uses_agent_tool_origin_before_opening_invocation_session(monkeypatch):
    policy = _RecordingDenyPolicy()
    created_sessions = []

    class FakeSession:
        def close(self):
            pass

    def session_factory():
        session = FakeSession()
        created_sessions.append(session)
        return session

    def fake_create_domain_tools(db, **_kwargs):
        def contratacoes_listar(visao, busca, filtros, pagina):
            pytest.fail("A operação não pode executar sem autorização.")

        return [contratacoes_listar]

    monkeypatch.setattr("app.domain.tools.create_domain_tools", fake_create_domain_tools)
    context = ExecutionContext.system(
        "ws-tool-121",
        subject="maestro-agent",
        origin=ExecutionOrigin.AGENT_TOOL,
    )
    tools = create_scoped_domain_tools(
        session_factory,
        "ws-tool-121",
        execution_context=context,
        authorization_policy=policy,
    )

    assert len(created_sessions) == 1  # prototype only
    with pytest.raises(AuthorizationDenied, match="negado"):
        tools[0](visao="contratacoes", busca=None, filtros=None, pagina={"limite": 5, "continuacao": None})
    assert len(created_sessions) == 1
    assert policy.calls[0][0].origin is ExecutionOrigin.AGENT_TOOL


def test_maestro_agent_tool_preserves_http_principal_without_privilege_escalation(monkeypatch):
    policy = _AgentToolOnlyDenyPolicy()
    created_sessions = []

    class FakeSession:
        def close(self):
            pass

    def session_factory():
        session = FakeSession()
        created_sessions.append(session)
        return session

    def fake_create_domain_tools(db, **_kwargs):
        def contratacoes_listar(visao, busca, filtros, pagina):
            pytest.fail("A operação não pode executar sem autorização.")

        return [contratacoes_listar]

    monkeypatch.setattr("app.domain.tools.create_domain_tools", fake_create_domain_tools)
    service = MaestroAgentService(
        llm=MagicMock(),
        runtime=MagicMock(),
        authorization_policy=policy,
    )
    agent_input = AgentInputContext(
        workspace_id="ws-principal-121",
        workspace_type="pesquisa_precos",
        descricao_necessidade="Aquisição de notebooks",
        criterios={},
        maestro_instructions="",
        user_message="pesquise",
    )
    http_context = ExecutionContext.http("ws-principal-121")

    tools = service._create_isolated_domain_tools(
        session_factory,
        agent_input,
        http_context,
    )

    with pytest.raises(AuthorizationDenied, match="agent tool negada"):
        tools[0].fn(
            visao="contratacoes", busca=None, filtros=None,
            pagina={"limite": 5, "continuacao": None},
        )
    assert len(created_sessions) == 1  # only prototype; denied before invocation session
    tool_context, call = policy.calls[-1]
    assert tool_context.origin is ExecutionOrigin.AGENT_TOOL
    assert tool_context.principal is http_context.principal
    assert tool_context.principal.authenticated is False
    assert call["action"] == "agent_tool.invoke"


def test_scheduler_denial_uses_scheduler_origin_before_candidate_query():
    policy = _RecordingDenyPolicy()
    scheduler = MetadataScheduler(
        procurement_acquisition=MagicMock(),
        authorization_policy=policy,
    )

    with pytest.raises(AuthorizationDenied, match="negado"):
        scheduler._get_candidates_needing_enrichment(MagicMock(), "ws-scheduler-121")

    assert policy.calls[0][0].origin is ExecutionOrigin.SCHEDULER
    assert policy.calls[0][0].workspace_id == "ws-scheduler-121"


def test_scheduler_global_fallback_requires_separate_authorization(database):
    seed = database()
    seed.add_all(
        [
            Workspace(
                id="ws-active-121",
                descricao_necessidade="ativo sem candidatos",
                criterios_json="{}",
            ),
            Workspace(
                id="ws-other-121",
                descricao_necessidade="outro workspace",
                criterios_json="{}",
            ),
        ]
    )
    seed.flush()
    seed.add(
        WorkspaceCandidate(
            workspace_id="ws-other-121",
            numero_controle_pncp="ncp-other-121",
            tem_resultado=True,
        )
    )
    seed.commit()
    seed.close()

    policy = _ActiveWorkspaceOnlyPolicy("ws-active-121")
    procurement = MagicMock()
    scheduler = MetadataScheduler(
        procurement_acquisition=procurement,
        session_factory=database,
        authorization_policy=policy,
        sleep_fn=lambda _seconds: None,
    )
    scheduler.set_active_workspace_id("ws-active-121")
    session = database()
    try:
        with pytest.raises(AuthorizationDenied, match="fallback global negado"):
            scheduler._next_work_item(session)
    finally:
        session.close()

    assert [call[1]["workspace_id"] for call in policy.calls[:2]] == [
        "ws-active-121",
        None,
    ]
    assert policy.calls[0][0].origin is ExecutionOrigin.SCHEDULER
    assert policy.calls[1][0].origin is ExecutionOrigin.SCHEDULER
    procurement.hydrate.assert_not_called()


@pytest.mark.asyncio
async def test_maestro_releases_request_transaction_before_runtime_wait(database, monkeypatch):
    db = database()
    try:
        db.add(
            Workspace(
                id="ws-runtime-121",
                descricao_necessidade="Aquisição de notebooks",
                criterios_json="{}",
            )
        )
        db.commit()
        conversation_id = WorkspaceCoreService().list_conversations(db, "ws-runtime-121")[0].id
        db.query(Workspace).filter_by(id="ws-runtime-121").one()
        assert db.in_transaction()

        monkeypatch.setattr(
            "app.services.maestro_agent.create_scoped_domain_tools",
            lambda *_args, **_kwargs: [],
        )

        class Runtime:
            async def stream_run(self, _context, **_kwargs):
                assert db.in_transaction() is False
                yield AgentEvent(
                    AgentEventType.PIPELINE_STEP,
                    {"step": "agent_run", "status": "completed"},
                )

        service = MaestroAgentService(llm=MagicMock(), runtime=Runtime())
        context = AgentInputContext(
            workspace_id="ws-runtime-121",
            workspace_type="pesquisa_precos",
            descricao_necessidade="Aquisição de notebooks",
            criterios={},
            maestro_instructions="",
            user_message="pesquise",
            metadata={"conversation_id": conversation_id},
        )
        events = [
            event
            async for event in service.stream_run(
                context,
                db=db,
                execution_context=ExecutionContext.http("ws-runtime-121"),
            )
        ]
        assert events[-1].event_type is AgentEventType.PIPELINE_STEP
    finally:
        db.close()
