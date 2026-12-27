"""Runs a second opinion on every answer in the set, with the model and search in .env.

python -m evals.run evals/results/NAME.json          every set
python -m evals.run evals/results/NAME.json third    only this one

The file is saved after each answer. Run it again with the same file to continue after a stop.
"""

from __future__ import annotations

import json
import sys
import tempfile
import time
from collections.abc import Iterable
from datetime import date
from pathlib import Path

from config.settings import Settings, get_settings
from evals.score import KEY, SETS, answer, report
from models.report import ResearchResult
from models.research import RunStatus, request_to_check
from reports.opinion import label
from services.research_service import ResearchService


def summary(result: ResearchResult) -> dict:
    """What the score needs. No text from the sources is kept, only their addresses."""
    opinion = result.opinion
    marks: dict[str, list[str]] = {}
    for claim in result.claims:
        marks.setdefault(str(opinion.sentence_of[claim.id]), []).append(label(claim))
    address = {s.id: s.url for s in result.sources}
    return {
        "marks": marks,
        "statements": [
            {
                "text": c.text,
                "sentence": opinion.sentence_of[c.id],
                "mark": label(c),
                "correction": found.right if (found := opinion.corrections.get(c.id)) else "",
                "supports": sorted({address[e.source_id] for e in c.evidence if e.stance == "supports"}),
                "contradicts": sorted({address[e.source_id] for e in c.evidence if e.stance == "contradicts"}),
            }
            for c in result.claims
        ],
        "links": {
            k.url: {"state": k.state.value, "shows": {str(opinion.sentence_of[c]): v.value for c, v in k.shows.items()}}
            for k in opinion.links
        },
    }


def dump(saved: dict) -> str:
    """One line for each answer, so that a new result is a short change to review."""
    answers = ",\n".join(f"  {json.dumps(n)}: {json.dumps(a, ensure_ascii=False)}" for n, a in saved["answers"].items())
    head = {k: v for k, v in saved.items() if k != "answers"}
    return f'{json.dumps(head)[:-1]}, "answers": {{\n{answers}\n}}}}\n'


def run(path: Path, settings: Settings, make_service=ResearchService, names: Iterable[str] = KEY) -> dict:
    if path.exists():
        saved = json.loads(path.read_text(encoding="utf-8"))
        if saved["model"] != settings.openai_model:
            raise SystemExit(f"{path} holds results of {saved['model']}. Choose another file name.")
    else:
        saved = {"model": settings.openai_model, "date": date.today().isoformat(), "answers": {}}
    # A database of its own, so that these runs do not fill the list of your research.
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        database = f"sqlite:///{(Path(folder) / 'evals.db').as_posix()}"
        service = make_service(settings.model_copy(update={"database_url": database}))
        try:
            for name in [n for n in names if n not in saved["answers"]]:
                started = time.monotonic()
                run_id = service.run_now(request_to_check(answer(name)))
                progress = service.repository.summary(run_id).progress
                if progress.status != RunStatus.COMPLETED:
                    raise SystemExit(f"{name}: {progress.error}")
                saved["answers"][name] = summary(service.repository.load_result(run_id)) | {
                    "seconds": round(time.monotonic() - started),
                    "warnings": progress.warnings,
                }
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(dump(saved), encoding="utf-8", newline="\n")
                print(f"{name}: done in {saved['answers'][name]['seconds']} s", flush=True)
        finally:
            service.close()
    return saved


if __name__ == "__main__":
    if len(sys.argv) not in (2, 3) or (sys.argv[2:] and sys.argv[2] not in SETS):
        raise SystemExit(__doc__)
    chosen = SETS[sys.argv[2]] if sys.argv[2:] else KEY
    print("\n" + report(run(Path(sys.argv[1]), get_settings(), names=chosen)))
