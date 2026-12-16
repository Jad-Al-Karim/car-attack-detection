"""Regression tests for the CI workflow (B11)."""

from __future__ import annotations

from pathlib import Path

import yaml

WORKFLOW = Path(__file__).resolve().parents[1] / ".github" / "workflows" / "python-ci.yml"


def _job():
    return yaml.safe_load(WORKFLOW.read_text())["jobs"]["test"]


def test_python_versions_are_strings():
    versions = _job()["strategy"]["matrix"]["python-version"]
    assert versions == ["3.11", "3.12"]
    assert all(isinstance(v, str) for v in versions)


def test_ci_runs_pytest_and_lint():
    runs = " ".join(step.get("run", "") for step in _job()["steps"])
    assert "pytest" in runs and "ruff check" in runs
    assert "requirements-dev.txt" in runs


def test_actions_are_current():
    uses = [s["uses"] for s in _job()["steps"] if "uses" in s]
    assert "actions/checkout@v4" in uses and "actions/setup-python@v5" in uses
