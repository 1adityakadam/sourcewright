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


class ImageSpec(BaseModel):
    after_heading: str = Field(..., description="Exact text of the '## ' heading the image belongs under.")
    filename: str
    alt: str
    caption: str
    prompt: str


class ImagePlan(BaseModel):
    images: List[ImageSpec] = Field(default_factory=list)


class State(TypedDict, total=False):
    # request
    topic: str
    format: Format
    as_of: str
    images_enabled: bool
    always_research: bool
    target_score: int
    max_revisions: int
    # research
    mode: Mode
    queries: List[str]
    sources: List[Source]
    # writing
    plan: Plan
    sections: Annotated[List[tuple], operator.add]  # (section_id, markdown)
    draft: str
    # review
    review: Review
    best_draft: str
    best_review: Review
    revisions: int
    scores: Annotated[List[int], operator.add]
    # output
    run_dir: str
    final: str
