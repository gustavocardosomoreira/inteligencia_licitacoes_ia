import json
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.api.execution_dependencies import get_authorization_policy
from app.db.models import Base
from app.db.session import get_db
from app.db.workspace_models import Workspace, WorkspaceCandidate
from app.domain.tools import create_domain_tools
from app.investigation import (
    CaptureInvestigationScopeRequest,
    InvestigationCases,
    InvestigationOrigin,
    InvestigationStartRequest,
)
from app.price_research import PriceResearchCases
from app.services.candidate_decision_service import CandidateDecisionService
from app.services.price_evidence_service import PriceEvidenceService
from app.services.report_service import ReportService
from app.workspace_core import (
    AuthorizationDenied,
    ExecutionContext,
    ExecutionOrigin,
    PermitAllAuthorizationPolicy,
    ReferentialRevisionService,
)


class _DenyAllPolicy:
    def authorize(self, context, **kwargs):
        raise AuthorizationDenied("negado pelo teste #120")


@pytest.fixture()
def database(tmp_path):
    engine = create_engine(
        f"sqlite:///{(tmp_path / 'price-research-120.db').as_posix()}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(bind=engine)
    factory = sessionmaker(bind=engine)
    try:
        yield engine, factory
    finally:
        Base.metadata.drop_all(bind=engine)


def _workspace(db, workspace_id: str, *, mode: str = "pesquisa_precos") -> Workspace:
    workspace = Workspace(
        id=workspace_id,
        descricao_necessidade="Aquisição de notebooks",
        criterios_json=json.dumps({"objeto": "notebook 16 GB"}),
        modo_operacao=mode,
    )
    db.add(workspace)
    db.commit()
    return workspace


def _candidate(db, workspace_id: str, candidate_id: int) -> WorkspaceCandidate:
    candidate = WorkspaceCandidate(
        id=candidate_id,
        workspace_id=workspace_id,
        numero_controle_pncp=f"pncp-{workspace_id}-{candidate_id}",
        title=f"Candidato {candidate_id}",
    )
    db.add(candidate)
    db.commit()
    return candidate


def _cases(policy=None, *, reports=None):
    decisions = CandidateDecisionService()
    evidence = PriceEvidenceService()
    referentials = ReferentialRevisionService(decisions)
    cases = PriceResearchCases(
        evidence,
        policy or PermitAllAuthorizationPolicy(),
        referentials,
        reports=reports,
    )
    return cases, evidence, referentials


def _observation_fields(candidate_id: int, revision: str = "rev-1"):
    return {
        "candidate_id": candidate_id,
        "source_identity": f"pncp:source-{candidate_id}",
        "item_key": "1",
        "description": "Notebook 16 GB",
        "unit": "UN",
        "unit_price": 4500,
        "evidence_quote": "Notebook 16 GB - R$ 4.500,00",
        "verification_state": "verified",
        "discovery_referential_revision": revision,
    }


def test_price_research_runs_after_benchmarking_without_converting_capability_state(database):
    _, factory = database
    db = factory()
    try:
        workspace = _workspace(db, "ws-benchmark-first", mode="benchmarking")
        candidate = _candidate(db, workspace.id, 1201)
        cases, _, referentials = _cases()
        context = ExecutionContext.http(workspace.id)
        referentials.confirm_revision(
            db, workspace.id, "rev-1", actor=context.audit_actor()
        )

        observation = cases.create_observation(
            db, context, workspace.id, **_observation_fields(candidate.id)
        )
        assessment = cases.assess_observation(
            db,
            context,
            workspace.id,
            observation["id"],
            referential_revision="rev-1",
            reference_target_key="rev-1:scope",
            score=95,
            rationale="Mesmo objeto, unidade e especificação",
        )
        frozen = cases.freeze_sample(
            db,
            context,
            workspace.id,
            [assessment["id"]],
            referential_revision="rev-1",
            reference_target_key="rev-1:scope",
        )

        assert db.get(Workspace, workspace.id).modo_operacao == "benchmarking"
        assert frozen["referential_revision"] == "rev-1"
        assert frozen["entries"][0]["observation"]["id"] == observation["id"]
    finally:
        db.close()


def test_finding_scope_validates_investigation_snapshot_and_candidate_membership(database):
    _, factory = database
    db = factory()
    try:
        workspace = _workspace(db, "ws-finding-scope")
        included = _candidate(db, workspace.id, 1203)
        excluded = _candidate(db, workspace.id, 1204)
        context = ExecutionContext.http(workspace.id)
        _, evidence, referentials = _cases()
        referentials.confirm_revision(
            db, workspace.id, "rev-1", actor=context.audit_actor()
        )
        investigation = InvestigationCases(PermitAllAuthorizationPolicy()).start(
            db,
            context,
            InvestigationStartRequest(
                workspace_id=workspace.id,
                mission="Validar Finding restrito ao snapshot",
                origin=InvestigationOrigin.USER_CHAT,
                primary_capability="pesquisa_precos",
                summary_line="Finding por snapshot",
            ),
        )
        scope = InvestigationCases(PermitAllAuthorizationPolicy()).capture_scope(
            db,
            context,
            CaptureInvestigationScopeRequest(
                workspace_id=workspace.id,
                investigation_id=investigation.id,
                candidate_ids=(included.id,),
                reason="finding_scope_test",
            ),
        )
        inside_fields = _observation_fields(included.id)
        inside_fields.pop("candidate_id")
        inside = evidence.create_observation(
            db, workspace.id, included.id, **inside_fields
        )
        outside_fields = _observation_fields(excluded.id)
        outside_fields.pop("candidate_id")
        outside = evidence.create_observation(
            db, workspace.id, excluded.id, **outside_fields
        )
        cases, _, _ = _cases()

        with pytest.raises(ValueError, match="fora do scope snapshot"):
            cases.admit_finding(
                db,
                context,
                workspace.id,
                investigation_id=investigation.id,
                scope_snapshot_id=scope.id,
                referential_revision="rev-1",
                candidate_id=included.id,
                claim_text="Evidência fora do snapshot não pode sustentar o Finding.",
                evidence_refs=(outside.id,),
                admission_operation_id="finding:outside-scope-evidence",
            )

        with pytest.raises(ValueError, match="não pertence ao scope snapshot"):
            cases.admit_finding(
                db,
                context,
                workspace.id,
                investigation_id=investigation.id,
                scope_snapshot_id=scope.id,
                referential_revision="rev-1",
                candidate_id=excluded.id,
                claim_text="Candidato fora do snapshot não pode ser atribuído.",
                evidence_refs=(outside.id,),
                admission_operation_id="finding:outside-scope-candidate",
            )

        finding = cases.admit_finding(
            db,
            context,
            workspace.id,
            investigation_id=investigation.id,
            scope_snapshot_id=scope.id,
            referential_revision="rev-1",
            claim_text="O Notebook 16 GB observado possui preço de R$ 4.500,00.",
            evidence_refs=(inside.id,),
            admission_operation_id="finding:inside-scope",
        )
        assert finding["scope_snapshot_id"] == scope.id
        assert finding["candidate_id"] is None
        assert finding["evidence_ids"] == [inside.id]
    finally:
        db.close()


def test_price_research_rejects_finding_for_historical_investigation(database):
    _, factory = database
    db = factory()
    try:
        workspace = _workspace(db, "ws-historical-finding")
        candidate = _candidate(db, workspace.id, 1205)
        cases, evidence, referentials = _cases()
        context = ExecutionContext.http(workspace.id)
        referentials.confirm_revision(
            db, workspace.id, "rev-old", actor=context.audit_actor()
        )
        investigation = InvestigationCases(PermitAllAuthorizationPolicy()).start(
            db,
            context,
            InvestigationStartRequest(
                workspace_id=workspace.id,
                mission="Investigation histórica",
                origin=InvestigationOrigin.USER_CHAT,
                primary_capability="pesquisa_precos",
                summary_line="Revisão antiga",
            ),
        )
        workspace.criterios_json = json.dumps({"objeto": "notebook atualizado"})
        db.commit()
        referentials.confirm_revision(
            db, workspace.id, "rev-current", actor=context.audit_actor()
        )
        fields = _observation_fields(candidate.id, revision="rev-current")
        fields.pop("candidate_id")
        observation = evidence.create_observation(
            db, workspace.id, candidate.id, **fields
        )

        with pytest.raises(ValueError, match="histórica|sucessora"):
            cases.admit_finding(
                db,
                context,
                workspace.id,
                investigation_id=investigation.id,
                referential_revision="rev-current",
                claim_text="O Notebook 16 GB observado possui preço de R$ 4.500,00.",
                evidence_refs=(observation.id,),
                admission_operation_id="finding:historical-investigation",
            )
    finally:
        db.close()
def test_price_research_rejects_cross_workspace_child_and_denying_policy_before_effect(database):
    _, factory = database
    db = factory()
    try:
        first = _workspace(db, "ws-price-first")
        second = _workspace(db, "ws-price-second")
        candidate = _candidate(db, second.id, 1202)
        permitted, _, second_refs = _cases()
        second_context = ExecutionContext.http(second.id)
        second_refs.confirm_revision(
            db, second.id, "rev-1", actor=second_context.audit_actor()
        )
        observation = permitted.create_observation(
            db, second_context, second.id, **_observation_fields(candidate.id)
        )

        with pytest.raises(ValueError, match="não encontrada"):
            permitted.get_observation(
                db,
                ExecutionContext.http(first.id),
                first.id,
                observation["id"],
            )

        denied, _, _ = _cases(_DenyAllPolicy())
        with pytest.raises(AuthorizationDenied, match="negado"):
            denied.create_observation(
                db,
                ExecutionContext.http(first.id),
                first.id,
                **_observation_fields(9999),
            )
    finally:
        db.close()


@pytest.mark.asyncio
async def test_report_releases_transaction_and_rejects_revision_superseded_during_generation(database):
    _, factory = database
    db = factory()
    try:
        workspace = _workspace(db, "ws-stale-report")
        decisions = CandidateDecisionService()
        referentials = ReferentialRevisionService(decisions)
        context = ExecutionContext.http(workspace.id)
        referentials.confirm_revision(
            db, workspace.id, "rev-1", actor=context.audit_actor()
        )
        evidence = PriceEvidenceService()
        report_service = ReportService(price_evidence_service=evidence)
        cases = PriceResearchCases(
            evidence,
            PermitAllAuthorizationPolicy(),
            referentials,
            reports=report_service,
        )
        candidate = _candidate(db, workspace.id, 1207)
        observation = cases.create_observation(
            db,
            context,
            workspace.id,
            **_observation_fields(candidate.id),
        )
        cases.assess_observation(
            db,
            context,
            workspace.id,
            observation["id"],
            referential_revision="rev-1",
            reference_target_key="rev-1:scope",
            score=95,
            rationale="Mesmo objeto, unidade e especificação",
        )

        original_report = report_service.obter_dados_relatorio_consolidado

        async def supersede_during_generation(*args, **kwargs):
            report = await original_report(*args, **kwargs)
            assert db.in_transaction() is False
            concurrent = factory()
            try:
                row = concurrent.get(Workspace, workspace.id)
                row.criterios_json = json.dumps({"objeto": "notebook 32 GB"})
                concurrent.commit()
                ReferentialRevisionService(CandidateDecisionService()).confirm_successor(
                    concurrent,
                    workspace.id,
                    actor="system:concurrent-test@system",
                )
            finally:
                concurrent.close()
            return report

        report_service.obter_dados_relatorio_consolidado = supersede_during_generation

        with pytest.raises(ValueError, match="não é a revisão ativa rev-2"):
            await cases.consolidated_report(
                db,
                context,
                workspace.id,
                referential_revision="rev-1",
                reference_target_key="rev-1:scope",
            )

        db.expire_all()
        assert db.get(Workspace, workspace.id).active_referential_revision == "rev-2"
    finally:
        db.close()


def test_http_price_adapter_uses_shared_denying_policy(database):
    from main import app

    _, factory = database
    db = factory()
    _workspace(db, "ws-price-http-deny")
    db.close()

    def override_get_db():
        session = factory()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_authorization_policy] = lambda: _DenyAllPolicy()
    try:
        response = TestClient(app).post(
            "/api/workspace/ws-price-http-deny/price-observations",
            json={**_observation_fields(9999), "verification_state": "unverified"},
        )
        assert response.status_code == 403
    finally:
        app.dependency_overrides.pop(get_authorization_policy, None)
        app.dependency_overrides.pop(get_db, None)


def test_http_price_adapter_rejects_cross_workspace_child(database):
    from main import app

    _, factory = database
    db = factory()
    try:
        first = _workspace(db, "ws-price-http-first")
        second = _workspace(db, "ws-price-http-second")
        candidate = _candidate(db, second.id, 1203)
        cases, _, referentials = _cases()
        second_context = ExecutionContext.http(second.id)
        referentials.confirm_revision(
            db, second.id, "rev-1", actor=second_context.audit_actor()
        )
        observation = cases.create_observation(
            db, second_context, second.id, **_observation_fields(candidate.id)
        )
        first_id = first.id
    finally:
        db.close()

    def override_get_db():
        session = factory()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db] = override_get_db
    try:
        response = TestClient(app).get(
            f"/api/workspace/{first_id}/price-observations/{observation['id']}"
        )
        assert response.status_code == 404
    finally:
        app.dependency_overrides.pop(get_db, None)


def test_price_tool_adapter_uses_scoped_case_for_policy_and_workspace(database):
    _, factory = database
    db = factory()
    try:
        workspace = _workspace(db, "ws-price-tool")
        denied_tools = {
            tool.__name__: tool
            for tool in create_domain_tools(
                db=db,
                workspace_id=workspace.id,
                execution_context=ExecutionContext.system(
                    workspace.id,
                    subject="test-agent",
                    origin=ExecutionOrigin.AGENT_TOOL,
                ),
                authorization_policy=_DenyAllPolicy(),
            )
        }
        with pytest.raises(AuthorizationDenied, match="negado"):
            denied_tools["gerar_relatorio_art23"]()

        cross_scope_tools = {
            tool.__name__: tool
            for tool in create_domain_tools(
                db=db,
                workspace_id=workspace.id,
                execution_context=ExecutionContext.system(
                    "ws-other",
                    subject="test-agent",
                    origin=ExecutionOrigin.AGENT_TOOL,
                ),
            )
        }
        with pytest.raises(ValueError, match="ExecutionContext"):
            cross_scope_tools["gerar_relatorio_art23"]()
    finally:
        db.close()


def test_price_tool_rejects_revision_superseded_during_pncp_expansion(
    database, monkeypatch
):
    _, factory = database
    db = factory()
    workspace_id = "ws-price-tool-stale-expansion"
    try:
        workspace = _workspace(db, workspace_id)
        referentials = ReferentialRevisionService(CandidateDecisionService())
        context = ExecutionContext.system(
            workspace.id,
            subject="test-agent",
            origin=ExecutionOrigin.AGENT_TOOL,
        )
        referentials.confirm_revision(
            db, workspace.id, "rev-1", actor=context.audit_actor()
        )

        class SupersedingIngestion:
            def __init__(self, *args, **kwargs):
                pass

            def buscar_lista_contratacoes(self, **kwargs):
                assert db.in_transaction() is False
                concurrent = factory()
                try:
                    row = concurrent.get(Workspace, workspace_id)
                    row.criterios_json = json.dumps({"objeto": "notebook 32 GB"})
                    concurrent.commit()
                    ReferentialRevisionService(
                        CandidateDecisionService()
                    ).confirm_successor(
                        concurrent,
                        workspace_id,
                        actor="system:concurrent-test@system",
                    )
                finally:
                    concurrent.close()
                return [
                    SimpleNamespace(
                        numero_controle_pncp="pncp-stale-expansion",
                        title="Compra stale",
                        description="Notebook",
                        valorTotalHomologado=4200,
                        valorTotalEstimado=4500,
                        orgao_nome="Órgão teste",
                        uf="RJ",
                        data_publicacao_pncp=None,
                    )
                ]

            def buscar_atas_rp(self, **kwargs):
                return []

        monkeypatch.setattr("app.domain.tools.IngestionService", SupersedingIngestion)
        tools = {
            tool.__name__: tool
            for tool in create_domain_tools(
                db=db,
                workspace_id=workspace_id,
                referential_revision="rev-1",
                execution_context=context,
            )
        }

        with pytest.raises(ValueError, match="não é a revisão ativa rev-2"):
            tools["buscar_evidencias_preco"]("notebook")

        db.expire_all()
        assert db.get(Workspace, workspace_id).active_referential_revision == "rev-2"
        assert (
            db.query(WorkspaceCandidate)
            .filter_by(
                workspace_id=workspace_id,
                numero_controle_pncp="pncp-stale-expansion",
            )
            .first()
            is None
        )
    finally:
        db.close()



def test_compact_research_state_marks_satisfied_target_and_keeps_other_target_pending(database):
    _, factory = database
    db = factory()
    try:
        workspace = _workspace(db, "ws-target-progress-185")
        workspace.criterios_json = json.dumps({
            "entry_reference": {
                "itens": [
                    {"descricao": "Notebook 16 GB", "unidade": "UN", "quantidade": 5},
                    {"descricao": "Monitor 24 polegadas", "unidade": "UN", "quantidade": 5},
                ]
            }
        })
        db.commit()
        cases, _, referentials = _cases()
        context = ExecutionContext.http(workspace.id)
        referentials.confirm_revision(
            db, workspace.id, "rev-185", actor=context.audit_actor()
        )
        targets = [
            target
            for target in cases.research_targets(
                db, context, workspace.id, referential_revision="rev-185"
            )["targets"]
            if target.get("included", True)
        ]
        assert len(targets) == 2
        satisfied_target, pending_target = targets

        for index in range(5):
            candidate = _candidate(db, workspace.id, 1850 + index)
            fields = _observation_fields(candidate.id, revision="rev-185")
            fields["source_identity"] = f"pncp:distinct-185-{index}"
            observation = cases.create_observation(
                db, context, workspace.id, **fields
            )
            cases.assess_observation(
                db,
                context,
                workspace.id,
                observation["id"],
                referential_revision="rev-185",
                reference_target_key=satisfied_target["key"],
                score=95,
                rationale="Mesmo objeto, unidade e especificação.",
            )

        state = cases.compact_research_state(
            db,
            context,
            workspace.id,
            referential_revision="rev-185",
            focus_target_key=satisfied_target["key"],
        )
        first = state["focused_target"]
        second = next(
            target
            for target in state["targets"]
            if target["reference_target_key"] == pending_target["key"]
        )

        assert first["direct_valid_observations"] == 5
        assert first["distinct_valid_sources"] == 5
        assert first["minimum_direct_observations"] == 3
        assert first["target_direct_observations"] == 5
        assert first["material_gaps"] == []
        assert first["limitation_state"] is None
        assert first["terminal_state"] == "satisfied"
        assert first["terminal"] is True
        assert second["direct_valid_observations"] == 0
        assert second["terminal_state"] == "open"
        assert second["material_gaps"] == [
            {"code": "below_minimum", "missing_observations": 3}
        ]
        assert state["remaining_target_keys"] == [pending_target["key"]]
        assert state["satisfied_target_keys"] == [satisfied_target["key"]]
        assert state["pending_target_keys"] == [pending_target["key"]]
        assert state["blocked_target_keys"] == []
        assert state["all_targets_satisfied"] is False

        requested_state = cases.compact_research_state(
            db,
            context,
            workspace.id,
            referential_revision="rev-185",
            focus_target_key=satisfied_target["key"],
            target_direct_observations_by_key={satisfied_target["key"]: 7},
        )
        requested_first = requested_state["focused_target"]
        assert requested_first["direct_valid_observations"] == 5
        assert requested_first["target_direct_observations"] == 7
        assert requested_first["target_goal_source"] == "user_request"
        assert requested_first["target_met"] is False
        assert requested_first["limitation_state"] == "usable_below_target"
        assert requested_first["terminal_state"] == "open"
        assert satisfied_target["key"] in requested_state["pending_target_keys"]
        assert satisfied_target["key"] not in requested_state["satisfied_target_keys"]

        resumed_context = ExecutionContext.http(workspace.id)
        resumed_state = cases.compact_research_state(
            db,
            resumed_context,
            workspace.id,
            referential_revision="rev-185",
        )
        assert resumed_state["satisfied_target_keys"] == [satisfied_target["key"]]
        assert resumed_state["pending_target_keys"] == [pending_target["key"]]
    finally:
        db.close()
