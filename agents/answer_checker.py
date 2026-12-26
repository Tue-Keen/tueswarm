"""The agents for a second opinion on an answer that another AI, or a person, wrote."""

from __future__ import annotations

import re

from agents.base import AgentSpec
from agents.fact_checker import Pair, numbers_shown, outcome_shown
from models.claim import Claim, VerificationStatus
from models.opinion import AnswerClaims, AnswerSentence, ClashOutput, Shows
from tools.answer_text import readable
from tools.citation_manager import SourceRegistry
from tools.passages import terms
from tools.safety import wrap_untrusted

READER = AgentSpec(
    key="answer_reader",
    name="Answer-Reading-Agent",
    description="You find the statements in an answer that can be looked up.",
    instructions="""
You get the numbered sentences of an answer that somebody wants checked. List the statements of fact in it.
- Take statements that a source could confirm or refute: numbers, dates, events, names, causes, findings.
- Leave out advice, opinions, definitions, greetings, questions and statements about the answer itself.
- Keep the meaning exactly, also when you think it is wrong. Never correct a statement, and never
add anything. Keep its numbers, and words such as "may", "about" and "not".
- Each statement must make sense by itself: write the name instead of "it" or "they".
- One statement per fact. A sentence with two facts gives two statements. Do not state one fact twice.
- importance is high for the statements that the answer rests on.
Do not judge whether a statement is true. That comes later.
""",
    output=AnswerClaims,
)

SECOND_LOOK = AgentSpec(
    key="second_look",
    name="Second-Look-Agent",
    description="You check whether a passage and a claim really cannot both be true.",
    instructions="""
Another agent says that in each numbered pair the passage contradicts the claim. Agents often get this
wrong. For each pair, answer:
- same_thing: are both about the same thing, the same place and group, and the same time? If the passage is
about another year, country, group or measure, answer false.
- both_can_be_true: could the claim and the passage both be true? "Over 40%" and "42%" can both be true.
"About 42%" and "25%" of the same thing cannot. If you are not sure, answer true.
""",
    output=ClashOutput,
)


def reading_task(sentences: list[AnswerSentence], question: str, most: int) -> str:
    lines = "\n".join(f"{s.number}. {readable(s.text)}" for s in sentences if not s.is_reference)
    asked = f"The question that was asked: {question}\n\n" if question else ""
    return f"{asked}Give at most {most} statements, the most important first.\n\n" + wrap_untrusted(
        [("The answer, one numbered sentence per line", lines)]
    )


def claims_from(
    output: AnswerClaims, sentences: list[AnswerSentence], most: int
) -> tuple[list[tuple[Claim, int, str]], int]:
    """(claim, sentence number, search query) for the statements that are really in the answer.

    Also returns how many usable statements were left out because there were more than ``most``.
    """
    texts = {s.number: readable(s.text) for s in sentences if not s.is_reference}
    kept: list[tuple[Claim, int, str]] = []
    for item in output.claims:
        said, wanted = texts.get(item.sentence, ""), set(terms(item.text))
        # The names that replace "it" come from elsewhere in the answer, but most words must be there.
        if not wanted or 2 * len(wanted & set(terms(said))) < len(wanted) or not numbers_shown(item.text, said):
            continue
        if any(wanted == set(terms(c.text)) for c, _, _ in kept):
            continue
        claim = Claim(text=item.text.strip(), category=item.category, importance=item.importance, found_by=READER.name)
        kept.append((claim, item.sentence, re.sub(r"\s+", " ", item.search_query).strip()))
    rank = {"high": 0, "medium": 1, "low": 2}
    chosen = sorted(kept, key=lambda k: rank[k[0].importance])[:most]
    chosen.sort(key=lambda k: k[1])
    for number, (claim, _, _) in enumerate(chosen, 1):
        claim.id = f"C{number}"
    return chosen, len(kept) - len(chosen)


def _years(text: str) -> set[str]:
    return set(re.findall(r"\b(?:19|20)\d{2}\b", text))


def cautious(answer: str, pair: Pair) -> Shows:
    """The judge's answer for a pair, made milder where the words themselves do not carry it."""
    claim, _, passage = pair
    if answer == Shows.ALL and not (numbers_shown(claim.text, passage) and outcome_shown(claim.text, passage)):
        return Shows.PART
    asked, given = _years(claim.text), _years(passage)
    if answer == Shows.DIFFERS and asked and given and not asked & given:
        return Shows.NOTHING  # A figure for another year is another figure, not a contradiction.
    return Shows(answer)


def explain(claim: Claim, full: bool, registry: SourceRegistry) -> str:
    """One plain sentence about a status, from what is on record."""
    supports, against = claim.located_evidence("supports"), claim.located_evidence("contradicts")
    origins = len(registry.independent_origins(supports))
    cited = lambda items: f"[{', '.join(dict.fromkeys(e.source_id for e in items))}]"  # noqa: E731
    S = VerificationStatus
    if claim.status == S.VERIFIED:
        if origins > 1:
            return f"{origins} independent sources say this {cited(supports)}."
        return f"An official or original source says this {cited(supports)}."
    if claim.status == S.CONTRADICTED:
        return f"A source says something else {cited(against)}. Read its words below before you decide."
    if supports and against:
        return f"Sources disagree: {cited(supports)} supports it, {cited(against)} does not."
    if claim.status == S.PARTIALLY_VERIFIED and full:
        return f"The words support it {cited(supports)}, but not from two independent pages that could be read in full."
    if claim.status == S.PARTIALLY_VERIFIED:
        return f"A source supports part of it, or something close to it {cited(supports)}."
    return "Nothing that was read confirms it. That does not make it false."
