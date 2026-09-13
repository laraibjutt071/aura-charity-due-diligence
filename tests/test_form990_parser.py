"""Tests for deterministic Form 990/990-EZ/990-PF financial extraction.

Fixtures below are trimmed, realistic reproductions of actual ProPublica
API responses (American Red Cross Form 990, a Little League chapter's
Form 990-EZ, and the Gates Foundation Trust's Form 990-PF), captured
live while building this parser - not synthesized from memory.
"""
import pytest

from app.core.errors import FilingParseError
from app.schemas.filing import FilingRecord
from app.services.form990_parser import parse_financial_evidence


def make_filing(form_type, form_type_code, raw_metadata, available=True) -> FilingRecord:
    return FilingRecord(
        filing_id="test-filing-id",
        ein="53-0196605",
        tax_period="202306",
        filing_year=2023,
        form_type=form_type,
        form_type_code=form_type_code,
        document_url="https://projects.propublica.org/nonprofits/download-filing?path=example.pdf",
        available=available,
        freshness_status="recent",
        raw_metadata=raw_metadata,
    )


# Real Form 990 fields (American Red Cross, tax year 2023).
FORM_990_RAW = {
    "totrevenue": 3217077611,
    "totfuncexpns": 2971106889,
    "totassetsend": 4028321133,
    "totliabend": 1008326202,
    "totnetassetend": 3019994931,
    "totcntrbgfts": 919126379,
    "compnsatncurrofcr": 5947262,
    "othrsalwages": 1182370329,
    "ein": 530196605,
}

# Real Form 990-EZ fields (a Little League chapter, tax year 2023).
FORM_990EZ_RAW = {
    "totrevenue": 135525,
    "totfuncexpns": 114097,
    "totassetsend": 59239,
    "totliabend": 0,
    "totnetassetsend": 59239,
    "totcntrbs": 24200,
    "ein": 760415775,
}

# Real Form 990-PF fields (Gates Foundation Trust, tax year 2023).
FORM_990PF_RAW = {
    "totrevenue": 6534759844,
    "totfuncexpns": 8285346420,
    "totassetsend": 75530745576,
    "totliabend": 304899517,
    "grscontrgifts": 3969045164,
    "contrpdpbks": 7751200000,
    "compofficers": 0,
    "tfundnworth": 75225846059,
    "ein": 911663695,
}


def test_form_990_maps_core_fields():
    filing = make_filing("990", 0, FORM_990_RAW)
    evidence = parse_financial_evidence(filing)

    assert evidence.total_revenue == 3217077611
    assert evidence.total_expenses == 2971106889
    assert evidence.total_assets == 4028321133
    assert evidence.total_liabilities == 1008326202
    assert evidence.net_assets == 3019994931
    assert evidence.contributions == 919126379


def test_form_990_leaves_unavailable_breakdown_fields_null_not_zero():
    filing = make_filing("990", 0, FORM_990_RAW)
    evidence = parse_financial_evidence(filing)

    assert evidence.program_service_expenses is None
    assert evidence.management_general_expenses is None
    assert evidence.fundraising_expenses is None
    assert evidence.grants_received is None
    assert evidence.grants_paid is None
    assert "program_service_expenses" in evidence.fields_missing
    assert "management_general_expenses" in evidence.fields_missing


def test_form_990ez_uses_its_own_net_assets_key():
    # 990-EZ reports net assets under a differently-named raw field than
    # Form 990 (`totnetassetsend` vs `totnetassetend`) - this is the exact
    # real-world divergence the parser must not conflate.
    filing = make_filing("990-EZ", 1, FORM_990EZ_RAW)
    evidence = parse_financial_evidence(filing)

    assert evidence.total_revenue == 135525
    assert evidence.net_assets == 59239
    assert evidence.contributions == 24200


def test_form_990ez_has_no_breakdown_or_compensation_fields():
    filing = make_filing("990-EZ", 1, FORM_990EZ_RAW)
    evidence = parse_financial_evidence(filing)

    assert evidence.program_service_expenses is None
    assert evidence.salaries_compensation is None
    assert evidence.grants_paid is None


def test_form_990pf_maps_grants_paid_from_contributions_paid_per_books():
    filing = make_filing("990-PF", 2, FORM_990PF_RAW)
    evidence = parse_financial_evidence(filing)

    assert evidence.total_revenue == 6534759844
    assert evidence.grants_paid == 7751200000
    assert evidence.contributions == 3969045164


def test_form_990pf_net_assets_intentionally_not_mapped():
    # 990-PF reports "total fund/net worth" under different foundation
    # accounting rules - not the same concept as Form 990's net assets, so
    # it must stay unavailable rather than being silently substituted.
    filing = make_filing("990-PF", 2, FORM_990PF_RAW)
    evidence = parse_financial_evidence(filing)

    assert evidence.net_assets is None
    assert "net_assets" in evidence.fields_missing
    assert any("net worth" in note for note in evidence.notes)


def test_form_990pf_zero_officer_compensation_is_reported_not_missing():
    # compofficers=0 is a real reported zero (the foundation pays its
    # officers nothing) - must NOT be treated as missing data.
    filing = make_filing("990-PF", 2, FORM_990PF_RAW)
    evidence = parse_financial_evidence(filing)

    assert evidence.salaries_compensation == 0
    assert "salaries_compensation" in evidence.fields_available


def test_unknown_form_type_still_extracts_core_fields():
    filing = make_filing("unknown", 99, FORM_990_RAW)
    evidence = parse_financial_evidence(filing)

    assert evidence.total_revenue == 3217077611
    assert evidence.contributions is None  # not mapped for unknown form types


def test_string_numeric_values_are_coerced():
    filing = make_filing("990", 0, {**FORM_990_RAW, "totrevenue": "3217077611"})
    evidence = parse_financial_evidence(filing)

    assert evidence.total_revenue == 3217077611
    assert isinstance(evidence.total_revenue, int)


def test_unparseable_string_value_becomes_none_not_a_crash():
    filing = make_filing("990", 0, {**FORM_990_RAW, "totrevenue": "not a number"})
    evidence = parse_financial_evidence(filing)

    assert evidence.total_revenue is None
    assert "total_revenue" in evidence.fields_missing


def test_evidence_is_traceable_to_source():
    filing = make_filing("990", 0, FORM_990_RAW)
    evidence = parse_financial_evidence(filing)

    assert evidence.filing_id == filing.filing_id
    assert evidence.ein == filing.ein
    assert evidence.source == "ProPublica Nonprofit Explorer"
    assert evidence.source_url == filing.document_url
    assert evidence.extraction_method == "structured_filing"


def test_parsing_unavailable_filing_raises_parse_error():
    filing = make_filing("990", 0, FORM_990_RAW, available=False)
    with pytest.raises(FilingParseError):
        parse_financial_evidence(filing)
