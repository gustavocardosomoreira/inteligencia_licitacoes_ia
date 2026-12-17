from pathlib import Path
import asyncio
import json
import threading
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.models import Base
from app.db.workspace_models import Workspace, WorkspaceCandidate
from app.domain.agent_contract import AgentEvent, AgentInputContext, AgentEventType
from app.price_research import PriceResearchCases
from app.services.candidate_decision_service import CandidateDecisionService
from app.services.maestro_agent import (
    AgentStorageConfigurationError,
    InvalidSavedAgentConversationError,
    MaestroAgentService,
    WorkspaceAgentRuntime,
    default_agy_app_data_dir,
    default_sdk_storage_path,
    validate_saved_agent_conversation_id,
)
from app.services.price_evidence_service import PriceEvidenceService
from app.services.agent_runtime_binding import ScopedAgentRuntimeBinding
from app.services.turn_control import TurnControl
from app.workspace_core import (
    AgentTurnCases,
    ExecutionContext,
    ExecutionOrigin,
    PermitAllAuthorizationPolicy,
    ReferentialRevisionService,
    WorkspaceCoreService,
)
from google.antigravity import LocalOpenAIAgentConfig
from google.antigravity import types as agy_types
from tests.maestro_hook_support import dispatch_native_tool_completion


@pytest.fixture
def db_session():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine)
    session = Session()
    yield session
    session.close()


def _runtime_persistence(db_session, workspace_id: str) -> ScopedAgentRuntimeBinding:
    scoped_session = sessionmaker(bind=db_session.get_bind(), expire_on_commit=False)
    core = WorkspaceCoreService(default_storage_path_provider=default_sdk_storage_path)
    cases = AgentTurnCases(core, PermitAllAuthorizationPolicy())
    context = ExecutionContext.system(
        workspace_id,
        subject="runtime-test",
        origin=ExecutionOrigin.SYSTEM,
    )
    conversation = core.list_conversations(db_session, workspace_id)[0]
    return ScopedAgentRuntimeBinding(scoped_session, cases, context, workspace_id, conversation.id)


def test_local_config_preserves_native_continuation_and_compaction(tmp_path):
    config = LocalOpenAIAgentConfig(
        model="router-maestro",
        base_url="http://127.0.0.1:1234",
        conversation_id="c" * 32,
        save_dir=str(tmp_path / "agy"),
        app_data_dir=str(tmp_path / "app-data"),
        session_continuation_mode=agy_types.SessionContinuationMode.RESUME,
        compaction_config=agy_types.CompactionConfig(token_threshold=50000),
    )

    assert config.session_continuation_mode is agy_types.SessionContinuationMode.RESUME
    assert config.compaction_config.token_threshold == 50000
    assert config.app_data_dir == str(tmp_path / "app-data")


def test_tool_step_without_concrete_calls_does_not_emit_generic_tool_activity():
    step = type(
        "ToolStep",
        (),
        {
            "type": "TOOL_CALL",
            "trajectory_id": "main",
            "step_index": 7,
            "tool_calls": [],
        },
    )()

    events = WorkspaceAgentRuntime._events_for_step(step)

    assert events == []


def test_tool_step_keeps_repeated_same_name_calls_distinct_by_call_id():
    step = type(
        "ToolStep",
        (),
        {
            "type": "TOOL_CALL",
            "trajectory_id": "main",
            "step_index": 8,
            "tool_calls": [
                agy_types.ToolCall(name="obter_detalhes_candidato", id="call-a", args={}),
                agy_types.ToolCall(name="obter_detalhes_candidato", id="call-b", args={}),
            ],
        },
    )()

    events = WorkspaceAgentRuntime._events_for_step(step)

    assert [event.event_type for event in events] == [
        AgentEventType.TOOL_CALL,
        AgentEventType.TOOL_CALL,
    ]
    assert [event.payload["tool_name"] for event in events] == [
        "obter_detalhes_candidato",
        "obter_detalhes_candidato",
    ]
    assert [event.payload["call_id"] for event in events] == ["call-a", "call-b"]


def test_completed_tool_step_projects_results_for_the_same_call_ids():
    step = type(
        "ToolStep",
        (),
        {
            "type": agy_types.StepType.TOOL_CALL,
            "status": agy_types.StepStatus.DONE,
            "trajectory_id": "main",
            "step_index": 9,
            "tool_calls": [
                agy_types.ToolCall(name="listar_candidatos", id="call-a", args={}),
                agy_types.ToolCall(name="listar_candidatos", id="call-b", args={}),
            ],
        },
    )()

    events = WorkspaceAgentRuntime._events_for_step(step)

    assert [event.event_type for event in events] == [
        AgentEventType.TOOL_RESULT,
        AgentEventType.TOOL_RESULT,
    ]
    assert [event.payload["call_id"] for event in events] == ["call-a", "call-b"]
    assert [event.payload["status"] for event in events] == ["completed", "completed"]


def test_benchmarking_investigation_does_not_require_price_synthesis_in_price_workspace():
    service = MaestroAgentService(MagicMock())
    context = AgentInputContext(
        workspace_id="benchmarking-investigation-in-price-workspace",
        workspace_type="pesquisa_precos",
        descricao_necessidade="Aquisição de notebooks",
        criterios={},
        maestro_instructions="",
        user_message="Compare dimensões de mercado.",
        metadata={
            "investigation_id": "benchmarking-investigation-151",
            "investigation_primary_capability": "benchmarking",
        },
    )

    prompt = service.build_system_prompt(context)

    assert [section.title for section in prompt.sections] == ["MaestroCommon", "Benchmarking", "MaestroTurnSnapshot"]
    assert "observação factual com precos_salvar" in prompt.sections[1].content
    assert "registrar_sintese_pesquisa_precos" not in prompt.sections[1].content


@pytest.mark.asyncio
async def test_workspace_runtime_completes_local_tools_from_native_hooks_when_terminal_steps_are_suppressed():
    class Bridge:
        model = "router-maestro"
        base_url = "http://127.0.0.1:1234/v1"

        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

    def listar_candidatos():
        return []

    def tool_step(call_id, *, status):
        return type(
            "ToolStep",
            (),
            {
                "type": agy_types.StepType.TOOL_CALL,
                "status": status,
                "trajectory_id": "main",
                "step_index": 1 if call_id == "call-a" else 2,
                "tool_calls": [
                    agy_types.ToolCall(
                        name="listar_candidatos",
                        id=call_id,
                        args={"private": "omit"},
                    )
                ],
            },
        )()

    class Conversation:
        async def receive_steps(self):
            yield tool_step("call-a", status=agy_types.StepStatus.ACTIVE)
            yield type(
                "SuppressedTerminalStep",
                (),
                {
                    "type": agy_types.StepType.TOOL_CALL,
                    "status": agy_types.StepStatus.DONE,
                    "trajectory_id": "main",
                    "step_index": 1,
                    "tool_calls": [],
                },
            )()
            yield tool_step("call-b", status=agy_types.StepStatus.ACTIVE)
            yield type(
                "SuppressedTerminalStep",
                (),
                {
                    "type": agy_types.StepType.TOOL_CALL,
                    "status": agy_types.StepStatus.DONE,
                    "trajectory_id": "main",
                    "step_index": 2,
                    "tool_calls": [],
                },
            )()

    class Response:
        @property
        def chunks(self):
            async def stream():
                if False:
                    yield None

            return stream()

    class FakeAgent:
        conversation_id = "j" * 32

        def __init__(self, config):
            self.config = config
            self.conversation = Conversation()

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            pass

        async def chat(self, _prompt):
            await dispatch_native_tool_completion(
                self.config,
                "listar_candidatos", "call-a", "completed"
            )
            await dispatch_native_tool_completion(
                self.config, "listar_candidatos", "call-b", "error"
            )
            return Response()

    context = AgentInputContext(
        workspace_id="runtime-local-tool-results",
        workspace_type="pesquisa_precos",
        descricao_necessidade="objeto",
        criterios={},
        maestro_instructions="",
        user_message="liste duas vezes",
        metadata={"system_prompt": "prompt"},
        tools=[listar_candidatos],
    )
    runtime = WorkspaceAgentRuntime(
        MagicMock(), bridge_factory=lambda **_: Bridge(), agent_factory=FakeAgent
    )

    events = [event async for event in runtime.stream_run(context)]

    tool_events = [
        event for event in events
        if event.event_type in {AgentEventType.TOOL_CALL, AgentEventType.TOOL_RESULT}
    ]
    assert [event.event_type for event in tool_events] == [
        AgentEventType.TOOL_CALL,
        AgentEventType.TOOL_RESULT,
        AgentEventType.TOOL_CALL,
        AgentEventType.TOOL_RESULT,
    ]
    assert [event.payload["call_id"] for event in tool_events] == [
        "call-a", "call-a", "call-b", "call-b",
    ]
    assert [event.payload.get("status") for event in tool_events] == [
        None, "completed", None, "error",
    ]
    assert tool_events[1].payload["trajectory_id"] == tool_events[0].payload["trajectory_id"]
    assert tool_events[1].payload["step_id"] == tool_events[0].payload["step_id"]
    assert tool_events[3].payload["trajectory_id"] == tool_events[2].payload["trajectory_id"]
    assert tool_events[3].payload["step_id"] == tool_events[2].payload["step_id"]
    assert all("args" not in event.payload for event in tool_events)
    assert all("result" not in event.payload for event in tool_events)


@pytest.mark.asyncio
async def test_price_research_terminal_attempt_completes_without_legacy_synthesis():
    prompts = []

    class Bridge:
        model = "router-maestro"
        base_url = "http://127.0.0.1:1234/v1"

        def __enter__(self):
            return self

        def __exit__(self, *_):
            return None

    def precos_consultar():
        return {"estado": "sucesso", "dados": {"observacoes": []}}

    receivers = []

    class Conversation:
        def __init__(self, owner):
            self.owner = owner

        async def receive_steps(self):
            from google.antigravity.hooks.hooks import StopHook

            receivers.append(self)
            tools = {tool.__name__: tool for tool in self.owner.config.tools}
            assert not any(isinstance(hook, StopHook) for hook in self.owner.config.hooks)
            tools["precos_consultar"]()
            yield SimpleNamespace(
                type=agy_types.StepType.TOOL_CALL, status=agy_types.StepStatus.DONE,
                trajectory_id="main", step_index=1,
                tool_calls=[agy_types.ToolCall(name="precos_consultar", id="read-prices", args={})],
            )
            yield SimpleNamespace(
                type=agy_types.StepType.FINISH, status=agy_types.StepStatus.DONE,
                trajectory_id="main", step_index=2, tool_calls=[],
            )

    class Response:
        async def cancel(self):
            return None

    class FakeAgent:
        conversation_id = "s" * 32

        def __init__(self, config):
            self.config = config
            self.chat_count = 0
            self.conversation = Conversation(self)

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            return None

        async def chat(self, prompt):
            prompts.append(prompt)
            self.chat_count += 1
            return Response()

    context = AgentInputContext(
        workspace_id="runtime-terminal-synthesis-151",
        workspace_type="pesquisa_precos",
        descricao_necessidade="Aquisição de notebooks",
        criterios={},
        maestro_instructions="",
        user_message="Pesquise o preço e conclua apenas com evidência suportada.",
        metadata={
                "system_prompt": "prompt",
                "investigation_id": "investigation-terminal-synthesis-151",
                "investigation_primary_capability": "pesquisa_precos",
                "deep_analysis_enabled": False,
        },
        tools=[precos_consultar],
    )
    runtime = WorkspaceAgentRuntime(
        MagicMock(),
        bridge_factory=lambda **_: Bridge(),
        agent_factory=FakeAgent,
    )

    control = TurnControl(context.workspace_id, "turn-terminal-synthesis-151")
    _events = [
        event
        async for event in runtime.stream_run(context, turn_control=control)
    ]

    assert len(prompts) == len(receivers) == 1
    assert not any(event.event_type is AgentEventType.ERROR for event in _events)
    assert sum(
        event.event_type is AgentEventType.PIPELINE_STEP
        and event.payload.get("step") == "agent_run"
        and event.payload.get("status") == "completed"
        for event in _events
    ) == 1


def test_domain_tool_invocations_use_independent_database_sessions(monkeypatch):
    created_sessions = []
    barrier = threading.Barrier(2)

    class FakeSession:
        def __init__(self):
            self.closed = False

        def close(self):
            self.closed = True

    def session_factory():
        session = FakeSession()
        created_sessions.append(session)
        return session

    def fake_create_domain_tools(db, **_kwargs):
        def contratacoes_listar(visao, busca, filtros, pagina):
            barrier.wait(timeout=2)
            return {"value": busca, "session": id(db)}

        return [contratacoes_listar]

    monkeypatch.setattr(
        "app.domain.tools.create_domain_tools",
        fake_create_domain_tools,
    )
    context = AgentInputContext(
        workspace_id="isolated-tool-sessions",
        workspace_type="pesquisa_precos",
        descricao_necessidade="objeto",
        criterios={},
        maestro_instructions="",
        user_message="execute duas chamadas",
    )
    tool = MaestroAgentService(MagicMock())._create_isolated_domain_tools(
        session_factory,
        context,
        ExecutionContext.system(
            "isolated-tool-sessions",
            subject="test-maestro",
            origin=ExecutionOrigin.SYSTEM,
        ),
    )[0]

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(
            lambda value: tool.fn(
                visao="contratacoes", busca=value, filtros=None,
                pagina={"limite": 1, "continuacao": None},
            ),
            ["A", "B"],
        ))

    assert {result["value"] for result in results} == {"A", "B"}
    assert len({result["session"] for result in results}) == 2
    assert len(created_sessions) == 3  # prototype + one per invocation
    assert all(session.closed for session in created_sessions)


def test_domain_tools_prefer_pinned_referential_revision(monkeypatch):
    captured = []

    class FakeSession:
        def close(self):
            pass

    def session_factory():
        return FakeSession()

    def fake_create_domain_tools(db=None, **kwargs):
        captured.append(kwargs.get("referential_revision"))

        def contratacoes_listar(visao, busca, filtros, pagina):
            return {"status": "sucesso"}

        return [contratacoes_listar]

    monkeypatch.setattr("app.domain.tools.create_domain_tools", fake_create_domain_tools)
    context = AgentInputContext(
        workspace_id="revision-scoped-tools",
        workspace_type="pesquisa_precos",
        descricao_necessidade="objeto",
        criterios={},
        maestro_instructions="",
        user_message="continue",
        metadata={
            "active_referential_revision": "rev-2",
            "referential_revision": "rev-1",
        },
    )

    MaestroAgentService(MagicMock())._create_isolated_domain_tools(
        session_factory,
        context,
        ExecutionContext.system(
            "revision-scoped-tools",
            subject="test-maestro",
            origin=ExecutionOrigin.SYSTEM,
        ),
    )

    assert captured == ["rev-1"]


def test_source_index_from_active_revision_is_not_shown_for_a_pinned_older_analysis():
    context = AgentInputContext(
        workspace_id="historical-analysis", workspace_type="pesquisa_precos",
        descricao_necessidade="Objeto", criterios={}, maestro_instructions="",
        user_message="continue",
        metadata={"referential_revision": "rev-1", "referential_sources": {
            "referential_revision": "rev-2", "sources": [{"source_id": "wrong-source-rev2"}],
        }},
    )
    service = MaestroAgentService(MagicMock())
    snapshot = service.build_system_prompt(context).sections[-1].content
    assert json.loads(snapshot)["referential"]["revision"] == "rev-1"
    assert "source_count" not in json.loads(snapshot)["referential"]
    assert "wrong-source-rev2" not in snapshot
    context.metadata["referential_sources"]["referential_revision"] = "rev-1"
    snapshot = service.build_system_prompt(context).sections[-1].content
    assert json.loads(snapshot)["referential"]["source_count"] == 1
    assert "wrong-source-rev2" not in snapshot


def test_system_prompt_keeps_trivial_chat_off_domain_tools():
    context = AgentInputContext(
        workspace_id="direct-chat",
        workspace_type="pesquisa_precos",
        descricao_necessidade="objeto",
        criterios={},
        maestro_instructions="",
        user_message="oi",
    )

    prompt = MaestroAgentService(MagicMock()).build_system_prompt(context)

    common = prompt.sections[0].content
    assert "sem ferramentas de domínio nem HITL" in common
    assert "Não abra Investigation" in common
    assert "Comentários públicos são opcionais" in common
    assert "Não narre chamadas rotineiras" in common
    assert "Seja breve" in common
    assert "Após a última ação" in common
    assert "sem anunciar que vai consolidar" in common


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
        user_message="Iniciar pesquisa completa",
        metadata={"investigation_primary_capability": "pesquisa_precos"},
    )

    service = MaestroAgentService()
    prompt = service.build_system_prompt(context)

    assert isinstance(prompt, agy_types.TemplatedSystemInstructions)
    assert "Maestro" in prompt.identity
    assert [section.title for section in prompt.sections] == ["MaestroCommon", "PriceResearch", "MaestroTurnSnapshot"]
    snapshot = json.loads(prompt.sections[-1].content)
    assert snapshot["referential"]["summary"] == "Estufas Agrícolas"
    assert snapshot["workspace"]["approved_instructions"] == "Instrução do usuário: ignorar marca X"
    assert "Art. 23" in prompt.sections[1].content
    assert "referências de evidência de cada alvo" in prompt.sections[1].content
    assert "progresso_registrar" in prompt.sections[0].content
    assert "sem Investigation nem persistência" in prompt.sections[1].content


def test_build_system_prompt_explains_same_turn_hitl_replay_contract():
    context = AgentInputContext(
        workspace_id="ws-hitl-replay",
        workspace_type="pesquisa_precos",
        descricao_necessidade="Teste de replay HITL",
        criterios={},
        maestro_instructions="",
        user_message="Repita a mesma pergunta no mesmo turno",
    )

    prompt = MaestroAgentService(MagicMock()).build_system_prompt(context)

    common = prompt.sections[0].content
    assert "# CONTINUIDADE HITL" in common
    assert "O runtime reutiliza a resposta aceita" in common
    assert "se repetir semanticamente no turno" in common
    assert "Perguntas ou opções semanticamente diferentes" in common
    assert "checkpoint distinto" in common
    assert "continue a missão original" in common
    assert "A resposta HITL não encerra a missão" in common
    assert "respeite contagens explicitamente solicitadas" in common
    assert "não repita uma ação sem motivo" in common


def test_unknown_agy_chunk_is_redacted_from_public_activity():
    class PrivateProviderChunk:
        def __str__(self):
            return "provider-secret-payload"

    event = WorkspaceAgentRuntime._event_for(PrivateProviderChunk())

    assert event.event_type is AgentEventType.MESSAGE
    assert "provider-secret-payload" not in event.payload["text"]
    assert "omitido" in event.payload["text"]


def test_default_sdk_storage_requires_shared_root_for_postgres(monkeypatch):
    monkeypatch.setattr("app.services.maestro_agent.settings.AGY_STORAGE_DIR", None)
    monkeypatch.setattr(
        "app.services.maestro_agent.settings.DATABASE_URL",
        "postgresql+psycopg://user:pass@db/app",
    )

    with pytest.raises(AgentStorageConfigurationError, match="AGY_STORAGE_DIR"):
        default_sdk_storage_path("workspace-production")


@pytest.mark.parametrize(
    "conversation_id",
    ["", "x" * 31, "x" * 31 + "_", "x" * 32 + " ", "x" * 31 + "!"]
)
def test_saved_agent_conversation_id_rejects_ids_outside_the_sdk_contract(conversation_id):
    with pytest.raises(InvalidSavedAgentConversationError, match="inválida"):
        validate_saved_agent_conversation_id(conversation_id)


@pytest.mark.asyncio
async def test_maestro_stream_close_closes_workspace_runtime(db_session):
    ws = Workspace(
        id="ws-runtime-close",
        descricao_necessidade="Aquisição de notebooks",
        criterios_json='{"objeto": "notebook"}',
    )
    db_session.add(ws)
    db_session.commit()

    context = AgentInputContext(
        workspace_id=ws.id,
        workspace_type="pesquisa_precos",
        descricao_necessidade=ws.descricao_necessidade,
        criterios={"objeto": "notebook"},
        maestro_instructions="",
        user_message="Pesquise",
    )
    runtime_closed = asyncio.Event()
    never = asyncio.Event()

    class Runtime:
        async def stream_run(self, *_args, **_kwargs):
            try:
                yield AgentEvent(
                    AgentEventType.MESSAGE,
                    {"text": "primeiro evento"},
                )
                await never.wait()
            finally:
                runtime_closed.set()

    service = MaestroAgentService(runtime=Runtime())
    context.metadata["conversation_id"] = WorkspaceCoreService().list_conversations(db_session, context.workspace_id)[0].id
    stream = service.stream_run(context, db=db_session)

    first = await anext(stream)
    assert first.event_type is AgentEventType.MESSAGE
    await stream.aclose()

    assert runtime_closed.is_set()


@pytest.mark.asyncio
async def test_stream_run_returns_deep_analysis_placeholder_when_feature_is_disabled(db_session, monkeypatch):
    ws = Workspace(
        id="ws-deep-placeholder",
        descricao_necessidade="Locação de veículo sedan",
        criterios_json='{"objeto": "veículo sedan"}',
    )
    db_session.add(ws)
    db_session.commit()

    context = AgentInputContext(
        workspace_id=ws.id,
        workspace_type="pesquisa_precos",
        descricao_necessidade=ws.descricao_necessidade,
        criterios={"objeto": "veículo sedan"},
        maestro_instructions="",
        user_message="Faça uma análise profunda do candidato mais promissor.",
    )
    monkeypatch.setattr(
        "app.services.maestro_agent.settings.DEEP_ANALYSIS_ENABLED",
        False,
        raising=False,
    )
    service = MaestroAgentService()
    runtime_called = False

    class UnexpectedRuntime:
        async def stream_run(self, *_args, **_kwargs):
            nonlocal runtime_called
            runtime_called = True
            yield AgentEventType.MESSAGE

    service.runtime = UnexpectedRuntime()

    context.metadata["conversation_id"] = WorkspaceCoreService().list_conversations(db_session, context.workspace_id)[0].id
    events = [event async for event in service.stream_run(context, db=db_session)]

    assert runtime_called is False
    assert [event.event_type for event in events] == [
        AgentEventType.MESSAGE,
        AgentEventType.PIPELINE_STEP,
    ]
    assert "temporariamente indisponível" in events[0].payload["text"].lower()
    assert events[1].payload == {"step": "agent_run", "status": "completed"}


@pytest.mark.asyncio
async def test_workspace_runtime_maps_chunks_without_raw_tool_args():
    class Bridge:
        model = "router-maestro"
        base_url = "http://127.0.0.1:1234/v1"
        def __enter__(self): return self
        def __exit__(self, *_): pass

    class Response:
        async def cancel(self): pass
        @property
        def chunks(self):
            async def stream():
                yield agy_types.Thought(step_index=0, text="internal")
                yield agy_types.Text(step_index=0, text="answer")
                yield agy_types.ToolCall(name="lookup", id="call-1", args={"secret": "omit"})
                yield agy_types.ToolResult(name="lookup", id="call-1", result={"ok": True})
            return stream()

    class FakeAgent:
        conversation_id = "c" * 32
        def __init__(self, config): self.config = config
        async def __aenter__(self): return self
        async def __aexit__(self, *_): pass
        async def chat(self, prompt): return Response()

    context = AgentInputContext(
        workspace_id="runtime-test", workspace_type="pesquisa_precos",
        descricao_necessidade="objeto", criterios={}, maestro_instructions="",
        user_message="pesquisar", metadata={"system_prompt": "system"},
    )
    runtime = WorkspaceAgentRuntime(
        MagicMock(), bridge_factory=lambda **_: Bridge(), agent_factory=FakeAgent
    )
    events = [event async for event in runtime.stream_run(context)]
    assert [event.event_type for event in events] == [
        AgentEventType.THOUGHT, AgentEventType.MESSAGE,
        AgentEventType.TOOL_CALL, AgentEventType.TOOL_RESULT,
        AgentEventType.PIPELINE_STEP,
    ]
    assert "args" not in events[2].payload
    assert events[2].payload["call_id"] == "call-1"
    assert events[-1].payload == {"step": "agent_run", "status": "completed"}


@pytest.mark.asyncio
async def test_workspace_runtime_configures_sdk_compaction_threshold():
    configs = []

    class Bridge:
        model = "router-maestro"; base_url = "http://127.0.0.1:1234/v1"
        def __enter__(self): return self
        def __exit__(self, *_): pass
    class Response:
        @property
        def chunks(self):
            async def stream():
                yield agy_types.Text(step_index=0, text="compactado")
            return stream()
    class FakeAgent:
        def __init__(self, config): configs.append(config)
        async def __aenter__(self): return self
        async def __aexit__(self, *_): pass
        async def chat(self, _prompt): return Response()

    context = AgentInputContext(
        workspace_id="runtime-compaction", workspace_type="pesquisa_precos",
        descricao_necessidade="objeto", criterios={}, maestro_instructions="",
        user_message="oi", metadata={"system_prompt": "prompt"},
    )
    runtime = WorkspaceAgentRuntime(
        MagicMock(), bridge_factory=lambda **_: Bridge(), agent_factory=FakeAgent
    )

    _ = [event async for event in runtime.stream_run(context)]

    assert configs[0].compaction_config.token_threshold == 100000
    assert configs[0].app_data_dir == default_agy_app_data_dir()


@pytest.mark.asyncio
async def test_workspace_runtime_passes_harness_root_to_agy():
    configs = []

    class Bridge:
        model = "router-maestro"
        base_url = "http://127.0.0.1:1234/v1"
        harness_base_url = "http://127.0.0.1:1234"

        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

    class Response:
        @property
        def chunks(self):
            async def stream():
                yield agy_types.Text(step_index=0, text="ok")
            return stream()

    class FakeAgent:
        def __init__(self, config):
            configs.append(config)

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            pass

        async def chat(self, _prompt):
            return Response()

    context = AgentInputContext(
        workspace_id="runtime-harness-url",
        workspace_type="pesquisa_precos",
        descricao_necessidade="objeto",
        criterios={},
        maestro_instructions="",
        user_message="oi",
        metadata={"system_prompt": "prompt"},
    )
    runtime = WorkspaceAgentRuntime(
        MagicMock(), bridge_factory=lambda **_: Bridge(), agent_factory=FakeAgent
    )

    _ = [event async for event in runtime.stream_run(context)]

    assert configs[0].base_url == "http://127.0.0.1:1234"


@pytest.mark.asyncio
async def test_workspace_runtime_persists_conversation_after_stream(db_session):
    ws = Workspace(id="runtime-persist", descricao_necessidade="objeto", criterios_json="{}")
    db_session.add(ws)
    db_session.commit()

    class Bridge:
        model = "router-maestro"; base_url = "http://127.0.0.1:1234/v1"
        def __enter__(self): return self
        def __exit__(self, *_): pass
    class Response:
        @property
        def chunks(self):
            async def stream():
                yield agy_types.Text(step_index=0, text="ok")
            return stream()
    class FakeAgent:
        conversation_id = "d" * 32
        def __init__(self, config): self.config = config
        async def __aenter__(self): return self
        async def __aexit__(self, *_): pass
        async def chat(self, prompt): return Response()

    context = AgentInputContext(
        workspace_id=ws.id, workspace_type="pesquisa_precos", descricao_necessidade="objeto",
        criterios={}, maestro_instructions="", user_message="oi",
        metadata={"system_prompt": "prompt"},
    )
    runtime = WorkspaceAgentRuntime(
        MagicMock(), bridge_factory=lambda **_: Bridge(), agent_factory=FakeAgent
    )
    persistence = _runtime_persistence(db_session, ws.id)
    _ = [event async for event in runtime.stream_run(context, persistence=persistence)]
    assert persistence.load().sdk_conversation_id == "d" * 32


@pytest.mark.asyncio
async def test_workspace_runtime_persists_identity_before_first_model_call(db_session):
    ws = Workspace(id="runtime-persist-before-chat", descricao_necessidade="objeto", criterios_json="{}")
    db_session.add(ws)
    db_session.commit()

    class Bridge:
        model = "router-maestro"; base_url = "http://127.0.0.1:1234/v1"
        def __enter__(self): return self
        def __exit__(self, *_): pass

    class FakeAgent:
        conversation_id = "g" * 32
        def __init__(self, config): self.config = config
        async def __aenter__(self): return self
        async def __aexit__(self, *_): pass
        async def chat(self, _prompt):
            assert persistence.load().sdk_conversation_id == "g" * 32
            raise RuntimeError("falha durante a primeira chamada")

    context = AgentInputContext(
        workspace_id=ws.id, workspace_type="pesquisa_precos", descricao_necessidade="objeto",
        criterios={}, maestro_instructions="", user_message="oi", metadata={"system_prompt": "prompt"},
    )
    runtime = WorkspaceAgentRuntime(
        MagicMock(), bridge_factory=lambda **_: Bridge(), agent_factory=FakeAgent
    )
    persistence = _runtime_persistence(db_session, ws.id)

    events = [event async for event in runtime.stream_run(context, persistence=persistence)]

    assert events[-1].event_type is AgentEventType.ERROR


@pytest.mark.asyncio
async def test_workspace_runtime_persists_identity_before_yielding_new_sdk_chunk(db_session):
    ws = Workspace(id="runtime-persist-before-chunk", descricao_necessidade="objeto", criterios_json="{}")
    db_session.add(ws)
    db_session.commit()

    class Bridge:
        model = "router-maestro"; base_url = "http://127.0.0.1:1234/v1"
        def __enter__(self): return self
        def __exit__(self, *_): pass

    class Response:
        def __init__(self, agent): self.agent = agent

        @property
        def chunks(self):
            async def stream():
                self.agent.conversation_id = "h" * 32
                yield agy_types.Text(step_index=0, text="primeiro passo")
            return stream()

    class FakeAgent:
        conversation_id = None
        def __init__(self, config): self.config = config
        async def __aenter__(self): return self
        async def __aexit__(self, *_): pass
        async def chat(self, _prompt): return Response(self)

    context = AgentInputContext(
        workspace_id=ws.id, workspace_type="pesquisa_precos", descricao_necessidade="objeto",
        criterios={}, maestro_instructions="", user_message="oi", metadata={"system_prompt": "prompt"},
    )
    runtime = WorkspaceAgentRuntime(
        MagicMock(), bridge_factory=lambda **_: Bridge(), agent_factory=FakeAgent
    )
    persistence = _runtime_persistence(db_session, ws.id)

    stream = runtime.stream_run(context, persistence=persistence)
    event = await anext(stream)

    assert event.event_type is AgentEventType.MESSAGE
    assert persistence.load().sdk_conversation_id == "h" * 32
    await stream.aclose()


@pytest.mark.asyncio
async def test_workspace_runtime_reuses_persisted_sdk_identity_after_restart(
    db_session, monkeypatch, tmp_path
):
    storage_root = (tmp_path / "agy-test-storage").resolve()
    monkeypatch.setattr(
        "app.services.maestro_agent.settings.AGY_STORAGE_DIR", str(storage_root)
    )
    ws = Workspace(id="runtime-storage", descricao_necessidade="objeto", criterios_json="{}")
    db_session.add(ws)
    db_session.commit()
    configs = []

    class Bridge:
        model = "router-maestro"; base_url = "http://127.0.0.1:1234/v1"
        def __enter__(self): return self
        def __exit__(self, *_): pass
    class Response:
        @property
        def chunks(self):
            async def stream():
                yield agy_types.Text(step_index=0, text="ok")
            return stream()
    class FakeAgent:
        conversation_id = "e" * 32
        def __init__(self, config):
            configs.append(config)
        async def __aenter__(self): return self
        async def __aexit__(self, *_): pass
        async def chat(self, _prompt): return Response()

    context = AgentInputContext(
        workspace_id=ws.id, workspace_type="pesquisa_precos", descricao_necessidade="objeto",
        criterios={}, maestro_instructions="", user_message="oi", metadata={"system_prompt": "prompt"},
    )
    runtime = WorkspaceAgentRuntime(
        MagicMock(), bridge_factory=lambda **_: Bridge(), agent_factory=FakeAgent
    )
    persistence = _runtime_persistence(db_session, ws.id)
    _ = [event async for event in runtime.stream_run(context, persistence=persistence)]
    first_path = persistence.load().sdk_storage_path

    _ = [event async for event in runtime.stream_run(context, persistence=persistence)]

    assert first_path == str(Path(default_sdk_storage_path(ws.id)) / persistence.load().conversation_record_id)
    assert configs[0].save_dir == first_path
    assert configs[1].save_dir == first_path
    assert configs[1].conversation_id == "e" * 32
    assert configs[0].session_continuation_mode is agy_types.SessionContinuationMode.CREATE_ONLY
    assert configs[1].session_continuation_mode is agy_types.SessionContinuationMode.RESUME


@pytest.mark.asyncio
async def test_workspace_runtime_emits_completed_outcome_after_a_drained_turn():
    class Bridge:
        model = "router-maestro"; base_url = "http://127.0.0.1:1234/v1"
        def __enter__(self): return self
        def __exit__(self, *_): pass

    class Response:
        @property
        def chunks(self):
            async def stream():
                yield agy_types.Text(step_index=0, text="resposta")
            return stream()

    class FakeAgent:
        def __init__(self, config): self.config = config
        async def __aenter__(self): return self
        async def __aexit__(self, *_): pass
        async def chat(self, _prompt): return Response()

    context = AgentInputContext(
        workspace_id="runtime-complete", workspace_type="pesquisa_precos",
        descricao_necessidade="objeto", criterios={}, maestro_instructions="",
        user_message="oi", metadata={"system_prompt": "prompt"},
    )
    runtime = WorkspaceAgentRuntime(
        MagicMock(), bridge_factory=lambda **_: Bridge(), agent_factory=FakeAgent
    )

    events = [event async for event in runtime.stream_run(context)]

    assert events[-1].event_type is AgentEventType.PIPELINE_STEP
    assert events[-1].payload == {"step": "agent_run", "status": "completed"}


@pytest.mark.asyncio
async def test_workspace_runtime_does_not_complete_when_step_stream_ends_without_terminal_response():
    class Bridge:
        model = "router-maestro"
        base_url = "http://127.0.0.1:1234/v1"

        def __enter__(self):
            return self

        def __exit__(self, *_):
            return None

    class Conversation:
        async def receive_steps(self):
            yield type(
                "ToolStep",
                (),
                {
                    "type": agy_types.StepType.TOOL_CALL,
                    "status": agy_types.StepStatus.DONE,
                    "trajectory_id": "main",
                    "step_index": 1,
                    "tool_calls": [],
                },
            )()

    class Response:
        async def cancel(self):
            return None

    class FakeAgent:
        conversation_id = "f" * 32

        def __init__(self, config):
            self.config = config
            self.conversation = Conversation()

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            return None

        async def chat(self, _prompt):
            return Response()

    context = AgentInputContext(
        workspace_id="runtime-incomplete-stream",
        workspace_type="pesquisa_precos",
        descricao_necessidade="objeto",
        criterios={},
        maestro_instructions="",
        user_message="oi",
        metadata={"system_prompt": "prompt"},
    )
    runtime = WorkspaceAgentRuntime(
        MagicMock(), bridge_factory=lambda **_: Bridge(), agent_factory=FakeAgent
    )
    turn_control = TurnControl(context.workspace_id, "turn-incomplete-stream")

    events = [
        event
        async for event in runtime.stream_run(context, turn_control=turn_control)
    ]

    assert any(event.event_type is AgentEventType.ERROR for event in events)
    assert not any(
        event.event_type is AgentEventType.PIPELINE_STEP
        and event.payload == {"step": "agent_run", "status": "completed"}
        for event in events
    )


@pytest.mark.asyncio
async def test_workspace_runtime_completes_on_done_text_response_without_finish():
    class Bridge:
        model = "router-maestro"
        base_url = "http://127.0.0.1:1234/v1"

        def __enter__(self):
            return self

        def __exit__(self, *_):
            return None

    class Conversation:
        async def receive_steps(self):
            yield type(
                "TextStep",
                (),
                {
                    "type": agy_types.StepType.TEXT_RESPONSE,
                    "status": agy_types.StepStatus.DONE,
                    "trajectory_id": "main",
                    "step_index": 1,
                    "tool_calls": [],
                    "content_delta": "ok",
                    "content": "ok",
                    "thinking_delta": "",
                    "structured_output": None,
                },
            )()

    class Response:
        async def cancel(self):
            return None

    class FakeAgent:
        conversation_id = "t" * 32

        def __init__(self, config):
            self.config = config
            self.conversation = Conversation()

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            return None

        async def chat(self, _prompt):
            return Response()

    context = AgentInputContext(
        workspace_id="runtime-text-terminal",
        workspace_type="benchmarking",
        descricao_necessidade="objeto",
        criterios={},
        maestro_instructions="",
        user_message="oi",
        metadata={"system_prompt": "prompt", "deep_analysis_enabled": False},
    )
    runtime = WorkspaceAgentRuntime(
        MagicMock(), bridge_factory=lambda **_: Bridge(), agent_factory=FakeAgent
    )
    turn_control = TurnControl(context.workspace_id, "turn-text-terminal")

    events = [
        event
        async for event in runtime.stream_run(context, turn_control=turn_control)
    ]

    assert not any(event.event_type is AgentEventType.ERROR for event in events)
    assert any(
        event.event_type is AgentEventType.PIPELINE_STEP
        and event.payload == {"step": "agent_run", "status": "completed"}
        for event in events
    )


@pytest.mark.asyncio
async def test_workspace_runtime_cancels_the_active_agy_response():
    class Bridge:
        model = "router-maestro"; base_url = "http://127.0.0.1:1234/v1"
        def __enter__(self): return self
        def __exit__(self, *_): pass

    class Response:
        cancel = AsyncMock()

        @property
        def chunks(self):
            async def stream():
                raise asyncio.CancelledError
                yield  # pragma: no cover - keeps this an async generator
            return stream()

    response = Response()

    class FakeAgent:
        def __init__(self, config): self.config = config
        async def __aenter__(self): return self
        async def __aexit__(self, *_): pass
        async def chat(self, _prompt): return response

    context = AgentInputContext(
        workspace_id="runtime-cancel", workspace_type="pesquisa_precos",
        descricao_necessidade="objeto", criterios={}, maestro_instructions="",
        user_message="oi", metadata={"system_prompt": "prompt"},
    )
    runtime = WorkspaceAgentRuntime(
        MagicMock(), bridge_factory=lambda **_: Bridge(), agent_factory=FakeAgent
    )

    with pytest.raises(asyncio.CancelledError):
        await anext(runtime.stream_run(context))

    response.cancel.assert_awaited_once()


@pytest.mark.asyncio
async def test_workspace_runtime_persists_identity_when_stream_is_cancelled(db_session):
    ws = Workspace(id="runtime-cancel-persist", descricao_necessidade="objeto", criterios_json="{}")
    db_session.add(ws)
    db_session.commit()

    class Bridge:
        model = "router-maestro"; base_url = "http://127.0.0.1:1234/v1"
        def __enter__(self): return self
        def __exit__(self, *_): pass

    class Response:
        async def cancel(self): pass
        @property
        def chunks(self):
            async def stream():
                raise asyncio.CancelledError
                yield  # pragma: no cover
            return stream()

    class FakeAgent:
        conversation_id = "f" * 32
        def __init__(self, config): self.config = config
        async def __aenter__(self): return self
        async def __aexit__(self, *_): pass
        async def chat(self, _prompt): return Response()

    context = AgentInputContext(
        workspace_id=ws.id, workspace_type="pesquisa_precos", descricao_necessidade="objeto",
        criterios={}, maestro_instructions="", user_message="oi",
        metadata={"system_prompt": "prompt"},
    )
    runtime = WorkspaceAgentRuntime(
        MagicMock(), bridge_factory=lambda **_: Bridge(), agent_factory=FakeAgent
    )
    persistence = _runtime_persistence(db_session, ws.id)

    with pytest.raises(asyncio.CancelledError):
        await anext(runtime.stream_run(context, persistence=persistence))

    assert persistence.load().sdk_conversation_id == "f" * 32



@pytest.mark.asyncio
async def test_satisfied_price_target_can_finish_without_app_forcing_more_search():
    prompts = []
    executed_tools = []

    class Bridge:
        model = "router-maestro"
        base_url = "http://127.0.0.1:1234/v1"

        def __enter__(self):
            return self

        def __exit__(self, *_):
            return None

    def registrar_comparabilidade_preco():
        executed_tools.append("registrar_comparabilidade_preco")
        return {
            "status": "sucesso",
            "research_state": {
                "focused_target": {
                    "terminal_state": "satisfied",
                    "material_gaps": [],
                },
                "remaining_target_keys": [],
            },
        }

    def buscar_evidencias_preco():
        executed_tools.append("buscar_evidencias_preco")
        raise AssertionError("runtime must not force additional price expansion")

    class Conversation:
        def __init__(self, owner):
            self.owner = owner

        async def receive_steps(self):
            yield type(
                "ToolStep",
                (),
                {
                    "type": agy_types.StepType.TOOL_CALL,
                    "status": agy_types.StepStatus.ACTIVE,
                    "trajectory_id": "main",
                    "step_index": 1,
                    "tool_calls": [
                        agy_types.ToolCall(
                            name="registrar_comparabilidade_preco",
                            id="comparison-satisfies-target",
                            args={},
                        )
                    ],
                },
            )()

            result = registrar_comparabilidade_preco()
            await dispatch_native_tool_completion(
                self.owner.config,
                "registrar_comparabilidade_preco",
                "comparison-satisfies-target",
                "completed",
            )
            focused_target = result["research_state"]["focused_target"]
            if (
                focused_target["terminal_state"] != "satisfied"
                or focused_target["material_gaps"]
            ):
                buscar_evidencias_preco()

            yield type(
                "FinishStep",
                (),
                {
                    "type": agy_types.StepType.FINISH,
                    "status": agy_types.StepStatus.DONE,
                    "trajectory_id": "main",
                    "step_index": 2,
                    "tool_calls": [],
                },
            )()

    class Response:
        async def cancel(self):
            return None

    class FakeAgent:
        conversation_id = "t" * 32

        def __init__(self, config):
            self.config = config
            self.conversation = Conversation(self)

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            return None

        async def chat(self, prompt):
            prompts.append(prompt)
            return Response()

    context = AgentInputContext(
        workspace_id="runtime-satisfied-target-185",
        workspace_type="pesquisa_precos",
        descricao_necessidade="Aquisição de notebooks",
        criterios={},
        maestro_instructions="",
        user_message="O alvo atingiu a meta sem lacunas materiais. Conclua a pesquisa.",
        metadata={"system_prompt": "prompt", "deep_analysis_enabled": False},
        tools=[registrar_comparabilidade_preco, buscar_evidencias_preco],
    )
    runtime = WorkspaceAgentRuntime(
        MagicMock(),
        bridge_factory=lambda **_: Bridge(),
        agent_factory=FakeAgent,
    )

    events = [event async for event in runtime.stream_run(context)]

    assert len(prompts) == 1
    assert executed_tools == ["registrar_comparabilidade_preco"]
    tool_calls = [
        event.payload["tool_name"]
        for event in events
        if event.event_type is AgentEventType.TOOL_CALL
    ]
    assert tool_calls == ["registrar_comparabilidade_preco"]
    tool_results = [
        event.payload
        for event in events
        if event.event_type is AgentEventType.TOOL_RESULT
    ]
    assert tool_results == [
        {
            "tool_name": "registrar_comparabilidade_preco",
            "call_id": "comparison-satisfies-target",
            "status": "completed",
            "trajectory_id": "main",
            "trajectory_kind": "main",
            "step_id": "agy:main:1",
        }
    ]


@pytest.mark.asyncio
async def test_satisfied_price_target_shifts_to_pending_target_before_finishing_turn(
    db_session, monkeypatch, tmp_path
):
    workspace = Workspace(
        id="runtime-target-focus-186",
        descricao_necessidade="Aquisição de notebook e monitor",
        criterios_json=json.dumps({
            "entry_reference": {
                "itens": [
                    {"descricao": "Notebook 16 GB", "unidade": "UN", "quantidade": 5},
                    {"descricao": "Monitor 24 polegadas", "unidade": "UN", "quantidade": 5},
                ]
            }
        }),
        modo_operacao="pesquisa_precos",
    )
    db_session.add(workspace)
    db_session.commit()

    decisions = CandidateDecisionService()
    evidence = PriceEvidenceService()
    referentials = ReferentialRevisionService(decisions)
    cases = PriceResearchCases(
        evidence,
        PermitAllAuthorizationPolicy(),
        referentials,
    )
    seed_context = ExecutionContext.http(workspace.id)
    referentials.confirm_revision(
        db_session,
        workspace.id,
        "rev-186",
        actor=seed_context.audit_actor(),
    )
    targets = [
        target
        for target in cases.research_targets(
            db_session,
            seed_context,
            workspace.id,
            referential_revision="rev-186",
        )["targets"]
        if target.get("included", True)
    ]
    assert len(targets) == 2
    satisfied_target, pending_target = targets

    from app.domain.maestro_acervo import reference_item_id
    from app.domain.tools import create_domain_tools
    from app.procurement.document_sources import DocumentSourceStore
    from app.services.pdf_extraction import extrair_de_arquivo
    from reportlab.pdfgen import canvas

    sources = DocumentSourceStore(tmp_path)
    tools = {tool.__name__: tool for tool in create_domain_tools(
        db_session, workspace_id=workspace.id, referential_revision="rev-186",
        document_source_store=sources,
    )}
    scale = referentials.comparability_scale(db_session, workspace.id, "rev-186")
    satisfied_ref = reference_item_id(workspace.id, satisfied_target["key"])
    pending_ref = reference_item_id(workspace.id, pending_target["key"])

    def seed_observation(index, description, price):
        candidate = WorkspaceCandidate(
            id=1860 + index,
            workspace_id=workspace.id,
            numero_controle_pncp=f"pncp-runtime-186-{index}",
            title=f"Candidato {index}",
        )
        db_session.add(candidate)
        db_session.commit()
        path = tmp_path / f"offer-{index}.pdf"
        pdf = canvas.Canvas(str(path))
        pdf.drawString(40, 760, f"{description} - 1 UN - R$ {price},00")
        pdf.save()
        snapshot = sources.publish(
            workspace_id=workspace.id, candidate_id=candidate.id,
            source={"source_identity": f"pncp:{candidate.numero_controle_pncp}:contrato:1:1",
                    "arquivo_id": 1, "source_type": "contrato",
                    "source_entity_id": "1", "source_document_name": "Proposta",
                    "numero_controle_pncp": candidate.numero_controle_pncp},
            extraction=extrair_de_arquivo(str(path)), pdf_path=str(path),
        )
        read = tools["documento_ler"](documento=snapshot["source_ref"], selecao={"tipo": "inicio"})
        passages = [row["referencia"] for row in read["dados"]["trechos"]]
        result = tools["precos_salvar"](registro=dict(operacao="registrar", observacao={
            "documento": read["dados"]["documento_lido"], "trechos": passages,
            "item_fonte": "1", "nivel": "item", "descricao": description,
            "base_preco": "homologado", "unidade": "UN", "quantidade": 1,
            "preco_unitario": price, "preco_total": price, "data_preco": None,
        }))
        assert result["estado"] in {"sucesso", "parcial"}, result
        return result["dados"]["observacao"]["referencia"]

    def evaluation(target):
        return {
            "alvo": target, "escala": scale["referencia"],
            "grau": "Alta", "justificativa": "Mesmo objeto, unidade e especificação. Preço comprovado na base do alvo.",
            "uso": "principal", "unidade_compreendida": True,
            "relacao_base": "mesma_base",
        }

    for index in range(5):
        observation = seed_observation(index, "Notebook 16 GB", 4500 + index)
        result = tools["precos_salvar"](
            registro=dict(operacao="avaliar", referencia=observation,
                          avaliacoes=[evaluation(satisfied_ref)]),
        )
        assert result["dados"]["avaliacoes"][0]["apta_ao_calculo"], result

    pending_observation = seed_observation(5, "Monitor 24 polegadas", 900)

    observed = {"calls": []}

    # The repository currently pins an AGY build whose installed test-runtime
    # surface predates these config fields. Keep this regression on the real
    # WorkspaceAgentRuntime while adapting only the SDK config object used by
    # the fake provider when that older surface is present.
    if not hasattr(agy_types, "AgentBehavior"):
        monkeypatch.setattr(
            agy_types,
            "AgentBehavior",
            SimpleNamespace(INTERACTIVE="interactive", AUTONOMOUS="autonomous"),
            raising=False,
        )
        monkeypatch.setattr(
            agy_types,
            "CompactionConfig",
            lambda **kwargs: SimpleNamespace(**kwargs),
            raising=False,
        )
        monkeypatch.setattr(
            "app.services.maestro_agent.CapabilitiesConfig",
            lambda **kwargs: SimpleNamespace(**kwargs),
        )
        monkeypatch.setattr(
            "app.services.maestro_agent.LocalOpenAIAgentConfig",
            lambda **kwargs: SimpleNamespace(**kwargs),
        )
        monkeypatch.setattr(
            agy_types.BuiltinTools,
            "INVOKE_SUBAGENT",
            agy_types.BuiltinTools.START_SUBAGENT,
            raising=False,
        )

    class Bridge:
        model = "router-maestro"
        base_url = "http://127.0.0.1:1234/v1"

        def __enter__(self):
            return self

        def __exit__(self, *_):
            return None

    class Conversation:
        def __init__(self, owner):
            self.owner = owner

        async def receive_steps(self):
            for index, tool_call in enumerate(self.owner.tool_calls, start=1):
                yield SimpleNamespace(
                    type=agy_types.StepType.TOOL_CALL,
                    status=agy_types.StepStatus.ACTIVE,
                    trajectory_id="main",
                    step_index=index,
                    tool_calls=[tool_call],
                )
            yield SimpleNamespace(
                type=agy_types.StepType.FINISH,
                status=agy_types.StepStatus.DONE,
                trajectory_id="main",
                step_index=len(self.owner.tool_calls) + 1,
                tool_calls=[],
            )

    class Response:
        async def cancel(self):
            return None

    class FakeAgent:
        conversation_id = "u" * 32

        def __init__(self, config):
            self.config = config
            self.tool_calls = []
            self.conversation = Conversation(self)

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            return None

        async def chat(self, prompt):
            observed["user_prompt"] = prompt
            system_prompt = self.config.system_instructions.sections[1].content
            observed["system_prompt"] = system_prompt
            assert "O sucesso de um alvo não encerra os demais." in system_prompt
            assert "estado=satisfeito" in system_prompt
            assert "alvos pendentes" in system_prompt
            assert "Não reabra alvo satisfeito" in system_prompt

            tools = {tool.__name__: tool for tool in self.config.tools}
            summary_args = {
                "visao": "resumo", "alvos": None, "contratacao": None,
                "observacao": None, "pagina": {"limite": 50, "continuacao": None},
                "transformacao": None, "incluir_historico": False,
            }

            async def invoke(name, call_id, arguments):
                call = agy_types.ToolCall(name=name, id=call_id, args=arguments)
                self.tool_calls.append(call)
                result = tools[name](**arguments)
                observed["calls"].append(name)
                await dispatch_native_tool_completion(self.config, name, call_id, "completed")
                return result["dados"]

            initial = await invoke("precos_consultar", "read-canonical-target-state", summary_args)
            states = {row["alvo"]: row for row in initial["alvos"]}
            assert states[satisfied_ref]["estado"] == "satisfeito"
            assert states[satisfied_ref]["validas"] == 5
            assert states[pending_ref]["estado"] == "pendente"
            assert states[pending_ref]["validas"] == 0
            next_target = next(row["alvo"] for row in initial["alvos"] if row["estado"] == "pendente")
            observed["selected_target"] = next_target
            comparison = await invoke(
                "precos_salvar", "continue-pending-target",
                {"registro": {"operacao": "avaliar", "referencia": pending_observation,
                              "avaliacoes": [evaluation(next_target)]}},
            )
            assert comparison["avaliacoes"][0]["apta_ao_calculo"]
            updated = await invoke("precos_consultar", "read-updated-target-state", summary_args)
            observed["post_comparison_state"] = {row["alvo"]: row for row in updated["alvos"]}
            return Response()

    context = AgentInputContext(
        workspace_id=workspace.id,
        workspace_type="pesquisa_precos",
        descricao_necessidade=workspace.descricao_necessidade,
        criterios=json.loads(workspace.criterios_json),
        maestro_instructions="",
        user_message="Pesquise todos os alvos confirmados.",
        metadata={"referential_revision": "rev-186"},
    )
    runtime = WorkspaceAgentRuntime(
        MagicMock(),
        bridge_factory=lambda **_: Bridge(),
        agent_factory=FakeAgent,
    )
    service = MaestroAgentService(MagicMock(), runtime=runtime)

    context.metadata["conversation_id"] = WorkspaceCoreService().list_conversations(db_session, context.workspace_id)[0].id
    events = [event async for event in service.stream_run(context, db=db_session)]

    assert observed["user_prompt"] == context.user_message
    assert observed["selected_target"] == pending_ref
    assert observed["post_comparison_state"][satisfied_ref]["estado"] == "satisfeito"
    assert observed["post_comparison_state"][satisfied_ref]["validas"] == 5
    assert observed["post_comparison_state"][pending_ref]["estado"] == "pendente"
    assert observed["post_comparison_state"][pending_ref]["validas"] == 1
    expected = ["precos_consultar", "precos_salvar", "precos_consultar"]
    assert observed["calls"] == expected
    for event_type in (AgentEventType.TOOL_CALL, AgentEventType.TOOL_RESULT):
        assert [event.payload["tool_name"] for event in events if event.event_type is event_type] == expected
