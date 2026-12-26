"""Time spent in each stage of a run, from (stage, start, end) records."""
from __future__ import annotations


def by_stage(records: list) -> dict:
    """Seconds per stage. Writers that overlap count once; a stage that repeats adds up."""
    spans: dict = {}
    for stage, start, end in records:
        spans.setdefault(stage, []).append((start, end))
    totals = {}
    for stage, intervals in spans.items():
        total, reached = 0.0, float("-inf")
        for start, end in sorted(intervals):
            total += max(end - max(start, reached), 0.0)
            reached = max(reached, end)
        totals[stage] = round(total, 2)
    return totals


def label(seconds: float) -> str:
    return "under 0.1 s" if seconds < 0.1 else f"{seconds:.1f} s"
