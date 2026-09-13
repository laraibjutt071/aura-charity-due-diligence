"""Shared helper for extracting a JSON object from a Claude text response.

Used by every agent that asks Claude for strict JSON output (the intake
agent since Phase 2, the evidence critic since Phase 6) rather than each
reimplementing the same markdown-fence-stripping/brace-finding logic.
"""
import json


def extract_json_object(text: str) -> dict:
    """Parse the first JSON object found in `text`.

    Tolerates a leading/trailing markdown code fence, since models
    sometimes wrap JSON in ```json ... ``` despite being asked not to.
    Raises ValueError if no JSON object can be located, and
    json.JSONDecodeError if what's found isn't valid JSON.
    """
    stripped = text.strip()
    stripped = _strip_code_fence(stripped)
    start = stripped.find("{")
    end = stripped.rfind("}")
    if start == -1 or end == -1 or end < start:
        raise ValueError("no JSON object found in model response")
    return json.loads(stripped[start : end + 1])


def _strip_code_fence(text: str) -> str:
    import re

    text = re.sub(r"^```(?:json)?", "", text).strip()
    text = re.sub(r"```$", "", text).strip()
    return text
