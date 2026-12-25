import json

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.workspace_endpoints import get_authorization_policy
from app.db.models import Base
from app.db.session import get_db
from app.db.workspace_models import (
    ResearchReferentialRevision,
    Workspace,
    WorkspaceCandidate,
)
from app.price_research.issued_report_cases import IssuedReportCases
from app.services.candidate_decision_service import CandidateDecisionService
from app.workspace_core import (
    AuthorizationDenied,
    CandidateDecisionCases,
    ConversationCases,
    ExecutionContext,
    PermitAllAuthorizationPolicy,
    ReferentialRevisionService,
    ResearchCohortCases,
    WorkspaceLifecycleCases,
    WorkspaceCoreService,
)
from tests.conversation_fakes import AllowConversationDeletionRetention


@pytest.fixture()
def db_session():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(bind=engine)
    session = sessionmaker(bind=engine)()
    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)


def _workspace(db, workspace_id: str, *, criteria: str = "servidores") -> Workspace:
    workspace = Workspace(
        id=workspace_id,
        descricao_necessidade="Aquisição de servidores",
        criterios_json=json.dumps({"objeto": criteria}),
        modo_operacao="pesquisa_precos",
    )
    db.add(workspace)
    db.commit()
    return workspace


def _candidate(db, workspace_id: str, candidate_id: int) -> WorkspaceCandidate:
    candidate = WorkspaceCandidate(
        id=candidate_id,
        workspace_id=workspace_id,
        numero_controle_pncp=f"pncp-{candidate_id}",
        title=f"Candidato {candidate_id}",
        es_rank=candidate_id,
    )
    db.add(candidate)
    db.commit()
    return candidate


@pytest.fixture(autouse=True)
def isolate_issued_pdf_storage(monkeypatch, tmp_path):
    monkeypatch.setattr(
        "app.services.issued_report_service.default_issued_report_storage_dir",
        lambda workspace_id: tmp_path / workspace_id,
    )


def _issue_pdf(reports, db, context, workspace):
    return reports.record_pdf(
        db, context, workspace.id, b"%PDF-1.7\nissued report", filename="pesquisa.pdf",
        media_type="application/pdf", query={},
        report_context={"referential_revision": workspace.active_referential_revision},
    )


def _cases():
    decisions = CandidateDecisionService()
    service = WorkspaceCoreService(decision_service=decisions)
    policy = PermitAllAuthorizationPolicy()
    referentials = ReferentialRevisionService(decisions)
    return (
        service,
        WorkspaceLifecycleCases(service, policy, referentials),
        CandidateDecisionCases(decisions, policy, referentials),
        ConversationCases(service, policy, AllowConversationDeletionRetention()),
        ResearchCohortCases(decisions, policy),
        IssuedReportCases(policy),
        referentials,
    )


def test_capability_switch_keeps_revision_and_price_outputs_separate(db_session):
    _, workspaces, decisions, _, _, reports, referentials = _cases()
    workspace = _workspace(db_session, "ws-switch")
    _candidate(db_session, workspace.id, 101)
    http = ExecutionContext.http(workspace.id)

    referentials.confirm_revision(
        db_session, workspace.id, "rev-1", actor=http.audit_actor()
    )
    decisions.set_disposition(
        db_session,
        http,
        workspace.id,
        101,
        "prioritized",
        "Escolha explícita",
        "rev-1",
        client_actor="gustavo",
    )
    report = _issue_pdf(reports, db_session, http, workspace)

    workspaces.switch_capability(
        db_session, http, workspace.id, "benchmarking"
    )
    assert db_session.get(Workspace, workspace.id).modo_operacao == "benchmarking"
    assert db_session.get(Workspace, workspace.id).active_referential_revision == "rev-1"
    assert len(referentials.list_revisions(db_session, workspace.id)) == 1
    assert decisions.get(db_session, http, workspace.id, 101)["state"]["user_disposition"] == "prioritized"
    assert reports.list_history(db_session, http, workspace.id) == [report]

    workspaces.switch_capability(
        db_session, http, workspace.id, "pesquisa_precos"
    )
    assert db_session.get(Workspace, workspace.id).modo_operacao == "pesquisa_precos"
    assert len(referentials.list_revisions(db_session, workspace.id)) == 1


def test_material_criteria_change_requires_confirmation_before_successor_and_staleness(db_session):
    _, workspaces, decisions, _, _, reports, referentials = _cases()
    workspace = _workspace(db_session, "ws-revision", criteria="servidores")
    _candidate(db_session, workspace.id, 201)
    http = ExecutionContext.http(workspace.id)
    referentials.confirm_revision(
        db_session, workspace.id, "rev-1", actor=http.audit_actor()
    )
    decisions.set_analysis_lifecycle(
        db_session,
        http,
        workspace.id,
        201,
        "completed",
        "Análise concluída",
        "rev-1",
    )
    old_report = _issue_pdf(reports, db_session, http, workspace)

    draft = workspaces.stage_referential_draft(
        db_session, http, workspace.id,
        expected_base_revision="rev-1", expected_draft_id=None,
        expected_draft_version=None, descricao_necessidade="servidores com GPU",
        criterios={"objeto": "servidores com GPU"},
    )["draft"]

    revisions = referentials.list_revisions(db_session, workspace.id)
    assert [item.revision_id for item in revisions] == ["rev-1"]
    assert db_session.get(Workspace, workspace.id).active_referential_revision == "rev-1"
    assert decisions.get(db_session, http, workspace.id, 201)["state"]["analysis_lifecycle"] == "completed"

    assert json.loads(workspace.criterios_json) == {"objeto": "servidores"}
    result = workspaces.confirm_referential_draft(
        db_session, http, workspace.id, command_id="confirm-gpu",
        expected_base_revision=draft["base_revision"], expected_draft_id=draft["draft_id"],
        expected_draft_version=draft["version"],
    )
    assert result == {"revision_id": "rev-2", "changed": True, "draft": None}

    revisions = referentials.list_revisions(db_session, workspace.id)
    assert [item.revision_id for item in revisions] == ["rev-1", "rev-2"]
    assert json.loads(revisions[0].criterios_json) == {"objeto": "servidores"}
    assert json.loads(revisions[1].criterios_json) == {"objeto": "servidores com GPU"}
    assert db_session.get(Workspace, workspace.id).active_referential_revision == "rev-2"
    assert decisions.get(db_session, http, workspace.id, 201)["state"]["analysis_lifecycle"] == "stale"
    assert reports.list_history(db_session, http, workspace.id) == [old_report]


def test_legacy_successor_confirmation_requires_a_formal_draft(db_session):
    _, workspaces, _, _, _, _, referentials = _cases()
    workspace = _workspace(db_session, "ws-no-material-change")
    context = ExecutionContext.http(workspace.id)
    referentials.confirm_revision(
        db_session, workspace.id, "rev-1", actor=context.audit_actor()
    )

    with pytest.raises(ValueError, match="formal_draft_required"):
        workspaces.confirm_referential_successor(
            db_session,
            context,
            workspace.id,
        )

    assert db_session.get(Workspace, workspace.id).active_referential_revision == "rev-1"
    assert [
        item.revision_id for item in referentials.list_revisions(db_session, workspace.id)
    ] == ["rev-1"]


def test_workspace_creation_releases_transaction_before_procurement_discovery(db_session):
    decisions = CandidateDecisionService()
    service = WorkspaceCoreService(decision_service=decisions)
    referentials = ReferentialRevisionService(decisions)
    observed = {}

    class FakeDiscovery:
        def discover(self, **kwargs):
            observed["in_transaction"] = db_session.in_transaction()
            observed["search_terms"] = kwargs["search_terms"]
            return []

    cases = WorkspaceLifecycleCases(
        service,
        PermitAllAuthorizationPolicy(),
        referentials,
        discovery=FakeDiscovery(),
    )

    workspace = cases.create(
        db_session,
        ExecutionContext.http(),
        descricao_necessidade="Aquisição de servidores",
        criterios={"objeto": "servidores", "sinonimos_tecnicos": ["rack"]},
        max_pncp_results=10,
        tipo_busca="editais",
    )

    assert observed == {
        "in_transaction": False,
        "search_terms": ["servidores", "rack"],
    }
    assert workspace.status == "ready"
    assert workspace.total_candidates == 0
    assert workspace.active_referential_revision == "rev-1"


def test_context_actor_is_server_derived_and_client_actor_remains_untrusted(db_session):
    _, _, decisions, _, _, _, _ = _cases()
    workspace = _workspace(db_session, "ws-actor")
    _candidate(db_session, workspace.id, 301)
    context = ExecutionContext.http(workspace.id)

    decisions.set_disposition(
        db_session,
        context,
        workspace.id,
        301,
        "excluded",
        "Fora do objeto",
        "rev-1",
        client_actor="admin-real-user",
    )
    event = decisions.get(db_session, context, workspace.id, 301)["events"][0]
    assert event["actor"].startswith("unauthenticated:anonymous@http")
    assert "untrusted_client_label=admin-real-user" in event["actor"]
    assert event["actor"] != "admin-real-user"


def test_cross_workspace_children_are_rejected_by_scoped_cases(db_session):
    _, _, decisions, conversations, cohorts, reports, referentials = _cases()
    first = _workspace(db_session, "ws-first")
    second = _workspace(db_session, "ws-second")
    _candidate(db_session, second.id, 401)
    first_context = ExecutionContext.http(first.id)
    second_context = ExecutionContext.http(second.id)
    referentials.confirm_revision(
        db_session, second.id, "rev-1", actor=second_context.audit_actor()
    )

    with pytest.raises(ValueError, match="Candidato 401 não encontrado"):
        decisions.set_disposition(
            db_session,
            first_context,
            first.id,
            401,
            "prioritized",
            "Tentativa cruzada",
            "rev-1",
        )

    conversation = conversations.create(
        db_session, second_context, second.id, "Segunda"
    )
    assert conversations.get(
        db_session,
        first_context,
        first.id,
        conversation.id,
    ) is None

    cohort = cohorts.create(
        db_session, second_context, second.id, "Coorte", [401]
    )
    with pytest.raises(ValueError, match="não pertence"):
        cohorts.add_member(
            db_session, first_context, first.id, cohort["id"], 401
        )

    report = _issue_pdf(reports, db_session, second_context, second)
    with pytest.raises(ValueError, match="PDF emitido não encontrado"):
        reports.download(db_session, first_context, first.id, report["id"])


def test_conversation_deletion_preserves_workspace_referential_and_research_output(db_session):
    _, _, _, conversations, _, reports, referentials = _cases()
    workspace = _workspace(db_session, "ws-conversation-delete")
    _candidate(db_session, workspace.id, 501)
    context = ExecutionContext.http(workspace.id)
    referentials.confirm_revision(
        db_session, workspace.id, "rev-1", actor=context.audit_actor()
    )
    report = _issue_pdf(reports, db_session, context, workspace)
    default = conversations.list(db_session, context, workspace.id)[0]
    other = conversations.create(db_session, context, workspace.id, "Outra")

    result = conversations.delete(db_session, context, workspace.id, other.id)

    assert result["deleted_conversation_id"] == other.id
    assert default.id != other.id
    assert db_session.query(ResearchReferentialRevision).filter_by(workspace_id=workspace.id).count() == 1
    assert reports.list_history(db_session, context, workspace.id) == [report]


class _DenyAllPolicy:
    def authorize(self, context, **kwargs):
        raise AuthorizationDenied("negado pelo teste")


def test_denying_policy_rejects_before_scoped_effect(db_session):
    decisions = CandidateDecisionService()
    service = WorkspaceCoreService(decision_service=decisions)
    referentials = ReferentialRevisionService(decisions)
    cases = WorkspaceLifecycleCases(
        service, _DenyAllPolicy(), referentials
    )
    workspace = _workspace(db_session, "ws-deny")
    context = ExecutionContext.http(workspace.id)

    with pytest.raises(AuthorizationDenied, match="negado"):
        cases.switch_capability(
            db_session, context, workspace.id, "benchmarking"
        )

    assert db_session.get(Workspace, workspace.id).modo_operacao == "pesquisa_precos"
    assert db_session.query(ResearchReferentialRevision).count() == 0


def test_http_workspace_adapter_uses_injected_authorization_policy():
    from main import app

    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    session_factory = sessionmaker(bind=engine)
    db = session_factory()
    db.add(
        Workspace(
            id="ws-http-deny",
            descricao_necessidade="Objeto",
            criterios_json=json.dumps({"objeto": "Objeto"}),
        )
    )
    db.commit()
    db.close()

    def override_get_db():
        session = session_factory()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_authorization_policy] = lambda: _DenyAllPolicy()
    try:
        client = TestClient(app)
        response = client.patch(
            "/api/workspace/ws-http-deny/capability",
            json={"modo_operacao": "benchmarking"},
        )
        assert response.status_code == 403
        check = session_factory()
        try:
            assert check.get(Workspace, "ws-http-deny").modo_operacao == "pesquisa_precos"
        finally:
            check.close()
    finally:
        app.dependency_overrides.pop(get_authorization_policy, None)
        app.dependency_overrides.pop(get_db, None)
        Base.metadata.drop_all(bind=engine)
