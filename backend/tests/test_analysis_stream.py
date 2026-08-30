"""Regression tests for the single AGY analysis stream surface."""

from pathlib import Path


def test_legacy_single_candidate_deep_orchestrator_is_not_exposed():
    source = (Path(__file__).parents[1] / "app" / "api" / "analysis_stream.py").read_text(
        encoding="utf-8"
    )

    assert "/{workspace_id}/candidato/{candidate_id}/analisar" not in source
    assert "_deep_mode_event_generator" not in source
