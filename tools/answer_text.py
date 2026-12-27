"""Takes a pasted answer apart: its sentences, its links, and which link belongs to which sentence.

No model is involved, and nothing is lost: joining the pieces again gives the answer as it was pasted.
"""

from __future__ import annotations

import re

from models.opinion import AnswerSentence

_TITLES = ("dr", "mr", "mrs", "ms", "prof", "st", "vs", "no", "fig", "al", "e.g", "i.e", "approx", "inc", "u.s", "u.k")
_LINE_START = re.compile(r"\s*(?:(?:[-*+\u2022]|#{1,6}|>|\d{1,3}[.)])\s+)*")
_NOTES = re.compile(r"(?:\[\^?\d{1,3}\])+")
_NEXT = re.compile(r"[.,;]?\s+(?=[\"\u201c*_]*[A-Z])")
_BREAK = re.compile(
    r"(?<=[.!?])(?:[\"\u201d')\]*_]|\[\^?\d[\d,\s\u2013-]*\])*\s+(?=[\"\u201c'(\[*_]*[A-Z0-9])"
    r"|(?<=[.!?])\s+(?=[(\[]*https?://)"
)
_MARKDOWN_LINK = re.compile(r"!?\[([^\[\]]*)\]\(\s*<?(https?://(?:[^\s()<>]|\([^\s()]*\))+)>?(?:\s+\"[^\"]*\")?\s*\)")
_BARE_LINK = re.compile(r"https?://[^\s<>\"'\]\[|`]+")
_DOI = re.compile(r"(?<![\w/.])(?:doi:\s*)?(10\.\d{4,9}/[^\s<>\"'\]\[|`]+)", re.IGNORECASE)
_NOTE = re.compile(r"\[\^?(\d{1,3}(?:\s*[,\u2013-]\s*\d{1,3})*)\](?!\()")
_NOTE_START = re.compile(r"^\s*(?:[-*]\s+)?(?:\[\^?(\d{1,3})\]:?|(\d{1,3})[.)])\s+(?=\S)")


def split_answer(text: str) -> list[AnswerSentence]:
    """The sentences in order. Each keeps the space, bullet or line break that stood before it."""
    found: list[AnswerSentence] = []
    lead = ""
    for line in re.findall(r"[^\n]*\n|[^\n]+$", text):
        start = _LINE_START.match(line).end()
        lead, rest = lead + line[:start], line[start:]
        for piece in [rest] if _cells(rest) else _detach(_pieces(rest)):
            body = piece.rstrip()
            if not body:
                lead += piece
                continue
            # "It rose. (source)" or "It rose. [1]": the last part belongs to the sentence before it.
            if found and "\n" not in lead and not _has_words(body):
                found[-1].text += lead + body
            else:
                found.append(AnswerSentence(number=len(found) + 1, lead=lead, text=body))
            lead = piece[len(body) :]
    if lead and found:
        found[-1].tail = lead
    _attach_links(found)
    _read_tables(found)
    return found


def join_answer(sentences: list[AnswerSentence]) -> str:
    return "".join(s.lead + s.text + s.tail for s in sentences)


def _pieces(line: str) -> list[str]:
    pieces, start = [], 0
    for match in _BREAK.finditer(line):
        before = re.split(r"[^\w.]", line[max(start, match.start() - 12) : match.start()])[-1][:-1].lower()
        # "Dr. Smith" and "J. Smith" are not the end of a sentence.
        if before in _TITLES or re.fullmatch(r"[a-z]", before):
            continue
        pieces.append(line[start : match.end()])
        start = match.end()
    return [*pieces, line[start:]]


def _detach(pieces: list[str]) -> list[str]:
    """Split "(source) Then it fell." so that the source can stay with the sentence before it."""
    apart = pieces[:1]
    for piece in pieces[1:]:
        following = _NEXT.match(piece, _citation_end(piece))
        end = following.end() if following else 0
        apart += [p for p in (piece[:end], piece[end:]) if p]
    return apart


def _citation_end(piece: str) -> int:
    """Where a source in brackets at the start of a text ends, or 0."""
    if notes := _NOTES.match(piece):
        return notes.end()
    depth = 0
    for place, char in enumerate(piece if piece.startswith("(") else ""):
        depth += (char == "(") - (char == ")")
        if not depth:
            return place + 1 if "http" in piece[:place] else 0
    return 0


def _cells(line: str) -> list[str]:
    """The cells of a table row, as Markdown or as a copied table with tabs. Empty if it is no row."""
    line = line.strip(" \n")
    if re.fullmatch(r"\|.+\|", line):
        return [c.strip() for c in re.split(r"(?<!\\)\|", line[1:-1])]
    return [c.strip() for c in line.split("\t")] if "\t" in line.strip() else []


def _read_tables(sentences: list[AnswerSentence]) -> None:
    """Give each row of a table the names of its columns, so that it can be understood without the rest."""
    place = 0
    while place < len(sentences):
        end = place + 1
        while end < len(sentences) and _cells(sentences[end].text) and sentences[end].lead.count("\n") == 1:
            end += 1
        table = sentences[place:end]
        rows = [_cells(s.text) for s in table]
        place = end
        ruled = len(rows) > 2 and all(re.fullmatch(r":?-+:?", c) for c in rows[1])
        if not rows[0] or not (ruled or (len(rows) > 1 and "\t" in table[0].text)):
            continue
        # An empty first cell is lost where a copied table begins with a tab.
        head = ([""] if len(rows[0]) == len(rows[-1]) - 1 else []) + rows[0]
        for number, (sentence, cells) in enumerate(zip(table, rows, strict=True)):
            if number < 1 + ruled:
                sentence.is_table_head = True
            elif len(cells) == len(head) or (not ruled and len(cells) == len(head) - 1):
                # Without rules, an empty last cell is only a tab at the end of the line.
                sentence.row = _row_in_words(head, cells + [""] * (len(head) - len(cells)))


def _row_in_words(head: list[str], cells: list[str]) -> str:
    # "1953" alone could be anything, but "Year 1953" could not.
    label = f"{head[0]} {cells[0]}" if re.match(r"\W?\d", cells[0]) else cells[0]
    told = [f"{name}: {cell}" if name else cell for name, cell in zip(head[1:], cells[1:], strict=True) if cell]
    return readable(f"{label}. {'; '.join(told)}" if label.strip() else "; ".join(told))


def _has_words(text: str) -> bool:
    linked = _MARKDOWN_LINK.sub(" ", text)
    plain = _NOTE.sub(" ", _BARE_LINK.sub(" ", linked))
    if plain != text:
        plain = re.sub(r"(?i)\b(?:sources?|see|link|via|from|read more|ref(?:erence)?s?)\b", " ", plain)
    return re.search(r"[^\W_]", plain) is not None


def links_in(text: str) -> list[str]:
    """The addresses in a text, each once. A bare DOI counts as a link to doi.org."""
    urls = [m.group(2) for m in _MARKDOWN_LINK.finditer(text)]
    rest = _MARKDOWN_LINK.sub(" ", text)
    urls += [_trim(u) for u in _BARE_LINK.findall(rest)]
    urls += [f"https://doi.org/{_trim(d)}" for d in _DOI.findall(_BARE_LINK.sub(" ", rest))]
    return list(dict.fromkeys(urls))


def _trim(url: str) -> str:
    """Without the punctuation of the sentence around it. A bracket that the address opened stays."""
    while url and (url[-1] in ".,;:!?*_\u201d\u2019" or (url[-1] == ")" and url.count(")") > url.count("("))):
        url = url[:-1]
    return url


def _attach_links(sentences: list[AnswerSentence]) -> None:
    """Give each sentence its links, also those it refers to with a number such as [2]."""
    used = {n for s in sentences for n in _notes(s.text)}
    listed: dict[int, list[str]] = {}
    for sentence in sentences:
        sentence.links = links_in(sentence.text)
        # A list marker is in the lead: "1. Title https://..."
        line = sentence.lead.rpartition("\n")[2] + sentence.text
        start = _NOTE_START.match(line)
        if start and sentence.links:
            number = int(start.group(1) or start.group(2))
            if start.group(1) or number in used:
                listed.setdefault(number, []).extend(sentence.links)
                sentence.is_reference = True
    for sentence in sentences:
        if not sentence.is_reference:
            noted = [u for n in _notes(sentence.text) for u in listed.get(n, [])]
            sentence.links = list(dict.fromkeys([*sentence.links, *noted]))


def find_once(text: str, words: str) -> re.Match | None:
    """Where the words stand in a text, if they stand there exactly once. "19" is not in "1915" or "3.19"."""
    found = list(re.finditer(rf"(?<![\w])(?<!\d[.,]){re.escape(words)}(?!\w)(?![.,]\d)", text, re.IGNORECASE))
    return found[0] if len(found) == 1 else None


def replace_once(text: str, wrong: str, right: str) -> str | None:
    """A sentence with some words replaced, or None if it is not clear where. Addresses stay as they are."""
    addresses = [m.span(2) for m in _MARKDOWN_LINK.finditer(text)] + [m.span() for m in _BARE_LINK.finditer(text)]
    hidden = list(text)
    for start, end in addresses:
        hidden[start:end] = "\0" * (end - start)
    place = find_once("".join(hidden), wrong)
    return text[: place.start()] + right + text[place.end() :] if place else None


def _notes(text: str) -> list[int]:
    """The numbers in "[1]", "[1, 3]" and "[2-4]"."""
    numbers: list[int] = []
    for group in _NOTE.findall(text):
        for part in group.split(","):
            ends = [int(n) for n in re.findall(r"\d+", part)]
            if ends and ends[-1] - ends[0] <= 20:
                numbers += range(ends[0], ends[-1] + 1)
    return numbers


def spoken(sentence: AnswerSentence) -> str:
    """A sentence as a person reads it, or a row of a table in words."""
    return sentence.row or readable(sentence.text)


def readable(text: str) -> str:
    """A sentence as a person reads it: link text without the address, and no Markdown marks."""
    text = _MARKDOWN_LINK.sub(r"\1", text)
    text = _BARE_LINK.sub(lambda m: m.group()[len(_trim(m.group())) :], text)
    text = _NOTE.sub("", text)
    text = re.sub(r"\*\*|__|`", "", text)
    text = re.sub(r"\(\s*\)|\[\s*\]", "", text)
    return re.sub(r"\s+([.,;:!?])", r"\1", re.sub(r"\s+", " ", text)).strip()
