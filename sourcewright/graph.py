"""Wiring of the LangGraph pipeline, shared by the web app and the command line."""
from __future__ import annotations

from datetime import date
from typing import Iterator, Optional, Tuple

from langgraph.graph import END, START, StateGraph

from . import nodes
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
    ("finish", "Publisher", "Adds diagrams and sources, then saves"),
]


def build():
    graph = StateGraph(State)
    for key, _, _ in STAGES:
        graph.add_node(key, getattr(nodes, key))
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
    images_enabled: bool = True,
    target_score: int = 8,
    max_revisions: int = 1,
    always_research: bool = True,
) -> State:
    return {
        "topic": topic.strip(),
        "format": format,
        "as_of": as_of or date.today().isoformat(),
        "images_enabled": images_enabled,
        "target_score": target_score,
        "max_revisions": max_revisions,
        "always_research": always_research,
    }


def stream(inputs: State) -> Iterator[Tuple[str, dict]]:
    """Run once, yielding (stage, update) as each agent finishes."""
    for chunk in build().stream(inputs, stream_mode="updates"):
        for stage, update in chunk.items():
            yield stage, update or {}
