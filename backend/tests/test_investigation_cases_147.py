from __future__ import annotations

from datetime import datetime, timezone

import pytest
from sqlalchemy import create_engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from app.db.models import Base
from app.db.workspace_models import (
    ResearchReferentialRevision,
    Workspace,
    WorkspaceCandidate,
    WorkspaceConversation,
    WorkspaceTurn,
)
from app.investigation import (
    CaptureInvestigationScopeRequest,
    CheckpointState,
    CreateInvestigationCheckpointRequest,
    InvestigationCases,
    InvestigationFinishRequest,
    InvestigationLifecycleStatus,
    InvestigationOrigin,
    InvestigationStartRequest,
    InvestigationSynthesisClaim,
    LinkInvestigationCandidatesRequest,
    LinkInvestigationTrajectoryRequest,
    ScopeAcquisitionProvenance,
    TrajectoryContinuationStatus,
)
from app.investigation.persistence import WorkspaceInvestigation
from app.workspace_core import ExecutionContext, PermitAllAuthorizationPolicy


@pytest.fixture()
def database(tmp_path):
    engine = create_engine(
        f"sqlite:///{(tmp_path / 'investigation-147.db').as_posix()}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(bind=engine)
    factory = sessionmaker(bind=engine)
    try:
        yield factory
    finally:
        Base.metadata.drop_all(bind=engine)


def _seed_workspace(db, workspace_id: str, *, revision_id: str = "rev-1") -> None:
    db.add(
        Workspace(
            id=workspace_id,
            descricao_necessidade="Aquisição de notebooks",
            criterios_json='{"objeto": "notebook"}',
            active_referential_revision=revision_id,
            modo_operacao="pesquisa_precos",
        )
    )
    db.add(
        ResearchReferentialRevision(
            workspace_id=workspace_id,
            revision_id=revision_id,
            sequence=1,
            descricao_necessidade="Aquisição de notebooks",
            criterios_json='{"objeto": "notebook"}',
            confirmed_by="system:test",
            confirmed_at=datetime.now(timezone.utc),
        )
    )
    db.commit()


def test_candidate_free_investigation_binds_active_revision_and_is_readable(database):
    db = database()
    _seed_workspace(db, "ws-147")
    cases = InvestigationCases(PermitAllAuthorizationPolicy())
    context = ExecutionContext.system("ws-147", subject="test-147")

    created = cases.start(
        db,
        context,
        InvestigationStartRequest(
            workspace_id="ws-147",
            mission="Verificar a interpretação jurídica aplicável",
            origin=InvestigationOrigin.USER_CHAT,
            primary_capability="pesquisa_precos",
            summary_line="Interpretação jurídica",
        ),
    )

    assert created.workspace_id == "ws-147"
    assert created.referential_revision == "rev-1"
    assert created.mission == "Verificar a interpretação jurídica aplicável"
    assert created.status == "open"
    assert created.candidate_ids == ()

    loaded = cases.get(db, context, "ws-147", created.id)
    assert loaded == created
    listed = cases.list_for_workspace(db, context, "ws-147")
    assert [item.id for item in listed] == [created.id]


def test_investigation_candidate_links_are_deduplicated_navigation_metadata(database):
    db = database()
    _seed_workspace(db, "ws-147-candidates")
    db.add_all(
        [
            WorkspaceCandidate(
                id=1471,
                workspace_id="ws-147-candidates",
                numero_controle_pncp="pncp-147-1",
            ),
            WorkspaceCandidate(
                id=1472,
                workspace_id="ws-147-candidates",
                numero_controle_pncp="pncp-147-2",
            ),
        ]
    )
    db.commit()
    cases = InvestigationCases(PermitAllAuthorizationPolicy())
    context = ExecutionContext.system("ws-147-candidates", subject="test-147")

    created = cases.start(
        db,
        context,
        InvestigationStartRequest(
            workspace_id="ws-147-candidates",
            mission="Comparar práticas dos candidatos",
            origin=InvestigationOrigin.CANDIDATE_ACTION,
            primary_capability="pesquisa_precos",
            summary_line="Comparação de práticas",
            candidate_ids=(1472, 1471, 1472),
        ),
    )

    assert created.candidate_ids == (1471, 1472)
    assert cases.get(db, context, "ws-147-candidates", created.id).candidate_ids == (
        1471,
        1472,
    )


def test_candidate_free_investigation_can_accumulate_candidate_links_without_scope_snapshot(database):
    db = database()
    _seed_workspace(db, "ws-147-link-candidates")
    db.add_all(
        [
            WorkspaceCandidate(
                id=1473,
                workspace_id="ws-147-link-candidates",
                numero_controle_pncp="pncp-147-3",
            ),
            WorkspaceCandidate(
                id=1474,
                workspace_id="ws-147-link-candidates",
                numero_controle_pncp="pncp-147-4",
            ),
        ]
    )
    db.commit()
    cases = InvestigationCases(PermitAllAuthorizationPolicy())
    context = ExecutionContext.system("ws-147-link-candidates", subject="test-147")
    investigation = cases.start(
        db,
        context,
        InvestigationStartRequest(
            workspace_id="ws-147-link-candidates",
            mission="Investigar dúvida ad-hoc",
            origin=InvestigationOrigin.USER_CHAT,
            primary_capability="pesquisa_precos",
            summary_line="Dúvida ad-hoc",
        ),
    )

    first = cases.link_candidates(
        db,
        context,
        LinkInvestigationCandidatesRequest(
            workspace_id="ws-147-link-candidates",
            investigation_id=investigation.id,
            candidate_ids=(1473,),
        ),
    )
    accumulated = cases.link_candidates(
        db,
        context,
        LinkInvestigationCandidatesRequest(
            workspace_id="ws-147-link-candidates",
            investigation_id=investigation.id,
            candidate_ids=(1474, 1473),
        ),
    )

    assert first.candidate_ids == (1473,)
    assert accumulated.candidate_ids == (1473, 1474)
    assert cases.list_scopes(
        db, context, "ws-147-link-candidates", investigation.id
    ) == []


def test_scope_snapshots_are_immutable_reconstructible_and_skip_duplicate_only_versions(database):
    db = database()
    _seed_workspace(db, "ws-147-scope")
    db.add_all(
        [
            WorkspaceCandidate(
                id=1481,
                workspace_id="ws-147-scope",
                numero_controle_pncp="pncp-148-1",
            ),
            WorkspaceCandidate(
                id=1482,
                workspace_id="ws-147-scope",
                numero_controle_pncp="pncp-148-2",
            ),
        ]
    )
    db.commit()
    cases = InvestigationCases(PermitAllAuthorizationPolicy())
    context = ExecutionContext.system("ws-147-scope", subject="test-147")
    investigation = cases.start(
        db,
        context,
        InvestigationStartRequest(
            workspace_id="ws-147-scope",
            mission="Sintetizar requisitos na população conhecida",
            origin=InvestigationOrigin.MAESTRO_AUTONOMOUS,
            primary_capability="pesquisa_precos",
            summary_line="Síntese da população",
        ),
    )

    first = cases.capture_scope(
        db,
        context,
        CaptureInvestigationScopeRequest(
            workspace_id="ws-147-scope",
            investigation_id=investigation.id,
            candidate_ids=(1481,),
            reason="initial_scope",
            trigger_ref="turn-1",
            acquisition=ScopeAcquisitionProvenance(
                query="notebook",
                page_descriptor="limit=1",
                returned_count=1,
                duplicate_count=0,
                new_count=1,
            ),
        ),
    )
    second = cases.capture_scope(
        db,
        context,
        CaptureInvestigationScopeRequest(
            workspace_id="ws-147-scope",
            investigation_id=investigation.id,
            candidate_ids=(1482, 1481, 1482),
            reason="pagination_expansion",
            trigger_ref="turn-2",
            acquisition=ScopeAcquisitionProvenance(
                query="notebook",
                page_descriptor="limit=2",
                returned_count=2,
                duplicate_count=1,
                new_count=1,
            ),
        ),
    )
    duplicate_only = cases.capture_scope(
        db,
        context,
        CaptureInvestigationScopeRequest(
            workspace_id="ws-147-scope",
            investigation_id=investigation.id,
            candidate_ids=(1481, 1482),
            reason="pagination_expansion",
            trigger_ref="turn-3",
            acquisition=ScopeAcquisitionProvenance(
                query="notebook",
                page_descriptor="limit=2-repeat",
                returned_count=2,
                duplicate_count=2,
                new_count=0,
            ),
        ),
    )
    refreshed = cases.capture_scope(
        db,
        context,
        CaptureInvestigationScopeRequest(
            workspace_id="ws-147-scope",
            investigation_id=investigation.id,
            candidate_ids=(1481, 1482),
            reason="refreshed_synthesis",
            trigger_ref="turn-4",
        ),
    )

    db.add(
        WorkspaceCandidate(
            id=1483,
            workspace_id="ws-147-scope",
            numero_controle_pncp="pncp-148-3",
        )
    )
    db.commit()

    assert first.sequence == 1
    assert first.candidate_ids == (1481,)
    assert first.canonical_candidate_keys == ("pncp-148-1",)
    assert second.sequence == 2
    assert second.previous_snapshot_id == first.id
    assert second.candidate_ids == (1481, 1482)
    assert second.referential_revision == "rev-1"
    assert duplicate_only.id == second.id
    assert duplicate_only.sequence == 2
    assert refreshed.id != second.id
    assert refreshed.sequence == 3
    assert refreshed.previous_snapshot_id == second.id

    historical = cases.list_scopes(db, context, "ws-147-scope", investigation.id)
    assert [scope.candidate_ids for scope in historical] == [
        (1481,),
        (1481, 1482),
        (1481, 1482),
    ]
    assert [scope.population_count for scope in historical] == [1, 2, 2]


def test_semantic_checkpoints_are_versioned_immutable_continuation_state(database):
    db = database()
    _seed_workspace(db, "ws-147-checkpoint")
    cases = InvestigationCases(PermitAllAuthorizationPolicy())
    context = ExecutionContext.system("ws-147-checkpoint", subject="test-147")
    investigation = cases.start(
        db,
        context,
        InvestigationStartRequest(
            workspace_id="ws-147-checkpoint",
            mission="Verificar garantia e qualificação técnica",
            origin=InvestigationOrigin.USER_CHAT,
            primary_capability="pesquisa_precos",
            summary_line="Garantia e qualificação",
        ),
    )

    first = cases.checkpoint(
        db,
        context,
        CreateInvestigationCheckpointRequest(
            workspace_id="ws-147-checkpoint",
            investigation_id=investigation.id,
            reason="handoff",
            state=CheckpointState(
                current_scope_snapshot_id=None,
                scope_changes=("Ainda sem população candidata explícita",),
                progress=("Edital principal localizado",),
                decisions=("Priorizar fonte oficial",),
                constraints=("Não inferir requisito ausente",),
                attempted_paths=("Busca por resumo sem evidência suficiente",),
                open_hypotheses=("Hipótese não verificada: pode haver exigência no TR",),
                open_questions=("Qual é o prazo exato da garantia?",),
                important_source_refs=("document:edital-1",),
                admitted_evidence_refs=("price-observation:17",),
                next_steps=("Ler o TR",),
                limitations=("TR ainda não lido",),
            ),
        ),
    )
    second = cases.checkpoint(
        db,
        context,
        CreateInvestigationCheckpointRequest(
            workspace_id="ws-147-checkpoint",
            investigation_id=investigation.id,
            reason="explicit_user_request",
            state=CheckpointState(
                current_scope_snapshot_id=None,
                progress=("TR localizado",),
                next_steps=("Conferir qualificação técnica",),
            ),
        ),
    )

    assert first.sequence == 1
    assert first.schema_version == 1
    assert first.mission == investigation.mission
    assert first.state.open_hypotheses == (
        "Hipótese não verificada: pode haver exigência no TR",
    )
    assert not hasattr(first.state, "chain_of_thought")
    assert not hasattr(first.state, "provider_transcript")
    assert second.sequence == 2
    assert second.id != first.id
    assert first.state.progress == ("Edital principal localizado",)

    persisted = cases.list_checkpoints(
        db, context, "ws-147-checkpoint", investigation.id
    )
    assert [checkpoint.sequence for checkpoint in persisted] == [1, 2]
    assert persisted[0] == first


def test_checkpoint_claim_requires_capability_finding_projection_ref(database):
    db = database()
    _seed_workspace(db, "ws-147-claim-owner")
    cases = InvestigationCases(PermitAllAuthorizationPolicy())
    context = ExecutionContext.system("ws-147-claim-owner", subject="test-147")
    investigation = cases.start(
        db,
        context,
        InvestigationStartRequest(
            workspace_id="ws-147-claim-owner",
            mission="Exigir Finding para conclusão canônica",
            origin=InvestigationOrigin.USER_CHAT,
            primary_capability="pesquisa_precos",
            summary_line="Ownership do Finding",
        ),
    )

    with pytest.raises(ValueError, match="Finding canônico admitido"):
        cases.checkpoint(
            db,
            context,
            CreateInvestigationCheckpointRequest(
                workspace_id="ws-147-claim-owner",
                investigation_id=investigation.id,
                reason="invalid_claim_without_owner",
                state=CheckpointState(
                    admitted_evidence_refs=("observation-147",),
                    synthesis_claims=(
                        InvestigationSynthesisClaim(
                            text="Conclusão sem Finding proprietário.",
                            evidence_refs=("observation-147",),
                        ),
                    ),
                ),
            ),
        )


def test_checkpoint_preserves_focused_candidate_scope_without_population_snapshot(database):
    db = database()
    _seed_workspace(db, "ws-147-checkpoint-focus")
    db.add(
        WorkspaceCandidate(
            id=1492,
            workspace_id="ws-147-checkpoint-focus",
            numero_controle_pncp="pncp-149-2",
        )
    )
    db.commit()
    cases = InvestigationCases(PermitAllAuthorizationPolicy())
    context = ExecutionContext.system("ws-147-checkpoint-focus", subject="test-147")
    investigation = cases.start(
        db,
        context,
        InvestigationStartRequest(
            workspace_id="ws-147-checkpoint-focus",
            mission="Investigar garantia do candidato",
            origin=InvestigationOrigin.CANDIDATE_ACTION,
            primary_capability="pesquisa_precos",
            summary_line="Garantia do candidato",
            candidate_ids=(1492,),
        ),
    )

    checkpoint = cases.checkpoint(
        db,
        context,
        CreateInvestigationCheckpointRequest(
            workspace_id="ws-147-checkpoint-focus",
            investigation_id=investigation.id,
            reason="handoff",
            state=CheckpointState(
                current_candidate_ids=(1492,),
                progress=("Edital localizado",),
            ),
        ),
    )

    assert checkpoint.state.current_scope_snapshot_id is None
    assert checkpoint.state.current_candidate_ids == (1492,)
    persisted = cases.list_checkpoints(
        db, context, "ws-147-checkpoint-focus", investigation.id
    )
    assert persisted[0].state.current_candidate_ids == (1492,)


def test_checkpoint_runtime_references_must_belong_to_the_same_conversation(database):
    db = database()
    _seed_workspace(db, "ws-147-checkpoint-refs")
    db.add_all(
        [
            WorkspaceConversation(
                id="checkpoint-conversation-a",
                workspace_id="ws-147-checkpoint-refs",
                title="Conversa A",
            ),
            WorkspaceConversation(
                id="checkpoint-conversation-b",
                workspace_id="ws-147-checkpoint-refs",
                title="Conversa B",
            ),
        ]
    )
    db.add(
        WorkspaceTurn(
            id="checkpoint-turn-b",
            workspace_id="ws-147-checkpoint-refs",
            conversation_id="checkpoint-conversation-b",
            outcome_status="completed",
        )
    )
    db.commit()
    cases = InvestigationCases(PermitAllAuthorizationPolicy())
    context = ExecutionContext.system("ws-147-checkpoint-refs", subject="test-147")
    investigation = cases.start(
        db,
        context,
        InvestigationStartRequest(
            workspace_id="ws-147-checkpoint-refs",
            mission="Preservar provenance do checkpoint",
            origin=InvestigationOrigin.USER_CHAT,
            primary_capability="pesquisa_precos",
            summary_line="Provenance do checkpoint",
        ),
    )

    with pytest.raises(ValueError, match="Turn não pertence à conversa informada"):
        cases.checkpoint(
            db,
            context,
            CreateInvestigationCheckpointRequest(
                workspace_id="ws-147-checkpoint-refs",
                investigation_id=investigation.id,
                reason="handoff",
                conversation_id="checkpoint-conversation-a",
                turn_id="checkpoint-turn-b",
                state=CheckpointState(progress=("Estado seguro",)),
            ),
        )


def test_checkpoint_runtime_references_must_match_the_linked_trajectory(database):
    db = database()
    _seed_workspace(db, "ws-147-checkpoint-trajectory")
    db.add_all(
        [
            WorkspaceConversation(
                id="checkpoint-trajectory-conversation-a",
                workspace_id="ws-147-checkpoint-trajectory",
                title="Conversa A",
            ),
            WorkspaceConversation(
                id="checkpoint-trajectory-conversation-b",
                workspace_id="ws-147-checkpoint-trajectory",
                title="Conversa B",
            ),
        ]
    )
    db.add(
        WorkspaceTurn(
            id="checkpoint-trajectory-turn-b",
            workspace_id="ws-147-checkpoint-trajectory",
            conversation_id="checkpoint-trajectory-conversation-b",
            outcome_status="completed",
        )
    )
    db.commit()
    cases = InvestigationCases(PermitAllAuthorizationPolicy())
    context = ExecutionContext.system(
        "ws-147-checkpoint-trajectory", subject="test-147"
    )
    investigation = cases.start(
        db,
        context,
        InvestigationStartRequest(
            workspace_id="ws-147-checkpoint-trajectory",
            mission="Preservar a origem do checkpoint",
            origin=InvestigationOrigin.USER_CHAT,
            primary_capability="pesquisa_precos",
            summary_line="Origem do checkpoint",
        ),
    )
    trajectory = cases.link_trajectory(
        db,
        context,
        LinkInvestigationTrajectoryRequest(
            workspace_id="ws-147-checkpoint-trajectory",
            investigation_id=investigation.id,
            trajectory_id="checkpoint-trajectory-b",
            purpose="investigate",
            conversation_id="checkpoint-trajectory-conversation-b",
            root_turn_id="checkpoint-trajectory-turn-b",
        ),
    )

    with pytest.raises(ValueError, match="Trajectory não pertence à conversa informada"):
        cases.checkpoint(
            db,
            context,
            CreateInvestigationCheckpointRequest(
                workspace_id="ws-147-checkpoint-trajectory",
                investigation_id=investigation.id,
                reason="handoff",
                trajectory_id=trajectory.id,
                conversation_id="checkpoint-trajectory-conversation-a",
                state=CheckpointState(progress=("Estado seguro",)),
            ),
        )


def test_trajectory_links_are_investigation_owned_and_keep_runtime_refs_optional(database):
    db = database()
    _seed_workspace(db, "ws-147-trajectory")
    db.add(
        WorkspaceConversation(
            id="conversation-147",
            workspace_id="ws-147-trajectory",
            title="Origem",
        )
    )
    db.add_all(
        [
            WorkspaceTurn(
                id="turn-root-147",
                workspace_id="ws-147-trajectory",
                conversation_id="conversation-147",
                outcome_status="completed",
            ),
            WorkspaceTurn(
                id="turn-child-147",
                workspace_id="ws-147-trajectory",
                conversation_id="conversation-147",
                parent_turn_id="turn-root-147",
                outcome_status="completed",
            ),
        ]
    )
    db.commit()
    cases = InvestigationCases(PermitAllAuthorizationPolicy())
    context = ExecutionContext.system("ws-147-trajectory", subject="test-147")
    investigation = cases.start(
        db,
        context,
        InvestigationStartRequest(
            workspace_id="ws-147-trajectory",
            mission="Investigar documentos extensos",
            origin=InvestigationOrigin.USER_CHAT,
            primary_capability="pesquisa_precos",
            summary_line="Documentos extensos",
        ),
    )

    first = cases.link_trajectory(
        db,
        context,
        LinkInvestigationTrajectoryRequest(
            workspace_id="ws-147-trajectory",
            investigation_id=investigation.id,
            trajectory_id="trajectory-public-147-a",
            purpose="investigate",
            conversation_id="conversation-147",
            root_turn_id="turn-root-147",
            child_turn_id="turn-child-147",
            provider_trajectory_ref="provider-private-147",
            continuation_status=TrajectoryContinuationStatus.RESUMABLE,
        ),
    )
    successor = cases.link_trajectory(
        db,
        context,
        LinkInvestigationTrajectoryRequest(
            workspace_id="ws-147-trajectory",
            investigation_id=investigation.id,
            trajectory_id="trajectory-public-147-b",
            purpose="independent_review",
            predecessor_trajectory_id=first.id,
            replacement_reason="independent verification",
            continuation_status=TrajectoryContinuationStatus.CHECKPOINT_ONLY,
        ),
    )

    assert first.id == "trajectory-public-147-a"
    assert first.conversation_id == "conversation-147"
    assert first.root_turn_id == "turn-root-147"
    assert first.child_turn_id == "turn-child-147"
    assert not hasattr(first, "provider_trajectory_ref")
    assert successor.predecessor_trajectory_id == first.id
    assert successor.conversation_id is None
    assert successor.root_turn_id is None
    assert successor.child_turn_id is None

    trajectories = cases.list_trajectories(
        db, context, "ws-147-trajectory", investigation.id
    )
    assert [trajectory.id for trajectory in trajectories] == [
        "trajectory-public-147-a",
        "trajectory-public-147-b",
    ]
    assert trajectories[0].successor_trajectory_id == successor.id


def test_candidate_focused_trajectory_accumulates_investigation_candidate_link(database):
    db = database()
    _seed_workspace(db, "ws-147-trajectory-candidate")
    db.add(
        WorkspaceCandidate(
            id=1491,
            workspace_id="ws-147-trajectory-candidate",
            numero_controle_pncp="pncp-149-1",
        )
    )
    db.commit()
    cases = InvestigationCases(PermitAllAuthorizationPolicy())
    context = ExecutionContext.system(
        "ws-147-trajectory-candidate", subject="test-147"
    )
    investigation = cases.start(
        db,
        context,
        InvestigationStartRequest(
            workspace_id="ws-147-trajectory-candidate",
            mission="Investigar candidato encontrado durante a pesquisa",
            origin=InvestigationOrigin.USER_CHAT,
            primary_capability="pesquisa_precos",
            summary_line="Candidato encontrado",
        ),
    )

    cases.link_trajectory(
        db,
        context,
        LinkInvestigationTrajectoryRequest(
            workspace_id="ws-147-trajectory-candidate",
            investigation_id=investigation.id,
            trajectory_id="trajectory-candidate-focus",
            purpose="investigate",
            candidate_id=1491,
        ),
    )

    updated = cases.get(
        db, context, "ws-147-trajectory-candidate", investigation.id
    )
    assert updated.candidate_ids == (1491,)


def test_trajectory_lineage_cannot_overwrite_an_existing_successor(database):
    db = database()
    _seed_workspace(db, "ws-147-trajectory-lineage")
    cases = InvestigationCases(PermitAllAuthorizationPolicy())
    context = ExecutionContext.system("ws-147-trajectory-lineage", subject="test-147")
    investigation = cases.start(
        db,
        context,
        InvestigationStartRequest(
            workspace_id="ws-147-trajectory-lineage",
            mission="Preservar continuidade da trajetória",
            origin=InvestigationOrigin.USER_CHAT,
            primary_capability="pesquisa_precos",
            summary_line="Continuidade da trajetória",
        ),
    )
    predecessor = cases.link_trajectory(
        db,
        context,
        LinkInvestigationTrajectoryRequest(
            workspace_id="ws-147-trajectory-lineage",
            investigation_id=investigation.id,
            trajectory_id="trajectory-lineage-a",
            purpose="investigate",
        ),
    )
    first_successor = cases.link_trajectory(
        db,
        context,
        LinkInvestigationTrajectoryRequest(
            workspace_id="ws-147-trajectory-lineage",
            investigation_id=investigation.id,
            trajectory_id="trajectory-lineage-b",
            purpose="continue",
            predecessor_trajectory_id=predecessor.id,
            replacement_reason="provider unavailable",
            continuation_status=TrajectoryContinuationStatus.CHECKPOINT_ONLY,
        ),
    )

    with pytest.raises(ValueError, match="já possui trajectory sucessora"):
        cases.link_trajectory(
            db,
            context,
            LinkInvestigationTrajectoryRequest(
                workspace_id="ws-147-trajectory-lineage",
                investigation_id=investigation.id,
                trajectory_id="trajectory-lineage-c",
                purpose="continue_again",
                predecessor_trajectory_id=predecessor.id,
                replacement_reason="segunda substituição conflitante",
                continuation_status=TrajectoryContinuationStatus.CHECKPOINT_ONLY,
            ),
        )

    trajectories = cases.list_trajectories(
        db, context, "ws-147-trajectory-lineage", investigation.id
    )
    original = next(item for item in trajectories if item.id == predecessor.id)
    assert original.successor_trajectory_id == first_successor.id


def test_trajectory_runtime_references_must_belong_to_the_same_conversation(database):
    db = database()
    _seed_workspace(db, "ws-147-trajectory-refs")
    db.add_all(
        [
            WorkspaceConversation(
                id="conversation-147-a",
                workspace_id="ws-147-trajectory-refs",
                title="Conversa A",
            ),
            WorkspaceConversation(
                id="conversation-147-b",
                workspace_id="ws-147-trajectory-refs",
                title="Conversa B",
            ),
        ]
    )
    db.add(
        WorkspaceTurn(
            id="turn-147-b",
            workspace_id="ws-147-trajectory-refs",
            conversation_id="conversation-147-b",
            outcome_status="completed",
        )
    )
    db.commit()
    cases = InvestigationCases(PermitAllAuthorizationPolicy())
    context = ExecutionContext.system("ws-147-trajectory-refs", subject="test-147")
    investigation = cases.start(
        db,
        context,
        InvestigationStartRequest(
            workspace_id="ws-147-trajectory-refs",
            mission="Preservar provenance da trajetória",
            origin=InvestigationOrigin.USER_CHAT,
            primary_capability="pesquisa_precos",
            summary_line="Provenance da trajetória",
        ),
    )

    with pytest.raises(ValueError, match="root turn não pertence à conversa informada"):
        cases.link_trajectory(
            db,
            context,
            LinkInvestigationTrajectoryRequest(
                workspace_id="ws-147-trajectory-refs",
                investigation_id=investigation.id,
                trajectory_id="trajectory-refs-invalid",
                purpose="investigate",
                conversation_id="conversation-147-a",
                root_turn_id="turn-147-b",
            ),
        )


def test_child_trajectory_turn_must_belong_to_the_linked_root_turn(database):
    db = database()
    _seed_workspace(db, "ws-147-trajectory-parent")
    db.add(
        WorkspaceConversation(
            id="conversation-147-parent",
            workspace_id="ws-147-trajectory-parent",
            title="Conversa",
        )
    )
    db.add_all(
        [
            WorkspaceTurn(
                id="root-turn-147-a",
                workspace_id="ws-147-trajectory-parent",
                conversation_id="conversation-147-parent",
                outcome_status="completed",
            ),
            WorkspaceTurn(
                id="root-turn-147-b",
                workspace_id="ws-147-trajectory-parent",
                conversation_id="conversation-147-parent",
                outcome_status="completed",
            ),
        ]
    )
    db.flush()
    db.add(
        WorkspaceTurn(
            id="child-turn-147-b",
            workspace_id="ws-147-trajectory-parent",
            conversation_id="conversation-147-parent",
            parent_turn_id="root-turn-147-b",
            outcome_status="completed",
        )
    )
    db.commit()
    cases = InvestigationCases(PermitAllAuthorizationPolicy())
    context = ExecutionContext.system("ws-147-trajectory-parent", subject="test-147")
    investigation = cases.start(
        db,
        context,
        InvestigationStartRequest(
            workspace_id="ws-147-trajectory-parent",
            mission="Preservar relação root-child",
            origin=InvestigationOrigin.USER_CHAT,
            primary_capability="pesquisa_precos",
            summary_line="Relação root-child",
        ),
    )

    with pytest.raises(ValueError, match="child turn não pertence ao root turn informado"):
        cases.link_trajectory(
            db,
            context,
            LinkInvestigationTrajectoryRequest(
                workspace_id="ws-147-trajectory-parent",
                investigation_id=investigation.id,
                trajectory_id="trajectory-parent-invalid",
                purpose="investigate",
                conversation_id="conversation-147-parent",
                root_turn_id="root-turn-147-a",
                child_turn_id="child-turn-147-b",
            ),
        )


def test_start_recovers_concurrent_idempotency_winner(database, monkeypatch):
    db = database()
    _seed_workspace(db, "ws-147-concurrent-start")
    cases = InvestigationCases(PermitAllAuthorizationPolicy())
    context = ExecutionContext.system("ws-147-concurrent-start", subject="test-147")
    request = InvestigationStartRequest(
        workspace_id="ws-147-concurrent-start",
        mission="Investigar requisitos concorrentes",
        origin=InvestigationOrigin.USER_CHAT,
        primary_capability="pesquisa_precos",
        summary_line="Idempotência concorrente",
        idempotency_key="concurrent-start-147",
    )
    winner = cases.start(db, context, request)
    db.add(
        WorkspaceCandidate(
            id=14799,
            workspace_id="ws-147-concurrent-start",
            numero_controle_pncp="pending-before-idempotency-race",
        )
    )

    # Model the loser session's initial stale read: the winner already exists
    # durably, but the first idempotency lookup does not observe it. The actual
    # INSERT then hits the real unique constraint inside the SAVEPOINT.
    real_query = db.query
    hide_first_investigation_lookup = True

    class _InitialMissQuery:
        def __init__(self, query):
            self._query = query

        def filter_by(self, **kwargs):
            self._query = self._query.filter_by(**kwargs)
            return self

        def first(self):
            return None

    def stale_first_query(*entities, **kwargs):
        nonlocal hide_first_investigation_lookup
        query = real_query(*entities, **kwargs)
        if (
            hide_first_investigation_lookup
            and entities == (WorkspaceInvestigation,)
        ):
            hide_first_investigation_lookup = False
            return _InitialMissQuery(query)
        return query

    monkeypatch.setattr(db, "query", stale_first_query)

    recovered = cases.start(db, context, request)

    assert recovered.id == winner.id
    assert (
        db.query(WorkspaceInvestigation)
        .filter_by(workspace_id="ws-147-concurrent-start", idempotency_key="concurrent-start-147")
        .count()
        == 1
    )
    # The loser only rolls back the nested insert. Caller-owned pending work is
    # flushed before the SAVEPOINT and remains part of the caller transaction.
    assert (
        db.query(WorkspaceCandidate)
        .filter_by(id=14799, workspace_id="ws-147-concurrent-start")
        .one()
        .numero_controle_pncp
        == "pending-before-idempotency-race"
    )
    db.commit()
    verify_db = database()
    try:
        assert (
            verify_db.query(WorkspaceCandidate)
            .filter_by(id=14799, workspace_id="ws-147-concurrent-start")
            .count()
            == 1
        )
    finally:
        verify_db.close()
        db.close()


def test_material_referential_revision_continues_through_successor_without_mutating_history(database):
    db = database()
    _seed_workspace(db, "ws-147-revision")
    cases = InvestigationCases(PermitAllAuthorizationPolicy())
    context = ExecutionContext.system("ws-147-revision", subject="test-147")
    first = cases.start(
        db,
        context,
        InvestigationStartRequest(
            workspace_id="ws-147-revision",
            mission="Investigar requisitos da contratação",
            origin=InvestigationOrigin.USER_CHAT,
            primary_capability="pesquisa_precos",
            summary_line="Requisitos da contratação",
            idempotency_key="start-revision-147-a",
        ),
    )
    retried = cases.start(
        db,
        context,
        InvestigationStartRequest(
            workspace_id="ws-147-revision",
            mission="Investigar requisitos da contratação",
            origin=InvestigationOrigin.USER_CHAT,
            primary_capability="pesquisa_precos",
            summary_line="Requisitos da contratação",
            idempotency_key="start-revision-147-a",
        ),
    )
    assert retried.id == first.id

    workspace = db.query(Workspace).filter_by(id="ws-147-revision").one()
    workspace.descricao_necessidade = "Aquisição revisada de notebooks robustos"
    workspace.active_referential_revision = "rev-2"
    db.add(
        ResearchReferentialRevision(
            workspace_id="ws-147-revision",
            revision_id="rev-2",
            sequence=2,
            descricao_necessidade=workspace.descricao_necessidade,
            criterios_json=workspace.criterios_json,
            confirmed_by="system:test",
            confirmed_at=datetime.now(timezone.utc),
        )
    )
    db.commit()

    with pytest.raises(ValueError, match="sucessora"):
        cases.capture_scope(
            db,
            context,
            CaptureInvestigationScopeRequest(
                workspace_id="ws-147-revision",
                investigation_id=first.id,
                candidate_ids=(),
                reason="refreshed_synthesis",
            ),
        )

    successor = cases.start(
        db,
        context,
        InvestigationStartRequest(
            workspace_id="ws-147-revision",
            mission="Continuar investigação sob o referencial revisado",
            origin=InvestigationOrigin.USER_CHAT,
            primary_capability="pesquisa_precos",
            summary_line="Requisitos revisados",
            predecessor_investigation_id=first.id,
        ),
    )

    historical = cases.get(db, context, "ws-147-revision", first.id)
    assert historical.referential_revision == "rev-1"
    assert historical.status == InvestigationLifecycleStatus.SUPERSEDED.value
    assert historical.successor_investigation_id == successor.id
    assert successor.referential_revision == "rev-2"
    assert successor.predecessor_investigation_id == first.id

    finished = cases.finish(
        db,
        context,
        InvestigationFinishRequest(
            workspace_id="ws-147-revision",
            investigation_id=successor.id,
            status=InvestigationLifecycleStatus.COMPLETED,
            completion_reason="Escopo investigado e registrado",
        ),
    )
    assert finished.status == "completed"
    assert finished.completion_reason == "Escopo investigado e registrado"
    assert finished.completed_at is not None


def test_historical_referential_revision_rejects_new_trajectory(database):
    db = database()
    _seed_workspace(db, "ws-147-historical-trajectory")
    cases = InvestigationCases(PermitAllAuthorizationPolicy())
    context = ExecutionContext.system(
        "ws-147-historical-trajectory", subject="test-147"
    )
    investigation = cases.start(
        db,
        context,
        InvestigationStartRequest(
            workspace_id="ws-147-historical-trajectory",
            mission="Investigar sob a revisão original",
            origin=InvestigationOrigin.USER_CHAT,
            primary_capability="pesquisa_precos",
            summary_line="Revisão original",
        ),
    )
    workspace = (
        db.query(Workspace)
        .filter_by(id="ws-147-historical-trajectory")
        .one()
    )
    workspace.active_referential_revision = "rev-2"
    db.add(
        ResearchReferentialRevision(
            workspace_id="ws-147-historical-trajectory",
            revision_id="rev-2",
            sequence=2,
            descricao_necessidade="Necessidade materialmente revisada",
            criterios_json=workspace.criterios_json,
            confirmed_by="system:test",
            confirmed_at=datetime.now(timezone.utc),
        )
    )
    db.commit()

    with pytest.raises(ValueError, match="Investigation sucessora"):
        cases.link_trajectory(
            db,
            context,
            LinkInvestigationTrajectoryRequest(
                workspace_id="ws-147-historical-trajectory",
                investigation_id=investigation.id,
                trajectory_id="trajectory-historical-revision",
                purpose="investigate",
            ),
        )


def test_investigation_lineage_cannot_overwrite_an_existing_successor(database):
    db = database()
    _seed_workspace(db, "ws-147-lineage")
    cases = InvestigationCases(PermitAllAuthorizationPolicy())
    context = ExecutionContext.system("ws-147-lineage", subject="test-147")
    predecessor = cases.start(
        db,
        context,
        InvestigationStartRequest(
            workspace_id="ws-147-lineage",
            mission="Investigar requisito original",
            origin=InvestigationOrigin.USER_CHAT,
            primary_capability="pesquisa_precos",
            summary_line="Requisito original",
        ),
    )
    first_successor = cases.start(
        db,
        context,
        InvestigationStartRequest(
            workspace_id="ws-147-lineage",
            mission="Continuar a investigação",
            origin=InvestigationOrigin.USER_CHAT,
            primary_capability="pesquisa_precos",
            summary_line="Continuação",
            predecessor_investigation_id=predecessor.id,
        ),
    )

    with pytest.raises(ValueError, match="já possui Investigation sucessora"):
        cases.start(
            db,
            context,
            InvestigationStartRequest(
                workspace_id="ws-147-lineage",
                mission="Criar uma segunda continuação conflitante",
                origin=InvestigationOrigin.USER_CHAT,
                primary_capability="pesquisa_precos",
                summary_line="Continuação conflitante",
                predecessor_investigation_id=predecessor.id,
            ),
        )

    historical = cases.get(db, context, "ws-147-lineage", predecessor.id)
    assert historical.successor_investigation_id == first_successor.id


def test_checkpoint_and_reads_reject_cross_workspace_references(database):
    db = database()
    _seed_workspace(db, "ws-147-auth-a")
    _seed_workspace(db, "ws-147-auth-b")
    db.add(
        WorkspaceConversation(
            id="conversation-other-workspace",
            workspace_id="ws-147-auth-b",
            title="Outra workspace",
        )
    )
    db.commit()
    cases = InvestigationCases(PermitAllAuthorizationPolicy())
    context_a = ExecutionContext.system("ws-147-auth-a", subject="test-147")
    investigation = cases.start(
        db,
        context_a,
        InvestigationStartRequest(
            workspace_id="ws-147-auth-a",
            mission="Investigar no workspace A",
            origin=InvestigationOrigin.USER_CHAT,
            primary_capability="pesquisa_precos",
            summary_line="Workspace A",
        ),
    )

    with pytest.raises(ValueError, match="Conversa"):
        cases.checkpoint(
            db,
            context_a,
            CreateInvestigationCheckpointRequest(
                workspace_id="ws-147-auth-a",
                investigation_id=investigation.id,
                reason="handoff",
                conversation_id="conversation-other-workspace",
                state=CheckpointState(progress=("Estado seguro",)),
            ),
        )

    context_b = ExecutionContext.system("ws-147-auth-b", subject="test-147")
    with pytest.raises(ValueError, match="ExecutionContext"):
        cases.get(db, context_b, "ws-147-auth-a", investigation.id)
