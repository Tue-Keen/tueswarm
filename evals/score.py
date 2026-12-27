"""Compares saved results with the answer key. No model is needed: python -m evals.score evals/results/FILE.json"""

from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

KEY = json.loads((Path(__file__).parent / "statements.json").read_text(encoding="utf-8"))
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
    return {"marks": marks, "links": links, "mistakes": mistakes}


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
    return "\n".join(lines)


if __name__ == "__main__":
    for path in sys.argv[1:]:
        saved = json.loads(Path(path).read_text(encoding="utf-8"))
        print(f"{saved['model']}, {saved['date']}, {len(saved['answers'])} of {len(KEY)} answers\n\n{table(saved)}\n")
