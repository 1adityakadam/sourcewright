"""Streamlit web app: streamlit run app.py"""
from __future__ import annotations

import importlib
import os
import re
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

import theme
from sourcewright import storage  # light; the AI libraries are loaded later

IMAGE_LINE = re.compile(r"^!\[([^\]]*)\]\(([^)\s]+)\)\n\*(.*)\*$", re.MULTILINE)


# A saved run never changes, so its title and zip only need to be read once.
@st.cache_data(show_spinner=False, max_entries=100)
def run_title(run_dir: str) -> str:
    return storage.load(Path(run_dir)).get("title", Path(run_dir).name)


@st.cache_data(show_spinner=False, max_entries=10)
def run_bundle(run_dir: str) -> bytes:
    return storage.bundle(Path(run_dir))


def render(markdown: str, run_dir: Path) -> None:
    """Render Markdown, loading diagrams that are stored inside the run folder."""
    position = 0
    for match in IMAGE_LINE.finditer(markdown):
        st.markdown(markdown[position : match.start()])
        _, link, caption = match.groups()
        target = link if link.startswith("https://") else (run_dir / link).resolve()
        if isinstance(target, str):
            st.image(target, caption=caption)
        elif target.is_relative_to(run_dir.resolve()) and target.is_file():
            st.image(str(target), caption=caption)
        else:
            st.caption(f"Missing image: {caption}")
        position = match.end()
    st.markdown(markdown[position:])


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


def run_pipeline(*request: object) -> None:
    """Run the graph once, updating a live card for each agent."""
    with st.spinner("Getting the agents ready..."):
        graph = load_graph()
    inputs = graph.request(*request)
    slots = {key: st.empty() for key, _, _ in graph.STAGES}
    names = {key: (name, note) for key, name, note in graph.STAGES}
    for key, slot in slots.items():
        if key not in ("search", "read", "revise"):  # optional stages appear only if they run
            slot.markdown(theme.stage(*names[key], "waiting"), unsafe_allow_html=True)

    def mark(key: str, status: str) -> None:
        slots[key].markdown(theme.stage(*names[key], status), unsafe_allow_html=True)

    mark("route", "running")
    scores: list = []
    revisions = 0
    try:
        for key, update in graph.stream(inputs):
            mark(key, "done")
            if key == "route" and update.get("mode") != "closed_book":
                mark("read", "waiting")
            scores += update.get("scores", [])
            revisions = update.get("revisions", revisions)
            rewrite = bool(scores) and max(scores) < inputs["target_score"] and revisions < inputs["max_revisions"]
            upcoming = {
                "route": "search" if update.get("mode") != "closed_book" else "plan",
                "search": "read",
                "read": "plan",
                "plan": "write",
                "write": "assemble",
                "assemble": "review",
                "review": "revise" if rewrite else "finish",
                "revise": "review",
            }.get(key)
            if upcoming:
                mark(upcoming, "running")
            if key == "finish":
                st.session_state.result = storage.load(Path(update["run_dir"]))
    except Exception as error:
        st.error(f"The run stopped: {error}")
        st.stop()
    st.rerun()


def show(result: dict) -> None:
    run_dir = Path(result["run_dir"])
    review = result.get("review") or {}
    scores = result.get("scores") or []
    theme.stats([
        ("Critic score", f"{review.get('score', 0)}/10"),
        ("Words", f"{len(result['final'].split()):,}"),
        ("Sources cited", result.get("cited", 0)),
        ("Revisions", max(len(scores) - 1, 0)),
    ])

    document, critique, outline, sources = st.tabs(["Document", "Review", "Plan", "Sources"])
    with document:
        render(result["final"], run_dir)
        left, right = st.columns(2)
        name = storage.slugify(result.get("title", "document"))
        left.download_button("Download Markdown", result["final"], f"{name}.md", "text/markdown")
        right.download_button("Download bundle (zip)", run_bundle(str(run_dir)), f"{name}.zip", "application/zip")
    with critique:
        st.subheader(review.get("verdict", "No review saved"))
        if len(scores) > 1:
            st.caption("Scores by draft: " + ", ".join(map(str, scores)))
        for label, key in (("Strengths", "strengths"), ("Areas to improve", "improvements")):
            st.markdown(f"**{label}**")
            st.markdown("\n".join(f"- {item}" for item in review.get(key, [])))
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


st.set_page_config(page_title="Sourcewright", page_icon="✒️", layout="wide")
theme.apply()

# The main text goes first so it appears before the sidebar widgets are drawn.
theme.header("Sourcewright", "Researched, cited and reviewed writing from a single topic.")
intro = st.empty()
if "result" not in st.session_state:
    intro.info("Enter a topic in the sidebar and choose Generate.")

with st.sidebar:
    st.markdown('<div class="brand">Sourcewright</div>', unsafe_allow_html=True)
    topic = st.text_area("Topic", height=110, placeholder="e.g. How vector databases work")
    kind = st.radio("Format", ["article", "report"], format_func=str.title, horizontal=True)
    as_of = st.date_input("As-of date", value=date.today())
    with st.expander("Options"):
        always_research = st.checkbox("Always research the web", value=True)
        images_enabled = st.checkbox("Generate diagrams", value=True)
        target_score = st.slider("Target critic score", 0, 10, 8)
        max_revisions = st.slider("Maximum revisions", 0, 3, 1)
    start = st.button("Generate", type="primary", width="stretch")

    runs = storage.list_runs()
    if runs:
        st.divider()
        chosen = st.selectbox("History", runs, format_func=lambda p: run_title(str(p)))
        if st.button("Open", width="stretch"):
            st.session_state.result = storage.load(chosen)

if start or "result" in st.session_state:
    intro.empty()

if start:
    if not topic.strip():
        st.warning("Please enter a topic.")
    elif not os.getenv("OPENAI_API_KEY"):
        st.error("OPENAI_API_KEY is not set. Add it to .env or to Streamlit secrets.")
    else:
        st.session_state.pop("result", None)
        run_pipeline(topic, kind, as_of.isoformat(), images_enabled, target_score, max_revisions, always_research)

if "result" in st.session_state:
    show(st.session_state.result)

preload()  # last line on purpose: the page is already on screen when loading starts
