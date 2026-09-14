"""Inline SVG icon set for AURA's premium UI.

Clean, minimal, outline-style icons (visually in the "Heroicons" idiom -
stroke-based, 24x24, `currentColor`) drawn directly as inline SVG markup.
Chosen over emoji for a more consistent, premium, enterprise-software
feel across the hero, prompt library, investigation pipeline, and
evidence catalog - emoji render inconsistently across platforms/fonts
and read as informal; a single, consistent icon language reads as
intentional design.

These are decorative UI elements, not evidentiary content - unlike the
IRS code tables or financial figures elsewhere in this project, there is
no "never invent" concern here: an icon's exact path data is a styling
choice, not a fact. Every icon is inline SVG (renders directly via
`st.markdown(unsafe_allow_html=True)` - no external icon font, no CDN,
no new dependency, nothing that violates this project's "no unnecessary
frontend dependency" rule).
"""

_ICONS: dict[str, str] = {
    # Brand / hero mark
    "shield-check": '<path stroke-linecap="round" stroke-linejoin="round" d="M9 12.75l2.25 2.25 4.5-4.5m4.5 1.5c0 5.25-3.75 8.25-9 9.75-5.25-1.5-9-4.5-9-9.75V6.75l9-3.75 9 3.75v6z"/>',
    # Search
    "magnifying-glass": '<path stroke-linecap="round" stroke-linejoin="round" d="M21 21l-4.35-4.35m1.85-5.15a7 7 0 11-14 0 7 7 0 0114 0z"/>',
    # Category / stage icons
    "identification": '<path stroke-linecap="round" stroke-linejoin="round" d="M3.75 6.75h16.5a1.5 1.5 0 011.5 1.5v7.5a1.5 1.5 0 01-1.5 1.5H3.75a1.5 1.5 0 01-1.5-1.5v-7.5a1.5 1.5 0 011.5-1.5zM7.5 12.75a1.5 1.5 0 100-3 1.5 1.5 0 000 3zm0 0c1.5 0 2.75.75 2.75 2.25M13.5 10.5h5.25M13.5 13.5h5.25"/>',
    "chart-bar": '<path stroke-linecap="round" stroke-linejoin="round" d="M3 21h18M6 21V10.5M11 21V6M16 21v-8M21 21V3"/>',
    "eye": '<path stroke-linecap="round" stroke-linejoin="round" d="M2.25 12s3.75-7.5 9.75-7.5 9.75 7.5 9.75 7.5-3.75 7.5-9.75 7.5S2.25 12 2.25 12z"/><path stroke-linecap="round" stroke-linejoin="round" d="M15 12a3 3 0 11-6 0 3 3 0 016 0z"/>',
    "newspaper": '<path stroke-linecap="round" stroke-linejoin="round" d="M4.5 4.5h11.25a1.5 1.5 0 011.5 1.5v12.75a1.5 1.5 0 001.5 1.5H6a1.5 1.5 0 01-1.5-1.5V4.5z"/><path stroke-linecap="round" stroke-linejoin="round" d="M8 8.5h5M8 12h5M8 15.5h3"/><path stroke-linecap="round" stroke-linejoin="round" d="M17.25 8.25h2.25v10.5a1.5 1.5 0 01-1.5 1.5"/>',
    "building-library": '<path stroke-linecap="round" stroke-linejoin="round" d="M4 21h16M5 21V10.5M19 21V10.5M3 10.5l9-6 9 6M8 21v-6M12 21v-6M16 21v-6"/>',
    "document-text": '<path stroke-linecap="round" stroke-linejoin="round" d="M14 3.5H7a1.5 1.5 0 00-1.5 1.5v14A1.5 1.5 0 007 20.5h10a1.5 1.5 0 001.5-1.5V9L14 3.5z"/><path stroke-linecap="round" stroke-linejoin="round" d="M13.5 3.5V9h5"/><path stroke-linecap="round" stroke-linejoin="round" d="M8.5 13h7M8.5 16.5h7"/>',
    "clipboard-check": '<path stroke-linecap="round" stroke-linejoin="round" d="M9 4.5h6a1 1 0 011 1V6h-8v-.5a1 1 0 011-1z"/><path stroke-linecap="round" stroke-linejoin="round" d="M7.5 6H6a1.5 1.5 0 00-1.5 1.5v12A1.5 1.5 0 006 21h12a1.5 1.5 0 001.5-1.5v-12A1.5 1.5 0 0018 6h-1.5"/><path stroke-linecap="round" stroke-linejoin="round" d="M9 13.5l2 2 4-4.5"/>',
    "heart": '<path stroke-linecap="round" stroke-linejoin="round" d="M12 20.5s-7.5-4.8-9.75-9.5C.9 7.8 2.6 4.5 6 4.5c2.1 0 3.6 1.3 6 3.5 2.4-2.2 3.9-3.5 6-3.5 3.4 0 5.1 3.3 3.75 6.5-2.25 4.7-9.75 9.5-9.75 9.5z"/>',
    "pencil-square": '<path stroke-linecap="round" stroke-linejoin="round" d="M16.5 4.5l3 3L7 20H4v-3L16.5 4.5z"/><path stroke-linecap="round" stroke-linejoin="round" d="M14.5 6.5l3 3"/>',
    "sparkles": '<path stroke-linecap="round" stroke-linejoin="round" d="M12 3l1.5 4.5L18 9l-4.5 1.5L12 15l-1.5-4.5L6 9l4.5-1.5L12 3z"/><path stroke-linecap="round" stroke-linejoin="round" d="M18.5 15l.75 2.25L21.5 18l-2.25.75-.75 2.25-.75-2.25L15.5 18l2.25-.75.75-2.25z"/>',
    "arrow-path": '<path stroke-linecap="round" stroke-linejoin="round" d="M4.5 12a7.5 7.5 0 0113-5M19.5 12a7.5 7.5 0 01-13 5"/><path stroke-linecap="round" stroke-linejoin="round" d="M16.5 4.5v3h-3M7.5 19.5v-3h3"/>',
    "flag": '<path stroke-linecap="round" stroke-linejoin="round" d="M5 21V4m0 1.5s1.5-1 4-1 4 2 7 2 4-1 4-1v9s-1.5 1-4 1-4-2-7-2-4 1-4 1"/>',
    "check-circle": '<path stroke-linecap="round" stroke-linejoin="round" d="M9 12l2 2 4-4.5M21 12a9 9 0 11-18 0 9 9 0 0118 0z"/>',
    "wrench-screwdriver": '<path stroke-linecap="round" stroke-linejoin="round" d="M14.5 6.5a3.5 3.5 0 01-4.44 3.37L5 15l1 1-1 1-1-1-1 1-2-2 1-1-1-1 1-1 1 1 5.13-5.06A3.5 3.5 0 0117.5 4l-2.6 2.6.6 2 2 .6L20 6.5"/>',
    "document-magnifying-glass": '<path stroke-linecap="round" stroke-linejoin="round" d="M9 20.5H6a1.5 1.5 0 01-1.5-1.5V5a1.5 1.5 0 011.5-1.5h7l4.5 4.5v3"/><path stroke-linecap="round" stroke-linejoin="round" d="M12.5 3.5V8h4"/><path stroke-linecap="round" stroke-linejoin="round" d="M18 20.5a2.5 2.5 0 100-5 2.5 2.5 0 000 5zM21 21.5l-1.5-1.5"/>',
    "exclamation-triangle": '<path stroke-linecap="round" stroke-linejoin="round" d="M10.29 3.86L1.82 18a1.5 1.5 0 001.3 2.25h17.76a1.5 1.5 0 001.3-2.25L13.71 3.86a1.5 1.5 0 00-2.42 0z"/><path stroke-linecap="round" stroke-linejoin="round" d="M12 9v4M12 16.5h.01"/>',
    "x-mark": '<path stroke-linecap="round" stroke-linejoin="round" d="M6 6l12 12M18 6L6 18"/>',
    "no-symbol": '<path stroke-linecap="round" stroke-linejoin="round" d="M12 21a9 9 0 100-18 9 9 0 000 18z"/><path stroke-linecap="round" stroke-linejoin="round" d="M5.6 5.6l12.8 12.8"/>',
    "book-open": '<path stroke-linecap="round" stroke-linejoin="round" d="M12 6.5c-1.5-1.2-4-2-6.5-2A1.5 1.5 0 004 6v11a1 1 0 001.4.9c1.9-.9 4.4-.4 6.6 1.1V6.5z"/><path stroke-linecap="round" stroke-linejoin="round" d="M12 6.5c1.5-1.2 4-2 6.5-2A1.5 1.5 0 0120 6v11a1 1 0 01-1.4.9c-1.9-.9-4.4-.4-6.6 1.1V6.5z"/>',
    "check": '<path stroke-linecap="round" stroke-linejoin="round" d="M5 12.5l4.5 4.5L19 7"/>',
}


def icon_svg(name: str, size: int = 20, stroke_width: float = 1.7, color: str = "currentColor") -> str:
    """Return a standalone inline `<svg>` string for `name`.

    Falls back to a plain circle glyph for an unrecognized name rather
    than raising - this is decoration, so a missing icon should never
    break a page render.
    """
    body = _ICONS.get(name, '<circle cx="12" cy="12" r="8"/>')
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" '
        f'viewBox="0 0 24 24" fill="none" stroke="{color}" stroke-width="{stroke_width}" '
        f'style="vertical-align:-0.35em;flex-shrink:0;">{body}</svg>'
    )


# Category -> icon name, covering every Prompt Library category
# (app/schemas/prompt_library.py::PromptCategory) with a semantically
# fitting glyph - purely a UI-layer mapping, never stored in the prompt
# data itself, so the schema/service layer needed zero changes.
CATEGORY_ICON = {
    "Charity Investigation": "identification",
    "Financial Analysis": "chart-bar",
    "Transparency Check": "eye",
    "News & Reputation": "newspaper",
    "Governance": "building-library",
    "Filing Analysis": "document-text",
    "Evidence Review": "clipboard-check",
    "Donation Due Diligence": "heart",
    "Custom Investigation": "pencil-square",
}

# Investigation pipeline stage -> icon name (ui/components/investigation_status.py::STAGES).
STAGE_ICON = {
    "Identity": "identification",
    "Filing Intelligence": "document-text",
    "Financial Analysis": "chart-bar",
    "News Investigation": "newspaper",
    "Evidence Critic": "sparkles",
    "Investigation Loop": "arrow-path",
    "Final Assessment": "flag",
}
