"""Pydantic schema for Phase 13's Prompt Library.

A prompt-library entry is a UX convenience only - selecting one stages
the resolved text into a small editable composer
(`ui/components/investigation_form.py::render_staged_prompt_composer()`)
above the chat input every manually-typed question already uses, then
flows through the exact same Phase 1-12 pipeline (intake -> ... ->
final_assessment) once sent.
Nothing here is a second, privileged input path: a prompt's `template`
text is validated with the same bounds as `IdentifyRequest.query`
(`app/schemas/charity.py`) and is otherwise indistinguishable from free
text a user typed themselves once it reaches the graph. A template
cannot select a tool, alter a system prompt, or otherwise influence
anything beyond the natural-language query text a donor could have
typed on their own - see `app/services/prompt_library.py`'s module
docstring for the full security argument.
"""
from typing import Literal, Optional

from pydantic import BaseModel, Field, field_validator

PromptCategory = Literal[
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

# Mirrors app/schemas/charity.py::IdentifyRequest.query's own bound - a
# prompt template is just pre-written query text, so it is held to
# exactly the same limit, not a separate/looser one.
_MAX_TEMPLATE_LENGTH = 500

# The literal token a template uses to mark where a donor's charity name
# belongs - never executed or interpolated server-side; only
# ui/components/prompt_library.py replaces it with a visible placeholder
# string before showing the text in the (still freely editable) input.
# A template marker, not a credential.
CHARITY_PLACEHOLDER_TOKEN = "{charity}"  # noqa: S105 # nosec B105


class PromptTemplate(BaseModel):
    """One reusable investigation prompt shown in the Prompt Library."""

    id: str = Field(min_length=1, max_length=64, pattern=r"^[a-z0-9]+(-[a-z0-9]+)*$")
    title: str = Field(min_length=1, max_length=80)
    category: PromptCategory
    description: str = Field(min_length=1, max_length=200)
    template: str = Field(min_length=1, max_length=_MAX_TEMPLATE_LENGTH)
    tags: list[str] = Field(default_factory=list, max_length=8)
    icon: Optional[str] = Field(default=None, max_length=4)

    @field_validator("tags")
    @classmethod
    def validate_tags(cls, value: list[str]) -> list[str]:
        for tag in value:
            if not tag or len(tag) > 32:
                raise ValueError("each tag must be a non-empty string of at most 32 characters")
        return value

    @field_validator("template")
    @classmethod
    def validate_template_shape(cls, value: str) -> str:
        # Defense in depth only - the real safety boundary is that this
        # text can only ever become the SAME free-text `user_query` any
        # manually-typed request already is (see module docstring). This
        # check exists purely to keep the library's own content honest
        # and human-readable, not to "sanitize" untrusted input (a
        # template is authored by this project, not by an end user).
        if "\n" in value or "\t" in value:
            raise ValueError("template must be a single line of plain text")
        return value
