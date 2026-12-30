"""Streamlit web app: streamlit run app.py"""
from __future__ import annotations

import importlib
import os
import threading
import time
from datetime import date
from pathlib import Path

import streamlit as st

# Streamlit secrets become environment variables before the package reads them.
try:
    for key, value in st.secrets.items():
        if isinstance(value, str):
            os.environ.setdefault(key, value)
except Exception:
    pass  # no secrets file: fall back to .env

from sourcewright import citations, config, formatting, limits, storage, visitor  # light; AI libraries load later
from ui import dashboard, graph_view, live_draft, theme

RUN_LIMITS = limits.RUN_LIMITS


@st.cache_resource(ttl=3600, show_spinner=False)
def purge_old_runs(root: str) -> None:
    """Delete expired runs, at most once an hour."""
    storage.purge()


def score_history(runs: list, current: str) -> list:
    """(date, score, title, is_current) for each saved run that has a score, oldest first."""
    points = []
    for run in reversed(runs):
        title, score = storage.summary(run)
        saved = storage.saved_at(run)
        if score is not None:
            points.append((saved.strftime("%d %b") if saved else "", score, title, str(run) == current))
    return points


def set_result(result: dict, owner: str) -> None:
    """Show a run. The score history is read here, once, so ordinary reruns never touch saved runs."""
    st.session_state.result = result
    st.session_state.points = score_history(storage.list_runs(owner), result["run_dir"])
    st.session_state.pop("failed", None)


def open_run(owner: str, run_id: str) -> None:
    result = storage.load_run(owner, run_id)  # only ever looks inside this visitor's folder
    if result:
        st.session_state.pop("notice", None)
        set_result(result, owner)
        st.session_state.redraw = True


def clear_history(owner: str) -> None:
    storage.clear(owner)
    for key in ("result", "points", "confirm_clear", "notice", "failed"):
        st.session_state.pop(key, None)
    st.session_state.redraw = True


def run_label(run) -> str:
    title = storage.summary(run)[0]
    saved = storage.saved_at(run)
    return f"{title} ({saved:%d %b %H:%M:%S})" if saved else title


@st.fragment
def history_panel(owner: str) -> None:
    """The History button. Saved runs are read only while it is open, and opening it reruns only this panel."""
    if st.session_state.pop("redraw", False):
        st.rerun()  # a saved run was opened or the history cleared: the rest of the page has to change too
    panel = st.popover("History", width="stretch", key="history", on_change="rerun")
    if not panel.open:
        st.session_state.pop("confirm_clear", None)
        return
    with panel:
        runs = storage.list_runs(owner)
        if runs:
            labels = {run.name: run_label(run) for run in runs}
            chosen = st.selectbox("Saved runs", list(labels), format_func=lambda name: labels.get(name, name))
            st.button("Open", width="stretch", on_click=open_run, args=(owner, chosen))
        else:
            st.caption("No saved runs yet.")
        st.caption(f"Only this browser can see these. Runs are deleted after {storage.KEEP_DAYS} days.")
        if st.session_state.get("confirm_clear") and runs:
            st.warning("Delete all your saved runs? This cannot be undone.")
            yes, no = st.columns(2)
            yes.button("Delete all", type="primary", width="stretch", on_click=clear_history, args=(owner,))
            no.button("Cancel", width="stretch", on_click=st.session_state.pop, args=("confirm_clear", None))
        else:
            st.button("Clear history", width="stretch", disabled=not runs,
                      on_click=st.session_state.__setitem__, args=("confirm_clear", True))


@st.cache_resource(show_spinner=False)
def preload() -> threading.Thread:
    """Import the pipeline and its heavy libraries once, without blocking the page."""
    def load() -> None:
        time.sleep(3)  # let the browser finish loading the page on small servers
        importlib.import_module("sourcewright.graph")

    thread = threading.Thread(target=load, daemon=True)
    thread.start()
    return thread


def load_graph():
    """Wait for the background import if it is still running, then return the module."""
    preload().join()
    return importlib.import_module("sourcewright.graph")


def stop_with(kind: str, message: str) -> None:
    """Keep a message across the rerun that switches the Generate button back on."""
    st.session_state.notice = (kind, message)
    st.rerun()


def run_pipeline(canvas, owner: str, request: tuple):
    """Run the graph once: the draft word by word on the left, the pipeline picture on the right.

    Returns when the work is done, which is usually before the page has shown every word. The function it
    returns shows the rest.
    """
    progress = graph_view.Progress(request[0].strip(), request[1])
    progress.start()
    draft = live_draft.Draft()
    held: list = []  # what happened from the Writers on: the graph shows it after the last word
    draft_side, graph_side = canvas.container(key="running").columns([2, 3], gap="medium")
    with draft_side, st.container(key="draftcard"):
        theme.draw('<div class="run-head"><div class="run-name"><span class="run-title">Live draft</span>'
                   '<span class="run-meta">Typed word by word</span></div></div>')
        page = st.container(height=480, key="livedraft", autoscroll=True).empty()
    picture = graph_side.empty()

    def redraw() -> None:
        theme.draw(graph_view.render(progress), picture)

    def add_word() -> bool:
        """Put the next word on the page. The Writers card counts the sections that are fully there."""
        text = draft.reveal()
        if not text:
            return False
        page.markdown(text)
        on_screen = draft.sections_on_screen()
        if on_screen != progress.written:
            progress.written = on_screen
            redraw()
        return True

    def catch_up(pause: float) -> None:
        """Play the held steps in the order they really happened."""
        progress.written = 0
        for key, update in held:
            progress.advance(key, update, inputs["target_score"], inputs["max_revisions"])
            if progress.status["write"] != "running":  # the sections are already on screen: one step for them all
                time.sleep(pause)
                redraw()

    redraw()
    page.caption(live_draft.WAITING)
    try:
        graph = load_graph()
        inputs = graph.request(*request, owner=owner)
        for event in live_draft.paced(graph.stream_events(inputs)):
            if event is None:  # the next beat: add the next word
                add_word()
                continue
            kind, key, update = event
            if kind == "token":
                draft.token(update["part"], update["text"])
                continue
            draft.finished(key, update)
            if key in ("route", "search", "read", "plan"):  # nothing is being typed yet: show it as it happens
                progress.advance(key, update, inputs["target_score"], inputs["max_revisions"])
                redraw()
                continue
            held.append((key, update))
            if key == "finish":  # the result is ready; the page opens once the words and the graph are done
                set_result(storage.load(Path(update["run_dir"])), owner)
    except Exception as error:
        catch_up(0)  # so the step that failed is the one marked
        progress.fail()
        st.session_state.failed = progress
        stop_with("error", f"The run stopped: {error}")

    def show_the_rest() -> None:
        while add_word():
            time.sleep(live_draft.FRAME)
        catch_up(live_draft.STEP)
        time.sleep(live_draft.STEP)  # let "Finished" be seen

    return show_the_rest


def run_within_limits(canvas, body, owner: str, request: tuple) -> None:
    """Every paid run passes through here: a free slot first, then the counted limit."""
    try:
        with limits.slot("run", size=config.max_concurrent_runs()):
            refusal = limits.take(RUN_LIMITS)
            if refusal:
                stop_with("warning", refusal)
            st.session_state.pop("result", None)
            body.empty()  # clear the previous result so it does not linger under the live graph
            show_the_rest = run_pipeline(canvas, owner, request)
    except limits.Busy as busy:
        stop_with("warning", str(busy))
    show_the_rest()  # outside the slot: showing words costs nothing and must not keep others waiting
    st.rerun()  # straight to the finished page


def show(result: dict) -> None:
    review = result.get("review") or {}
    scores = result.get("scores") or []
    unsourced = citations.research_failed(result.get("mode"), result.get("sources"))
    if unsourced:
        st.warning(citations.NO_SOURCES)
    theme.draw(dashboard.overview(result))
    points = st.session_state.get("points", [])
    if len(points) > 1:
        theme.draw(dashboard.history(points))

    document, critique, outline, sources, flow = st.tabs(["Document", "Review", "Plan", "Sources", "Run graph"])
    with document:
        document_text = formatting.clean(result["final"])  # also tidies older saved runs
        st.markdown(document_text)
        name = storage.slugify(result.get("title", "document"))
        st.download_button("Download Markdown", document_text, f"{name}.md", "text/markdown", on_click="ignore")
    with critique:
        st.subheader(formatting.clean(review.get("verdict", "No review saved")))
        if len(scores) > 1:
            st.caption("Scores by draft: " + ", ".join(map(str, scores)))
        for label, key in (("Strengths", "strengths"), ("Areas to improve", "improvements")):
            st.markdown(f"**{label}**")
            st.markdown(formatting.clean("\n".join(f"- {item}" for item in review.get(key, []))))
    with outline:
        for section in (result.get("plan") or {}).get("sections", []):
            with st.expander(f"{section['id']}. {section['title']}"):
                st.write(section["goal"])
                st.markdown("\n".join(f"- {bullet}" for bullet in section["bullets"]))
    with sources:
        if result.get("sources"):
            st.dataframe(
                result["sources"],
                hide_index=True,
                column_order=("title", "published_at", "url"),
                column_config={"url": st.column_config.LinkColumn()},
            )
        elif unsourced:
            st.info("Web research was tried but found no sources.")
        else:
            st.info("This topic was written without web research.")
    with flow:
        theme.draw(graph_view.render(graph_view.Progress.from_result(result)))


st.set_page_config(page_title="Sourcewright", page_icon="✒️", layout="wide")
theme.apply()
visitor.remember()
owner = visitor.visitor_id()
purge_old_runs(str(config.output_dir()))
pending = st.session_state.pop("pending", None)  # set by Generate; the run happens on this pass

name_side, history_side = st.columns([5, 1], vertical_alignment="center")
with name_side:
    theme.brand("Sourcewright", "Researched, cited and reviewed writing from a single topic.")

with st.container(key="searchbar"):
    with st.form("search", border=False):
        topic_box, format_box, options_box, button_box = st.columns(
            [5.2, 1.5, 1.3, 1.3], vertical_alignment="center"
        )
        topic = topic_box.text_input(
            "Topic", placeholder="e.g. How vector databases work", label_visibility="collapsed",
            max_chars=config.MAX_TOPIC_CHARS,
        )
        kind = format_box.selectbox("Format", ["article", "report"], format_func=str.title,
                                    label_visibility="collapsed")
        with options_box.popover("Options", width="stretch"):
            as_of = st.date_input("As-of date", value=date.today())
            always_research = st.checkbox("Always research the web", value=True)
            target_score = st.slider("Target critic score", 0, 10, 8)
            max_revisions = st.slider("Maximum revisions", 0, config.MAX_REVISIONS, 1)
        # Switched off while a run is going, so one session can only have one run at a time.
        start = button_box.form_submit_button("Generate", type="primary", width="stretch",
                                              disabled=pending is not None)

with history_side:
    if pending:
        st.popover("History", width="stretch", disabled=True)  # using it would interrupt the run
    else:
        history_panel(owner)

if start:
    for key in ("notice", "failed"):
        st.session_state.pop(key, None)
    if not topic.strip():
        st.warning("Please enter a topic.")
    elif len(topic.strip()) > config.MAX_TOPIC_CHARS:
        st.warning(f"The topic is too long. Use {config.MAX_TOPIC_CHARS} characters or fewer.")
    elif not os.getenv("OPENAI_API_KEY"):
        st.error("OPENAI_API_KEY is not set. Add it to .env or to Streamlit secrets.")
    else:
        st.session_state.pending = (topic, kind, as_of.isoformat(), target_score, max_revisions, always_research)
        st.rerun()

if "notice" in st.session_state:
    level, message = st.session_state.notice
    getattr(st, level)(message)

canvas = st.empty()  # the pipeline graph: shown when idle and while running
body = st.empty()    # the finished result

if pending:
    run_within_limits(canvas, body, owner, pending)

if "result" in st.session_state:
    with body.container():
        show(st.session_state.result)
else:
    theme.draw(graph_view.render(st.session_state.get("failed") or graph_view.Progress()), canvas)

preload()  # last line on purpose: the page is already on screen when loading starts
