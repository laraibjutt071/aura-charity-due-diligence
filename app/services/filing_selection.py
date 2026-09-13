"""Deterministic Form 990 filing selection for Phase 3.

Given every filing ProPublica has on record for an organization, decide
which one (if any) AURA should use as its financial evidence source - and
always record *why*. No LLM involved; this is pure, auditable Python.
"""
from app.schemas.filing import FilingRecord, FilingSelectionResult


def select_filing(filings: list[FilingRecord]) -> FilingSelectionResult:
    """Select the best usable filing, preferring recency among usable filings.

    Order of preference:
      1. No filings at all -> `no_filing`.
      2. Filings exist but none have structured financial data
         (`available=True`) -> `unusable_filing`.
      3. Usable filings exist but none have a recognized Form 990 variant
         (990 / 990-EZ / 990-PF) -> `unsupported_form`.
      4. Otherwise, the most recent usable, recognized-form filing is
         selected. If a *newer* filing exists but isn't usable yet (e.g.
         ProPublica hasn't processed this year's filing), that fact is
         recorded in the selection reason rather than silently ignored.
    """
    if not filings:
        return FilingSelectionResult(
            status="no_filing",
            available_filings=[],
            selection_reason="No filings were found on record for this organization.",
        )

    sorted_filings = sorted(
        filings, key=lambda f: (f.filing_year or -1, f.tax_period or ""), reverse=True
    )
    newest = sorted_filings[0]

    usable = [f for f in sorted_filings if f.available]
    if not usable:
        return FilingSelectionResult(
            status="unusable_filing",
            available_filings=sorted_filings,
            selection_reason=(
                f"{len(sorted_filings)} filing(s) are on record, but none have structured "
                "financial data available from the source yet."
            ),
        )

    known_type_usable = [f for f in usable if f.form_type != "unknown"]
    if not known_type_usable:
        return FilingSelectionResult(
            status="unsupported_form",
            available_filings=sorted_filings,
            selection_reason=(
                "Usable filing data exists, but AURA could not determine a supported "
                "Form 990 variant (990 / 990-EZ / 990-PF) for it."
            ),
        )

    selected = known_type_usable[0]

    if selected.filing_id == newest.filing_id:
        reason = (
            f"Selected the most recent usable Form {selected.form_type} filing "
            f"(tax year {selected.filing_year}) for the verified EIN."
        )
    else:
        reason = (
            f"The most recent filing on record (tax year {newest.filing_year}) has no "
            "structured financial data available yet; selected the next most recent "
            f"usable Form {selected.form_type} filing instead (tax year {selected.filing_year})."
        )

    return FilingSelectionResult(
        status="selected",
        selected_filing=selected,
        available_filings=sorted_filings,
        selection_reason=reason,
    )
