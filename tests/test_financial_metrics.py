"""Tests for the deterministic Phase 4 financial metrics calculator.

All inputs are real, verified field values from Phase 3 (see
test_form990_parser.py) - this suite confirms that missing inputs produce
`not_calculable`, never a fabricated value or a silent 0.
"""
from app.schemas.filing import FilingRecord, FinancialEvidence
from app.services.financial_metrics import compute_financial_metrics

# Matches the real American Red Cross Form 990 evidence Phase 3 produces:
# core figures available, program/management/fundraising breakdown and
# grants are not (verified against the live API in Phase 3).
FULL_CORE_EVIDENCE = FinancialEvidence(
    filing_id="53-0196605-202306",
    ein="53-0196605",
    tax_year=2023,
    form_type="990",
    total_revenue=3217077611,
    total_expenses=2971106889,
    total_assets=4028321133,
    total_liabilities=1008326202,
    net_assets=3019994931,
    contributions=919126379,
    fields_available=["total_revenue", "total_expenses", "total_assets", "total_liabilities", "net_assets", "contributions"],
    fields_missing=["program_service_expenses", "management_general_expenses", "fundraising_expenses", "grants_received", "grants_paid", "salaries_compensation"],
)

EMPTY_EVIDENCE = FinancialEvidence(filing_id="x-1", ein="00-0000000", tax_year=2023, form_type="990")


def metric(result, key):
    return next(m for m in result.metrics if m.metric == key)


def test_revenue_expense_ratio_is_calculated_from_core_fields():
    result = compute_financial_metrics(FULL_CORE_EVIDENCE)
    m = metric(result, "revenue_expense_ratio")

    assert m.calculation_status == "calculated"
    assert m.value == round(3217077611 / 2971106889, 2)
    assert m.unit == "ratio"
    assert m.input_fields == ["total_revenue", "total_expenses"]


def test_net_surplus_deficit_is_calculated():
    result = compute_financial_metrics(FULL_CORE_EVIDENCE)
    m = metric(result, "net_surplus_deficit")

    assert m.calculation_status == "calculated"
    assert m.value == float(3217077611 - 2971106889)
    assert m.unit == "usd"


def test_asset_liability_ratio_is_calculated():
    result = compute_financial_metrics(FULL_CORE_EVIDENCE)
    m = metric(result, "asset_liability_ratio")

    assert m.calculation_status == "calculated"
    assert m.value == round(4028321133 / 1008326202, 2)


def test_program_expense_ratio_not_calculable_when_source_lacks_breakdown():
    # This is the headline Phase 4 rule: ProPublica's structured API never
    # reports this field for any form type (verified in Phase 3), so this
    # must ALWAYS come back not_calculable for real data, never a fake %.
    result = compute_financial_metrics(FULL_CORE_EVIDENCE)
    m = metric(result, "program_expense_ratio")

    assert m.calculation_status == "not_calculable"
    assert m.value is None
    assert "program_service_expenses" in m.calculation_reason


def test_management_general_ratio_not_calculable():
    result = compute_financial_metrics(FULL_CORE_EVIDENCE)
    m = metric(result, "management_general_ratio")

    assert m.calculation_status == "not_calculable"
    assert m.value is None


def test_fundraising_expense_ratio_not_calculable():
    result = compute_financial_metrics(FULL_CORE_EVIDENCE)
    m = metric(result, "fundraising_expense_ratio")

    assert m.calculation_status == "not_calculable"


def test_fundraising_cost_per_dollar_raised_not_calculable_without_fundraising_expenses():
    result = compute_financial_metrics(FULL_CORE_EVIDENCE)
    m = metric(result, "fundraising_cost_per_dollar_raised")

    assert m.calculation_status == "not_calculable"
    assert "fundraising_expenses" in m.calculation_reason


def test_grants_paid_ratio_calculable_when_grants_paid_present():
    # Realistic for a Form 990-PF filer (see test_form990_parser.py).
    evidence = FinancialEvidence(
        filing_id="911663695-202312", ein="91-1663695", tax_year=2023, form_type="990-PF",
        total_expenses=8285346420, grants_paid=7751200000,
        fields_available=["total_expenses", "grants_paid"], fields_missing=[],
    )
    result = compute_financial_metrics(evidence)
    m = metric(result, "grants_paid_ratio")

    assert m.calculation_status == "calculated"
    assert m.value == round(7751200000 / 8285346420 * 100, 2)
    assert m.unit == "percent"


def test_grants_paid_ratio_not_calculable_when_missing():
    result = compute_financial_metrics(FULL_CORE_EVIDENCE)
    m = metric(result, "grants_paid_ratio")
    assert m.calculation_status == "not_calculable"


def test_division_by_zero_liabilities_is_not_calculable_not_infinity():
    evidence = FinancialEvidence(
        filing_id="x-1", ein="00-0000000", tax_year=2023, form_type="990-PF",
        total_assets=75530745576, total_liabilities=0,
    )
    result = compute_financial_metrics(evidence)
    m = metric(result, "asset_liability_ratio")

    assert m.calculation_status == "not_calculable"
    assert m.value is None
    assert "zero" in m.calculation_reason.lower()


def test_zero_numerator_is_a_valid_calculated_value_not_missing():
    # grants_paid=0 is a real reported zero (an org that paid no grants),
    # not a missing field - the ratio must calculate to exactly 0, not
    # be reported as not_calculable.
    evidence = FinancialEvidence(
        filing_id="x-1", ein="00-0000000", tax_year=2023, form_type="990-PF",
        total_expenses=1000000, grants_paid=0,
    )
    result = compute_financial_metrics(evidence)
    m = metric(result, "grants_paid_ratio")

    assert m.calculation_status == "calculated"
    assert m.value == 0.0


def test_completely_empty_evidence_yields_unavailable_status():
    result = compute_financial_metrics(EMPTY_EVIDENCE)

    assert result.metrics_status == "unavailable"
    assert all(m.calculation_status == "not_calculable" for m in result.metrics)


def test_full_core_evidence_yields_partial_status():
    result = compute_financial_metrics(FULL_CORE_EVIDENCE)
    assert result.metrics_status == "partial"


def test_every_metric_is_traceable_to_a_formula_and_fields():
    result = compute_financial_metrics(FULL_CORE_EVIDENCE)
    for m in result.metrics:
        assert m.formula
        assert m.input_fields
        assert m.source == FULL_CORE_EVIDENCE.source


def test_filing_freshness_is_passed_through_from_filing_record():
    filing = FilingRecord(
        filing_id="53-0196605-202306", ein="53-0196605", filing_year=2023,
        form_type="990", available=True, freshness_status="recent",
    )
    result = compute_financial_metrics(FULL_CORE_EVIDENCE, filing)

    assert result.filing_freshness == "recent"
    assert result.tax_year == 2023


def test_filing_freshness_defaults_to_unknown_without_filing_record():
    result = compute_financial_metrics(FULL_CORE_EVIDENCE)
    assert result.filing_freshness == "unknown"


def test_metrics_never_include_a_health_judgment_field():
    # Structural guard against scope creep into Phase 5+ territory.
    result = compute_financial_metrics(FULL_CORE_EVIDENCE)
    dumped = result.model_dump()
    forbidden_keys = {"health_score", "grade", "rating", "recommendation", "verdict"}
    assert forbidden_keys.isdisjoint(dumped.keys())
    for m in result.metrics:
        assert forbidden_keys.isdisjoint(m.model_dump().keys())
