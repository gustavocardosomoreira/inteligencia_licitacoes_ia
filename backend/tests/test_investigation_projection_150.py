from __future__ import annotations

import json
from datetime import datetime, timezone

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.models import Base
from app.db.workspace_models import (
    ResearchReferentialRevision,
    Workspace,
    WorkspaceCandidate,
    WorkspaceConversation,
    WorkspaceTurn,
    WorkspaceTurnActivity,
)
from app.investigation import (
    CaptureInvestigationScopeRequest,
    CheckpointState,
    CreateInvestigationCheckpointRequest,
    InvestigationCases,
    InvestigationOrigin,
    InvestigationProjectionService,
    InvestigationStartRequest,
    LinkInvestigationTrajectoryRequest,
    RecordWideCoverageRequest,
    WideCoverageDisposition,
    WideCoverageUnitResult,
)
from app.investigation.persistence import InvestigationScopeSnapshotRow
from app.workspace_core import ExecutionContext, PermitAllAuthorizationPolicy


@pytest.fixture()
def database(tmp_path):
    engine = create_engine(
        f"sqlite:///{(tmp_path / 'investigation-150.db').as_posix()}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(bind=engine)
    factory = sessionmaker(bind=engine)
    try:
        yield factory
    finally:
        Base.metadata.drop_all(bind=engine)


class _PriceEvidenceProjection:
    def __init__(self):
        self.candidate_filters = []

    def list_observations(self, _db, _context, workspace_id, *, candidate_id=None):
        self.candidate_filters.append(candidate_id)
        if workspace_id != "ws-150":
            return []
        observations = [
            {
                "id": "obs-150",
                "candidate_id": 1501,
                "source_reference": "PNCP-150",
                "source_url": "https://pncp.gov.br/app/editais/150",
                "source_document_name": "edital.pdf",
                "evidence_quote": "Garantia mínima de 12 meses.",
                "evidence_locator": "document:edital.pdf#page=8",
                "evidence_page": 8,
                "verification_state": "verified",
                "discovery_referential_revision": "rev-150",
            },
            {
                "id": "obs-old-revision",
                "candidate_id": 1501,
                "source_reference": "PNCP-OLD",
                "evidence_quote": "Evidência verificada sob referencial anterior.",
                "evidence_locator": "document:old.pdf#page=3",
                "evidence_page": 3,
                "verification_state": "verified",
                "discovery_referential_revision": "rev-before-150",
            },
            {
                "id": "obs-verified-not-admitted",
                "candidate_id": 1501,
                "source_reference": "PNCP-NOT-ADMITTED",
                "source_url": "https://pncp.gov.br/app/editais/not-admitted",
                "evidence_quote": "Evidência verificada que não foi admitida nesta síntese.",
                "evidence_locator": "document:not-admitted.pdf#page=4",
                "evidence_page": 4,
                "verification_state": "verified",
                "discovery_referential_revision": "rev-150",
            },
            {
                "id": "obs-unverified",
                "candidate_id": 1501,
                "source_reference": "PNCP-150",
                "evidence_quote": "Não deve aparecer.",
                "evidence_locator": "fabricated:page=999",
                "evidence_page": 999,
                "verification_state": "unverified",
                "discovery_referential_revision": "rev-150",
            },
        ]
        if candidate_id is None:
            return observations
        return [
            observation
            for observation in observations
            if observation["candidate_id"] == candidate_id
        ]


def _seed(db):
    now = datetime.now(timezone.utc)
    db.add(
        Workspace(
            id="ws-150",
            descricao_necessidade="Aquisição de notebooks",
            criterios_json='{"objeto":"notebook"}',
            active_referential_revision="rev-150",
            modo_operacao="pesquisa_precos",
        )
    )
    db.add(
        ResearchReferentialRevision(
            workspace_id="ws-150",
            revision_id="rev-before-150",
            sequence=1,
            descricao_necessidade="Aquisição de notebooks",
            criterios_json='{"objeto":"notebook"}',
            confirmed_by="system:test",
            confirmed_at=now,
        )
    )
    db.add(
        ResearchReferentialRevision(
            workspace_id="ws-150",
            revision_id="rev-150",
            sequence=2,
            descricao_necessidade="Aquisição de notebooks",
            criterios_json='{"objeto":"notebook"}',
            confirmed_by="system:test",
            confirmed_at=now,
        )
    )
    db.add_all(
        [
            WorkspaceCandidate(
                id=1501,
                workspace_id="ws-150",
                numero_controle_pncp="pncp-150-1",
                title="Notebook A",
            ),
            WorkspaceCandidate(
                id=1502,
                workspace_id="ws-150",
                numero_controle_pncp="pncp-150-2",
                title="Notebook B",
            ),
        ]
    )
    db.add(WorkspaceConversation(id="conversation-150", workspace_id="ws-150", title="Principal"))
    db.add_all(
        [
            WorkspaceTurn(
                id="turn-parent-150",
                workspace_id="ws-150",
                conversation_id="conversation-150",
                trajectory_id="turn-parent-150",
                trajectory_kind="main",
                sdk_trajectory_id="provider-parent-secret",
                outcome_status="completed",
            ),
            WorkspaceTurn(
                id="turn-child-150",
                workspace_id="ws-150",
                conversation_id="conversation-150",
                parent_turn_id="turn-parent-150",
                trajectory_id="trajectory-public-150",
                trajectory_kind="child",
                trajectory_label="Análise de garantia",
                sdk_trajectory_id="provider-child-secret",
                outcome_status="completed",
            ),
        ]
    )
    db.flush()
    db.add(
        WorkspaceTurnActivity(
            workspace_id="ws-150",
            conversation_id="conversation-150",
            turn_id="turn-child-150",
            sequence=1,
            step_id="tool:ler_documento",
            event_type="tool",
            status="completed",
            summary="Documento oficial lido.",
            subagent_id="trajectory-public-150",
            metadata_json=json.dumps(
                {
                    "tool_name": "ler_documento",
                    "trajectory_attribution": "verified",
                    "provider_payload": "never-public",
                }
            ),
        )
    )
    db.commit()


def _investigation_state(db):
    cases = InvestigationCases(PermitAllAuthorizationPolicy())
    context = ExecutionContext.system("ws-150", subject="test-150")
    investigation = cases.start(
        db,
        context,
        InvestigationStartRequest(
            workspace_id="ws-150",
            mission="Quais candidatos exigem garantia mínima de 12 meses?",
            origin=InvestigationOrigin.USER_CHAT,
            primary_capability="pesquisa_precos",
            summary_line="Garantia mínima",
        ),
    )
    first_scope = cases.capture_scope(
        db,
        context,
        CaptureInvestigationScopeRequest(
            workspace_id="ws-150",
            investigation_id=investigation.id,
            candidate_ids=(1501,),
            reason="initial_scope",
        ),
    )
    cases.record_wide_coverage(
        db,
        context,
        RecordWideCoverageRequest(
            workspace_id="ws-150",
            investigation_id=investigation.id,
            scope_snapshot_id=first_scope.id,
            results=(
                WideCoverageUnitResult(
                    candidate_id=1501,
                    disposition=WideCoverageDisposition.RESOLVED,
                    note="garantia localizada",
                ),
            ),
            deepening_reasons={},
        ),
    )
    second_scope = cases.capture_scope(
        db,
        context,
        CaptureInvestigationScopeRequest(
            workspace_id="ws-150",
            investigation_id=investigation.id,
            candidate_ids=(1501, 1502),
            reason="refreshed_synthesis",
        ),
    )
    cases.record_wide_coverage(
        db,
        context,
        RecordWideCoverageRequest(
            workspace_id="ws-150",
            investigation_id=investigation.id,
            scope_snapshot_id=second_scope.id,
            results=(
                WideCoverageUnitResult(candidate_id=1502, disposition=WideCoverageDisposition.UNRESOLVED),
            ),
            deepening_reasons={},
        ),
    )
    trajectory = cases.link_trajectory(
        db,
        context,
        LinkInvestigationTrajectoryRequest(
            workspace_id="ws-150",
            investigation_id=investigation.id,
            trajectory_id="trajectory-public-150",
            purpose="Confirmar requisito de garantia no edital",
            candidate_id=1501,
            conversation_id="conversation-150",
            root_turn_id="turn-parent-150",
            child_turn_id="turn-child-150",
            provider_trajectory_ref="provider-child-secret",
        ),
    )
    cases.checkpoint(
        db,
        context,
        CreateInvestigationCheckpointRequest(
            workspace_id="ws-150",
            investigation_id=investigation.id,
            trajectory_id=trajectory.id,
            conversation_id="conversation-150",
            turn_id="turn-child-150",
            reason="trajectory_boundary",
            state=CheckpointState(
                current_scope_snapshot_id=first_scope.id,
                current_candidate_ids=(1501,),
                decisions=("Garantia de 12 meses confirmada no candidato 1501.",),
                important_source_refs=("PNCP-150",),
                admitted_evidence_refs=("obs-150",),
                open_questions=("Confirmar o candidato 1502.",),
                next_steps=("Verificar o segundo edital.",),
            ),
        ),
    )
    cases.checkpoint(
        db,
        context,
        CreateInvestigationCheckpointRequest(
            workspace_id="ws-150",
            investigation_id=investigation.id,
            reason="refreshed_synthesis",
            state=CheckpointState(
                current_scope_snapshot_id=second_scope.id,
                current_candidate_ids=(1501, 1502),
                decisions=("Garantia de 12 meses confirmada no candidato 1501.",),
                important_source_refs=("PNCP-150",),
                admitted_evidence_refs=("obs-150",),
                open_questions=("Confirmar o candidato 1502.",),
                limitations=("Candidato 1502 ainda sem evidência conclusiva.",),
            ),
        ),
    )
    return context, investigation, first_scope, second_scope, trajectory


def test_trajectory_inspection_uses_only_safe_application_owned_state(database):
    db = database()
    _seed(db)
    context, investigation, first_scope, _second_scope, trajectory = _investigation_state(db)
    service = InvestigationProjectionService(
        PermitAllAuthorizationPolicy(),
        price_research=_PriceEvidenceProjection(),
    )

    projection = service.trajectory_inspection(
        db,
        context,
        workspace_id="ws-150",
        investigation_id=investigation.id,
        trajectory_id=trajectory.id,
    )

    assert projection["trajectory"]["id"] == "trajectory-public-150"
    assert projection["question"] == investigation.mission
    assert projection["scope"]["id"] == first_scope.id
    assert projection["candidate"]["id"] == 1501
    assert projection["purpose"] == "Confirmar requisito de garantia no edital"
    assert projection["status"] == "completed"
    assert projection["continuation"]["status"] == "resumable"
    assert projection["checkpoint"]["reason"] == "trajectory_boundary"
    assert projection["activity"][0]["summary"] == "ler_documento concluída."
    assert projection["activity"][0]["metadata"] == {
        "tool_name": "ler_documento",
        "trajectory_attribution": "verified",
    }
    assert projection["admitted_evidence"][0]["id"] == "obs-150"
    serialized = json.dumps(projection, default=str)
    assert "provider-child-secret" not in serialized
    assert "provider-parent-secret" not in serialized
    assert "never-public" not in serialized
    assert "obs-unverified" not in serialized
    assert "obs-old-revision" not in serialized
    assert "obs-verified-not-admitted" not in serialized
    assert "fabricated:page=999" not in serialized


def test_research_artifact_preserves_historical_and_refreshed_scope_coverage(database):
    db = database()
    _seed(db)
    context, investigation, first_scope, second_scope, _trajectory = _investigation_state(db)
    service = InvestigationProjectionService(
        PermitAllAuthorizationPolicy(),
        price_research=_PriceEvidenceProjection(),
    )

    artifact = service.research_artifact(
        db,
        context,
        workspace_id="ws-150",
        investigation_id=investigation.id,
    )

    assert artifact["question"] == investigation.mission
    assert [item["scope"]["id"] for item in artifact["syntheses"]] == [
        first_scope.id,
        second_scope.id,
    ]
    historical, refreshed = artifact["syntheses"]
    assert historical["scope"]["population_count"] == 1
    assert historical["coverage"] == {
        "resolved": [1501],
        "unresolved": [],
        "excluded": [],
        "contradictory": [],
        "covered_count": 1,
        "population_count": 1,
    }
    assert historical["admitted_evidence_refs"] == ["obs-150"]
    assert [item["id"] for item in historical["admitted_evidence"]] == ["obs-150"]
    assert historical["important_source_refs"] == ["PNCP-150"]
    assert historical["recently_added_candidate_ids"] == []
    assert refreshed["scope"]["population_count"] == 2
    assert refreshed["coverage"]["resolved"] == [1501]
    assert refreshed["coverage"]["unresolved"] == [1502]
    assert refreshed["coverage"]["covered_count"] == 1
    assert refreshed["recently_added_candidate_ids"] == [1502]
    assert artifact["admitted_evidence"] == [
        {
            "id": "obs-150",
            "candidate_id": 1501,
            "source_reference": "PNCP-150",
            "source_url": "https://pncp.gov.br/app/editais/150",
            "source_document_name": "edital.pdf",
            "quote": "Garantia mínima de 12 meses.",
            "locator": "document:edital.pdf#page=8",
            "page": 8,
        }
    ]
    assert artifact["sources"] == ["PNCP-150"]
    assert "obs-old-revision" not in json.dumps(artifact, default=str)
    assert "obs-verified-not-admitted" not in json.dumps(artifact, default=str)
    assert "PNCP-NOT-ADMITTED" not in artifact["sources"]
    assert artifact["benchmarking_notice"] is None


def test_research_artifact_keeps_historical_revision_evidence_and_isolates_current_scope(database):
    db = database()
    _seed(db)
    context, investigation, first_scope, _second_scope, _trajectory = _investigation_state(db)
    scope_row = db.query(InvestigationScopeSnapshotRow).filter_by(id=first_scope.id).one()
    scope_row.referential_revision = "rev-before-150"
    db.commit()

    cases = InvestigationCases(PermitAllAuthorizationPolicy())
    cases.checkpoint(
        db,
        context,
        CreateInvestigationCheckpointRequest(
            workspace_id="ws-150",
            investigation_id=investigation.id,
            reason="historical_synthesis",
            state=CheckpointState(
                current_scope_snapshot_id=first_scope.id,
                current_candidate_ids=(1501,),
                decisions=("Síntese produzida sob o referencial anterior.",),
                important_source_refs=("PNCP-OLD",),
                admitted_evidence_refs=("obs-old-revision",),
            ),
        ),
    )
    price_research = _PriceEvidenceProjection()
    service = InvestigationProjectionService(
        PermitAllAuthorizationPolicy(),
        price_research=price_research,
    )

    artifact = service.research_artifact(
        db,
        context,
        workspace_id="ws-150",
        investigation_id=investigation.id,
    )
    historical, current = artifact["syntheses"]

    assert [item["id"] for item in historical["admitted_evidence"]] == [
        "obs-old-revision"
    ]
    assert historical["scope"]["referential_revision"] == "rev-before-150"
    assert current["scope"]["referential_revision"] == "rev-150"
    assert [item["id"] for item in artifact["admitted_evidence"]] == ["obs-150"]
    assert "obs-old-revision" not in {
        item["id"] for item in artifact["admitted_evidence"]
    }

    historical_artifact = service.research_artifact(
        db,
        context,
        workspace_id="ws-150",
        investigation_id=investigation.id,
        scope_snapshot_id=first_scope.id,
    )
    assert [item["id"] for item in historical_artifact["admitted_evidence"]] == [
        "obs-old-revision"
    ]


def test_verified_evidence_batches_candidate_scope_in_one_workspace_query(database):
    db = database()
    _seed(db)
    context = ExecutionContext.system("ws-150", subject="test-150")
    price_research = _PriceEvidenceProjection()
    service = InvestigationProjectionService(
        PermitAllAuthorizationPolicy(),
        price_research=price_research,
    )

    evidence = service._verified_evidence(
        db,
        context,
        workspace_id="ws-150",
        candidate_ids=(1501, 1502),
        referential_revision="rev-150",
    )

    assert [item["id"] for item in evidence] == [
        "obs-150",
        "obs-verified-not-admitted",
    ]
    assert price_research.candidate_filters == [None]


def test_pre_100_benchmarking_artifact_never_claims_canonical_findings(database):
    db = database()
    _seed(db)
    cases = InvestigationCases(PermitAllAuthorizationPolicy())
    context = ExecutionContext.system("ws-150", subject="test-150")
    investigation = cases.start(
        db,
        context,
        InvestigationStartRequest(
            workspace_id="ws-150",
            mission="Como os fornecedores estruturam a garantia?",
            origin=InvestigationOrigin.USER_CHAT,
            primary_capability="benchmarking",
            summary_line="Benchmark de garantia",
            candidate_ids=(1501, 1502),
        ),
    )
    service = InvestigationProjectionService(PermitAllAuthorizationPolicy())

    artifact = service.research_artifact(
        db,
        context,
        workspace_id="ws-150",
        investigation_id=investigation.id,
    )

    assert artifact["benchmarking_notice"] == (
        "Nenhum Benchmarking Finding canônico foi admitido; a síntese permanece conversacional."
    )
    assert artifact["admitted_evidence"] == []
