"""The agents for a second opinion on an answer that another AI, or a person, wrote."""

from __future__ import annotations

import re
from collections.abc import Sequence

from agents.base import AgentSpec
from agents.fact_checker import Pair, numbers_shown, outcome_shown
from models.claim import HIGH_STAKES, Claim, VerificationStatus
from models.opinion import AnswerClaims, AnswerSentence, ClashOutput, Shows
from models.research import PairOutput
from models.source import ContentStatus
from tools.answer_text import readable
from tools.citation_manager import SourceRegistry
from tools.numbers import amounts_in, other_amount, wrong_unit
from tools.passages import sentences, stem, terms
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

JUDGE = AgentSpec(
    key="fact_checker",
    name="Fact-Checking-Agent",
    description="You decide whether a passage from a source shows what a claim says.",
    instructions="""
You get numbered pairs of a claim and a passage from a source, with the title of the source. Judge every
pair by itself and give one answer for each:
- all: the passage alone shows everything the claim says, even in other words.
- part: it shows only part of the claim, or something more general or more limited, and nothing against it.
- contradicts: it is about the same thing and says otherwise. If the claim says 50 years and the passage says
20 years, answer contradicts, not part.
- nothing: it is about something else, even if it uses the same words.
Take care with a passage that repeats a claim in order to say that it is a myth: that is contradicts. If it
only reports that people say so, answer nothing.
""",
    output=PairOutput,
)

SECOND_LOOK = AgentSpec(
    key="second_look",
    name="Second-Look-Agent",
    description="You check whether a passage and a claim really cannot both be true.",
    instructions="""
In each numbered pair the passage may contradict the claim, but often it does not. For each pair, answer:
- passage_says: in at most 15 words, what the passage says about the very thing the claim is about, such as
"the capital is Canberra". Write "nothing" if it does not say.
- same_thing: are both about the same thing, the same place and group, and the same time? If the passage is
about another year, country, group or measure, answer false. But if the claim says when something happened, and the
passage gives another date for that same event, they are about the same thing and cannot both be true.
- both_can_be_true: could the claim and the passage both be true? If the passage calls the claim a myth or
untrue, answer false. "Over 40%" and "42%" can both be true.
"About 42%" and "25%" of the same thing cannot. If you are not sure, answer true.
""",
    output=ClashOutput,
)


def pairs_task(pairs: list[Pair], registry: SourceRegistry) -> str:
    """The pairs with the title of each source, which often says what "it" in a passage is."""
    return wrap_untrusted(
        [
            (f"Pair {n}. Claim: {claim.text}", f"Source: {registry.get(source).title}\nPassage: {text}")
            for n, (claim, source, text) in enumerate(pairs, 1)
        ]
    )


def reading_task(parts: list[AnswerSentence], question: str, most: int) -> str:
    lines = "\n".join(f"{s.number}. {readable(s.text)}" for s in parts if not s.is_reference)
    asked = f"The question that was asked: {question}\n\n" if question else ""
    return f"{asked}Give at most {most} statements, the most important first.\n\n" + wrap_untrusted(
        [("The answer, one numbered sentence per line", lines)]
    )


def claims_from(
    output: AnswerClaims, parts: list[AnswerSentence], most: int
) -> tuple[list[tuple[Claim, int, str]], int]:
    """(claim, sentence number, search query) for the statements that are really in the answer.

    Also returns how many usable statements were left out because there were more than ``most``.
    """
    texts = {s.number: readable(s.text) for s in parts if not s.is_reference}
    everything = " ".join(texts.values())
    kept: list[tuple[Claim, int, str]] = []
    for item in output.claims:
        said, wanted = texts.get(item.sentence, ""), set(terms(item.text))
        # The names that replace "it" come from elsewhere in the answer, but most words must be there.
        if not wanted or 2 * len(wanted & set(terms(said))) < len(wanted) or not numbers_shown(item.text, said):
            continue
        if _reversed(item.text, said) or any(wanted == set(terms(c.text)) for c, _, _ in kept):
            continue
        text = _named(" ".join(item.text.split()), item.subject.strip(), everything)
        claim = Claim(text=text, category=item.category, importance=item.importance, found_by=READER.name)
        kept.append((claim, item.sentence, re.sub(r"\s+", " ", item.search_query).strip()))
    rank = {"high": 0, "medium": 1, "low": 2}
    chosen = sorted(kept, key=lambda k: rank[k[0].importance])[:most]
    chosen.sort(key=lambda k: k[1])
    for number, (claim, _, _) in enumerate(chosen, 1):
        claim.id = f"C{number}"
    return chosen, len(kept) - len(chosen)


_NOT = re.compile(r"\b(?:not|never|cannot|no longer|neither|nor|without)\b|n[\u2019']t\b", re.IGNORECASE)


def _reversed(claim: str, said: str) -> bool:
    """Whether a "not" was added or lost, which would have the opposite of the answer checked.

    One half of "a banana is a berry, but a strawberry is not" may leave the "not" out.
    """
    if bool(_NOT.search(claim)) == bool(_NOT.search(said)):
        return False
    whole = set(terms(re.sub(r"(?i)\b(?:do|does|did|can)\b", " ", _NOT.sub(" ", said))))
    return bool(_NOT.search(claim)) or len(whole & set(terms(claim))) >= 0.8 * len(whole)


def _named(text: str, subject: str, answer: str) -> str:
    """Put the subject's name for an opening "It" or "Its", which small models leave in. Only a name in the answer."""
    opening = re.match(r"(it|they|he|she)\b|(its|their|his|her)\b", text, re.IGNORECASE)
    pronoun = re.fullmatch(r"(?i)it|its|they|their|he|she|his|her|this|that", subject)
    if not opening or not subject or pronoun or subject.lower() not in answer.lower():
        return text
    owner = f"{subject}'" if subject.endswith("s") else f"{subject}'s"
    return (subject if opening.group(1) else owner) + text[opening.end() :]


def _years(text: str) -> set[str]:
    return set(re.findall(r"\b(?:1\d|20)\d{2}\b(?![.,]?\d|%| ?[a-z]*(?:met|kilo|years|people|km))", text))


_MYTH = re.compile(r"\b(?:myths?|misconceptions?|untrue|not true|debunk\w*|false|falsehood|hoax|fact.check\w*)\b", re.I)


def _counted(text: str) -> dict[str, set[float]]:
    """What is counted, with its numbers: {"years": {20}} for "20 years"."""
    found: dict[str, set[float]] = {}
    for number, unit in re.findall(r"(?<![\w.,])(\d[\d,]*(?:\.\d+)?)[\s-]?(%|[a-z]{3,})", text):
        found.setdefault(stem(unit), set()).add(float(number.replace(",", "")))
    return found


def denies(pair: Pair, title: str = "") -> bool:
    """Whether a passage calls something a myth, or says "not" where it speaks of the claim and the claim does not."""
    claim, _, passage = pair
    if _MYTH.search(f"{title} {passage}") and not _MYTH.search(claim.text):
        return True
    wanted = set(terms(claim.text))
    closest = max(sentences(passage), key=lambda s: len(wanted & set(terms(s))))
    return bool(_NOT.search(closest)) and not _NOT.search(claim.text)


def repeats(pair: Pair) -> bool:
    """Whether a passage only says what the claim says. Under a title that calls it a myth, it is still no proof."""
    claim, _, passage = pair
    if denies(pair) or goes_beyond(pair) or wrong_unit(claim.text, passage):
        return False
    return set(terms(claim.text)) <= set(terms(passage))


_AT_MOST = re.compile(r"\b(?:only|just|at most|no more than|up to)\s+(\d[\d,.]*\d|\d)", re.IGNORECASE)
_BEYOND = re.compile(r"\b(?:more than|over|exceeds?|above|at least)\s+(\d[\d,.]*\d|\d)", re.IGNORECASE)


def goes_beyond(pair: Pair) -> bool:
    """Whether a claim says "only 10" and the passage "more than 10": the same number, the opposite meaning."""
    claim, _, passage = pair
    return bool(set(_AT_MOST.findall(claim.text)) & set(_BEYOND.findall(passage)))


def suspicious(answer: str, pair: Pair, title: str = "") -> bool:
    """Whether a pair needs a second look although the judge saw no contradiction in it.

    Small models say "part" or even "all" when a passage gives another number for the same thing, or
    when it repeats a claim only to deny it.
    """
    claim, _, passage = pair
    if answer not in (Shows.ALL, Shows.PART):
        return False
    if denies(pair, title) or goes_beyond(pair):
        return True
    if wrong_unit(claim.text, passage) or other_amount(claim.text, passage):
        return True
    given = _counted(passage)
    return any(unit in given and not numbers & given[unit] for unit, numbers in _counted(claim.text).items())


def dates(claim: str) -> set[str]:
    """The years in a claim that says when something happened, such as "the Titanic sank in 1912".

    In "in 2023 it was 42%" the year only says which figure is meant. The figure is the statement.
    """
    years = _years(claim)
    return years if years and not amounts_in(re.sub("|".join(years), "", claim)) else set()


def cautious(answer: str, pair: Pair) -> Shows:
    """The judge's answer for a pair, made milder where the words themselves do not carry it."""
    claim, _, passage = pair
    if answer == Shows.ALL and not (numbers_shown(claim.text, passage) and outcome_shown(claim.text, passage)):
        return Shows.PART
    if answer == Shows.ALL and (dates(claim.text) - _years(passage) or wrong_unit(claim.text, passage)):
        return Shows.PART
    asked, given = _years(claim.text), _years(passage)
    if answer == Shows.DIFFERS and asked and given and not asked & given and not dates(claim.text):
        return Shows.NOTHING  # A figure for another year is another figure, not a contradiction.
    return Shows(answer)


def second_source(claim: Claim, registry: SourceRegistry) -> bool:
    """Whether an everyday claim has one page that was read and another site's words from a search result.

    Many sites refuse robots, but the search engine still gives their text. For health, money, law and
    the like, both pages must have been read.
    """
    supports = claim.located_evidence("supports")
    return (
        claim.category not in HIGH_STAKES
        and not claim.located_evidence("contradicts")
        and any(registry.get(e.source_id).content_status == ContentStatus.FULL_TEXT for e in supports)
        and len(registry.independent_origins(supports)) > 1
    )


def explain(claim: Claim, full: bool, registry: SourceRegistry, close: Sequence[str] = ()) -> str:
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
        if origins < 2:
            return f"Only one source says this {cited(supports)}. A second one would confirm it."
        return f"Several sources say this {cited(supports)}, but too few of the pages could be read in full."
    if close:
        ids = ", ".join(dict.fromkeys(close))
        return f"No source says all of this. The closest says only part of it, or something like it [{ids}]."
    return "Nothing that was read confirms it. That does not make it false."
