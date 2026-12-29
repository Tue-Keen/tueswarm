"""The agents for a second opinion on an answer that another AI, or a person, wrote."""

from __future__ import annotations

import re
from collections.abc import Sequence

from agents.base import AgentSpec
from agents.fact_checker import Pair, numbers_shown, outcome_shown
from models.claim import HIGH_STAKES, Claim, ClaimCategory, Evidence, VerificationStatus
from models.opinion import AnswerClaims, AnswerSentence, ClashOutput, Correction, ReplacementOutput, Shows
from models.research import PairOutput
from models.source import ContentStatus
from tools.answer_text import find_once, spoken
from tools.citation_manager import SourceRegistry
from tools.numbers import amounts_in, matches, measures_in, other_amount, values_in, wrong_unit
from tools.passages import sentences, stem, terms
from tools.safety import wrap_untrusted
from tools.source_evaluator import is_known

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


CORRECTOR = AgentSpec(
    key="corrector",
    name="Correction-Agent",
    description="You find the words that belong in a wrong claim.",
    instructions="""
In each numbered pair the passage contradicts the claim. For each pair, answer:
- wrong: the words of the claim that are wrong, copied exactly and as few as possible, such as "1915". With a
number, copy its unit too, such as "26 kilometres".
- right: the few words that belong in their place, such as "1912". Copy them from the passage. If it does not say
them, give the words that you expect. A source is then searched for them.
The claim must read well and be true when right stands in the place of wrong. Change nothing else.
Give a few words each time, never the whole claim or a whole sentence:
- Claim "The Louvre is in London": wrong "London", right "Paris".
- Claim "The bridge opened in 1934", passage "It opened on 15 August 1914 after ten years of work": wrong "1934",
right "1914".
If no word is wrong by itself, as in a myth, or if you do not know what is right, leave both empty.
""",
    output=ReplacementOutput,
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
    lines = "\n".join(f"{s.number}. {spoken(s)}" for s in parts if not s.is_reference and not s.is_table_head)
    asked = f"The question that was asked: {question}\n\n" if question else ""
    return f"{asked}Give at most {most} statements, the most important first.\n\n" + wrap_untrusted(
        [("The answer, one numbered sentence per line", lines)]
    )


# "For more information, see NASA" and "Source: Mayo Clinic" say nothing that a source could confirm.
_POINTER = re.compile(
    r"^\W*(?:sources?|references?|further reading|see also)\s*:|\bplease note\b|\byou can (?:refer|turn) to\b"
    r"|\bfor (?:the )?(?:more|most|further|additional)\b.{0,60}\b(?:information|details?|reading|guidance)\b"
    r"|\bsearching (?:for )?[\"'\u2018\u201c].{1,80}\bwill (?:provide|give|show|find)\b",
    re.IGNORECASE,
)


def claims_from(
    output: AnswerClaims, parts: list[AnswerSentence], most: int
) -> tuple[list[tuple[Claim, int, str]], int]:
    """(claim, sentence number, search query) for the statements that are really in the answer.

    Also returns how many usable statements were left out because there were more than ``most``.
    """
    texts = {s.number: spoken(s) for s in parts if not s.is_reference and not s.is_table_head}
    everything = " ".join(texts.values())
    kept: list[tuple[Claim, int, str]] = []
    for item in output.claims:
        said, wanted = texts.get(item.sentence, ""), set(terms(item.text))
        # The names that replace "it" come from elsewhere in the answer, but most words must be there.
        if not wanted or 2 * len(wanted & set(terms(said))) < len(wanted) or not numbers_shown(item.text, said):
            continue
        if (
            _POINTER.search(item.text)
            or _reversed(item.text, said)
            or any(wanted == set(terms(c.text)) for c, _, _ in kept)
        ):
            continue
        text = _named(without_conversion(" ".join(item.text.split())), item.subject.strip(), everything)
        category = ClaimCategory.HEALTH if _BODY.search(text) else item.category
        claim = Claim(text=text, category=category, importance=item.importance, found_by=READER.name)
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


# Small models call many of these "scientific", but somebody may act on them.
_BODY = re.compile(
    r"\d ?(?:mg|mcg|milligrams?|micrograms?)\b|\b(?:pregnan\w+|breastfe\w+|dos(?:e|es|age)|medicines?|medications?"
    r"|vaccin\w+|symptoms?|side effects?|blood (?:pressure|sugar)|diabet\w+|cancers?|vitamins?|insomnia|sleep"
    r"|caffeine|nicotine|your body)\b",
    re.IGNORECASE,
)


def _named(text: str, subject: str, answer: str) -> str:
    """Put the subject's name for an opening "It" or "Its", which small models leave in. Only a name in the answer."""
    opening = re.match(r"(it|they|he|she)\b|(its|their|his|her)\b", text, re.IGNORECASE)
    pronoun = re.fullmatch(r"(?i)it|its|they|their|he|she|his|her|this|that", subject)
    if not opening or not subject or pronoun or subject.lower() not in answer.lower():
        return text
    # "It protects the telescope" is not about the telescope, so the model took the wrong subject.
    if re.search(rf"\b{re.escape(subject.split()[-1])}\b", text[opening.end() :], re.IGNORECASE):
        return text
    owner = f"{subject}'" if subject.endswith("s") else f"{subject}'s"
    return (subject if opening.group(1) else owner) + text[opening.end() :]


# In metres, and in kilograms
_SIZES = (
    {"km": 1000, "mile": 1609.344, "m": 1, "foot": 0.3048, "cm": 0.01, "inch": 0.0254},
    {"kg": 1, "pound": 0.45359, "tonne": 1000},
)


def without_conversion(text: str) -> str:
    """Without the same measure in another unit: "6.5 metres (21.3 feet)" says one thing, not two.

    Sources round the second number in their own way. One that does not fit the first stays, to be checked.
    """

    def shorten(match: re.Match) -> str:
        one, other = measures_in(match[1]), measures_in(match[2])
        if len(one) != 1 or len(other) != 1:
            return match[0]
        (unit, values), (unit2, values2) = next(iter(one.items())), next(iter(other.items()))
        if unit == unit2 or len(values) != 1 or len(values2) != 1:
            return match[0]
        sizes = next((table for table in _SIZES if unit in table and unit2 in table), None)
        if not sizes:
            return match[0]
        size, size2 = min(values) * sizes[unit], min(values2) * sizes[unit2]
        return match[1] if abs(size - size2) <= 0.05 * abs(size) else match[0]

    return re.sub(r"(\d[\d.,]*(?: (?:thousand|million|billion))?[ -]?[A-Za-z]+) \((\d[^()]{1,40})\)", shorten, text)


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


_PLANNED = re.compile(
    r"\b(?:targeted|targeting|planned|scheduled|slated|expected|due|set|aims?|plans|hopes?) (?:to|for|on)\b"
    r"|\b(?:target|planned|scheduled|expected) (?:\w+ )?date\b|\bas the (?:\w+ )?date (?:for|of)\b|\bahead of\b"
    r"|\bsets? \w+ \d+ (?:launch|opening|release)\b|\bwill (?!not\b)[a-z]+",
    re.IGNORECASE,
)


def only_planned(claim: str, passage: str) -> bool:
    """Whether a passage only announced for a year what the claim says happened then. Plans change."""
    years = _years(claim)
    if not years or _PLANNED.search(claim):
        return False
    dated = [s for s in sentences(passage) if years & _years(s)]
    return bool(dated) and all(_PLANNED.search(s) for s in dated)


_HIGHEST = (
    "largest|biggest|highest|tallest|longest|oldest|fastest|smallest|hottest|coldest|deepest|heaviest|strongest|richest"
    "|youngest|shortest|lowest|busiest|deadliest|greatest|brightest|closest|nearest|only|best|worst|leading|main"
)
_SUPERLATIVE = re.compile(
    rf"\bthe (?:\w+ )?(?:most|least) [a-z]+|\b(?:the|its|[a-z]+'s) (?:\w+[ -])?(?:{_HIGHEST})\b", re.IGNORECASE
)
_ALSO_SUPERLATIVE = re.compile(
    r"\b(?:most|least|\w{2,}est|only|best|worst|leading|main|primary|top|record|first|unmatched|ever|"
    r"(?:no|any|every) other)\b",
    re.IGNORECASE,
)


def degree_shown(claim: str, passage: str) -> bool:
    """A passage that says "a cause" does not show "the most common cause"."""
    return not _SUPERLATIVE.search(claim) or _ALSO_SUPERLATIVE.search(passage) is not None


def cautious(answer: str, pair: Pair) -> Shows:
    """The judge's answer for a pair, made milder where the words themselves do not carry it."""
    claim, _, passage = pair
    if answer == Shows.ALL and not (numbers_shown(claim.text, passage) and outcome_shown(claim.text, passage)):
        return Shows.PART
    if answer == Shows.ALL and (only_planned(claim.text, passage) or not degree_shown(claim.text, passage)):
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


_MARKUP = re.compile(r"[\\`*_\[\]<>#|~$:]|\n|www\.")
MOST_WORDS = 8
_TWO_SOURCES = {ClaimCategory.HEALTH, ClaimCategory.LEGAL, ClaimCategory.FINANCIAL}


def well_sourced(claim: Claim, source_ids: Sequence[str], registry: SourceRegistry) -> bool:
    """Whether a statement that somebody may act on has a source of a known kind. Two blogs can repeat one mistake."""
    return claim.category not in _TWO_SOURCES or any(is_known(registry.get(i)) for i in source_ids)


def replaced(claim: Claim, wrong: str, right: str) -> tuple[Claim, str, str] | None:
    """The claim with other words in place of the wrong ones, and both words. None if they do not fit.

    This is only a suggestion. ``says`` and ``holds`` decide whether a source carries it.
    """
    wrong, right = (" ".join(w.split()).strip(" .,;\"'\u201c\u201d") for w in (wrong, right))
    if not wrong or not right or _MARKUP.search(wrong + right) or max(len(wrong), len(right)) > 80:
        return None
    # What the claim is about must stay: "painted Guernica", or at least "Louvre" when one word is wrong.
    # Words on both sides do not change: "six legs" and "eight legs".
    lost = set(terms(wrong)) - set(terms(right))
    kept = len(set(terms(claim.text)) - lost)
    if len(right.split()) > MOST_WORDS or kept < min(2, len(lost)) or not kept:
        return None
    place = find_once(claim.text, wrong)
    # "One" is in most passages without being an amount: "she won one of them".
    if not place or right.lower() == "one" or says(claim.text, right):
        return None
    # A year for a year, a number for a number, a name for a name.
    if bool(_years(wrong)) != bool(_years(right)) or bool(values_in(wrong)) != bool(values_in(right)):
        return None
    text = claim.text[: place.start()] + right + claim.text[place.end() :]
    return claim.model_copy(update={"text": text, "evidence": []}), wrong, right


def says(passage: str, words: str) -> bool:
    """Whether the words stand in a passage as whole words. "1912" is not in "1.1912" or "19123"."""
    return re.search(rf"(?<!\w)(?<!\d[.,]){re.escape(words)}(?!\w)(?![.,]\d)", passage, re.IGNORECASE) is not None


def holds(answer: str, pair: Pair, wrong: str) -> bool:
    """Whether the judge's answer about a corrected claim is a clear yes, by the rules for every other claim."""
    claim, source, passage = pair
    # "Canberra, not Sydney" denies the old claim, not the corrected one.
    passage = re.sub(
        rf",?\s*\b(?:and |but )?not (?:(?:in|on|by|a|an|the) )*{re.escape(wrong)}(?!\w)", "", passage, flags=re.I
    )
    pair = (claim, source, passage)
    return cautious(answer, pair) == Shows.ALL and not suspicious(answer, pair)


def _agree(one: str, other: str) -> bool:
    """Whether two sources mean the same: "1912" and "April 1912", "42 km" and "42.195 km", "42 km" and "26 miles"."""
    if one.lower() in other.lower() or other.lower() in one.lower():
        return True
    units, others = measures_in(one).keys(), measures_in(other).keys()
    if units and others and not units & others:
        return True
    return units == others and any(
        matches(a, values_in(y)) for x, y in ((one, other), (other, one)) for a in amounts_in(x)
    )


def settle(claim: Claim, found: list[tuple[str, str, str]], registry: SourceRegistry) -> Correction | None:
    """One correction from what each source gave as (source, wrong, right), or None if they do not agree."""
    if not found or any(not _agree(right, other) for _, _, right in found for _, _, other in found):
        return None
    _, wrong, right = min(found, key=lambda f: len(f[2]))
    ids = list(dict.fromkeys(source for source, _, _ in found))
    origins = registry.independent_origins([Evidence(source_id=i, quote="") for i in ids])
    # One page is not enough to tell somebody another dose or another law.
    if (claim.category in _TWO_SOURCES and len(origins) < 2) or not well_sourced(claim, ids, registry):
        return None
    return Correction(wrong=wrong, right=right, source_ids=ids)


def gives(claim: Claim, wrong: str, passage: str) -> bool:
    """Whether a passage gives the number that other sources call wrong, about the same thing and as a fact."""
    number = without_conversion(wrong)
    about = set(terms(claim.text)) - set(terms(wrong))
    return bool(values_in(number)) and any(
        says(sentence, number)
        and len(about & set(terms(sentence))) >= min(2, len(about))
        and not _MYTH.search(sentence)
        for sentence in sentences(passage)
    )


def agrees(answer: str, pair: Pair) -> bool:
    """Whether the judge sees a statement, or a part of it, in a passage that gives its number."""
    return cautious(answer, pair) in (Shows.ALL, Shows.PART) and not suspicious(answer, pair)


def explain_disagreement(correction: Correction, source_ids: Sequence[str]) -> str:
    one, other = ", ".join(dict.fromkeys(source_ids)), ", ".join(correction.source_ids)
    return (
        f"Sources disagree: [{one}] says \u201c{without_conversion(correction.wrong)}\u201d, [{other}] says "
        f"\u201c{correction.right}\u201d. They may count differently, so read the words below."
    )


def explain_correction(correction: Correction) -> str:
    ids = correction.source_ids
    who = "A source says" if len(ids) == 1 else f"{len(ids)} sources say"
    words = f"{who} \u201c{correction.right}\u201d, not \u201c{correction.wrong}\u201d"
    return f"{words} [{', '.join(ids)}]. Read the words below before you decide."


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
        if not well_sourced(claim, [e.source_id for e in supports], registry):
            return (
                f"{origins} sites say this {cited(supports)}, but none is known to be an official, scientific or "
                "medical source, a large newspaper or an encyclopedia. Look for one before you rely on it."
            )
        return f"Several sources say this {cited(supports)}, but too few of the pages could be read in full."
    if against:
        return (
            f"{cited(against)} says something else, but no official, scientific or medical source, large newspaper or "
            "encyclopedia does here. That is not enough to call the statement wrong."
        )
    if close:
        ids = ", ".join(dict.fromkeys(close))
        return f"No source says all of this. The closest says only part of it, or something like it [{ids}]."
    return "Nothing that was read confirms it. That does not make it false."
