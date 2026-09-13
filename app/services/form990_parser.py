"""Deterministic Form 990 / 990-EZ / 990-PF financial field extraction.

Every mapping below was verified against real, live ProPublica API
responses before being written (a Form 990 filer, a Form 990-EZ filer, and
a Form 990-PF filer were each fetched and inspected) - not assumed from
training data or from the generic Form 990 structure. The three form
variants genuinely expose different fields under different names; this
module never pretends one form type reports something it doesn't.

No ratio, score, or judgment is computed here - only raw figures, or an
explicit `None` plus a note explaining why a figure isn't available.
"""
from typing import Optional

from app.core.errors import FilingParseError
from app.core.logging import get_logger
from app.schemas.filing import FilingRecord, FinancialEvidence

logger = get_logger("services.form990_parser")

# Target FinancialEvidence field -> raw ProPublica field name, per form type.
# A target field absent from a form's map means: this form does not report
# that figure as a single structured value in the source's extract.
_FIELD_MAP_990 = {
    "total_revenue": "totrevenue",
    "total_expenses": "totfuncexpns",
    "total_assets": "totassetsend",
    "total_liabilities": "totliabend",
    "net_assets": "totnetassetend",
    "contributions": "totcntrbgfts",
}

_FIELD_MAP_990EZ = {
    "total_revenue": "totrevenue",
    "total_expenses": "totfuncexpns",
    "total_assets": "totassetsend",
    "total_liabilities": "totliabend",
    "net_assets": "totnetassetsend",  # Note: different raw key than Form 990.
    "contributions": "totcntrbs",
}

_FIELD_MAP_990PF = {
    "total_revenue": "totrevenue",
    "total_expenses": "totfuncexpns",
    "total_assets": "totassetsend",
    "total_liabilities": "totliabend",
    "contributions": "grscontrgifts",
    "grants_paid": "contrpdpbks",
    "salaries_compensation": "compofficers",
    # net_assets intentionally NOT mapped - see note below.
}

_FIELD_MAP_UNKNOWN = {
    "total_revenue": "totrevenue",
    "total_expenses": "totfuncexpns",
    "total_assets": "totassetsend",
    "total_liabilities": "totliabend",
}

_FIELD_MAPS = {
    "990": _FIELD_MAP_990,
    "990-EZ": _FIELD_MAP_990EZ,
    "990-PF": _FIELD_MAP_990PF,
    "unknown": _FIELD_MAP_UNKNOWN,
}

_ALL_TARGET_FIELDS = [
    "total_revenue",
    "total_expenses",
    "program_service_expenses",
    "management_general_expenses",
    "fundraising_expenses",
    "total_assets",
    "total_liabilities",
    "net_assets",
    "contributions",
    "grants_received",
    "grants_paid",
    "salaries_compensation",
]

_NOTES_BY_FORM_TYPE = {
    "990": [
        "The source's structured extract does not break total functional expenses into "
        "program/management/fundraising categories for Form 990 - only the combined total "
        "is available without parsing the filing document itself.",
        "Grants received/paid and total salaries & compensation are not exposed as single "
        "structured figures for Form 990.",
    ],
    "990-EZ": [
        "Form 990-EZ does not report a program/management/fundraising expense breakdown.",
        "Form 990-EZ does not report grants paid, grants received, or total salaries & "
        "compensation as separate structured figures.",
    ],
    "990-PF": [
        "Form 990-PF does not report a program/management/fundraising expense breakdown "
        "in the structured extract.",
        "Form 990-PF does not separately report grants received - contributions and grants "
        "received are combined into a single reported figure.",
        "'net_assets' is intentionally left unavailable for Form 990-PF: private foundations "
        "report a 'total fund/net worth' figure under different foundation accounting rules, "
        "which is not the same reported concept as net assets on Form 990 / 990-EZ.",
    ],
    "unknown": [
        "The filing's Form 990 variant could not be determined, so only the universally "
        "reported top-line figures (revenue, expenses, assets, liabilities) were extracted.",
    ],
}


def _normalize_amount(raw_value) -> Optional[int]:
    """Coerce a raw filing value to a whole-dollar int, or None if unusable.

    Never raises - an unparseable value is simply treated as not reported,
    consistent with "missing means null, never guessed."
    """
    if raw_value is None or isinstance(raw_value, bool):
        return None
    if isinstance(raw_value, (int, float)):
        return int(raw_value)
    if isinstance(raw_value, str):
        stripped = raw_value.strip()
        if not stripped:
            return None
        try:
            return int(float(stripped))
        except ValueError:
            return None
    return None


def parse_financial_evidence(filing: FilingRecord) -> FinancialEvidence:
    """Extract normalized, source-traceable financial facts from one filing.

    Raises FilingParseError if called on a filing with no structured data
    (`available=False`) - there is nothing to parse in that case, and
    callers should not attempt it (filing_selection never selects such a
    filing for evidence extraction).
    """
    if not filing.available:
        raise FilingParseError(
            log_detail=f"attempted to parse filing {filing.filing_id} with available=False"
        )

    field_map = _FIELD_MAPS.get(filing.form_type, _FIELD_MAP_UNKNOWN)
    raw = filing.raw_metadata

    values: dict[str, Optional[int]] = {}
    fields_available: list[str] = []
    fields_missing: list[str] = []

    for target_field in _ALL_TARGET_FIELDS:
        source_key = field_map.get(target_field)
        raw_value = raw.get(source_key) if source_key else None
        normalized = _normalize_amount(raw_value)
        values[target_field] = normalized
        (fields_available if normalized is not None else fields_missing).append(target_field)

    logger.info(
        "Parsed filing %s (form=%s): %d field(s) available, %d missing",
        filing.filing_id,
        filing.form_type,
        len(fields_available),
        len(fields_missing),
    )

    return FinancialEvidence(
        filing_id=filing.filing_id,
        ein=filing.ein,
        tax_year=filing.filing_year,
        form_type=filing.form_type,
        source=filing.source,
        source_url=filing.document_url or filing.source_url,
        fields_available=fields_available,
        fields_missing=fields_missing,
        notes=list(_NOTES_BY_FORM_TYPE.get(filing.form_type, [])),
        **values,
    )
