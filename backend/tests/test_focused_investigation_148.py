from __future__ import annotations

from datetime import datetime, timezone

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.candidate_dossier import FocusPacket
from app.db.models import Base
from app.db.workspace_models import (
    ResearchReferentialRevision,
    Workspace,
    WorkspaceCandidate,
    WorkspaceConversation,
    WorkspaceTurn,
)
from app.investigation import (
    CapabilityAdmission,
    CheckpointState,
    CreateInvestigationCheckpointRequest,
    InvestigationCases,
    InvestigationOrigin,
    InvestigationStartRequest,
    InvestigationSynthesisClaim,
    InvestigationTrajectoryIntent,
    InvestigationTrajectoryEvaluation,
    InvestigationTrajectoryMode,
    LinkInvestigationTrajectoryRequest,
    PrepareInvestigationTrajectoryRequest,
    TrajectoryContinuationStatus,
)
from app.investigation.persistence import InvestigationTrajectoryRow, WorkspaceInvestigation
from app.domain.agent_contract import AgentEvent, AgentEventType, AgentInputContext
from app.services.maestro_agent import (
    MaestroAgentService,
    TrajectoryResumeUnavailable,
    WorkspaceAgentRuntime,
    _requests_focused_child,
)
from app.services.workspace_trajectory import WorkspaceTrajectoryService
from app.workspace_core import ExecutionContext, PermitAllAuthorizationPolicy


@pytest.mark.parametrize("message", ["continue", "continuar", "retome", "prossiga"])
def test_generic_continuation_does_not_escalate_to_focused_child(message):
    assert _requests_focused_child(message) is False


@pytest.mark.parametrize(
    "message",
    [
        "Continue a análise nos demais documentos.",
        "Retome a investigação do candidato @1481.",
        "Aprofunde.",
        "Compare todos os documentos sobre garantia.",
        "Faça uma análise profunda dos documentos deste candidato.",
    ],
)
def test_explicit_focused_intents_still_request_focused_child(message):
    assert _requests_focused_child(message) is True


class _DossierStub:
    def __init__(self, packet: FocusPacket):
        self.packet = packet
        self.calls: list[tuple[str, int]] = []

    def focus_packet(self, db, context, workspace_id: str, candidate_id: int) -> FocusPacket:
        self.calls.append((workspace_id, candidate_id))
        return self.packet


@pytest.fixture()
def database(tmp_path):
    engine = create_engine(
        f"sqlite:///{(tmp_path / 'investigation-148.db').as_posix()}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(bind=engine)
    factory = sessionmaker(bind=engine)
    try:
        yield factory
    finally:
        Base.metadata.drop_all(bind=engine)


def _seed(db, workspace_id: str = "ws-148", candidate_id: int = 1481) -> None:
    db.add(
        Workspace(
            id=workspace_id,
            descricao_necessidade="Aquisição de notebooks",
            criterios_json='{"objeto":"notebook"}',
            active_referential_revision="rev-148",
            modo_operacao="pesquisa_precos",
        )
    )
    db.add(
        ResearchReferentialRevision(
            workspace_id=workspace_id,
            revision_id="rev-148",
            sequence=1,
            descricao_necessidade="Aquisição de notebooks",
            criterios_json='{"objeto":"notebook"}',
            confirmed_by="system:test",
            confirmed_at=datetime.now(timezone.utc),
        )
    )
    db.add(
        WorkspaceCandidate(
            id=candidate_id,
            workspace_id=workspace_id,
            numero_controle_pncp=f"pncp-{candidate_id}",
        )
    )
    db.commit()


def _packet(candidate_id: int = 1481, *, capability: str = "pesquisa_precos") -> FocusPacket:
    return FocusPacket(
        candidate={"id": candidate_id, "numero_controle_pncp": f"pncp-{candidate_id}"},
        files=[{"file_id": "contratacao__1", "name": "edital.pdf"}],
        evidence=[
            {
                "source_identity": "pncp:contratacao:1:documento:1",
                "evidence_quote": "Garantia mínima de 36 meses.",
                "verified": True,
            }
        ],
        active_referential_revision="rev-148",
        active_capability=capability,
    )


def _open_investigation(db, cases: InvestigationCases, context: ExecutionContext):
    return cases.start(
        db,
        context,
        InvestigationStartRequest(
            workspace_id=context.workspace_id,
            mission="Verificar garantia e qualificação técnica do candidato",
            origin=InvestigationOrigin.CANDIDATE_ACTION,
            primary_capability="pesquisa_precos",
            summary_line="Garantia e qualificação",
            candidate_ids=(1481,),
        ),
    )


def test_prepare_trajectory_keeps_bounded_question_in_canonical_focus_packet(database):
    db = database()
    _seed(db)
    dossier = _DossierStub(_packet())
    cases = InvestigationCases(PermitAllAuthorizationPolicy(), dossier_cases=dossier)
    context = ExecutionContext.system("ws-148", subject="test-148")
    investigation = _open_investigation(db, cases, context)

    plan = cases.prepare_trajectory(
        db,
        context,
        PrepareInvestigationTrajectoryRequest(
            workspace_id="ws-148",
            investigation_id=investigation.id,
            question="O edital exige garantia de 36 meses?",
            candidate_id=1481,
            intent=InvestigationTrajectoryIntent.DIRECT_READ,
        ),
    )

    assert plan.mode is InvestigationTrajectoryMode.DIRECT_READ
    assert plan.trajectory_id is None
    assert plan.focus_packet["candidate"]["id"] == 1481
    assert plan.focus_packet["evidence"][0]["source_identity"].startswith("pncp:")
    assert plan.checkpoint is None
    assert dossier.calls == [("ws-148", 1481)]


def test_trajectory_evaluation_metadata_round_trips_provider_neutral_contract(database):
    db = database()
    _seed(db)
    cases = InvestigationCases(PermitAllAuthorizationPolicy(), dossier_cases=_DossierStub(_packet()))
    context = ExecutionContext.system("ws-148", subject="test-148")
    investigation = _open_investigation(db, cases, context)

    linked = cases.link_trajectory(
        db,
        context,
        LinkInvestigationTrajectoryRequest(
            workspace_id="ws-148",
            investigation_id=investigation.id,
            trajectory_id="trajectory-eval-148",
            purpose="verify",
            candidate_id=1481,
            evaluation=InvestigationTrajectoryEvaluation(
                strategy_id="internal_selective_verify_v1",
                strategy_version="1.0",
                strategy_origin="DeerFlow",
                strategy_notice="Behavioral precedent only; upstream license/notices preserved.",
                strategy_is_adapted=True,
                harness_id="agy",
                harness_version="0.1.8",
                model_id="test-model",
                target_scope_count=12,
                major_transitions=("batch", "selective_verify", "synthesis"),
                steering_count=2,
                steering_delivery_modes=("queued", "applied"),
                outcome="completed",
                latency_ms=1234.5,
                provider_usage={"input_tokens": 100, "output_tokens": 20},
                provider_cost=0.12,
                proposed_claim_count=4,
                admitted_evidence_count=3,
            ),
        ),
    )

    assert linked.evaluation is not None
    assert linked.evaluation.strategy_id == "internal_selective_verify_v1"
    assert linked.evaluation.harness_version == "0.1.8"
    assert linked.evaluation.steering_delivery_modes == ("queued", "applied")
    assert linked.evaluation.provider_usage == {"input_tokens": 100, "output_tokens": 20}
    assert linked.evaluation.evidence_admission_yield == pytest.approx(0.75)


def test_adapted_upstream_strategy_requires_notice_and_distinct_identity(database):
    db = database()
    _seed(db)
    cases = InvestigationCases(PermitAllAuthorizationPolicy(), dossier_cases=_DossierStub(_packet()))
    context = ExecutionContext.system("ws-148", subject="test-148")
    investigation = _open_investigation(db, cases, context)

    with pytest.raises(ValueError, match="strategy_notice"):
        cases.link_trajectory(
            db,
            context,
            LinkInvestigationTrajectoryRequest(
                workspace_id="ws-148",
                investigation_id=investigation.id,
                trajectory_id="trajectory-missing-notice",
                purpose="verify",
                evaluation=InvestigationTrajectoryEvaluation(
                    strategy_id="internal_resum_v1",
                    strategy_origin="ReSum",
                    strategy_is_adapted=True,
                ),
            ),
        )

    with pytest.raises(ValueError, match="strategy_id distinto"):
        cases.link_trajectory(
            db,
            context,
            LinkInvestigationTrajectoryRequest(
                workspace_id="ws-148",
                investigation_id=investigation.id,
                trajectory_id="trajectory-borrowed-identity",
                purpose="verify",
                evaluation=InvestigationTrajectoryEvaluation(
                    strategy_id="DeerFlow",
                    strategy_origin="DeerFlow",
                    strategy_notice="Upstream notices preserved.",
                    strategy_is_adapted=True,
                ),
            ),
        )


def test_prepare_trajectory_resumes_only_when_adapter_proves_provider_continuity(database):
    db = database()
    _seed(db)
    cases = InvestigationCases(
        PermitAllAuthorizationPolicy(), dossier_cases=_DossierStub(_packet())
    )
    context = ExecutionContext.system("ws-148", subject="test-148")
    investigation = _open_investigation(db, cases, context)
    linked = cases.link_trajectory(
        db,
        context,
        LinkInvestigationTrajectoryRequest(
            workspace_id="ws-148",
            investigation_id=investigation.id,
            trajectory_id="child-public-1",
            purpose="investigate",
            candidate_id=1481,
            provider_trajectory_ref="agy-child-1",
        ),
    )

    plan = cases.prepare_trajectory(
        db,
        context,
        PrepareInvestigationTrajectoryRequest(
            workspace_id="ws-148",
            investigation_id=investigation.id,
            question="Continue a análise nos demais documentos.",
            candidate_id=1481,
            intent=InvestigationTrajectoryIntent.FOCUSED_CHILD,
        ),
        can_resume_provider_trajectory=lambda provider_ref: provider_ref == "agy-child-1",
    )

    assert plan.mode is InvestigationTrajectoryMode.RESUME
    assert plan.trajectory_id == linked.id
    assert plan.provider_trajectory_ref == "agy-child-1"
    assert plan.predecessor_trajectory_id is None
    assert plan.continuity_limitation is None


def test_prepare_trajectory_uses_checkpoint_seeded_successor_when_resume_is_unavailable(database):
    db = database()
    _seed(db)
    cases = InvestigationCases(
        PermitAllAuthorizationPolicy(), dossier_cases=_DossierStub(_packet())
    )
    context = ExecutionContext.system("ws-148", subject="test-148")
    investigation = _open_investigation(db, cases, context)
    linked = cases.link_trajectory(
        db,
        context,
        LinkInvestigationTrajectoryRequest(
            workspace_id="ws-148",
            investigation_id=investigation.id,
            trajectory_id="child-public-1",
            purpose="investigate",
            candidate_id=1481,
            provider_trajectory_ref="agy-child-1",
            continuation_status=TrajectoryContinuationStatus.RESUMABLE,
        ),
    )
    checkpoint = cases.checkpoint(
        db,
        context,
        CreateInvestigationCheckpointRequest(
            workspace_id="ws-148",
            investigation_id=investigation.id,
            trajectory_id=linked.id,
            reason="provider_unavailable",
            state=CheckpointState(
                current_candidate_ids=(1481,),
                progress=("Edital verificado",),
                attempted_paths=("edital.pdf",),
                important_source_refs=("pncp:contratacao:1:documento:1",),
                next_steps=("Ler termo de referência",),
            ),
        ),
    )

    plan = cases.prepare_trajectory(
        db,
        context,
        PrepareInvestigationTrajectoryRequest(
            workspace_id="ws-148",
            investigation_id=investigation.id,
            question="Continue a investigação.",
            candidate_id=1481,
            intent=InvestigationTrajectoryIntent.FOCUSED_CHILD,
        ),
        can_resume_provider_trajectory=lambda _provider_ref: False,
    )

    assert plan.mode is InvestigationTrajectoryMode.SUCCESSOR
    assert plan.trajectory_id is None
    assert plan.predecessor_trajectory_id == linked.id
    assert plan.checkpoint is not None
    assert plan.checkpoint.id == checkpoint.id
    assert plan.checkpoint.state.next_steps == ("Ler termo de referência",)
    assert "retomada direta" in plan.continuity_limitation.lower()


def test_successor_does_not_reuse_checkpoint_from_an_unrelated_trajectory(database):
    db = database()
    _seed(db)
    db.add(
        WorkspaceCandidate(
            id=1482,
            workspace_id="ws-148",
            numero_controle_pncp="pncp-1482",
        )
    )
    db.commit()
    cases = InvestigationCases(
        PermitAllAuthorizationPolicy(), dossier_cases=_DossierStub(_packet())
    )
    context = ExecutionContext.system("ws-148", subject="test-148")
    investigation = _open_investigation(db, cases, context)
    unrelated = cases.link_trajectory(
        db,
        context,
        LinkInvestigationTrajectoryRequest(
            workspace_id="ws-148",
            investigation_id=investigation.id,
            trajectory_id="child-unrelated-148",
            purpose="investigate",
            candidate_id=1482,
            provider_trajectory_ref="agy-unrelated-148",
            continuation_status=TrajectoryContinuationStatus.CHECKPOINT_ONLY,
        ),
    )
    unrelated_checkpoint = cases.checkpoint(
        db,
        context,
        CreateInvestigationCheckpointRequest(
            workspace_id="ws-148",
            investigation_id=investigation.id,
            trajectory_id=unrelated.id,
            reason="unrelated",
            state=CheckpointState(
                current_candidate_ids=(1482,),
                progress=("Trabalho de outro candidato",),
            ),
        ),
    )
    target = cases.link_trajectory(
        db,
        context,
        LinkInvestigationTrajectoryRequest(
            workspace_id="ws-148",
            investigation_id=investigation.id,
            trajectory_id="child-target-148",
            purpose="investigate",
            candidate_id=1481,
            provider_trajectory_ref="agy-target-148",
            continuation_status=TrajectoryContinuationStatus.CHECKPOINT_ONLY,
        ),
    )

    plan = cases.prepare_trajectory(
        db,
        context,
        PrepareInvestigationTrajectoryRequest(
            workspace_id="ws-148",
            investigation_id=investigation.id,
            question="Continue a análise deste candidato.",
            candidate_id=1481,
            intent=InvestigationTrajectoryIntent.FOCUSED_CHILD,
        ),
        can_resume_provider_trajectory=lambda _provider_ref: False,
    )

    assert plan.mode is InvestigationTrajectoryMode.SUCCESSOR
    assert plan.predecessor_trajectory_id == target.id
    assert plan.checkpoint is not None
    assert plan.checkpoint.id != unrelated_checkpoint.id
    assert plan.checkpoint.trajectory_id == target.id
    assert plan.checkpoint.state.current_candidate_ids == (1481,)


def test_second_same_candidate_trajectory_requires_explicit_independent_review_reason(database):
    db = database()
    _seed(db)
    cases = InvestigationCases(
        PermitAllAuthorizationPolicy(), dossier_cases=_DossierStub(_packet())
    )
    context = ExecutionContext.system("ws-148", subject="test-148")
    investigation = _open_investigation(db, cases, context)
    cases.link_trajectory(
        db,
        context,
        LinkInvestigationTrajectoryRequest(
            workspace_id="ws-148",
            investigation_id=investigation.id,
            trajectory_id="child-public-1",
            purpose="investigate",
            candidate_id=1481,
            provider_trajectory_ref="agy-child-1",
        ),
    )

    with pytest.raises(ValueError, match="motivo explícito"):
        cases.prepare_trajectory(
            db,
            context,
            PrepareInvestigationTrajectoryRequest(
                workspace_id="ws-148",
                investigation_id=investigation.id,
                question="Faça outra análise independente.",
                candidate_id=1481,
                intent=InvestigationTrajectoryIntent.INDEPENDENT_REVIEW,
            ),
        )

    plan = cases.prepare_trajectory(
        db,
        context,
        PrepareInvestigationTrajectoryRequest(
            workspace_id="ws-148",
            investigation_id=investigation.id,
            question="Faça outra análise independente.",
            candidate_id=1481,
            intent=InvestigationTrajectoryIntent.INDEPENDENT_REVIEW,
            new_trajectory_reason="revisão independente das cláusulas de qualificação",
        ),
    )

    assert plan.mode is InvestigationTrajectoryMode.INDEPENDENT_REVIEW
    assert plan.predecessor_trajectory_id is None
    assert plan.replacement_reason == "revisão independente das cláusulas de qualificação"


def test_benchmarking_plan_is_conversational_only_before_capability_ledger(database):
    db = database()
    _seed(db)
    dossier = _DossierStub(_packet(capability="benchmarking"))
    cases = InvestigationCases(PermitAllAuthorizationPolicy(), dossier_cases=dossier)
    context = ExecutionContext.system("ws-148", subject="test-148")
    investigation = cases.start(
        db,
        context,
        InvestigationStartRequest(
            workspace_id="ws-148",
            mission="Comparar a exigência de garantia",
            origin=InvestigationOrigin.USER_CHAT,
            primary_capability="benchmarking",
            summary_line="Benchmark de garantia",
            candidate_ids=(1481,),
        ),
    )

    plan = cases.prepare_trajectory(
        db,
        context,
        PrepareInvestigationTrajectoryRequest(
            workspace_id="ws-148",
            investigation_id=investigation.id,
            question="Compare a prática deste edital.",
            candidate_id=1481,
            intent=InvestigationTrajectoryIntent.FOCUSED_CHILD,
        ),
    )

    assert plan.capability_admission is CapabilityAdmission.CONVERSATIONAL_ONLY


def test_focused_child_has_no_generic_analysis_write_and_keeps_price_admission_tools():
    def contratacao_detalhes():
        return None

    def documento_ler():
        return None

    def precos_salvar():
        return None

    def precos_consultar():
        return None

    def precos_base_transformar():
        return None

    def salvar_analise():
        return None

    config = WorkspaceAgentRuntime._deep_analysis_subagent(
        [
            contratacao_detalhes,
            documento_ler,
            precos_salvar,
            precos_consultar,
            precos_base_transformar,
            salvar_analise,
        ]
    )
    child_tool_names = {tool.__name__ for tool in config.tools}

    assert "documento_ler" in child_tool_names
    assert "precos_salvar" in child_tool_names
    assert "precos_consultar" in child_tool_names
    assert "precos_base_transformar" not in child_tool_names
    assert "salvar_analise" not in child_tool_names
    assert "fonte" in config.system_instructions.sections[0].content.lower()
    assert "verific" in config.system_instructions.sections[0].content.lower()


def test_maestro_skill_describes_adaptive_deep_analysis_instead_of_forced_delegation():
    from pathlib import Path

    prompt = (
        Path(__file__).parents[1] / "app" / "skills" / "pesquisa_precos_skill.md"
    ).read_text(encoding="utf-8")
    from app.services.maestro_prompts import MAESTRO_COMMON

    lowered = (MAESTRO_COMMON + prompt).lower()

    assert "profundidade documental" in lowered
    assert "trajetória filha" in lowered
    assert "não crie um filho por candidato" in lowered
    assert "você decide como pesquisar" in lowered
    assert "não siga uma sequência fixa" in lowered


def test_runtime_child_is_linked_once_with_public_identity_and_checkpoint(database):
    db = database()
    _seed(db)
    db.add(WorkspaceConversation(id="conv-148", workspace_id="ws-148", title="Deep analysis"))
    db.add(
        WorkspaceTurn(
            id="root-148",
            workspace_id="ws-148",
            conversation_id="conv-148",
            trajectory_id="root-148",
            trajectory_kind="main",
            sdk_trajectory_id="agy-main-148",
            outcome_status="running",
        )
    )
    db.commit()
    child = WorkspaceTrajectoryService(db).ensure_child(
        "ws-148",
        "root-148",
        "conv-148",
        sdk_trajectory_id="agy-child-148",
        label="deep-document-analysis",
    )
    dossier = _DossierStub(_packet())
    cases = InvestigationCases(PermitAllAuthorizationPolicy(), dossier_cases=dossier)
    context = ExecutionContext.system("ws-148", subject="test-148")
    investigation = _open_investigation(db, cases, context)
    plan = cases.prepare_trajectory(
        db,
        context,
        PrepareInvestigationTrajectoryRequest(
            workspace_id="ws-148",
            investigation_id=investigation.id,
            question="Analise edital e termo de referência.",
            candidate_id=1481,
            intent=InvestigationTrajectoryIntent.FOCUSED_CHILD,
        ),
    )
    cases.checkpoint(
        db,
        context,
        CreateInvestigationCheckpointRequest(
            workspace_id="ws-148",
            investigation_id=investigation.id,
            reason="supported_synthesis",
            state=CheckpointState(
                admitted_evidence_refs=("pncp:contratacao:1:documento:1",),
                admitted_finding_refs=("finding-148",),
                synthesis_claims=(
                    InvestigationSynthesisClaim(
                        text="Garantia mínima de 36 meses.",
                        evidence_refs=("pncp:contratacao:1:documento:1",),
                        candidate_id=1481,
                        finding_ref="finding-148",
                    ),
                ),
            ),
        ),
    )

    first = cases.register_runtime_children(
        db,
        context,
        plan,
        root_turn_id="root-148",
        can_resume_provider_trajectory=lambda _provider_ref: False,
    )
    second = cases.register_runtime_children(
        db,
        context,
        plan,
        root_turn_id="root-148",
        can_resume_provider_trajectory=lambda _provider_ref: False,
    )

    assert [item.id for item in first] == [child.trajectory_id]
    assert [item.id for item in second] == [child.trajectory_id]
    assert first[0].continuation_status is TrajectoryContinuationStatus.CHECKPOINT_ONLY
    assert cases.list_trajectories(db, context, "ws-148", investigation.id)[0].id == child.trajectory_id
    checkpoints = cases.list_checkpoints(db, context, "ws-148", investigation.id)
    assert len(checkpoints) == 2
    boundary = checkpoints[-1]
    assert boundary.trajectory_id == child.trajectory_id
    assert "pncp:contratacao:1:documento:1" in boundary.state.important_source_refs
    assert boundary.state.synthesis_claims == (
        InvestigationSynthesisClaim(
            text="Garantia mínima de 36 meses.",
            evidence_refs=("pncp:contratacao:1:documento:1",),
            candidate_id=1481,
            finding_ref="finding-148",
        ),
    )


def test_successor_runtime_child_links_to_predecessor_instead_of_parallel_duplicate(database):
    db = database()
    _seed(db)
    db.add(WorkspaceConversation(id="conv-148", workspace_id="ws-148", title="Deep analysis"))
    for root_id, sdk_id in (("root-old", "agy-main-old"), ("root-new", "agy-main-new")):
        db.add(
            WorkspaceTurn(
                id=root_id,
                workspace_id="ws-148",
                conversation_id="conv-148",
                trajectory_id=root_id,
                trajectory_kind="main",
                sdk_trajectory_id=sdk_id,
                outcome_status="running",
            )
        )
    db.commit()
    trajectory_service = WorkspaceTrajectoryService(db)
    old_child = trajectory_service.ensure_child(
        "ws-148", "root-old", "conv-148", sdk_trajectory_id="agy-child-old"
    )
    new_child = trajectory_service.ensure_child(
        "ws-148", "root-new", "conv-148", sdk_trajectory_id="agy-child-new"
    )
    cases = InvestigationCases(
        PermitAllAuthorizationPolicy(), dossier_cases=_DossierStub(_packet())
    )
    context = ExecutionContext.system("ws-148", subject="test-148")
    investigation = _open_investigation(db, cases, context)
    prior = cases.link_trajectory(
        db,
        context,
        LinkInvestigationTrajectoryRequest(
            workspace_id="ws-148",
            investigation_id=investigation.id,
            trajectory_id=old_child.trajectory_id,
            purpose="investigate",
            candidate_id=1481,
            conversation_id="conv-148",
            root_turn_id="root-old",
            child_turn_id=old_child.id,
            provider_trajectory_ref="agy-child-old",
            continuation_status=TrajectoryContinuationStatus.CHECKPOINT_ONLY,
        ),
    )
    plan = cases.prepare_trajectory(
        db,
        context,
        PrepareInvestigationTrajectoryRequest(
            workspace_id="ws-148",
            investigation_id=investigation.id,
            question="Continue pelos documentos restantes.",
            candidate_id=1481,
            intent=InvestigationTrajectoryIntent.FOCUSED_CHILD,
        ),
        can_resume_provider_trajectory=lambda _provider_ref: False,
    )
    assert plan.mode is InvestigationTrajectoryMode.SUCCESSOR

    linked = cases.register_runtime_children(
        db,
        context,
        plan,
        root_turn_id="root-new",
        can_resume_provider_trajectory=lambda _provider_ref: False,
    )

    assert len(linked) == 1
    assert linked[0].id == new_child.trajectory_id
    assert linked[0].predecessor_trajectory_id == prior.id
    trajectories = cases.list_trajectories(db, context, "ws-148", investigation.id)
    old = next(item for item in trajectories if item.id == prior.id)
    assert old.successor_trajectory_id == new_child.trajectory_id


def test_successor_child_receives_focus_packet_question_checkpoint_and_continuity_limit(database):
    db = database()
    _seed(db)
    cases = InvestigationCases(
        PermitAllAuthorizationPolicy(), dossier_cases=_DossierStub(_packet())
    )
    context = ExecutionContext.system("ws-148", subject="test-148")
    investigation = _open_investigation(db, cases, context)
    prior = cases.link_trajectory(
        db,
        context,
        LinkInvestigationTrajectoryRequest(
            workspace_id="ws-148",
            investigation_id=investigation.id,
            trajectory_id="child-prior",
            purpose="investigate",
            candidate_id=1481,
            provider_trajectory_ref="agy-prior",
            continuation_status=TrajectoryContinuationStatus.CHECKPOINT_ONLY,
        ),
    )
    cases.checkpoint(
        db,
        context,
        CreateInvestigationCheckpointRequest(
            workspace_id="ws-148",
            investigation_id=investigation.id,
            trajectory_id=prior.id,
            reason="compaction",
            state=CheckpointState(
                progress=("Edital já lido",),
                attempted_paths=("edital.pdf",),
                next_steps=("Ler termo de referência",),
            ),
        ),
    )
    plan = cases.prepare_trajectory(
        db,
        context,
        PrepareInvestigationTrajectoryRequest(
            workspace_id="ws-148",
            investigation_id=investigation.id,
            question="Compare edital e termo de referência sem refazer o edital.",
            candidate_id=1481,
            intent=InvestigationTrajectoryIntent.FOCUSED_CHILD,
        ),
        can_resume_provider_trajectory=lambda _provider_ref: False,
    )

    def documento_ler():
        return None

    config = WorkspaceAgentRuntime._deep_analysis_subagent(
        [documento_ler],
        trajectory_plan=plan,
        capability="pesquisa_precos",
        question=plan.question,
        turn_snapshot={"turn": {"focused_candidate": "@candidate-99"}},
    )

    assert [section.title for section in config.system_instructions.sections] == ["ChildAnalysis", "ChildFocusSnapshot"]
    instructions = config.system_instructions.sections[-1].content
    assert "Compare edital e termo de referência" in instructions
    assert "pncp:contratacao:1:documento:1" in instructions
    assert "Edital já lido" in instructions
    assert "edital.pdf" in instructions
    assert "retomada direta" in instructions.lower()
    assert "@candidate-99" not in instructions


def test_explicit_focus_packet_takes_precedence_over_unbound_turn_snapshot():
    import json

    packet = _packet()
    config = WorkspaceAgentRuntime._deep_analysis_subagent(
        question="Verificar garantia",
        workspace_context={"focus_packet": packet.to_dict()},
        turn_snapshot={
            "turn": {"focused_candidate": "@candidate-99"},
            "referential": {"revision": "rev-other"},
        },
    )
    focus = json.loads(config.system_instructions.sections[-1].content)
    assert focus["candidate_id"] == 1481
    assert focus["referential_revision"] == "rev-148"
    assert focus["focus_packet"] == packet.to_dict()
    assert "focus" not in focus


def test_benchmarking_child_is_read_only_before_issue_100():
    def contratacao_detalhes():
        return None

    def documento_ler():
        return None

    def extrair_tabela_de_precos():
        return None

    def comparar_candidato():
        return None

    def buscar_evidencias_preco():
        return None

    config = WorkspaceAgentRuntime._deep_analysis_subagent(
        [
            contratacao_detalhes,
            documento_ler,
            extrair_tabela_de_precos,
            comparar_candidato,
            buscar_evidencias_preco,
        ],
        capability="benchmarking",
        question="Compare a prática documental.",
    )

    names = {tool.__name__ for tool in config.tools}
    assert names == {"contratacao_detalhes", "documento_ler"}
    assert "síntese concisa dos achados" in config.system_instructions.sections[0].content.lower()


@pytest.mark.asyncio
async def test_maestro_stream_bounded_read_does_not_create_investigation_without_child(
    database, monkeypatch
):
    monkeypatch.setattr("app.services.maestro_agent.settings.DEEP_ANALYSIS_ENABLED", True)
    db = database()
    _seed(db)
    db.add(WorkspaceConversation(id="conv-direct-148", workspace_id="ws-148", title="Direct read"))
    db.add(
        WorkspaceTurn(
            id="root-direct-148",
            workspace_id="ws-148",
            conversation_id="conv-direct-148",
            trajectory_id="root-direct-148",
            trajectory_kind="main",
            sdk_trajectory_id="agy-main-direct-148",
            outcome_status="running",
        )
    )
    db.commit()
    db.close()

    class _RuntimeWithoutChild:
        def can_resume_child_trajectory(self, _provider_ref: str) -> bool:
            return False

        async def stream_run(self, context, persistence=None):
            assert "investigation_trajectory_plan" not in context.metadata
            yield AgentEvent(AgentEventType.MESSAGE, {"text": "garantia confirmada"})

    service = MaestroAgentService(
        llm=object(),
        session_factory=database,
        authorization_policy=PermitAllAuthorizationPolicy(),
        runtime=_RuntimeWithoutChild(),
    )
    context = AgentInputContext(
        workspace_id="ws-148",
        workspace_type="pesquisa_precos",
        descricao_necessidade="Aquisição de notebooks",
        criterios={"objeto": "notebook"},
        maestro_instructions="",
        user_message="O edital exige garantia de 36 meses?",
        metadata={
            "conversation_id": "conv-direct-148",
            "turn_id": "root-direct-148",
            "focused_candidate_id": 1481,
            "active_referential_revision": "rev-148",
            "workspace_context": {"focus_packet": _packet().to_dict()},
        },
    )

    events = [event async for event in service.stream_run(context)]

    assert [event.payload.get("text") for event in events] == ["garantia confirmada"]
    check_db = database()
    assert check_db.query(WorkspaceInvestigation).count() == 0
    assert check_db.query(InvestigationTrajectoryRow).count() == 0
    check_db.close()


@pytest.mark.asyncio
async def test_maestro_stream_links_runtime_child_to_investigation(database, monkeypatch):
    monkeypatch.setattr("app.services.maestro_agent.settings.DEEP_ANALYSIS_ENABLED", True)
    db = database()
    _seed(db)
    db.add(WorkspaceConversation(id="conv-stream-148", workspace_id="ws-148", title="Deep analysis"))
    db.add(
        WorkspaceTurn(
            id="root-stream-148",
            workspace_id="ws-148",
            conversation_id="conv-stream-148",
            trajectory_id="root-stream-148",
            trajectory_kind="main",
            sdk_trajectory_id="agy-main-stream-148",
            outcome_status="running",
        )
    )
    db.commit()
    investigation = _open_investigation(
        db,
        InvestigationCases(PermitAllAuthorizationPolicy(), dossier_cases=_DossierStub(_packet())),
        ExecutionContext.system("ws-148", subject="test-148"),
    )
    investigation_id = investigation.id
    db.close()

    class _RuntimeWithChild:
        def can_resume_child_trajectory(self, _provider_ref: str) -> bool:
            return False

        async def stream_run(self, context, persistence=None):
            child_db = database()
            WorkspaceTrajectoryService(child_db).ensure_child(
                "ws-148",
                "root-stream-148",
                "conv-stream-148",
                sdk_trajectory_id="agy-child-stream-148",
                label="deep-document-analysis",
            )
            child_db.close()
            yield AgentEvent(AgentEventType.MESSAGE, {"text": "análise concluída"})

    service = MaestroAgentService(
        llm=object(),
        session_factory=database,
        authorization_policy=PermitAllAuthorizationPolicy(),
        runtime=_RuntimeWithChild(),
    )
    context = AgentInputContext(
        workspace_id="ws-148",
        workspace_type="pesquisa_precos",
        descricao_necessidade="Aquisição de notebooks",
        criterios={"objeto": "notebook"},
        maestro_instructions="",
        user_message="Faça uma análise profunda dos documentos deste candidato.",
        metadata={
            "conversation_id": "conv-stream-148",
            "turn_id": "root-stream-148",
            "investigation_id": investigation_id,
            "focused_candidate_id": 1481,
            "active_referential_revision": "rev-148",
            "workspace_context": {"focus_packet": _packet().to_dict()},
        },
    )

    events = [event async for event in service.stream_run(context)]

    assert [event.payload.get("text") for event in events] == ["análise concluída"]
    check_db = database()
    investigation = check_db.query(WorkspaceInvestigation).one()
    trajectory = check_db.query(InvestigationTrajectoryRow).one()
    assert trajectory.investigation_id == investigation.id
    assert trajectory.candidate_id == 1481
    assert trajectory.child_turn_id is not None
    check_db.close()


@pytest.mark.asyncio
async def test_maestro_stream_falls_back_to_successor_when_proven_resume_fails(
    database, monkeypatch
):
    monkeypatch.setattr("app.services.maestro_agent.settings.DEEP_ANALYSIS_ENABLED", True)
    db = database()
    _seed(db)
    db.add(WorkspaceConversation(id="conv-resume-148", workspace_id="ws-148", title="Resume"))
    db.add(
        WorkspaceTurn(
            id="root-resume-148",
            workspace_id="ws-148",
            conversation_id="conv-resume-148",
            trajectory_id="root-resume-148",
            trajectory_kind="main",
            sdk_trajectory_id="agy-main-resume-148",
            outcome_status="running",
        )
    )
    cases = InvestigationCases(
        PermitAllAuthorizationPolicy(), dossier_cases=_DossierStub(_packet())
    )
    execution_context = ExecutionContext.system("ws-148", subject="test-148")
    investigation = _open_investigation(db, cases, execution_context)
    prior = cases.link_trajectory(
        db,
        execution_context,
        LinkInvestigationTrajectoryRequest(
            workspace_id="ws-148",
            investigation_id=investigation.id,
            trajectory_id="child-resumable-148",
            purpose="investigate",
            candidate_id=1481,
            provider_trajectory_ref="agy-resumable-148",
            continuation_status=TrajectoryContinuationStatus.RESUMABLE,
        ),
    )
    db.close()

    class _RuntimeWhoseResumeDisappears:
        def __init__(self):
            self.modes = []

        def can_resume_child_trajectory(self, _provider_ref: str) -> bool:
            return True

        async def stream_run(self, context, persistence=None):
            plan = context.metadata["investigation_trajectory_plan"]
            self.modes.append(plan.mode)
            if plan.mode is InvestigationTrajectoryMode.RESUME:
                raise TrajectoryResumeUnavailable("provider storage disappeared")
            child_db = database()
            WorkspaceTrajectoryService(child_db).ensure_child(
                "ws-148",
                "root-resume-148",
                "conv-resume-148",
                sdk_trajectory_id="agy-successor-148",
                label="deep-document-analysis",
            )
            child_db.close()
            yield AgentEvent(AgentEventType.MESSAGE, {"text": "continuação concluída"})

    runtime = _RuntimeWhoseResumeDisappears()
    service = MaestroAgentService(
        llm=object(),
        session_factory=database,
        authorization_policy=PermitAllAuthorizationPolicy(),
        runtime=runtime,
    )
    context = AgentInputContext(
        workspace_id="ws-148",
        workspace_type="pesquisa_precos",
        descricao_necessidade="Aquisição de notebooks",
        criterios={"objeto": "notebook"},
        maestro_instructions="",
        user_message="Continue a investigação nos documentos restantes.",
        metadata={
            "conversation_id": "conv-resume-148",
            "turn_id": "root-resume-148",
            "focused_candidate_id": 1481,
            "active_referential_revision": "rev-148",
            "investigation_id": investigation.id,
            "workspace_context": {"focus_packet": _packet().to_dict()},
        },
    )

    events = [event async for event in service.stream_run(context)]

    assert runtime.modes == [
        InvestigationTrajectoryMode.RESUME,
        InvestigationTrajectoryMode.SUCCESSOR,
    ]
    assert [event.payload.get("text") for event in events] == ["continuação concluída"]
    check_db = database()
    rows = check_db.query(InvestigationTrajectoryRow).order_by(
        InvestigationTrajectoryRow.first_activity_at.asc()
    ).all()
    assert len(rows) == 2
    successor = next(row for row in rows if row.id != prior.id)
    assert successor.predecessor_trajectory_id == prior.id
    assert successor.replacement_reason == "provider continuation unavailable"
    check_db.close()


@pytest.mark.asyncio
async def test_maestro_recovers_explicitly_referenced_investigation_from_conversation_turn(
    database, monkeypatch
):
    monkeypatch.setattr("app.services.maestro_agent.settings.DEEP_ANALYSIS_ENABLED", True)
    db = database()
    _seed(db)
    db.add(WorkspaceConversation(id="conv-continuity-148", workspace_id="ws-148", title="Continuity"))
    for root_id in ("root-prior-148", "root-followup-148"):
        db.add(
            WorkspaceTurn(
                id=root_id,
                workspace_id="ws-148",
                conversation_id="conv-continuity-148",
                trajectory_id=root_id,
                trajectory_kind="main",
                outcome_status="running",
            )
        )
    db.commit()
    child = WorkspaceTrajectoryService(db).ensure_child(
        "ws-148",
        "root-prior-148",
        "conv-continuity-148",
        sdk_trajectory_id="agy-prior-continuity-148",
    )
    cases = InvestigationCases(
        PermitAllAuthorizationPolicy(), dossier_cases=_DossierStub(_packet())
    )
    execution_context = ExecutionContext.system("ws-148", subject="test-148")
    investigation = _open_investigation(db, cases, execution_context)
    cases.link_trajectory(
        db,
        execution_context,
        LinkInvestigationTrajectoryRequest(
            workspace_id="ws-148",
            investigation_id=investigation.id,
            trajectory_id=child.trajectory_id,
            purpose="investigate",
            candidate_id=1481,
            conversation_id="conv-continuity-148",
            root_turn_id="root-prior-148",
            child_turn_id=child.id,
            provider_trajectory_ref="agy-prior-continuity-148",
            continuation_status=TrajectoryContinuationStatus.CHECKPOINT_ONLY,
        ),
    )
    db.close()

    class _RuntimeCapturingPlan:
        def __init__(self):
            self.plan = None

        def can_resume_child_trajectory(self, _provider_ref: str) -> bool:
            return False

        async def stream_run(self, context, persistence=None):
            self.plan = context.metadata.get("investigation_trajectory_plan")
            yield AgentEvent(AgentEventType.MESSAGE, {"text": "continuidade recuperada"})

    runtime = _RuntimeCapturingPlan()
    service = MaestroAgentService(
        llm=object(),
        session_factory=database,
        authorization_policy=PermitAllAuthorizationPolicy(),
        runtime=runtime,
    )
    context = AgentInputContext(
        workspace_id="ws-148",
        workspace_type="pesquisa_precos",
        descricao_necessidade="Aquisição de notebooks",
        criterios={"objeto": "notebook"},
        maestro_instructions="",
        user_message="Continue a investigação nos documentos restantes.",
        metadata={
            "conversation_id": "conv-continuity-148",
            "turn_id": "root-followup-148",
            "investigation_id": investigation.id,
            "focused_candidate_id": 1481,
            "active_referential_revision": "rev-148",
            "workspace_context": {"focus_packet": _packet().to_dict()},
        },
    )

    events = [event async for event in service.stream_run(context)]

    assert [event.payload.get("text") for event in events] == ["continuidade recuperada"]
    assert runtime.plan is not None
    assert runtime.plan.investigation_id == investigation.id
    assert runtime.plan.mode is InvestigationTrajectoryMode.SUCCESSOR


@pytest.mark.asyncio
async def test_existing_investigation_keeps_bounded_question_in_maestro_loop(
    database, monkeypatch
):
    monkeypatch.setattr("app.services.maestro_agent.settings.DEEP_ANALYSIS_ENABLED", True)
    db = database()
    _seed(db)
    db.add(WorkspaceConversation(id="conv-adaptive-148", workspace_id="ws-148", title="Adaptive"))
    db.add(
        WorkspaceTurn(
            id="root-adaptive-148",
            workspace_id="ws-148",
            conversation_id="conv-adaptive-148",
            trajectory_id="root-adaptive-148",
            trajectory_kind="main",
            outcome_status="running",
        )
    )
    cases = InvestigationCases(
        PermitAllAuthorizationPolicy(), dossier_cases=_DossierStub(_packet())
    )
    execution_context = ExecutionContext.system("ws-148", subject="test-148")
    investigation = _open_investigation(db, cases, execution_context)
    cases.link_trajectory(
        db,
        execution_context,
        LinkInvestigationTrajectoryRequest(
            workspace_id="ws-148",
            investigation_id=investigation.id,
            trajectory_id="child-adaptive-148",
            purpose="investigate",
            candidate_id=1481,
            provider_trajectory_ref="agy-adaptive-148",
            continuation_status=TrajectoryContinuationStatus.RESUMABLE,
        ),
    )
    db.close()

    class _RuntimeForBoundedRead:
        def __init__(self):
            self.mode = None

        def can_resume_child_trajectory(self, _provider_ref: str) -> bool:
            return True

        async def stream_run(self, context, persistence=None):
            self.mode = context.metadata["investigation_trajectory_plan"].mode
            yield AgentEvent(AgentEventType.MESSAGE, {"text": "resposta limitada"})

    runtime = _RuntimeForBoundedRead()
    service = MaestroAgentService(
        llm=object(),
        session_factory=database,
        authorization_policy=PermitAllAuthorizationPolicy(),
        runtime=runtime,
    )
    context = AgentInputContext(
        workspace_id="ws-148",
        workspace_type="pesquisa_precos",
        descricao_necessidade="Aquisição de notebooks",
        criterios={"objeto": "notebook"},
        maestro_instructions="",
        user_message="O edital exige garantia de 36 meses?",
        metadata={
            "conversation_id": "conv-adaptive-148",
            "turn_id": "root-adaptive-148",
            "focused_candidate_id": 1481,
            "investigation_id": investigation.id,
            "workspace_context": {"focus_packet": _packet().to_dict()},
        },
    )

    events = [event async for event in service.stream_run(context)]

    assert [event.payload.get("text") for event in events] == ["resposta limitada"]
    assert runtime.mode is InvestigationTrajectoryMode.DIRECT_READ


@pytest.mark.asyncio
async def test_resume_failure_refreshes_focus_packet_before_successor(
    database, monkeypatch
):
    monkeypatch.setattr("app.services.maestro_agent.settings.DEEP_ANALYSIS_ENABLED", True)
    db = database()
    _seed(db)
    db.add(WorkspaceConversation(id="conv-refresh-148", workspace_id="ws-148", title="Refresh"))
    db.add(
        WorkspaceTurn(
            id="root-refresh-148",
            workspace_id="ws-148",
            conversation_id="conv-refresh-148",
            trajectory_id="root-refresh-148",
            trajectory_kind="main",
            outcome_status="running",
        )
    )
    cases = InvestigationCases(
        PermitAllAuthorizationPolicy(), dossier_cases=_DossierStub(_packet())
    )
    execution_context = ExecutionContext.system("ws-148", subject="test-148")
    investigation = _open_investigation(db, cases, execution_context)
    cases.link_trajectory(
        db,
        execution_context,
        LinkInvestigationTrajectoryRequest(
            workspace_id="ws-148",
            investigation_id=investigation.id,
            trajectory_id="child-refresh-148",
            purpose="investigate",
            candidate_id=1481,
            provider_trajectory_ref="agy-refresh-148",
            continuation_status=TrajectoryContinuationStatus.RESUMABLE,
        ),
    )
    db.close()

    refreshed = _packet().to_dict()
    refreshed["evidence"] = [
        {
            "source_identity": "pncp:contratacao:1:documento:refresh",
            "evidence_quote": "Evidência admitida durante a tentativa de retomada.",
            "verified": True,
        }
    ]
    dossier_calls = []

    def refreshed_focus_packet(self, db, context, workspace_id, candidate_id):
        dossier_calls.append((workspace_id, candidate_id))
        return FocusPacket(**refreshed)

    monkeypatch.setattr(
        "app.candidate_dossier.CandidateDossierCases.focus_packet",
        refreshed_focus_packet,
    )

    class _RuntimeWithStaleResume:
        def __init__(self):
            self.plans = []

        def can_resume_child_trajectory(self, _provider_ref: str) -> bool:
            return True

        async def stream_run(self, context, persistence=None):
            plan = context.metadata["investigation_trajectory_plan"]
            self.plans.append(plan)
            if plan.mode is InvestigationTrajectoryMode.RESUME:
                raise TrajectoryResumeUnavailable("provider storage disappeared")
            yield AgentEvent(AgentEventType.MESSAGE, {"text": "sucessor atualizado"})

    runtime = _RuntimeWithStaleResume()
    service = MaestroAgentService(
        llm=object(),
        session_factory=database,
        authorization_policy=PermitAllAuthorizationPolicy(),
        runtime=runtime,
    )
    context = AgentInputContext(
        workspace_id="ws-148",
        workspace_type="pesquisa_precos",
        descricao_necessidade="Aquisição de notebooks",
        criterios={"objeto": "notebook"},
        maestro_instructions="",
        user_message="Continue a investigação nos documentos restantes.",
        metadata={
            "conversation_id": "conv-refresh-148",
            "turn_id": "root-refresh-148",
            "focused_candidate_id": 1481,
            "investigation_id": investigation.id,
            "workspace_context": {"focus_packet": _packet().to_dict()},
        },
    )

    events = [event async for event in service.stream_run(context)]

    assert [event.payload.get("text") for event in events] == ["sucessor atualizado"]
    assert [plan.mode for plan in runtime.plans] == [
        InvestigationTrajectoryMode.RESUME,
        InvestigationTrajectoryMode.SUCCESSOR,
    ]
    assert dossier_calls == [("ws-148", 1481)]
    assert (
        runtime.plans[-1].focus_packet["evidence"][0]["source_identity"]
        == "pncp:contratacao:1:documento:refresh"
    )


def test_child_tools_follow_investigation_admission_over_current_workspace_mode(database):
    import json

    db = database()
    _seed(db)
    cases = InvestigationCases(
        PermitAllAuthorizationPolicy(),
        dossier_cases=_DossierStub(_packet(capability="benchmarking")),
    )
    context = ExecutionContext.system("ws-148", subject="test-148")
    investigation = cases.start(
        db,
        context,
        InvestigationStartRequest(
            workspace_id="ws-148",
            mission="Comparar exigências documentais",
            origin=InvestigationOrigin.USER_CHAT,
            primary_capability="benchmarking",
            summary_line="Benchmark documental",
            candidate_ids=(1481,),
        ),
    )
    plan = cases.prepare_trajectory(
        db,
        context,
        PrepareInvestigationTrajectoryRequest(
            workspace_id="ws-148",
            investigation_id=investigation.id,
            question="Compare os documentos.",
            candidate_id=1481,
            intent=InvestigationTrajectoryIntent.FOCUSED_CHILD,
        ),
    )

    def contratacao_detalhes():
        return None

    def documento_ler():
        return None

    def extrair_tabela_de_precos():
        return None

    def comparar_candidato():
        return None

    config = WorkspaceAgentRuntime._deep_analysis_subagent(
        [
            contratacao_detalhes,
            documento_ler,
            extrair_tabela_de_precos,
            comparar_candidato,
        ],
        trajectory_plan=plan,
        capability="pesquisa_precos",
    )

    assert {tool.__name__ for tool in config.tools} == {
        "contratacao_detalhes",
        "documento_ler",
    }
    child_focus = json.loads(config.system_instructions.sections[-1].content)
    assert child_focus["capability"] == "benchmarking"


def test_native_child_registration_has_no_workspace_turn_dependency(database, monkeypatch):
    db = database()
    _seed(db)
    db.add(WorkspaceConversation(id="native-conv-148", workspace_id="ws-148", title="Native"))
    db.commit()
    cases = InvestigationCases(
        PermitAllAuthorizationPolicy(), dossier_cases=_DossierStub(_packet())
    )
    context = ExecutionContext.system("ws-148", subject="native-test")
    investigation = _open_investigation(db, cases, context)
    plan = cases.prepare_trajectory(
        db, context, PrepareInvestigationTrajectoryRequest(
            workspace_id="ws-148", investigation_id=investigation.id,
            question="Analise os documentos.", candidate_id=1481,
            intent=InvestigationTrajectoryIntent.FOCUSED_CHILD,
        )
    )
    cases.checkpoint(db, context, CreateInvestigationCheckpointRequest(
        workspace_id="ws-148", investigation_id=investigation.id,
        reason="handoff", state=CheckpointState(progress=("Edital localizado.",)),
    ))

    def unexpected(*args, **kwargs):
        pytest.fail("Native trajectory must not read generic WorkspaceTurn")
    monkeypatch.setattr(cases._workspace_reads, "runtime_turn_snapshot", unexpected)
    monkeypatch.setattr(cases._workspace_reads, "child_runtime_turns", unexpected)

    def register(conversation_id="native-conv-148"):
        return cases.register_runtime_children(
            db, context, plan, conversation_id=conversation_id,
            native_trajectory_ids=("agy-native-child-private",),
        )

    first = register()
    second = register()
    assert len(first) == len(second) == 1
    assert first[0].id == second[0].id
    assert first[0].id != "agy-native-child-private"
    assert first[0].conversation_id == "native-conv-148"
    assert first[0].root_turn_id is None and first[0].child_turn_id is None
    assert first[0].continuation_status is TrajectoryContinuationStatus.CHECKPOINT_ONLY
    checkpoints = cases.list_checkpoints(db, context, "ws-148", investigation.id)
    assert len(checkpoints) == 2
    assert "Edital localizado." in checkpoints[-1].state.progress
    assert checkpoints[-1].trajectory_id == first[0].id
    assert checkpoints[-1].turn_id is None
    with pytest.raises(ValueError, match="Conversa"):
        register("missing-conversation")
