"""
MetadataScheduler — Always-on background daemon for pre-fetching PNCP metadata.

Polls workspace candidates continuously, fetching metadata/atas/contratos
with workspace-aware priority, 3-stage rate limiting, and 70/15/15 queue weighting.

Architecture decision: ADR-003
"""

import logging
import random
import threading
import time
from typing import List, Optional

from sqlalchemy.orm import Session

from app.db.session import SessionLocal
from app.db.workspace_models import Workspace, WorkspaceCandidate
from app.procurement import (
    ExecutionClass,
    ProcurementAcquisition,
    ResourceKind,
    get_procurement_acquisition,
)
from app.services.candidate_detail import apply_procurement_hydration

logger = logging.getLogger(__name__)


class MetadataScheduler:
    """
    Background daemon thread that continuously pre-fetches PNCP metadata
    for workspace candidates. Respects workspace priority and rate limits.
    """

    def __init__(
        self,
        procurement_acquisition: Optional[ProcurementAcquisition] = None,
        *,
        sleep_fn=None,
    ):
        self._active_workspace_id: Optional[str] = None
        self._running = False
        self._thread: Optional[threading.Thread] = None
        self._lock = threading.Lock()
        self._procurement = procurement_acquisition or get_procurement_acquisition()
        self._sleep = sleep_fn or time.sleep

        # Rate limiting constants (3-stage delays)
        self.DELAY_STAGE1 = 0.3   # 300ms for top 5
        self.DELAY_STAGE2 = 5.0   # 5s for #6-30
        self.DELAY_STAGE3 = 10.0  # 10s for #31+
        self.FAST_N = 5
        self.SLOW_N = 30

        # Queue weighting: 70% metadata, 15% atas, 15% contratos
        self.WEIGHT_METADATA = 0.70
        self.WEIGHT_ATAS = 0.15
        self.WEIGHT_CONTRATOS = 0.15

        # Idle sleep
        self.IDLE_SLEEP_SECONDS = 60

    def set_active_workspace_id(self, workspace_id: Optional[str]):
        """Thread-safe setter for the active workspace."""
        with self._lock:
            self._active_workspace_id = workspace_id

    def get_active_workspace_id(self) -> Optional[str]:
        """Thread-safe getter for the active workspace."""
        with self._lock:
            return self._active_workspace_id

    def start(self):
        """Start the background daemon thread."""
        if self._running:
            return
        self._running = True
        self._thread = threading.Thread(target=self._poll_loop, daemon=True, name="metadata-scheduler")
        self._thread.start()
        logger.info("MetadataScheduler started.")

    def stop(self):
        """Stop the background daemon thread."""
        self._running = False
        if self._thread:
            self._thread.join(timeout=5)
        logger.info("MetadataScheduler stopped.")

    def _poll_loop(self):
        """Main polling loop — runs forever until stopped."""
        while self._running:
            try:
                self._poll_once()
            except Exception as e:
                logger.error(f"MetadataScheduler poll error: {e}")
            self._sleep(self.IDLE_SLEEP_SECONDS)

    def _poll_once(self):
        """Single poll iteration: find candidates, enrich one, sleep, repeat."""
        db = SessionLocal()
        try:
            candidates = self._get_candidates_needing_enrichment(db)
            if not candidates:
                return

            for idx, cand in enumerate(candidates):
                if not self._running:
                    break

                fetch_type = self._determine_fetch_type(random.random())
                self._enrich_one_candidate(db, cand, fetch_type)

                delay = self._get_delay(idx)
                self._sleep(delay)
        finally:
            db.close()

    def _get_delay(self, index: int) -> float:
        """Return the delay for a given candidate index (3-stage)."""
        if index < self.FAST_N:
            return self.DELAY_STAGE1
        elif index < self.SLOW_N:
            return self.DELAY_STAGE2
        else:
            return self.DELAY_STAGE3

    def _determine_fetch_type(self, random_val: float) -> str:
        """70/15/15 weighting: metadata/atas/contratos."""
        if random_val < self.WEIGHT_METADATA:
            return "metadata"
        elif random_val < self.WEIGHT_METADATA + self.WEIGHT_ATAS:
            return "atas"
        else:
            return "contratos"

    def _get_candidates_needing_enrichment(
        self, db: Session, workspace_id: Optional[str] = None
    ) -> List[WorkspaceCandidate]:
        """
        Query candidates eligible for background enrichment.

        If workspace_id is given, returns only candidates from that workspace.
        Otherwise, returns candidates from all workspaces ordered by updated_at DESC.
        Procurement owns cache/freshness decisions, so legacy candidate projection
        columns never exclude a candidate from acquisition.
        """
        active_id = workspace_id if workspace_id is not None else self.get_active_workspace_id()

        base_filter = [
            WorkspaceCandidate.tem_resultado == True,  # noqa: E712
        ]

        if active_id:
            candidates = (
                db.query(WorkspaceCandidate)
                .filter(WorkspaceCandidate.workspace_id == active_id, *base_filter)
                .order_by(
                    WorkspaceCandidate.es_rank.asc().nullslast(),
                    WorkspaceCandidate.id.asc(),
                )
                .all()
            )
            if candidates:
                return candidates

        # Fallback: all workspaces by updated_at DESC
        candidates = (
            db.query(WorkspaceCandidate)
            .join(Workspace, WorkspaceCandidate.workspace_id == Workspace.id)
            .filter(
                *base_filter,
            )
            .order_by(
                Workspace.updated_at.desc(),
                WorkspaceCandidate.es_rank.asc().nullslast(),
                WorkspaceCandidate.id.asc(),
            )
            .all()
        )
        return candidates

    def _enrich_one_candidate(
        self, db: Session, candidate: WorkspaceCandidate, fetch_type: str
    ):
        """Hydrate one candidate through the shared Procurement interface."""
        try:
            resource_map = {
                "metadata": [
                    ResourceKind.METADATA,
                    ResourceKind.ITEMS,
                    ResourceKind.CONTRATACAO_FILES,
                ],
                "atas": [ResourceKind.ATA_ENTITIES],
                "contratos": [ResourceKind.CONTRATO_ENTITIES],
            }
            resources = resource_map.get(fetch_type)
            if not resources:
                return

            candidate_id = candidate.id
            workspace_id = candidate.workspace_id
            numero_controle_pncp = candidate.numero_controle_pncp
            execution_class = (
                ExecutionClass.ACTIVE_BACKGROUND
                if workspace_id == self.get_active_workspace_id()
                else ExecutionClass.BACKGROUND
            )

            # Release the scheduler's candidate-selection transaction before
            # remote I/O. Procurement persists cache records in short local sessions.
            db.rollback()
            hydration = self._procurement.hydrate(
                db,
                numero_controle_pncp,
                resources,
                execution_class=execution_class,
            )
            candidate = db.query(WorkspaceCandidate).filter_by(
                id=candidate_id,
                workspace_id=workspace_id,
            ).first()
            if candidate is None:
                return
            apply_procurement_hydration(candidate, hydration)
            db.commit()
        except Exception as e:
            logger.error(
                f"Error enriching {candidate.numero_controle_pncp} ({fetch_type}): {e}"
            )
            db.rollback()


# Module-level singleton
scheduler = MetadataScheduler()
