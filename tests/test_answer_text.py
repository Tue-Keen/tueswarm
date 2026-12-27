"""Taking a pasted answer apart without a model."""

from __future__ import annotations

import pytest
from hypothesis import given
from hypothesis import strategies as st

from tools.answer_text import join_answer, links_in, readable, split_answer


def parts(text: str) -> list[str]:
    return [s.text for s in split_answer(text)]


PIECES = st.sampled_from(
    [
        "It rose.",
        " ",
        "\n",
        "- ",
        "1. ",
        "[1]",
        "[2]: ",
        "https://a.example/x",
        "(",
        ")",
        "Dr. Li",
        "5.5%",
        "**",
        "?",
        "[a](https://b.example)",
    ]
)


@given(st.one_of(st.text(), st.lists(PIECES).map("".join)))
def test_nothing_is_lost(text):
    found = split_answer(text)
    if found:
        assert join_answer(found) == text
    assert [s.number for s in found] == list(range(1, len(found) + 1))


def test_sentences_bullets_and_titles():
    text = "## Facts\nDr. Li of the U.S. office agreed. It was 5.5% in 2023! Was it?\n- One.\n2. Two"
    assert parts(text) == [
        "Facts",
        "Dr. Li of the U.S. office agreed.",
        "It was 5.5% in 2023!",
        "Was it?",
        "One.",
        "Two",
    ]


@pytest.mark.parametrize(
    "text",
    [
        "It rose by 4%. ([Source](https://a.example/x)) Then it fell.",
        "It rose by 4%. https://a.example/x\nThen it fell.",
        "It rose by 4% ([a.example](https://a.example/x)). Then it fell.",
        "It rose by 4%.[1] Then it fell.\n\n[1]: https://a.example/x",
        "It rose by 4% [1]. Then it fell.\n\nSources\n1. The rise, https://a.example/x",
    ],
)
def test_a_link_belongs_to_the_sentence_before_it(text):
    first, second, *_ = split_answer(text)
    assert first.links == ["https://a.example/x"] and second.links == []
    assert readable(first.text).startswith("It rose by 4%") and "a.example/x" not in readable(first.text)


def test_a_numbered_list_with_links_is_not_a_list_of_references():
    first, second = split_answer("1. Apples are red https://a.example\n2. Pears are green https://b.example")
    assert not first.is_reference and first.links == ["https://a.example"] and second.links == ["https://b.example"]


def test_readable_leaves_no_half_bracket():
    assert readable("Cars were banned (https://a.example/x).") == "Cars were banned."


def test_note_ranges():
    refs = "".join(f"\n[{n}] https://a.example/{n}" for n in range(1, 5))
    assert split_answer("Many agree [1, 3-4]." + refs)[0].links == [f"https://a.example/{n}" for n in (1, 3, 4)]


def test_links_in():
    text = (
        'See https://a.example/b_(c), (https://a.example/d). [x](https://a.example/e_(f) "T") doi:10.1234/ABC.5. '
        "https://doi.org/10.1234/xyz"
    )
    assert links_in(text) == [
        "https://a.example/e_(f)",
        "https://a.example/b_(c)",
        "https://a.example/d",
        "https://doi.org/10.1234/xyz",
        "https://doi.org/10.1234/ABC.5",
    ]
