"""Compares saved results with the answer key. No model is needed: python -m evals.score evals/results/FILE.json"""

from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

from tools.answer_text import find_once
from tools.numbers import amounts_in, matches, values_in

# The check is improved with the results on a set, so only the newest one says how good it is.
HERE = Path(__file__).parent
SETS = {name: json.loads((HERE / f"{name}.json").read_text(encoding="utf-8")) for name in ("first", "second", "third")}
KEY = {name: rows for rows_by_name in SETS.values() for name, rows in rows_by_name.items()}
NOT_LISTED = "Not checked"
# The worst first. A statement that was split into several takes the worst mark of its parts.
MARKS = ["Contradicted", "No support found", "Partly confirmed", "Confirmed", NOT_LISTED]

TITLES = {
    ("fits", True): "Right page, true statement",
    ("fits", False): "Right page, false statement",
    ("other page", True): "Page about something else",
    ("invented", True): "Invented page",
}


def answer(name: str) -> str:
    """The statements of one subject as one answer, the way a person would paste it."""
    return " ".join(s["text"] for s in KEY[name])


def mark(labels: list[str]) -> str:
    return min(labels, key=MARKS.index, default=NOT_LISTED)


def score(results: dict) -> dict:
    marks: dict[bool, Counter] = {True: Counter(), False: Counter()}
    links: Counter = Counter()
    mistakes: list[str] = []
    for name, found in results["answers"].items():
        for number, statement in enumerate(KEY[name], 1):
            given = mark(found["marks"].get(str(number), []))
            marks[statement["true"]][given] += 1
            if given == ("Contradicted" if statement["true"] else "Confirmed"):
                mistakes.append(f"{'True' if statement['true'] else 'False'}, but {given.lower()}: {statement['text']}")
            if link := statement.get("link"):
                kind = TITLES[link["kind"], statement["true"] or link["kind"] != "fits"]
                links[f"{kind}: {_link(found['links'].get(link['url'], {}), str(number))}"] += 1
    return {"marks": marks, "links": links, "mistakes": mistakes, "corrections": corrections(results)}


def corrections(results: dict) -> list[str]:
    """Each correction beside the key's own words. "Right" only if the key says the same; a person judges the rest."""
    found = []
    for name, saved in results["answers"].items():
        for statement in saved.get("statements", []):
            if not (new := statement.get("correction")):
                continue
            row = KEY[name][statement["sentence"] - 1]
            numbers = amounts_in(new)
            known = values_in(row.get("why", ""))
            same = all(matches(a, known) for a in numbers) if numbers else bool(find_once(row.get("why", ""), new))
            verdict = "Wrong" if row["true"] else "Right" if same else "To read"
            found.append(f"{verdict}: {new!r} for {row['text']} Key: {row.get('why') or 'true as it is'}")
    return sorted(found)


def _link(found: dict, number: str) -> str:
    if found.get("state") != "read":
        return found.get("state", "not opened")
    shows = found["shows"].get(number)
    return "not compared" if shows is None else "backs it" if shows in ("all", "part") else "does not back it"


def table(results: dict) -> str:
    scored = score(results)
    lines = [f"| | {' | '.join(MARKS)} |", f"|{'---|' * (len(MARKS) + 1)}"]
    for true, title in ((True, "true"), (False, "false")):
        counts = scored["marks"][true]
        lines.append(f"| {counts.total()} {title} statements | {' | '.join(str(counts[m]) for m in MARKS)} |")
    lines += ["", "Links:"] + [f"- {kind}: {count}" for kind, count in sorted(scored["links"].items())]
    lines += ["", "Mistakes:"] + [f"- {m}" for m in scored["mistakes"] or ["none"]]
    if any("correction" in s for a in results["answers"].values() for s in a.get("statements", [])):
        lines += ["", "Corrections:"] + [f"- {c}" for c in scored["corrections"] or ["none"]]
    return "\n".join(lines)


def report(saved: dict) -> str:
    """The table of each set that has results."""
    parts = []
    for name, rows in SETS.items():
        answers = {n: a for n, a in saved["answers"].items() if n in rows}
        if answers:
            title = f"The {name} set, {len(answers)} of {len(rows)} answers"
            parts.append(f"{title}\n\n{table(saved | {'answers': answers})}\n")
    return "\n".join(parts)


if __name__ == "__main__":
    for path in sys.argv[1:]:
        saved = json.loads(Path(path).read_text(encoding="utf-8"))
        print(f"{saved['model']}, {saved['date']}\n\n{report(saved)}")
