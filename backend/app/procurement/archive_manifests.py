"""Procurement-owned metadata-only archive manifest indexing.

The manifest is derived source metadata. It reuses the versioned Procurement
cache table and never creates a Candidate Dossier store or a second PNCP path.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
import re
import stat
from typing import Any, Mapping, Optional
import zipfile

from sqlalchemy.orm import Session

from app.procurement.acquisition import ResourceKind, ResourceRef
from app.procurement.cache_store import SQLAlchemyProcurementCacheStore
from app.services.archive_manifest import ArchiveInspectionPolicy, ArchiveManifestInspector


_DRIVE_PATH = re.compile(r"^[a-zA-Z]:($|/)")


@dataclass(frozen=True)
class ArchiveIndexPolicy:
    max_members: int = 10_000
    max_metadata_bytes: int = 5 * 1024 * 1024
    max_archive_bytes: int = 200 * 1024 * 1024

    def __post_init__(self) -> None:
        if min(self.max_members, self.max_metadata_bytes, self.max_archive_bytes) < 1:
            raise ValueError("archive index limits must be positive")


def _safe_path(raw: str) -> tuple[str, Optional[str]]:
    value = str(raw or "").replace("\\", "/")
    if not value or "\x00" in value:
        return value, "rejected_traversal"
    if value.startswith(("/", "//")) or _DRIVE_PATH.match(value):
        return value, "rejected_traversal"
    parts = PurePosixPath(value).parts
    if not parts or any(part in {"", ".", ".."} for part in parts):
        return value, "rejected_traversal"
    return "/".join(parts), None


def _detected_type(path: str, *, directory: bool = False) -> str:
    if directory:
        return "directory"
    suffix = Path(path).suffix.lower().lstrip(".")
    return suffix or "unknown"


class ProcurementArchiveManifestService:
    """Index and retrieve bounded archive structure through Procurement cache."""

    def __init__(self, policy: ArchiveIndexPolicy | None = None) -> None:
        self.policy = policy or ArchiveIndexPolicy()

    @staticmethod
    def _ref(file_id: str) -> ResourceRef:
        return ResourceRef(ResourceKind.ARCHIVE_MANIFEST, entity_id=str(file_id))

    def load(self, db: Session, numero_controle_pncp: str, file_id: str) -> Optional[dict[str, Any]]:
        store = SQLAlchemyProcurementCacheStore.from_session(db)
        record = store.read(numero_controle_pncp, self._ref(file_id))
        return dict(record.data) if record and isinstance(record.data, Mapping) else None

    def index(
        self,
        db: Session,
        numero_controle_pncp: str,
        file_id: str,
        source: str | Path,
        *,
        source_name: Optional[str] = None,
        source_type: Optional[str] = None,
    ) -> dict[str, Any]:
        path = Path(source)
        size = path.stat().st_size
        if size > self.policy.max_archive_bytes:
            raise ValueError("archive source exceeds byte limit")
        suffix = path.suffix.lower()
        if suffix == ".zip":
            manifest = self._index_zip(path, source_name=source_name or path.name)
        else:
            manifest = self._index_non_zip(path, source_name=source_name or path.name)
        manifest["file_id"] = str(file_id)
        if source_type:
            manifest["source_type"] = str(source_type)
        now = datetime.now(timezone.utc)
        store = SQLAlchemyProcurementCacheStore.from_session(db)
        store.write_success(
            numero_controle_pncp,
            self._ref(file_id),
            manifest,
            attempted_at=now,
            fetched_at=now,
        )
        return manifest

    def _append_bounded(
        self,
        members: list[dict[str, Any]],
        item: dict[str, Any],
        metadata_bytes: int,
    ) -> tuple[int, bool]:
        encoded = json.dumps(item, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        if len(members) >= self.policy.max_members:
            return metadata_bytes, False
        if metadata_bytes + len(encoded) > self.policy.max_metadata_bytes:
            return metadata_bytes, False
        members.append(item)
        return metadata_bytes + len(encoded), True

    def _index_zip(self, path: Path, *, source_name: str) -> dict[str, Any]:
        members: list[dict[str, Any]] = []
        warnings: list[str] = []
        metadata_bytes = 0
        total_count = 0
        truncated = False
        declared_expanded_bytes = 0
        with zipfile.ZipFile(path, "r") as archive:
            infos = sorted(archive.infolist(), key=lambda info: str(info.filename).replace("\\", "/"))
            total_count = len(infos)
            for info in infos:
                raw_name = str(info.filename)
                safe_name, rejection = _safe_path(raw_name.rstrip("/") if info.is_dir() else raw_name)
                if info.is_dir():
                    safe_name = safe_name.rstrip("/") + "/"
                mode = (int(info.external_attr) >> 16) & 0xFFFF
                status = rejection or "directory" if info.is_dir() else rejection or "ok"
                if stat.S_ISLNK(mode):
                    status = "rejected_symlink"
                elif any(check(mode) for check in (stat.S_ISCHR, stat.S_ISBLK, stat.S_ISFIFO, stat.S_ISSOCK)):
                    status = "rejected_device"
                elif info.flag_bits & 0x1:
                    status = "rejected_encrypted"
                detected = _detected_type(safe_name, directory=info.is_dir())
                if detected in {"zip", "rar", "7z"} and status == "ok":
                    status = "nested_archive_deferred"
                size = max(0, int(getattr(info, "file_size", 0)))
                declared_expanded_bytes += size
                item = {
                    "path": safe_name,
                    "size": size,
                    "compressed_size": max(0, int(getattr(info, "compress_size", 0))),
                    "detected_type": detected,
                    "depth": 0,
                    "status": status,
                }
                metadata_bytes, included = self._append_bounded(members, item, metadata_bytes)
                if not included:
                    truncated = True
                    break
                if status.startswith("rejected_"):
                    warnings.append(f"{safe_name}: {status}")
        if len(members) < total_count:
            truncated = True
        return {
            "source_name": source_name,
            "archive_type": "zip",
            "status": "ok",
            "members": members,
            "member_count": total_count,
            "indexed_member_count": len(members),
            "declared_expanded_bytes": declared_expanded_bytes,
            "metadata_bytes": metadata_bytes,
            "warnings": warnings,
            "truncated": truncated,
        }

    def _index_non_zip(self, path: Path, *, source_name: str) -> dict[str, Any]:
        inspector = ArchiveManifestInspector(
            ArchiveInspectionPolicy(
                max_members=self.policy.max_members,
                max_archive_bytes=self.policy.max_archive_bytes,
                max_expanded_bytes=2**63 - 1,
                max_member_bytes=2**63 - 1,
            )
        )
        inspected = inspector.inspect(path, name=source_name).to_dict()
        members: list[dict[str, Any]] = []
        metadata_bytes = 0
        truncated = bool(inspected.get("truncated"))
        raw_members = inspected.get("members") if isinstance(inspected.get("members"), list) else []
        for raw in raw_members:
            item = {
                key: value
                for key, value in dict(raw).items()
                if key not in {"sha256", "page_count"}
            }
            metadata_bytes, included = self._append_bounded(members, item, metadata_bytes)
            if not included:
                truncated = True
                break
        inspected["members"] = members
        inspected["member_count"] = len(raw_members)
        inspected["indexed_member_count"] = len(members)
        inspected["metadata_bytes"] = metadata_bytes
        inspected["truncated"] = truncated
        return inspected
