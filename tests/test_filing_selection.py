"""Tests for deterministic filing selection."""
from app.schemas.filing import FilingRecord
from app.services.filing_selection import select_filing


def filing(year, form_type="990", available=True, code=0, filing_id=None) -> FilingRecord:
    return FilingRecord(
        filing_id=filing_id or f"53-0196605-{year}06",
        ein="53-0196605",
        tax_period=f"{year}06",
        filing_year=year,
        form_type=form_type,
        form_type_code=code,
        available=available,
        freshness_status="recent",
        raw_metadata={"totrevenue": 1000} if available else {},
    )


def test_no_filings_at_all():
    result = select_filing([])
    assert result.status == "no_filing"
    assert result.selected_filing is None


def test_single_valid_filing_is_selected():
    f = filing(2023)
    result = select_filing([f])

    assert result.status == "selected"
    assert result.selected_filing.filing_id == f.filing_id
    assert "most recent" in result.selection_reason.lower()


def test_newest_filing_selected_among_multiple():
    f1, f2, f3 = filing(2021), filing(2022), filing(2023)
    result = select_filing([f1, f2, f3])

    assert result.status == "selected"
    assert result.selected_filing.filing_year == 2023


def test_newest_unusable_falls_back_to_older_usable():
    newest_unusable = filing(2024, available=False)
    older_usable = filing(2023, available=True)
    result = select_filing([newest_unusable, older_usable])

    assert result.status == "selected"
    assert result.selected_filing.filing_year == 2023
    assert "2024" in result.selection_reason
    assert "2023" in result.selection_reason


def test_all_filings_unusable():
    result = select_filing([filing(2024, available=False), filing(2023, available=False)])

    assert result.status == "unusable_filing"
    assert result.selected_filing is None
    assert len(result.available_filings) == 2


def test_unsupported_form_type_when_only_unknown_types_are_usable():
    result = select_filing([filing(2023, form_type="unknown", code=99, available=True)])

    assert result.status == "unsupported_form"
    assert result.selected_filing is None


def test_known_form_type_preferred_over_unknown_when_both_usable():
    known = filing(2022, form_type="990", available=True)
    unknown = filing(2023, form_type="unknown", code=99, available=True)
    result = select_filing([known, unknown])

    assert result.status == "selected"
    assert result.selected_filing.form_type == "990"


def test_incomplete_filing_list_with_one_usable_entry():
    result = select_filing([filing(2020, available=True)])
    assert result.status == "selected"


def test_selection_is_deterministic():
    filings = [filing(2019), filing(2023), filing(2021)]
    result_a = select_filing(list(filings))
    result_b = select_filing(list(reversed(filings)))

    assert result_a.selected_filing.filing_year == result_b.selected_filing.filing_year == 2023


def test_selection_reason_is_always_present():
    for filings in ([], [filing(2023)], [filing(2023, available=False)]):
        result = select_filing(filings)
        assert isinstance(result.selection_reason, str) and result.selection_reason
