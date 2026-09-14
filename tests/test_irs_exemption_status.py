"""Tests for the IRS tax-exemption/deductibility status decoder
(app/services/irs_exemption_status.py).

Every expected code->meaning mapping asserted here was read directly
from the IRS's own published documentation (Publication 5926 and the
EO BMF extract information sheet) during this feature's implementation -
see that module's docstring. These tests exist to catch a REGRESSION
in the transcription (e.g. an accidental swap of two codes), not to
re-derive the IRS's own definitions.
"""
from app.services.irs_exemption_status import decode_exemption_status


def test_no_relevant_codes_present_returns_none():
    """A `/search.json`-shaped raw object (no exemption codes at all)
    must produce `None`, never a fabricated 'unknown' object."""
    assert decode_exemption_status({"name": "Some Org", "ein": "12-3456789"}) is None


def test_real_red_cross_values_decode_correctly():
    """Exact real values fetched live from ProPublica's
    /organizations/530196605.json this session."""
    raw = {
        "deductibility_code": 1, "foundation_code": 15,
        "exempt_organization_status_code": 1, "ruling_date": "1938-12-01",
    }
    result = decode_exemption_status(raw)
    assert result.deductibility_code == "1"
    assert result.deductibility_status == "Contributions are deductible."
    assert result.foundation_code == "15"
    assert "governmental unit or the general public" in result.foundation_status
    assert result.is_private_foundation is False
    assert result.exempt_organization_status_code == "01"
    assert result.exempt_organization_status == "Unconditional Exemption."
    assert result.ruling_date == "1938-12-01"


def test_deductibility_code_2_means_not_deductible():
    result = decode_exemption_status({"deductibility_code": 2})
    assert result.deductibility_status == "Contributions are not deductible."


def test_deductibility_code_4_means_deductible_by_treaty():
    result = decode_exemption_status({"deductibility_code": 4})
    assert "treaty" in result.deductibility_status.lower()


def test_deductibility_code_is_never_zero_padded():
    """Regression guard for the exact bug caught during this feature's
    own implementation: deductibility codes are single-digit per the IRS
    documentation ('1', not '01') - zero-padding them silently breaks
    every lookup."""
    result = decode_exemption_status({"deductibility_code": 1})
    assert result.deductibility_code == "1"
    assert result.deductibility_code != "01"


def test_private_foundation_codes_set_is_private_foundation_true():
    for code in (2, 3, 4):
        result = decode_exemption_status({"foundation_code": code})
        assert result.is_private_foundation is True, f"code {code} should be a private foundation"


def test_public_charity_codes_set_is_private_foundation_false():
    for code in (0, 10, 11, 15, 16, 17, 18, 21, 22, 23, 24):
        result = decode_exemption_status({"foundation_code": code})
        assert result.is_private_foundation is False, f"code {code} should be a public charity"


def test_foundation_code_09_suspense_is_neither_private_nor_public():
    result = decode_exemption_status({"foundation_code": 9})
    assert result.is_private_foundation is None
    assert "suspense" in result.foundation_status.lower()


def test_eo_status_01_is_unconditional_exemption():
    result = decode_exemption_status({"exempt_organization_status_code": 1})
    assert result.exempt_organization_status == "Unconditional Exemption."


def test_eo_status_25_is_terminating_private_foundation_status():
    result = decode_exemption_status({"exempt_organization_status_code": 25})
    assert "terminating" in result.exempt_organization_status.lower()


def test_unrecognized_code_is_never_guessed():
    """A code outside the verified table must say so explicitly, never
    invent a plausible-sounding meaning - the same 'never invent a fact'
    discipline this project applies to financial metrics."""
    result = decode_exemption_status({"foundation_code": 99})
    assert "not independently decoded" in result.foundation_status
    assert result.is_private_foundation is None


def test_ruling_date_yyyymm_is_formatted():
    result = decode_exemption_status({"deductibility_code": 1, "ruling_date": "202301"})
    assert result.ruling_date == "2023-01"


def test_ruling_date_already_formatted_passes_through_unchanged():
    """ProPublica's live API returns an already-formatted date
    ('1938-12-01'), not the raw IRS YYYYMM - both shapes must work."""
    result = decode_exemption_status({"deductibility_code": 1, "ruling_date": "1938-12-01"})
    assert result.ruling_date == "1938-12-01"


def test_missing_ruling_date_is_none():
    result = decode_exemption_status({"deductibility_code": 1})
    assert result.ruling_date is None


def test_result_is_json_serializable():
    import json

    result = decode_exemption_status({"deductibility_code": 1, "foundation_code": 15})
    json.dumps(result.model_dump())  # must not raise
