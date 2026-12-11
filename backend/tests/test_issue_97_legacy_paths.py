"""Regression tests for the #97 AGY cutover boundaries."""

from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.models import Base
from app.db.workspace_models import Workspace, WorkspaceCandidate
from app.domain.agent_contract import AgentInputContext
from app.domain.tools import create_domain_tools
from app.services.candidate_decision_service import CandidateDecisionService
from app.services.maestro_agent import MaestroAgentService
from app.workspace_core.referential import ReferentialRevisionService


def test_domain_tools_do_not_construct_a_legacy_router():
    """The AGY runtime must inject its model; tools must not create a router."""
    source = (Path(__file__).parents[1] / "app" / "domain" / "tools.py").read_text(
        encoding="utf-8"
    )

    assert "RouterLLM" not in source

    compatibility_path = (
        Path(__file__).parents[1] / "app" / "services" / "workspace_agent.py"
    )
    assert not compatibility_path.exists()

    assert not (Path(__file__).parents[1] / "app" / "api" / "analysis_stream.py").exists()


def test_maestro_injects_its_model_into_domain_tools(monkeypatch):
    """A turn's provider model is shared with tools instead of rebuilt."""
    model = object()
    captured = {}
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(bind=engine)
    local_session_factory = sessionmaker(bind=engine, expire_on_commit=False)

    def fake_create_scoped_domain_tools(*_args, **kwargs):
        captured.update(kwargs)
        return []

    monkeypatch.setattr(
        "app.services.maestro_agent.create_scoped_domain_tools",
        fake_create_scoped_domain_tools,
    )
    service = MaestroAgentService(
        llm=model,
        session_factory=local_session_factory,
    )

    async def fake_runtime_stream(_context, **_kwargs):
        if False:  # preserve async-generator semantics without yielding data
            yield None

    service.runtime.stream_run = fake_runtime_stream
    context = AgentInputContext(
        workspace_id="ws-97",
        workspace_type="pesquisa_precos",
        descricao_necessidade="objeto",
        criterios={},
        maestro_instructions="",
        user_message="continue",
        metadata={"conversation_id": "conversation-97"},
    )

    async def collect():
        return [event async for event in service.stream_run(context)]

    import asyncio

    assert asyncio.run(collect()) == []
    assert captured["router_llm"] is model


def test_legacy_report_values_are_not_report_evidence():
    """Candidate estimates never become report evidence without PriceObservations."""
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(bind=engine)
    session = sessionmaker(bind=engine)()
    try:
        workspace = Workspace(id="ws-report-97", descricao_necessidade="objeto", criterios_json="{}")
        candidate = WorkspaceCandidate(
            workspace_id=workspace.id,
            numero_controle_pncp="pncp-report-97",
            analise_profunda_status="analyzed",
            valor_estimado=1234.0,
        )
        session.add_all([workspace, candidate])
        session.commit()

        referentials = ReferentialRevisionService(CandidateDecisionService())
        referentials.confirm_revision(session, workspace.id, "rev-1", actor="test")

        tools = {
            tool.__name__: tool
            for tool in create_domain_tools(
                db=session, workspace_id=workspace.id, router_llm=object()
            )
        }
        data = tools["precos_consultar"](
            visao="relatorio", alvos=None, contratacao=None, observacao=None,
            pagina={"limite": 5, "continuacao": None},
            transformacao=None, incluir_historico=False,
        )["dados"]

        assert data["observacoes"] == []
        assert data["relatorios"][0]["estatisticas"]["quantidade"] == 0
    finally:
        session.close()
