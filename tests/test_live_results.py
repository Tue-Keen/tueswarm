"""A running check shows what it has, and an interrupted one goes on with the rest."""

from __future__ import annotations

import threading
import time

import pytest

from models.research import RunStatus
from tests.test_dashboard import open_page, text  # noqa: F401
from tests.test_second_opinion import ANSWER, GONE, judge, request_to_check, service, world  # noqa: F401


@pytest.fixture
def one_by_one(monkeypatch):
    monkeypatch.setattr("orchestration.second_opinion.PAIRS_PER_CALL", 1)


def finished(service, run_id):  # noqa: F811
    end = time.monotonic() + 30
    while not service.repository.summary(run_id).status.finished:
        assert time.monotonic() < end
        time.sleep(0.02)
    return service.repository.summary(run_id)


def test_the_page_shows_links_and_statements_while_it_runs(service, model, open_page, one_by_one):  # noqa: F811
    reached = {name: threading.Event() for name in ("reading", "second")}
    go_on = {name: threading.Event() for name in reached}
    reading = model.replies["Answer Reading Agent"]

    def hold(name):
        reached[name].set()
        assert go_on[name].wait(30)

    def slow_reading(prompt, call):
        hold("reading")
        return reading(prompt, call)

    def slow_judge(prompt, call):
        if "Claim: In 2019, 55%" in prompt and not reached["second"].is_set():
            hold("second")
        return judge(prompt, call)

    model.replies |= {"Answer Reading Agent": slow_reading, "Fact Checking Agent": slow_judge}
    run_id = service.start(request_to_check(ANSWER))
    try:
        assert reached["reading"].wait(30)
        page = text(open_page(service, view="run", run=run_id))
        assert "These links do not exist" in page and GONE.split("//")[1] in page
        assert "judged so far" not in page

        go_on["reading"].set()
        assert reached["second"].wait(30)
        page = text(open_page(service, view="run", run=run_id))
        assert "Statements judged so far: 1 of 3" in page
        assert "In 2023, 42% of commuters" in page and "In 2019, 55% of commuters" not in page.split("judged so far")[1]
    finally:
        for event in go_on.values():
            event.set()
    assert finished(service, run_id).status == RunStatus.COMPLETED


def test_a_cancelled_check_goes_on_with_the_statements_that_are_left(service, model, one_by_one):  # noqa: F811
    asked = []

    def cancelling(prompt, call):
        asked.append("first" if "Claim: In 2023" in prompt else "other")
        if "Claim: In 2019, 55%" in prompt and len(asked) < 99:
            service.cancel(run_id)
            asked.extend(["-"] * 99)
        return judge(prompt, call)

    model.replies["Fact Checking Agent"] = cancelling
    run_id = service.start(request_to_check(ANSWER))
    assert finished(service, run_id).status == RunStatus.CANCELLED
    before = asked.count("first")
    assert before
    service.resume(run_id)
    assert finished(service, run_id).status == RunStatus.COMPLETED
    result = service.repository.load_result(run_id)
    assert asked.count("first") == before
    assert [c.status for c in result.claims] == ["VERIFIED", "CONTRADICTED", "UNVERIFIED"]
    assert result.opinion.links[0].shows
