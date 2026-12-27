"""What is right instead: which words may replace the wrong ones, and the corrected copy of the answer."""

from __future__ import annotations

import re

import pytest

from agents.answer_checker import agrees, gives, holds, replaced, says, settle
from evals.score import KEY, corrections, table
from models.claim import Claim, Evidence
from models.opinion import Correction, Opinion
from models.source import Source
from orchestration.second_opinion import SecondOpinionWorkflow
from reports.opinion import corrected_text
from tests.test_dashboard import open_page, text  # noqa: F401
from tests.test_second_opinion import GOOD, check, service, world  # noqa: F401
from tools.answer_text import replace_once, split_answer
from tools.citation_manager import SourceRegistry

TITANIC = "The Titanic sank in 1915"
MARATHON = "A marathon is about 26 kilometres long"


@pytest.mark.parametrize(
    ("claim", "wrong", "right", "becomes"),
    [
        (TITANIC, "1915", "1912", "The Titanic sank in 1912"),
        (TITANIC, "1915.", '"1912"', "The Titanic sank in 1912"),
        ("Spiders have six legs", "six", "eight", "Spiders have eight legs"),
        (MARATHON, "26 kilometres", "42.195 km", "A marathon is about 42.195 km long"),
        ("Sydney is the capital of Australia", "Sydney", "Canberra", "Canberra is the capital of Australia"),
        ("Vincent van Gogh painted Guernica", "Vincent van Gogh", "Picasso", "Picasso painted Guernica"),
        ("The Louvre is in London", "London", "Paris", "The Louvre is in Paris"),
        ("Spiders have six legs.", "six legs", "eight legs", "Spiders have eight legs."),
        ("Dolphins are fish.", "Dolphins are fish", "Sharks are", None),
        (
            "The speed of light is about 300,000 kilometres per hour",
            "300,000 kilometres per hour",
            "300,000 kilometres per second",
            "The speed of light is about 300,000 kilometres per second",
        ),
        # The wrong words must stand in the claim, once.
        (TITANIC, "1916", "1912", None),
        ("From 1915 to 1915", "1915", "1912", None),
        # Like for like.
        (TITANIC, "1915", "2,224", None),
        (TITANIC, "1915", "the Atlantic", None),
        ("Marie Curie won three Nobel Prizes", "three", "one", None),
        # Nothing to replace, everything replaced, or words that are more than words.
        (TITANIC, "1915", "", None),
        (TITANIC, TITANIC, "It was in 1912", None),
        (TITANIC, "1915", "[1912](http://bad.example)", None),
        (TITANIC, "1915", "1912, as each of the many books about it", None),
    ],
)
def test_words_that_may_be_replaced(claim, wrong, right, becomes):
    new = replaced(Claim(text=claim), wrong, right)
    assert (new[0].text if new else None) == becomes


def test_the_right_words_must_stand_in_the_source():
    assert says("She sank on 15 April 1912.", "1912") and says("It is 42.195 km long", "42.195 KM")
    assert not any(says(text, "1912") for text in ("She sank long ago.", "Ship 19123.", "It weighed 1.1912 kg."))


@pytest.mark.parametrize(
    ("claim", "passage", "wrong", "answer", "expected"),
    [
        ("The Titanic sank in 1912", "The Titanic sank in April 1912.", "1915", "all", True),
        ("The Titanic sank in 1912", "The Titanic sank in April 1912.", "1915", "part", False),
        ("Canberra is the capital", "The capital is Canberra, not Sydney.", "Sydney", "all", True),
        ("Canberra is the capital of Australia", "It is a myth that Canberra is the capital.", "Sydney", "all", False),
        # The number of the passage with the unit of the claim.
        ("A marathon is about 26.2 kilometres long", "A marathon is 26.2 miles long.", "26", "all", False),
    ],
)
def test_a_corrected_claim_is_judged_like_any_other(claim, passage, wrong, answer, expected):
    assert holds(answer, (Claim(text=claim), "S1", passage), wrong) == expected


def settled(rights: list[str], sites: tuple[str, ...] = (), **options) -> Correction | None:
    registry = SourceRegistry(9)
    claim = Claim(text=TITANIC, **options)
    found = []
    for number, right in enumerate(rights):
        site = sites[number] if number < len(sites) else f"site{number}.example"
        source, _ = registry.add(Source(url=f"https://{site}/a", title=f"Page {number}", content=f"{right} {number}"))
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
    assert settled(["20 mg"], category="health") is None and settled(["8"], category="scientific")
    assert settled(["20 mg"], ("www.nhs.uk",), category="health") is None
    assert settled(["20 mg", "20 mg"], ("www.nhs.uk",), category="health")
    # Two sites that nobody answers for may have copied one mistake.
    assert settled(["20 mg", "20 mg"], category="health") is None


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


def test_a_better_passage_is_found_and_shown(service, model):  # noqa: F811
    """The judge doubts because of a passage that says nothing useful. The page also says what is right."""
    first = model.replies["Fact Checking Agent"]

    def judge(prompt: str, call: int) -> dict:
        if "Claim: In 2019, 55%" not in prompt:
            return first(prompt, call)
        pairs = re.findall(r"Pair (\d+)\. Claim: (.*)\nSource: .*\nPassage: (.*)", prompt)
        poor = [(n, "contradicts" if "55%" in c and "30%" not in p else "nothing") for n, c, p in pairs]
        return {"answers": [{"pair": int(n), "shows": shows} for n, shows in poor]}

    model.replies["Fact Checking Agent"] = judge
    _, result = check(service)
    wrong = result.claims[1]
    assert wrong.status == "CONTRADICTED" and result.opinion.corrections["C2"].right == "30%"
    assert wrong.evidence and all("30%" in e.quote and e.located for e in wrong.evidence)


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


BRIDGE = "The Brooklyn Bridge's total length is 5,989 feet (1,825 meters), and its central span measures 1,595.5 feet."
ONE = "The Brooklyn Bridge, one of the oldest suspension bridges, stretches 5,989 feet over the East River."
OTHER = "The Department of Transportation gives the total length of the bridge and its approaches as 6,016 feet."


@pytest.mark.parametrize(
    ("claim", "wrong", "passage", "expected"),
    [
        (BRIDGE, "5,989 feet (1,825 meters)", ONE, True),  # Two real pages, of which only one was believed
        (BRIDGE, "5,989 feet (1,825 meters)", OTHER, False),
        (BRIDGE, "5,989 feet (1,825 meters)", "The mountain is 5,989 feet high.", False),
        (TITANIC, "1915", "It is a myth that the Titanic sank in the Atlantic in 1915.", False),
        ("Sydney is the capital of Australia", "Sydney", "Sydney is the capital of Australia.", False),
    ],
)
def test_a_page_that_gives_the_number_called_wrong(claim, wrong, passage, expected):
    assert gives(Claim(text=claim), wrong, passage) == expected


def test_the_judge_must_see_it_too():
    pair = (Claim(text=BRIDGE), "S3", ONE)
    assert agrees("part", pair) and not agrees("nothing", pair) and not agrees("contradicts", pair)


@pytest.mark.parametrize(("seen", "status"), [("part", "PARTIALLY_VERIFIED"), ("nothing", "CONTRADICTED")])
def test_nothing_is_corrected_when_sources_disagree(service, model, monkeypatch, seen, status):  # noqa: F811
    """Another page that was read gives the 55% that the first page contradicts."""
    first, says_55 = model.replies["Fact Checking Agent"], "In 2019, 55% of commuters in Norland cycled to work."

    def judge(prompt: str, call: int) -> dict:
        pairs = re.findall(r"Pair (\d+)\. Claim: (.*)\nSource: .*\nPassage: (.*)", prompt)
        backing = [{"pair": int(n), "shows": seen} for n, c, p in pairs if "55%" in c and "55%" in p]
        return {"answers": backing} if backing else first(prompt, call)

    find = SecondOpinionWorkflow._backed

    def with_another_page(self, corrected):
        page = Source(url="https://other.example/a", title="Other page", content=says_55, content_status="full_text")
        self.registry.add(page)
        return find(self, corrected)

    model.replies["Fact Checking Agent"] = judge
    monkeypatch.setattr(SecondOpinionWorkflow, "_backed", with_another_page)
    _, result = check(service)
    claim = result.claims[1]
    assert claim.status == status
    assert ("C2" in result.opinion.corrections) == (seen == "nothing")
    assert ("Sources disagree" in claim.explanation) == (seen == "part")
    assert {e.stance for e in claim.evidence} == ({"supports", "contradicts"} if seen == "part" else {"contradicts"})
