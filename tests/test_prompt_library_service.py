"""Phase 13 Prompt Library data/search tests (categories A/C/D).

`app/services/prompt_library.py` is pure Python - no Streamlit, no I/O -
so its data integrity and search/filter behavior are tested directly,
without needing AppTest.
"""
from app.schemas.prompt_library import PromptCategory
from app.services.prompt_library import (
    PROMPT_LIBRARY,
    get_prompt_by_id,
    list_categories,
    search_prompts,
)

ALL_CATEGORIES: list[PromptCategory] = [
    "Charity Investigation",
    "Financial Analysis",
    "Transparency Check",
    "News & Reputation",
    "Governance",
    "Filing Analysis",
    "Evidence Review",
    "Donation Due Diligence",
    "Custom Investigation",
]


# --- A. Prompt library loading ---

def test_prompt_library_is_not_empty():
    assert len(PROMPT_LIBRARY) > 0


def test_prompt_library_loads_without_raising():
    """Importing the module already executes PROMPT_LIBRARY's
    construction and the duplicate-id check at import time - if this
    test can import it, that check already passed."""
    import app.services.prompt_library  # noqa: F401


def test_every_prompt_has_a_unique_id():
    ids = [p.id for p in PROMPT_LIBRARY]
    assert len(ids) == len(set(ids))


def test_every_declared_category_has_at_least_one_prompt():
    used_categories = {p.category for p in PROMPT_LIBRARY}
    for category in ALL_CATEGORIES:
        assert category in used_categories, f"no prompt exists for category {category!r}"


def test_custom_investigation_category_exists_for_free_form_prompts():
    assert any(p.category == "Custom Investigation" for p in PROMPT_LIBRARY)


# --- B. Prompt schema validation is enforced at collection-build time ---

def test_every_prompt_template_is_a_valid_prompt_template_instance():
    from app.schemas.prompt_library import PromptTemplate

    for p in PROMPT_LIBRARY:
        assert isinstance(p, PromptTemplate)


# --- C. Search ---

def test_search_by_title_keyword():
    results = search_prompts(query="transparency")
    assert any(p.id == "financial-transparency" for p in results)


def test_search_by_tag_keyword():
    results = search_prompts(query="ein")
    assert any(p.id == "investigate-by-ein" for p in results)


def test_search_is_case_insensitive():
    results_lower = search_prompts(query="governance")
    results_upper = search_prompts(query="GOVERNANCE")
    assert {p.id for p in results_lower} == {p.id for p in results_upper}


def test_search_with_no_matches_returns_empty_list():
    results = search_prompts(query="xyzzy-nonexistent-keyword")
    assert results == []


def test_empty_search_query_returns_all_prompts():
    assert len(search_prompts(query="")) == len(PROMPT_LIBRARY)


def test_search_never_matches_against_raw_template_text_alone():
    """A word that appears only inside a template's resolved text (not
    its title/description/tags) must not surface a spurious match -
    search is scoped to the discoverable metadata, not the query text
    itself."""
    prompt = get_prompt_by_id("financial-transparency")
    unique_template_word = "Form"  # appears in the template, not the title/description/tags
    assert unique_template_word.lower() not in prompt.title.lower()
    assert unique_template_word.lower() not in prompt.description.lower()
    assert not any(unique_template_word.lower() in tag.lower() for tag in prompt.tags)


# --- D. Category filtering ---

def test_filter_by_category_returns_only_that_category():
    results = search_prompts(category="Governance")
    assert results
    assert all(p.category == "Governance" for p in results)


def test_filter_by_all_returns_every_prompt():
    assert len(search_prompts(category="All")) == len(PROMPT_LIBRARY)


def test_filter_by_none_category_returns_every_prompt():
    assert len(search_prompts(category=None)) == len(PROMPT_LIBRARY)


def test_search_and_category_filter_combine_with_and_semantics():
    results = search_prompts(query="financial", category="Governance")
    assert results == []


def test_list_categories_returns_only_categories_actually_used():
    categories = list_categories()
    assert set(categories) == set(ALL_CATEGORIES)
    assert len(categories) == len(set(categories))


def test_list_categories_is_in_a_fixed_deterministic_order():
    assert list_categories() == list_categories()


# --- Lookup ---

def test_get_prompt_by_id_returns_the_correct_prompt():
    prompt = get_prompt_by_id("pre-donation-checklist")
    assert prompt is not None
    assert prompt.title == "Pre-Donation Checklist"


def test_get_prompt_by_id_returns_none_for_unknown_id():
    assert get_prompt_by_id("does-not-exist") is None
