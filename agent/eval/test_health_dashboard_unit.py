"""Pure unit tests for scripts/generate_health_dashboard.py's own logic (Final feedback: "Dashboard
shows Week 2 health"). No live Langfuse API, no network -- only the pure helper functions
(_latency_ms, _percentile, _parse_latest_results_by_category), same "pure logic split out for
testability" pattern eval/run_eval_gate.py already uses for aggregate_by_rubric/compare_to_baseline.
"""
from __future__ import annotations

import importlib.util
import os
import sys

# scripts/ isn't a package (no __init__.py, matching every other script in this directory) -- loaded
# by path, same as how run_eval_gate.py itself is invoked directly, not imported as `app.something`.
_SCRIPT_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts", "generate_health_dashboard.py")
_spec = importlib.util.spec_from_file_location("generate_health_dashboard", _SCRIPT_PATH)
dashboard = importlib.util.module_from_spec(_spec)
sys.modules["generate_health_dashboard"] = dashboard
_spec.loader.exec_module(dashboard)


def test_latency_ms_computes_the_real_duration():
    obs = {"startTime": "2026-07-24T22:00:00.000Z", "endTime": "2026-07-24T22:00:03.500Z"}
    assert dashboard._latency_ms(obs) == 3500.0


def test_latency_ms_returns_none_when_timestamps_are_missing():
    assert dashboard._latency_ms({"startTime": None, "endTime": "2026-07-24T22:00:00Z"}) is None
    assert dashboard._latency_ms({}) is None


def test_percentile_of_a_single_value_is_itself():
    assert dashboard._percentile([42.0], 50) == 42.0
    assert dashboard._percentile([42.0], 95) == 42.0


def test_percentile_of_empty_list_is_none():
    assert dashboard._percentile([], 50) is None


def test_percentile_p50_is_the_median_ish_value():
    values = [10.0, 20.0, 30.0, 40.0, 100.0]
    p50 = dashboard._percentile(values, 50)
    assert 20.0 <= p50 <= 40.0  # exact quantile method may interpolate; must land in the middle


def test_parse_latest_results_by_category_counts_pass_and_fail(tmp_path, monkeypatch):
    fixture = tmp_path / "latest_results.md"
    fixture.write_text(
        "# Latest golden-set results\n\n"
        "| Case | Category | Result | Failed rubrics |\n"
        "|---|---|---|---|\n"
        "| CIT-01 | citations | PASS | -- |\n"
        "| CIT-02 | citations | FAIL | safe_refusal |\n"
        "| MSD-01 | missing_data | PASS | -- |\n"
    )
    monkeypatch.setattr(dashboard, "LATEST_RESULTS_PATH", str(fixture))

    result = dashboard._parse_latest_results_by_category()

    assert result == {
        "citations": {"passed": 1, "failed": 1},
        "missing_data": {"passed": 1, "failed": 0},
    }


def test_parse_latest_results_by_category_returns_empty_when_file_is_missing(monkeypatch):
    monkeypatch.setattr(dashboard, "LATEST_RESULTS_PATH", "/nonexistent/path/latest_results.md")
    assert dashboard._parse_latest_results_by_category() == {}
