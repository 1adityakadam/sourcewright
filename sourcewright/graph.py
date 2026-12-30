"""Wiring of the LangGraph pipeline, shared by the web app and the command line."""
from __future__ import annotations

import time
from datetime import date
from typing import Iterator, Optional, Tuple

from langgraph.graph import END, START, StateGraph

from . import config, length, nodes
from .models import State

STAGES = [
    ("route", "Router", "Decides how much research the topic needs"),
    ("search", "Searcher", "Runs web searches in parallel"),
    ("read", "Reader", "Picks the best sources and reads them"),
    ("plan", "Planner", "Outlines the sections"),
    ("write", "Writers", "Draft every section in parallel"),
    ("assemble", "Assembler", "Merges sections and checks links"),
    ("review", "Critic", "Scores the draft"),
    ("revise", "Reviser", "Rewrites when the score is below target"),
    ("finish", "Publisher", "Adds the source list, then saves"),
]


def _timed(key: str, node):
    def run(state):
        start = time.perf_counter()
        update = node(state)
        return {**update, "timings": [(key, start, time.perf_counter())]}

    return run


def build():
    graph = StateGraph(State)
    for key, _, _ in STAGES:
        graph.add_node(key, _timed(key, getattr(nodes, key)))
    graph.add_edge(START, "route")
    graph.add_conditional_edges("route", nodes.after_route, ["search", "plan"])
    graph.add_edge("search", "read")
    graph.add_edge("read", "plan")
    graph.add_conditional_edges("plan", nodes.fan_out, ["write"])
    graph.add_edge("write", "assemble")
    graph.add_edge("assemble", "review")
    graph.add_conditional_edges("review", nodes.after_review, ["revise", "finish"])
    graph.add_edge("revise", "review")
    graph.add_edge("finish", END)
    return graph.compile()


def request(
    topic: str,
    format: str = "article",
    as_of: Optional[str] = None,
    target_score: int = 8,
    max_revisions: int = 1,
    always_research: bool = True,
    owner: str = "",
    history: Optional[list] = None,
) -> State:
    """Check and bound a request. The web app and the command line both come through here."""
    topic = topic.strip()
    if not topic:
        raise ValueError("Please enter a topic.")
    if len(topic) > config.MAX_TOPIC_CHARS:
        raise ValueError(f"The topic is too long. Use {config.MAX_TOPIC_CHARS} characters or fewer.")
    inputs: State = {
        "topic": topic,
        "owner": owner,
        "format": format,
        "as_of": as_of or date.today().isoformat(),
        "target_score": target_score,
        "max_revisions": max(0, min(max_revisions, config.MAX_REVISIONS)),
        "always_research": always_research,
    }
    words = length.requested(topic)
    if words:
        inputs["words"] = words
    if history:
        inputs["history"] = history
    return inputs


# The run's name and tags in LangSmith. Tracing itself is switched on with LANGSMITH_TRACING and a key.
RUN_CONFIG = {"run_name": "sourcewright", "tags": ["sourcewright"]}


def stream(inputs: State) -> Iterator[Tuple[str, dict]]:
    """Run once, yielding (stage, update) as each agent finishes."""
    for chunk in build().stream(inputs, RUN_CONFIG, stream_mode="updates"):
        for stage, update in chunk.items():
            yield stage, update or {}


def stream_events(inputs: State) -> Iterator[Tuple[str, str, dict]]:
    """Run once, yielding ("stage", stage, update) and, while text is being written,
    ("token", stage, {"part": section id or "revision", "text": ...})."""
    for mode, chunk in build().stream(inputs, RUN_CONFIG, stream_mode=["updates", "messages"]):
        if mode == "updates":
            for stage, update in chunk.items():
                yield "stage", stage, update or {}
            continue
        message, meta = chunk
        stage = meta.get("langgraph_node")
        if stage in ("write", "revise") and isinstance(message.content, str) and message.content:
            yield "token", stage, {"part": meta.get("part"), "text": message.content}
