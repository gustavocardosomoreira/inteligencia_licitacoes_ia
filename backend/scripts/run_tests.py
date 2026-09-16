"""Run the backend test suite with optional pytest-xdist parallelism.

The CI and local development entry point is intentionally small: callers can
pass any normal pytest arguments, while environments that provide xdist get a
four-worker work-stealing run by default.  Missing xdist is not an error; the
same invocation runs serially with an explicit diagnostic.
"""

from __future__ import annotations

import importlib.util
import subprocess
import sys
from collections.abc import Sequence


DEFAULT_WORKERS = "4"


def _has_option(arguments: Sequence[str], *names: str) -> bool:
    """Return whether an option is already controlled by the caller."""

    for argument in arguments:
        option = argument.split("=", 1)[0]
        if option in names:
            return True
    return False


def build_pytest_command(arguments: Sequence[str], *, xdist_available: bool) -> list[str]:
    """Build the subprocess command without mutating the caller's arguments."""

    pytest_arguments = list(arguments)
    if xdist_available:
        if not _has_option(pytest_arguments, "-n", "--numprocesses"):
            pytest_arguments.extend(["-n", DEFAULT_WORKERS])
        if not _has_option(pytest_arguments, "--dist"):
            pytest_arguments.append("--dist=worksteal")
    return [sys.executable, "-m", "pytest", *pytest_arguments]


def main(arguments: Sequence[str] | None = None) -> int:
    """Run pytest and preserve its exit status."""

    pytest_arguments = list(sys.argv[1:] if arguments is None else arguments)
    xdist_available = importlib.util.find_spec("xdist") is not None
    if xdist_available:
        print(
            f"pytest-xdist detected; running with {DEFAULT_WORKERS} workers "
            "using worksteal.",
            file=sys.stderr,
        )
    else:
        print(
            "pytest-xdist unavailable; falling back to serial pytest execution.",
            file=sys.stderr,
        )

    completed = subprocess.run(
        build_pytest_command(pytest_arguments, xdist_available=xdist_available),
        check=False,
    )
    return completed.returncode


if __name__ == "__main__":
    raise SystemExit(main())
