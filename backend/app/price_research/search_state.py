"""Durable bounded-search results; source policy never trusts a model's flag."""

from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from app.db.price_evidence_models import PriceSearchReceipt


class PriceSearchState:
    @staticmethod
    def record(
        db: Session,
        workspace_id: str,
        revision: str,
        reference_target_key: str,
        *,
        query: str,
        result: dict[str, Any],
        actor: str,
    ) -> str | None:
        """Called only by the expansion case after its source I/O and revalidation."""
        if not result.get("searches") or result.get("status") == "erro":
            return None
        previous = db.query(PriceSearchReceipt).filter_by(
            workspace_id=workspace_id, referential_revision=revision,
            reference_target_key=reference_target_key,
        ).order_by(PriceSearchReceipt.created_at.desc()).first()
        now = datetime.now(timezone.utc)
        if previous is not None:
            from datetime import timedelta

            prior = previous.created_at
            if prior.tzinfo is None:
                prior = prior.replace(tzinfo=timezone.utc)
            now = max(now, prior + timedelta(microseconds=1))
        receipt = PriceSearchReceipt(
            workspace_id=workspace_id, referential_revision=revision,
            reference_target_key=reference_target_key, query_text=query,
            result_status=str(result["status"]),
            homologated_search_exhausted=bool(result.get("homologated_search_exhausted")),
            recorded_by=actor, created_at=now,
        )
        db.add(receipt)
        db.commit()
        return receipt.id

    @staticmethod
    def homologated_exhausted(
        db: Session, workspace_id: str, revision: str, reference_target_key: str
    ) -> bool:
        receipt = db.query(PriceSearchReceipt).filter_by(
            workspace_id=workspace_id, referential_revision=revision,
            reference_target_key=reference_target_key,
        ).order_by(PriceSearchReceipt.created_at.desc(), PriceSearchReceipt.id.desc()).first()
        return bool(receipt is not None and receipt.homologated_search_exhausted)
