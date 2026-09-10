"""
MetadataScheduler — Always-on background daemon for pre-fetching PNCP metadata.

Polls workspace candidates continuously, fetching metadata/atas/contratos
with workspace-aware priority, 3-stage rate limiting, and 70/15/15 queue weighting.

Architecture decision: ADR-003
"""

import json
import logging
import random
import threading
import time
from datetime import datetime, timedelta, timezone
from typing import List, Optional

from sqlalchemy.orm import Session

from app.db.session import SessionLocal
from app.db.base import as_utc
from app.db.workspace_models import Workspace, WorkspaceCandidate

logger = logging.getLogger(__name__)


class MetadataScheduler:
    """
    Background daemon thread that continuously pre-fetches PNCP metadata
    for workspace candidates. Respects workspace priority and rate limits.
    """

    def __init__(self):
        self._active_workspace_id: Optional[str] = None
        self._running = False
        self._thread: Optional[threading.Thread] = None
        self._lock = threading.Lock()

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

        # Cache TTL
        self.CACHE_TTL_MESES = 3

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
            time.sleep(self.IDLE_SLEEP_SECONDS)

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
                time.sleep(delay)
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
        Query candidates that need enrichment.

        If workspace_id is given, returns only candidates from that workspace.
        Otherwise, returns candidates from all workspaces ordered by updated_at DESC.
        Only returns candidates with tem_resultado == True and missing data.
        """
        active_id = workspace_id if workspace_id is not None else self.get_active_workspace_id()

        base_filter = [
            WorkspaceCandidate.tem_resultado == True,  # noqa: E712
            # Skip fully enriched candidates (all 4 data types populated)
            ~(
                WorkspaceCandidate.metadata_json.isnot(None)
                & WorkspaceCandidate.atas_json.isnot(None)
                & WorkspaceCandidate.contratos_json.isnot(None)
                & WorkspaceCandidate.arquivos_json.isnot(None)
            ),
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

    def _needs_fetch(self, candidate: WorkspaceCandidate, fetch_type: str) -> bool:
        """Check if a candidate needs a specific type of fetch."""
        from dateutil.relativedelta import relativedelta

        hoje = datetime.now(timezone.utc)
        limite = hoje - relativedelta(months=self.CACHE_TTL_MESES)

        if fetch_type == "metadata":
            return (
                candidate.metadata_json is None
                or candidate.metadata_fetched_at is None
                or as_utc(candidate.metadata_fetched_at) < limite
            )
        elif fetch_type == "atas":
            return (
                candidate.atas_json is None
                or candidate.atas_fetched_at is None
                or as_utc(candidate.atas_fetched_at) < limite
            )
        elif fetch_type == "contratos":
            return (
                candidate.contratos_json is None
                or candidate.contratos_fetched_at is None
                or as_utc(candidate.contratos_fetched_at) < limite
            )
        return False

    def _enrich_one_candidate(
        self, db: Session, candidate: WorkspaceCandidate, fetch_type: str
    ):
        """Fetch one data type for a candidate and persist to DB."""
        try:
            # Lazy import to avoid circular imports
            from app.services.ingestion import IngestionService
            from app.integrations.pncp import parse_numero_controle_pncp, PNCPClient

            ingestion = IngestionService(db_session=db)

            if fetch_type == "metadata":
                self._fetch_metadata(db, ingestion, candidate)
            elif fetch_type == "atas":
                self._fetch_atas(db, ingestion, candidate)
            elif fetch_type == "contratos":
                self._fetch_contratos(db, ingestion, candidate)

            db.commit()
        except Exception as e:
            logger.error(
                f"Error enriching {candidate.numero_controle_pncp} ({fetch_type}): {e}"
            )
            db.rollback()

    def _fetch_metadata(self, db, ingestion, candidate: WorkspaceCandidate):
        """Fetch metadata and file list for a candidate."""
        ncp = candidate.numero_controle_pncp

        # Fetch metadata
        if self._needs_fetch(candidate, "metadata"):
            meta = ingestion.buscar_metadados_com_cache(ncp)
            if meta:
                candidate.metadata_json = json.dumps(meta.model_dump(), ensure_ascii=False)
                candidate.metadata_fetched_at = datetime.now(timezone.utc)

        # Fetch file metadata list
        if candidate.arquivos_fetched_at is None:
            arquivos = ingestion.buscar_arquivos_com_cache(ncp)
            if arquivos is not None:
                candidate.arquivos_json = json.dumps(arquivos, ensure_ascii=False)
                candidate.arquivos_fetched_at = datetime.now(timezone.utc)

    def _fetch_atas(self, db, ingestion, candidate: WorkspaceCandidate):
        """Fetch atas for a candidate from its parsed PNCP key."""
        if not self._needs_fetch(candidate, "atas"):
            return

        from app.integrations.pncp import parse_numero_controle_pncp

        cnpj, ano, seq = parse_numero_controle_pncp(candidate.numero_controle_pncp)
        if not (cnpj and ano and seq):
            return

        atas = ingestion.buscar_atas_com_cache(cnpj, ano, seq)
        if atas is not None:
            candidate.atas_json = json.dumps(atas, ensure_ascii=False)
            candidate.atas_fetched_at = datetime.now(timezone.utc)

    def _fetch_contratos(self, db, ingestion, candidate: WorkspaceCandidate):
        """Fetch contratos for a candidate from its parsed PNCP key."""
        if not self._needs_fetch(candidate, "contratos"):
            return

        from app.integrations.pncp import parse_numero_controle_pncp

        cnpj, ano, seq = parse_numero_controle_pncp(candidate.numero_controle_pncp)
        if not (cnpj and ano and seq):
            return

        contratos = ingestion.buscar_contratos_com_cache(cnpj, ano, seq)
        if contratos is not None:
            candidate.contratos_json = json.dumps(contratos, ensure_ascii=False)
            candidate.contratos_fetched_at = datetime.now(timezone.utc)


# Module-level singleton
scheduler = MetadataScheduler()
