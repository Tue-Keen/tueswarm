"""Numbers with their units."""

from __future__ import annotations

import pytest

from tools.numbers import measures_in, other_amount, wrong_unit


@pytest.mark.parametrize(
    ("text", "found"),
    [
        ("42.195 km (26 miles)", {"km": {42.195}, "mile": {26}}),
        ("a 5-kilometre walk", {"km": {5}}),
        ("150 million kilometers", {"km": {150e6}}),
        ("300,000 km/s", {"km per second": {300_000}}),
        ("300,000 kilometres per second", {"km per second": {300_000}}),
        ("70 mph, or 113 kph", {"mile per hour": {70}, "km per hour": {113}}),
        ("100 \u00b0C or 212 degrees Fahrenheit", {"celsius": {100}, "fahrenheit": {212}}),
        ("3 million people", {}),
        ("5 cats and 7 minutely drawn dogs", {}),
        ("in 1912 many ships", {}),
    ],
)
def test_measures(text, found):
    assert measures_in(text) == found


@pytest.mark.parametrize(
    ("claim", "passage", "wrong", "other"),
    [
        ("It is 26 kilometres long", "It is 26 miles long", True, False),
        ("It is 26 kilometres long", "It is 42 km (26 miles) long", True, True),
        ("It is 26 miles long", "It is 42 km (26 miles) long", False, False),
        ("It is 26 kilometres long", "It is 26.2 miles, or 42.195 kilometers", True, True),
        ("It is 42 kilometres long", "It is 26.2 miles, or 42.195 kilometers", False, False),
        ("It is 26.5 kilometres long", "It is 26.2 miles long", False, False),
        ("It is 150 million km away", "It is 149.6 million km (93 million miles) away", False, False),
        ("It lasts 2 hours", "It is 2 km from here", False, False),
        ("It is 26 kilometres long", "Its length is 26", False, False),
        ("300,000 kilometres per hour", "300,000 kilometres per second", True, False),
        ("It took 20 years", "It took 20 years and 6 months", False, False),
        ("It is 93 feet tall", "It stands 93 metres (305 ft) tall", True, True),
        ("It is old", "It is 93 metres tall", False, False),
    ],
)
def test_units_are_compared(claim, passage, wrong, other):
    assert wrong_unit(claim, passage) == wrong and other_amount(claim, passage) == other
