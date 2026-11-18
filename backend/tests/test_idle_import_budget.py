import os
from pathlib import Path
import subprocess
import sys


def test_api_startup_import_does_not_eagerly_load_heavy_optional_stacks(tmp_path):
    backend_root = Path(__file__).resolve().parents[1]
    env = os.environ.copy()
    env["DATABASE_URL"] = f"sqlite:///{tmp_path / 'idle-import.sqlite'}"
    env["OPENBLAS_NUM_THREADS"] = "1"
    env["OMP_NUM_THREADS"] = "1"
    env["NUMEXPR_NUM_THREADS"] = "1"
    script = """
import sys
import main

heavy = (
    "google.antigravity",
    "litellm",
    "numpy",
    "openpyxl",
    "reportlab",
)
loaded = [name for name in heavy if name in sys.modules]
if loaded:
    raise SystemExit("eager heavy imports: " + ", ".join(loaded))
"""
    result = subprocess.run(
        [sys.executable, "-c", script],
        cwd=backend_root,
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
    )

    assert result.returncode == 0, result.stderr or result.stdout
