"""Tests for deterministic identity resolution."""
from app.schemas.charity import CharitySearchQuery, OrganizationCandidate
from app.services.identity_resolution import resolve_identity


def org(**overrides) -> OrganizationCandidate:
    defaults = dict(
        ein="53-0196605",
        name="American National Red Cross",
        state="DC",
        city="Washington",
        classification="501(c)(3)",
    )
    defaults.update(overrides)
    return OrganizationCandidate(**defaults)


def test_exact_ein_match_is_verified_high_confidence():
    query = CharitySearchQuery(ein="53-0196605", original_query="EIN 53-0196605")
    result = resolve_identity(query, [org()])

    assert result.status == "verified"
    assert result.confidence == "HIGH"
    assert result.organization.ein == "53-0196605"
    assert "Exact EIN match" in result.reasons


def test_ein_with_no_matching_candidate_is_not_found():
    query = CharitySearchQuery(ein="11-1111111", original_query="EIN 11-1111111")
    result = resolve_identity(query, [org()])

    assert result.status == "not_found"


def test_exact_name_match_is_verified():
    query = CharitySearchQuery(
        charity_name="American National Red Cross", original_query="American National Red Cross"
    )
    result = resolve_identity(query, [org()])

    assert result.status == "verified"
    assert result.confidence == "HIGH"


def test_name_plus_state_match_boosts_confidence():
    query = CharitySearchQuery(
        charity_name="American National Red Cross", state="DC", original_query="Red Cross in DC"
    )
    result = resolve_identity(query, [org(state="DC")])

    assert result.status == "verified"
    assert "State matches" in result.reasons


def test_multiple_similar_candidates_are_ambiguous():
    query = CharitySearchQuery(charity_name="Red Cross", original_query="Red Cross")
    candidates = [
        org(ein="53-0196605", name="American National Red Cross", state="DC"),
        org(ein="11-2233445", name="Red Cross of Central Ohio", state="OH"),
        org(ein="22-3344556", name="Red Cross Foundation", state="CA"),
    ]
    result = resolve_identity(query, candidates)

    assert result.status == "ambiguous"
    assert len(result.candidates) >= 2
    assert result.organization is None


def test_no_candidates_is_not_found():
    query = CharitySearchQuery(charity_name="Some Obscure Charity", original_query="Some Obscure Charity")
    result = resolve_identity(query, [])

    assert result.status == "not_found"


def test_weak_name_similarity_is_not_found():
    query = CharitySearchQuery(charity_name="Completely Unrelated Name", original_query="query")
    result = resolve_identity(query, [org(name="American National Red Cross")])

    assert result.status == "not_found"


def test_missing_charity_name_and_ein_is_not_found():
    query = CharitySearchQuery(original_query="donate to a charity")
    result = resolve_identity(query, [org()])

    assert result.status == "not_found"


def test_clear_winner_beats_a_weaker_second_candidate():
    query = CharitySearchQuery(
        charity_name="American National Red Cross", original_query="American National Red Cross"
    )
    candidates = [
        org(ein="53-0196605", name="American National Red Cross"),
        org(ein="99-9999999", name="Some Loosely Related Foundation"),
    ]
    result = resolve_identity(query, candidates)

    assert result.status == "verified"
    assert result.organization.ein == "53-0196605"


def test_reasons_are_explainable_strings():
    query = CharitySearchQuery(ein="53-0196605", original_query="EIN 53-0196605")
    result = resolve_identity(query, [org()])

    assert all(isinstance(r, str) and r for r in result.reasons)
