"""Price Research adapter for Investigation deletion-retention checkpoints."""

from __future__ import annotations

from sqlalchemy.orm import Session

from app.db.price_evidence_models import PriceObservation
from app.investigation.retention import InvestigationAdmittedState


class PriceResearchAdmittedStateAdapter:
    """Project verified Price Research evidence into provider-neutral checkpoint refs."""

    def read(
        self,
        db: Session,
        *,
        workspace_id: str,
        primary_capability: str,
        candidate_ids: tuple[int, ...],
    ) -> InvestigationAdmittedState:
        if primary_capability != "pesquisa_precos" or not candidate_ids:
            return InvestigationAdmittedState()
        observations = (
            db.query(PriceObservation)
            .filter(
                PriceObservation.workspace_id == workspace_id,
                PriceObservation.candidate_id.in_(candidate_ids),
                PriceObservation.verification_state == "verified",
            )
            .order_by(
                PriceObservation.candidate_id.asc(),
                PriceObservation.created_at.asc(),
                PriceObservation.id.asc(),
            )
            .all()
        )
        evidence_refs = tuple(str(observation.id) for observation in observations)
        source_refs: list[str] = []
        for observation in observations:
            source_ref = observation.source_reference or observation.source_identity
            if source_ref and source_ref not in source_refs:
                source_refs.append(str(source_ref))
        return InvestigationAdmittedState(
            admitted_evidence_refs=evidence_refs,
            important_source_refs=tuple(source_refs),
        )
