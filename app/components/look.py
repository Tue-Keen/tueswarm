"""What Streamlit's theme cannot do: the header, quotes from sources, and the tally of verdicts."""

from __future__ import annotations

from collections.abc import Mapping
from html import escape

import streamlit as st

# Readable as a bar on white and on dark
VERDICT_COLOUR = {
    "Confirmed": "#2B9366",
    "Partly confirmed": "#D08A1D",
    "Contradicted": "#D4434F",
    "No support found": "#8492AB",
    "Not checked": "#B9C2D3",
}

_STYLE = """
<style>
.block-container { max-width: 1120px; padding-top: 4.4rem; }
.brand { display: flex; align-items: center; gap: .6rem; font-size: 1.25rem; font-weight: 700; letter-spacing: -.01em; }
.brand img { width: 30px; height: 30px; }
.quote { font-family: Newsreader, Georgia, serif; font-size: 1.12rem; line-height: 1.5; max-width: 68ch;
  margin: 0 0 .3rem; padding-left: 1rem; border-left: 2px solid #8492AB; white-space: pre-line;
  overflow-wrap: anywhere; }
.tally { display: flex; gap: 3px; height: 10px; margin: .2rem 0 .7rem; }
.tally i { display: block; border-radius: 2px; }
ul.counts { display: flex; flex-wrap: wrap; gap: .3rem 1.6rem; margin: 0; padding: 0; list-style: none; }
ul.counts li { display: flex; align-items: baseline; gap: .45rem; margin: 0; padding: 0; }
.counts b { font-size: 1.35rem; font-weight: 700; font-variant-numeric: tabular-nums; }
.counts i { width: .65rem; height: .65rem; border-radius: 2px; }
</style>
"""


def style() -> None:
    st.html(_STYLE)


def brand() -> None:
    st.html('<div class="brand"><img src="app/static/mark.svg" alt="">tueswarm</div>')


def quote(words: str) -> None:
    """Words of a source, in a book face, so that they are never taken for the words of this software."""
    st.html(f'<blockquote class="quote">\u201c{escape(words)}\u201d</blockquote>')


def tally(counts: Mapping[str, int]) -> None:
    """How many statements got each verdict, as a bar and in words."""
    found = [(name, counts[name]) for name in VERDICT_COLOUR if counts.get(name)]
    bar = "".join(f'<i style="flex:{count};background:{VERDICT_COLOUR[name]}"></i>' for name, count in found)
    words = "".join(
        f'<li><i style="background:{VERDICT_COLOUR[name]}"></i><b>{count}</b>{escape(name.lower())}</li>'
        for name, count in found
    )
    st.html(f'<div class="tally" aria-hidden="true">{bar}</div><ul class="counts">{words}</ul>')
