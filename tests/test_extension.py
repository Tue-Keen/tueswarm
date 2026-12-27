"""The browser extension, loaded in a real browser, against the real dashboard. Run with: pytest -m e2e"""

from __future__ import annotations

import json
import os
import re
import shutil
from pathlib import Path

import httpx
import pytest

from tests import smoke
from tests.test_processes import launch, stand_ins  # noqa: F401
from tools.answer_text import split_answer

ROOT = Path(__file__).resolve().parent.parent
FOLDER = ROOT / "extension"
PAGE = """<!doctype html><title>An AI's answer</title>
<div id="answer"><h2>Ships</h2><p>The <b>Titanic</b> sank in 1915
 <a href="https://en.wikipedia.org/wiki/Python_(programming_language)">Wikipedia</a>.</p>
<ul><li>It was big <a href="https://www.google.com/url?q=https%3A%2F%2Fa.example%2Fbig&sa=D">[2]</a></li>
<li>It was <a href="javascript:alert(1)">fast</a></li></ul><button>Copy</button><script>var x = 1</script>
<p>See <a href="/help">help</a>.</p>
<table><tr><th><p>Ship</p></th><th><p>Sank</p></th></tr><tr><td><p>Titanic</p></td><td><p><b>1915</b></p></td></tr></table>
<p>Many died.<span role="button" aria-haspopup="dialog"><span>Great Ascents</span> <span>+4</span></span></p></div><p id="after">Not selected.</p>"""
EXPECTED = """Ships

The Titanic sank in 1915 [Wikipedia](https://en.wikipedia.org/wiki/Python_(programming_language)).

- It was big [2](https://a.example/big)

- It was fast

See [help](https://chat.example/help).

| Ship | Sank |
| --- | --- |
| Titanic | 1915 |

Many died."""


def test_the_extension_asks_for_little():
    manifest = json.loads((FOLDER / "manifest.json").read_text())
    assert manifest["host_permissions"] == ["http://localhost:8501/*"]
    assert set(manifest["permissions"]) == {"activeTab", "contextMenus", "scripting", "storage"}
    code = "\n".join(p.read_text() for p in FOLDER.glob("*.js"))
    assert set(re.findall(r"https?://[\w.:]+", code)) == {"http://localhost:8501"}
    # It fills the box. Only a person starts a check.
    assert ".click(" not in code and "submit" not in code


def test_the_links_survive_the_way_to_tueswarm():
    assert [link for s in split_answer(EXPECTED) for link in s.links] == [
        "https://en.wikipedia.org/wiki/Python_(programming_language)",
        "https://a.example/big",
        "https://chat.example/help",
    ]


@pytest.fixture
def browser(tmp_path):
    playwright = pytest.importorskip("playwright.sync_api")
    # A real click lets the extension read that one page. A test has no such click, so its copy may read the example.
    folder = shutil.copytree(FOLDER, tmp_path / "extension")
    manifest = json.loads((folder / "manifest.json").read_text())
    manifest["host_permissions"].append("https://chat.example/*")
    (folder / "manifest.json").write_text(json.dumps(manifest))
    with playwright.sync_playwright() as p:
        context = p.chromium.launch_persistent_context(
            str(tmp_path / "profile"),
            channel="chromium" if not os.environ.get("BROWSER_PATH") else None,
            executable_path=os.environ.get("BROWSER_PATH"),
            args=[f"--disable-extensions-except={folder}", f"--load-extension={folder}"],
        )
        context.set_default_timeout(60_000)
        context.route("https://chat.example/**", lambda r: r.fulfill(body=PAGE, content_type="text/html"))
        yield context
        context.close()


def choose_check(context) -> None:
    """What the browser does after a click on the menu item. A test cannot click on the browser's own menu."""
    worker = context.service_workers[0] if context.service_workers else context.wait_for_event("serviceworker")
    worker.evaluate(
        """async () => {
            const [tab] = await chrome.tabs.query({ active: true });
            chrome.contextMenus.onClicked.dispatch({ frameId: 0, selectionText: "words without links" }, tab);
        }"""
    )


@pytest.mark.e2e
def test_from_a_selected_answer_to_a_filled_box(launch, browser):  # noqa: F811
    page = browser.new_page()
    page.goto("https://chat.example/chat")
    page.evaluate("getSelection().selectAllChildren(document.getElementById('answer'))")

    # tueswarm is not running: the text waits for it.
    with browser.expect_page() as opened:
        choose_check(browser)
    tab = opened.value
    tab.get_by_text("tueswarm is not running yet").wait_for()

    launch("streamlit", "run", "app/main.py", "--server.port=8501", "--server.headless=true")
    smoke.until(lambda: httpx.get("http://localhost:8501/_stcore/health", trust_env=False).is_success, "the dashboard")
    box = tab.get_by_label("The answer")
    box.wait_for()
    tab.wait_for_function("document.querySelector('textarea').value.length > 0")
    assert box.input_value() == EXPECTED
    worker = browser.service_workers[0]
    title = "async () => { const all = await chrome.tabs.query({}); return Promise.all(all.map((t) => chrome.action.getTitle({ tabId: t.id }))) }"
    assert any("1 source labels hide" in t for t in worker.evaluate(title))
    # Nothing has started, and the text is in no address.
    assert tab.url == "http://localhost:8501/?view=check"
    assert tab.evaluate("document.querySelectorAll('textarea').length") == 1

    # Now that it runs, a second answer opens at once.
    page.bring_to_front()
    page.evaluate("getSelection().selectAllChildren(document.getElementById('after'))")
    with browser.expect_page() as opened:
        choose_check(browser)
    second = opened.value
    second.wait_for_function("document.querySelector('textarea')?.value === 'Not selected.'")

    tab.get_by_role("button", name="Check it").click()
    tab.get_by_role("heading", name="What holds up").wait_for()
    tab.get_by_text("a.example/big").first.wait_for()
