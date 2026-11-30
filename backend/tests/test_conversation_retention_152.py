from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.models import Base
from app.db.price_evidence_models import PriceObservation, PriceResearchFinding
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
    InvestigationStartRequest,
    InvestigationProjectionService,
    LinkInvestigationTrajectoryRequest,
    TrajectoryContinuationStatus,
)
from app.investigation.retention import InvestigationConversationRetention
from app.investigation.persistence import (
    InvestigationCheckpointRow,
    InvestigationScopeSnapshotRow,
)
from app.price_research import PriceResearchAdmittedStateAdapter
from app.services.price_evidence_service import PriceEvidenceService
from app.workspace_core import (
    ConversationCases,
    ExecutionContext,
    PermitAllAuthorizationPolicy,
    WorkspaceCoreService,
)


@pytest.fixture()
def database(tmp_path):
    engine = create_engine(
        f"sqlite:///{(tmp_path / 'conversation-retention-152.db').as_posix()}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(bind=engine)
    factory = sessionmaker(bind=engine)
    try:
        yield factory
    finally:
        Base.metadata.drop_all(bind=engine)


def _seed_open_investigation(
    db, workspace_id: str, *, primary_capability: str = "pesquisa_precos"
):
    db.add(
        Workspace(
            id=workspace_id,
            descricao_necessidade="Aquisição de notebooks",
            criterios_json='{"objeto": "notebook"}',
            active_referential_revision="rev-1",
            modo_operacao="pesquisa_precos",
        )
    )
    db.add(
        ResearchReferentialRevision(
            workspace_id=workspace_id,
            revision_id="rev-1",
            sequence=1,
            descricao_necessidade="Aquisição de notebooks",
            criterios_json='{"objeto": "notebook"}',
            confirmed_by="system:test",
            confirmed_at=datetime.now(timezone.utc),
        )
    )
    candidate = WorkspaceCandidate(
        id=1521,
        workspace_id=workspace_id,
        numero_controle_pncp="pncp-152-1",
    )
    conversation = WorkspaceConversation(
        id="conversation-152-origin",
        workspace_id=workspace_id,
        title="Investigação original",
        sdk_conversation_id="provider-conversation-152",
    )
    root_turn = WorkspaceTurn(
        id="turn-152-root",
        workspace_id=workspace_id,
        conversation_id=conversation.id,
        outcome_status="completed",
    )
    db.add_all([candidate, conversation, root_turn])
    db.commit()

    evidence = PriceObservation(
        id="price-observation-152",
        workspace_id=workspace_id,
        candidate_id=candidate.id,
        source_identity="pncp:152",
        item_key="item-1",
        description="Notebook",
        unit="unidade",
        unit_price=5000.0,
        price_basis="homologated",
        evidence_quote="Valor unitário: R$ 5.000,00",
        verification_state="verified",
        discovery_referential_revision="rev-1",
    )
    db.add(evidence)
    db.commit()

    context = ExecutionContext.system(workspace_id, subject="test-152")
    investigations = InvestigationCases(PermitAllAuthorizationPolicy())
    investigation = investigations.start(
        db,
        context,
        InvestigationStartRequest(
            workspace_id=workspace_id,
            mission="Investigar garantia e qualificação técnica",
            origin=InvestigationOrigin.USER_CHAT,
            primary_capability=primary_capability,
            summary_line="Garantia e qualificação",
            candidate_ids=(candidate.id,),
        ),
    )
    scope = investigations.capture_scope(
        db,
        context,
        CaptureInvestigationScopeRequest(
            workspace_id=workspace_id,
            investigation_id=investigation.id,
            candidate_ids=(candidate.id,),
            reason="initial_scope",
        ),
    )
    trajectory = investigations.link_trajectory(
        db,
        context,
        LinkInvestigationTrajectoryRequest(
            workspace_id=workspace_id,
            investigation_id=investigation.id,
            trajectory_id="trajectory-152-origin",
            purpose="investigate",
            candidate_id=candidate.id,
            conversation_id=conversation.id,
            root_turn_id=root_turn.id,
            provider_trajectory_ref="provider-private-history-152",
            continuation_status=TrajectoryContinuationStatus.RESUMABLE,
        ),
    )
    return context, investigations, investigation, scope, trajectory, conversation, evidence


def _retention():
    return InvestigationConversationRetention(PriceResearchAdmittedStateAdapter())


def test_delete_preserves_open_investigation_with_deterministic_fallback(database):
    db = database()
    workspace_id = "ws-152-fallback"
    (
        context,
        investigations,
        investigation,
        scope,
        trajectory,
        conversation,
        evidence,
    ) = _seed_open_investigation(db, workspace_id)
    conversations = ConversationCases(
        WorkspaceCoreService(),
        PermitAllAuthorizationPolicy(),
        _retention(),
    )

    result = conversations.delete(db, context, workspace_id, conversation.id)

    assert result["deleted_conversation_id"] == conversation.id
    assert investigations.get(db, context, workspace_id, investigation.id) is not None
    assert [item.id for item in investigations.list_scopes(db, context, workspace_id, investigation.id)] == [
        scope.id
    ]
    checkpoints = investigations.list_checkpoints(db, context, workspace_id, investigation.id)
    assert len(checkpoints) == 1
    fallback = checkpoints[0]
    assert fallback.reason == "conversation_deletion"
    assert fallback.state.current_scope_snapshot_id == scope.id
    assert fallback.state.current_candidate_ids == (1521,)
    assert fallback.state.admitted_evidence_refs == ("price-observation-152",)
    assert fallback.state.important_source_refs == ("pncp:152",)
    assert any("provider" in limitation.lower() for limitation in fallback.state.limitations)

    trajectories = investigations.list_trajectories(db, context, workspace_id, investigation.id)
    assert len(trajectories) == 1
    retained = trajectories[0]
    assert retained.id == trajectory.id
    assert retained.conversation_id is None
    assert retained.root_turn_id is None
    assert retained.continuation_status is TrajectoryContinuationStatus.CHECKPOINT_ONLY
    assert "provider" in (retained.replacement_reason or "").lower()

    assert db.query(ResearchReferentialRevision).filter_by(workspace_id=workspace_id).count() == 1
    assert db.query(WorkspaceCandidate).filter_by(workspace_id=workspace_id).count() == 1
    assert db.query(PriceObservation).filter_by(id=evidence.id).one().unit_price == 5000.0


def test_delete_retention_keeps_candidate_free_finding_refs(database):
    db = database()
    workspace_id = "ws-152-candidate-free-finding"
    context, investigations, _investigation, _scope, _trajectory, conversation, evidence = (
        _seed_open_investigation(db, workspace_id)
    )
    candidate_free = investigations.start(
        db,
        context,
        InvestigationStartRequest(
            workspace_id=workspace_id,
            mission="Preservar uma conclusão transversal sem candidato",
            origin=InvestigationOrigin.USER_CHAT,
            primary_capability="pesquisa_precos",
            summary_line="Conclusão transversal",
        ),
    )
    db.add(
        PriceResearchFinding(
            id="finding-152-candidate-free",
            workspace_id=workspace_id,
            investigation_id=candidate_free.id,
            referential_revision="rev-1",
            claim_text="A evidência transversal foi verificada.",
            evidence_refs_json=json.dumps([evidence.id]),
            assessment_refs_json="[]",
            admission_operation_id="finding-admission-152-candidate-free",
            created_by="system:test",
        )
    )
    db.commit()
    investigations.link_trajectory(
        db,
        context,
        LinkInvestigationTrajectoryRequest(
            workspace_id=workspace_id,
            investigation_id=candidate_free.id,
            trajectory_id="trajectory-152-candidate-free",
            purpose="investigate",
            conversation_id=conversation.id,
            root_turn_id="turn-152-root",
            continuation_status=TrajectoryContinuationStatus.RESUMABLE,
        ),
    )
    conversations = ConversationCases(
        WorkspaceCoreService(),
        PermitAllAuthorizationPolicy(),
        _retention(),
    )

    conversations.delete(db, context, workspace_id, conversation.id)

    fallback = investigations.list_checkpoints(
        db, context, workspace_id, candidate_free.id
    )[0]
    assert fallback.state.current_candidate_ids == ()
    assert fallback.state.admitted_evidence_refs == (evidence.id,)
    assert fallback.state.admitted_finding_refs == ("finding-152-candidate-free",)

    evidence_service = PriceEvidenceService()

    class _ProjectionAdapter:
        def list_observations(self, active_db, _context, active_workspace_id, *, candidate_id=None):
            query = active_db.query(PriceObservation).filter_by(
                workspace_id=active_workspace_id
            )
            if candidate_id is not None:
                query = query.filter_by(candidate_id=candidate_id)
            return [evidence_service.observation_payload(row) for row in query.all()]

        def list_findings(
            self,
            active_db,
            _context,
            active_workspace_id,
            *,
            investigation_id=None,
            referential_revision=None,
            scope_snapshot_id=None,
        ):
            query = active_db.query(PriceResearchFinding).filter_by(
                workspace_id=active_workspace_id
            )
            if investigation_id is not None:
                query = query.filter_by(investigation_id=investigation_id)
            if referential_revision is not None:
                query = query.filter_by(referential_revision=referential_revision)
            if scope_snapshot_id is not None:
                query = query.filter_by(scope_snapshot_id=scope_snapshot_id)
            return [evidence_service.finding_payload(row) for row in query.all()]

    artifact = InvestigationProjectionService(
        PermitAllAuthorizationPolicy(),
        price_research=_ProjectionAdapter(),
    ).research_artifact(
        db,
        context,
        workspace_id=workspace_id,
        investigation_id=candidate_free.id,
    )
    assert [item["id"] for item in artifact["admitted_evidence"]] == [evidence.id]
    assert artifact["conclusions"] == [
        {
            "text": "A evidência transversal foi verificada.",
            "candidate_id": None,
            "evidence_ids": [evidence.id],
        }
    ]


@pytest.mark.parametrize("primary_capability", ["benchmarking", "ad_hoc"])
def test_delete_fallback_does_not_project_price_evidence_for_conversational_only_capability(
    database, primary_capability
):
    db = database()
    workspace_id = f"ws-152-{primary_capability}-evidence"
    (
        context,
        investigations,
        investigation,
        _,
        _,
        conversation,
        _,
    ) = _seed_open_investigation(
        db,
        workspace_id,
        primary_capability=primary_capability,
    )
    conversations = ConversationCases(
        WorkspaceCoreService(),
        PermitAllAuthorizationPolicy(),
        _retention(),
    )

    conversations.delete(db, context, workspace_id, conversation.id)

    fallback = investigations.list_checkpoints(
        db, context, workspace_id, investigation.id
    )[0]
    assert fallback.state.admitted_evidence_refs == ()
    assert fallback.state.important_source_refs == ()


def test_delete_reuses_latest_sufficient_semantic_checkpoint(database):
    db = database()
    workspace_id = "ws-152-existing-checkpoint"
    (
        context,
        investigations,
        investigation,
        scope,
        _,
        conversation,
        _,
    ) = _seed_open_investigation(db, workspace_id)
    original = investigations.checkpoint(
        db,
        context,
        CreateInvestigationCheckpointRequest(
            workspace_id=workspace_id,
            investigation_id=investigation.id,
            reason="handoff",
            state=CheckpointState(
                current_scope_snapshot_id=scope.id,
                current_candidate_ids=(1521,),
                progress=("Edital principal verificado",),
                important_source_refs=("pncp:152",),
                admitted_evidence_refs=("price-observation-152",),
                next_steps=("Verificar qualificação técnica",),
            ),
            trajectory_id="trajectory-152-origin",
            conversation_id=conversation.id,
            turn_id="turn-152-root",
        ),
    )
    conversations = ConversationCases(
        WorkspaceCoreService(),
        PermitAllAuthorizationPolicy(),
        _retention(),
    )

    conversations.delete(db, context, workspace_id, conversation.id)

    checkpoints = investigations.list_checkpoints(db, context, workspace_id, investigation.id)
    assert [checkpoint.id for checkpoint in checkpoints] == [original.id]
    assert checkpoints[0].state.progress == ("Edital principal verificado",)
    assert checkpoints[0].state.admitted_evidence_refs == ("price-observation-152",)
    assert checkpoints[0].conversation_id is None
    assert checkpoints[0].turn_id is None


def test_delete_refreshes_checkpoint_when_safe_activity_advanced_after_it(database):
    db = database()
    workspace_id = "ws-152-stale-checkpoint"
    (
        context,
        investigations,
        investigation,
        scope,
        _,
        conversation,
        _,
    ) = _seed_open_investigation(db, workspace_id)
    original = investigations.checkpoint(
        db,
        context,
        CreateInvestigationCheckpointRequest(
            workspace_id=workspace_id,
            investigation_id=investigation.id,
            reason="handoff",
            state=CheckpointState(
                current_scope_snapshot_id=scope.id,
                current_candidate_ids=(1521,),
                progress=("Edital localizado",),
                admitted_evidence_refs=("price-observation-152",),
                important_source_refs=("pncp:152",),
            ),
            trajectory_id="trajectory-152-origin",
            conversation_id=conversation.id,
            turn_id="turn-152-root",
        ),
    )
    checkpoint_row = db.query(InvestigationCheckpointRow).filter_by(id=original.id).one()
    checkpoint_row.created_at = datetime(2026, 9, 13, 12, 0, tzinfo=timezone.utc)
    db.add(
        WorkspaceTurnActivity(
            workspace_id=workspace_id,
            conversation_id=conversation.id,
            turn_id="turn-152-root",
            sequence=1,
            step_id="progress:after-checkpoint",
            event_type="progress",
            status="completed",
            summary="Qualificação técnica localizada no termo de referência.",
            metadata_json="{}",
            created_at=datetime(2026, 9, 13, 13, 0, tzinfo=timezone.utc),
        )
    )
    db.commit()
    conversations = ConversationCases(
        WorkspaceCoreService(),
        PermitAllAuthorizationPolicy(),
        _retention(),
    )

    conversations.delete(db, context, workspace_id, conversation.id)

    checkpoints = investigations.list_checkpoints(db, context, workspace_id, investigation.id)
    assert len(checkpoints) == 2
    refreshed = checkpoints[-1]
    assert refreshed.reason == "conversation_deletion"
    assert refreshed.state.progress == (
        "Edital localizado",
        "Qualificação técnica localizada no termo de referência.",
    )


def test_delete_sanitizes_legacy_checkpoint_before_creating_continuation(database):
    db = database()
    workspace_id = "ws-152-legacy-sensitive-checkpoint"
    (
        context,
        investigations,
        investigation,
        scope,
        _,
        conversation,
        _,
    ) = _seed_open_investigation(db, workspace_id)
    original = investigations.checkpoint(
        db,
        context,
        CreateInvestigationCheckpointRequest(
            workspace_id=workspace_id,
            investigation_id=investigation.id,
            reason="handoff",
            state=CheckpointState(
                current_scope_snapshot_id=scope.id,
                current_candidate_ids=(1521,),
                progress=("Edital localizado",),
                admitted_evidence_refs=("price-observation-152",),
                important_source_refs=("pncp:152",),
            ),
            trajectory_id="trajectory-152-origin",
            conversation_id=conversation.id,
            turn_id="turn-152-root",
        ),
    )
    row = db.query(InvestigationCheckpointRow).filter_by(id=original.id).one()
    row.created_at = datetime(2026, 9, 13, 12, 0, tzinfo=timezone.utc)
    row.payload_json = json.dumps(
        {
            "mission": investigation.mission,
            "state": {
                "current_scope_snapshot_id": scope.id,
                "current_candidate_ids": [1521],
                "progress": ["Contexto antes api_key=legacy-secret e depois."],
                "admitted_evidence_refs": ["price-observation-152"],
                "important_source_refs": ["pncp:152"],
                "decisions": [{"credential": "legacy-credential"}],
            },
        },
        ensure_ascii=False,
        sort_keys=True,
    )
    db.add(
        WorkspaceTurnActivity(
            workspace_id=workspace_id,
            conversation_id=conversation.id,
            turn_id="turn-152-root",
            sequence=1,
            step_id="progress:after-legacy-checkpoint",
            event_type="progress",
            status="completed",
            summary="Qualificação técnica localizada.",
            metadata_json="{}",
            created_at=datetime(2026, 9, 13, 13, 0, tzinfo=timezone.utc),
        )
    )
    db.commit()

    ConversationCases(
        WorkspaceCoreService(),
        PermitAllAuthorizationPolicy(),
        _retention(),
    ).delete(db, context, workspace_id, conversation.id)

    refreshed = investigations.list_checkpoints(
        db, context, workspace_id, investigation.id
    )[-1]
    serialized = db.query(InvestigationCheckpointRow).filter_by(id=refreshed.id).one().payload_json
    assert refreshed.reason == "conversation_deletion"
    assert refreshed.state.progress[0] == "Contexto antes [redigido] e depois."
    assert "Qualificação técnica localizada." in refreshed.state.progress
    assert "legacy-secret" not in serialized
    assert "legacy-credential" not in serialized


def test_invalid_existing_checkpoint_falls_back_to_canonical_state(database):
    db = database()
    workspace_id = "ws-152-invalid-checkpoint"
    (
        context,
        investigations,
        investigation,
        scope,
        _,
        conversation,
        _,
    ) = _seed_open_investigation(db, workspace_id)
    original = investigations.checkpoint(
        db,
        context,
        CreateInvestigationCheckpointRequest(
            workspace_id=workspace_id,
            investigation_id=investigation.id,
            reason="handoff",
            state=CheckpointState(
                current_scope_snapshot_id=scope.id,
                current_candidate_ids=(1521,),
            ),
            trajectory_id="trajectory-152-origin",
            conversation_id=conversation.id,
            turn_id="turn-152-root",
        ),
    )
    row = db.query(InvestigationCheckpointRow).filter_by(id=original.id).one()
    row.payload_json = "not-json"
    db.commit()
    conversations = ConversationCases(
        WorkspaceCoreService(),
        PermitAllAuthorizationPolicy(),
        _retention(),
    )

    conversations.delete(db, context, workspace_id, conversation.id)

    checkpoints = db.query(InvestigationCheckpointRow).filter_by(
        workspace_id=workspace_id,
        investigation_id=investigation.id,
    ).order_by(InvestigationCheckpointRow.sequence.asc()).all()
    assert len(checkpoints) == 2
    fallback = checkpoints[1]
    payload = json.loads(fallback.payload_json)
    assert fallback.reason == "conversation_deletion"
    assert payload["state"]["current_scope_snapshot_id"] == scope.id
    assert payload["state"]["current_candidate_ids"] == [1521]


def test_retention_failure_rolls_back_and_keeps_provider_storage(database, tmp_path):
    db = database()
    workspace_id = "ws-152-atomic"
    db.add(
        Workspace(
            id=workspace_id,
            descricao_necessidade="Teste de atomicidade",
            criterios_json="{}",
        )
    )
    storage = tmp_path / "provider-storage-152"
    storage.mkdir()
    marker = storage / "trajectory.json"
    marker.write_text("provider history", encoding="utf-8")
    conversation = WorkspaceConversation(
        id="conversation-152-atomic",
        workspace_id=workspace_id,
        title="Original",
        sdk_storage_path=str(storage),
    )
    db.add(conversation)
    db.commit()

    class FailingRetention:
        def preserve_before_delete(self, db, context, workspace_id, conversation_id):
            row = db.query(WorkspaceConversation).filter_by(id=conversation_id).one()
            row.title = "should rollback"
            db.flush()
            raise ValueError("continuidade não pode ser preservada")

    cases = ConversationCases(
        WorkspaceCoreService(),
        PermitAllAuthorizationPolicy(),
        FailingRetention(),
    )
    context = ExecutionContext.system(workspace_id, subject="test-152")

    with pytest.raises(ValueError, match="continuidade não pode ser preservada"):
        cases.delete(db, context, workspace_id, conversation.id)

    retained = db.query(WorkspaceConversation).filter_by(id=conversation.id).one()
    assert retained.title == "Original"
    assert marker.read_text(encoding="utf-8") == "provider history"


def test_inconsistent_canonical_scope_aborts_real_retention_atomically(database):
    db = database()
    workspace_id = "ws-152-invalid-scope"
    (
        context,
        investigations,
        investigation,
        scope,
        trajectory,
        conversation,
        _,
    ) = _seed_open_investigation(db, workspace_id)
    scope_row = db.query(InvestigationScopeSnapshotRow).filter_by(id=scope.id).one()
    scope_row.population_count = 2
    db.commit()
    cases = ConversationCases(
        WorkspaceCoreService(),
        PermitAllAuthorizationPolicy(),
        _retention(),
    )

    with pytest.raises(ValueError, match="Scope snapshot inconsistente"):
        cases.delete(db, context, workspace_id, conversation.id)

    assert db.query(WorkspaceConversation).filter_by(id=conversation.id).one_or_none() is not None
    assert investigations.list_checkpoints(db, context, workspace_id, investigation.id) == []
    retained = investigations.list_trajectories(db, context, workspace_id, investigation.id)[0]
    assert retained.id == trajectory.id
    assert retained.conversation_id == conversation.id
    assert retained.continuation_status is TrajectoryContinuationStatus.RESUMABLE


def test_active_lease_rejects_delete_before_retention_preflight(database):
    db = database()
    workspace_id = "ws-152-lease"
    db.add(
        Workspace(
            id=workspace_id,
            descricao_necessidade="Teste lease",
            criterios_json="{}",
        )
    )
    conversation = WorkspaceConversation(
        id="conversation-152-lease",
        workspace_id=workspace_id,
        title="Ativa",
    )
    db.add(conversation)
    db.commit()
    service = WorkspaceCoreService()
    assert service.acquire_conversation_lease(
        db, workspace_id, "lease-owner-152", conversation.id
    )

    class SpyRetention:
        called = False

        def preserve_before_delete(self, db, context, workspace_id, conversation_id):
            self.called = True

    retention = SpyRetention()
    cases = ConversationCases(service, PermitAllAuthorizationPolicy(), retention)
    context = ExecutionContext.system(workspace_id, subject="test-152")

    with pytest.raises(ValueError, match="turno ativo"):
        cases.delete(db, context, workspace_id, conversation.id)

    assert retention.called is False
    assert db.query(WorkspaceConversation).filter_by(id=conversation.id).one_or_none() is not None


def test_wrong_workspace_is_rejected_before_retention_preflight(database):
    db = database()
    workspace_id = "ws-152-auth"
    db.add(
        Workspace(
            id=workspace_id,
            descricao_necessidade="Teste escopo",
            criterios_json="{}",
        )
    )
    conversation = WorkspaceConversation(
        id="conversation-152-auth",
        workspace_id=workspace_id,
        title="Escopo",
    )
    db.add(conversation)
    db.commit()

    class SpyRetention:
        called = False

        def preserve_before_delete(self, db, context, workspace_id, conversation_id):
            self.called = True

    retention = SpyRetention()
    cases = ConversationCases(
        WorkspaceCoreService(), PermitAllAuthorizationPolicy(), retention
    )
    wrong_context = ExecutionContext.system("another-workspace", subject="test-152")

    with pytest.raises(ValueError, match="ExecutionContext"):
        cases.delete(db, wrong_context, workspace_id, conversation.id)

    assert retention.called is False
    assert db.query(WorkspaceConversation).filter_by(id=conversation.id).one_or_none() is not None


def test_preserved_checkpoint_allows_honest_linked_successor_later(database):
    db = database()
    workspace_id = "ws-152-successor"
    (
        context,
        investigations,
        investigation,
        _,
        predecessor,
        conversation,
        _,
    ) = _seed_open_investigation(db, workspace_id)
    conversations = ConversationCases(
        WorkspaceCoreService(),
        PermitAllAuthorizationPolicy(),
        _retention(),
    )
    conversations.delete(db, context, workspace_id, conversation.id)
    checkpoint = investigations.list_checkpoints(db, context, workspace_id, investigation.id)[0]

    successor_conversation = WorkspaceConversation(
        id="conversation-152-successor",
        workspace_id=workspace_id,
        title="Continuação",
    )
    successor_turn = WorkspaceTurn(
        id="turn-152-successor",
        workspace_id=workspace_id,
        conversation_id=successor_conversation.id,
        outcome_status="running",
    )
    db.add_all([successor_conversation, successor_turn])
    db.commit()
    successor = investigations.link_trajectory(
        db,
        context,
        LinkInvestigationTrajectoryRequest(
            workspace_id=workspace_id,
            investigation_id=investigation.id,
            trajectory_id="trajectory-152-successor",
            purpose="continue_from_checkpoint",
            conversation_id=successor_conversation.id,
            root_turn_id=successor_turn.id,
            predecessor_trajectory_id=predecessor.id,
            replacement_reason="continue after provider history loss",
        ),
    )

    trajectories = investigations.list_trajectories(db, context, workspace_id, investigation.id)
    retained_predecessor = next(item for item in trajectories if item.id == predecessor.id)
    assert checkpoint.reason == "conversation_deletion"
    assert retained_predecessor.continuation_status is TrajectoryContinuationStatus.CHECKPOINT_ONLY
    assert "provider" in (retained_predecessor.replacement_reason or "").lower()
    assert retained_predecessor.successor_trajectory_id == successor.id
    assert successor.predecessor_trajectory_id == predecessor.id
    assert successor.conversation_id == successor_conversation.id


def test_workspace_core_has_no_investigation_imports():
    module_root = Path(__file__).resolve().parents[1] / "app" / "workspace_core"
    offenders = []
    for source in module_root.glob("*.py"):
        text = source.read_text(encoding="utf-8")
        if "app.investigation" in text or "..investigation" in text:
            offenders.append(source.name)
    assert offenders == []


def test_conversation_cases_requires_retention_port():
    with pytest.raises(TypeError):
        ConversationCases(WorkspaceCoreService(), PermitAllAuthorizationPolicy())


def test_investigation_retention_does_not_import_price_research_models():
    source = (
        Path(__file__).resolve().parents[1]
        / "app"
        / "investigation"
        / "retention.py"
    ).read_text(encoding="utf-8")
    assert "price_evidence_models" not in source
    assert "PriceObservation" not in source


def test_delete_native_checkpoint_only_trajectory_preserves_semantic_state(database, monkeypatch):
    from app.investigation.persistence import InvestigationTrajectoryRow

    db = database()
    workspace_id = "ws-152-native"
    context, cases, investigation, scope, trajectory, conversation, evidence = _seed_open_investigation(db, workspace_id)
    row = db.get(InvestigationTrajectoryRow, trajectory.id)
    row.root_turn_id = row.child_turn_id = None
    row.continuation_status = TrajectoryContinuationStatus.CHECKPOINT_ONLY.value
    db.commit()
    cases.checkpoint(db, context, CreateInvestigationCheckpointRequest(
        workspace_id=workspace_id, investigation_id=investigation.id,
        trajectory_id=trajectory.id, conversation_id=conversation.id,
        reason="trajectory_boundary", state=CheckpointState(
            current_scope_snapshot_id=scope.id, current_candidate_ids=(1521,),
            progress=("Edital localizado",), next_steps=("Verificar garantia",),
        ),
    ))
    retention = _retention()
    def forbidden(*args, **kwargs):
        pytest.fail("native retention must not read generic turn activity")
    monkeypatch.setattr(retention._workspace_reads, "activity_summaries", forbidden)
    ConversationCases(WorkspaceCoreService(), PermitAllAuthorizationPolicy(), retention).delete(db, context, workspace_id, conversation.id)
    checkpoints = cases.list_checkpoints(db, context, workspace_id, investigation.id)
    assert checkpoints[-1].state.progress == ("Edital localizado",)
    assert checkpoints[-1].state.next_steps == ("Verificar garantia",)
    assert checkpoints[-1].state.admitted_evidence_refs == (evidence.id,)
    assert checkpoints[-1].conversation_id is None
    retained = cases.list_trajectories(db, context, workspace_id, investigation.id)[0]
    assert retained.continuation_status is TrajectoryContinuationStatus.CHECKPOINT_ONLY
    assert retained.conversation_id is None
