import importlib.util
import os
import sqlite3
import subprocess
import sys
from pathlib import Path


def _load_run_local_module():
    module_path = Path(__file__).resolve().parents[2] / "run_local.py"
    spec = importlib.util.spec_from_file_location("run_local", module_path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def test_backend_environment_defaults_to_persistent_local_sqlite(tmp_path):
    run_local = _load_run_local_module()

    environment = run_local.build_backend_environment(tmp_path, {})

    expected_path = (tmp_path / "data" / "local.db").resolve().as_posix()
    assert environment["DATABASE_URL"] == f"sqlite:///{expected_path}"
    assert (tmp_path / "data").is_dir()


def test_backend_environment_preserves_explicit_database_url(tmp_path):
    run_local = _load_run_local_module()
    configured_url = "postgresql://user:password@localhost/app"

    environment = run_local.build_backend_environment(
        tmp_path, {"DATABASE_URL": configured_url}
    )

    assert environment["DATABASE_URL"] == configured_url


def test_migrate_local_database_upgrades_legacy_schema(tmp_path):
    run_local = _load_run_local_module()
    project_root = Path(__file__).resolve().parents[2]
    database_path = (tmp_path / "data" / "local.db").resolve()
    database_path.parent.mkdir(parents=True)
    environment = {"DATABASE_URL": f"sqlite:///{database_path.as_posix()}"}
    configured_python = project_root / "backend" / "venv" / "Scripts" / "python.exe"
    venv_python = str(configured_python if configured_python.exists() else Path(sys.executable))

    subprocess.run(
        [venv_python, "-m", "alembic", "-c", "alembic.ini", "upgrade", "16deba2d2515"],
        cwd=project_root / "backend",
        env={**os.environ, **environment},
        check=True,
        capture_output=True,
        text=True,
    )
    with sqlite3.connect(database_path) as connection:
        connection.execute("DELETE FROM alembic_version")
        connection.commit()

    run_local.migrate_local_database(project_root, environment, venv_python)

    head_result = subprocess.run(
        [venv_python, "-m", "alembic", "-c", "alembic.ini", "heads"],
        cwd=project_root / "backend",
        env={**os.environ, **environment},
        check=True,
        capture_output=True,
        text=True,
    )
    head_lines = [line.strip() for line in head_result.stdout.splitlines() if line.strip()]
    assert len(head_lines) == 1
    expected_head = head_lines[0].split()[0]

    with sqlite3.connect(database_path) as connection:
        workspace_columns = {row[1] for row in connection.execute("PRAGMA table_info(workspaces)")}
        chat_columns = {row[1] for row in connection.execute("PRAGMA table_info(workspace_chats)")}
        lease_tables = connection.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name = 'workspace_conversation_leases'"
        ).fetchall()
        revision = connection.execute("SELECT version_num FROM alembic_version").fetchone()[0]

    assert "sdk_storage_path" in workspace_columns
    assert "reasoning" in chat_columns
    assert lease_tables
    assert revision == expected_head
