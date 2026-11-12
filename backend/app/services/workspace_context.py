"""Turn-context façade combining compact directory and optional focus detail."""

from __future__ import annotations

from dataclasses import dataclass
import json
from typing import Any, Iterable, Mapping, Optional

from app.candidate_dossier import FocusPacket
from app.domain.workspace_directory import (
    WorkspaceDirectory,
    WorkspaceDirectoryBuilder,
)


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
        return json.dumps(
            {
                "directory": self.directory.to_prompt_dict(),
                "focus_packet": self.focus_packet.to_dict() if self.focus_packet else None,
            },
            ensure_ascii=False,
            separators=(",", ":"),
        )

    @property
    def prompt_size_bytes(self) -> int:
        return len(self.to_prompt().encode("utf-8"))

    @property
    def estimated_prompt_tokens(self) -> int:
        # Keep this rough smoke-test signal independent of a provider tokenizer.
        # Unicode/JSON and SDK overhead can exceed it; it is not a hard budget.
        return (self.prompt_size_bytes + 3) // 4


class WorkspaceContextAssembler:
    """Build directory context for every turn and focus detail on demand."""

    def __init__(
        self,
        directory_builder: Optional[WorkspaceDirectoryBuilder] = None,
    ) -> None:
        self.directory_builder = directory_builder or WorkspaceDirectoryBuilder()

    def build_directory(
        self,
        candidates: Iterable[Any],
        statistics: Optional[Mapping[str, Any]] = None,
    ) -> WorkspaceDirectory:
        return self.directory_builder.build(candidates, statistics)
