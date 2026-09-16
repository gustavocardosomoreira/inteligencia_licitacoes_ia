"""Price Research adapter for Investigation deletion-retention checkpoints."""

from __future__ import annotations

import json

from sqlalchemy.orm import Session

from app.db.price_evidence_models import PriceObservation, PriceResearchFinding
from app.domain.research_capability import is_price_research
from app.investigation.retention import InvestigationAdmittedState


class PriceResearchAdmittedStateAdapter:
    """Project verified Price Research evidence into provider-neutral checkpoint refs."""

    def read(
        self,
        db: Session,
        *,
        workspace_id: str,
        investigation_id: str,
        primary_capability: str,
        candidate_ids: tuple[int, ...],
    ) -> InvestigationAdmittedState:
        if not is_price_research(primary_capability):
            return InvestigationAdmittedState()
        findings = (
            db.query(PriceResearchFinding)
            .filter_by(
                workspace_id=workspace_id,
                investigation_id=investigation_id,
            )
            .order_by(
                PriceResearchFinding.created_at.asc(),
                PriceResearchFinding.id.asc(),
            )
            .all()
        )
        finding_evidence_ids = {
            str(evidence_id).strip()
            for finding in findings
            for evidence_id in (json.loads(finding.evidence_refs_json) or [])
            if str(evidence_id).strip()
        }
        query = db.query(PriceObservation).filter(
            PriceObservation.workspace_id == workspace_id,
            PriceObservation.verification_state == "verified",
        )
        if candidate_ids:
            query = query.filter(
                (PriceObservation.candidate_id.in_(candidate_ids))
                | PriceObservation.id.in_(finding_evidence_ids)
            )
        elif finding_evidence_ids:
            query = query.filter(PriceObservation.id.in_(finding_evidence_ids))
        else:
            query = query.filter(False)
        observations = query.order_by(
            PriceObservation.candidate_id.asc(),
            PriceObservation.created_at.asc(),
            PriceObservation.id.asc(),
        ).all()
        evidence_refs = tuple(str(observation.id) for observation in observations)
        source_refs: list[str] = []
        for observation in observations:
            source_ref = observation.source_reference or observation.source_identity
            if source_ref and source_ref not in source_refs:
                source_refs.append(str(source_ref))
        finding_refs = tuple(str(finding.id) for finding in findings)
        return InvestigationAdmittedState(
            admitted_evidence_refs=evidence_refs,
            admitted_finding_refs=finding_refs,
            important_source_refs=tuple(source_refs),
        )
