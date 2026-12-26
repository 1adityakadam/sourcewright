"""Streamlit web app: streamlit run app.py"""
from __future__ import annotations

import importlib
import os
import threading
import time
from datetime import date, datetime
from pathlib import Path

import streamlit as st

# Streamlit secrets become environment variables before the package reads them.
try:
    for key, value in st.secrets.items():
        if isinstance(value, str):
            os.environ.setdefault(key, value)
except Exception:
    pass  # no secrets file: fall back to .env

import dashboard
import graph_view
import theme
from sourcewright import formatting, storage  # light; the AI libraries are loaded later

# A saved run never changes, so its title and score only need to be read once.
@st.cache_data(show_spinner=False, max_entries=100)
def run_summary(run_dir: str) -> tuple:
    saved = storage.load(Path(run_dir))
    return saved.get("title", Path(run_dir).name), (saved.get("review") or {}).get("score")


def run_title(run_dir: str) -> str:
    return run_summary(run_dir)[0]


def score_history(runs: list, current: str) -> list:
    """(date, score, title, is_current) for each saved run that has a score, oldest first."""
    points = []
    for run in reversed(runs):
        title, score = run_summary(str(run))
        try:
            day = datetime.strptime(run.name[:8], "%Y%m%d").strftime("%d %b")
        except ValueError:
            day = ""
        if score is not None:
            points.append((day, score, title, str(run) == current))
    return points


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


def run_pipeline(canvas, *request: object) -> None:
    """Run the graph once, redrawing the pipeline picture as each agent finishes."""
    progress = graph_view.Progress()
    progress.start()
    theme.draw(graph_view.render(progress), canvas)
    try:
        graph = load_graph()
        inputs = graph.request(*request)
        for key, update in graph.stream(inputs):
            progress.advance(key, update, inputs["target_score"], inputs["max_revisions"])
            theme.draw(graph_view.render(progress), canvas)
            if key == "finish":
                st.session_state.result = storage.load(Path(update["run_dir"]))
    except Exception as error:
        progress.fail()
        theme.draw(graph_view.render(progress), canvas)
        st.error(f"The run stopped: {error}")
        st.stop()
    st.rerun()


def show(result: dict, runs: list) -> None:
    review = result.get("review") or {}
    scores = result.get("scores") or []
    theme.draw(dashboard.overview(result))
    points = score_history(runs, result["run_dir"])
    if len(points) > 1:
        theme.draw(dashboard.history(points))

    document, critique, outline, sources, flow = st.tabs(["Document", "Review", "Plan", "Sources", "Run graph"])
    with document:
        document_text = formatting.clean(result["final"])  # also tidies older saved runs
        st.markdown(document_text)
        name = storage.slugify(result.get("title", "document"))
        st.download_button("Download Markdown", document_text, f"{name}.md", "text/markdown")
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
        else:
            st.info("This topic was written without web research.")
    with flow:
        theme.draw(graph_view.render(graph_view.Progress.from_result(result)))


st.set_page_config(page_title="Sourcewright", page_icon="✒️", layout="wide")
theme.apply()
runs = storage.list_runs()

name_side, history_side = st.columns([5, 1], vertical_alignment="center")
with name_side:
    theme.brand("Sourcewright", "Researched, cited and reviewed writing from a single topic.")
with history_side:
    if runs:
        with st.popover("History", width="stretch"):
            chosen = st.selectbox("Saved runs", runs, format_func=lambda p: run_title(str(p)))
            if st.button("Open", width="stretch"):
                st.session_state.result = storage.load(chosen)

with st.container(key="searchbar"):
    with st.form("search", border=False):
        topic_box, format_box, options_box, button_box = st.columns(
            [5.2, 1.5, 1.3, 1.3], vertical_alignment="center"
        )
        topic = topic_box.text_input(
            "Topic", placeholder="e.g. How vector databases work", label_visibility="collapsed"
        )
        kind = format_box.selectbox("Format", ["article", "report"], format_func=str.title,
                                    label_visibility="collapsed")
        with options_box.popover("Options", width="stretch"):
            as_of = st.date_input("As-of date", value=date.today())
            always_research = st.checkbox("Always research the web", value=True)
            target_score = st.slider("Target critic score", 0, 10, 8)
            max_revisions = st.slider("Maximum revisions", 0, 3, 1)
        start = button_box.form_submit_button("Generate", type="primary", width="stretch")

if start:
    if not topic.strip():
        st.warning("Please enter a topic.")
        start = False
    elif not os.getenv("OPENAI_API_KEY"):
        st.error("OPENAI_API_KEY is not set. Add it to .env or to Streamlit secrets.")
        start = False

canvas = st.empty()  # the pipeline graph: shown when idle and while running
body = st.empty()    # the finished result

if start:
    st.session_state.pop("result", None)
    body.empty()  # clear the previous result so it does not linger under the live graph
    run_pipeline(canvas, topic, kind, as_of.isoformat(), target_score, max_revisions, always_research)

if "result" in st.session_state:
    with body.container():
        show(st.session_state.result, runs)
else:
    theme.draw(graph_view.render(graph_view.Progress()), canvas)

preload()  # last line on purpose: the page is already on screen when loading starts
