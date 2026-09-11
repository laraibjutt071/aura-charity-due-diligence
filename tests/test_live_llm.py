"""Optional live Anthropic connectivity test.

This test makes a REAL API call and consumes a small number of tokens. It
is skipped unless RUN_LIVE_LLM_TEST=true is set, so the normal test suite
never touches the network or spends API credits.
"""
import os

import pytest

from app.core.config import get_settings
from app.llm.anthropic_provider import AnthropicProvider

RUN_LIVE = os.getenv("RUN_LIVE_LLM_TEST", "false").lower() == "true"


@pytest.mark.live_llm
@pytest.mark.skipif(not RUN_LIVE, reason="RUN_LIVE_LLM_TEST is not enabled")
def test_live_claude_connectivity():
    settings = get_settings()
    provider = AnthropicProvider(settings)

    status = provider.check_connection()

    assert status.reachable is True
