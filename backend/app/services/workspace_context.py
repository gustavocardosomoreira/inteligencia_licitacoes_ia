"""Turn-context façade combining compact directory and optional focus detail."""

from __future__ import annotations

from dataclasses import dataclass
import json
from typing import Any, Iterable, Mapping, Optional

from app.domain.workspace_directory import (
    WorkspaceDirectory,
    WorkspaceDirectoryBuilder,
)
from app.services.focus_packet import DetailLoader, FocusPacket, FocusPacketService


@dataclass(frozen=True)
class WorkspaceTurnContext:
    """The context boundary passed to one Maestro turn."""

    directory: WorkspaceDirectory
    focus_packet: Optional[FocusPacket] = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "directory": self.directory.to_dict(),
            "focus_packet": self.focus_packet.to_dict() if self.focus_packet else None,
        }

    def to_prompt(self) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False, separators=(",", ":"))

    @property
    def prompt_size_bytes(self) -> int:
        return len(self.to_prompt().encode("utf-8"))

    @property
    def estimated_prompt_tokens(self) -> int:
        # Keep this measurement independent of a provider tokenizer. It is a
        # conservative capacity signal for the context smoke test.
        return (self.prompt_size_bytes + 3) // 4


class WorkspaceContextAssembler:
    """Build directory context for every turn and focus detail on demand."""

    def __init__(
        self,
        directory_builder: Optional[WorkspaceDirectoryBuilder] = None,
        focus_service: Optional[FocusPacketService] = None,
    ) -> None:
        self.directory_builder = directory_builder or WorkspaceDirectoryBuilder()
        self.focus_service = focus_service or FocusPacketService()

    def build_directory(
        self,
        candidates: Iterable[Any],
        statistics: Optional[Mapping[str, Any]] = None,
    ) -> WorkspaceDirectory:
        return self.directory_builder.build(candidates, statistics)

    def build_turn_context(
        self,
        candidates: Iterable[Any],
        statistics: Optional[Mapping[str, Any]] = None,
        *,
        detail_loader: Optional[DetailLoader] = None,
        at_reference: Optional[str] = None,
        selected_candidate_id: Optional[str] = None,
        autonomous_candidate_id: Optional[str] = None,
    ) -> WorkspaceTurnContext:
        directory = self.build_directory(candidates, statistics)
        has_focus_request = any(
            value is not None
            for value in (at_reference, selected_candidate_id, autonomous_candidate_id)
        )
        if not has_focus_request:
            return WorkspaceTurnContext(directory=directory)
        if detail_loader is None:
            raise ValueError("a detail_loader is required when focus is requested")
        focus_packet = self.focus_service.resolve(
            directory,
            detail_loader,
            at_reference=at_reference,
            selected_candidate_id=selected_candidate_id,
            autonomous_candidate_id=autonomous_candidate_id,
        )
        return WorkspaceTurnContext(directory=directory, focus_packet=focus_packet)
