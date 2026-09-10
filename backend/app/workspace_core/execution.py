"""Server-created execution scope and authorization seam for application cases."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Optional, Protocol


class ExecutionOrigin(str, Enum):
    HTTP = "http"
    AGENT_TOOL = "agent_tool"
    SCHEDULER = "scheduler"
    SYSTEM = "system"


@dataclass(frozen=True)
class Principal:
    kind: str
    subject: str
    authenticated: bool

    @classmethod
    def unauthenticated(cls) -> "Principal":
        return cls(kind="unauthenticated", subject="anonymous", authenticated=False)

    @classmethod
    def system(cls, subject: str = "application") -> "Principal":
        return cls(kind="system", subject=subject, authenticated=True)


@dataclass(frozen=True)
class ExecutionContext:
    origin: ExecutionOrigin
    principal: Principal
    workspace_id: Optional[str] = None

    @classmethod
    def http(cls, workspace_id: Optional[str] = None) -> "ExecutionContext":
        return cls(
            origin=ExecutionOrigin.HTTP,
            principal=Principal.unauthenticated(),
            workspace_id=workspace_id,
        )

    @classmethod
    def system(
        cls,
        workspace_id: Optional[str] = None,
        *,
        subject: str = "application",
        origin: ExecutionOrigin = ExecutionOrigin.SYSTEM,
    ) -> "ExecutionContext":
        return cls(
            origin=origin,
            principal=Principal.system(subject),
            workspace_id=workspace_id,
        )

    def audit_actor(self, client_label: Optional[str] = None) -> str:
        """Return trusted attribution while retaining client labels as untrusted provenance."""
        base = f"{self.principal.kind}:{self.principal.subject}@{self.origin.value}"
        clean_label = " ".join(str(client_label or "").split())
        if not clean_label:
            return base
        if len(clean_label) > 120:
            clean_label = clean_label[:120]
        return f"{base}; untrusted_client_label={clean_label}"


class AuthorizationDenied(PermissionError):
    pass


class AuthorizationPolicy(Protocol):
    def authorize(
        self,
        context: ExecutionContext,
        *,
        action: str,
        workspace_id: Optional[str] = None,
        resource_kind: Optional[str] = None,
        resource_id: Optional[str] = None,
    ) -> None: ...


class PermitAllAuthorizationPolicy:
    """Compatibility policy: preserves current availability without claiming auth."""

    def authorize(
        self,
        context: ExecutionContext,
        *,
        action: str,
        workspace_id: Optional[str] = None,
        resource_kind: Optional[str] = None,
        resource_id: Optional[str] = None,
    ) -> None:
        return None
