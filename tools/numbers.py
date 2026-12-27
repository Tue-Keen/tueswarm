"""Reading numbers out of text, so that figures can be compared with their source."""

from __future__ import annotations

import re
from dataclasses import dataclass

SCALES = {"thousand": 1e3, "million": 1e6, "mn": 1e6, "billion": 1e9, "bn": 1e9, "trillion": 1e12, "tn": 1e12}
_SCALE = "|".join(SCALES)
_NUMBER = re.compile(rf"(?<![\w.])(-?\d[\d,]*(?:\.\d+)?)(?:[\s-]?({_SCALE})\b)?", re.IGNORECASE)
_UNITS = "one two three four five six seven eight nine".split()
_TEENS = "ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split()
_TENS = "twenty thirty forty fifty sixty seventy eighty ninety".split()
_WORDS = {w: i for i, w in enumerate(_UNITS, 1)} | {w: i for i, w in enumerate(_TEENS, 10)}
_WORDS |= {w: i * 10 for i, w in enumerate(_TENS, 2)}
_WORDS |= {f"{t}{sep}{u}": _WORDS[t] + _WORDS[u] for t in _TENS for u in _UNITS for sep in "- "}
_WORD_NUMBER = re.compile(rf"\b({'|'.join(sorted(_WORDS, key=len, reverse=True))})(?:\s+({_SCALE}))?\b", re.IGNORECASE)


@dataclass(frozen=True)
class Amount:
    written: float  # 2.5 in "2.5 million"
    value: float  # 2500000
    precision: float  # the size of the last digit written: 100000
    text: str


def amounts_in(text: str) -> list[Amount]:
    """Numbers written with digits, with any scale word applied."""
    found = []
    for number, scale in _NUMBER.findall(re.sub(r"\u2212(?=\d)", "-", text)):
        plain = number.replace(",", "").rstrip(".")
        written = float(plain)
        factor = SCALES[scale.lower()] if scale else 1.0
        decimals = len(plain.partition(".")[2])
        found.append(Amount(written, written * factor, 10**-decimals * factor, f"{number.rstrip(',')} {scale}".strip()))
    return found


def values_in(text: str) -> list[float]:
    """Every value a text supports: digits, scaled digits, and numbers written as words."""
    values = []
    for amount in amounts_in(text):
        values += [amount.written, amount.value]
    for word, scale in _WORD_NUMBER.findall(text):
        value = float(_WORDS[word.lower()])
        values += [value, value * SCALES[scale.lower()]] if scale else [value]
    return values


def matches(amount: Amount, known: list[float]) -> bool:
    """Whether a known value, rounded as coarsely as the text is written, gives this amount."""
    allowed = amount.precision / 2 * (1 + 1e-9)
    return any(abs(abs(value) - abs(amount.value)) <= allowed for value in known)


def unit_scale(unit: str) -> float:
    words = re.findall(r"[a-z]+", unit.lower())
    return next((SCALES[w] for w in words if w in SCALES), 1.0)


# Each unit with the ways it is written. Only units that are easily taken for another one.
_UNITS_WRITTEN = {
    "km": "kilomet(?:er|re)s?|kms?",
    "mile": "miles?|mi",
    "m": "met(?:er|re)s?|m",
    "foot": "foot|feet|ft",
    "cm": "centimet(?:er|re)s?|cm",
    "inch": "inch(?:es)?",
    "kg": "kilograms?|kilos?|kgs?",
    "pound": "pounds?|lbs?",
    "tonne": "(?:metric )?tonnes?|tons?",
    "celsius": "(?:degrees? |\u00b0 ?)?(?:celsius|centigrade|c)",
    "fahrenheit": "(?:degrees? |\u00b0 ?)?(?:fahrenheit|f)",
    "second": "seconds?",
    "minute": "minutes?",
    "hour": "hours?",
    "day": "days?",
    "week": "weeks?",
    "month": "months?",
    "year": "years?",
}
_ANY_UNIT = "|".join(f"(?P<u{n}>{written})" for n, written in enumerate(_UNITS_WRITTEN.values()))
_MEASURE = re.compile(
    rf"(?<![\w.,])(\d[\d,]*(?:\.\d+)?)(?:\s+({_SCALE}))?[\s-]?(?:{_ANY_UNIT})(?![a-z])"
    r"(?:\s?(?:/|per|an?)\s?(?P<per>s|sec|h|hr|second|minute|hour|day|year)\b)?",
    re.IGNORECASE,
)
_PER = {"s": "second", "sec": "second", "h": "hour", "hr": "hour"}
_NAMES = list(_UNITS_WRITTEN)


_KIND = {name: "length" for name in ("km", "mile", "m", "foot", "cm", "inch")}
_KIND |= {name: "weight" for name in ("kg", "pound", "tonne")}
_KIND |= {name: "heat" for name in ("celsius", "fahrenheit")}
_KIND |= {name: "time" for name in ("second", "minute", "hour", "day", "week", "month", "year")}


def _measured(text: str) -> dict[str, list[Amount]]:
    text = re.sub(r"\bmph\b", "miles per hour", re.sub(r"\b(?:kph|kmh)\b", "km per hour", text, flags=re.I), flags=re.I)
    found: dict[str, list[Amount]] = {}
    for match in _MEASURE.finditer(text):
        unit = next(_NAMES[n] for n in range(len(_NAMES)) if match[f"u{n}"])
        if per := match["per"]:
            unit += f" per {_PER.get(per.lower(), per.lower())}"
        found.setdefault(unit, []).append(amounts_in(f"{match[1]} {match[2] or ''}")[0])
    return found


def measures_in(text: str) -> dict[str, set[float]]:
    """Numbers by their unit: {"km": {42.0}, "mile": {26.0}} for "42 km (26 miles)"."""
    return {unit: {amount.value for amount in amounts} for unit, amounts in _measured(text).items()}


def _same_kind(unit: str, other: str) -> bool:
    """Whether two units measure the same sort of thing: miles and kilometres, but not miles and hours."""
    (one, _, per), (two, _, other_per) = unit.partition(" per "), other.partition(" per ")
    return unit != other and _KIND[one] == _KIND[two] and bool(per) == bool(other_per)


def wrong_unit(claim: str, passage: str) -> bool:
    """Whether a passage gives a claim's number, but only with another unit: 26.2 miles for "26 kilometres"."""
    given = measures_in(passage)
    return any(
        not matches(amount, list(given.get(unit, ())))
        and any(matches(amount, list(values)) for other, values in given.items() if _same_kind(unit, other))
        for unit, amounts in _measured(claim).items()
        for amount in amounts
    )


def other_amount(claim: str, passage: str) -> bool:
    """Whether a passage measures something in a claim's unit, but never gives the claim's number."""
    given = measures_in(passage)
    return any(
        unit in given and not any(matches(amount, list(given[unit])) for amount in amounts)
        for unit, amounts in _measured(claim).items()
    )
