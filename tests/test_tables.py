"""Tables in an answer, in the shapes that ChatGPT gives them."""

from __future__ import annotations

import pytest

from agents.answer_checker import claims_from, reading_task
from models.opinion import AnswerClaims, Correction, Opinion
from reports.opinion import corrected_answer, corrected_text
from tools.answer_text import join_answer, split_answer, spoken

MARKDOWN = """Three mountains:

| Feature | Mount Everest | K2 |
|:---|---:|---|
| **Height** | 8,849 m | 8,611 m |
| First climbers | E. Hillary. T. Norgay | [A. Compagnoni](https://a.example/k2) |

Notes follow."""
COPIED = "Mountain\tHeight\tFirst ascent\nMount Everest\t8,849 m\t1953\nK2\t8,611 m\t\n\nNotes follow."


def rows(text: str) -> list[str]:
    return [spoken(s) for s in split_answer(text) if s.row]


def test_a_row_says_what_its_columns_are():
    assert rows(MARKDOWN) == [
        "Height. Mount Everest: 8,849 m; K2: 8,611 m",
        "First climbers. Mount Everest: E. Hillary. T. Norgay; K2: A. Compagnoni",
    ]
    assert rows(COPIED) == ["Mount Everest. Height: 8,849 m; First ascent: 1953", "K2. Height: 8,611 m"]
    assert rows("| Year | Event |\n|---|---|\n| 1953 | First ascent |") == ["Year 1953. Event: First ascent"]
    assert rows("\tEverest\tK2\nHeight\t8,849 m\t8,611 m") == ["Height. Everest: 8,849 m; K2: 8,611 m"]


@pytest.mark.parametrize(
    "text", [MARKDOWN, COPIED, "a\tb", "| just | a line |", "|---|", "| a | b |\n|---|---|\n| c |"]
)
def test_nothing_is_lost(text):
    assert join_answer(split_answer(text)) == text


@pytest.mark.parametrize("text", ["It fell | it rose", "| just | a line |", "One\ttab in a sentence."])
def test_other_lines_are_no_tables(text):
    assert not rows(text) and not any(s.is_table_head for s in split_answer(text))


def test_links_stay_with_their_row_and_the_head_is_not_read():
    parts = split_answer(MARKDOWN)
    assert [s.links for s in parts if s.row] == [[], ["https://a.example/k2"]]
    task = reading_task(parts, "", 5)
    assert "Mount Everest: 8,849 m" in task and "Feature" not in task and "---" not in task


def test_a_cell_can_become_a_statement_and_be_corrected():
    parts = split_answer(MARKDOWN.replace("8,849", "8,749"))
    number = next(s.number for s in parts if "8,749" in s.text)
    told = {"sentence": number, "text": "Mount Everest is 8,749 m high", "subject": "Mount Everest"}
    [(claim, at, _)], _ = claims_from(AnswerClaims(claims=[told]), parts, 5)
    assert at == number and claim.text == "Mount Everest is 8,749 m high"
    opinion = Opinion(sentences=parts, sentence_of={"C1": number})
    opinion.corrections["C1"] = Correction(wrong="8,749 m", right="8,849 m", source_ids=["S1"])
    assert corrected_text(opinion)[0] == MARKDOWN
    assert "Mount Everest: 8,849 m" in spoken(corrected_answer(opinion)[0][number - 1])
