"""Measure the standalone hydrator's HTTP/runtime floor without DB credentials.

The child process imports the same minimal hydrator server/runtime/store modules
as production and serves the real HTTP handler with an inert runtime. This
isolates resident-memory and idle-CPU cost from PostgreSQL/network activity.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from urllib.request import urlopen

import psutil


CHILD = r"""
from app.minimal_hydrator.server import HydratorHTTPServer


class InertRuntime:
    pass


server = HydratorHTTPServer(("127.0.0.1", 0), InertRuntime(), "")
print(server.server_address[1], flush=True)
try:
    server.serve_forever(poll_interval=1.0)
finally:
    server.server_close()
"""


def measure(samples: int, interval: float) -> dict[str, object]:
    repo_root = Path(__file__).resolve().parents[2]
    backend_root = repo_root / "backend"
    env = os.environ.copy()
    env["PYTHONPATH"] = str(backend_root)
    env.setdefault("OPENBLAS_NUM_THREADS", "1")
    env.setdefault("OMP_NUM_THREADS", "1")
    env.setdefault("NUMEXPR_NUM_THREADS", "1")

    child = subprocess.Popen(
        [sys.executable, "-c", CHILD],
        cwd=repo_root,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        assert child.stdout is not None
        port_line = child.stdout.readline().strip()
        if not port_line:
            stderr = child.stderr.read().strip() if child.stderr else ""
            raise RuntimeError(f"hydrator child did not become ready: {stderr}")
        port = int(port_line)
        with urlopen(f"http://127.0.0.1:{port}/health", timeout=2) as response:
            if response.status != 200:
                raise RuntimeError(f"unexpected health status {response.status}")

        process = psutil.Process(child.pid)
        process.cpu_percent(None)
        rows: list[dict[str, float]] = []
        for _ in range(samples):
            cpu_percent = process.cpu_percent(interval=interval)
            rows.append(
                {
                    "rss_mib": process.memory_info().rss / 1024 / 1024,
                    "cpu_vcpu": cpu_percent / 100.0,
                }
            )

        return {
            "samples": samples,
            "interval_seconds": interval,
            "rss_avg_mib": round(sum(row["rss_mib"] for row in rows) / len(rows), 2),
            "rss_max_mib": round(max(row["rss_mib"] for row in rows), 2),
            "cpu_avg_vcpu": round(sum(row["cpu_vcpu"] for row in rows) / len(rows), 6),
            "cpu_max_vcpu": round(max(row["cpu_vcpu"] for row in rows), 6),
            "rows": rows,
        }
    finally:
        if child.poll() is None:
            child.terminate()
            try:
                child.wait(timeout=5)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait(timeout=5)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--samples", type=int, default=12)
    parser.add_argument("--interval", type=float, default=1.0)
    args = parser.parse_args()
    if args.samples < 1 or args.interval <= 0:
        parser.error("samples and interval must be positive")
    print(json.dumps(measure(args.samples, args.interval), indent=2))


if __name__ == "__main__":
    main()
