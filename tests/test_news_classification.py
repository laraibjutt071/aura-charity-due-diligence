"""Tests for deterministic claim-type and evidence-status classification.

The single most important test in this file is the one guarding against
turning an allegation into a confirmed fact - see
test_accusation_stays_an_allegation_not_a_confirmed_fact.
"""
from app.services.news_classification import classify_claim, classify_evidence_status


def test_accusation_stays_an_allegation_not_a_confirmed_fact():
    text = "Charity X was accused of financial misconduct by former staff."
    claim_type = classify_claim(text)
    evidence_status = classify_evidence_status(text, claim_type)

    assert claim_type == "financial_misconduct"
    assert evidence_status == "reported_allegation"
    # The schema itself has no "confirmed_*" status - this is a structural
    # guard as much as a behavioral one.
    assert evidence_status != "confirmed_misconduct"


def test_official_regulatory_action_is_a_regulatory_finding():
    text = "The state attorney general announced regulatory action against the charity."
    claim_type = classify_claim(text)
    evidence_status = classify_evidence_status(text, claim_type)

    assert claim_type == "regulatory_action"
    assert evidence_status == "regulatory_finding"


def test_court_ruling_is_a_court_ruling():
    text = "A judge ruled against the organization in a fraud case, and the court ruled damages were owed."
    claim_type = classify_claim(text)
    evidence_status = classify_evidence_status(text, claim_type)

    assert evidence_status == "court_ruling"


def test_organizational_statement_is_recognized():
    text = "The charity said in a statement that it welcomes the review."
    claim_type = classify_claim(text)
    evidence_status = classify_evidence_status(text, claim_type)

    assert evidence_status == "organizational_statement"


def test_ordinary_positive_news_report_is_reported_event():
    text = "The charity launches a new partnership to expand its programs."
    claim_type = classify_claim(text)
    evidence_status = classify_evidence_status(text, claim_type)

    assert claim_type == "program_development"
    assert evidence_status == "reported_event"


def test_lawsuit_is_classified_as_lawsuit():
    text = "A former employee sues the charity over unpaid wages."
    assert classify_claim(text) == "lawsuit"


def test_investigation_is_classified_as_investigation():
    text = "The nonprofit is under investigation for its spending practices."
    assert classify_claim(text) == "investigation"


def test_award_is_classified_as_positive():
    text = "The charity was honored with a national award for its work."
    claim_type = classify_claim(text)
    assert claim_type == "award"
    assert classify_evidence_status(text, claim_type) == "reported_event"


def test_completely_unrelated_text_is_other_and_unknown():
    text = "The weather today is sunny with a light breeze."
    claim_type = classify_claim(text)
    assert claim_type == "other"
    assert classify_evidence_status(text, claim_type) == "unknown"


def test_allegation_language_outranks_generic_positive_default():
    text = "The organization allegedly diverted donations meant for disaster relief."
    claim_type = classify_claim(text)
    evidence_status = classify_evidence_status(text, claim_type)
    assert evidence_status == "reported_allegation"
