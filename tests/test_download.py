"""The Windows download has what the program needs, and nothing private."""

import re
import zipfile

import pytest

from dev.make_download import ROOT, build, version


@pytest.fixture(scope="module")
def download(tmp_path_factory):
    with zipfile.ZipFile(build(tmp_path_factory.mktemp("download"))) as file:
        yield file


def test_there_is_one_file_to_click(download):
    top = {name.split("/")[0] for name in download.namelist()}
    assert top == {"START HERE.bat", "READ ME FIRST.txt", "tueswarm"}
    start = download.read("START HERE.bat")
    assert b"tueswarm\\start.bat" in start and start.count(b"\n") == start.count(b"\r\n")
    assert version() in download.read("READ ME FIRST.txt").decode()


def test_every_part_of_the_program_is_in_it(download):
    names = set(download.namelist())
    parts = {p.parent.name for p in ROOT.glob("*/__init__.py")} - {"dev", "evals", "tests"}
    assert parts and all(f"tueswarm/{part}/__init__.py" in names for part in parts)
    needed = ("start.bat", "requirements.txt", "app/main.py", ".streamlit/config.toml", "config/lmstudio.example.ini")
    assert all(f"tueswarm/{name}" in names for name in (*needed, "extension/manifest.json", "LICENSE"))


def test_no_settings_or_results_are_in_it(download):
    assert not [n for n in download.namelist() if re.search(r"(^|/)\.env$|\.db|__pycache__|/tests/|\.venv", n)]


def test_the_guide_gives_the_model_and_context_of_the_settings(download):
    guide = download.read("READ ME FIRST.txt").decode()
    settings = download.read("tueswarm/config/lmstudio.example.ini").decode()
    for name in ("OPENAI_MODEL", "LLM_CONTEXT_TOKENS"):
        assert re.search(rf"^{name}=(\S+)", settings, re.MULTILINE)[1] in guide
