"""Application cases for emitted PDF report history."""

from typing import Any

from sqlalchemy.orm import Session

from app.services.issued_report_service import IssuedReportService
from app.workspace_core.execution import AuthorizationPolicy, ExecutionContext


class IssuedReportCases:
    def __init__(
        self,
        policy: AuthorizationPolicy,
        service: IssuedReportService | None = None,
    ) -> None:
        self._policy = policy
        self._service = service or IssuedReportService()

    def _authorize(
        self,
        context: ExecutionContext,
        *,
        action: str,
        workspace_id: str,
        report_id: str | None = None,
    ) -> None:
        if context.workspace_id is not None and context.workspace_id != workspace_id:
            raise ValueError("ExecutionContext não corresponde ao workspace solicitado")
        self._policy.authorize(
            context,
            action=action,
            workspace_id=workspace_id,
            resource_kind="issued_price_report" if report_id else None,
            resource_id=report_id,
        )

    def record_pdf(
        self,
        db: Session,
        context: ExecutionContext,
        workspace_id: str,
        content: bytes,
        *,
        filename: str,
        media_type: str,
        query: dict[str, Any],
        report_context: dict[str, Any],
    ) -> dict[str, Any]:
        self._authorize(
            context,
            action="price_research.report.emit",
            workspace_id=workspace_id,
        )
        return self._service.record_pdf(
            db,
            workspace_id,
            content,
            filename=filename,
            media_type=media_type,
            query=query,
            context=report_context,
        )

    def list_history(
        self,
        db: Session,
        context: ExecutionContext,
        workspace_id: str,
        *,
        limit: int = 100,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        self._authorize(
            context,
            action="price_research.report.history.read",
            workspace_id=workspace_id,
        )
        return self._service.list_reports(
            db, workspace_id, limit=limit, offset=offset
        )

    def download(
        self,
        db: Session,
        context: ExecutionContext,
        workspace_id: str,
        report_id: str,
    ) -> tuple[dict[str, Any], bytes]:
        self._authorize(
            context,
            action="price_research.report.history.download",
            workspace_id=workspace_id,
            report_id=report_id,
        )
        return self._service.read_original_bytes(db, workspace_id, report_id)
