"""Immutable Price Research evaluation packets.

This module intentionally depends only on the Python standard library.  It is
the stable boundary between captured application/external evidence and the
evaluation harness.
"""

from __future__ import annotations

import copy
import json
import os
import re
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping


class PacketValidationError(ValueError):
    """Raised when a packet cannot be evaluated without inventing state."""


_SAFE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
_REQUIRED_TOP_LEVEL = (
    "schema_version",
    "metadata",
    "referential",
    "observations",
    "decisions",
    "sources",
    "evidence",
    "final_answer",
    "deterministic_output",
)


def _require_mapping(value: Any, name: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise PacketValidationError(f"{name} must be an object")
    return value


def _require_list(value: Any, name: str) -> list[Any]:
    if not isinstance(value, list):
        raise PacketValidationError(f"{name} must be a list")
    return value


def _required_text(mapping: Mapping[str, Any], key: str, owner: str) -> str:
    value = mapping.get(key)
    if not isinstance(value, str) or not value.strip():
        raise PacketValidationError(f"{owner}.{key} must be non-empty text")
    return value.strip()


def _safe_id(value: str, owner: str) -> str:
    if not _SAFE_ID.fullmatch(value):
        raise PacketValidationError(f"{owner} contains an unsafe id: {value!r}")
    return value


def _unique_index(rows: list[Any], id_key: str, owner: str) -> dict[str, Mapping[str, Any]]:
    result: dict[str, Mapping[str, Any]] = {}
    for index, raw in enumerate(rows):
        row = _require_mapping(raw, f"{owner}[{index}]")
        row_id = _required_text(row, id_key, f"{owner}[{index}]")
        if row_id in result:
            raise PacketValidationError(f"duplicate {owner}.{id_key}: {row_id}")
        result[row_id] = row
    return result


def _validate_links(payload: Mapping[str, Any]) -> None:
    referential = _require_mapping(payload["referential"], "referential")
    target_rows = _require_list(referential.get("targets"), "referential.targets")
    observations = _require_list(payload["observations"], "observations")
    decisions = _require_list(payload["decisions"], "decisions")
    sources = _require_list(payload["sources"], "sources")
    evidence = _require_list(payload["evidence"], "evidence")

    targets_by_id = _unique_index(target_rows, "target_id", "referential.targets")
    observations_by_id = _unique_index(observations, "observation_id", "observations")
    decisions_by_id = _unique_index(decisions, "decision_id", "decisions")
    sources_by_id = _unique_index(sources, "source_id", "sources")
    evidence_by_id = _unique_index(evidence, "evidence_id", "evidence")

    for observation_id, observation in observations_by_id.items():
        source_id = _required_text(observation, "source_id", f"observation {observation_id}")
        if source_id not in sources_by_id:
            raise PacketValidationError(
                f"observation {observation_id} references missing source {source_id}"
            )
        evidence_ids = observation.get("evidence_ids", [])
        if not isinstance(evidence_ids, list):
            raise PacketValidationError(f"observation {observation_id}.evidence_ids must be a list")
        for evidence_id in evidence_ids:
            if evidence_id not in evidence_by_id:
                raise PacketValidationError(
                    f"observation {observation_id} references missing evidence {evidence_id}"
                )

    for decision_id, decision in decisions_by_id.items():
        observation_id = _required_text(
            decision, "observation_id", f"decision {decision_id}"
        )
        if observation_id not in observations_by_id:
            raise PacketValidationError(
                f"decision {decision_id} references missing observation {observation_id}"
            )
        target_value = decision.get("target_id")
        if target_value is not None:
            target_id = _required_text(decision, "target_id", f"decision {decision_id}")
            if target_id not in targets_by_id:
                raise PacketValidationError(
                    f"decision {decision_id} references missing target {target_id}"
                )
        transformation = decision.get("transformation")
        if transformation is not None:
            transformation = _require_mapping(
                transformation, f"decision {decision_id}.transformation"
            )
            transformation_evidence = transformation.get("evidence_ids", [])
            if not isinstance(transformation_evidence, list):
                raise PacketValidationError(
                    f"decision {decision_id}.transformation.evidence_ids must be a list"
                )
            for evidence_id in transformation_evidence:
                if evidence_id not in evidence_by_id:
                    raise PacketValidationError(
                        f"decision {decision_id} transformation references missing evidence "
                        f"{evidence_id}"
                    )

    for evidence_id, evidence_row in evidence_by_id.items():
        source_id = _required_text(evidence_row, "source_id", f"evidence {evidence_id}")
        if source_id not in sources_by_id:
            raise PacketValidationError(
                f"evidence {evidence_id} references missing source {source_id}"
            )
        observation_id = evidence_row.get("observation_id")
        if observation_id is not None and observation_id not in observations_by_id:
            raise PacketValidationError(
                f"evidence {evidence_id} references missing observation {observation_id}"
            )


def _validate_payload(payload: Mapping[str, Any]) -> None:
    missing = [key for key in _REQUIRED_TOP_LEVEL if key not in payload]
    if missing:
        raise PacketValidationError(f"packet missing fields: {', '.join(missing)}")
    if payload["schema_version"] != 1:
        raise PacketValidationError(
            f"unsupported schema_version: {payload['schema_version']!r}"
        )

    metadata = _require_mapping(payload["metadata"], "metadata")
    case_id = _safe_id(_required_text(metadata, "case_id", "metadata"), "metadata.case_id")
    run_id = _safe_id(_required_text(metadata, "run_id", "metadata"), "metadata.run_id")
    del case_id, run_id
    _required_text(metadata, "captured_at", "metadata")
    _required_text(metadata, "source_type", "metadata")

    referential = _require_mapping(payload["referential"], "referential")
    _required_text(referential, "revision_id", "referential")
    _require_list(referential.get("targets"), "referential.targets")

    _validate_links(payload)


@dataclass(frozen=True)
class EvaluationPacket:
    """Validated immutable snapshot used by deterministic and semantic evals."""

    _payload: dict[str, Any]

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> "EvaluationPacket":
        copied = copy.deepcopy(dict(payload))
        _validate_payload(copied)
        return cls(copied)

    @property
    def case_id(self) -> str:
        return str(self._payload["metadata"]["case_id"])

    @property
    def run_id(self) -> str:
        return str(self._payload["metadata"]["run_id"])

    def to_dict(self) -> dict[str, Any]:
        return copy.deepcopy(self._payload)

    def canonical_bytes(self) -> bytes:
        return (
            json.dumps(
                self._payload,
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
            )
            + "\n"
        ).encode("utf-8")


class PacketStore:
    """File-backed append-only store for immutable evaluation packets."""

    def __init__(self, root: str | Path) -> None:
        self.root = Path(root)

    def path_for(self, case_id: str, run_id: str) -> Path:
        return self.root / "cases" / _safe_id(case_id, "case_id") / "runs" / f"{_safe_id(run_id, 'run_id')}.json"

    def save(self, packet: EvaluationPacket) -> Path:
        path = self.path_for(packet.case_id, packet.run_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists():
            raise FileExistsError(f"evaluation packet already exists: {path}")

        # Write atomically and refuse replacement at the final boundary.
        fd, temporary_name = tempfile.mkstemp(
            prefix=f".{packet.run_id}.", suffix=".tmp", dir=path.parent
        )
        temporary = Path(temporary_name)
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(packet.canonical_bytes())
                handle.flush()
                os.fsync(handle.fileno())
            try:
                os.link(temporary, path)
            except FileExistsError:
                raise FileExistsError(f"evaluation packet already exists: {path}") from None
        finally:
            temporary.unlink(missing_ok=True)
        return path

    def load(self, case_id: str, run_id: str) -> EvaluationPacket:
        path = self.path_for(case_id, run_id)
        raw = json.loads(path.read_text(encoding="utf-8"))
        return EvaluationPacket.from_dict(raw)
