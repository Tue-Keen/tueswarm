"""Build the Windows download: one file to click, a short guide, and the program without its tests.

python -m dev.make_download [FOLDER]     # writes tueswarm-VERSION-windows.zip, by default into dist/
"""

from __future__ import annotations

import subprocess
import sys
import tomllib
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LEFT_OUT = {
    ".dockerignore",
    ".gitattributes",
    ".github",
    ".gitignore",
    "AGENTS.md",
    "CLAUDE.md",
    "CONTRIBUTING.md",
    "Dockerfile",
    "README.md",  # Its pictures are not in the download. The guide links to the page.
    "dev",
    "docker-compose.yml",
    "docs",
    "evals",
    "requirements-dev.txt",
    "tests",
}
START = """@echo off
if not exist "%~dp0tueswarm\\start.bat" (
    echo This file was started inside the zip. Close this window, right-click the zip file,
    echo choose "Extract All", and start "START HERE" in the new folder.
    pause
    exit /b 1
)
call "%~dp0tueswarm\\start.bat"
"""
GUIDE = """tueswarm {version}
Paste an answer from ChatGPT, Gemini, Claude or any other AI. tueswarm looks for sources, and marks
which statements hold up.

WHAT YOU NEED
1. Windows 10 or 11.
2. Python 3.13, from https://www.python.org/downloads/windows/
   3.11 and 3.12 work too. The newest, 3.15, does not yet, but can stay installed beside it.
3. An AI model. Either is fine:
   - LM Studio, free, from https://lmstudio.ai/. Download the model google/gemma-4-e4b in it, load it
     with a context length of 24576, and turn on the server in the Developer tab.
   - An API key for OpenAI or a similar service. This can cost money.

START
Double-click "START HERE". Windows may warn that it does not know the file: choose "More info", then
"Run anyway" if you trust it. The first start asks which model you use, and installs what it needs into
this folder. That takes several minutes. Then your browser opens with tueswarm.

Keep the black window open while you use it. Close it to stop.

CHECK AN ANSWER
Choose "Check an answer", paste the answer with its links, and start. With a model on your own computer,
a check often takes 10 minutes or more.

GOOD TO KNOW
- It can be wrong. Read the quote from the source before you rely on a mark.
- With LM Studio, the model runs on your computer. The searches still go to search services on the
  internet, and the pages are opened from your computer.
- Your settings are in tueswarm\\.env and your checks in tueswarm\\research.db.
- To remove it, delete this folder.

More, with measured results: https://github.com/Tue-Keen/tueswarm
"""


def version() -> str:
    return tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]


def windows_lines(text: str) -> bytes:
    return "\r\n".join(text.splitlines()).encode("utf-8") + b"\r\n"


def build(folder: Path) -> Path:
    listed = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, check=True, text=True).stdout
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"tueswarm-{version()}-windows.zip"
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as out:
        out.writestr("START HERE.bat", windows_lines(START))
        out.writestr("READ ME FIRST.txt", windows_lines(GUIDE.format(version=version())))
        for name in filter(None, listed.split("\0")):
            if name.split("/")[0] not in LEFT_OUT:
                content = (ROOT / name).read_bytes()
                if name.endswith((".bat", ".ps1")):
                    content = windows_lines(content.decode("utf-8"))
                out.writestr(f"tueswarm/{name}", content)
    return target


if __name__ == "__main__":
    print(build(Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "dist"))
