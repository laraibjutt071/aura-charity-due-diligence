"""Pydantic schema for IRS tax-exemption/deductibility status.

Decodes real, already-fetched IRS Exempt Organizations Business Master
File (EO BMF) codes that ProPublica's `/organizations/{ein}.json`
endpoint returns but this project previously discarded during
normalization (`deductibility_code`, `foundation_code`,
`exempt_organization_status_code`, `ruling_date`). This is not a new
external data source or a new API key - it is fuller, more honest use
of the SAME already-integrated ProPublica API, directly answering the
donor question "are my contributions to this organization even
tax-deductible?"

Every code->meaning mapping in `app/services/irs_exemption_status.py`
was verified against the IRS's own published documentation
(Publication 5926, "Exempt Organizations Business Master File Extract
Dataset Guide", and the IRS EO BMF extract information sheet) before
being hardcoded - never guessed from memory, per this project's
established "verify real external behavior before writing code"
discipline. A code value not present in the verified table is reported
as an explicit, honest "not independently decoded" fact, never a
guessed meaning.
"""
from typing import Optional

from pydantic import BaseModel


class IRSExemptionStatus(BaseModel):
    """Decoded IRS tax-exemption facts for one organization.

    `None` fields mean ProPublica did not report that raw code for this
    organization (e.g. it came from a search-result response, which
    carries fewer fields than a full organization lookup) - never
    silently defaulted to a specific status.
    """

    deductibility_code: Optional[str] = None
    deductibility_status: str = "Unknown - not reported by the source"
    foundation_code: Optional[str] = None
    foundation_status: str = "Unknown - not reported by the source"
    is_private_foundation: Optional[bool] = None
    exempt_organization_status_code: Optional[str] = None
    exempt_organization_status: str = "Unknown - not reported by the source"
    ruling_date: Optional[str] = None
