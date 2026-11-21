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

def test_investigation_persistence_registration_stays_application_light(tmp_path):
    backend_root = Path(__file__).resolve().parents[1]
    env = os.environ.copy()
    env["DATABASE_URL"] = f"sqlite:///{tmp_path / 'investigation-import.sqlite'}"
    script = """
import sys
import app.investigation.persistence

forbidden = (
    "app.investigation.cases",
    "app.investigation.projection",
    "app.investigation.retention",
    "app.investigation.evaluation",
)
loaded = [name for name in forbidden if name in sys.modules]
if loaded:
    raise SystemExit("eager investigation imports: " + ", ".join(loaded))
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

def test_public_package_exports_do_not_eagerly_load_unrelated_capabilities(tmp_path):
    backend_root = Path(__file__).resolve().parents[1]
    env = os.environ.copy()
    env["DATABASE_URL"] = f"sqlite:///{tmp_path / 'lazy-public-seams.sqlite'}"
    script = """
import sys
from app.procurement import ExecutionClass
from app.workspace_core import ExecutionContext
from app.candidate_dossier import FocusPacket

forbidden = (
    "app.procurement.documents",
    "app.procurement.discovery",
    "app.procurement.files",
    "app.procurement.archive_manifests",
    "app.procurement.projection",
    "app.workspace_core.cases",
    "app.workspace_core.service",
    "app.candidate_dossier.cases",
)
loaded = [name for name in forbidden if name in sys.modules]
if loaded:
    raise SystemExit("eager public seam imports: " + ", ".join(loaded))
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


def test_minimal_hydrator_runtime_does_not_load_web_or_orm_stacks():
    backend_root = Path(__file__).resolve().parents[1]
    script = """
import sys
import app.minimal_hydrator.server

forbidden = (
    "fastapi",
    "pydantic",
    "requests",
    "sqlalchemy",
    "uvicorn",
    "google.antigravity",
    "numpy",
)
loaded = [
    name
    for name in forbidden
    if any(module == name or module.startswith(name + ".") for module in sys.modules)
]
if loaded:
    raise SystemExit("minimal hydrator loaded forbidden stacks: " + ", ".join(loaded))
"""
    result = subprocess.run(
        [sys.executable, "-c", script],
        cwd=backend_root,
        capture_output=True,
        text=True,
        timeout=30,
    )

    assert result.returncode == 0, result.stderr or result.stdout

\n