"""Typed schemas passed between agents, and the graph state."""
from __future__ import annotations

import operator
from typing import Annotated, List, Literal, Optional, TypedDict

from pydantic import BaseModel, Field

Format = Literal["article", "report"]
Mode = Literal["closed_book", "hybrid", "open_book"]

RECENCY_DAYS = {"closed_book": 3650, "hybrid": 45, "open_book": 7}


class Route(BaseModel):
    mode: Mode
    reason: str
    queries: List[str] = Field(default_factory=list)


class Source(BaseModel):
    title: str
    url: str
    snippet: str = ""
    published_at: Optional[str] = None
    content: str = ""  # full page text, filled in by the reader


class Selection(BaseModel):
    urls: List[str] = Field(default_factory=list)


class Section(BaseModel):
    id: int
    title: str
    goal: str
    bullets: List[str]
    target_words: int
    requires_citations: bool = False
    requires_code: bool = False


class Plan(BaseModel):
    title: str
    audience: str
    tone: str
    sections: List[Section]


class Review(BaseModel):
    score: int = Field(..., description="Overall quality from 0 to 10.")
    strengths: List[str]
    improvements: List[str]
    verdict: str


class State(TypedDict, total=False):
    # request
    topic: str
    format: Format
    as_of: str
    always_research: bool
    owner: str  # which visitor's history the run is saved in; empty for the command line
    history: List[dict]  # earlier requests of the same API session
    target_score: int
    max_revisions: int
    words: int  # a length asked for in the topic; absent when none was
    # research
    mode: Mode
    queries: List[str]
    sources: List[Source]
    index: object  # retrieval.Index over the sources
    # writing
    plan: Plan
    sections: Annotated[List[tuple], operator.add]  # (section_id, markdown)
    evidence: Annotated[List[tuple], operator.add]  # (url, text) each writer was given
    draft: str
    # review
    review: Review
    best_draft: str
    best_review: Review
    revisions: int
    best_fits: bool   # the best draft is within the asked length
    needs_work: bool  # below the target score, or too long
    scores: Annotated[List[int], operator.add]
    # output
    timings: Annotated[List[tuple], operator.add]  # (stage, start, end)
    run_dir: str
    final: str
