import importlib.util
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
