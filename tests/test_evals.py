"""The accuracy set and its scoring. No model or network."""

from __future__ import annotations

import json
from collections import Counter

import pytest

from evals.run import run
from evals.score import KEY, answer, mark, score, table
from tools.answer_text import split_answer

STATEMENTS = [s for rows in KEY.values() for s in rows]


def perfect() -> dict:
    answers = {}
    for name, rows in KEY.items():
        links = {}
        for number, row in enumerate(rows, 1):
            if link := row.get("link"):
                state = "missing" if link["kind"] == "invented" else "read"
                shows = {"fits": "all" if row["true"] else "contradicts", "other page": "nothing"}.get(link["kind"])
                entry = links.setdefault(link["url"], {"state": state, "shows": {}})
                if shows:
                    entry["shows"][str(number)] = shows
        marks = {str(n): ["Confirmed" if r["true"] else "Contradicted"] for n, r in enumerate(rows, 1)}
        answers[name] = {"marks": marks, "links": links}
    return {"model": "m", "date": "2026-01-01", "answers": answers}


def test_the_set_is_balanced_and_explained():
    assert len(STATEMENTS) == 40 and sum(s["true"] for s in STATEMENTS) == 20
    assert all(s["true"] or s["why"] for s in STATEMENTS)
    assert len({s["text"] for s in STATEMENTS}) == 40


@pytest.mark.parametrize("name", KEY)
def test_each_statement_is_one_sentence_with_its_own_link(name):
    found = split_answer(answer(name))
    assert [s.text for s in found] == [s["text"] for s in KEY[name]]
    assert [s.links for s in found] == [[s["link"]["url"]] if "link" in s else [] for s in KEY[name]]


def test_a_perfect_result():
    scored = score(perfect())
    assert scored["marks"] == {True: Counter({"Confirmed": 20}), False: Counter({"Contradicted": 20})}
    assert not scored["mistakes"] and "| 20 true statements | 0 | 0 | 0 | 20 | 0 |" in table(perfect())
    kinds = Counter(s["link"]["kind"] for s in STATEMENTS if "link" in s)
    assert scored["links"]["Invented page: missing"] == kinds["invented"] == 5
    assert scored["links"]["Page about something else: does not back it"] == kinds["other page"] == 5


def test_mistakes_are_named():
    results = perfect()
    results["answers"]["space"]["marks"] = {"1": ["Contradicted"], "2": ["Confirmed"]}
    scored = score(results)
    assert len(scored["mistakes"]) == 2 and scored["marks"][True]["Not checked"] == 3


def test_a_split_statement_takes_its_worst_mark():
    assert mark(["Confirmed", "Contradicted"]) == "Contradicted" and mark([]) == "Not checked"


def test_a_run_is_saved_and_continued(make_service, make_settings, model, tmp_path):
    def read(prompt, call):
        return {"claims": [{"sentence": 1, "text": prompt.split("\n1. ")[1].split(" (")[0]}]}

    model.replies |= {"Answer Reading Agent": read, "Fact Checking Agent": lambda p, n: {"answers": []}}
    settings = make_settings()
    path = tmp_path / "out.json"
    first = run(path, settings, lambda s: make_service(database_url=s.database_url))
    assert list(first["answers"]) == list(KEY) and json.loads(path.read_text(encoding="utf-8")) == first
    assert first["answers"]["space"]["statements"][0]["text"].startswith("Jupiter")
    calls = len(model.calls)
    del first["answers"]["nature"]
    path.write_text(json.dumps(first), encoding="utf-8")
    run(path, settings, lambda s: make_service(database_url=s.database_url))
    assert 0 < len(model.calls) - calls < calls
    with pytest.raises(SystemExit, match="another file name"):
        run(path, make_settings(openai_model="other"))
