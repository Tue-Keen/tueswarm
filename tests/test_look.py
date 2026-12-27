"""What the pages show of an answer and of sources, with words that try to be more than words."""

from __future__ import annotations

from app.components import look
from app.components.opinion import _proofread
from models.claim import Claim
from models.opinion import AnswerSentence, Correction, Opinion
from tests.test_corrections import TITANIC


def proof(text: str, wrong: str, right: str) -> str:
    opinion = Opinion(corrections={"C1": Correction(wrong=wrong, right=right, source_ids=["S1"])})
    return _proofread(AnswerSentence(number=1, text=text), [Claim(id="C1", text=TITANIC)], opinion)


def test_a_wrong_word_is_struck_out_beside_the_right_one():
    assert proof("It sank in 1915.", "1915", "1912") == "It sank in ~~1915~~ :blue[**1912**]."
    # Not clear which one is meant, so nothing is changed. The statement still has its mark.
    assert proof("1915 or 1915", "1915", "1912") == "1915 or 1915"
    assert proof("**It** sank in 1915.", "1915", "1912").count("**") == 2


def test_a_quote_cannot_bring_in_markup(monkeypatch):
    shown = []
    monkeypatch.setattr(look.st, "html", shown.append)
    look.quote("<img src=x onerror=alert(1)> & more")
    assert "<img" not in shown[0] and "&lt;img" in shown[0]


def test_the_tally_leaves_out_what_did_not_happen(monkeypatch):
    shown = []
    monkeypatch.setattr(look.st, "html", shown.append)
    look.tally({"Confirmed": 2, "Contradicted": 1, "Not checked": 0})
    assert "confirmed" in shown[0] and "not checked" not in shown[0]
