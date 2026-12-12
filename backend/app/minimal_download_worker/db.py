from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
import json
from pathlib import Path
import shutil
import time
import uuid

from psycopg.rows import dict_row

from app.db.connectivity import connect_postgres
from app.minimal_download_worker.runtime import ExportAttempt, artifact_path


MAX_RECOVERY_ATTEMPTS = 5


def normalize_database_url(value: str) -> str:
    value = (value or "").strip()
    if value.startswith("postgresql+psycopg://"):
        return "postgresql://" + value[len("postgresql+psycopg://") :]
    if value.startswith("postgres://"):
        return "postgresql://" + value[len("postgres://") :]
    return value


@dataclass(frozen=True, slots=True)
class ArtifactRecord:
    job_id: str
    workspace_id: str
    status: str
    artifact_key: str | None
    filename: str | None
    expires_at: datetime | None

    @property
    def ready(self) -> bool:
        return self.status in {"completed", "completed_partial"} and bool(self.artifact_key)


class DirectExportStore:
    """Small psycopg adapter for the independently sleepable export runtime."""

    _UPDATE_FIELDS = frozenset({
        "candidate_completed",
        "file_total",
        "file_completed",
        "bytes_processed",
        "omitted_count",
    })

    def __init__(self, database_url: str) -> None:
        self.database_url = normalize_database_url(database_url)
        if not self.database_url.startswith("postgresql://"):
            raise ValueError("download worker requires PostgreSQL DATABASE_URL")

    @contextmanager
    def connection(self):
        with connect_postgres(self.database_url, row_factory=dict_row) as conn:
            yield conn

    def reconcile_stale(self) -> int:
        with self.connection() as conn, conn.transaction():
            failed = conn.execute(
                """
                UPDATE workspace_document_exports SET
                    status = 'failed',
                    error = 'A exportação não conseguiu progredir após as tentativas de recuperação.',
                    completed_at = CURRENT_TIMESTAMP,
                    run_token = NULL,
                    lease_expires_at = NULL,
                    updated_at = CURRENT_TIMESTAMP
                WHERE status = 'running'
                  AND (lease_expires_at IS NULL OR lease_expires_at <= CURRENT_TIMESTAMP)
                  AND recovery_count >= %(max_recovery)s
                """,
                {"max_recovery": MAX_RECOVERY_ATTEMPTS},
            ).rowcount
            recovered = conn.execute(
                """
                UPDATE workspace_document_exports SET
                    status = 'queued',
                    run_token = NULL,
                    lease_expires_at = NULL,
                    recovery_count = recovery_count + 1,
                    last_enqueued_at = NULL,
                    updated_at = CURRENT_TIMESTAMP
                WHERE status = 'running'
                  AND (lease_expires_at IS NULL OR lease_expires_at <= CURRENT_TIMESTAMP)
                  AND recovery_count < %(max_recovery)s
                """,
                {"max_recovery": MAX_RECOVERY_ATTEMPTS},
            ).rowcount
        return int(failed or 0) + int(recovered or 0)

    def claim_next(self, *, lease_seconds: int) -> ExportAttempt | None:
        with self.connection() as conn, conn.transaction():
            while True:
                token = str(uuid.uuid4())
                row = conn.execute(
                    """
                    SELECT id, workspace_id, scope, candidate_ids_json
                    FROM workspace_document_exports
                    WHERE status = 'queued'
                    ORDER BY created_at ASC, id ASC
                    FOR UPDATE SKIP LOCKED
                    LIMIT 1
                    """,
                ).fetchone()
                if row is None:
                    return None
                updated = conn.execute(
                    """
                    UPDATE workspace_document_exports SET
                        status = 'running',
                        run_token = %(token)s,
                        lease_expires_at = CURRENT_TIMESTAMP + (%(lease_seconds)s * INTERVAL '1 second'),
                        started_at = CURRENT_TIMESTAMP,
                        error = NULL,
                        candidate_completed = 0,
                        file_total = 0,
                        file_completed = 0,
                        bytes_processed = 0,
                        omitted_count = 0,
                        updated_at = CURRENT_TIMESTAMP
                    WHERE id = %(job_id)s AND status = 'queued'
                    """,
                    {
                        "token": token,
                        "lease_seconds": lease_seconds,
                        "job_id": row["id"],
                    },
                )
                if updated.rowcount != 1:
                    return None
                try:
                    candidate_ids = tuple(int(value) for value in json.loads(row["candidate_ids_json"]))
                except (TypeError, ValueError, json.JSONDecodeError):
                    candidate_ids = ()
                candidates: dict[int, str] = {}
                if candidate_ids:
                    candidate_rows = conn.execute(
                        """
                        SELECT id, numero_controle_pncp
                        FROM workspace_candidates
                        WHERE workspace_id = %(workspace_id)s
                          AND id = ANY(%(candidate_ids)s)
                          AND merged_into_candidate_id IS NULL
                        """,
                        {
                            "workspace_id": row["workspace_id"],
                            "candidate_ids": list(candidate_ids),
                        },
                    ).fetchall()
                    candidates = {
                        int(item["id"]): str(item["numero_controle_pncp"])
                        for item in candidate_rows
                        if item["numero_controle_pncp"]
                    }
                if not candidate_ids or len(candidates) != len(candidate_ids):
                    conn.execute(
                        """
                        UPDATE workspace_document_exports SET
                            status = 'failed',
                            error = 'A seleção da exportação deixou de ser válida neste Workspace.',
                            completed_at = CURRENT_TIMESTAMP,
                            run_token = NULL,
                            lease_expires_at = NULL,
                            updated_at = CURRENT_TIMESTAMP
                        WHERE id = %(job_id)s AND run_token = %(token)s
                        """,
                        {"job_id": row["id"], "token": token},
                    )
                    continue
                return ExportAttempt(
                    job_id=str(row["id"]),
                    run_token=token,
                    workspace_id=str(row["workspace_id"]),
                    scope=str(row["scope"]),
                    candidate_ids=candidate_ids,
                    candidates=candidates,
                )

    def renew(self, attempt: ExportAttempt, *, lease_seconds: int) -> bool:
        with self.connection() as conn, conn.transaction():
            result = conn.execute(
                """
                UPDATE workspace_document_exports SET
                    lease_expires_at = CURRENT_TIMESTAMP + (%(lease_seconds)s * INTERVAL '1 second'),
                    updated_at = CURRENT_TIMESTAMP
                WHERE id = %(job_id)s
                  AND status = 'running'
                  AND run_token = %(token)s
                  AND lease_expires_at > CURRENT_TIMESTAMP
                """,
                {
                    "lease_seconds": lease_seconds,
                    "job_id": attempt.job_id,
                    "token": attempt.run_token,
                },
            )
        return result.rowcount == 1

    def update(self, attempt: ExportAttempt, *, lease_seconds: int, **values) -> bool:
        unknown = set(values) - self._UPDATE_FIELDS
        if unknown:
            raise ValueError(f"unsupported export update fields: {sorted(unknown)}")
        assignments = [f"{name} = %({name})s" for name in values]
        assignments.extend([
            "lease_expires_at = CURRENT_TIMESTAMP + (%(lease_seconds)s * INTERVAL '1 second')",
            "updated_at = CURRENT_TIMESTAMP",
        ])
        params = dict(values)
        params.update({
            "lease_seconds": lease_seconds,
            "job_id": attempt.job_id,
            "token": attempt.run_token,
        })
        with self.connection() as conn, conn.transaction():
            result = conn.execute(
                f"""
                UPDATE workspace_document_exports SET {', '.join(assignments)}
                WHERE id = %(job_id)s
                  AND status = 'running'
                  AND run_token = %(token)s
                  AND lease_expires_at > CURRENT_TIMESTAMP
                """,
                params,
            )
        return result.rowcount == 1

    def finish(
        self,
        attempt: ExportAttempt,
        *,
        partial: bool,
        artifact_key: str,
        filename: str,
        source_bytes: int,
        omitted_count: int,
        artifact_ttl_seconds: int,
    ) -> bool:
        with self.connection() as conn, conn.transaction():
            result = conn.execute(
                """
                UPDATE workspace_document_exports SET
                    status = %(status)s,
                    artifact_key = %(artifact_key)s,
                    filename = %(filename)s,
                    completed_at = CURRENT_TIMESTAMP,
                    expires_at = CURRENT_TIMESTAMP + (%(ttl)s * INTERVAL '1 second'),
                    bytes_processed = %(source_bytes)s,
                    omitted_count = %(omitted_count)s,
                    run_token = NULL,
                    lease_expires_at = NULL,
                    updated_at = CURRENT_TIMESTAMP
                WHERE id = %(job_id)s
                  AND status = 'running'
                  AND run_token = %(token)s
                  AND lease_expires_at > CURRENT_TIMESTAMP
                """,
                {
                    "status": "completed_partial" if partial else "completed",
                    "artifact_key": artifact_key,
                    "filename": filename,
                    "ttl": artifact_ttl_seconds,
                    "source_bytes": source_bytes,
                    "omitted_count": omitted_count,
                    "job_id": attempt.job_id,
                    "token": attempt.run_token,
                },
            )
        return result.rowcount == 1

    def fail(self, attempt: ExportAttempt, message: str) -> bool:
        with self.connection() as conn, conn.transaction():
            result = conn.execute(
                """
                UPDATE workspace_document_exports SET
                    status = 'failed',
                    error = %(message)s,
                    completed_at = CURRENT_TIMESTAMP,
                    expires_at = NULL,
                    artifact_key = NULL,
                    run_token = NULL,
                    lease_expires_at = NULL,
                    updated_at = CURRENT_TIMESTAMP
                WHERE id = %(job_id)s
                  AND status = 'running'
                  AND run_token = %(token)s
                  AND lease_expires_at > CURRENT_TIMESTAMP
                """,
                {
                    "message": message,
                    "job_id": attempt.job_id,
                    "token": attempt.run_token,
                },
            )
        return result.rowcount == 1

    def get_artifact(self, job_id: str) -> ArtifactRecord | None:
        with self.connection() as conn, conn.transaction():
            row = conn.execute(
                """
                SELECT id, workspace_id, status, artifact_key, filename, expires_at
                FROM workspace_document_exports WHERE id = %(job_id)s
                """,
                {"job_id": job_id},
            ).fetchone()
            if row is None:
                return None
            expires_at = row["expires_at"]
            if (
                row["status"] in {"completed", "completed_partial"}
                and expires_at is not None
                and expires_at <= datetime.now(timezone.utc)
            ):
                conn.execute(
                    """
                    UPDATE workspace_document_exports SET status = 'expired', updated_at = CURRENT_TIMESTAMP
                    WHERE id = %(job_id)s AND status IN ('completed', 'completed_partial')
                    """,
                    {"job_id": job_id},
                )
                row = dict(row)
                row["status"] = "expired"
            return ArtifactRecord(
                job_id=str(row["id"]),
                workspace_id=str(row["workspace_id"]),
                status=str(row["status"]),
                artifact_key=row["artifact_key"],
                filename=row["filename"],
                expires_at=row["expires_at"],
            )

    def cleanup_expired(self, root: Path, *, ttl_seconds: int) -> int:
        root = Path(root)
        with self.connection() as conn, conn.transaction():
            rows = conn.execute(
                """
                SELECT id, artifact_key
                FROM workspace_document_exports
                WHERE expires_at IS NOT NULL
                  AND expires_at <= CURRENT_TIMESTAMP
                  AND artifact_key IS NOT NULL
                  AND status IN ('completed', 'completed_partial', 'expired')
                """
            ).fetchall()
            conn.execute(
                """
                UPDATE workspace_document_exports SET status = 'expired', updated_at = CURRENT_TIMESTAMP
                WHERE expires_at IS NOT NULL
                  AND expires_at <= CURRENT_TIMESTAMP
                  AND status IN ('completed', 'completed_partial')
                """
            )
            active = conn.execute(
                """
                SELECT id, run_token, artifact_key
                FROM workspace_document_exports
                WHERE status = 'running'
                """
            ).fetchall()
            referenced = conn.execute(
                """
                SELECT artifact_key
                FROM workspace_document_exports
                WHERE artifact_key IS NOT NULL
                """
            ).fetchall()
        cleaned = 0
        cleared_artifacts: list[tuple[str, str]] = []
        for row in rows:
            artifact_key = str(row["artifact_key"])
            path = root / "artifacts" / artifact_key
            removed = False
            try:
                if path.exists():
                    path.unlink()
                    cleaned += 1
                removed = not path.exists()
            except OSError:
                pass
            if removed:
                cleared_artifacts.append((str(row["id"]), artifact_key))

        if cleared_artifacts:
            with self.connection() as conn, conn.transaction():
                for job_id, artifact_key in cleared_artifacts:
                    conn.execute(
                        """
                        UPDATE workspace_document_exports SET
                            artifact_key = NULL,
                            updated_at = CURRENT_TIMESTAMP
                        WHERE id = %(job_id)s
                          AND artifact_key = %(artifact_key)s
                          AND expires_at IS NOT NULL
                          AND expires_at <= CURRENT_TIMESTAMP
                          AND status IN ('completed', 'completed_partial', 'expired')
                        """,
                        {"job_id": job_id, "artifact_key": artifact_key},
                    )

        protected_tokens = {
            (str(row["id"]), str(row["run_token"]))
            for row in active
            if row["run_token"]
        }
        protected_artifacts = {
            str(row["artifact_key"])
            for row in referenced
            if row["artifact_key"]
        }
        for _job_id, artifact_key in cleared_artifacts:
            protected_artifacts.discard(artifact_key)
        for job_id, run_token in protected_tokens:
            protected_artifacts.add(f"{job_id}_{run_token}.zip")
            protected_artifacts.add(f"{job_id}_{run_token}.zip.partial")
        cutoff = time.time() - ttl_seconds
        staging_root = root / "staging"
        if staging_root.exists():
            for job_dir in staging_root.iterdir():
                if not job_dir.is_dir():
                    continue
                for token_dir in job_dir.iterdir():
                    if not token_dir.is_dir() or (job_dir.name, token_dir.name) in protected_tokens:
                        continue
                    try:
                        if token_dir.stat().st_mtime <= cutoff:
                            shutil.rmtree(token_dir, ignore_errors=True)
                            cleaned += 1
                    except OSError:
                        pass
        artifact_root = root / "artifacts"
        if artifact_root.exists():
            for path in artifact_root.glob("*.partial"):
                if path.name in protected_artifacts:
                    continue
                try:
                    if path.stat().st_mtime <= cutoff:
                        path.unlink(missing_ok=True)
                        cleaned += 1
                except OSError:
                    pass
            for path in artifact_root.glob("*.zip"):
                if path.name in protected_artifacts or path.is_symlink() or not path.is_file():
                    continue
                try:
                    artifact_path(path.name, storage_root=root)
                except ValueError:
                    continue
                try:
                    if path.stat().st_mtime <= cutoff:
                        path.unlink(missing_ok=True)
                        cleaned += 1
                except OSError:
                    pass
        return cleaned

    def extend_provider_cooldown(self, seconds: float) -> None:
        seconds = max(0.0, float(seconds))
        with self.connection() as conn, conn.transaction():
            conn.execute(
                """
                INSERT INTO procurement_provider_cooldowns
                    (provider_key, cooldown_until, updated_at)
                VALUES (
                    'pncp', CURRENT_TIMESTAMP + (%(seconds)s * INTERVAL '1 second'),
                    CURRENT_TIMESTAMP
                )
                ON CONFLICT (provider_key) DO UPDATE SET
                    cooldown_until = GREATEST(
                        procurement_provider_cooldowns.cooldown_until,
                        EXCLUDED.cooldown_until
                    ),
                    updated_at = CURRENT_TIMESTAMP
                """,
                {"seconds": seconds},
            )

    def provider_cooldown_remaining(self) -> float:
        with self.connection() as conn:
            row = conn.execute(
                """
                SELECT COALESCE(GREATEST(0, EXTRACT(EPOCH FROM
                    (cooldown_until - CURRENT_TIMESTAMP))), 0) AS remaining
                FROM procurement_provider_cooldowns WHERE provider_key = 'pncp'
                """
            ).fetchone()
        return max(0.0, float(row["remaining"] if row else 0.0))

    def wait_for_provider_cooldown(self) -> float:
        waited = 0.0
        while True:
            remaining = self.provider_cooldown_remaining()
            if remaining <= 0:
                return waited
            time.sleep(remaining)
            waited += remaining
