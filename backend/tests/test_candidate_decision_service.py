import io
import json
import zipfile
from datetime import datetime, timezone

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.models import Base
from app.db.workspace_models import Workspace, WorkspaceCandidate
from app.db.candidate_decision_models import (
    CandidateDecisionEvent,
    CandidateDecisionState,
)
from app.services.candidate_decision_service import CandidateDecisionService


@pytest.fixture
def db_session():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine)
    session = Session()
    yield session
    session.close()


@pytest.fixture
def workspace(db_session):
    workspace = Workspace(
        id="workspace-decisions",
        descricao_necessidade="Computadores",
        criterios_json="{}",
    )
    db_session.add(workspace)
    db_session.add_all(
        [
            WorkspaceCandidate(
                id=1,
                workspace_id=workspace.id,
                numero_controle_pncp="111-1/2026",
                title="Computador A",
                es_rank=2,
            ),
            WorkspaceCandidate(
                id=2,
                workspace_id=workspace.id,
                numero_controle_pncp="111-2/2026",
                title="Computador B",
                es_rank=1,
            ),
            WorkspaceCandidate(
                id=3,
                workspace_id=workspace.id,
                numero_controle_pncp="111-3/2026",
                title="Computador C",
                es_rank=3,
            ),
        ]
    )
    db_session.commit()
    return workspace


def test_quick_discard_does_not_block_semantic_review_or_user_override(
    db_session, workspace
):
    service = CandidateDecisionService()

    service.record_quick_viability(
        db_session,
        workspace.id,
        1,
        status="discarded",
        reason="proposal_closed",
    )
    service.record_semantic_triage(
        db_session,
        workspace.id,
        1,
        result="MATCH",
        rationale="The item scope remains comparable despite the fast signal.",
        referential_revision="rev-1",
    )
    state = service.set_user_disposition(
        db_session,
        workspace.id,
        1,
        disposition="prioritized",
        reason="Review this historical source manually.",
        actor="user-7",
        referential_revision="rev-1",
    )

    assert state.quick_viability == "discarded"
    assert state.semantic_triage == "MATCH"
    assert state.semantic_triage_rationale.startswith("The item scope")
    assert state.user_disposition == "prioritized"
    assert state.disposition_actor == "user-7"
    assert state.disposition_reason.startswith("Review")
    assert db_session.query(CandidateDecisionEvent).count() == 3


def test_alias_merge_preserves_explicit_user_disposition_per_dimension(
    db_session, workspace
):
    service = CandidateDecisionService()
    parent = db_session.get(WorkspaceCandidate, 1)
    alias = db_session.get(WorkspaceCandidate, 2)
    parent_state = CandidateDecisionState(
        workspace_id=workspace.id,
        candidate_id=parent.id,
        quick_viability="unknown",
        semantic_triage="unknown",
        user_disposition="excluded",
        disposition_reason="decisão humana",
        disposition_actor="user-1",
        disposition_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
        disposition_referential_revision="rev-1",
        analysis_lifecycle="not_started",
        evidence_eligibility="unknown",
        current_referential_revision="rev-1",
    )
    alias_state = CandidateDecisionState(
        workspace_id=workspace.id,
        candidate_id=alias.id,
        quick_viability="viable",
        quick_viability_reason="metadados",
        quick_viability_at=datetime(2026, 1, 2, 9, tzinfo=timezone.utc),
        semantic_triage="MATCH",
        semantic_triage_rationale="semântica",
        semantic_triage_at=datetime(2026, 1, 2, 10, tzinfo=timezone.utc),
        semantic_triage_referential_revision="rev-2",
        user_disposition="neutral",
        analysis_lifecycle="completed",
        analysis_lifecycle_reason="análise pronta",
        analysis_lifecycle_at=datetime(2026, 1, 2, 11, tzinfo=timezone.utc),
        analysis_lifecycle_referential_revision="rev-2",
        evidence_eligibility="eligible",
        evidence_eligibility_reason="fonte válida",
        evidence_eligibility_at=datetime(2026, 1, 2, 12, tzinfo=timezone.utc),
        evidence_eligibility_referential_revision="rev-2",
        current_referential_revision="rev-2",
    )
    event = CandidateDecisionEvent(
        workspace_id=workspace.id,
        candidate_id=alias.id,
        dimension="semantic_triage",
        new_value="MATCH",
        occurred_at=datetime(2026, 1, 2, 10, tzinfo=timezone.utc),
    )
    db_session.add_all([parent_state, alias_state, event])
    db_session.commit()
    alias.merged_into_candidate_id = parent.id
    db_session.commit()

    service.merge_candidate_alias(db_session, workspace.id, alias.id, parent.id)
    db_session.commit()

    merged = service.get_state(db_session, workspace.id, parent.id)
    assert merged.user_disposition == "excluded"
    assert merged.disposition_reason == "decisão humana"
    assert merged.disposition_actor == "user-1"
    assert merged.quick_viability == "viable"
    assert merged.semantic_triage == "MATCH"
    assert merged.analysis_lifecycle == "completed"
    assert merged.evidence_eligibility == "eligible"
    assert (
        db_session.query(CandidateDecisionState)
        .filter_by(workspace_id=workspace.id, candidate_id=alias.id)
        .count()
        == 0
    )
    assert [row.candidate_id for row in service.list_events(db_session, workspace.id, parent.id)] == [
        alias.id
    ]


def test_user_exclusion_is_reversible_and_scheduler_keeps_machine_state(
    db_session, workspace
):
    service = CandidateDecisionService()
    service.record_semantic_triage(
        db_session,
        workspace.id,
        1,
        result="MATCH",
        rationale="Strong match",
        referential_revision="rev-1",
    )
    service.set_user_disposition(
        db_session,
        workspace.id,
        1,
        disposition="excluded",
        reason="Wrong delivery region",
        actor="user-7",
        referential_revision="rev-1",
    )

    assert [candidate.id for candidate in service.schedule_candidates(db_session, workspace.id)] == [
        2,
        3,
    ]
    reintroduced = service.set_user_disposition(
        db_session,
        workspace.id,
        1,
        disposition="prioritized",
        reason="User confirmed it should return to the queue.",
        actor="user-7",
        referential_revision="rev-1",
    )
    scheduled_ids = [candidate.id for candidate in service.schedule_candidates(db_session, workspace.id)]

    assert reintroduced.semantic_triage == "MATCH"
    assert scheduled_ids[0] == 1
    assert scheduled_ids == [1, 2, 3]


def test_scheduler_orders_intent_priority_triage_then_natural_pncp_order(
    db_session, workspace
):
    service = CandidateDecisionService()
    service.record_semantic_triage(db_session, workspace.id, 1, "PARTIAL", "partial", "rev-1")
    service.record_semantic_triage(db_session, workspace.id, 2, "MATCH", "match", "rev-1")
    service.set_user_disposition(
        db_session, workspace.id, 3, "prioritized", "Needs review", "user-7", "rev-1"
    )

    assert [c.id for c in service.schedule_candidates(db_session, workspace.id)] == [3, 2, 1]
    assert [
        c.id
        for c in service.schedule_candidates(
            db_session, workspace.id, explicit_current_intent=[1]
        )
    ] == [1, 3, 2]


def test_cohort_is_independent_from_eligibility_and_can_download_files(
    db_session, workspace
):

    service = CandidateDecisionService(
        file_provider=lambda candidate: {
            1: [("first.pdf", b"first")],
            2: [("second.pdf", b"second")],
        }.get(candidate.id, [])
    )
    service.set_evidence_eligibility(
        db_session, workspace.id, 1, "ineligible", "Only a partial match", "rev-1"
    )
    cohort = service.create_cohort(
        db_session, workspace.id, "Review together", [1, 2], created_by="user-7"
    )
    assert service.get_cohort_candidate_ids(db_session, cohort.id) == [1, 2]

    zip_result = service.download_cohort_zip(db_session, cohort.id)
    assert zip_result is not None
    zip_bytes, filename = zip_result
    assert filename.startswith("cohort_")
    with zipfile.ZipFile(io.BytesIO(zip_bytes)) as archive:
        assert sorted(archive.namelist()) == ["1_first.pdf", "2_second.pdf"]
        assert archive.read("1_first.pdf") == b"first"


def test_report_freeze_preserves_exact_sample_reasons_and_revision(
    db_session, workspace
):
    service = CandidateDecisionService()
    report = service.freeze_report_sample(
        db_session,
        workspace.id,
        candidate_ids=[2, 1],
        exclusion_reasons={1: "user_excluded"},
        referential_revision="rev-1",
        created_by="user-7",
    )
    db_session.query(WorkspaceCandidate).filter_by(id=2).one().title = "Changed later"
    db_session.commit()

    loaded = service.get_frozen_report(db_session, report.id)
    assert loaded["referential_revision"] == "rev-1"
    assert loaded["candidate_ids"] == [2, 1]
    assert loaded["entries"][0]["included"] is True
    assert loaded["entries"][1]["included"] is False
    assert loaded["entries"][1]["exclusion_reason"] == "user_excluded"
    assert loaded["entries"][0]["candidate_snapshot"]["title"] == "Computador B"


def test_referential_revision_marks_current_interpretation_stale_without_mutating_report(
    db_session, workspace
):
    service = CandidateDecisionService()
    service.record_semantic_triage(db_session, workspace.id, 1, "MATCH", "old", "rev-1")
    service.set_evidence_eligibility(db_session, workspace.id, 1, "eligible", "old", "rev-1")
    report = service.freeze_report_sample(
        db_session, workspace.id, [1], referential_revision="rev-1"
    )

    service.advance_referential_revision(db_session, workspace.id, "rev-2")
    state = service.get_state(db_session, workspace.id, 1)
    old_report = service.get_frozen_report(db_session, report.id)

    assert state.analysis_lifecycle == "stale"
    assert state.evidence_eligibility == "unknown"
    assert state.current_referential_revision == "rev-2"
    assert old_report["referential_revision"] == "rev-1"
    assert old_report["entries"][0]["candidate_snapshot"]["semantic_triage"] == "MATCH"


def test_state_payload_and_eligible_set_are_separate_from_focus_and_cohort(
    db_session, workspace
):
    service = CandidateDecisionService()
    state = service.record_quick_discard(
        db_session,
        workspace.id,
        1,
        discarded=True,
        reason="old metadata",
    )
    service.set_evidence_eligibility(
        db_session, workspace.id, 1, True, "Verified source", "rev-1"
    )
    service.set_evidence_eligibility(
        db_session, workspace.id, 2, "ineligible", "No source", "rev-1"
    )

    payload = service.state_payload(service.get_state(db_session, workspace.id, 1))
    eligible_ids = [
        candidate.id
        for candidate in service.get_eligible_evidence_candidates(db_session, workspace.id)
    ]

    assert payload["quick_viability"] == "discarded"
    assert payload["user_disposition"] == "neutral"
    assert eligible_ids == [1]
