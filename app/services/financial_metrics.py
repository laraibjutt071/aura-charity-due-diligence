"""Deterministic financial ratio/metric calculation for Phase 4.

Pure arithmetic over Phase 3's FinancialEvidence - no LLM, no network, no
invented formulas. Every metric is defined once, explicitly, with its
exact formula and the evidence fields it reads, so AURA can always answer
"where did this number come from?" A metric is `not_calculable` whenever
any required input is `None` (the source filing didn't report it) or
would require dividing by a reported zero - it is never silently
defaulted to 0 or skipped without explanation.

Per Phase 3's verified findings, ProPublica's structured extract does not
expose program/management/fundraising expense figures for ANY Form 990
variant. The three metrics that depend on those fields will therefore
correctly report `not_calculable` for virtually every filing processed
through this pipeline today - this is an honest, documented consequence
of the real data source, not a Phase 4 defect.
"""
from typing import Optional

from app.schemas.filing import FilingRecord, FinancialEvidence
from app.schemas.metrics import FinancialMetric, FinancialMetricsResult


def _percent_ratio(
    key: str,
    label: str,
    formula: str,
    numerator_field: str,
    numerator: Optional[int],
    denominator_field: str,
    denominator: Optional[int],
    *,
    source: str,
) -> FinancialMetric:
    return _ratio(key, label, formula, numerator_field, numerator, denominator_field, denominator, unit="percent", scale=100, source=source)


def _ratio(
    key: str,
    label: str,
    formula: str,
    numerator_field: str,
    numerator: Optional[int],
    denominator_field: str,
    denominator: Optional[int],
    *,
    unit: str,
    source: str,
    scale: float = 1,
) -> FinancialMetric:
    input_fields = [numerator_field, denominator_field]

    if numerator is None or denominator is None:
        missing = [
            field for field, value in ((numerator_field, numerator), (denominator_field, denominator))
            if value is None
        ]
        return FinancialMetric(
            metric=key, label=label, unit=unit, formula=formula, input_fields=input_fields,
            calculation_status="not_calculable",
            calculation_reason=f"Missing required field(s) in the source filing: {', '.join(missing)}.",
            source=source,
        )

    if denominator == 0:
        return FinancialMetric(
            metric=key, label=label, unit=unit, formula=formula, input_fields=input_fields,
            calculation_status="not_calculable",
            calculation_reason=f"Cannot divide by zero ({denominator_field} was reported as $0).",
            source=source,
        )

    value = round((numerator / denominator) * scale, 2)
    return FinancialMetric(
        metric=key, label=label, value=value, unit=unit, formula=formula,
        input_fields=input_fields, calculation_status="calculated", source=source,
    )


def _difference(
    key: str,
    label: str,
    formula: str,
    minuend_field: str,
    minuend: Optional[int],
    subtrahend_field: str,
    subtrahend: Optional[int],
    *,
    source: str,
) -> FinancialMetric:
    input_fields = [minuend_field, subtrahend_field]

    if minuend is None or subtrahend is None:
        missing = [
            field for field, value in ((minuend_field, minuend), (subtrahend_field, subtrahend))
            if value is None
        ]
        return FinancialMetric(
            metric=key, label=label, unit="usd", formula=formula, input_fields=input_fields,
            calculation_status="not_calculable",
            calculation_reason=f"Missing required field(s) in the source filing: {', '.join(missing)}.",
            source=source,
        )

    return FinancialMetric(
        metric=key, label=label, value=float(minuend - subtrahend), unit="usd", formula=formula,
        input_fields=input_fields, calculation_status="calculated", source=source,
    )


def compute_financial_metrics(
    evidence: FinancialEvidence, filing: Optional[FilingRecord] = None
) -> FinancialMetricsResult:
    """Compute every Phase 4 metric from one filing's financial evidence.

    `filing` is optional and used only to pass through its factual
    freshness_status (a fact Phase 3 already computed) - Phase 4 never
    recomputes or reinterprets it.
    """
    source = evidence.source

    metrics = [
        _percent_ratio(
            "program_expense_ratio", "Program Expense Ratio",
            "program_service_expenses / total_expenses × 100",
            "program_service_expenses", evidence.program_service_expenses,
            "total_expenses", evidence.total_expenses, source=source,
        ),
        _percent_ratio(
            "management_general_ratio", "Management & General Ratio",
            "management_general_expenses / total_expenses × 100",
            "management_general_expenses", evidence.management_general_expenses,
            "total_expenses", evidence.total_expenses, source=source,
        ),
        _percent_ratio(
            "fundraising_expense_ratio", "Fundraising Expense Ratio",
            "fundraising_expenses / total_expenses × 100",
            "fundraising_expenses", evidence.fundraising_expenses,
            "total_expenses", evidence.total_expenses, source=source,
        ),
        _ratio(
            "fundraising_cost_per_dollar_raised", "Fundraising Cost per Dollar Raised",
            "fundraising_expenses / contributions",
            "fundraising_expenses", evidence.fundraising_expenses,
            "contributions", evidence.contributions, unit="ratio", source=source,
        ),
        _ratio(
            "revenue_expense_ratio", "Revenue to Expense Ratio",
            "total_revenue / total_expenses",
            "total_revenue", evidence.total_revenue,
            "total_expenses", evidence.total_expenses, unit="ratio", source=source,
        ),
        _difference(
            "net_surplus_deficit", "Net Surplus / Deficit",
            "total_revenue - total_expenses",
            "total_revenue", evidence.total_revenue,
            "total_expenses", evidence.total_expenses, source=source,
        ),
        _ratio(
            "asset_liability_ratio", "Asset to Liability Ratio",
            "total_assets / total_liabilities",
            "total_assets", evidence.total_assets,
            "total_liabilities", evidence.total_liabilities, unit="ratio", source=source,
        ),
        _percent_ratio(
            "grants_paid_ratio", "Grants Paid Ratio",
            "grants_paid / total_expenses × 100",
            "grants_paid", evidence.grants_paid,
            "total_expenses", evidence.total_expenses, source=source,
        ),
    ]

    calculated_count = sum(1 for m in metrics if m.calculation_status == "calculated")
    if calculated_count == len(metrics):
        metrics_status = "calculated"
    elif calculated_count == 0:
        metrics_status = "unavailable"
    else:
        metrics_status = "partial"

    return FinancialMetricsResult(
        filing_id=evidence.filing_id,
        ein=evidence.ein,
        tax_year=evidence.tax_year,
        filing_freshness=filing.freshness_status if filing else "unknown",
        metrics=metrics,
        metrics_status=metrics_status,
        source=source,
    )
