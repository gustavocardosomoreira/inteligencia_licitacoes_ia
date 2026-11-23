"""Measure fresh-process RSS after importing selected Python modules."""

from __future__ import annotations

import argparse
import json
import os
import platform
from pathlib import Path
import subprocess
import sys
from typing import Iterable


DEFAULT_MODULES = (
    "psutil",
    "fastapi",
    "sqlalchemy",
    "app.db.session",
    "app.services.scheduler",
    "app.api.endpoints",
    "app.api.workspace_endpoints",
    "main",
)


def _git_commit(repo_root: Path) -> str:
    result = subprocess.run(
        ["git", "rev-parse", "--short=12", "HEAD"],
        cwd=repo_root,
        capture_output=True,
        text=True,
        check=False,
    )
    return result.stdout.strip() or "unknown"


def _measure_module(module: str, *, backend_root: Path, database_url: str) -> float:
    env = os.environ.copy()
    env["PYTHONPATH"] = str(backend_root)
    env["DATABASE_URL"] = database_url
    env.setdefault("OPENBLAS_NUM_THREADS", "1")
    env.setdefault("OMP_NUM_THREADS", "1")
    env.setdefault("NUMEXPR_NUM_THREADS", "1")
    script = (
        "import importlib, json, psutil; "
        f"importlib.import_module({module!r}); "
        "print(json.dumps({'rss_mib': psutil.Process().memory_info().rss / 1024 / 1024}))"
    )
    result = subprocess.run(
        [sys.executable, "-c", script],
        cwd=backend_root.parent,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    if result.returncode != 0:
        raise RuntimeError(
            f"failed to import {module}: {result.stderr.strip() or result.stdout.strip()}"
        )
    return float(json.loads(result.stdout.strip())["rss_mib"])


def measure(modules: Iterable[str], *, database_url: str) -> dict[str, object]:
    repo_root = Path(__file__).resolve().parents[2]
    backend_root = repo_root / "backend"
    rows = [
        {
            "module": module,
            "rss_mib": round(
                _measure_module(
                    module,
                    backend_root=backend_root,
                    database_url=database_url,
                ),
                2,
            ),
        }
        for module in modules
    ]
    return {
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "commit": _git_commit(repo_root),
        "rows": rows,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("modules", nargs="*", default=list(DEFAULT_MODULES))
    parser.add_argument(
        "--database-url",
        default=os.environ.get(
            "DATABASE_URL",
            "postgresql://user:pass@localhost/db",
        ),
    )
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    result = measure(args.modules, database_url=args.database_url)
    if args.json:
        print(json.dumps(result, indent=2))
        return

    print(
        f"python={result['python']} platform={result['platform']} "
        f"commit={result['commit']}"
    )
    for row in result["rows"]:
        print(f"{row['module']:<36} {row['rss_mib']:>8.2f} MiB")


if __name__ == "__main__":
    main()
