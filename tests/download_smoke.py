"""Unpacks the Windows download and starts it for the first time, as somebody who just got it would.

    python -m tests.download_smoke dist/tueswarm-VERSION-windows.zip

Windows only. Installs the real packages, so it takes minutes. Run by .github/workflows/tests.yml.
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path

import httpx

HEALTH = "http://localhost:8501/_stcore/health"
OPENS = """
from streamlit.testing.v1 import AppTest
page = AppTest.from_file("app/main.py", default_timeout=120).run()
assert not page.exception, page.exception
assert page.text_area or page.button, "The page is empty"
import api.main
"""


def main(download: str) -> None:
    folder = Path(tempfile.mkdtemp(), "My new folder")
    with zipfile.ZipFile(download) as file:
        file.extractall(folder)
    env = {k: v for k, v in os.environ.items() if not k.startswith(("OPENAI", "SEARCH", "PYTHON", "VIRTUAL"))}
    log = Path(folder, "log.txt")
    with log.open("wb") as out:
        start = subprocess.Popen(
            ["cmd", "/c", "START HERE.bat"], cwd=folder, env=env, stdin=subprocess.PIPE, stdout=out, stderr=out
        )
        try:
            start.stdin.write(b"L\r\n")
            start.stdin.flush()
            wait_until_open(start)
            python = folder / "tueswarm" / ".venv" / "Scripts" / "python.exe"
            subprocess.run([python, "-c", OPENS], cwd=folder / "tueswarm", env=env, check=True, timeout=300)
            assert (folder / "tueswarm" / ".env").exists()
            print("The dashboard opened after a first start from the download.")
        finally:
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(start.pid)], capture_output=True)
            print(log.read_text(errors="replace")[-3000:])


def wait_until_open(start: subprocess.Popen) -> None:
    for _ in range(900):
        if start.poll() is not None:
            raise SystemExit("START HERE ended before the dashboard was open.")
        try:
            if httpx.get(HEALTH, timeout=2).status_code == 200:
                return
        except httpx.HTTPError:
            pass
        time.sleep(1)
    raise SystemExit("The dashboard did not open within 15 minutes.")


if __name__ == "__main__":
    main(sys.argv[1])
