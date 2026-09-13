"""Tests for Phase 2 charity schemas (validation, EIN normalization)."""
import pytest
from pydantic import ValidationError

from app.schemas.charity import CharitySearchQuery, normalize_ein


def test_ein_normalization_from_dashed_format():
    assert normalize_ein("53-0196605") == "53-0196605"


def test_ein_normalization_from_plain_digits():
    assert normalize_ein("530196605") == "53-0196605"


def test_ein_normalization_from_noisy_input():
    assert normalize_ein("EIN: 53 019 6605") == "53-0196605"


def test_ein_normalization_rejects_wrong_length():
    with pytest.raises(ValueError):
        normalize_ein("12-345")


def test_query_with_valid_ein():
    query = CharitySearchQuery(ein="53-0196605", original_query="Check EIN 53-0196605")
    assert query.ein == "53-0196605"
    assert query.charity_name is None


def test_query_rejects_malformed_ein():
    with pytest.raises(ValidationError):
        CharitySearchQuery(ein="not-an-ein", original_query="Check EIN not-an-ein")


def test_query_normalizes_state_to_uppercase():
    query = CharitySearchQuery(charity_name="Red Cross", state="dc", original_query="Red Cross in dc")
    assert query.state == "DC"


def test_query_rejects_invalid_state_code():
    with pytest.raises(ValidationError):
        CharitySearchQuery(charity_name="Red Cross", state="ZZ", original_query="Red Cross in ZZ")


def test_query_strips_whitespace_charity_name():
    query = CharitySearchQuery(charity_name="  Red Cross  ", original_query="Red Cross")
    assert query.charity_name == "Red Cross"


def test_query_empty_charity_name_becomes_none():
    query = CharitySearchQuery(charity_name="   ", original_query="something")
    assert query.charity_name is None


def test_query_rejects_empty_original_query():
    with pytest.raises(ValidationError):
        CharitySearchQuery(charity_name="Red Cross", original_query="   ")


def test_query_rejects_excessively_long_original_query():
    with pytest.raises(ValidationError):
        CharitySearchQuery(original_query="x" * 501)


def test_query_rejects_excessively_long_charity_name():
    with pytest.raises(ValidationError):
        CharitySearchQuery(charity_name="x" * 201, original_query="valid query")
