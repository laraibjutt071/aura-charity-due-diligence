"""Phase 2 intake agent: natural language -> structured CharitySearchQuery.

Uses the existing Anthropic Claude provider (app.llm.provider.LLMProvider)
for fuzzy extraction of charity_name/state from free text. EIN extraction
is handled deterministically with a regex rather than trusted to the
model, per the project rule that a valid EIN must never be altered or
misread - Claude is good at names and locations, not perfect digit
transcription.
"""
import json
import re

from pydantic import ValidationError

from app.core.errors import IntakeParsingError, IntakeValidationError
from app.core.logging import get_logger
from app.llm.provider import LLMProvider
from app.schemas.charity import CharitySearchQuery, normalize_ein

logger = get_logger("agents.intake")

_EIN_PATTERN = re.compile(r"(?<!\d)(\d{2}-?\d{7})(?!\d)")

_SYSTEM_PROMPT = """You extract structured search parameters from a user's \
question about a US charity/nonprofit, for looking it up in a nonprofit \
registry.

Respond with ONLY a single compact JSON object - no prose, no markdown \
code fences, no explanation - with exactly these keys:
  "charity_name": the organization's name as a string, or null if none is given
  "state": the two-letter US state postal code (e.g. "CA", "DC") the user \
mentions for the organization's location, or null if none is given
  "ein": the organization's EIN if the user gave one, or null otherwise

If the user only gives an EIN and no name, set charity_name to null.
Do not invent a name, state, or EIN that was not present in the request."""

_MAX_QUERY_LENGTH = 500


def _extract_ein(raw_query: str) -> str | None:
    match = _EIN_PATTERN.search(raw_query)
    if not match:
        return None
    try:
        return normalize_ein(match.group(1))
    except ValueError:
        return None


def _extract_json_object(text: str) -> dict:
    stripped = text.strip()
    stripped = re.sub(r"^```(?:json)?", "", stripped).strip()
    stripped = re.sub(r"```$", "", stripped).strip()
    start = stripped.find("{")
    end = stripped.rfind("}")
    if start == -1 or end == -1 or end < start:
        raise ValueError("no JSON object found in model response")
    return json.loads(stripped[start : end + 1])


def parse_charity_query(raw_query: str, provider: LLMProvider) -> CharitySearchQuery:
    """Convert a raw user query into a validated CharitySearchQuery.

    Raises IntakeValidationError for bad input (empty/too long/invalid
    field values) and IntakeParsingError if Claude's response cannot be
    understood as structured data.
    """
    cleaned = (raw_query or "").strip()
    if not cleaned:
        raise IntakeValidationError("Please enter a charity name or EIN.")
    if len(cleaned) > _MAX_QUERY_LENGTH:
        raise IntakeValidationError(
            f"Request is too long (max {_MAX_QUERY_LENGTH} characters)."
        )

    regex_ein = _extract_ein(cleaned)

    logger.info("Intake: sending query to Claude for structured extraction")
    try:
        response = provider.invoke(cleaned, system=_SYSTEM_PROMPT)
        extracted = _extract_json_object(response.text)
    except (ValueError, json.JSONDecodeError) as exc:
        logger.error("Intake: failed to parse Claude response as JSON")
        raise IntakeParsingError(log_detail=str(exc)) from exc

    charity_name = extracted.get("charity_name")
    state = extracted.get("state")
    # The regex-extracted EIN always wins - it is deterministic and cannot
    # be misread the way a model transcribing digits could.
    ein = regex_ein or extracted.get("ein")

    try:
        return CharitySearchQuery(
            charity_name=charity_name,
            state=state,
            ein=ein,
            original_query=cleaned,
        )
    except ValidationError as exc:
        logger.info("Intake: structured query failed validation")
        raise IntakeValidationError(log_detail=str(exc)) from exc
