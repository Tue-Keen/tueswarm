"""The second opinion as a document: what was found, the links, and the answer with a mark after each checked part."""

from __future__ import annotations

from collections import Counter

from models.claim import Claim, VerificationStatus
from models.opinion import AnswerSentence, CheckedLink, LinkState, Opinion, Shows
from models.report import ResearchResult
from tools.answer_text import join_answer, replace_once, spoken
from tools.citation_manager import format_reference, link_citations
from tools.source_evaluator import DISCLAIMER

S = VerificationStatus
LABELS = {
    S.VERIFIED: "Confirmed",
    S.PARTIALLY_VERIFIED: "Partly confirmed",
    S.CONTRADICTED: "Contradicted",
    S.UNVERIFIED: "No support found",
}
NOT_CHECKED = "Not checked"
ORDER = ["Contradicted", "No support found", "Partly confirmed", "Confirmed", NOT_CHECKED]
LINK_LABELS = {LinkState.READ: "Opened", LinkState.MISSING: "Does not exist", LinkState.UNREAD: "Could not be read"}
SHOWS = {
    Shows.ALL: "The page says this",
    Shows.PART: "The page says part of this, or something close to it",
    Shows.DIFFERS: "The page says something else",
    Shows.NOTHING: "This was not found on the page",
}
NOTE = (
    "Sentences without a mark were not checked. They may be opinions or advice, or less important statements. "
    "No support found does not mean false, and a confirmed statement can still be wrong if its sources are."
)

CORRECTED_NOTE = (
    "Only words that a source contradicts were replaced, with the words of that source. Statements without support "
    "are still in it, and its links are the old ones. Read it before you use it."
)


def label(claim: Claim) -> str:
    return LABELS.get(claim.status, NOT_CHECKED) if claim.checked else NOT_CHECKED


def plain(text: str) -> str:
    """Show text literally instead of as Markdown."""
    for char in "\\`*_[]<>#|~":
        text = text.replace(char, "\\" + char)
    return text


def headline(result: ResearchResult) -> str:
    """The counts, in words. No single score, because it would say more than is known."""
    counts = Counter(label(c) for c in result.claims)
    total = len(result.claims)
    if not total:
        text = "No statement in this answer could be checked"
    else:
        parts = [f"{counts[name]} {name.lower()}" for name in reversed(ORDER) if counts[name]]
        text = f"{total} statement{'' if total == 1 else 's'} looked up: {', '.join(parts)}"
    states = Counter(k.state for k in result.opinion.links)
    if links := len(result.opinion.links):
        text += f". {links} link{'' if links == 1 else 's'}: {states[LinkState.READ]} opened"
        if states[LinkState.MISSING]:
            text += f", {states[LinkState.MISSING]} not existing"
        if states[LinkState.UNREAD]:
            text += f", {states[LinkState.UNREAD]} unreadable for this software"
    return text + "."


def claims_of(opinion: Opinion, claims: list[Claim]) -> dict[int, list[Claim]]:
    """The checked statements of each sentence, by its number."""
    found: dict[int, list[Claim]] = {}
    for claim in claims:
        found.setdefault(opinion.sentence_of.get(claim.id, 0), []).append(claim)
    return found


def corrected_answer(opinion: Opinion) -> tuple[list[AnswerSentence], int]:
    """The sentences of the answer with the corrections in them, and how many corrections have to be made by hand."""
    sentences = [s.model_copy() for s in opinion.sentences]
    done: set[tuple[int, str, str]] = set()
    by_hand = 0
    for key, correction in opinion.corrections.items():
        number = opinion.sentence_of[key]
        change = (number, correction.wrong.lower(), correction.right.lower())
        if change in done:
            continue
        text = replace_once(sentences[number - 1].text, correction.wrong, correction.right)
        if text is None:
            by_hand += 1
        else:
            sentences[number - 1].text = text
            row = replace_once(sentences[number - 1].row, correction.wrong, correction.right)
            sentences[number - 1].row = row or sentences[number - 1].row
            done.add(change)
    return (sentences if done else []), by_hand


def corrected_text(opinion: Opinion) -> tuple[str, int]:
    """The corrected answer as it was pasted, with its links and marks. Empty if nothing in it was changed."""
    sentences, by_hand = corrected_answer(opinion)
    return join_answer(sentences).strip(), by_hand


def by_hand_note(count: int) -> str:
    return f"{count} more correction{'' if count == 1 else 's'} could not be placed. See the statements."


def unfit_links(result: ResearchResult) -> list[tuple[CheckedLink, Claim]]:
    """Links whose page, though it was read, does not show the statement beside it."""
    claims = {c.id: c for c in result.claims}
    return [
        (link, claims[key])
        for link in result.opinion.links
        for key, shows in link.shows.items()
        if shows in (Shows.NOTHING, Shows.DIFFERS) and key in claims
    ]


def render_opinion(result: ResearchResult, warnings: list[str] | None = None) -> str:
    opinion = result.opinion
    sources = {s.id: s for s in result.sources}
    parts = ["# Second opinion", headline(result), f"*{NOTE}*"]
    if result.claims:
        parts.append("## What was found")
    for claim in sorted(result.claims, key=lambda c: ORDER.index(label(c))):
        parts.append(f"**{label(claim)}:** {plain(claim.text)}")
        parts.append(claim.explanation)
        quotes = [
            f"- {'Supports' if e.stance == 'supports' else 'Contradicts'} [{e.source_id}]: \u201c{plain(e.quote)}\u201d"
            for e in claim.evidence
        ]
        if quotes:
            parts.append("\n".join(quotes))
    if opinion.links:
        parts.append("## The answer's links")
        texts = {c.id: c.text for c in result.claims}
        for link in opinion.links:
            lines = [f"- **{LINK_LABELS[link.state]}:** `{link.url}` {plain(link.note)}".rstrip()]
            lines += [f"    - {SHOWS[v]}: {plain(texts[k])}" for k, v in link.shows.items() if k in texts]
            parts.append("\n".join(lines))
    parts.append("## The answer, marked")
    by_sentence = claims_of(opinion, result.claims)
    text = ""
    for sentence in (s for s in opinion.sentences if not s.is_table_head):
        marks = "".join(f" **({label(c)})**" for c in by_sentence.get(sentence.number, []))
        gap = "\n\n" if "\n" in sentence.lead else " " if text else ""
        text += f"{gap}{plain(spoken(sentence))}{marks}"
    parts.append(text)
    corrected, by_hand = corrected_answer(opinion)
    if corrected:
        text = ""
        for sentence in (s for s in corrected if not s.is_table_head):
            gap = "\n\n" if "\n" in sentence.lead else " " if text else ""
            text += f"{gap}{plain(spoken(sentence))}"
        note = f"{CORRECTED_NOTE} {by_hand_note(by_hand)}" if by_hand else CORRECTED_NOTE
        parts += ["## The answer, corrected", f"*{note}*", text]
    if warnings:
        parts += ["## Warnings", "\n".join(f"- {plain(w)}" for w in warnings)]
    if sources:
        parts += ["## Sources", f"*{DISCLAIMER}*", "\n".join(f"- {format_reference(s)}" for s in sources.values())]
    document = "\n\n".join(parts)
    return link_citations(document, sources) + "\n"
