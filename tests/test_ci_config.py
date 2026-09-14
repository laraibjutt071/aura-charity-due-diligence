"""Phase 12 CI/CD static validation (category R).

Confirms the CI workflow file is well-formed and follows this project's
"CI must never depend on secrets, never call a paid API" rule - without
needing to actually run GitHub Actions.
"""
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
CI_PATH = ROOT / ".github" / "workflows" / "ci.yml"


def test_ci_workflow_file_exists():
    assert CI_PATH.exists()


def test_ci_workflow_is_valid_yaml():
    with open(CI_PATH) as f:
        workflow = yaml.safe_load(f)
    assert "jobs" in workflow


def test_ci_workflow_runs_pytest():
    content = CI_PATH.read_text()
    assert "pytest" in content


def test_ci_workflow_runs_pip_check():
    content = CI_PATH.read_text()
    assert "pip check" in content


def test_ci_workflow_uses_a_placeholder_key_not_a_real_secret():
    content = CI_PATH.read_text()
    assert "sk-ant-ci-placeholder-key-not-real" in content
    assert "secrets." not in content


def test_ci_workflow_does_not_enable_live_api_tests():
    content = CI_PATH.read_text()
    assert "RUN_LIVE_LLM_TEST=true" not in content
    assert "RUN_LIVE_INTEGRATION_TESTS=true" not in content


def test_ci_workflow_has_both_test_and_quality_jobs():
    with open(CI_PATH) as f:
        workflow = yaml.safe_load(f)
    assert "test" in workflow["jobs"]
    assert "quality" in workflow["jobs"]
