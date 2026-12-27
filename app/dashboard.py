"""Page layout and navigation."""

from __future__ import annotations

from pathlib import Path

import streamlit as st

from app.components import comparison, look, monitor, opinion, research_form, results
from app.components.common import STATUS_TEXT, literal, status_text, when
from app.components.login import allowed
from database.repository import RunNotFound, RunSummary
from models.research import RunStatus
from services.research_service import NotConfigured, NotResumable, QueueFull, ResearchService, get_service


def go(view: str, run_id: str | None = None) -> None:
    st.query_params.clear()
    st.query_params["view"] = view
    if run_id:
        st.query_params["run"] = run_id


PAGE = 20
RECENT = 5
MARK = Path(__file__).parent / "static" / "mark.svg"
VIEWS = {"home": "Check an answer", "new": "New research", "history": "History", "compare": "Compare"}


def render() -> None:
    service = get_service()
    # The status is only in the way while all is well. If something is missing, it is what the visitor needs.
    sidebar = "expanded" if service.settings.problems() else "collapsed"
    st.set_page_config(page_title="tueswarm", page_icon=MARK, layout="wide", initial_sidebar_state=sidebar)
    look.style()
    if not allowed(service.settings):
        return
    view = st.query_params.get("view", "home")
    run_id = st.query_params.get("run")
    with st.sidebar:
        _system_status(service)
    # In the page rather than the sidebar, which stays open over the page on a phone.
    with st.container(horizontal=True, vertical_alignment="center"):
        look.brand()
        for name, title in VIEWS.items():
            here = name == ("home" if view == "check" else view)
            st.button(title, type="secondary" if here else "tertiary", on_click=go, args=(name,), key=f"go-{name}")
    if view == "new":
        research_form.render(service, go)
    elif view == "history":
        _history(service)
    elif view == "compare":
        comparison.render(service)
    elif view == "run" and run_id:
        _run_page(service, run_id)
    else:
        _home(service)


def _system_status(service: ResearchService) -> None:
    settings = service.settings
    problems = settings.problems()
    st.markdown("**System status**")
    if problems:
        st.error("Not ready:\n" + "\n".join(f"- {p}" for p in problems))
    else:
        st.success("Ready", icon=":material/check:")
    if not problems and st.button("Test the model", icon=":material/network_check:", width="stretch"):
        with st.spinner("Asking the model a question..."):
            check = service.check_model()
        (st.success if check.ok else st.error)(check.message)
    for notice in settings.notices():
        st.caption(notice)
    web = settings.search_provider if settings.web_search_ready else "off"
    st.caption(f"Model: {settings.openai_model or 'not set'}")
    st.caption(f"Web search: {web}")
    st.caption(f"Academic: {', '.join(settings.academic_provider_list) or 'off'}")


def _home(service: ResearchService) -> None:
    opinion.render_form(service, go)
    if service.repository.list_runs(1):
        _recent(service)


@st.fragment(run_every=5)
def _recent(service: ResearchService) -> None:
    st.subheader("Recent")
    for run in service.repository.list_runs(RECENT):
        _run_card(run)


def _history(service: ResearchService) -> None:
    st.title("History")
    if not service.repository.list_runs(1):
        st.write("Nothing here yet. Check an answer or start new research, and it is kept here.")
        return
    search = st.text_input("Search", placeholder="Words from the answer, topic or question", key="history_search")
    _run_list(service, search)


@st.fragment(run_every=5)
def _run_list(service: ResearchService, search: str) -> None:
    shown = st.session_state.setdefault("runs_shown", PAGE)
    runs = service.repository.list_runs(shown + 1, search=search)
    if not runs:
        st.write("Nothing matches that search.")
    for run in runs[:shown]:
        _run_card(run)
    if len(runs) > shown and st.button("Show more"):
        st.session_state["runs_shown"] = shown + PAGE
        st.rerun(scope="fragment")


def _run_card(run: RunSummary) -> None:
    with st.container(border=True):
        text, action = st.columns([6, 1], vertical_alignment="center")
        text.markdown(f"**{literal(run.topic)}**")
        if not run.second_opinion:
            text.write(literal(run.question))
        kind = "Checked answer" if run.second_opinion else "Research"
        score = f", quality {run.quality_score}/100" if run.quality_score is not None else ""
        text.caption(f"{kind}, {when(run.created_at)}. {status_text(run)}{score}.")
        if action.button("Open", key=f"open-{run.id}", width="stretch"):
            go("run", run.id)
            st.rerun(scope="app")


def _run_page(service: ResearchService, run_id: str) -> None:
    try:
        run = service.repository.summary(run_id)
    except RunNotFound:
        st.warning("This research no longer exists.")
        return
    st.title("What holds up" if run.second_opinion else literal(run.topic))
    if not run.second_opinion:
        st.write(literal(run.question))
    if not run.status.finished:
        monitor.render_live(service, run_id)
        return
    st.caption(f"{STATUS_TEXT[run.status]}, started {when(run.created_at)}, depth: {run.depth}")
    if run.progress.error:
        st.error(run.progress.error)
    actions = st.container(horizontal=True)
    with actions:
        _next_steps(service, run)
    (opinion if run.second_opinion else results).render(service, run, go, actions)


def _next_steps(service: ResearchService, run: RunSummary) -> None:
    if run.status != RunStatus.COMPLETED:
        help_text = "Continues after the last finished step, keeping the sources and claims already gathered."
        if st.button("Resume", icon=":material/resume:", type="primary", help=help_text):
            try:
                service.resume(run.id)
            except (NotConfigured, NotResumable, QueueFull) as error:
                st.error(str(error))
            else:
                st.rerun()
    if st.button("Run again", icon=":material/replay:", help="Opens the form with the same question and settings."):
        request = service.repository.load_result(run.id).request
        (opinion if request.answer else research_form).prefill(request)
        go("check" if request.answer else "new")
        st.rerun()
