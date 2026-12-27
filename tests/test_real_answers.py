"""Rules for what real answers of ChatGPT and Gemma got wrong marks for."""

from __future__ import annotations

import pytest

from agents.answer_checker import cautious, claims_from
from models.claim import Claim
from models.opinion import AnswerClaims
from tools.answer_text import split_answer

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
