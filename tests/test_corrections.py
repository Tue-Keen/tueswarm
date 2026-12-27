"""What is right instead: which words may replace the wrong ones, and the corrected copy of the answer."""

from __future__ import annotations

import pytest

from agents.answer_checker import holds, replaced, settle
from evals.score import KEY, corrections, table
from models.claim import Claim, Evidence
from models.opinion import Correction, Opinion
from models.source import Source
from reports.opinion import corrected_text
from tests.test_dashboard import open_page, text  # noqa: F401
from tests.test_second_opinion import GOOD, check, service, world  # noqa: F401
from tools.answer_text import replace_once, split_answer
from tools.citation_manager import SourceRegistry

TITANIC = "The Titanic sank in 1915"
MARATHON = "A marathon is about 26 kilometres long"


@pytest.mark.parametrize(
    ("claim", "passage", "wrong", "right", "becomes"),
    [
        (TITANIC, "She sank on 15 April 1912.", "1915", "1912", "The Titanic sank in 1912"),
        (TITANIC, "She sank on 15 April 1912.", "1915.", '"1912"', "The Titanic sank in 1912"),
        ("Spiders have six legs", "All spiders have eight legs.", "six", "eight", "Spiders have eight legs"),
        (MARATHON, "It is 42.195 km long.", "26 kilometres", "42.195 km", "A marathon is about 42.195 km long"),
        ("Sydney is the capital of Australia", "Its capital is Canberra.", "Sydney", "Canberra", None),
        # The right words must stand in the passage, as whole words.
        (TITANIC, "She sank long ago.", "1915", "1912", None),
        (TITANIC, "Ship number 19123.", "1915", "1912", None),
        (TITANIC, "It weighed 1.1912 kg.", "1915", "1912", None),
        # The wrong ones in the claim, once.
        (TITANIC, "She sank in 1912.", "1916", "1912", None),
        ("From 1915 to 1915", "In 1912.", "1915", "1912", None),
        # Like for like.
        (TITANIC, "The ship had 2,224 people on board.", "1915", "2,224", None),
        (TITANIC, "She sank in the Atlantic.", "1915", "the Atlantic", None),
        # Nothing to replace, everything replaced, or words that are more than words.
        (TITANIC, "The Titanic sank.", "1915", "", None),
        (TITANIC, "It was in 1912.", TITANIC, "It was in 1912", None),
        (TITANIC, "See [1912](http://bad.example).", "1915", "[1912](http://bad.example)", None),
        (
            TITANIC,
            "In 1912, as each of the many books about it says.",
            "1915",
            "1912, as each of the many books about it",
            None,
        ),
    ],
)
def test_words_that_may_be_replaced(claim, passage, wrong, right, becomes):
    if claim.startswith("Sydney"):
        becomes = "Canberra is the capital of Australia"
    new = replaced(Claim(text=claim), passage, wrong, right)
    assert (new[0].text if new else None) == becomes


@pytest.mark.parametrize(
    ("claim", "passage", "wrong", "answer", "expected"),
    [
        ("The Titanic sank in 1912", "The Titanic sank in April 1912.", "1915", "all", True),
        ("The Titanic sank in 1912", "The Titanic sank in April 1912.", "1915", "part", False),
        (
            "Canberra is the capital of Australia",
            "The capital of Australia is Canberra, not Sydney.",
            "Sydney",
            "all",
            True,
        ),
        ("Canberra is the capital of Australia", "It is a myth that Canberra is the capital.", "Sydney", "all", False),
        # The number of the passage with the unit of the claim.
        ("A marathon is about 26.2 kilometres long", "A marathon is 26.2 miles long.", "26", "all", False),
    ],
)
def test_a_corrected_claim_is_judged_like_any_other(claim, passage, wrong, answer, expected):
    assert holds(answer, (Claim(text=claim), "S1", passage), wrong) == expected


def settled(rights: list[str], **options) -> Correction | None:
    registry = SourceRegistry(9)
    claim = Claim(text=TITANIC, **options)
    found = []
    for number, right in enumerate(rights):
        source, _ = registry.add(
            Source(url=f"https://site{number}.example/a", title=f"Page {number}", content=f"{right} {number}")
        )
        claim.evidence.append(Evidence(source_id=source.id, quote=right, stance="contradicts", located=True))
        found.append((source.id, "1915", right))
    return settle(claim, found, registry)


def test_sources_must_agree():
    assert settled(["1912"]).right == "1912"
    both = settled(["April 1912", "1912"])
    assert both.right == "1912" and both.source_ids == ["S1", "S2"]
    assert settled(["42 km", "42.195 km"]) and settled(["42 km", "26 miles"])
    assert settled(["1912", "1911"]) is None and settled(["Canberra", "Melbourne"]) is None and settled([]) is None


def test_health_needs_two_sources():
    assert settled(["20 mg"], category="health") is None
    assert settled(["20 mg", "20 mg"], category="health")


def test_only_the_words_change_and_never_an_address():
    link = "https://a.example/titanic-1915"
    assert replace_once(f"It sank in 1915 ([a]({link})).", "1915", "1912") == f"It sank in 1912 ([a]({link}))."
    assert replace_once(f"It sank in 1915, see {link}", "1915", "1912") == f"It sank in 1912, see {link}"
    assert replace_once("1915 and 1915", "1915", "1912") is None and replace_once("Then", "1915", "1912") is None


def test_two_statements_with_the_same_mistake_change_it_once():
    right = Correction(wrong="1915", right="1912", source_ids=["S1"])
    opinion = Opinion(sentences=split_answer("# Ships\n\n- The Titanic sank in 1915.\n- It was big."))
    opinion.sentence_of = {"C1": 2, "C2": 2, "C3": 3}
    opinion.corrections = {"C1": right, "C2": right}
    assert corrected_text(opinion) == ("# Ships\n\n- The Titanic sank in 1912.\n- It was big.", 0)
    opinion.corrections["C3"] = right
    assert corrected_text(opinion)[1] == 1
    assert corrected_text(Opinion(sentences=opinion.sentences)) == ("", 0)


def test_a_whole_check_shows_what_is_right(service, open_page):  # noqa: F811
    run, result = check(service)
    assert result.opinion.corrections["C2"].right == "30%"
    assert "\u201c30%\u201d, not \u201c55%\u201d" in result.claims[1].explanation
    corrected, by_hand = corrected_text(result.opinion)
    assert "In 2019, 30% of commuters" in corrected and "55%" not in corrected and GOOD in corrected and not by_hand
    assert "In 2023, 42% of commuters" in corrected
    report = service.export(run.id, "md")[0].decode().split("## The answer, corrected")[1]
    assert "30%" in report and "55%" not in report.split("## Sources")[0]
    page = open_page(service, view="run", run=run.id)
    assert "Corrected answer" in text(page) and any("30% of commuters" in c.value for c in page.code)


@pytest.mark.parametrize(
    ("agent", "reply"),
    [
        ("Correction Agent", lambda p, n: "no idea"),
        ("Correction Agent", lambda p, n: {"answers": []}),
        ("Correction Agent", lambda p, n: {"answers": [{"pair": 1, "wrong": "55%", "right": "31%"}]}),
        ("Correction Agent", lambda p, n: {"answers": [{"pair": 99, "wrong": "55%", "right": "30%"}]}),
    ],
)
def test_without_a_sure_correction_the_statement_stays_contradicted(service, model, agent, reply):  # noqa: F811
    model.replies[agent] = reply
    run, result = check(service)
    assert result.claims[1].status == "CONTRADICTED" and not result.opinion.corrections
    assert "The answer, corrected" not in service.export(run.id, "md")[0].decode()


def test_a_correction_that_the_judge_does_not_see_is_dropped(service, model):  # noqa: F811
    first = model.replies["Fact Checking Agent"]
    model.replies["Fact Checking Agent"] = lambda p, n: (
        {"answers": [{"pair": 1, "shows": "part"}]} if "Claim: In 2019, 30%" in p else first(p, n)
    )
    _, result = check(service)
    assert not result.opinion.corrections


def test_corrections_are_scored_with_the_key():
    number = next(n for n, row in enumerate(KEY["history"], 1) if "Titanic" in row["text"])
    said = lambda new, at: {"text": "", "sentence": at, "mark": "Contradicted", "correction": new}  # noqa: E731
    saved = {"statements": [said("1912", number), said("1911", number), said("1300", 1), said("", 2)]}
    results = {"answers": {"history": {"marks": {}, "links": {}} | saved}}
    assert [c.split(":")[0] for c in corrections(results)] == ["Right", "To read", "Wrong"]
    assert "Corrections:" in table(results)
