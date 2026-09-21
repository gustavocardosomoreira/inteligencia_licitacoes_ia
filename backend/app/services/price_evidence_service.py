"""Application service for auditable Pesquisa de Preços evidence.

The service is intentionally independent from candidate decisions, turn
activity, and AGY lifecycle.  Those dimensions can schedule or explain work;
only this ledger decides whether an explicit item/lot observation is usable
for a revisioned report.
"""

from __future__ import annotations

import hashlib
import json
import math
import statistics
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Optional, Sequence

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.candidate_decision_models import FrozenReport
from app.db.price_evidence_models import (
    FrozenPriceObservation,
    PriceBasisTransformation,
    PriceComparabilityAssessment,
    PriceObservation,
    PriceResearchFinding,
)
from app.db.workspace_models import Workspace, WorkspaceCandidate
from app.domain.evidence_support import semantic_support_error
from app.domain.research_capability import (
    category_requires_price_assessment,
    normalize_price_research_finding_category,
)


DIRECT_SCORE_THRESHOLD = 80.0
PARTIAL_SCORE_THRESHOLD = 50.0
COLLECTION_TARGET = 5
MINIMUM_USABLE_SAMPLE = 3
RESEARCH_OBJECTIVES = frozenset({"neutral", "upper", "lower", "bounded", "exploratory"})
PRICE_BASIS_RELATIONS = frozenset(
    {"same_basis", "derived_from_global", "converted_basis", "unclear"}
)

_OBJECTIVE_ALIASES = {
    "central": "neutral",
    "neutro": "neutral",
    "neutral": "neutral",
    "upper_oriented": "upper",
    "upper-oriented": "upper",
    "superior": "upper",
    "higher": "upper",
    "upper": "upper",
    "lower_oriented": "lower",
    "lower-oriented": "lower",
    "inferior": "lower",
    "lower": "lower",
    "bounded_range": "bounded",
    "bounded-range": "bounded",
    "faixa": "bounded",
    "range": "bounded",
    "bounded": "bounded",
    "exploratory": "exploratory",
    "exploratorio": "exploratory",
    "exploratória": "exploratory",
}


@dataclass(frozen=True)
class PriceEvidencePolicy:
    """Stable organizational policy defaults, overridable per operation."""

    target_direct_observations: int = COLLECTION_TARGET
    minimum_direct_observations: int = MINIMUM_USABLE_SAMPLE
    direct_score_threshold: float = DIRECT_SCORE_THRESHOLD
    partial_score_threshold: float = PARTIAL_SCORE_THRESHOLD
    prefer_homologated: bool = True
    estimated_fallback_requires_exhaustion: bool = True


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _clean_text(value: Any, *, required: bool = False, field: str = "valor") -> Optional[str]:
    if value is None:
        if required:
            raise ValueError(f"{field} é obrigatório")
        return None
    result = str(value).strip()
    if required and not result:
        raise ValueError(f"{field} é obrigatório")
    return result or None


def _normalize_objective(value: Any) -> str:
    objective = _clean_text(value or "neutral", required=True, field="objective").lower()
    normalized = _OBJECTIVE_ALIASES.get(objective, objective)
    if normalized not in RESEARCH_OBJECTIVES:
        raise ValueError(
            "objective deve ser neutral, upper, lower, bounded ou exploratory"
        )
    return normalized


def _objective_metric(objective: str, requested_metric: Optional[str] = None) -> str:
    """Choose the emphasized estimator without changing evidence membership."""
    if requested_metric:
        metric = _clean_text(requested_metric, required=True, field="metric").lower()
        aliases = {
            "average": "mean",
            "média": "mean",
            "media": "mean",
            "mediana": "median",
            "p25": "p25",
            "q1": "p25",
            "p75": "p75",
            "q3": "p75",
        }
        metric = aliases.get(metric, metric)
        if metric not in {"mean", "median", "p25", "p75"}:
            raise ValueError("metric deve ser mean, median, p25 ou p75")
        return metric
    return {
        "neutral": "median",
        "upper": "p75",
        "lower": "p25",
        "bounded": "median",
        "exploratory": "median",
    }[objective]


def _positive_number(value: Any, field: str, *, required: bool = False) -> Optional[float]:
    if value is None or value == "":
        if required:
            raise ValueError(f"{field} é obrigatório")
        return None
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{field} deve ser numérico") from exc
    if number <= 0:
        raise ValueError(f"{field} deve ser maior que zero")
    return number


def _price_basis_relation(value: Any) -> str:
    relation = _clean_text(
        value or "same_basis",
        required=True,
        field="price_basis_relation",
    ).lower()
    if relation not in PRICE_BASIS_RELATIONS:
        raise ValueError("price_basis_relation inválida")
    return relation


def _number_text(value: float) -> str:
    number = float(value)
    if number.is_integer():
        return str(int(number))
    return format(number, ".15g")


def _json(value: Any, default: Any) -> str:
    if value is None:
        value = default
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _loads(value: Optional[str], default: Any) -> Any:
    if not value:
        return default
    try:
        parsed = json.loads(value)
    except (TypeError, ValueError):
        return default
    return parsed


def _primary_statistics(values: Sequence[float]) -> dict[str, Any]:
    """Small deterministic projection used by report/API seams."""
    valid = [float(value) for value in values if value is not None and math.isfinite(float(value)) and float(value) > 0]
    if not valid:
        return {
            "quantidade_amostras": 0,
            "media": 0.0,
            "mediana": 0.0,
            "p25": 0.0,
            "p75": 0.0,
            "minimo": 0.0,
            "maximo": 0.0,
        }
    ordered = sorted(valid)
    if len(ordered) >= 4:
        quantiles = statistics.quantiles(ordered, n=4)
        p25, p75 = quantiles[0], quantiles[2]
    elif len(ordered) == 3:
        p25, p75 = ordered[0], ordered[2]
    elif len(ordered) == 2:
        p25, p75 = ordered[0], ordered[1]
    else:
        p25 = p75 = ordered[0]
    return {
        "quantidade_amostras": len(ordered),
        "media": round(statistics.mean(ordered), 2),
        "mediana": round(statistics.median(ordered), 2),
        "p25": round(p25, 2),
        "p75": round(p75, 2),
        "minimo": round(ordered[0], 2),
        "maximo": round(ordered[-1], 2),
    }


class PriceEvidenceService:
    """Persist immutable evidence and revisioned comparability projections."""

    def __init__(
        self,
        *,
        policy: Optional[PriceEvidencePolicy] = None,
        clock: Callable[[], datetime] = _utcnow,
    ) -> None:
        self.policy = policy or PriceEvidencePolicy()
        self.clock = clock
        self._last_timestamp: Optional[datetime] = None

    def _timestamp(self, *, after: Optional[datetime] = None) -> datetime:
        """Return a strictly increasing timestamp for append-only records.

        A monotonic tie-breaker is important when a deterministic clock is
        injected by a worker or test: assessment recency must follow append
        order, rather than a random UUID when two rows share a timestamp.
        """
        current = self.clock()
        if current.tzinfo is None:
            current = current.replace(tzinfo=timezone.utc)
        else:
            current = current.astimezone(timezone.utc)
        floor = self._last_timestamp
        if floor is not None and floor.tzinfo is None:
            floor = floor.replace(tzinfo=timezone.utc)
        if after is not None:
            if after.tzinfo is None:
                after = after.replace(tzinfo=timezone.utc)
            else:
                after = after.astimezone(timezone.utc)
            if floor is None or after > floor:
                floor = after
        if floor is not None and current <= floor:
            current = floor + timedelta(microseconds=1)
        self._last_timestamp = current
        return current

    @staticmethod
    def _workspace(db: Session, workspace_id: str) -> Workspace:
        workspace = db.query(Workspace).filter_by(id=workspace_id).first()
        if workspace is None:
            raise ValueError(f"Workspace {workspace_id} não encontrado")
        return workspace

    @staticmethod
    def _candidate(db: Session, workspace_id: str, candidate_id: int) -> WorkspaceCandidate:
        candidate = (
            db.query(WorkspaceCandidate)
            .filter(
                WorkspaceCandidate.workspace_id == workspace_id,
                WorkspaceCandidate.id == candidate_id,
            )
            .first()
        )
        if candidate is None:
            raise ValueError(f"Candidato {candidate_id} não encontrado no workspace {workspace_id}")
        return candidate

    @staticmethod
    def _observation(db: Session, workspace_id: str, observation_id: str) -> PriceObservation:
        observation = (
            db.query(PriceObservation)
            .filter(
                PriceObservation.id == observation_id,
                PriceObservation.workspace_id == workspace_id,
            )
            .first()
        )
        if observation is None:
            raise ValueError(f"Observação {observation_id} não encontrada no workspace {workspace_id}")
        return observation

    @staticmethod
    def _assessment(db: Session, workspace_id: str, assessment_id: str) -> PriceComparabilityAssessment:
        assessment = (
            db.query(PriceComparabilityAssessment)
            .filter(
                PriceComparabilityAssessment.id == assessment_id,
                PriceComparabilityAssessment.workspace_id == workspace_id,
            )
            .first()
        )
        if assessment is None:
            raise ValueError(f"Avaliação {assessment_id} não encontrada no workspace {workspace_id}")
        return assessment

    # ------------------------------------------------------------------
    # Immutable observation ledger
    # ------------------------------------------------------------------
    def create_observation(
        self,
        db: Session,
        workspace_id: str,
        candidate_id: int,
        *,
        source_identity: str,
        item_key: str,
        description: str,
        unit: str,
        evidence_quote: str,
        price_basis: str = "homologated",
        source_kind: Optional[str] = None,
        source_reference: Optional[str] = None,
        source_url: Optional[str] = None,
        source_document_id: Optional[str] = None,
        source_document_name: Optional[str] = None,
        source_hash: Optional[str] = None,
        observation_level: str = "item",
        quantity: Any = None,
        unit_price: Any = None,
        total_price: Any = None,
        observed_at: Optional[str] = None,
        evidence_page: Optional[int] = None,
        evidence_locator: Optional[str] = None,
        evidence_pdf_path: Optional[str] = None,
        verification_state: str = "unverified",
        verification_reason: Optional[str] = None,
        discovery_referential_revision: Optional[str] = None,
        price_origin: str = "source_document",
        admission_operation_id: Optional[str] = None,
    ) -> PriceObservation:
        """Record one explicit item/lot fact; there is intentionally no update API."""

        self._workspace(db, workspace_id)
        self._candidate(db, workspace_id, candidate_id)
        operation_id = _clean_text(admission_operation_id)
        if operation_id is not None:
            if len(operation_id) > 200:
                raise ValueError("admission_operation_id deve ter no máximo 200 caracteres")
            existing = (
                db.query(PriceObservation)
                .filter_by(
                    workspace_id=workspace_id,
                    admission_operation_id=operation_id,
                )
                .first()
            )
            if existing is not None:
                if existing.candidate_id != candidate_id:
                    raise ValueError(
                        "admission_operation_id já pertence a outro candidato no Workspace"
                    )
                return existing
        source = _clean_text(source_identity, required=True, field="source_identity")
        key = _clean_text(item_key, required=True, field="item_key")
        level = _clean_text(observation_level, required=True, field="observation_level").lower()
        if level not in {"item", "lot"}:
            raise ValueError("observation_level deve ser item ou lot")
        basis = _clean_text(price_basis, required=True, field="price_basis").lower()
        basis_aliases = {"homologado": "homologated", "estimado": "estimated"}
        basis = basis_aliases.get(basis, basis)
        if basis not in {"homologated", "estimated"}:
            raise ValueError("price_basis deve ser homologated ou estimated")
        origin = _clean_text(price_origin, required=True, field="price_origin").lower()
        origin_aliases = {
            "document": "source_document",
            "pncp": "authoritative_pncp_field",
            "authoritative_field": "authoritative_pncp_field",
            "published_estimate": "source_document",
            "official_published": "source_document",
        }
        origin = origin_aliases.get(origin, origin)
        if origin in {"model", "model_inferred", "inferred", "llm", "calculated"}:
            raise ValueError("price_origin não pode ser um valor inferido pelo modelo")
        if origin not in {"source_document", "authoritative_pncp_field", "explicit_source"}:
            raise ValueError(
                "price_origin deve ser source_document, authoritative_pncp_field ou explicit_source"
            )
        state = _clean_text(verification_state, required=True, field="verification_state").lower()
        state_aliases = {"verified": "verified", "verificado": "verified", "failed": "failed", "falhou": "failed"}
        state = state_aliases.get(state, state)
        if state not in {"verified", "unverified", "failed"}:
            raise ValueError("verification_state inválido")
        unit_value = _positive_number(unit_price, "unit_price")
        total_value = _positive_number(total_price, "total_price")
        if unit_value is None and total_value is None:
            raise ValueError("unit_price ou total_price é obrigatório")
        clean_quote = _clean_text(evidence_quote, required=True, field="evidence_quote")
        if evidence_page is not None:
            try:
                evidence_page = int(evidence_page)
            except (TypeError, ValueError) as exc:
                raise ValueError("evidence_page deve ser inteiro") from exc
            if evidence_page < 1:
                raise ValueError("evidence_page deve ser maior que zero")

        observation = PriceObservation(
            workspace_id=workspace_id,
            candidate_id=candidate_id,
            admission_operation_id=operation_id,
            source_identity=source,
            source_kind=_clean_text(source_kind),
            source_reference=_clean_text(source_reference),
            source_url=_clean_text(source_url),
            source_document_id=_clean_text(source_document_id),
            source_document_name=_clean_text(source_document_name),
            source_hash=_clean_text(source_hash),
            observation_level=level,
            item_key=key,
            description=_clean_text(description, required=True, field="description"),
            quantity=_positive_number(quantity, "quantity"),
            unit=_clean_text(unit, required=True, field="unit"),
            unit_price=unit_value,
            total_price=total_value,
            observed_at=_clean_text(observed_at),
            price_basis=basis,
            price_origin=origin,
            evidence_quote=clean_quote,
            evidence_page=evidence_page,
            evidence_locator=_clean_text(evidence_locator),
            evidence_pdf_path=_clean_text(evidence_pdf_path),
            verification_state=state,
            verification_reason=_clean_text(verification_reason),
            discovery_referential_revision=_clean_text(discovery_referential_revision),
            created_at=self.clock(),
        )
        try:
            with db.begin_nested():
                db.add(observation)
                db.flush()
        except IntegrityError:
            if operation_id is None:
                raise
            existing = (
                db.query(PriceObservation)
                .filter_by(
                    workspace_id=workspace_id,
                    admission_operation_id=operation_id,
                )
                .first()
            )
            if existing is None:
                raise
            if existing.candidate_id != candidate_id:
                raise ValueError(
                    "admission_operation_id já pertence a outro candidato no Workspace"
                )
            return existing
        db.commit()
        db.refresh(observation)
        return observation

    def record_observation(
        self,
        db: Session,
        workspace_id: str,
        candidate_id: int,
        observation: Optional[dict[str, Any]] = None,
        **fields: Any,
    ) -> PriceObservation:
        """Dict-friendly alias used by extraction adapters."""
        payload = {**(observation or {}), **fields}
        aliases = {
            "item_description": "description",
            "valor_unitario": "unit_price",
            "valor_total": "total_price",
            "quantidade": "quantity",
            "unidade": "unit",
            "evidence_status": "verification_state",
            "source_id": "source_identity",
        }
        for old, new in aliases.items():
            if old in payload and new not in payload:
                payload[new] = payload.pop(old)
        return self.create_observation(db, workspace_id, candidate_id, **payload)

    def list_observations(
        self,
        db: Session,
        workspace_id: str,
        *,
        candidate_id: Optional[int] = None,
        source_identity: Optional[str] = None,
    ) -> list[PriceObservation]:
        self._workspace(db, workspace_id)
        query = db.query(PriceObservation).filter_by(workspace_id=workspace_id)
        if candidate_id is not None:
            self._candidate(db, workspace_id, candidate_id)
            query = query.filter_by(candidate_id=candidate_id)
        if source_identity is not None:
            query = query.filter_by(source_identity=source_identity)
        return query.order_by(PriceObservation.created_at.asc(), PriceObservation.id.asc()).all()

    def create_finding(
        self,
        db: Session,
        workspace_id: str,
        *,
        investigation_id: str,
        referential_revision: str,
        claim_text: str,
        evidence_refs: Sequence[str],
        admission_operation_id: str,
        created_by: str,
        scope_snapshot_id: Optional[str] = None,
        candidate_id: Optional[int] = None,
        assessment_refs: Sequence[str] = (),
        requires_comparability: bool = False,
        category: Optional[str] = None,
        scope_candidate_ids: Optional[Sequence[int]] = None,
    ) -> PriceResearchFinding:
        """Admit one evidence-linked conclusion into the Price Research ledger."""

        self._workspace(db, workspace_id)
        investigation_ref = _clean_text(
            investigation_id, required=True, field="investigation_id"
        )
        revision = _clean_text(
            referential_revision, required=True, field="referential_revision"
        )
        text = _clean_text(claim_text, required=True, field="claim_text")
        operation_id = _clean_text(
            admission_operation_id, required=True, field="admission_operation_id"
        )
        if len(operation_id) > 200:
            raise ValueError("admission_operation_id deve ter no máximo 200 caracteres")

        existing = (
            db.query(PriceResearchFinding)
            .filter_by(
                workspace_id=workspace_id,
                admission_operation_id=operation_id,
            )
            .first()
        )
        if existing is not None:
            return existing

        evidence_ids = tuple(
            dict.fromkeys(str(ref).strip() for ref in evidence_refs if str(ref).strip())
        )
        if not evidence_ids:
            raise ValueError("Price Research Finding exige evidência verificada")
        observations = (
            db.query(PriceObservation)
            .filter(
                PriceObservation.workspace_id == workspace_id,
                PriceObservation.id.in_(evidence_ids),
            )
            .all()
        )
        observations_by_id = {str(row.id): row for row in observations}
        missing_evidence = [ref for ref in evidence_ids if ref not in observations_by_id]
        if missing_evidence:
            raise ValueError(
                "Finding referencia evidência inexistente: " + ", ".join(missing_evidence)
            )
        unverified = [
            ref
            for ref in evidence_ids
            if observations_by_id[ref].verification_state != "verified"
        ]
        if unverified:
            raise ValueError(
                "Finding referencia evidência não verificada: " + ", ".join(unverified)
            )

        if scope_candidate_ids is not None:
            allowed_candidate_ids = {int(item) for item in scope_candidate_ids}
            if candidate_id is not None and int(candidate_id) not in allowed_candidate_ids:
                raise ValueError(
                    "Finding de candidato não pertence ao scope snapshot informado"
                )
            outside_scope = [
                ref
                for ref in evidence_ids
                if int(observations_by_id[ref].candidate_id) not in allowed_candidate_ids
            ]
            if outside_scope:
                raise ValueError(
                    "Finding referencia evidência fora do scope snapshot: "
                    + ", ".join(outside_scope)
                )

        if candidate_id is not None:
            self._candidate(db, workspace_id, int(candidate_id))
            mismatched = [
                ref
                for ref in evidence_ids
                if int(observations_by_id[ref].candidate_id) != int(candidate_id)
            ]
            if mismatched:
                raise ValueError(
                    "Finding de candidato referencia evidência de outro candidato: "
                    + ", ".join(mismatched)
                )

        assessment_ids = tuple(
            dict.fromkeys(str(ref).strip() for ref in assessment_refs if str(ref).strip())
        )
        if assessment_ids:
            assessments = (
                db.query(PriceComparabilityAssessment)
                .filter(
                    PriceComparabilityAssessment.workspace_id == workspace_id,
                    PriceComparabilityAssessment.id.in_(assessment_ids),
                )
                .all()
            )
            assessments_by_id = {str(row.id): row for row in assessments}
            missing_assessments = [
                ref for ref in assessment_ids if ref not in assessments_by_id
            ]
            if missing_assessments:
                raise ValueError(
                    "Finding referencia assessment inexistente: "
                    + ", ".join(missing_assessments)
                )
            wrong_revision = [
                ref
                for ref in assessment_ids
                if assessments_by_id[ref].referential_revision != revision
            ]
            if wrong_revision:
                raise ValueError(
                    "Finding só pode usar comparabilidade da mesma Referential Revision: "
                    + ", ".join(wrong_revision)
                )
            unrelated = [
                ref
                for ref in assessment_ids
                if not assessments_by_id[ref].observation_id
                or str(assessments_by_id[ref].observation_id) not in evidence_ids
            ]
            if unrelated:
                raise ValueError(
                    "Assessment do Finding deve interpretar uma evidência citada: "
                    + ", ".join(unrelated)
                )
        finding_category = normalize_price_research_finding_category(
            category,
            evidence_count=len(evidence_ids),
            assessment_count=len(assessment_ids),
            claim_text=text,
            requires_comparability=requires_comparability,
        )
        finding_requires_comparability = category_requires_price_assessment(
            finding_category,
            evidence_count=len(evidence_ids),
        )
        if finding_requires_comparability and not assessment_ids:
            raise ValueError(
                "Finding dependente de comparabilidade exige assessment elegível "
                "da revisão ativa"
            )
        if finding_requires_comparability:
            eligible_observation_ids = {
                str(assessment.observation_id)
                for assessment in assessments_by_id.values()
                if assessment.observation_id is not None
                and assessment.eligible_for_statistics
                and assessment.referential_revision == revision
            }
            missing_eligible = [
                observation_id
                for observation_id in evidence_ids
                if observation_id not in eligible_observation_ids
            ]
            if missing_eligible:
                raise ValueError(
                    "Finding dependente de comparabilidade exige assessment elegível "
                    "da revisão ativa para toda evidência: "
                    + ", ".join(missing_eligible)
                )

        semantic_error = semantic_support_error(
            text,
            (observations_by_id[ref].evidence_quote for ref in evidence_ids),
            candidate_id=candidate_id,
        )
        if semantic_error:
            raise ValueError(semantic_error)

        finding = PriceResearchFinding(
            workspace_id=workspace_id,
            investigation_id=investigation_ref,
            scope_snapshot_id=_clean_text(scope_snapshot_id),
            referential_revision=revision,
            candidate_id=(int(candidate_id) if candidate_id is not None else None),
            claim_text=text,
            evidence_refs_json=json.dumps(list(evidence_ids), ensure_ascii=False),
            assessment_refs_json=json.dumps(list(assessment_ids), ensure_ascii=False),
            category=finding_category.value,
            requires_comparability=finding_requires_comparability,
            admission_operation_id=operation_id,
            created_by=_clean_text(created_by, required=True, field="created_by"),
            created_at=self.clock(),
        )
        try:
            with db.begin_nested():
                db.add(finding)
                db.flush()
        except IntegrityError:
            existing = (
                db.query(PriceResearchFinding)
                .filter_by(
                    workspace_id=workspace_id,
                    admission_operation_id=operation_id,
                )
                .first()
            )
            if existing is None:
                raise
            return existing
        db.commit()
        db.refresh(finding)
        return finding

    def list_findings(
        self,
        db: Session,
        workspace_id: str,
        *,
        investigation_id: Optional[str] = None,
        referential_revision: Optional[str] = None,
        scope_snapshot_id: Optional[str] = None,
    ) -> list[PriceResearchFinding]:
        query = db.query(PriceResearchFinding).filter_by(workspace_id=workspace_id)
        if investigation_id is not None:
            query = query.filter_by(investigation_id=investigation_id)
        if referential_revision is not None:
            query = query.filter_by(referential_revision=referential_revision)
        if scope_snapshot_id is not None:
            query = query.filter_by(scope_snapshot_id=scope_snapshot_id)
        return query.order_by(
            PriceResearchFinding.created_at.asc(), PriceResearchFinding.id.asc()
        ).all()

    # ------------------------------------------------------------------
    # Revisioned comparability
    # ------------------------------------------------------------------
    def _new_assessment(
        self,
        db: Session,
        workspace_id: str,
        observation: PriceObservation,
        *,
        referential_revision: str,
        score: Any,
        rationale: str,
        dimension_scores: Optional[dict[str, Any]],
        mismatches: Optional[Sequence[str]],
        evidence_satisfied: Optional[bool],
        unit_understood: bool,
        price_basis_accepted: bool,
        price_basis_relation: str,
        promotion_actor: Optional[str] = None,
        promotion_rationale: Optional[str] = None,
        promoted: bool = False,
    ) -> PriceComparabilityAssessment:
        revision = _clean_text(referential_revision, required=True, field="referential_revision")
        try:
            numeric_score = float(score)
        except (TypeError, ValueError) as exc:
            raise ValueError("score deve ser numérico") from exc
        if not 0 <= numeric_score <= 100:
            raise ValueError("score deve estar entre 0 e 100")
        clean_rationale = _clean_text(rationale, required=True, field="rationale")
        relation = _price_basis_relation(price_basis_relation)
        previous = (
            db.query(PriceComparabilityAssessment.created_at)
            .filter(
                PriceComparabilityAssessment.workspace_id == workspace_id,
                PriceComparabilityAssessment.observation_id == observation.id,
                PriceComparabilityAssessment.referential_revision == revision,
            )
            .order_by(PriceComparabilityAssessment.created_at.desc())
            .first()
        )
        previous_timestamp = previous[0] if previous else None
        verified = observation.verification_state == "verified"
        has_evidence = verified if evidence_satisfied is None else bool(evidence_satisfied) and verified
        basis_ok = bool(price_basis_accepted)
        if not has_evidence or not unit_understood or not basis_ok:
            status = "ineligible"
            visibility = "hidden"
            statistics = False
        elif promoted:
            # Promotion is an explicit, append-only policy decision.  A
            # partial score is not silently reinterpreted as direct merely
            # because it was observed again; the actor and rationale below
            # make the stronger interpretation auditable.
            status = "direct"
            visibility = "primary"
            statistics = True
        elif numeric_score >= self.policy.direct_score_threshold:
            status = "direct"
            visibility = "primary"
            statistics = True
        elif numeric_score >= self.policy.partial_score_threshold:
            status = "partial"
            visibility = "partial"
            statistics = False
        else:
            status = "incompatible"
            visibility = "hidden"
            statistics = False
        if relation != "same_basis":
            statistics = False
        assessment = PriceComparabilityAssessment(
            workspace_id=workspace_id,
            observation_id=observation.id,
            referential_revision=revision,
            score=round(numeric_score, 4),
            comparability_status=status,
            report_visibility=visibility,
            eligible_for_statistics=statistics,
            evidence_satisfied=has_evidence,
            unit_understood=bool(unit_understood),
            price_basis_accepted=basis_ok,
            price_basis_relation=relation,
            dimension_scores_json=_json(dimension_scores, {}),
            mismatches_json=_json(list(mismatches or ()), []),
            rationale=clean_rationale,
            promotion_actor=_clean_text(promotion_actor),
            promotion_rationale=_clean_text(promotion_rationale),
            created_at=self._timestamp(after=previous_timestamp),
        )
        db.add(assessment)
        db.commit()
        db.refresh(assessment)
        return assessment

    def assess_comparability(
        self,
        db: Session,
        workspace_id: str,
        observation_id: str,
        *,
        referential_revision: str,
        score: Any,
        rationale: str,
        dimension_scores: Optional[dict[str, Any]] = None,
        mismatches: Optional[Sequence[str]] = None,
        evidence_satisfied: Optional[bool] = None,
        unit_understood: bool = True,
        price_basis_accepted: bool = True,
        price_basis_relation: str = "same_basis",
    ) -> PriceComparabilityAssessment:
        observation = self._observation(db, workspace_id, observation_id)
        return self._new_assessment(
            db,
            workspace_id,
            observation,
            referential_revision=referential_revision,
            score=score,
            rationale=rationale,
            dimension_scores=dimension_scores,
            mismatches=mismatches,
            evidence_satisfied=evidence_satisfied,
            unit_understood=unit_understood,
            price_basis_accepted=price_basis_accepted,
            price_basis_relation=price_basis_relation,
        )

    def list_assessments(
        self,
        db: Session,
        workspace_id: str,
        observation_id: Optional[str] = None,
        *,
        referential_revision: Optional[str] = None,
    ) -> list[PriceComparabilityAssessment]:
        self._workspace(db, workspace_id)
        query = db.query(PriceComparabilityAssessment).filter_by(workspace_id=workspace_id)
        if observation_id is not None:
            self._observation(db, workspace_id, observation_id)
            query = query.filter_by(observation_id=observation_id)
        if referential_revision is not None:
            query = query.filter_by(referential_revision=referential_revision)
        return query.order_by(
            PriceComparabilityAssessment.created_at.asc(), PriceComparabilityAssessment.id.asc()
        ).all()

    def promote_partial_assessment(
        self,
        db: Session,
        workspace_id: str,
        assessment_id: str,
        *,
        actor: str,
        rationale: str,
    ) -> PriceComparabilityAssessment:
        """Append a promoted interpretation; prior assessment remains unchanged."""
        prior = self._assessment(db, workspace_id, assessment_id)
        if prior.comparability_status != "partial":
            raise ValueError("Apenas uma avaliação parcial pode ser promovida")
        if not _clean_text(actor) or not _clean_text(rationale):
            raise ValueError("promoção exige ator e justificativa")
        observation = self._observation(db, workspace_id, prior.observation_id)
        if observation.verification_state != "verified":
            raise ValueError("Uma observação não verificada não pode ser promovida")
        return self._new_assessment(
            db,
            workspace_id,
            observation,
            referential_revision=prior.referential_revision,
            score=prior.score,
            rationale=prior.rationale,
            dimension_scores=_loads(prior.dimension_scores_json, {}),
            mismatches=_loads(prior.mismatches_json, []),
            evidence_satisfied=prior.evidence_satisfied,
            unit_understood=prior.unit_understood,
            price_basis_accepted=prior.price_basis_accepted,
            price_basis_relation=prior.price_basis_relation,
            promotion_actor=actor,
            promotion_rationale=rationale,
            promoted=True,
        )

    # ------------------------------------------------------------------
    # Auditable price-basis transformations
    # ------------------------------------------------------------------
    @staticmethod
    def _transformation(
        db: Session,
        workspace_id: str,
        transformation_id: str,
    ) -> PriceBasisTransformation:
        transformation = (
            db.query(PriceBasisTransformation)
            .filter(
                PriceBasisTransformation.id == transformation_id,
                PriceBasisTransformation.workspace_id == workspace_id,
            )
            .first()
        )
        if transformation is None:
            raise ValueError(f"Transformação {transformation_id} não encontrada")
        return transformation

    def create_price_basis_transformation(
        self,
        db: Session,
        workspace_id: str,
        *,
        observation_id: str,
        assessment_id: str,
        relation: str,
        source_basis: str,
        target_basis: str,
        source_value_field: str,
        divisors: Sequence[dict[str, Any]],
        rationale: str,
        provenance: str,
    ) -> PriceBasisTransformation:
        observation = self._observation(db, workspace_id, observation_id)
        assessment = self._assessment(db, workspace_id, assessment_id)
        if observation.verification_state != "verified":
            raise ValueError("Transformação exige PriceObservation previamente verificada")
        normalized_relation = _price_basis_relation(relation)
        if normalized_relation not in {"derived_from_global", "converted_basis"}:
            raise ValueError(
                "Transformação exige relation derived_from_global ou converted_basis"
            )
        if assessment.observation_id != observation.id:
            raise ValueError("A transformação deve usar a observação da avaliação")
        if assessment.price_basis_relation != normalized_relation:
            raise ValueError("A relation da transformação deve coincidir com a avaliação")

        field = _clean_text(
            source_value_field,
            required=True,
            field="source_value_field",
        )
        if field not in {"unit_price", "total_price"}:
            raise ValueError("source_value_field deve ser unit_price ou total_price")
        if normalized_relation == "derived_from_global" and field != "total_price":
            raise ValueError(
                "derived_from_global exige source_value_field total_price"
            )
        source_value = _positive_number(
            getattr(observation, field),
            field,
            required=True,
        )

        clean_divisors: list[dict[str, Any]] = []
        if not divisors:
            raise ValueError("Transformação exige ao menos um divisor com evidência")
        for raw in divisors:
            if not isinstance(raw, dict):
                raise ValueError("Cada divisor deve ser estruturado e possuir evidência")
            evidence = raw.get("evidence")
            if not isinstance(evidence, dict) or not _clean_text(evidence.get("quote")):
                raise ValueError("Cada divisor deve possuir evidência")
            if _clean_text(evidence.get("verification_state")) != "verified":
                raise ValueError("Cada divisor deve possuir evidência programaticamente verificada")
            clean_divisors.append(
                {
                    "name": _clean_text(raw.get("name"), required=True, field="divisor.name"),
                    "value": _positive_number(raw.get("value"), "divisor.value", required=True),
                    "unit": _clean_text(raw.get("unit")),
                    "evidence": {
                        "quote": _clean_text(
                            evidence.get("quote"),
                            required=True,
                            field="divisor.evidence.quote",
                        ),
                        "page": evidence.get("page"),
                        "locator": _clean_text(evidence.get("locator")),
                        "pdf_path": _clean_text(evidence.get("pdf_path")),
                        "verification_state": "verified",
                        "verification_details": _clean_text(
                            evidence.get("verification_details")
                        ),
                    },
                }
            )

        result = float(source_value)
        for divisor in clean_divisors:
            result /= float(divisor["value"])
        formula = " / ".join(
            [_number_text(source_value)]
            + [_number_text(item["value"]) for item in clean_divisors]
        )

        evidence: list[dict[str, Any]] = [
            {
                "quote": observation.evidence_quote,
                "page": observation.evidence_page,
                "locator": observation.evidence_locator,
                "pdf_path": observation.evidence_pdf_path,
            }
        ]
        seen = {
            (
                observation.evidence_quote,
                observation.evidence_page,
                observation.evidence_locator,
                observation.evidence_pdf_path,
            )
        }
        for divisor in clean_divisors:
            item = divisor["evidence"]
            key = (item["quote"], item["page"], item["locator"], item["pdf_path"])
            if key not in seen:
                evidence.append(item)
                seen.add(key)

        previous = (
            db.query(PriceBasisTransformation.created_at)
            .filter(
                PriceBasisTransformation.workspace_id == workspace_id,
                PriceBasisTransformation.assessment_id == assessment.id,
            )
            .order_by(PriceBasisTransformation.created_at.desc())
            .first()
        )
        transformation = PriceBasisTransformation(
            workspace_id=workspace_id,
            candidate_id=observation.candidate_id,
            observation_id=observation.id,
            assessment_id=assessment.id,
            referential_revision=assessment.referential_revision,
            relation=normalized_relation,
            source_basis=_clean_text(source_basis, required=True, field="source_basis"),
            target_basis=_clean_text(target_basis, required=True, field="target_basis"),
            source_value_field=field,
            source_value=float(source_value),
            divisors_json=_json(clean_divisors, []),
            formula=formula,
            result=result,
            rationale=_clean_text(rationale, required=True, field="rationale"),
            evidence_json=_json(evidence, []),
            provenance=_clean_text(provenance, required=True, field="provenance"),
            statistical_admission_state=(
                "automatic" if normalized_relation == "derived_from_global" else "pending"
            ),
            created_at=self._timestamp(after=previous[0] if previous else None),
        )
        db.add(transformation)
        db.commit()
        db.refresh(transformation)
        return transformation

    def list_price_basis_transformations(
        self,
        db: Session,
        workspace_id: str,
        *,
        observation_id: Optional[str] = None,
        assessment_id: Optional[str] = None,
        referential_revision: Optional[str] = None,
    ) -> list[PriceBasisTransformation]:
        self._workspace(db, workspace_id)
        query = db.query(PriceBasisTransformation).filter_by(workspace_id=workspace_id)
        if observation_id is not None:
            self._observation(db, workspace_id, observation_id)
            query = query.filter_by(observation_id=observation_id)
        if assessment_id is not None:
            self._assessment(db, workspace_id, assessment_id)
            query = query.filter_by(assessment_id=assessment_id)
        if referential_revision is not None:
            query = query.filter_by(referential_revision=referential_revision)
        return query.order_by(
            PriceBasisTransformation.created_at.asc(),
            PriceBasisTransformation.id.asc(),
        ).all()

    def accept_price_basis_transformation(
        self,
        db: Session,
        workspace_id: str,
        transformation_id: str,
        *,
        actor: str,
        rationale: str,
    ) -> PriceBasisTransformation:
        transformation = self._transformation(db, workspace_id, transformation_id)
        if transformation.relation != "converted_basis":
            raise ValueError("Apenas converted_basis exige aceite explícito")
        if transformation.statistical_admission_state != "pending":
            raise ValueError("A transformação não está pendente de aceite")
        transformation.statistical_admission_state = "accepted"
        transformation.accepted_by = _clean_text(actor, required=True, field="actor")
        transformation.acceptance_rationale = _clean_text(
            rationale,
            required=True,
            field="rationale",
        )
        transformation.accepted_at = self.clock()
        db.commit()
        db.refresh(transformation)
        return transformation

    @staticmethod
    def transformation_payload(
        transformation: PriceBasisTransformation,
    ) -> dict[str, Any]:
        return {
            "id": transformation.id,
            "workspace_id": transformation.workspace_id,
            "candidate_id": transformation.candidate_id,
            "observation_id": transformation.observation_id,
            "assessment_id": transformation.assessment_id,
            "referential_revision": transformation.referential_revision,
            "relation": transformation.relation,
            "source_basis": transformation.source_basis,
            "target_basis": transformation.target_basis,
            "source_value_field": transformation.source_value_field,
            "source_value": transformation.source_value,
            "divisors": _loads(transformation.divisors_json, []),
            "formula": transformation.formula,
            "result": transformation.result,
            "rationale": transformation.rationale,
            "evidence": _loads(transformation.evidence_json, []),
            "provenance": transformation.provenance,
            "statistical_admission_state": transformation.statistical_admission_state,
            "accepted_by": transformation.accepted_by,
            "acceptance_rationale": transformation.acceptance_rationale,
            "accepted_at": transformation.accepted_at,
            "marker": "*",
            "created_at": transformation.created_at,
        }

    # ------------------------------------------------------------------
    # Policy, collection, and report projection
    # ------------------------------------------------------------------
    def _latest_assessments(self, db: Session, workspace_id: str, referential_revision: str) -> dict[str, PriceComparabilityAssessment]:
        rows = self.list_assessments(
            db, workspace_id, referential_revision=referential_revision
        )
        latest: dict[str, PriceComparabilityAssessment] = {}
        # list_assessments is chronological for callers inspecting history;
        # select the first row in reverse chronology so fixed clocks cannot
        # make an older assessment overwrite a later promotion.
        for row in reversed(rows):
            if row.observation_id not in latest:
                latest[row.observation_id] = row
        return latest

    def _latest_transformations(
        self,
        db: Session,
        workspace_id: str,
        referential_revision: str,
    ) -> dict[str, PriceBasisTransformation]:
        rows = self.list_price_basis_transformations(
            db,
            workspace_id,
            referential_revision=referential_revision,
        )
        latest: dict[str, PriceBasisTransformation] = {}
        for row in reversed(rows):
            if row.assessment_id not in latest:
                latest[row.assessment_id] = row
        return latest

    @staticmethod
    def _raw_price_value(observation: PriceObservation) -> Optional[float]:
        value = observation.unit_price
        return float(value) if value is not None else None

    @staticmethod
    def statistical_value_from_snapshots(
        observation: dict[str, Any],
        assessment: dict[str, Any],
        transformation: Optional[dict[str, Any]] = None,
    ) -> Optional[float]:
        if assessment.get("comparability_status") != "direct":
            return None
        relation = assessment.get("price_basis_relation") or "same_basis"
        if relation == "same_basis":
            if not assessment.get("eligible_for_statistics"):
                return None
            value = observation.get("unit_price")
            return float(value) if value is not None else None
        if relation == "unclear" or not transformation:
            return None
        if transformation.get("observation_id") != observation.get("id"):
            return None
        if transformation.get("assessment_id") != assessment.get("id"):
            return None
        if (
            transformation.get("referential_revision")
            != assessment.get("referential_revision")
        ):
            return None
        if transformation.get("relation") != relation:
            return None
        result = transformation.get("result")
        if result is None:
            return None
        if relation == "derived_from_global":
            return (
                float(result)
                if transformation.get("statistical_admission_state") == "automatic"
                else None
            )
        if relation == "converted_basis":
            return (
                float(result)
                if transformation.get("statistical_admission_state") == "accepted"
                else None
            )
        return None

    def _statistical_value(
        self,
        observation: PriceObservation,
        assessment: PriceComparabilityAssessment,
        transformations: dict[str, PriceBasisTransformation],
    ) -> Optional[float]:
        transformation = transformations.get(assessment.id)
        return self.statistical_value_from_snapshots(
            self.observation_payload(observation),
            self.assessment_payload(assessment),
            (
                self.transformation_payload(transformation)
                if transformation is not None
                else None
            ),
        )

    def latest_referential_revision(
        self, db: Session, workspace_id: str
    ) -> Optional[str]:
        """Return the newest assessment revision without inventing one."""
        self._workspace(db, workspace_id)
        row = (
            db.query(PriceComparabilityAssessment.referential_revision)
            .filter_by(workspace_id=workspace_id)
            .order_by(
                PriceComparabilityAssessment.created_at.desc(),
                PriceComparabilityAssessment.id.desc(),
            )
            .first()
        )
        return row[0] if row else None

    def _direct_observations(
        self,
        db: Session,
        workspace_id: str,
        referential_revision: str,
        *,
        homologated_search_exhausted: bool = False,
        candidate_ids: Optional[set[int]] = None,
    ) -> list[tuple[PriceObservation, PriceComparabilityAssessment]]:
        latest = self._latest_assessments(db, workspace_id, referential_revision)
        transformations = self._latest_transformations(
            db,
            workspace_id,
            referential_revision,
        )
        observations = {
            observation.id: observation
            for observation in self.list_observations(db, workspace_id)
            if candidate_ids is None or observation.candidate_id in candidate_ids
        }
        pairs = [
            (observations[observation_id], assessment)
            for observation_id, assessment in latest.items()
            if observation_id in observations
            and assessment.comparability_status == "direct"
            and self._statistical_value(
                observations[observation_id],
                assessment,
                transformations,
            )
            is not None
        ]
        # One source contributes at most one observation to a primary sample;
        # preserve deterministic first-seen ordering for the rest.
        pairs.sort(
            key=lambda pair: (
                0
                if (
                    (self.policy.prefer_homologated and pair[0].price_basis == "homologated")
                    or (not self.policy.prefer_homologated and pair[0].price_basis == "estimated")
                )
                else 1,
                pair[0].observed_at or "",
                pair[0].created_at or self.clock(),
                pair[0].id,
            )
        )
        selected: list[tuple[PriceObservation, PriceComparabilityAssessment]] = []
        sources: set[str] = set()
        for observation, assessment in pairs:
            if observation.price_basis == "estimated" and self.policy.estimated_fallback_requires_exhaustion and not homologated_search_exhausted:
                continue
            if observation.source_identity in sources:
                continue
            selected.append((observation, assessment))
            sources.add(observation.source_identity)
        return selected

    def select_primary_sample(
        self,
        db: Session,
        workspace_id: str,
        referential_revision: str,
        *,
        homologated_search_exhausted: bool = False,
        objective: str = "neutral",
        candidate_ids: Optional[set[int]] = None,
    ) -> list[PriceObservation]:
        # Validate the objective at the boundary even though objective does
        # not alter primary eligibility or source deduplication.
        _normalize_objective(objective)
        return [
            observation
            for observation, _assessment in self._direct_observations(
                db,
                workspace_id,
                referential_revision,
                homologated_search_exhausted=homologated_search_exhausted,
                candidate_ids=candidate_ids,
            )
        ][: self.policy.target_direct_observations]

    def collection_status(
        self,
        db: Session,
        workspace_id: str,
        referential_revision: str,
        *,
        homologated_search_exhausted: bool = False,
        objective: str = "neutral",
        objective_threshold: Any = None,
        objective_referential_revision: Optional[str] = None,
        candidate_ids: Optional[set[int]] = None,
    ) -> dict[str, Any]:
        normalized_objective = _normalize_objective(objective)
        threshold = None
        if objective_threshold is not None:
            try:
                threshold = float(objective_threshold)
            except (TypeError, ValueError) as exc:
                raise ValueError("objective_threshold deve ser numérico") from exc
        selected = self._direct_observations(
            db,
            workspace_id,
            referential_revision,
            homologated_search_exhausted=homologated_search_exhausted,
            candidate_ids=candidate_ids,
        )
        homologated = [pair for pair in selected if pair[0].price_basis == "homologated"]
        estimated = [pair for pair in selected if pair[0].price_basis == "estimated"]
        count = len(selected)
        return {
            "referential_revision": referential_revision,
            "objective": normalized_objective,
            "objective_threshold": threshold,
            "objective_referential_revision": (
                _clean_text(objective_referential_revision)
                or referential_revision
            ),
            "target_direct_observations": self.policy.target_direct_observations,
            "minimum_direct_observations": self.policy.minimum_direct_observations,
            "direct_observations": count,
            "distinct_sources": len({observation.source_identity for observation, _ in selected}),
            "homologated_observations": len(homologated),
            "estimated_observations": len(estimated),
            "minimum_met": count >= self.policy.minimum_direct_observations,
            "target_met": count >= self.policy.target_direct_observations,
            "limitation_required": self.policy.minimum_direct_observations <= count < self.policy.target_direct_observations,
            "below_minimum": count < self.policy.minimum_direct_observations,
            "continue_bounded_search": (
                count < self.policy.minimum_direct_observations
                and not homologated_search_exhausted
            ),
            "request_direction": bool(
                count < self.policy.minimum_direct_observations
                and homologated_search_exhausted
            ),
            "input_required": bool(
                count < self.policy.minimum_direct_observations
                and homologated_search_exhausted
            ),
            "homologated_search_exhausted": homologated_search_exhausted,
            "estimated_fallback_used": bool(estimated),
            "search_priority": {
                "neutral": "balanced comparable search",
                "upper": "prioritize upper-oriented comparable scopes while retaining contrary evidence",
                "lower": "prioritize lower-oriented comparable scopes while retaining contrary evidence",
                "bounded": "seek comparable observations spanning a defensible range",
                "exploratory": "broaden discovery and expose alternatives",
            }[normalized_objective],
            "search_policy": (
                "homologated_first_then_published_estimated"
                if self.policy.prefer_homologated
                else "configured_basis_preference"
            ),
        }

    @staticmethod
    def observation_payload(observation: PriceObservation) -> dict[str, Any]:
        return {
            "id": observation.id,
            "workspace_id": observation.workspace_id,
            "candidate_id": observation.candidate_id,
            "admission_operation_id": observation.admission_operation_id,
            "source_identity": observation.source_identity,
            "source_kind": observation.source_kind,
            "source_reference": observation.source_reference,
            "source_url": observation.source_url,
            "source_document_id": observation.source_document_id,
            "source_document_name": observation.source_document_name,
            "source_hash": observation.source_hash,
            "observation_level": observation.observation_level,
            "item_key": observation.item_key,
            "description": observation.description,
            "quantity": observation.quantity,
            "unit": observation.unit,
            "unit_price": observation.unit_price,
            "total_price": observation.total_price,
            "observed_at": observation.observed_at,
            "price_basis": observation.price_basis,
            "price_origin": observation.price_origin,
            "evidence_quote": observation.evidence_quote,
            "evidence_page": observation.evidence_page,
            "evidence_locator": observation.evidence_locator,
            "evidence_pdf_path": observation.evidence_pdf_path,
            "verification_state": observation.verification_state,
            "verification_reason": observation.verification_reason,
            "discovery_referential_revision": observation.discovery_referential_revision,
            "referential_revision": observation.discovery_referential_revision,
            "created_at": observation.created_at,
            "is_legacy_candidate_value": False,
        }

    @staticmethod
    def assessment_payload(assessment: PriceComparabilityAssessment) -> dict[str, Any]:
        return {
            "id": assessment.id,
            "workspace_id": assessment.workspace_id,
            "observation_id": assessment.observation_id,
            "referential_revision": assessment.referential_revision,
            "score": assessment.score,
            "comparability_status": assessment.comparability_status,
            "report_visibility": assessment.report_visibility,
            "eligible_for_statistics": assessment.eligible_for_statistics,
            "evidence_satisfied": assessment.evidence_satisfied,
            "unit_understood": assessment.unit_understood,
            "price_basis_accepted": assessment.price_basis_accepted,
            "price_basis_relation": assessment.price_basis_relation,
            "dimension_scores": _loads(assessment.dimension_scores_json, {}),
            "mismatches": _loads(assessment.mismatches_json, []),
            "rationale": assessment.rationale,
            "promotion_actor": assessment.promotion_actor,
            "promotion_rationale": assessment.promotion_rationale,
            "created_at": assessment.created_at,
        }

    @staticmethod
    def finding_payload(finding: PriceResearchFinding) -> dict[str, Any]:
        return {
            "id": finding.id,
            "workspace_id": finding.workspace_id,
            "investigation_id": finding.investigation_id,
            "scope_snapshot_id": finding.scope_snapshot_id,
            "referential_revision": finding.referential_revision,
            "candidate_id": finding.candidate_id,
            "text": finding.claim_text,
            "evidence_ids": _loads(finding.evidence_refs_json, []),
            "assessment_ids": _loads(finding.assessment_refs_json, []),
            "category": finding.category,
            "requires_comparability": bool(finding.requires_comparability),
            "admission_operation_id": finding.admission_operation_id,
            "created_by": finding.created_by,
            "created_at": finding.created_at,
        }

    def report_projection(
        self,
        db: Session,
        workspace_id: str,
        *,
        referential_revision: str,
        homologated_search_exhausted: bool = False,
        objective: str = "neutral",
        objective_threshold: Any = None,
        objective_referential_revision: Optional[str] = None,
        metric: Optional[str] = None,
        candidate_ids: Optional[set[int]] = None,
    ) -> dict[str, Any]:
        """Return report-safe rows and policy status without legacy promotion."""
        self._workspace(db, workspace_id)
        normalized_objective = _normalize_objective(objective)
        estimator = _objective_metric(normalized_objective, metric)
        status = self.collection_status(
            db,
            workspace_id,
            referential_revision,
            homologated_search_exhausted=homologated_search_exhausted,
            objective=normalized_objective,
            objective_threshold=objective_threshold,
            objective_referential_revision=objective_referential_revision,
            candidate_ids=candidate_ids,
        )
        selected_pairs = self._direct_observations(
            db,
            workspace_id,
            referential_revision,
            homologated_search_exhausted=homologated_search_exhausted,
            candidate_ids=candidate_ids,
        )[: self.policy.target_direct_observations]
        latest = self._latest_assessments(db, workspace_id, referential_revision)
        transformations = self._latest_transformations(
            db,
            workspace_id,
            referential_revision,
        )
        observations = {
            row.id: row
            for row in self.list_observations(db, workspace_id)
            if candidate_ids is None or row.candidate_id in candidate_ids
        }
        visible: list[tuple[PriceObservation, PriceComparabilityAssessment]] = []
        for observation_id, assessment in latest.items():
            observation = observations.get(observation_id)
            if observation is None:
                continue
            if assessment.report_visibility in {"primary", "partial"}:
                if (
                    observation.price_basis == "estimated"
                    and self.policy.estimated_fallback_requires_exhaustion
                    and not homologated_search_exhausted
                ):
                    # Estimated material can be retained and audited, but is
                    # not report-visible before the homologated search has
                    # explicitly been exhausted.
                    continue
                visible.append((observation, assessment))
        visible.sort(key=lambda pair: (pair[0].created_at or self.clock(), pair[0].id))
        primary_ids = {observation.id for observation, _ in selected_pairs}
        primary_values: list[float] = []
        for observation, assessment in selected_pairs:
            value = self._statistical_value(
                observation,
                assessment,
                transformations,
            )
            if value is not None:
                primary_values.append(float(value))
        primary_values_by_basis: dict[str, list[float]] = {
            "homologated": [],
            "estimated": [],
        }
        for observation, assessment in selected_pairs:
            value = self._statistical_value(
                observation,
                assessment,
                transformations,
            )
            if value is not None:
                primary_values_by_basis.setdefault(
                    observation.price_basis,
                    [],
                ).append(float(value))
        primary_statistics = _primary_statistics(primary_values)
        partial_values = [
            float(observation.unit_price)
            for observation, assessment in visible
            if assessment.comparability_status == "partial"
            and observation.unit_price is not None
        ]
        estimated_values = [
            float(observation.unit_price)
            for observation, assessment in visible
            if observation.price_basis == "estimated"
            and observation.id not in primary_ids
            and observation.unit_price is not None
        ]
        sensitivity = {
            "primary_direct": primary_statistics,
            "partial_included": _primary_statistics(primary_values + partial_values),
            "estimated_included": _primary_statistics(primary_values + estimated_values),
            "partial_values": partial_values,
            "estimated_values": estimated_values,
            "partial_included_in_primary": False,
            "estimated_included_only_after_homologated_exhaustion": True,
        }
        recommended_estimate = float(primary_statistics.get(estimator, 0.0))
        objective_interval = (
            [float(primary_statistics["p25"]), float(primary_statistics["p75"])]
            if normalized_objective == "bounded"
            else None
        )
        limitation = None
        if status["below_minimum"]:
            limitation = (
                f"A amostra contém {status['direct_observations']} observações diretamente válidas; "
                f"o mínimo configurado é {status['minimum_direct_observations']}."
            )
        elif status["limitation_required"]:
            limitation = (
                f"A amostra contém {status['direct_observations']} observações diretamente válidas "
                f"de fontes distintas, abaixo da meta de {status['target_direct_observations']}."
            )
        projected_observations = [
            {
                **self.observation_payload(observation),
                "assessment": self.assessment_payload(assessment),
                "methodological_group": (
                    assessment.price_basis_relation
                    if assessment.price_basis_relation
                    in {"same_basis", "derived_from_global", "converted_basis"}
                    else None
                ),
                "transformation": (
                    self.transformation_payload(transformations[assessment.id])
                    if assessment.id in transformations
                    else None
                ),
                "primary_sample": observation.id in primary_ids,
            }
            for observation, assessment in visible
        ]
        group_labels = {
            "same_basis": "Preços na mesma base",
            "derived_from_global": "Preços calculados a partir do valor global",
            "converted_basis": "Preços convertidos para a base de comparação",
        }
        return {
            "observations": projected_observations,
            "methodological_groups": [
                {
                    "key": key,
                    "label": label,
                    "observations": [
                        row
                        for row in projected_observations
                        if row.get("methodological_group") == key
                    ],
                }
                for key, label in group_labels.items()
            ],
            "primary_values": [float(value) for value in primary_values],
            "primary_statistics": primary_statistics,
            "primary_values_by_basis": primary_values_by_basis,
            "primary_statistics_by_basis": {
                basis: _primary_statistics(values)
                for basis, values in primary_values_by_basis.items()
            },
            "collection": status,
            "legacy_candidate_values_excluded": True,
            "objective": normalized_objective,
            "objective_threshold": status["objective_threshold"],
            "objective_referential_revision": status["objective_referential_revision"],
            "estimator": estimator,
            "recommended_estimate": recommended_estimate,
            "objective_estimate": {
                "objective": normalized_objective,
                "metric": estimator,
                "value": recommended_estimate,
                "interval": objective_interval,
                "threshold": status["objective_threshold"],
            },
            "limitation": limitation,
            "sensitivity_analysis": sensitivity,
            "contrary_evidence_preserved": True,
            "methodology": {
                "validity": "verified_evidence_and_revisioned_comparability",
                "primary_sample": "direct_only_distinct_sources_capped_at_target",
                "partial_visibility": "visible_outside_primary_statistics",
                "price_basis": status["search_policy"],
                "objective_effect": "search_priority_and_estimator_only",
                "price_basis_transformations": "revision_scoped_and_auditable",
            },
        }

    # ------------------------------------------------------------------
    # Immutable report sample snapshots
    # ------------------------------------------------------------------
    def freeze_sample(
        self,
        db: Session,
        workspace_id: str,
        assessment_ids: Sequence[str],
        *,
        referential_revision: str,
        created_by: Optional[str] = None,
        metric: Optional[str] = None,
        exclusion_reasons: Optional[dict[str, str]] = None,
        objective: str = "neutral",
        objective_threshold: Any = None,
        objective_referential_revision: Optional[str] = None,
        limitation: Optional[str] = None,
        sensitivity_analysis: Optional[dict[str, Any]] = None,
    ) -> FrozenReport:
        self._workspace(db, workspace_id)
        revision = _clean_text(referential_revision, required=True, field="referential_revision")
        normalized_objective = _normalize_objective(objective)
        estimator = _objective_metric(normalized_objective, metric)
        threshold = None
        if objective_threshold is not None:
            try:
                threshold = float(objective_threshold)
            except (TypeError, ValueError) as exc:
                raise ValueError("objective_threshold deve ser numérico") from exc
        if not assessment_ids:
            raise ValueError("amostra congelada exige ao menos uma avaliação")
        ordered_ids: list[str] = []
        seen: set[str] = set()
        for assessment_id in assessment_ids:
            assessment_id = str(assessment_id)
            if assessment_id in seen:
                raise ValueError(f"Avaliação {assessment_id} repetida na amostra")
            assessment = self._assessment(db, workspace_id, assessment_id)
            if assessment.referential_revision != revision:
                raise ValueError("Todas as avaliações congeladas devem usar a mesma referential revision")
            self._observation(db, workspace_id, assessment.observation_id)
            ordered_ids.append(assessment_id)
            seen.add(assessment_id)
        reasons = exclusion_reasons or {}
        transformations = self._latest_transformations(db, workspace_id, revision)
        entries: list[dict[str, Any]] = []
        for position, assessment_id in enumerate(ordered_ids):
            assessment = self._assessment(db, workspace_id, assessment_id)
            observation = self._observation(db, workspace_id, assessment.observation_id)
            transformation = transformations.get(assessment.id)
            reason = reasons.get(assessment_id)
            entries.append(
                {
                    "assessment_id": assessment_id,
                    "observation_id": observation.id,
                    "position": position,
                    "included": not bool(reason),
                    "exclusion_reason": reason,
                    "observation": self.observation_payload(observation),
                    "assessment": self.assessment_payload(assessment),
                    "transformation": (
                        self.transformation_payload(transformation)
                        if transformation is not None
                        else None
                    ),
                    "statistical_value": self._statistical_value(
                        observation,
                        assessment,
                        transformations,
                    ),
                }
            )
        direct_values: list[float] = []
        direct_ids: set[str] = set()
        partial_values: list[float] = []
        estimated_values: list[float] = []
        for entry in entries:
            if not entry["included"]:
                continue
            observation_data = entry["observation"]
            value = observation_data.get("total_price")
            if value is None:
                value = observation_data.get("unit_price")
            if value is None:
                continue
            numeric_value = float(value)
            assessment_data = entry["assessment"]
            statistical_value = entry.get("statistical_value")
            if statistical_value is not None:
                direct_values.append(float(statistical_value))
                direct_ids.add(str(entry["observation_id"]))
            if assessment_data.get("comparability_status") == "partial":
                partial_values.append(numeric_value)
            if (
                observation_data.get("price_basis") == "estimated"
                and str(entry["observation_id"]) not in direct_ids
            ):
                estimated_values.append(numeric_value)
        direct_stats = _primary_statistics(direct_values)
        computed_sensitivity = {
            "primary_direct": direct_stats,
            "partial_included": _primary_statistics(direct_values + partial_values),
            "estimated_included": _primary_statistics(direct_values + estimated_values),
            "partial_values": partial_values,
            "estimated_values": estimated_values,
            "partial_included_in_primary": False,
            "estimated_included_only_after_homologated_exhaustion": True,
        }
        if sensitivity_analysis is not None:
            computed_sensitivity = sensitivity_analysis
        direct_count = len(direct_values)
        frozen_limitation = _clean_text(limitation)
        if frozen_limitation is None and direct_count < self.policy.target_direct_observations:
            frozen_limitation = (
                f"Amostra congelada com {direct_count} observações diretamente válidas; "
                f"meta configurada: {self.policy.target_direct_observations}."
            )
        hash_input = json.dumps(entries, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)
        report = FrozenReport(
            workspace_id=workspace_id,
            referential_revision=revision,
            metric=estimator,
            objective=normalized_objective,
            objective_threshold=threshold,
            objective_referential_revision=(
                _clean_text(objective_referential_revision) or revision
            ),
            limitation=frozen_limitation,
            sensitivity_analysis_json=json.dumps(
                computed_sensitivity, ensure_ascii=False, sort_keys=True, default=str
            ),
            created_by=_clean_text(created_by),
            sample_hash=hashlib.sha256(hash_input.encode("utf-8")).hexdigest(),
            created_at=self.clock(),
        )
        db.add(report)
        db.flush()
        for entry in entries:
            db.add(
                FrozenPriceObservation(
                    report_id=report.id,
                    observation_id=entry["observation_id"],
                    assessment_id=entry["assessment_id"],
                    position=entry["position"],
                    included=entry["included"],
                    exclusion_reason=entry["exclusion_reason"],
                    observation_snapshot_json=json.dumps(entry["observation"], ensure_ascii=False, sort_keys=True, default=str),
                    assessment_snapshot_json=json.dumps(entry["assessment"], ensure_ascii=False, sort_keys=True, default=str),
                    transformation_snapshot_json=(
                        json.dumps(
                            entry["transformation"],
                            ensure_ascii=False,
                            sort_keys=True,
                            default=str,
                        )
                        if entry.get("transformation") is not None
                        else None
                    ),
                    created_at=self.clock(),
                )
            )
        db.commit()
        db.refresh(report)
        return report

    freeze_observation_sample = freeze_sample

    def get_frozen_sample(self, db: Session, workspace_id: str, report_id: str) -> dict[str, Any]:
        self._workspace(db, workspace_id)
        report = db.query(FrozenReport).filter_by(id=report_id, workspace_id=workspace_id).first()
        if report is None:
            raise ValueError(f"Relatório congelado {report_id} não encontrado")
        rows = (
            db.query(FrozenPriceObservation)
            .filter_by(report_id=report.id)
            .order_by(FrozenPriceObservation.position.asc(), FrozenPriceObservation.id.asc())
            .all()
        )
        entries = []
        for row in rows:
            entries.append(
                {
                    "assessment_id": row.assessment_id,
                    "observation_id": row.observation_id,
                    "position": row.position,
                    "included": row.included,
                    "exclusion_reason": row.exclusion_reason,
                    "observation": _loads(row.observation_snapshot_json, {}),
                    "assessment": _loads(row.assessment_snapshot_json, {}),
                    "transformation": _loads(
                        row.transformation_snapshot_json,
                        None,
                    ),
                }
            )
        return {
            "report_id": report.id,
            "workspace_id": report.workspace_id,
            "referential_revision": report.referential_revision,
            "metric": report.metric,
            "objective": report.objective,
            "objective_threshold": report.objective_threshold,
            "objective_referential_revision": report.objective_referential_revision,
            "limitation": report.limitation,
            "sensitivity_analysis": _loads(report.sensitivity_analysis_json, {}),
            "created_by": report.created_by,
            "created_at": report.created_at,
            "sample_hash": report.sample_hash,
            "entries": entries,
        }
