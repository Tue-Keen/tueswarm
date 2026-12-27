"""Second opinion: the form for pasting an answer, and what was found about it."""

from __future__ import annotations

from collections.abc import Callable

import streamlit as st
from pydantic import ValidationError

from app.components.common import literal
from app.components.results import agent_work, delete_button, source_table, times
from database.repository import RunSummary
from models.claim import Claim
from models.opinion import LinkState, Shows
from models.report import ResearchResult
from models.research import NO_QUESTION, Depth, ResearchRequest, request_to_check
from orchestration.second_opinion import STATEMENTS
from reports.opinion import (
    CORRECTED_NOTE,
    LINK_LABELS,
    NOTE,
    ORDER,
    SHOWS,
    by_hand_note,
    claims_of,
    corrected_text,
    headline,
    label,
    unfit_links,
)
from services.research_service import NotConfigured, QueueFull, ResearchService
from tools.answer_text import readable
from tools.citation_manager import link_citations

COLOUR = {
    "Confirmed": "green",
    "Partly confirmed": "orange",
    "Contradicted": "red",
    "No support found": "gray",
    "Not checked": "gray",
}
ICON = {
    "Confirmed": "check",
    "Partly confirmed": "contrast",
    "Contradicted": "close",
    "No support found": "question_mark",
    "Not checked": "remove",
}


def prefill(request: ResearchRequest) -> None:
    """Fill the form with an earlier request."""
    st.session_state["check_answer"] = request.answer
    st.session_state["check_question"] = "" if request.question == NO_QUESTION else request.question
    st.session_state["check_depth"] = request.depth


def render_form(service: ResearchService, go: Callable[..., None]) -> None:
    settings = service.settings
    st.title("Check an answer")
    st.write(
        "Paste an answer from any AI, with its links. tueswarm opens the links, looks for other sources, "
        "and marks which statements hold up."
    )
    ready = not settings.problems()
    if not ready:
        st.warning("Checking cannot start until the problems listed under System status are fixed.")
    depths = list(Depth)[: list(Depth).index(Depth(settings.max_research_depth)) + 1]
    if st.session_state.get("check_depth") not in depths:
        st.session_state["check_depth"] = depths[min(1, len(depths) - 1)]
    with st.form("check-answer"):
        answer = st.text_area("The answer", key="check_answer", max_chars=15_000, height=280)
        question = st.text_input("The question you asked (optional)", key="check_question", max_chars=2000)
        depth = st.selectbox(
            "How much to check",
            depths,
            key="check_depth",
            format_func=lambda d: f"Up to {STATEMENTS[d]} statements ({d})",
        )
        st.caption("Parts of the answer are sent to your model and your search provider. Leave out private details.")
        submitted = st.form_submit_button("Check it", type="primary", disabled=not ready)
    if not submitted:
        return
    if len(answer.strip()) < 20:
        st.error("Paste the answer first.")
        return
    try:
        run_id = service.start(request_to_check(answer, question.strip(), depth))
    except ValidationError:
        st.error("The question is too short. Write at least 10 characters, or leave it empty.")
    except (NotConfigured, QueueFull) as error:
        st.error(str(error))
    else:
        go("run", run_id)
        st.rerun()


WAITING = Claim.model_fields["explanation"].default


def render(service: ResearchService, run: RunSummary, go: Callable[..., None]) -> None:
    result = service.repository.load_result(run.id)
    if result.opinion is None or not result.opinion.markdown:
        st.info("This check did not finish.")
        delete_button(service, run, go)
    else:
        _headline(service, run, result)
    if run.progress.warnings:
        with st.expander(f"Warnings from this run ({len(run.progress.warnings)})"):
            for warning in run.progress.warnings:
                st.write(f"- {warning}")
    if result.opinion is None:
        return
    names = ["The answer", f"Statements ({len(result.claims)})", f"Links ({len(result.opinion.links)})"]
    names += [f"Sources ({len(result.sources)})", "Agent work"]
    marked, statements, links, sources, work = st.tabs(names)
    with marked:
        _marked(result)
    with statements:
        _statements(result)
    with links:
        _links(result)
    with sources:
        source_table(result)
    with work:
        if run.progress.stage_seconds or run.progress.agent_use:
            times(run.progress)
        agent_work(service, run.id)


def render_so_far(result: ResearchResult) -> None:
    """What a running check has found: the links first, then each statement when it has been judged."""
    if result.opinion is None:
        return
    done = result.model_copy(update={"claims": [c for c in result.claims if c.explanation != WAITING]})
    missing = [k for k in result.opinion.links if k.state == LinkState.MISSING]
    if missing:
        st.error("These links do not exist:\n" + "\n".join(f"- {literal(k.url)}. {k.note}" for k in missing))
    if result.claims:
        st.markdown(f"**Statements judged so far: {len(done.claims)} of {len(result.claims)}**")
    if done.claims:
        _statements(done)
    if result.opinion.links:
        with st.expander(f"Links ({len(result.opinion.links)})", expanded=not done.claims):
            _links(result)


def _headline(service: ResearchService, run: RunSummary, result: ResearchResult) -> None:
    st.markdown(f"**{headline(result)}**")
    missing = [k for k in result.opinion.links if k.state == LinkState.MISSING]
    if missing:
        st.error("These links do not exist:\n" + "\n".join(f"- {literal(k.url)}. {k.note}" for k in missing))
    if unfit := unfit_links(result):
        lines = [f"- {literal(k.url)}: {SHOWS[k.shows[c.id]].lower()}. \u201c{literal(c.text)}\u201d" for k, c in unfit]
        st.warning("These links may not back up the statement beside them:\n" + "\n".join(lines))
    if result.opinion.left_out:
        st.info(f"{result.opinion.left_out} less important statements were left out. A deeper check covers more.")
    name = f"second-opinion-{run.id[:8]}"
    cells = st.columns(4)
    markdown = result.opinion.markdown
    icon = ":material/download:"
    cells[0].download_button("Markdown", markdown, f"{name}.md", "text/markdown", icon=icon, width="stretch")
    pdf = service.export(run.id, "pdf")[0]
    cells[1].download_button("PDF", pdf, f"{name}.pdf", "application/pdf", icon=icon, width="stretch")
    data = result.model_dump_json(indent=2)
    cells[2].download_button("All data (JSON)", data, f"{name}.json", "application/json", icon=icon, width="stretch")
    with cells[3]:
        delete_button(service, run, go=None)


def _badge(claim: Claim) -> str:
    name = label(claim)
    return f":{COLOUR[name]}-badge[:material/{ICON[name]}: {name}]"


def _marked(result: ResearchResult) -> None:
    st.caption(NOTE)
    by_sentence = claims_of(result.opinion, result.claims)
    missing = {k.url for k in result.opinion.links if k.state == LinkState.MISSING}
    text = ""
    for sentence in result.opinion.sentences:
        marks = "".join(f" {_badge(c)}" for c in by_sentence.get(sentence.number, []))
        if missing & set(sentence.links):
            marks += " :red-badge[:material/link_off: Link does not exist]"
        gap = "\n\n" if "\n" in sentence.lead else " "
        shown = literal(readable(sentence.text)) or literal(" ".join(sentence.links))
        text += f"{gap}{shown}{marks}"
    with st.container(border=True):
        st.markdown(text)
    corrected, by_hand = corrected_text(result.opinion)
    if corrected:
        st.subheader("Corrected answer")
        st.caption(CORRECTED_NOTE)
        st.code(corrected, language=None, wrap_lines=True)
    if by_hand:
        st.caption(by_hand_note(by_hand))


def _statements(result: ResearchResult) -> None:
    if not result.claims:
        st.write("The answer has no statement that a source could confirm or refute.")
    sources = {s.id: s for s in result.sources}
    for claim in sorted(result.claims, key=lambda c: ORDER.index(label(c))):
        with st.container(border=True):
            st.markdown(f"{_badge(claim)} {literal(claim.text)}")
            st.caption(link_citations(claim.explanation, sources))
            for item in claim.evidence:
                source = sources.get(item.source_id)
                verb = "Supports" if item.stance == "supports" else "Contradicts"
                where = "Linked in the answer" if source and not source.for_verification else "Found by tueswarm"
                title = literal(source.title) if source else ""
                st.markdown(
                    f"**{verb}** \u00b7 {link_citations(f'[{item.source_id}]', sources)} {title} \u00b7 {where}"
                )
                st.text(f"\u201c{item.quote}\u201d")


def _links(result: ResearchResult) -> None:
    if not result.opinion.links:
        st.write("The answer has no links. Ask the AI for its sources, then check the new answer.")
    texts = {c.id: c.text for c in result.claims}
    colours = {LinkState.READ: "green", LinkState.MISSING: "red", LinkState.UNREAD: "gray"}
    for link in result.opinion.links:
        with st.container(border=True):
            st.markdown(f":{colours[link.state]}-badge[{LINK_LABELS[link.state]}] {literal(link.url)}")
            if link.note:
                st.caption(literal(link.note))
            for key, shows in link.shows.items():
                mark = {Shows.ALL: "green", Shows.PART: "orange", Shows.DIFFERS: "red"}.get(shows, "gray")
                st.markdown(f":{mark}-badge[{SHOWS[shows]}] {literal(texts.get(key, key))}")
