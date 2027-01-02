"""Cross-process workspace activity locks on the configured AGY filesystem.

Every participating process must use the same filesystem and lock directory;
this does not coordinate separate volumes or hosts without shared lock semantics.
Lock files are permanent and must never be removed, including during purge.
"""
from __future__ import annotations

import hashlib
import logging
import os

from app.services.agy_storage import _configured_sdk_storage_root

logger = logging.getLogger(__name__)
_unconfirmed_guards = set()


class WorkspaceActivityGuard:
    def __init__(self, file):
        self._file = file

    def close(self):
        if self._file is not None:
            self._file.close()
            self._file = None

    def retain_until_exit(self):
        """Keep the workspace protected when cleanup cannot be confirmed."""
        logger.error("Workspace activity cleanup unconfirmed; retaining lock until process exit")
        _unconfirmed_guards.add(self)

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()


class MaestroActivityGuard:
    """Keep the general guard for compatibility with older application processes."""

    def __init__(self, general, maestro):
        self.general = general
        self.maestro = maestro

    def close(self):
        self.maestro.close()
        self.general.close()

    def retain_until_exit(self):
        self.general.retain_until_exit()
        self.maestro.retain_until_exit()


def acquire_maestro_activity(workspace_id: str):
    general = acquire_workspace_activity(workspace_id)
    if general is None:
        return None
    try:
        maestro = acquire_workspace_activity(workspace_id, maestro=True)
    except BaseException:
        general.close()
        raise
    if maestro is None:
        general.close()
        return None
    return MaestroActivityGuard(general, maestro)


def workspace_busy_message(workspace_id: str):
    # A nonblocking probe can also overlap a second deletion probe.
    probe = acquire_workspace_activity(workspace_id, exclusive=True, maestro=True)
    if probe is None:
        return "Se houver um turno do Maestro em andamento, conclua ou cancele-o e tente novamente."
    probe.close()
    return "Workspace ocupado. Tente novamente."


def acquire_workspace_activity(workspace_id: str, *, exclusive: bool = False, maestro: bool = False):
    """Acquire a nonblocking shared or exclusive guard, or return None if busy."""
    directory = _configured_sdk_storage_root() / "_workspace_activity_locks"
    directory.mkdir(parents=True, exist_ok=True)
    name = hashlib.sha256(workspace_id.encode("utf-8")).hexdigest()
    if maestro:
        name += ".maestro"
    file = (directory / name).open("a+b")
    try:
        if os.name == "nt":
            import ctypes
            import msvcrt
            from ctypes import wintypes

            class OVERLAPPED(ctypes.Structure):
                _fields_ = [("Internal", ctypes.c_size_t), ("InternalHigh", ctypes.c_size_t),
                            ("Offset", wintypes.DWORD), ("OffsetHigh", wintypes.DWORD),
                            ("hEvent", wintypes.HANDLE)]

            kernel = ctypes.WinDLL("kernel32", use_last_error=True)
            lock = kernel.LockFileEx
            lock.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.DWORD,
                             wintypes.DWORD, wintypes.DWORD, ctypes.POINTER(OVERLAPPED)]
            lock.restype = wintypes.BOOL
            overlapped = OVERLAPPED()
            flags = 1 | (2 if exclusive else 0)  # FAIL_IMMEDIATELY, EXCLUSIVE_LOCK
            if not lock(msvcrt.get_osfhandle(file.fileno()), flags, 0, 1, 0, ctypes.byref(overlapped)):
                error = ctypes.get_last_error()
                if error in (32, 33, 158):
                    file.close()
                    return None
                raise ctypes.WinError(error)
        else:
            import fcntl
            try:
                fcntl.flock(file.fileno(), (fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH) | fcntl.LOCK_NB)
            except BlockingIOError:
                file.close()
                return None
        return WorkspaceActivityGuard(file)
    except BaseException:
        file.close()
        raise
