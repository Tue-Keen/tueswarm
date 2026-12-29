"""Rules for what real answers of ChatGPT and Gemma got wrong marks for."""

from __future__ import annotations

import pytest

from agents.answer_checker import cautious, claims_from, well_sourced, without_conversion
from models.claim import Claim
from models.opinion import AnswerClaims
from models.source import Source
from tests.test_second_opinion import CLAIMS, check, service, world  # noqa: F401
from tools.answer_text import split_answer
from tools.citation_manager import SourceRegistry

LAUNCH = "The James Webb Space Telescope was launched in December 2021."
SLEEP = "Consuming caffeine too close to bedtime is the most common cause of sleep disruption."


@pytest.mark.parametrize(
    ("claim", "passage", "expected"),
    [
        (LAUNCH, "ESA and NASA have defined 18 December 2021 as the target launch date for the flight.", "part"),
        (LAUNCH, "NASA has confirmed December 24, 2021 as the launch date for the delayed telescope.", "part"),
        (LAUNCH, "The telescope arrives in French Guiana ahead of December 18, 2021 launch.", "part"),
        (LAUNCH, "The telescope will launch in December 2021.", "part"),
        (LAUNCH, "The telescope was launched on 25 December 2021 on an Ariane 5 rocket.", "all"),
        (LAUNCH, "It was planned for 2007. The launch came on 25 December 2021.", "all"),
        ("The telescope is scheduled to launch in 2027", "It is scheduled to launch in 2027.", "all"),
        (SLEEP, "Caffeine close to bedtime impairs sleep. Sensitivity varies.", "part"),
        (SLEEP, "Caffeine late in the day is the leading cause of disrupted sleep.", "all"),
        ("Webb is the largest space telescope", "It is the biggest telescope ever sent to space.", "all"),
        ("Webb is the largest space telescope", "It is a large space telescope.", "part"),
        ("For most healthy adults, 400 mg a day is safe", "Healthy adults can have 400 mg a day.", "all"),
    ],
)
def test_the_words_must_carry_the_whole_claim(claim, passage, expected):
    assert cautious("all", (Claim(text=claim), "S1", passage)) == expected


@pytest.mark.parametrize(
    "text",
    [
        "Source: Mayo Clinic: Caffeine uses and side effects",
        "For more detailed information regarding safe intake levels, you can refer to the Mayo Clinic.",
        "For the most comprehensive and up-to-date information on its findings, you can refer to NASA's official pages.",
        "Searching 'NASA James Webb Space Telescope' will provide the primary source.",
    ],
)
def test_a_pointer_to_a_source_is_no_statement(text):
    told = AnswerClaims(claims=[{"sentence": 1, "text": text, "subject": "it"}])
    assert not claims_from(told, split_answer(text), 5)[0]


@pytest.mark.parametrize("text", ["The source of the Nile is in Burundi.", "Searching for gold will cost 500 dollars."])
def test_a_statement_with_such_words_is_kept(text):
    told = AnswerClaims(claims=[{"sentence": 1, "text": text, "subject": "it"}])
    assert claims_from(told, split_answer(text), 5)[0]


@pytest.mark.parametrize(
    ("text", "short"),
    [
        ("The mirror is 6.5 metres (21.3 feet) in diameter", "The mirror is 6.5 metres in diameter"),
        ("It is 5,989 feet (1,825 meters) long", "It is 5,989 feet long"),
        ("It is 6.5 metres (31.3 feet) wide", "It is 6.5 metres (31.3 feet) wide"),
        ("It is 100 km (in 2 hours) away", "It is 100 km (in 2 hours) away"),
        ("It weighs 70 kg (154 pounds)", "It weighs 70 kg"),
        ("It weighs 70 kg (70 metres)", "It weighs 70 kg (70 metres)"),
        ("Launched in 2021 (12 years late)", "Launched in 2021 (12 years late)"),
    ],
)
def test_the_same_measure_in_another_unit_is_said_once(text, short):
    assert without_conversion(text) == short


def test_a_wrong_subject_is_not_put_in():
    answer = "The Webb Telescope has a five-layer sunshield. It protects the telescope from heat."
    told = {"sentence": 2, "text": "It protects the telescope from heat", "subject": "Webb Telescope"}
    [(claim, _, _)], _ = claims_from(AnswerClaims(claims=[told]), split_answer(answer), 5)
    assert claim.text == "It protects the telescope from heat"


BLOGS = ("caffcalc.com", "kitchendemy.com")  # The sites behind a "confirmed" for this advice in a real check


@pytest.mark.parametrize(
    ("sites", "category", "enough"),
    [
        (BLOGS, "health", False),
        (("caffcalc.com", "www.efsa.europa.eu"), "health", True),
        (("caffcalc.com", "www.mayoclinic.org"), "health", True),
        (("caffcalc.com", "notmayoclinic.org"), "health", False),
        (("caffcalc.com", "www.fda.gov.example.com"), "health", False),
        (BLOGS, "financial", False),
        (BLOGS, "legal", False),
        (BLOGS, "scientific", True),
        (BLOGS, "general", True),
    ],
)
def test_advice_needs_a_source_of_a_known_kind(sites, category, enough):
    registry = SourceRegistry(9)
    ids = [registry.add(Source(url=f"https://{s}/a", title=s, content=s))[0].id for s in sites]
    assert well_sourced(Claim(text="Up to 200 mg a day", category=category), ids, registry) == enough


@pytest.mark.parametrize(
    ("text", "category"),
    [
        ("Pregnant women are advised to limit their intake", "health"),
        ("Up to 400 mg of caffeine per day is considered safe", "health"),
        ("The telescope was launched in 2021", "scientific"),
        ("The magma reached 1,200 degrees", "scientific"),
        ("Caffeine is absorbed within 15 to 30 minutes", "health"),
    ],
)
def test_a_statement_about_the_body_counts_as_health(text, category):
    told = {"sentence": 1, "text": text, "category": "scientific"}
    [(claim, _, _)], _ = claims_from(AnswerClaims(claims=[told]), split_answer(f"{text}."), 5)
    assert claim.category == category


@pytest.mark.parametrize(("known", "status"), [(True, "VERIFIED"), (False, "PARTIALLY_VERIFIED")])
def test_a_whole_check_says_when_no_source_is_known(service, model, monkeypatch, known, status):  # noqa: F811
    model.replies["Answer Reading Agent"] = lambda prompt, call: {"claims": [{**CLAIMS[0], "category": "health"}]}
    monkeypatch.setattr("agents.answer_checker.is_known", lambda source: known)
    [claim] = check(service)[1].claims
    assert claim.status == status, claim.explanation
    assert ("none is known" in claim.explanation) != known


@pytest.mark.parametrize(
    ("known", "category", "status"),
    [(True, "health", "CONTRADICTED"), (False, "health", "UNVERIFIED"), (False, "general", "CONTRADICTED")],
)
def test_calling_advice_wrong_needs_a_known_source_too(service, model, monkeypatch, known, category, status):  # noqa: F811
    """ "8 to 9 hours before bedtime" was called wrong because a calculator site says 6."""
    model.replies["Answer Reading Agent"] = lambda prompt, call: {"claims": [{**CLAIMS[1], "category": category}]}
    monkeypatch.setattr("agents.answer_checker.is_known", lambda source: known)
    result = check(service)[1]
    [claim] = result.claims
    assert claim.status == status, claim.explanation
    if status == "UNVERIFIED":
        assert "not enough to call the statement wrong" in claim.explanation and not result.opinion.corrections
        assert [e.stance for e in claim.evidence] == ["contradicts"]
