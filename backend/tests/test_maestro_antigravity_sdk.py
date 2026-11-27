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
from app.domain.hitl import HitlCheckpointInterrupt, HitlState
from app.price_research import PriceResearchCases
from app.services.candidate_decision_service import CandidateDecisionService
from app.services.maestro_agent import (
    AgentStorageConfigurationError,
    InvalidSavedAgentConversationError,
    MaestroAgentService,
    WorkspaceAgentRuntime,
    PersistentLocalOpenAIAgentConfig,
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
from google.antigravity import types as agy_types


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
    return ScopedAgentRuntimeBinding(scoped_session, cases, context, workspace_id)


def test_persistent_config_preserves_native_continuation_and_compaction(tmp_path):
    config = PersistentLocalOpenAIAgentConfig(
        model="router-maestro",
        base_url="http://127.0.0.1:1234",
        conversation_id="c" * 32,
        save_dir=str(tmp_path / "agy"),
        app_data_dir=str(tmp_path / "app-data"),
        session_continuation_mode=agy_types.SessionContinuationMode.RESUME,
        compaction_config=agy_types.CompactionConfig(token_threshold=50000),
    )

    strategy = config.create_strategy(tool_runner=None, hook_runner=None)
    assert strategy._session_continuation_mode is agy_types.SessionContinuationMode.RESUME
    assert strategy._compaction_config.token_threshold == 50000
    assert strategy._app_data_dir == str(tmp_path / "app-data")


@pytest.mark.asyncio
async def test_persistent_config_captures_real_local_tool_completion_by_exact_call_id(
    monkeypatch, tmp_path
):
    from google.antigravity.connections.local import event_processor
    try:
        from google.antigravity.connections.local import local_openai_connection
    except ImportError:
        from google.antigravity.connections.local import litert_connection as local_openai_connection
    from google.antigravity.tools.tool_runner import ToolRunner

    sent_input_events = []
    captured_completions = []

    async def send_input_event(event):
        sent_input_events.append(event)

    class FakeConnection:
        def __init__(self, *, tool_runner, hook_runner):
            self._processor = event_processor.LocalHarnessEventProcessor(
                send_input_event_fn=send_input_event,
                hook_runner=hook_runner,
                tool_runner=tool_runner,
            )

    class FakeStrategy:
        def __init__(self, *, tool_runner, hook_runner, **kwargs):
            self.kwargs = kwargs
            self._connection = FakeConnection(
                tool_runner=tool_runner,
                hook_runner=hook_runner,
            )

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            return None

        def connect(self):
            return self._connection

    monkeypatch.setattr(
        local_openai_connection,
        "LocalOpenAIConnectionStrategy",
        FakeStrategy,
    )

    executions = []

    def listar_candidatos(private=None):
        executions.append(private)
        return {"private": f"result-{private}"}

    async def capture_completion(tool_name, call_id, status):
        captured_completions.append((tool_name, call_id, status))

    config = PersistentLocalOpenAIAgentConfig(
        model="router-maestro",
        base_url="http://127.0.0.1:1234",
        save_dir=str(tmp_path / "agy"),
        local_tool_completion_callback=capture_completion,
    )
    strategy = config.create_strategy(
        tool_runner=ToolRunner(tools=[listar_candidatos]),
        hook_runner=None,
    )

    async with strategy:
        processor = strategy.connect()._processor
        await processor.handle_tool_call(
            event_processor.localharness_pb2.ToolCall(
                id="call-a",
                name="listar_candidatos",
                arguments_json='{"private":"secret-a"}',
            )
        )
        await processor.handle_tool_call(
            event_processor.localharness_pb2.ToolCall(
                id="call-b",
                name="listar_candidatos",
                arguments_json='{"private":"secret-b"}',
            )
        )

    assert executions == ["secret-a", "secret-b"]
    assert len(sent_input_events) == 2
    assert captured_completions == [
        ("listar_candidatos", "call-a", "completed"),
        ("listar_candidatos", "call-b", "completed"),
    ]
    assert all("secret" not in repr(completion) for completion in captured_completions)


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

    assert "registrar_sintese_pesquisa_precos" not in prompt


@pytest.mark.asyncio
async def test_workspace_runtime_completes_repeated_local_tools_from_completion_callback_when_terminal_steps_are_suppressed():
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
            await self.config.local_tool_completion_callback(
                "listar_candidatos", "call-a", "completed"
            )
            await self.config.local_tool_completion_callback(
                "listar_candidatos", "call-b", "completed"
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
        None, "completed", None, "completed",
    ]
    assert all("args" not in event.payload for event in tool_events)
    assert all("result" not in event.payload for event in tool_events)


@pytest.mark.asyncio
async def test_price_research_terminal_attempt_requires_canonical_synthesis_after_evidence_work():
    prompts = []

    class Bridge:
        model = "router-maestro"
        base_url = "http://127.0.0.1:1234/v1"

        def __enter__(self):
            return self

        def __exit__(self, *_):
            return None

    def buscar_evidencias_preco():
        return {"observations": []}

    def registrar_sintese_pesquisa_precos():
        context.metadata["investigation_synthesis_record"] = {
            "checkpoint_id": "saved-checkpoint", "finding_ids": [],
        }
        return {"canonical_finding_ids": []}

    class Conversation:
        def __init__(self, owner):
            self.owner = owner

        async def receive_steps(self):
            tool_name = (
                "buscar_evidencias_preco"
                if self.owner.chat_count == 1
                else "registrar_sintese_pesquisa_precos"
            )
            tools = {tool.__name__: tool for tool in self.owner.config.tools}
            tools[tool_name]()
            yield type(
                "ToolStep",
                (),
                {
                    "type": agy_types.StepType.TOOL_CALL,
                    "status": agy_types.StepStatus.DONE,
                    "trajectory_id": "main",
                    "step_index": 1,
                    "tool_calls": [
                        agy_types.ToolCall(
                            name=tool_name,
                            id=f"{tool_name}-{self.owner.chat_count}",
                            args={},
                        )
                    ],
                },
            )()
            yield type(
                "FinishStep",
                (),
                {
                    "type": agy_types.StepType.FINISH,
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
        tools=[buscar_evidencias_preco, registrar_sintese_pesquisa_precos],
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

    assert len(prompts) == 2
    assert "registrar_sintese_pesquisa_precos" in prompts[1]
    assert "Continue the original request now" in prompts[1]
    assert "Do not call any other tool before it" not in prompts[1]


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
        def ferramenta_simples(value):
            barrier.wait(timeout=2)
            return {"value": value, "session": id(db)}

        return [ferramenta_simples]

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
        results = list(executor.map(tool, ["A", "B"]))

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

        def noop():
            return {"status": "sucesso"}

        return [noop]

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
    assert "wrong-source-rev2" not in service.build_system_prompt(context)
    context.metadata["referential_sources"]["referential_revision"] = "rev-1"
    assert "wrong-source-rev2" in service.build_system_prompt(context)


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

    assert "# CHAT DIRETO" in prompt
    assert "Não chame ferramentas de domínio nem peça HITL nesses casos" in prompt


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

    assert "Estufas Agrícolas" in prompt
    assert "Instrução do usuário: ignorar marca X" in prompt
    assert "Art. 23" in prompt or "Maestro" in prompt
    assert "apresente-os livremente ao usuário" in prompt
    assert "um achado separado" in prompt
    assert "assessments do respectivo alvo" in prompt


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

    assert "# REPLAY HITL NO MESMO TURNO" in prompt
    assert "repetir semanticamente a mesma chamada `ask_question`" in prompt
    assert "reutiliza automaticamente a resposta já aceita" in prompt
    assert "Execute a chamada repetida sem pedir confirmação" in prompt
    assert "pergunta ou opções semanticamente diferentes" in prompt
    assert "checkpoint distinto" in prompt
    assert "# CONTINUIDADE E CONTAGEM NO MESMO TURNO" in prompt
    assert "continue executando a sequência solicitada" in prompt
    assert "não a trate como resposta final" in prompt
    assert "exatamente uma vez" in prompt
    assert "execute duas chamadas distintas" in prompt
    assert "Não repita ferramentas por iniciativa própria" in prompt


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

    class InterruptingRuntime:
        async def stream_run(self, *_args, **_kwargs):
            raise HitlCheckpointInterrupt(
                pergunta="Aprovar contratação parcial?",
                opcoes=["sim", "não"],
                checkpoint_id="cp_test_99",
                conversation_history=[{"role": "user", "content": "Executar pesquisa"}],
                pending_tool_call_id="call_tool_1"
            )
            yield  # make it an async generator

    service.runtime = InterruptingRuntime()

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

    events = [event async for event in service.stream_run(context, db=db_session)]

    assert runtime_called is False
    assert [event.event_type for event in events] == [
        AgentEventType.MESSAGE,
        AgentEventType.PIPELINE_STEP,
    ]
    assert "temporariamente indisponível" in events[0].payload["text"].lower()
    assert events[1].payload == {"step": "agent_run", "status": "completed"}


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

    assert first_path == default_sdk_storage_path(ws.id)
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
            await self.owner.config.local_tool_completion_callback(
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
    db_session, monkeypatch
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

    for index in range(5):
        candidate = WorkspaceCandidate(
            id=1860 + index,
            workspace_id=workspace.id,
            numero_controle_pncp=f"pncp-runtime-186-{index}",
            title=f"Candidato {index}",
        )
        db_session.add(candidate)
        db_session.commit()
        observation = cases.create_observation(
            db_session,
            seed_context,
            workspace.id,
            candidate_id=candidate.id,
            source_identity=f"pncp:runtime-186-a-{index}",
            item_key="1",
            description="Notebook 16 GB",
            unit="UN",
            unit_price=4500 + index,
            evidence_quote=f"Notebook 16 GB - R$ {4500 + index}",
            verification_state="verified",
            discovery_referential_revision="rev-186",
        )
        cases.assess_observation(
            db_session,
            seed_context,
            workspace.id,
            observation["id"],
            referential_revision="rev-186",
            reference_target_key=satisfied_target["key"],
            score=95,
            rationale="Mesmo objeto, unidade e especificação.",
        )

    pending_candidate = WorkspaceCandidate(
        id=1865,
        workspace_id=workspace.id,
        numero_controle_pncp="pncp-runtime-186-pending",
        title="Candidato pendente",
    )
    db_session.add(pending_candidate)
    db_session.commit()
    pending_observation = cases.create_observation(
        db_session,
        seed_context,
        workspace.id,
        candidate_id=pending_candidate.id,
        source_identity="pncp:runtime-186-b-0",
        item_key="2",
        description="Monitor 24 polegadas",
        unit="UN",
        unit_price=900,
        evidence_quote="Monitor 24 polegadas - R$ 900,00",
        verification_state="verified",
        discovery_referential_revision="rev-186",
    )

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
            "app.services.maestro_agent.PersistentLocalOpenAIAgentConfig",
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
            system_prompt = self.config.system_instructions
            observed["system_prompt"] = system_prompt
            assert "O sucesso de um alvo não encerra os demais." in system_prompt
            assert "satisfied_target_keys" in system_prompt
            assert "pending_target_keys" in system_prompt
            assert "Não reabra um alvo presente em `satisfied_target_keys`" in system_prompt

            tools = {tool.__name__: tool for tool in self.config.tools}
            state_call = agy_types.ToolCall(
                name="consultar_pesquisa_precos",
                id="read-canonical-target-state",
                args={},
            )
            self.tool_calls.append(state_call)
            initial = tools[state_call.name](**state_call.args)
            observed["calls"].append((state_call.name, None))
            await self.config.local_tool_completion_callback(
                state_call.name, state_call.id, "completed"
            )

            research_state = initial["research_state"]
            assert research_state["satisfied_target_keys"] == [satisfied_target["key"]]
            assert research_state["pending_target_keys"] == [pending_target["key"]]

            next_target_key = research_state["pending_target_keys"][0]
            observed["selected_target_key"] = next_target_key
            comparison_call = agy_types.ToolCall(
                name="registrar_comparabilidade_preco",
                id="continue-pending-target",
                args={
                    "observation_id": pending_observation["id"],
                    "reference_target_key": next_target_key,
                    "score_percent": 95,
                    "rationale": "Mesmo objeto, unidade e especificação.",
                    "price_basis_relation": "same_basis",
                    "unit_understood": True,
                    "referential_revision": "rev-186",
                },
            )
            self.tool_calls.append(comparison_call)
            comparison = tools[comparison_call.name](**comparison_call.args)
            observed["calls"].append((comparison_call.name, next_target_key))
            observed["post_comparison_state"] = comparison["research_state"]
            await self.config.local_tool_completion_callback(
                comparison_call.name, comparison_call.id, "completed"
            )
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

    events = [event async for event in service.stream_run(context, db=db_session)]

    assert observed["user_prompt"] == context.user_message
    assert observed["selected_target_key"] == pending_target["key"]
    assert observed["selected_target_key"] != satisfied_target["key"]
    assert observed["calls"] == [
        ("consultar_pesquisa_precos", None),
        ("registrar_comparabilidade_preco", pending_target["key"]),
    ]
    assert observed["post_comparison_state"]["satisfied_target_keys"] == [
        satisfied_target["key"]
    ]
    assert observed["post_comparison_state"]["pending_target_keys"] == [
        pending_target["key"]
    ]
    assert [
        event.payload["tool_name"]
        for event in events
        if event.event_type is AgentEventType.TOOL_CALL
    ] == [
        "consultar_pesquisa_precos",
        "registrar_comparabilidade_preco",
    ]
    assert [
        event.payload["tool_name"]
        for event in events
        if event.event_type is AgentEventType.TOOL_RESULT
    ] == [
        "consultar_pesquisa_precos",
        "registrar_comparabilidade_preco",
    ]
