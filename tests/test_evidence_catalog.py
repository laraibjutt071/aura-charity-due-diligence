"""Tests for the deterministic Phase 8 evidence-reference catalog.

Every ID/title/source/url/date here comes from plain Python reading
already-verified state - never from an LLM - so these tests need no
fakes beyond plain dicts.
"""
from app.services.evidence_catalog import build_evidence_catalog

ORG = {"name": "American National Red Cross", "ein": "53-0196605", "state": "DC", "city": "Washington"}
FILING = {
    "filing_id": "53-0196605-202306", "form_type": "990", "filing_year": 2023,
    "tax_period": "202306", "freshness_status": "recent", "document_url": "https://example.org/filing.pdf",
}
NEWS_EVIDENCE = [
    {
        "article": {"title": "Article A", "publisher": "Example News", "url": "https://example.com/a", "published_at": "2026-08-01"},
        "claim_type": "financial_misconduct", "evidence_status": "reported_allegation",
    },
    {
        "article": {"title": "Article B", "publisher": "Example News 2", "url": "https://example.com/b", "published_at": "2026-08-02"},
        "claim_type": "award", "evidence_status": "reported_event",
    },
]
CRITIC_ASSESSMENT = {"evidence_status": "needs_more_evidence", "generated_at": "2026-09-13T00:00:00Z"}
INVESTIGATION_HISTORY = [
    {"action_type": "fetch_additional_filing", "status": "no_new_evidence", "result_summary": "No newer filing.", "executed_at": "2026-09-13T00:00:00Z"},
]


def test_empty_state_produces_empty_catalog():
    assert build_evidence_catalog({}) == []


def test_organization_produces_org_001():
    catalog = build_evidence_catalog({"selected_organization": ORG})
    org_refs = [e for e in catalog if e.evidence_id == "ORG-001"]
    assert len(org_refs) == 1
    assert org_refs[0].evidence_type == "organization"
    assert "53-0196605" in org_refs[0].summary


def test_filing_produces_filing_001_with_real_url():
    catalog = build_evidence_catalog({"selected_filing": FILING})
    filing_refs = [e for e in catalog if e.evidence_id == "FILING-001"]
    assert len(filing_refs) == 1
    assert filing_refs[0].source_url == "https://example.org/filing.pdf"


def test_financial_metrics_produce_fin_001():
    catalog = build_evidence_catalog({"financial_metrics": {"metrics_status": "partial"}})
    fin_refs = [e for e in catalog if e.evidence_id == "FIN-001"]
    assert len(fin_refs) == 1


def test_news_evidence_produces_sequential_news_ids():
    catalog = build_evidence_catalog({"news_evidence": NEWS_EVIDENCE})
    news_refs = [e for e in catalog if e.evidence_type == "news"]
    assert [e.evidence_id for e in news_refs] == ["NEWS-001", "NEWS-002"]
    assert news_refs[0].title == "Article A"
    assert news_refs[0].source_url == "https://example.com/a"


def test_critic_assessment_produces_critic_001():
    catalog = build_evidence_catalog({"critic_assessment": CRITIC_ASSESSMENT})
    critic_refs = [e for e in catalog if e.evidence_id == "CRITIC-001"]
    assert len(critic_refs) == 1
    assert "needs_more_evidence" in critic_refs[0].summary


def test_investigation_history_produces_sequential_investigation_ids():
    catalog = build_evidence_catalog({"investigation_history": INVESTIGATION_HISTORY})
    inv_refs = [e for e in catalog if e.evidence_type == "investigation_action"]
    assert [e.evidence_id for e in inv_refs] == ["INVESTIGATION-001"]


def test_full_state_produces_all_reference_types_in_order():
    state = {
        "selected_organization": ORG,
        "selected_filing": FILING,
        "financial_metrics": {"metrics_status": "partial"},
        "news_evidence": NEWS_EVIDENCE,
        "critic_assessment": CRITIC_ASSESSMENT,
        "investigation_history": INVESTIGATION_HISTORY,
    }
    catalog = build_evidence_catalog(state)
    ids = [e.evidence_id for e in catalog]
    assert ids == ["ORG-001", "FILING-001", "FIN-001", "NEWS-001", "NEWS-002", "CRITIC-001", "INVESTIGATION-001"]


def test_every_evidence_id_is_unique():
    state = {
        "selected_organization": ORG, "selected_filing": FILING,
        "financial_metrics": {"metrics_status": "partial"}, "news_evidence": NEWS_EVIDENCE,
        "critic_assessment": CRITIC_ASSESSMENT, "investigation_history": INVESTIGATION_HISTORY,
    }
    catalog = build_evidence_catalog(state)
    ids = [e.evidence_id for e in catalog]
    assert len(ids) == len(set(ids))


# --- Phase 11: MCP source verifications ---

MCP_VERIFICATIONS = [
    {
        "url": "https://projects.propublica.org/file.pdf", "domain": "projects.propublica.org",
        "allowed": True, "reason": "domain is on the approved evidence-source allowlist",
        "checked_at": "2026-09-13T00:00:00Z", "tool_name": "verify_source_url",
        "mcp_server": "aura-local-mcp-server",
    },
]


def test_mcp_source_verification_produces_mcp_001():
    catalog = build_evidence_catalog({"mcp_source_verifications": MCP_VERIFICATIONS})
    mcp_refs = [e for e in catalog if e.evidence_id == "MCP-001"]
    assert len(mcp_refs) == 1
    assert mcp_refs[0].evidence_type == "source_verification"
    assert mcp_refs[0].source == "aura-local-mcp-server"
    assert mcp_refs[0].source_url == "https://projects.propublica.org/file.pdf"


def test_mcp_source_verifications_produce_sequential_ids():
    verifications = MCP_VERIFICATIONS + [
        {**MCP_VERIFICATIONS[0], "url": "https://projects.propublica.org/file2.pdf"}
    ]
    catalog = build_evidence_catalog({"mcp_source_verifications": verifications})
    mcp_refs = [e for e in catalog if e.evidence_type == "source_verification"]
    assert [e.evidence_id for e in mcp_refs] == ["MCP-001", "MCP-002"]


def test_no_mcp_verifications_produces_no_mcp_entries():
    catalog = build_evidence_catalog({"selected_organization": ORG})
    assert not any(e.evidence_id.startswith("MCP-") for e in catalog)


def test_tax_exemption_status_produces_taxstatus_001():
    org_with_exemption = {
        **ORG,
        "exemption_status": {
            "deductibility_code": "1", "deductibility_status": "Contributions are deductible.",
            "foundation_code": "15", "foundation_status": "Public charity.", "is_private_foundation": False,
            "exempt_organization_status_code": "01", "exempt_organization_status": "Unconditional Exemption.",
            "ruling_date": "1938-12-01",
        },
    }
    catalog = build_evidence_catalog({"selected_organization": org_with_exemption})
    tax_refs = [e for e in catalog if e.evidence_id == "TAXSTATUS-001"]
    assert len(tax_refs) == 1
    assert tax_refs[0].evidence_type == "tax_exemption_status"
    assert tax_refs[0].summary == "Contributions are deductible."
    assert tax_refs[0].date == "1938-12-01"


def test_no_exemption_status_produces_no_taxstatus_entry():
    catalog = build_evidence_catalog({"selected_organization": ORG})
    assert not any(e.evidence_id.startswith("TAXSTATUS-") for e in catalog)


def test_taxstatus_entry_appears_after_org_before_filing_in_full_state():
    org_with_exemption = {
        **ORG,
        "exemption_status": {
            "deductibility_code": "1", "deductibility_status": "Contributions are deductible.",
            "foundation_code": "15", "foundation_status": "Public charity.", "is_private_foundation": False,
            "exempt_organization_status_code": "01", "exempt_organization_status": "Unconditional Exemption.",
            "ruling_date": "1938-12-01",
        },
    }
    state = {
        "selected_organization": org_with_exemption, "selected_filing": FILING,
        "financial_metrics": {"metrics_status": "partial"}, "news_evidence": NEWS_EVIDENCE,
        "critic_assessment": CRITIC_ASSESSMENT, "investigation_history": INVESTIGATION_HISTORY,
    }
    catalog = build_evidence_catalog(state)
    ids = [e.evidence_id for e in catalog]
    assert ids == [
        "ORG-001", "TAXSTATUS-001", "FILING-001", "FIN-001", "NEWS-001", "NEWS-002",
        "CRITIC-001", "INVESTIGATION-001",
    ]


def test_mcp_entry_appears_after_investigation_entries_in_full_state():
    state = {
        "selected_organization": ORG, "selected_filing": FILING,
        "financial_metrics": {"metrics_status": "partial"}, "news_evidence": NEWS_EVIDENCE,
        "critic_assessment": CRITIC_ASSESSMENT, "investigation_history": INVESTIGATION_HISTORY,
        "mcp_source_verifications": MCP_VERIFICATIONS,
    }
    catalog = build_evidence_catalog(state)
    ids = [e.evidence_id for e in catalog]
    assert ids == [
        "ORG-001", "FILING-001", "FIN-001", "NEWS-001", "NEWS-002",
        "CRITIC-001", "INVESTIGATION-001", "MCP-001",
    ]
