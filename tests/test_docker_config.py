"""Phase 12 static Docker/config validation (category R).

These tests inspect the Dockerfile/.dockerignore/docker-compose.yml TEXT
directly - they do not require Docker to be installed and never claim to
build or run a container (that verification, when performed, is reported
separately and honestly in PHASE_12_REPORT.md's "Docker" section).
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOCKERFILE = (ROOT / "Dockerfile").read_text()
DOCKERIGNORE = (ROOT / ".dockerignore").read_text()
COMPOSE = (ROOT / "docker-compose.yml").read_text()
ENV_EXAMPLE = (ROOT / ".env.example").read_text()


def test_dockerfile_runs_as_non_root_user():
    assert "USER aura" in DOCKERFILE
    assert "useradd" in DOCKERFILE


def test_dockerfile_does_not_run_as_root_explicitly():
    assert "USER root" not in DOCKERFILE


def test_dockerfile_has_a_healthcheck():
    assert "HEALTHCHECK" in DOCKERFILE


def test_dockerfile_never_copies_env_file():
    assert "COPY .env" not in DOCKERFILE
    assert "COPY requirements.txt" in DOCKERFILE
    assert "COPY app/" in DOCKERFILE


def test_dockerfile_sets_unbuffered_python_output():
    assert "PYTHONUNBUFFERED=1" in DOCKERFILE


def test_dockerfile_pins_a_base_image_tag():
    assert "FROM python:3.11-slim" in DOCKERFILE
    assert "FROM python\n" not in DOCKERFILE
    assert "FROM python:latest" not in DOCKERFILE


def test_dockerignore_excludes_env_file():
    assert ".env" in DOCKERIGNORE
    # The example file must remain excludable-but-allowed - it contains
    # placeholders only, never a real secret.
    assert "!.env.example" in DOCKERIGNORE


def test_dockerignore_excludes_git_and_venv():
    assert ".git" in DOCKERIGNORE
    assert ".venv" in DOCKERIGNORE


def test_compose_defines_both_services():
    assert "api:" in COMPOSE
    assert "ui:" in COMPOSE


def test_compose_services_load_env_from_file_not_inline_secrets():
    assert COMPOSE.count("env_file:") == 2
    # No plaintext-looking secret assignment inline in compose.
    assert "ANTHROPIC_API_KEY=sk-" not in COMPOSE


def test_compose_both_services_have_healthchecks():
    assert COMPOSE.count("healthcheck:") == 2


def test_compose_ui_depends_on_api_being_healthy():
    assert "condition: service_healthy" in COMPOSE


def test_env_example_documents_every_new_phase_12_setting():
    for var in (
        "AURA_LLM_TIMEOUT_SECONDS",
        "AURA_MAX_REQUEST_BODY_BYTES",
        "AURA_RATE_LIMIT_REQUESTS",
        "AURA_RATE_LIMIT_WINDOW_SECONDS",
    ):
        assert var in ENV_EXAMPLE


def test_env_example_contains_no_real_looking_secret():
    forbidden_patterns = ["sk-ant-api03-", "lsv2_pt_live", "sk-proj-"]
    for pattern in forbidden_patterns:
        assert pattern not in ENV_EXAMPLE
