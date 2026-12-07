"""Boundary export from application snapshots to the independent eval schema."""

from __future__ import annotations

import copy
import hashlib
import json
from datetime import date, datetime, timezone
from typing import Any, Mapping, Optional, Sequence


def _json_value(value: Any) -> Any:
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, Mapping):
        return {str(key): _json_value(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_json_value(item) for item in value]
    return value


def _source_id(identity: str) -> str:
    digest = hashlib.sha256(identity.encode("utf-8")).hexdigest()[:20]
    return f"src-{digest}"


def _source_identity(observation: Mapping[str, Any]) -> str:
    for key in ("source_identity", "source_reference", "source_url", "source_document_id"):
        value = observation.get(key)
        if value:
            return str(value)
    return f"observation:{observation.get('id')}"


def _list_field(snapshot: Mapping[str, Any], *keys: str) -> list[Any]:
    for key in keys:
        value = snapshot.get(key)
        if isinstance(value, list):
            return copy.deepcopy(value)
    return []


def _normalize_status(assessment: Mapping[str, Any]) -> str:
    status = str(assessment.get("comparability_status") or "").strip().lower()
    if status == "direct":
        return "accepted"
    if status == "partial":
        return "partial"
    return "rejected"


def _latest_by_assessment(
    transformations: Sequence[Mapping[str, Any]],
) -> dict[str, Mapping[str, Any]]:
    latest: dict[str, Mapping[str, Any]] = {}
    for transformation in transformations:
        assessment_id = str(transformation.get("assessment_id") or "")
        if assessment_id:
            latest[assessment_id] = transformation
    return latest


def _transform_payload(
    transformation: Optional[Mapping[str, Any]],
    evidence_ids: list[str],
) -> Optional[dict[str, Any]]:
    if not transformation:
        return None
    divisors = list(transformation.get("divisors") or [])
    return {
        "operation": "divide" if divisors else "declared",
        "source_value": transformation.get("source_value"),
        "divisors": divisors,
        "result": transformation.get("result"),
        "source_unit": transformation.get("source_basis"),
        "target_unit": transformation.get("target_basis"),
        "evidence_ids": list(evidence_ids),
        "formula": transformation.get("formula"),
        "provenance": transformation.get("provenance"),
        "source_evidence": _json_value(transformation.get("evidence") or []),
        "statistical_admission_state": transformation.get("statistical_admission_state"),
    }


def build_evaluation_packet_payload(
    *,
    case_id: str,
    run_id: str,
    captured_at: datetime | str,
    source_type: str,
    referential_revision_id: str,
    referential_snapshot: Mapping[str, Any],
    targets: Sequence[Mapping[str, Any]],
    observations: Sequence[Mapping[str, Any]],
    assessments: Sequence[Mapping[str, Any]],
    transformations: Sequence[Mapping[str, Any]],
    final_answer: Optional[str],
    metadata: Optional[Mapping[str, Any]] = None,
    deterministic_output: Optional[Mapping[str, Any]] = None,
) -> dict[str, Any]:
    """Build a JSON-safe packet without retaining live ORM objects."""

    captured_at_value = (
        captured_at.isoformat() if isinstance(captured_at, datetime) else str(captured_at)
    )
    metadata_payload: dict[str, Any] = (
        _json_value(metadata) if metadata else {}
    )
    metadata_payload.update(
        {
            "case_id": str(case_id),
            "run_id": str(run_id),
            "captured_at": captured_at_value,
            "source_type": str(source_type),
        }
    )

    source_rows: dict[str, dict[str, Any]] = {}
    observation_rows: list[dict[str, Any]] = []
    evidence_rows: list[dict[str, Any]] = []
    evidence_by_observation: dict[str, list[str]] = {}
    source_id_by_observation: dict[str, str] = {}

    for observation in observations:
        observation_id = str(observation.get("id") or observation.get("observation_id") or "")
        if not observation_id:
            raise ValueError("captured observation requires id")
        identity = _source_identity(observation)
        source_id = _source_id(identity)
        source_id_by_observation[observation_id] = source_id
        source_rows.setdefault(
            source_id,
            {
                "source_id": source_id,
                "identity": identity,
                "locator": observation.get("source_reference")
                or observation.get("source_url")
                or observation.get("source_document_id"),
                "title": observation.get("source_document_name") or identity,
                "url": observation.get("source_url"),
                "kind": observation.get("source_kind"),
            },
        )

        evidence_ids: list[str] = []
        quote = observation.get("evidence_quote")
        if quote:
            evidence_id = f"ev-{observation_id}"
            evidence_ids.append(evidence_id)
            evidence_rows.append(
                {
                    "evidence_id": evidence_id,
                    "source_id": source_id,
                    "observation_id": observation_id,
                    "locator": observation.get("evidence_locator")
                    or observation.get("evidence_page")
                    or observation.get("source_reference"),
                    "quote": quote,
                    "document_id": observation.get("source_document_id"),
                    "document_name": observation.get("source_document_name"),
                }
            )
        evidence_by_observation[observation_id] = evidence_ids
        observation_rows.append(
            {
                "observation_id": observation_id,
                "source_id": source_id,
                "description": observation.get("description"),
                "unit": observation.get("unit"),
                "quantity": observation.get("quantity"),
                "unit_price": observation.get("unit_price"),
                "total_price": observation.get("total_price"),
                "period": observation.get("period"),
                "observed_at": _json_value(observation.get("observed_at")),
                "price_basis": observation.get("price_basis"),
                "verification_state": observation.get("verification_state"),
                "evidence_ids": evidence_ids,
            }
        )

    transformations_by_assessment = _latest_by_assessment(transformations)
    # Assessments are append-only history.  Freeze the effective state at the
    # capture boundary: the last assessment for each observation/target pair.
    # A legacy missing target remains None rather than being guessed.
    latest_assessments: dict[tuple[str, Optional[str]], Mapping[str, Any]] = {}
    for assessment in assessments:
        observation_id = str(assessment.get("observation_id") or "")
        target_value = assessment.get("reference_target_key") or assessment.get("target_id")
        target_id = str(target_value) if target_value not in (None, "") else None
        if not observation_id:
            raise ValueError("captured assessment requires observation_id")
        latest_assessments[(observation_id, target_id)] = assessment

    decision_rows: list[dict[str, Any]] = []
    for assessment in latest_assessments.values():
        decision_id = str(assessment.get("id") or assessment.get("decision_id") or "")
        observation_id = str(assessment.get("observation_id") or "")
        target_value = assessment.get("reference_target_key") or assessment.get("target_id")
        target_id = str(target_value) if target_value not in (None, "") else None
        if not decision_id or not observation_id:
            raise ValueError("captured assessment requires id and observation_id")
        transformation = transformations_by_assessment.get(decision_id)
        evidence_ids = evidence_by_observation.get(observation_id, [])
        decision_rows.append(
            {
                "decision_id": decision_id,
                "observation_id": observation_id,
                "target_id": target_id,
                "status": _normalize_status(assessment),
                "comparability_status": assessment.get("comparability_status"),
                "eligible_for_statistics": bool(
                    assessment.get("eligible_for_statistics", False)
                ),
                "score": assessment.get("score"),
                "rationale": assessment.get("rationale"),
                "dimension_scores": _json_value(assessment.get("dimension_scores") or {}),
                "mismatches": _json_value(assessment.get("mismatches") or []),
                "price_basis_relation": assessment.get("price_basis_relation") or "same_basis",
                "transformation": _transform_payload(transformation, evidence_ids),
                "created_at": _json_value(assessment.get("created_at")),
            }
        )

    referential_copy = _json_value(dict(referential_snapshot))
    target_rows = [
        {
            "target_id": str(target.get("target_id") or target.get("key") or ""),
            "description": target.get("description"),
            "unit": target.get("unit"),
            "quantity": target.get("quantity"),
            "kind": target.get("kind"),
            "included": target.get("included"),
            "number": target.get("numero") or target.get("number"),
        }
        for target in targets
    ]

    return _json_value(
        {
            "schema_version": 1,
            "metadata": metadata_payload,
            "referential": {
                "revision_id": str(referential_revision_id),
                "targets": target_rows,
                "tolerances": _list_field(
                    referential_snapshot, "tolerances", "tolerancias"
                ),
                "restrictions": _list_field(
                    referential_snapshot, "restrictions", "restricoes"
                ),
                "flexibilities": _list_field(
                    referential_snapshot, "flexibilities", "flexibilidades"
                ),
                "target_basis": referential_snapshot.get("target_basis")
                or referential_snapshot.get("base_alvo"),
                "criteria_snapshot": referential_copy,
            },
            "observations": observation_rows,
            "decisions": decision_rows,
            "sources": list(source_rows.values()),
            "evidence": evidence_rows,
            "final_answer": final_answer,
            "deterministic_output": _json_value(deterministic_output)
            if deterministic_output is not None
            else None,
        }
    )


def capture_evaluation_packet_payload(
    db: Any,
    *,
    workspace_id: str,
    case_id: str,
    run_id: str,
    referential_revision: Optional[str] = None,
    conversation_id: Optional[str] = None,
    turn_id: Optional[str] = None,
    metadata: Optional[Mapping[str, Any]] = None,
) -> dict[str, Any]:
    """Read app state once and return a detached packet payload.

    This is intentionally the only eval boundary that knows application ORM and
    services.  It performs no writes.
    """

    from app.db.workspace_models import WorkspaceConversation, WorkspaceTurn
    from app.services.candidate_decision_service import CandidateDecisionService
    from app.services.price_evidence_service import PriceEvidenceService
    from app.workspace_core.referential import ReferentialRevisionService

    referentials = ReferentialRevisionService(CandidateDecisionService())
    revision_id = referential_revision or referentials.active_revision_id(db, workspace_id)
    if not revision_id:
        raise ValueError("workspace has no confirmed Research Referential revision")
    revision = referentials.get_revision(db, workspace_id, revision_id)
    if revision is None:
        raise ValueError(f"referential revision {revision_id!r} not found")
    criteria = json.loads(revision.criterios_json or "{}")
    targets = referentials.targets(db, workspace_id, revision_id)

    evidence_service = PriceEvidenceService()
    observations = [
        evidence_service.observation_payload(row)
        for row in evidence_service.list_observations(db, workspace_id)
    ]
    assessments = [
        evidence_service.assessment_payload(row)
        for row in evidence_service.list_assessments(
            db, workspace_id, referential_revision=revision_id
        )
    ]
    transformations = [
        evidence_service.transformation_payload(row)
        for row in evidence_service.list_price_basis_transformations(
            db, workspace_id, referential_revision=revision_id
        )
    ]

    turn = None
    if turn_id is not None:
        turn = db.query(WorkspaceTurn).filter_by(id=turn_id, workspace_id=workspace_id).first()
        if turn is not None:
            if conversation_id is not None and conversation_id != turn.conversation_id:
                raise ValueError("turn belongs to another conversation")
            conversation_id = turn.conversation_id

    conversations = db.query(WorkspaceConversation).filter_by(workspace_id=workspace_id)
    if conversation_id is not None:
        conversation = conversations.filter_by(id=conversation_id).one_or_none()
        if conversation is None:
            raise ValueError("conversation not found in workspace")
    else:
        initialized = conversations.filter(WorkspaceConversation.sdk_conversation_id.isnot(None)).all()
        if len(initialized) > 1:
            raise ValueError("select a conversation explicitly when multiple AGY histories exist")
        conversation = initialized[0] if initialized else None

    final_answer = None
    if conversation is not None:
        conversation_id = conversation.id
        final_answer = _read_agy_final_answer(db, workspace_id, conversation, turn_id, referentials)
    elif turn_id is not None:
        raise ValueError("requested turn has no authoritative AGY conversation")

    boundary_metadata: dict[str, Any] = dict(metadata or {})
    boundary_metadata.update(
        {
            "workspace_id": workspace_id,
            "conversation_id": conversation_id,
            "turn_id": turn_id,
            "referential_sequence": revision.sequence,
            "referential_confirmed_at": revision.confirmed_at,
        }
    )
    if turn is not None:
        boundary_metadata.update(
            {
                "turn_outcome": turn.outcome_status,
                "turn_started_at": turn.started_at,
                "turn_completed_at": turn.completed_at,
            }
        )

    return build_evaluation_packet_payload(
        case_id=case_id,
        run_id=run_id,
        captured_at=datetime.now(timezone.utc),
        source_type="maestro",
        referential_revision_id=revision_id,
        referential_snapshot=criteria if isinstance(criteria, Mapping) else {},
        targets=targets,
        observations=observations,
        assessments=assessments,
        transformations=transformations,
        final_answer=final_answer,
        metadata=boundary_metadata,
    )


def _read_agy_final_answer(db, workspace_id, conversation, turn_id, referentials):
    """Use the same cold AGY resume seam as the product history endpoint."""
    import asyncio

    from sqlalchemy.orm import sessionmaker

    from app.api.workspace_endpoints import get_conversation_retention
    from app.services.maestro_agui_runtime import MaestroAguiRuntime, ProductScope
    from app.workspace_core import (
        AgentTurnCases, ConversationCases, ExecutionContext,
        PermitAllAuthorizationPolicy, WorkspaceCoreService, WorkspaceLifecycleCases,
    )

    if not conversation.sdk_conversation_id:
        if turn_id is not None:
            raise ValueError("requested turn has no authoritative AGY conversation")
        return None
    if not conversation.sdk_storage_path:
        raise ValueError("AGY conversation has no storage binding")

    policy = PermitAllAuthorizationPolicy()
    core = WorkspaceCoreService()
    scope = ProductScope(
        workspace_id, conversation.id, ExecutionContext.system(workspace_id, subject="evaluation-export"),
        policy, sessionmaker(bind=db.get_bind(), expire_on_commit=False),
        WorkspaceLifecycleCases(core, policy, referentials),
        ConversationCases(core, policy, get_conversation_retention(policy)),
        AgentTurnCases(core, policy), None,
    )
    runtime = MaestroAguiRuntime()
    return asyncio.run(runtime.final_answer(scope, turn_id))
