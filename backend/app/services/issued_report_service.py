"""Persistence for immutable bytes of PDF reports that were actually emitted."""

from __future__ import annotations

import hashlib
import json
import os
from datetime import timezone
from pathlib import Path
import tempfile
from typing import Any
import uuid

from sqlalchemy.orm import Session

from app.db.issued_report_models import IssuedPriceReport
from app.services.agy_storage import default_issued_report_storage_dir


class IssuedReportService:
    """Store report metadata in SQL and original PDF bytes in persistent storage."""

    @staticmethod
    def _json(value: dict[str, Any]) -> str:
        return json.dumps(
            value,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            default=str,
        )

    @staticmethod
    def _payload(row: IssuedPriceReport) -> dict[str, Any]:
        created_at = row.created_at
        if created_at is not None and created_at.tzinfo is None:
            created_at = created_at.replace(tzinfo=timezone.utc)
        return {
            "id": row.id,
            "workspace_id": row.workspace_id,
            "created_at": created_at.isoformat() if created_at else None,
            "query": json.loads(row.query_json or "{}"),
            "context": json.loads(row.context_json or "{}"),
            "filename": row.filename,
            "media_type": row.media_type,
            "sha256": row.sha256,
            "size_bytes": row.size_bytes,
        }

    @staticmethod
    def _storage_path(row: IssuedPriceReport) -> Path:
        root = Path(default_issued_report_storage_dir(row.workspace_id)).resolve()
        candidate = (root / row.storage_relpath).resolve()
        try:
            candidate.relative_to(root)
        except ValueError as exc:
            raise RuntimeError("Caminho persistido do PDF emitido é inválido") from exc
        return candidate

    def record_pdf(
        self,
        db: Session,
        workspace_id: str,
        content: bytes,
        *,
        filename: str,
        media_type: str,
        query: dict[str, Any],
        context: dict[str, Any],
    ) -> dict[str, Any]:
        if media_type != "application/pdf":
            raise ValueError("O histórico de emissão aceita somente relatórios PDF")
        if not content:
            raise ValueError("O PDF emitido não pode estar vazio")

        report_id = str(uuid.uuid4())
        row = IssuedPriceReport(
            id=report_id,
            workspace_id=workspace_id,
            query_json=self._json(query),
            context_json=self._json(context),
            filename=filename,
            media_type=media_type,
            storage_relpath=f"{report_id}.pdf",
            sha256=hashlib.sha256(content).hexdigest(),
            size_bytes=len(content),
        )
        db.add(row)

        storage_dir = Path(default_issued_report_storage_dir(workspace_id))
        storage_dir.mkdir(parents=True, exist_ok=True)
        final_path = self._storage_path(row)
        staged_path: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(
                dir=storage_dir,
                prefix=f".{row.id}-",
                suffix=".tmp",
                delete=False,
            ) as staged:
                staged.write(content)
                staged.flush()
                os.fsync(staged.fileno())
                staged_path = Path(staged.name)
            os.replace(staged_path, final_path)
            staged_path = None
            db.flush()
            payload = self._payload(row)
            db.commit()
        except Exception:
            db.rollback()
            if staged_path is not None:
                staged_path.unlink(missing_ok=True)
            final_path.unlink(missing_ok=True)
            raise
        return payload

    def list_reports(
        self,
        db: Session,
        workspace_id: str,
        *,
        limit: int = 100,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        rows = (
            db.query(IssuedPriceReport)
            .filter(IssuedPriceReport.workspace_id == workspace_id)
            .order_by(IssuedPriceReport.created_at.desc(), IssuedPriceReport.id.desc())
            .offset(offset)
            .limit(limit)
            .all()
        )
        return [self._payload(row) for row in rows]

    def get_report(
        self, db: Session, workspace_id: str, report_id: str
    ) -> IssuedPriceReport:
        row = (
            db.query(IssuedPriceReport)
            .filter(
                IssuedPriceReport.workspace_id == workspace_id,
                IssuedPriceReport.id == report_id,
            )
            .first()
        )
        if row is None:
            raise ValueError("PDF emitido não encontrado")
        return row

    def read_original_bytes(
        self, db: Session, workspace_id: str, report_id: str
    ) -> tuple[dict[str, Any], bytes]:
        row = self.get_report(db, workspace_id, report_id)
        path = self._storage_path(row)
        try:
            content = path.read_bytes()
        except FileNotFoundError as exc:
            raise RuntimeError("Bytes originais do PDF emitido não estão disponíveis") from exc
        digest = hashlib.sha256(content).hexdigest()
        if len(content) != row.size_bytes or digest != row.sha256:
            raise RuntimeError("Bytes persistidos do PDF emitido falharam na verificação de integridade")
        return self._payload(row), content
