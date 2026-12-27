"""A second opinion on an answer that was pasted in: its sentences, its links and what was found."""

from __future__ import annotations

from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, Field

from models.base import AgentOutput, Category


class AnswerSentence(BaseModel):
    number: int
    text: str
    # What stood before and after it in the answer, so that the answer can be put together again.
    lead: str = ""
    tail: str = ""
    links: list[str] = Field(default_factory=list)
    is_reference: bool = False
    # A row of a table in words, with the names of its columns. Its own text says little: "| Height | 8,849 m |".
    row: str = ""
    # The top of a table, which is in the words of its rows
    is_table_head: bool = False


class LinkState(StrEnum):
    READ = "read"
    MISSING = "missing"
    UNREAD = "unread"


class Shows(StrEnum):
    """What the linked page says about a statement next to the link."""

    ALL = "all"
    PART = "part"
    DIFFERS = "contradicts"
    NOTHING = "nothing"


class CheckedLink(BaseModel):
    url: str
    state: LinkState
    note: str = ""
    source_id: str = ""
    # Claim id to what the page shows of it. Empty for a link that stands beside no checked statement.
    shows: dict[str, Shows] = Field(default_factory=dict)


class Correction(BaseModel):
    """The words of a statement that sources contradict, and the words of the sources in their place."""

    wrong: str
    right: str
    source_ids: list[str]


class Opinion(BaseModel):
    sentences: list[AnswerSentence] = Field(default_factory=list)
    links: list[CheckedLink] = Field(default_factory=list)
    # Claim id to the number of its sentence.
    sentence_of: dict[str, int] = Field(default_factory=dict)
    # Claim id to what is right instead. Only where that stands in a source, word for word.
    corrections: dict[str, Correction] = Field(default_factory=dict)
    left_out: int = 0
    markdown: str = ""


# --- What the agents return ------------------------------------------------------------------


class AnswerClaim(AgentOutput):
    sentence: int = Field(description="Number of the sentence it comes from")
    subject: str = Field("", description='Full name of what it is about, such as "The Eiffel Tower", never "it"')
    text: str = Field(description="One statement that can be looked up, understandable without the answer")
    category: Category = Field("general", validate_default=True)
    importance: Literal["high", "medium", "low"] = "medium"
    search_query: str = Field("", description="Three to seven words to search the web for it")


class AnswerClaims(AgentOutput):
    claims: list[AnswerClaim] = Field(default_factory=list)


class Clash(AgentOutput):
    pair: int
    # Asked first, because small models judge better after writing down what they read.
    passage_says: str = ""
    same_thing: bool = Field(description="Both are about the same thing, place, group and time")
    both_can_be_true: bool


class ClashOutput(AgentOutput):
    answers: list[Clash] = Field(default_factory=list)


class Replacement(AgentOutput):
    pair: int
    wrong: str = Field("", description="The words of the claim that are wrong, copied exactly, as few as possible")
    right: str = Field("", description="The words that belong there")


class ReplacementOutput(AgentOutput):
    answers: list[Replacement] = Field(default_factory=list)
