"""Session-wide pytest fixtures.

The FastAPI `app` singleton (app/main.py) is imported fresh by many test
files across this suite, and Phase 12's `RateLimitMiddleware` keeps its
hit-tracking state on that singleton's `app.state` - so without a reset,
one test file's rapid-fire requests could cause an unrelated, later test
to see a spurious 429. This fixture makes every test start from a clean
rate-limit slate, which is also exactly what a real deployment gets on
each fresh process start.
"""
import pytest


@pytest.fixture(autouse=True)
def _reset_rate_limit_state():
    from app.core.middleware import reset_rate_limit_state
    from app.main import app

    reset_rate_limit_state(app)
    yield
    reset_rate_limit_state(app)
