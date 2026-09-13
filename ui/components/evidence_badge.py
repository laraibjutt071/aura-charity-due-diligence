"""Shared evidence-ID badge - Phase 9.

A small, reusable chip that labels a displayed fact with the exact
Python-generated `evidence_id` (see app/services/evidence_catalog.py) it
came from - e.g. `FIN-001`, `FILING-001`, `NEWS-002`. Never invented here:
callers only ever pass an ID that already exists in
`state["evidence_catalog"]`.
"""


def evidence_badge_html(evidence_id: str | None) -> str:
    if not evidence_id:
        return ""
    return (
        f'<span class="aura-evidence-badge" title="Evidence reference {evidence_id}">'
        f"{evidence_id}</span>"
    )
