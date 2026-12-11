"""Bounded archive manifests and containment-safe member extraction.

Archive inspection is intentionally separate from the existing document
extractors. It records what is present without eagerly extracting or reading
documents, and uses quotas before allocating member bytes.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import io
import os
from pathlib import Path, PurePosixPath
import re
import stat
import tempfile
from typing import Any, Optional, Union
import zipfile


_DRIVE_PATH = re.compile(r"^[a-zA-Z]:($|/)")
_ZIP_MAGIC = (b"PK\x03\x04", b"PK\x05\x06", b"PK\x07\x08")
_RAR_MAGIC = (b"Rar!\x1a\x07\x00", b"Rar!\x1a\x07\x01\x00")
_SEVEN_ZIP_MAGIC = b"7z\xbc\xaf\x27\x1c"
_PDF_PAGE_MARKER = re.compile(rb"/Type\s*/Page(?=[\s/>])")


class ArchiveMemberRejected(ValueError):
    """Raised when a source or extraction target cannot be trusted."""


@dataclass(frozen=True)
class ArchiveInspectionPolicy:
    """Hard limits applied to each archive inspection operation."""

    max_depth: int = 2
    max_members: int = 1_000
    max_expanded_bytes: int = 100 * 1024 * 1024
    max_member_bytes: int = 25 * 1024 * 1024
    max_archive_bytes: int = 200 * 1024 * 1024
    read_chunk_bytes: int = 64 * 1024

    def __post_init__(self) -> None:
        if self.max_depth < 0:
            raise ValueError("max_depth must be non-negative")
        if self.max_members < 1:
            raise ValueError("max_members must be positive")
        if (
            self.max_expanded_bytes < 1
            or self.max_member_bytes < 1
            or self.max_archive_bytes < 1
        ):
            raise ValueError("archive byte limits must be positive")
        if self.read_chunk_bytes < 1:
            raise ValueError("read_chunk_bytes must be positive")


@dataclass(frozen=True)
class ArchiveMember:
    path: str
    size: Optional[int]
    compressed_size: Optional[int]
    detected_type: str
    depth: int
    status: str
    sha256: Optional[str] = None
    page_count: Optional[int] = None

    def to_dict(self) -> dict[str, Any]:
        return {
            key: value
            for key, value in {
                "path": self.path,
                "size": self.size,
                "compressed_size": self.compressed_size,
                "detected_type": self.detected_type,
                "depth": self.depth,
                "status": self.status,
                "sha256": self.sha256,
                "page_count": self.page_count,
            }.items()
            if value is not None
        }


@dataclass(frozen=True)
class ArchiveManifest:
    source_name: str
    archive_type: str
    status: str
    members: tuple[ArchiveMember, ...] = ()
    expanded_bytes: int = 0
    warnings: tuple[str, ...] = ()
    truncated: bool = False

    def member(self, path: str) -> ArchiveMember:
        for item in self.members:
            if item.path == path:
                return item
        raise KeyError(path)

    def to_dict(self) -> dict[str, Any]:
        return {
            "source_name": self.source_name,
            "archive_type": self.archive_type,
            "status": self.status,
            "members": [member.to_dict() for member in self.members],
            "expanded_bytes": self.expanded_bytes,
            "warnings": list(self.warnings),
            "truncated": self.truncated,
        }


@dataclass
class _InspectionState:
    members: list[ArchiveMember] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    expanded_bytes: int = 0
    truncated: bool = False
    deepest_depth: int = 0


def _archive_type(data: bytes) -> str:
    if data.startswith(_ZIP_MAGIC):
        return "zip"
    if data.startswith(_RAR_MAGIC):
        return "rar"
    if data.startswith(_SEVEN_ZIP_MAGIC):
        return "7z"
    return "unknown"


def _looks_archive(path: str, data: bytes = b"") -> str:
    detected = _archive_type(data[:8]) if data else "unknown"
    if detected != "unknown":
        return detected
    suffix = Path(path.replace("\\", "/")).suffix.lower()
    return {".zip": "zip", ".rar": "rar", ".7z": "7z"}.get(suffix, "unknown")


def _pdf_page_count(path: str, data: bytes) -> Optional[int]:
    """Count bounded PDF page objects when an archive member is a PDF."""
    if not (data.startswith(b"%PDF-") or Path(path).suffix.lower() == ".pdf"):
        return None
    count = len(_PDF_PAGE_MARKER.findall(data))
    return count or None


def _safe_member_parts(raw_path: str) -> tuple[str, ...]:
    """Validate an archive name against traversal and absolute-path attacks."""

    if not isinstance(raw_path, str) or not raw_path or "\x00" in raw_path:
        raise ArchiveMemberRejected("archive member has an invalid name")
    normalized = raw_path.replace("\\", "/")
    if normalized.startswith("/") or normalized.startswith("//") or _DRIVE_PATH.match(normalized):
        raise ArchiveMemberRejected(f"absolute archive member path rejected: {raw_path}")
    parts = PurePosixPath(normalized).parts
    if not parts or any(part in {"", ".", ".."} for part in parts):
        raise ArchiveMemberRejected(f"unsafe archive member path rejected: {raw_path}")
    return tuple(parts)


def _safe_member_name(raw_path: str) -> str:
    return "/".join(_safe_member_parts(raw_path))


def _zip_mode(info: zipfile.ZipInfo) -> int:
    return (int(info.external_attr) >> 16) & 0xFFFF


def _zip_rejection(info: zipfile.ZipInfo) -> Optional[str]:
    mode = _zip_mode(info)
    if stat.S_ISLNK(mode):
        return "rejected_symlink"
    if any(
        check(mode)
        for check in (stat.S_ISCHR, stat.S_ISBLK, stat.S_ISFIFO, stat.S_ISSOCK)
    ):
        return "rejected_device"
    if info.flag_bits & 0x1:
        return "rejected_encrypted"
    return None


def _regular_source(path: Union[str, os.PathLike[str]]) -> Path:
    candidate = Path(path)
    try:
        source_stat = candidate.lstat()
    except OSError as error:
        raise ArchiveMemberRejected(f"archive source cannot be read: {candidate}") from error
    if stat.S_ISLNK(source_stat.st_mode):
        raise ArchiveMemberRejected("symlinked archive source rejected")
    if not stat.S_ISREG(source_stat.st_mode):
        raise ArchiveMemberRejected("archive source must be a regular file")
    try:
        return candidate.resolve(strict=True)
    except OSError as error:
        raise ArchiveMemberRejected("archive source cannot be resolved") from error


class ArchiveManifestInspector:
    """Inspect archive structure under strict depth, member and byte quotas."""

    def __init__(self, policy: Optional[ArchiveInspectionPolicy] = None) -> None:
        self.policy = policy or ArchiveInspectionPolicy()

    def inspect(
        self,
        source: Union[str, os.PathLike[str], bytes, bytearray],
        name: Optional[str] = None,
    ) -> ArchiveManifest:
        if isinstance(source, (bytes, bytearray)):
            source_name = name or "archive"
            data = bytes(source)
        else:
            path = _regular_source(source)
            source_name = name or path.name
            try:
                source_size = path.stat().st_size
            except OSError as error:
                raise ArchiveMemberRejected("archive source cannot be stat'ed") from error
            if source_size > self.policy.max_archive_bytes:
                raise ArchiveMemberRejected("archive source exceeds byte limit")
            try:
                data = path.read_bytes()
            except OSError as error:
                raise ArchiveMemberRejected("archive source cannot be read") from error
        if len(data) > self.policy.max_archive_bytes:
            raise ArchiveMemberRejected("archive source exceeds byte limit")

        archive_type = _archive_type(data[:8])
        if archive_type == "unknown":
            archive_type = _looks_archive(source_name, data[:8])
        state = _InspectionState()
        if archive_type == "zip":
            status = self._inspect_zip_bytes(
                data, source_name, depth=0, prefix="", state=state
            )
        elif archive_type in {"7z", "rar"}:
            status = self._inspect_non_zip(source_name, data, archive_type, state)
        else:
            status = "unsupported_archive"
            state.warnings.append("archive type could not be identified from magic bytes")
        return ArchiveManifest(
            source_name=source_name,
            archive_type=archive_type,
            status=status,
            members=tuple(state.members),
            expanded_bytes=state.expanded_bytes,
            warnings=tuple(state.warnings),
            truncated=state.truncated,
        )

    def _inspect_zip_bytes(
        self,
        data: bytes,
        source_name: str,
        *,
        depth: int,
        prefix: str,
        state: _InspectionState,
    ) -> str:
        state.deepest_depth = max(state.deepest_depth, depth)
        try:
            archive = zipfile.ZipFile(io.BytesIO(data), "r")
        except (OSError, zipfile.BadZipFile) as error:
            state.warnings.append(f"{source_name}: invalid ZIP ({error})")
            return "invalid_archive"

        with archive:
            infos = sorted(
                archive.infolist(),
                key=lambda info: str(info.filename).replace("\\", "/"),
            )
            for info in infos:
                if len(state.members) >= self.policy.max_members:
                    state.truncated = True
                    state.warnings.append(
                        f"{source_name}: member limit {self.policy.max_members} reached"
                    )
                    break
                raw_name = str(info.filename)
                display_name = f"{prefix}{raw_name}"
                size = max(0, int(getattr(info, "file_size", 0)))
                compressed = max(0, int(getattr(info, "compress_size", 0)))
                detected = _looks_archive(raw_name)
                rejection = None
                try:
                    safe_name = _safe_member_name(raw_name)
                except ArchiveMemberRejected:
                    rejection = "rejected_traversal"
                    safe_name = raw_name.replace("\\", "/")
                display_name = f"{prefix}{safe_name}"

                if info.is_dir():
                    if rejection is not None:
                        state.members.append(
                            ArchiveMember(
                                display_name,
                                size,
                                compressed,
                                "directory",
                                depth,
                                rejection,
                            )
                        )
                        state.warnings.append(f"{display_name}: {rejection}")
                        continue
                    directory_name = safe_name.rstrip("/") + "/"
                    state.members.append(
                        ArchiveMember(
                            f"{prefix}{directory_name}",
                            size,
                            compressed,
                            "directory",
                            depth,
                            "directory",
                        )
                    )
                    continue
                rejection = rejection or _zip_rejection(info)
                if rejection:
                    state.members.append(
                        ArchiveMember(display_name, size, compressed, detected, depth, rejection)
                    )
                    state.warnings.append(f"{display_name}: {rejection}")
                    continue
                if detected in {"zip", "rar", "7z"} and depth >= self.policy.max_depth:
                    state.members.append(
                        ArchiveMember(
                            display_name,
                            size,
                            compressed,
                            detected,
                            depth,
                            "nested_archive_limit",
                        )
                    )
                    state.warnings.append(f"{display_name}: nested archive depth limit reached")
                    continue
                if size > self.policy.max_member_bytes:
                    state.members.append(
                        ArchiveMember(
                            display_name, size, compressed, detected, depth, "rejected_member_bytes"
                        )
                    )
                    state.warnings.append(
                        f"{display_name}: member size {size} exceeds {self.policy.max_member_bytes}"
                    )
                    continue
                if state.expanded_bytes + size > self.policy.max_expanded_bytes:
                    state.members.append(
                        ArchiveMember(
                            display_name, size, compressed, detected, depth, "rejected_archive_bytes"
                        )
                    )
                    state.truncated = True
                    state.warnings.append(
                        f"{display_name}: expanded byte limit {self.policy.max_expanded_bytes} reached"
                    )
                    continue
                content, read_status = self._read_zip_member(archive, info)
                if read_status is not None:
                    state.members.append(
                        ArchiveMember(display_name, size, compressed, detected, depth, read_status)
                    )
                    state.warnings.append(f"{display_name}: {read_status}")
                    continue
                state.expanded_bytes += len(content)
                digest = hashlib.sha256(content).hexdigest()
                page_count = _pdf_page_count(raw_name, content)
                state.members.append(
                    ArchiveMember(
                        display_name,
                        size,
                        compressed,
                        detected,
                        depth,
                        "ok",
                        digest,
                        page_count,
                    )
                )
                if detected == "zip":
                    nested_status = self._inspect_zip_bytes(
                        content,
                        f"{source_name}!/{safe_name}",
                        depth=depth + 1,
                        prefix=f"{display_name}!/",
                        state=state,
                    )
                    if nested_status == "invalid_archive":
                        state.members[-1] = ArchiveMember(
                            display_name,
                            size,
                            compressed,
                            detected,
                            depth,
                            "nested_archive_invalid",
                            digest,
                        )
                elif detected in {"rar", "7z"}:
                    # Metadata for these formats is still useful even when a
                    # native parser cannot safely expose bounded member bytes.
                    state.warnings.append(f"{display_name}: nested {detected} manifest deferred")
        return "ok"

    def _read_zip_member(
        self, archive: zipfile.ZipFile, info: zipfile.ZipInfo
    ) -> tuple[bytes, Optional[str]]:
        chunks: list[bytes] = []
        total = 0
        try:
            with archive.open(info, "r") as stream:
                while True:
                    chunk = stream.read(self.policy.read_chunk_bytes)
                    if not chunk:
                        break
                    total += len(chunk)
                    if total > self.policy.max_member_bytes:
                        return b"", "rejected_member_bytes"
                    chunks.append(chunk)
        except (OSError, RuntimeError, ValueError, zipfile.BadZipFile):
            return b"", "read_error"
        # A corrupt header must not be allowed to hide extra expanded bytes.
        if total > self.policy.max_member_bytes:
            return b"", "rejected_member_bytes"
        return b"".join(chunks), None

    def _inspect_non_zip(
        self, source_name: str, data: bytes, archive_type: str, state: _InspectionState
    ) -> str:
        """List RAR/7z metadata without unbounded extraction."""

        # Keep parser imports local: archive inspection remains usable when an
        # optional native parser is absent. A parser is never given a password.
        with tempfile.TemporaryDirectory(prefix="archive-manifest-") as tmpdir:
            path = Path(tmpdir) / Path(source_name).name
            path.write_bytes(data)
            try:
                if archive_type == "7z":
                    return self._inspect_7z(path, source_name, state)
                return self._inspect_rar(path, source_name, state)
            except Exception as error:
                state.warnings.append(f"{source_name}: metadata inspection failed ({error})")
                return "inspection_error"

    def _inspect_7z(self, path: Path, source_name: str, state: _InspectionState) -> str:
        try:
            import py7zr
        except ImportError:
            state.warnings.append(f"{source_name}: 7z parser unavailable")
            return "unsupported_archive"
        try:
            with py7zr.SevenZipFile(path, "r") as archive:
                info = archive.archiveinfo()
                methods = {str(method).upper() for method in (info.method_names or [])}
                encrypted = any("AES" in method or "CRYPT" in method for method in methods)
                for item in sorted(archive.list(), key=lambda value: str(value.filename)):
                    self._append_external_member(
                        str(item.filename),
                        int(item.uncompressed),
                        item.compressed,
                        depth=0,
                        state=state,
                        encrypted=encrypted,
                        symlink=bool(item.is_symlink),
                        directory=bool(item.is_directory),
                        regular=bool(item.is_file),
                        detected_type=_looks_archive(str(item.filename)),
                        policy=self.policy,
                    )
                if encrypted:
                    return "encrypted_archive"
                return "ok"
        except Exception as error:
            message = str(error).lower()
            if "password" in message or "encrypt" in message:
                state.warnings.append(f"{source_name}: encrypted archive rejected")
                return "encrypted_archive"
            raise

    def _inspect_rar(self, path: Path, source_name: str, state: _InspectionState) -> str:
        try:
            import rarfile
        except ImportError:
            state.warnings.append(f"{source_name}: RAR parser unavailable")
            return "unsupported_archive"
        with rarfile.RarFile(path, "r") as archive:
            encrypted_archive = False
            for item in sorted(archive.infolist(), key=lambda value: str(value.filename)):
                encrypted = bool(getattr(item, "needs_password", lambda: False)())
                encrypted_archive = encrypted_archive or encrypted
                self._append_external_member(
                    str(item.filename),
                    int(getattr(item, "file_size", 0)),
                    getattr(item, "compress_size", None),
                    depth=0,
                    state=state,
                    encrypted=encrypted,
                    symlink=bool(getattr(item, "is_symlink", lambda: False)()),
                    directory=bool(item.isdir()),
                    regular=bool(getattr(item, "is_file", lambda: True)()),
                    detected_type=_looks_archive(str(item.filename)),
                    policy=self.policy,
                )
            return "encrypted_archive" if encrypted_archive else "ok"

    @staticmethod
    def _append_external_member(
        path: str,
        size: int,
        compressed_size: Optional[int],
        *,
        depth: int,
        state: _InspectionState,
        encrypted: bool,
        symlink: bool,
        directory: bool,
        regular: bool,
        detected_type: str,
        policy: ArchiveInspectionPolicy,
    ) -> None:
        if len(state.members) >= policy.max_members:
            state.truncated = True
            state.warnings.append(f"archive member limit {policy.max_members} reached")
            return
        try:
            safe_name = _safe_member_name(path)
            status = "directory" if directory else "ok"
        except ArchiveMemberRejected:
            safe_name = path.replace("\\", "/")
            status = "rejected_traversal"
        if encrypted:
            status = "rejected_encrypted"
        elif symlink:
            status = "rejected_symlink"
        elif not directory and not regular:
            status = "rejected_device"
        elif size > policy.max_member_bytes:
            status = "rejected_member_bytes"
        elif state.expanded_bytes + size > policy.max_expanded_bytes:
            status = "rejected_archive_bytes"
            state.truncated = True
        elif status == "ok":
            # 7z/RAR metadata gives us a declared expanded size without
            # requiring unbounded extraction. Count it for quota reporting.
            state.expanded_bytes += max(0, size)
        state.members.append(
            ArchiveMember(safe_name, size, compressed_size, detected_type, depth, status)
        )

    def extract_member(
        self,
        archive_path: Union[str, os.PathLike[str]],
        member_name: str,
        destination: Union[str, os.PathLike[str]],
    ) -> Path:
        """Extract one safe ZIP member beneath *destination* only."""

        source = _regular_source(archive_path)
        destination_path = Path(destination)
        if destination_path.is_symlink():
            raise ArchiveMemberRejected("symlink extraction root rejected")
        root = destination_path.resolve()
        root.mkdir(parents=True, exist_ok=True)
        try:
            safe_name = _safe_member_name(member_name)
        except ArchiveMemberRejected:
            raise
        target = root.joinpath(*PurePosixPath(safe_name).parts)
        resolved_target = target.resolve(strict=False)
        try:
            resolved_target.relative_to(root)
        except ValueError as error:
            raise ArchiveMemberRejected("extraction target escapes containment root") from error
        if target.is_symlink():
            raise ArchiveMemberRejected("symlink extraction target rejected")

        with zipfile.ZipFile(source, "r") as archive:
            matches = [item for item in archive.infolist() if item.filename == member_name]
            if not matches:
                raise KeyError(member_name)
            if len(matches) != 1:
                raise ArchiveMemberRejected("ambiguous duplicate archive member")
            info = matches[0]
            if info.is_dir():
                raise ArchiveMemberRejected("directories cannot be extracted as files")
            rejection = _zip_rejection(info)
            if rejection:
                raise ArchiveMemberRejected(f"{member_name}: {rejection}")
            if max(0, int(info.file_size)) > self.policy.max_member_bytes:
                raise ArchiveMemberRejected("archive member exceeds byte limit")
            target.parent.mkdir(parents=True, exist_ok=True)
            # Re-check after creating parent directories: an existing symlink
            # in the destination tree must not redirect writes outside root.
            try:
                target.resolve(strict=False).relative_to(root)
            except ValueError as error:
                raise ArchiveMemberRejected("extraction target escapes containment root") from error
            fd, temp_name = tempfile.mkstemp(prefix=".archive-member-", dir=str(target.parent))
            os.close(fd)
            temp_path = Path(temp_name)
            total = 0
            try:
                with archive.open(info, "r") as source_stream, temp_path.open("wb") as output:
                    while True:
                        chunk = source_stream.read(self.policy.read_chunk_bytes)
                        if not chunk:
                            break
                        total += len(chunk)
                        if total > self.policy.max_member_bytes:
                            raise ArchiveMemberRejected("archive member exceeds byte limit")
                        output.write(chunk)
                os.replace(temp_path, target)
            finally:
                try:
                    temp_path.unlink(missing_ok=True)
                except OSError:
                    pass
        return target
