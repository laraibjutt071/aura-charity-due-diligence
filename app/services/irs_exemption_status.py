"""Deterministic decoder for IRS Exempt Organizations Business Master
File (EO BMF) status codes.

No LLM involved, no new API/dependency/key - this reads three integer-
coded fields ProPublica's `/organizations/{ein}.json` endpoint already
returns (and this project previously discarded) and decodes them using
lookup tables transcribed verbatim from the IRS's own published
documentation:
  - IRS Publication 5926 (Rev. 4-2026), "Exempt Organizations Business
    Master File Extract Dataset Guide"
  - IRS "EXEMPT ORGANIZATIONS BUSINESS MASTER FILE EXTRACT (EO BMF)"
    information sheet (irs.gov/pub/irs-soi/eo-info.pdf)

Every mapping below was read directly from those documents during this
phase's implementation, not recalled from memory - consistent with this
project's "verify real external behavior before writing code" rule,
applied here to regulatory/documentation facts instead of a live API
call. A code value NOT in these tables is reported as an explicit,
honest "not independently decoded" string rather than a guess - the
same "never invent a fact" discipline this project applies to financial
metrics and evidence status everywhere else.
"""
from typing import Optional

from app.schemas.irs_status import IRSExemptionStatus

# IRS Publication 5926 / EO BMF info sheet, "DEDUCTIBILITY CODE".
_DEDUCTIBILITY_STATUS = {
    "1": "Contributions are deductible.",
    "2": "Contributions are not deductible.",
    "4": "Contributions are deductible by treaty (foreign organizations).",
}

# IRS EO BMF info sheet, "FOUNDATION CODE". Codes 02-04 are private
# foundation types; 00 and 10-24 are public charities/other - this
# distinction drives `is_private_foundation` below.
_FOUNDATION_STATUS = {
    "00": "All organizations except 501(c)(3).",
    "02": "Private operating foundation exempt from paying excise taxes on investment income.",
    "03": "Private operating foundation (other).",
    "04": "Private non-operating foundation.",
    "09": "Suspense (foundation status not yet determined).",
    "10": "Church - 170(b)(1)(A)(i).",
    "11": "School - 170(b)(1)(A)(ii).",
    "12": "Hospital or medical research organization - 170(b)(1)(A)(iii).",
    "13": "Organization operated for the benefit of a college or university, owned/operated by a governmental unit - 170(b)(1)(A)(iv).",
    "14": "Governmental unit - 170(b)(1)(A)(v).",
    "15": "Organization that receives a substantial part of its support from a governmental unit or the general public - 170(b)(1)(A)(vi).",
    "16": "Organization normally receiving no more than one-third of support from investment/unrelated income and more than one-third from contributions/fees/receipts related to its exempt purpose - 509(a)(2).",
    "17": "Organization operated solely for the benefit of organizations described in codes 10-16 - 509(a)(3).",
    "18": "Organization organized and operated to test for public safety - 509(a)(4).",
    "21": "509(a)(3) Type I supporting organization.",
    "22": "509(a)(3) Type II supporting organization.",
    "23": "509(a)(3) Type III supporting organization, functionally integrated.",
    "24": "509(a)(3) Type III supporting organization, not functionally integrated.",
}

_PRIVATE_FOUNDATION_CODES = frozenset({"02", "03", "04"})
_PUBLIC_CHARITY_CODES = frozenset({"00", "10", "11", "12", "13", "14", "15", "16", "17", "18", "21", "22", "23", "24"})

# IRS EO BMF info sheet, "EXEMPT ORGANIZATION STATUS CODE". Only the
# codes the IRS's own documentation actually defines are included here -
# per that same documentation, revoked/terminated organizations are
# removed from the public EO BMF entirely, so codes for those states are
# deliberately NOT guessed at.
_EO_STATUS = {
    "01": "Unconditional Exemption.",
    "02": "Conditional Exemption (status code no longer issued).",
    "12": "Trust described in section 4947(a)(2) of the Internal Revenue Code.",
    "25": "Organization terminating its private foundation status under section 507(b)(1)(B) of the Code.",
}


def _decode(code: Optional[object], table: dict[str, str], *, zero_pad_width: Optional[int] = None) -> tuple[Optional[str], str]:
    """`zero_pad_width` matters because the IRS documents these codes
    with different widths per field: DEDUCTIBILITY CODE is a single
    digit ("1", "2", "4" - never "01"), while FOUNDATION CODE and
    EXEMPT ORGANIZATION STATUS CODE are always two digits ("00", "01",
    ... - ProPublica's JSON returns these as bare integers, e.g. `1` for
    what the IRS's own CSV extract prints as `01`)."""
    if code is None or code == "":
        return None, "Unknown - not reported by the source"
    code_str = str(code).strip()
    if zero_pad_width is not None and code_str.isdigit():
        code_str = code_str.zfill(zero_pad_width)
    meaning = table.get(code_str)
    if meaning is None:
        return code_str, f"IRS code {code_str!r} - not independently decoded (see IRS Publication 5926)"
    return code_str, meaning


def _format_ruling_date(raw: Optional[object]) -> Optional[str]:
    """IRS ruling dates are YYYYMM. Formatted for display only - never
    used for any freshness/health judgment (that is Phase 3/4's job over
    filing data, not this)."""
    if not raw:
        return None
    raw_str = str(raw).strip()
    if len(raw_str) == 6 and raw_str.isdigit():
        return f"{raw_str[:4]}-{raw_str[4:]}"
    return raw_str


def decode_exemption_status(raw_organization: dict) -> Optional[IRSExemptionStatus]:
    """Decode IRS exemption facts from a raw ProPublica organization dict.

    Returns `None` if none of the three source codes are present at all
    (e.g. a `/search.json` result, which carries a lighter object than
    `/organizations/{ein}.json`) - there is nothing real to report, so
    nothing is fabricated.
    """
    deductibility_raw = raw_organization.get("deductibility_code")
    foundation_raw = raw_organization.get("foundation_code")
    eo_status_raw = raw_organization.get("exempt_organization_status_code")

    if deductibility_raw is None and foundation_raw is None and eo_status_raw is None:
        return None

    deductibility_code, deductibility_status = _decode(deductibility_raw, _DEDUCTIBILITY_STATUS)
    foundation_code, foundation_status = _decode(foundation_raw, _FOUNDATION_STATUS, zero_pad_width=2)
    eo_status_code, eo_status = _decode(eo_status_raw, _EO_STATUS, zero_pad_width=2)

    is_private_foundation: Optional[bool] = None
    if foundation_code in _PRIVATE_FOUNDATION_CODES:
        is_private_foundation = True
    elif foundation_code in _PUBLIC_CHARITY_CODES:
        is_private_foundation = False

    return IRSExemptionStatus(
        deductibility_code=deductibility_code,
        deductibility_status=deductibility_status,
        foundation_code=foundation_code,
        foundation_status=foundation_status,
        is_private_foundation=is_private_foundation,
        exempt_organization_status_code=eo_status_code,
        exempt_organization_status=eo_status,
        ruling_date=_format_ruling_date(raw_organization.get("ruling_date")),
    )
