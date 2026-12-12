from __future__ import annotations

import json
import logging
import os
from dataclasses import dataclass
from pathlib import Path
import re
import shutil
import tempfile
import threading
import time
from typing import Any, Mapping

import zipstream


logger = logging.getLogger(__name__)


class ExportAttemptLost(RuntimeError):
    pass


class ExportPackageLimitExceeded(RuntimeError):
    pass


class ExportRemoteUnavailable(RuntimeError):
    pass


@dataclass(frozen=True, slots=True)
class ExportAttempt:
    job_id: str
    run_token: str
    workspace_id: str
    scope: str
    candidate_ids: tuple[int, ...]
    candidates: Mapping[int, str]


@dataclass(frozen=True, slots=True)
class ExportLimits:
    max_document_bytes: int
    max_package_bytes: int
    artifact_ttl_seconds: int
    lease_seconds: int
    heartbeat_max_seconds: int = 60 * 60

    def __post_init__(self) -> None:
        values = (
            self.max_document_bytes,
            self.max_package_bytes,
            self.artifact_ttl_seconds,
            self.lease_seconds,
            self.heartbeat_max_seconds,
        )
        if any(int(value) <= 0 for value in values):
            raise ValueError("document-export limits must be positive")
        if self.max_package_bytes < self.max_document_bytes:
            raise ValueError("max_package_bytes must be >= max_document_bytes")


@dataclass(frozen=True, slots=True)
class WakeAcknowledgement:
    status: str


def artifact_path(artifact_key: str, *, storage_root: Path) -> Path:
    if not re.fullmatch(r"[0-9a-fA-F-]{36}_[0-9a-fA-F-]{36}\.zip", str(artifact_key or "")):
        raise ValueError("invalid document-export artifact key")
    return storage_root / "artifacts" / artifact_key


def _safe_name(value: object, *, fallback: str) -> str:
    text = str(value or fallback).strip() or fallback
    return re.sub(r"[^a-zA-Z0-9_.-]", "_", text)


def _display_document_id(item: Mapping[str, Any]) -> str:
    return str(item.get("id") or item.get("pncp_document_id") or item.get("id_documento") or "unknown")


def _document_arcname(item: Mapping[str, Any]) -> str:
    display_id = _display_document_id(item)
    name = (
        item.get("titulo")
        or item.get("nomeArquivo")
        or item.get("name")
        or f"doc_{display_id}.pdf"
    )
    return f"{display_id}_{_safe_name(name, fallback=f'doc_{display_id}.pdf')}"


def _omission(
    item: Mapping[str, Any] | None,
    *,
    candidate_id: int,
    numero_controle_pncp: str,
    reason: str,
    resource: str | None = None,
) -> dict[str, Any]:
    item = item or {}
    result = {
        "candidate_id": candidate_id,
        "numero_controle_pncp": numero_controle_pncp,
        "id": item.get("id"),
        "name": item.get("titulo") or item.get("nomeArquivo") or item.get("name"),
        "source_type": item.get("source_type") or item.get("source"),
        "source_entity_id": item.get("source_entity_id"),
        "pncp_document_id": item.get("pncp_document_id"),
        "reason": reason,
    }
    if resource:
        result["resource"] = resource
    return result


def _byte_limit_label(value: int) -> str:
    mib = value / (1024 * 1024)
    return f"{mib:g} MiB" if mib >= 1 else f"{value} bytes"


class _LeaseHeartbeat:
    def __init__(self, store, attempt: ExportAttempt, limits: ExportLimits) -> None:
        self.store = store
        self.attempt = attempt
        self.limits = limits
        self._stop = threading.Event()
        self._lost = threading.Event()
        self._thread = threading.Thread(
            target=self._run,
            daemon=True,
            name=f"export-lease-{attempt.job_id[:8]}",
        )

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._thread.join(timeout=1)

    def assert_current(self) -> None:
        if self._lost.is_set():
            raise ExportAttemptLost("A tentativa perdeu o lease da exportação.")

    def _run(self) -> None:
        started = time.monotonic()
        interval = max(0.25, min(self.limits.lease_seconds / 3, 30.0))
        while not self._stop.wait(interval):
            if time.monotonic() - started >= self.limits.heartbeat_max_seconds:
                self._lost.set()
                return
            try:
                if not self.store.renew(self.attempt, lease_seconds=self.limits.lease_seconds):
                    self._lost.set()
                    return
            except Exception:
                logger.exception("Could not renew document-export lease %s", self.attempt.job_id)
                self._lost.set()
                return


class MinimalDownloadWorkerRuntime:
    """Wake-triggered single-job drain with no idle database polling."""

    def __init__(
        self,
        store,
        source,
        *,
        storage_root: Path,
        limits: ExportLimits,
    ) -> None:
        self.store = store
        self.source = source
        self.storage_root = Path(storage_root)
        self.limits = limits
        self._lock = threading.Lock()
        self._worker: threading.Thread | None = None
        self._wake_requested = False

    def accept_wake(self) -> WakeAcknowledgement:
        with self._lock:
            if self._worker is not None:
                self._wake_requested = True
                return WakeAcknowledgement("already_running")
            self._wake_requested = False
            worker = threading.Thread(target=self._run_drain, daemon=True, name="document-export-drain")
            self._worker = worker
            worker.start()
            return WakeAcknowledgement("started")

    def wait_until_idle(self, *, timeout: float) -> bool:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            with self._lock:
                worker = self._worker
            if worker is None or not worker.is_alive():
                return True
            worker.join(timeout=min(0.05, max(0.0, deadline - time.monotonic())))
        return False

    def _run_drain(self) -> None:
        try:
            self.storage_root.mkdir(parents=True, exist_ok=True)
            self.store.reconcile_stale()
            self.store.cleanup_expired(
                self.storage_root,
                ttl_seconds=self.limits.artifact_ttl_seconds,
            )
            while True:
                attempt = self.store.claim_next(lease_seconds=self.limits.lease_seconds)
                if attempt is None:
                    self.store.cleanup_expired(
                        self.storage_root,
                        ttl_seconds=self.limits.artifact_ttl_seconds,
                    )
                    with self._lock:
                        if self._wake_requested:
                            self._wake_requested = False
                            continue
                        if self._worker is threading.current_thread():
                            self._worker = None
                    return
                self._process_attempt(attempt)
        except Exception:
            logger.exception("document-export drain failed")
        finally:
            restart = False
            with self._lock:
                if self._worker is threading.current_thread():
                    self._worker = None
                    restart = self._wake_requested
                    self._wake_requested = False
                if restart:
                    worker = threading.Thread(
                        target=self._run_drain,
                        daemon=True,
                        name="document-export-drain",
                    )
                    self._worker = worker
                    worker.start()

    def _process_attempt(self, attempt: ExportAttempt) -> None:
        source_root = self.storage_root / "staging" / attempt.job_id / attempt.run_token
        artifact_root = self.storage_root / "artifacts"
        source_root.mkdir(parents=True, exist_ok=True)
        artifact_root.mkdir(parents=True, exist_ok=True)
        heartbeat = _LeaseHeartbeat(self.store, attempt, self.limits)
        heartbeat.start()
        final_path: Path | None = None
        partial_path: Path | None = None
        published = False
        try:
            archive = zipstream.ZipStream(compress_type=zipstream.ZIP_DEFLATED)
            omissions: list[dict[str, Any]] = []
            source_bytes = 0
            successful_files = 0
            remote_failures = 0
            file_total = 0
            file_completed = 0

            for index, candidate_id in enumerate(attempt.candidate_ids, start=1):
                heartbeat.assert_current()
                numero_controle_pncp = attempt.candidates[candidate_id]
                try:
                    files, errors = self.source.discover(numero_controle_pncp)
                except Exception as exc:
                    raise ExportRemoteUnavailable(
                        "O PNCP não respondeu à consulta dos documentos após as tentativas previstas."
                    ) from exc
                if errors:
                    for resource in sorted(errors):
                        omissions.append(_omission(
                            None,
                            candidate_id=candidate_id,
                            numero_controle_pncp=numero_controle_pncp,
                            reason="Uma fonte de documentos do PNCP não pôde ser consultada.",
                            resource=resource,
                        ))
                if not files and errors:
                    raise ExportRemoteUnavailable(
                        "O PNCP não respondeu à consulta dos documentos após as tentativas previstas."
                    )

                file_total += len(files)
                if not self.store.update(
                    attempt,
                    lease_seconds=self.limits.lease_seconds,
                    file_total=file_total,
                    omitted_count=len(omissions),
                ):
                    raise ExportAttemptLost("A tentativa perdeu o lease da exportação.")

                safe_pncp = _safe_name(numero_controle_pncp, fallback=str(candidate_id))
                folder = f"cand_{index}_{safe_pncp}"
                candidate_source_dir = source_root / str(candidate_id)
                candidate_source_dir.mkdir(parents=True, exist_ok=True)

                for item in files:
                    heartbeat.assert_current()
                    remaining = self.limits.max_package_bytes - source_bytes
                    if remaining <= 0:
                        raise ExportPackageLimitExceeded(
                            f"O conjunto de documentos excede o limite de {_byte_limit_label(self.limits.max_package_bytes)} por pacote."
                        )
                    allowed = min(self.limits.max_document_bytes, remaining)
                    staged_path: Path | None = None
                    file_size = 0
                    try:
                        with tempfile.NamedTemporaryFile(
                            mode="wb",
                            dir=candidate_source_dir,
                            prefix="document-",
                            suffix=".source",
                            delete=False,
                        ) as staged:
                            staged_path = Path(staged.name)
                            for chunk in self.source.stream(numero_controle_pncp, item):
                                heartbeat.assert_current()
                                if not chunk:
                                    continue
                                file_size += len(chunk)
                                if file_size > allowed:
                                    raise ExportPackageLimitExceeded("document-limit")
                                staged.write(chunk)
                        if file_size == 0:
                            staged_path.unlink(missing_ok=True)
                            staged_path = None
                    except ExportPackageLimitExceeded:
                        if staged_path is not None:
                            staged_path.unlink(missing_ok=True)
                        if allowed < self.limits.max_document_bytes:
                            raise ExportPackageLimitExceeded(
                                f"O conjunto de documentos excede o limite de {_byte_limit_label(self.limits.max_package_bytes)} por pacote."
                            )
                        omissions.append(_omission(
                            item,
                            candidate_id=candidate_id,
                            numero_controle_pncp=numero_controle_pncp,
                            reason=f"Documento excede o limite individual de {_byte_limit_label(self.limits.max_document_bytes)}.",
                        ))
                        file_completed += 1
                        self.store.update(
                            attempt,
                            lease_seconds=self.limits.lease_seconds,
                            file_completed=file_completed,
                            omitted_count=len(omissions),
                        )
                        continue
                    except Exception:
                        if staged_path is not None:
                            staged_path.unlink(missing_ok=True)
                        remote_failures += 1
                        omissions.append(_omission(
                            item,
                            candidate_id=candidate_id,
                            numero_controle_pncp=numero_controle_pncp,
                            reason="Falha ao consultar documento no PNCP após as tentativas previstas.",
                        ))
                        file_completed += 1
                        self.store.update(
                            attempt,
                            lease_seconds=self.limits.lease_seconds,
                            file_completed=file_completed,
                            omitted_count=len(omissions),
                        )
                        continue

                    if staged_path is None:
                        omissions.append(_omission(
                            item,
                            candidate_id=candidate_id,
                            numero_controle_pncp=numero_controle_pncp,
                            reason="Documento não está disponível no PNCP.",
                        ))
                    else:
                        source_bytes += file_size
                        archive.add_path(staged_path, arcname=f"{folder}/{_document_arcname(item)}")
                        successful_files += 1
                    file_completed += 1
                    if not self.store.update(
                        attempt,
                        lease_seconds=self.limits.lease_seconds,
                        file_completed=file_completed,
                        bytes_processed=source_bytes,
                        omitted_count=len(omissions),
                    ):
                        raise ExportAttemptLost("A tentativa perdeu o lease da exportação.")

                if not self.store.update(
                    attempt,
                    lease_seconds=self.limits.lease_seconds,
                    candidate_completed=index,
                    omitted_count=len(omissions),
                ):
                    raise ExportAttemptLost("A tentativa perdeu o lease da exportação.")

            if successful_files == 0:
                if remote_failures or omissions:
                    raise ExportRemoteUnavailable(
                        "Nenhum documento pôde ser obtido do PNCP após as tentativas previstas."
                    )
                raise RuntimeError("Nenhum documento foi encontrado para as contratações da exportação.")

            if omissions:
                archive.add(
                    json.dumps({"omitted_files": omissions}, ensure_ascii=False, indent=2).encode("utf-8"),
                    "omitted_files.json",
                )

            artifact_key = f"{attempt.job_id}_{attempt.run_token}.zip"
            final_path = artifact_path(artifact_key, storage_root=self.storage_root)
            partial_path = final_path.with_suffix(".zip.partial")
            bytes_written = 0
            with partial_path.open("wb") as destination:
                for chunk in archive:
                    heartbeat.assert_current()
                    bytes_written += len(chunk)
                    if bytes_written > self.limits.max_package_bytes:
                        raise ExportPackageLimitExceeded(
                            f"O arquivo ZIP excede o limite de {_byte_limit_label(self.limits.max_package_bytes)} por pacote."
                        )
                    destination.write(chunk)
            os.replace(partial_path, final_path)
            partial_path = None
            heartbeat.assert_current()
            filename = f"workspace_{attempt.workspace_id[:8]}_documentos.zip"
            published = self.store.finish(
                attempt,
                partial=bool(omissions),
                artifact_key=artifact_key,
                filename=filename,
                source_bytes=source_bytes,
                omitted_count=len(omissions),
                artifact_ttl_seconds=self.limits.artifact_ttl_seconds,
            )
            if not published:
                raise ExportAttemptLost("A tentativa perdeu o lease antes de publicar o artefato.")
        except ExportAttemptLost:
            logger.info("Workspace document export attempt lost lease: %s", attempt.job_id)
        except (ExportPackageLimitExceeded, ExportRemoteUnavailable) as exc:
            self.store.fail(attempt, str(exc))
        except Exception:
            logger.exception("Workspace document export %s failed", attempt.job_id)
            self.store.fail(attempt, "Não foi possível concluir a exportação de documentos.")
        finally:
            heartbeat.stop()
            if partial_path is not None:
                partial_path.unlink(missing_ok=True)
            if final_path is not None and not published:
                final_path.unlink(missing_ok=True)
            shutil.rmtree(source_root, ignore_errors=True)
            try:
                source_root.parent.rmdir()
            except OSError:
                pass
