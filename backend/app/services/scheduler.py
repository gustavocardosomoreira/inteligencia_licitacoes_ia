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
from types import SimpleNamespace
from typing import List, Optional

from sqlalchemy.orm import Session

from app.db.session import SessionLocal
from app.procurement import (
    ExecutionClass,
    ProcurementAcquisition,
    ResourceKind,
    get_procurement_acquisition,
)
from app.workspace_core import (
    AuthorizationPolicy,
    BackgroundCases,
    ExecutionContext,
    ExecutionOrigin,
    PermitAllAuthorizationPolicy,
    WorkspaceCoreService,
)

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
        session_factory=SessionLocal,
        authorization_policy: Optional[AuthorizationPolicy] = None,
    ):
        self._active_workspace_id: Optional[str] = None
        self._running = False
        self._thread: Optional[threading.Thread] = None
        self._lock = threading.Lock()
        self._procurement = procurement_acquisition or get_procurement_acquisition()
        self._sleep = sleep_fn or time.sleep
        self._session_factory = session_factory
        self._authorization_policy = (
            authorization_policy or PermitAllAuthorizationPolicy()
        )
        self._background_cases = BackgroundCases(
            WorkspaceCoreService(), self._authorization_policy
        )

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
        db = self._session_factory()
        try:
            candidates = self._get_candidates_needing_enrichment(db)
        finally:
            db.close()
        if not candidates:
            return

        for idx, cand in enumerate(candidates):
            if not self._running:
                break

            fetch_type = self._determine_fetch_type(random.random())
            candidate_db = self._session_factory()
            try:
                self._enrich_one_candidate(candidate_db, cand, fetch_type)
            finally:
                candidate_db.close()

            delay = self._get_delay(idx)
            self._sleep(delay)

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
    ) -> List[SimpleNamespace]:
        """
        Query candidates eligible for background enrichment.

        If workspace_id is given, returns only candidates from that workspace.
        Otherwise, returns candidates from all workspaces ordered by updated_at DESC.
        Procurement owns cache/freshness decisions, so legacy candidate projection
        columns never exclude a candidate from acquisition.
        """
        active_id = workspace_id if workspace_id is not None else self.get_active_workspace_id()
        if active_id is not None:
            context = ExecutionContext.system(
                active_id,
                subject="metadata-scheduler",
                origin=ExecutionOrigin.SCHEDULER,
            )
            rows = self._background_cases.list_candidates(db, context, active_id)
            if rows or workspace_id is not None:
                return [SimpleNamespace(**row) for row in rows]

        # `_poll_once()` may fall back from an empty active workspace to the
        # global queue, but that is a distinct cross-workspace read and must
        # receive its own authorization before any global query is executed.
        global_context = ExecutionContext.system(
            None,
            subject="metadata-scheduler",
            origin=ExecutionOrigin.SCHEDULER,
        )
        rows = self._background_cases.list_candidates(db, global_context, None)
        return [SimpleNamespace(**row) for row in rows]

    def _enrich_one_candidate(
        self, db: Session, candidate: SimpleNamespace, fetch_type: str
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
            context = ExecutionContext.system(
                workspace_id,
                subject="metadata-scheduler",
                origin=ExecutionOrigin.SCHEDULER,
            )
            scoped_candidate = self._background_cases.candidate(
                db, context, workspace_id, candidate_id
            )
            if scoped_candidate is None:
                return
            numero_controle_pncp = scoped_candidate["numero_controle_pncp"]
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
            self._background_cases.apply_hydration(
                db,
                context,
                workspace_id,
                candidate_id,
                hydration,
            )
        except Exception as e:
            logger.error(
                f"Error enriching {candidate.numero_controle_pncp} ({fetch_type}): {e}"
            )
            db.rollback()


# Module-level singleton
scheduler = MetadataScheduler()
