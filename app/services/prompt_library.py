"""Phase 13 Prompt Library: a static, curated set of reusable
investigation-query templates, plus pure search/filter helpers.

SECURITY MODEL (see also app/schemas/prompt_library.py):
A prompt template is UX convenience text only. Selecting one in the UI
stages the exact same free-text a donor could type themselves into a
small editable composer above the chat input
(`ui/components/investigation_form.py::render_staged_prompt_composer()`),
which then flows through the unmodified Phase 1-12
pipeline: Claude's intake agent parses it into a `CharitySearchQuery`
(never executes it), deterministic identity resolution/filing/financial/
news/critic/retry/final-assessment logic runs exactly as it does for any
other query, and every existing safety gate (evidence validation, the
Critic, the final-assessment overrides, the closed MCP tool allowlist)
applies identically. A template:
  - cannot select an MCP tool (no code path here or in the investigation
    pipeline maps arbitrary text to a tool name - the closed
    `APPROVED_TOOLS` allowlist in app/mcp/registry.py is untouched and
    keyed only by the planner's own deterministic action selection)
  - cannot alter a system prompt (Claude's system prompts are static
    module-level constants in app/agents/intake.py, evidence_critic.py,
    and final_assessment.py - never built from request/query text)
  - cannot force a verdict (Phase 8's deterministic safety gates apply
    to a prompt-library-sourced investigation exactly as they do to any
    other)
  - cannot execute code, fetch an arbitrary URL, or bypass any
    validation - it is simply a string that becomes `user_query`

This module has zero I/O and zero side effects - it is safe to import
and unit-test without Streamlit, a database, or a network call.
"""
from app.schemas.prompt_library import PromptCategory, PromptTemplate

# NOTE: every `template` uses the literal `{charity}` placeholder (see
# app/schemas/prompt_library.py::CHARITY_PLACEHOLDER_TOKEN) which the UI
# replaces with a visible, editable "[charity name]" marker before
# showing it in the investigation input - this file never itself
# resolves the placeholder, keeping this module a pure data/lookup layer.
PROMPT_LIBRARY: list[PromptTemplate] = [
    # --- Charity Investigation ---
    PromptTemplate(
        id="general-due-diligence",
        title="General Due Diligence",
        category="Charity Investigation",
        description="A broad first look before donating - identity, filings, financial health, and news.",
        template="Investigate {charity} before I donate - review its filings, financial health, and recent news.",
        tags=["general", "getting-started"],
        icon="🔎",
    ),
    PromptTemplate(
        id="verify-identity",
        title="Verify Organization Identity",
        category="Charity Investigation",
        description="Confirm you have the right organization before looking at anything else.",
        template="Verify the identity and EIN of {charity} in the nonprofit registry.",
        tags=["identity", "ein"],
        icon="🪪",
    ),
    PromptTemplate(
        id="investigate-by-ein",
        title="Investigate a Specific EIN",
        category="Charity Investigation",
        description="Run a full investigation using a known EIN instead of a name.",
        template="Investigate the organization with EIN {charity}.",
        tags=["ein", "identity"],
        icon="🔢",
    ),

    # --- Financial Analysis ---
    PromptTemplate(
        id="financial-transparency",
        title="Financial Transparency",
        category="Financial Analysis",
        description="Review available financial evidence and calculate deterministic health ratios.",
        template="Review {charity}'s financial transparency using its most recent Form 990 filing.",
        tags=["financial", "990", "transparency"],
        icon="📊",
    ),
    PromptTemplate(
        id="expense-ratios",
        title="Program vs. Overhead Spending",
        category="Financial Analysis",
        description="Focus on how much of the organization's spending goes to programs vs. overhead.",
        template="Analyze {charity}'s program, management, and fundraising expense ratios from its latest filing.",
        tags=["financial", "ratios", "overhead"],
        icon="⚖️",
    ),
    PromptTemplate(
        id="compare-financial-trend",
        title="Compare Financial Indicators Over Time",
        category="Financial Analysis",
        description="Compare the charity's recent financial indicators with its prior filing.",
        template="Compare {charity}'s recent financial indicators with its prior filing and note any notable changes.",
        tags=["financial", "trend", "comparison"],
        icon="📈",
    ),

    # --- Transparency Check ---
    PromptTemplate(
        id="filing-availability",
        title="Filing Availability Check",
        category="Transparency Check",
        description="Confirm whether a usable, recent Form 990 is even on record.",
        template="Check whether {charity} has a recent, usable Form 990 filing on record.",
        tags=["transparency", "filing"],
        icon="🗂️",
    ),
    PromptTemplate(
        id="evidence-gap-review",
        title="Evidence Gap Review",
        category="Transparency Check",
        description="Ask AURA to identify what evidence is missing, not just what is present.",
        template="Review {charity}'s latest filing and identify any evidence gaps or limitations.",
        tags=["transparency", "gaps"],
        icon="🧩",
    ),

    # --- News & Reputation ---
    PromptTemplate(
        id="recent-controversy-check",
        title="Recent Controversy Check",
        category="News & Reputation",
        description="Distinguish allegations from independently verified findings in recent coverage.",
        template="Check {charity} for recent controversies and distinguish allegations from verified findings.",
        tags=["news", "reputation", "allegations"],
        icon="📰",
    ),
    PromptTemplate(
        id="news-freshness-check",
        title="News Coverage Freshness",
        category="News & Reputation",
        description="Check whether recent news coverage exists at all, and how current it is.",
        template="Search for recent news coverage of {charity} and report how current it is.",
        tags=["news", "freshness"],
        icon="🗞️",
    ),

    # --- Governance ---
    PromptTemplate(
        id="governance-review",
        title="Governance Signal Review",
        category="Governance",
        description="Look for governance-related findings in filings and news together.",
        template="Review {charity} for any governance issues reported in its filings or in the news.",
        tags=["governance"],
        icon="🏛️",
    ),

    # --- Filing Analysis ---
    PromptTemplate(
        id="filing-freshness",
        title="Filing Freshness Assessment",
        category="Filing Analysis",
        description="Understand how recent (or outdated) the organization's available filing is.",
        template="Assess the freshness of {charity}'s most recent Form 990 filing.",
        tags=["filing", "freshness"],
        icon="🕒",
    ),
    PromptTemplate(
        id="filing-deep-dive",
        title="Filing Deep Dive",
        category="Filing Analysis",
        description="A detailed look at everything AURA can extract from the selected filing.",
        template="Do a detailed review of {charity}'s selected Form 990 filing and its extracted financial evidence.",
        tags=["filing", "990"],
        icon="📄",
    ),

    # --- Evidence Review ---
    PromptTemplate(
        id="evidence-sufficiency",
        title="Evidence Sufficiency Check",
        category="Evidence Review",
        description="Ask directly whether the assembled evidence is strong enough to trust.",
        template="Assess whether the available evidence about {charity} is sufficient for a confident conclusion.",
        tags=["evidence", "critic"],
        icon="🧠",
    ),
    PromptTemplate(
        id="conflicting-evidence-check",
        title="Conflicting Evidence Check",
        category="Evidence Review",
        description="Explicitly ask AURA to surface any conflicts between sources.",
        template="Investigate {charity} and highlight any conflicting evidence between its filings and recent news.",
        tags=["evidence", "conflict"],
        icon="⚡",
    ),

    # --- Donation Due Diligence ---
    PromptTemplate(
        id="pre-donation-checklist",
        title="Pre-Donation Checklist",
        category="Donation Due Diligence",
        description="The full donor checklist: identity, filings, financials, news, and honest limitations.",
        template="Give me a full due-diligence review of {charity} before I decide whether to donate.",
        tags=["donation", "checklist"],
        icon="✅",
    ),
    PromptTemplate(
        id="red-flag-scan",
        title="Evidence-Based Concern Scan",
        category="Donation Due Diligence",
        description="Look specifically for concerns worth knowing about before donating - never a score.",
        template="Investigate {charity} and clearly report any evidence-based concerns a donor should know about.",
        tags=["donation", "concerns"],
        icon="🔍",
    ),

    # --- Custom Investigation ---
    PromptTemplate(
        id="custom-blank",
        title="Write Your Own",
        category="Custom Investigation",
        description="Start from a blank investigation question in your own words.",
        template="Investigate whether {charity}'s recent financial activity shows any unusual changes.",
        tags=["custom"],
        icon="✍️",
    ),
]

_BY_ID: dict[str, PromptTemplate] = {p.id: p for p in PROMPT_LIBRARY}

if len(_BY_ID) != len(PROMPT_LIBRARY):
    raise RuntimeError("PROMPT_LIBRARY contains duplicate prompt ids - every id must be unique")


def list_categories() -> list[PromptCategory]:
    """Every category actually used by at least one prompt, in a fixed,
    deterministic display order (not alphabetical, not insertion-order-
    by-accident) - matches the order in PHASE_13_REPORT.md/UI_GUIDE.md."""
    fixed_order: list[PromptCategory] = [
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
    used = {p.category for p in PROMPT_LIBRARY}
    return [c for c in fixed_order if c in used]


def get_prompt_by_id(prompt_id: str) -> PromptTemplate | None:
    return _BY_ID.get(prompt_id)


def search_prompts(query: str = "", category: str | None = None) -> list[PromptTemplate]:
    """Pure, deterministic filter over `PROMPT_LIBRARY` - no I/O, no
    randomness, no dependency on Streamlit session state (that lives in
    ui/components/prompt_library.py, which calls this).

    `category=None` or `category="All"` means no category filter. `query`
    matches (case-insensitively) against title, description, and tags -
    never against the raw template text, so a search never accidentally
    surfaces a prompt via unrelated words buried in its query text.
    """
    results = PROMPT_LIBRARY
    if category and category != "All":
        results = [p for p in results if p.category == category]

    normalized_query = query.strip().lower()
    if normalized_query:
        results = [
            p for p in results
            if normalized_query in p.title.lower()
            or normalized_query in p.description.lower()
            or any(normalized_query in tag.lower() for tag in p.tags)
        ]
    return results
