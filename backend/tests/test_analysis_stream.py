"""Regression tests for the consolidated Maestro stream surface."""

from pathlib import Path


def test_superseded_deep_analysis_router_is_removed():
    app_root = Path(__file__).parents[1] / "app"
    assert not (app_root / "api" / "analysis_stream.py").exists()
    workspace_source = (app_root / "api" / "workspace_endpoints.py").read_text(encoding="utf-8")
    assert "deep_analysis/stream" not in workspace_source
    assert "deep_analysis/iniciar" not in workspace_source
    assert "deep_analysis/resume" not in workspace_source
