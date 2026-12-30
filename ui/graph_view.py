"""The pipeline drawn as a flow diagram that fills in while a run is going."""
from __future__ import annotations

import html
import math

from sourcewright import timing

INK, MUTED, LINE = "#1a1613", "#7a7168", "#d6cfc6"
RED, GREEN, ORANGE = "#d64545", "#2f9e6b", "#ff6b35"
# one colour per kind of step
PLAN, RESEARCH, WRITE, FIX, SHIP, ENDS = "#5b5bd6", "#2f7fd6", "#f08c2e", RED, GREEN, INK

# key: (centre x, centre y, width, height, accent, title, short description)
NODES = {
    "start": (70, 130, 100, 48, ENDS, "Start", ""),
    "route": (250, 130, 160, 80, PLAN, "Router", "picks research depth"),
    "search": (470, 130, 160, 80, RESEARCH, "Searcher", "searches the web"),
    "read": (690, 130, 160, 80, RESEARCH, "Reader", "reads the best pages"),
    "plan": (960, 130, 190, 80, PLAN, "Planner", "outlines the sections"),
    "write": (960, 320, 190, 80, WRITE, "Writers x N", "one per section"),
    "assemble": (720, 320, 170, 80, WRITE, "Assembler", "merges, checks links"),
    "review": (480, 320, 170, 80, PLAN, "Critic", "scores the draft"),
    "finish": (260, 320, 160, 80, SHIP, "Publisher", "adds sources, saves"),
    "end": (70, 320, 100, 48, ENDS, "End", ""),
    "revise": (480, 490, 170, 80, FIX, "Reviser", "rewrites the draft"),
}

# (from, to): (path, arrow tip x, tip y, arrow direction in degrees, label, label x, label y)
EDGES = {
    ("start", "route"): ("M120 130 L168 130", 170, 130, 0, "", 0, 0),
    ("route", "search"): ("M332 130 L386 130", 388, 130, 0, "", 0, 0),
    ("search", "read"): ("M552 130 L606 130", 608, 130, 0, "", 0, 0),
    ("read", "plan"): ("M772 130 L861 130", 863, 130, 0, "", 0, 0),
    ("route", "plan"): ("M262 90 C 330 16, 860 16, 940 86", 942, 88, 45, "skip research", 600, 30),
    ("plan", "write"): ("M960 170 L960 278", 960, 280, 90, "fan_out: one per section", 1074, 228),
    ("write", "assemble"): ("M865 320 L807 320", 805, 320, 180, "", 0, 0),
    ("assemble", "review"): ("M633 320 L569 320", 567, 320, 180, "", 0, 0),
    ("review", "finish"): ("M393 320 L344 320", 342, 320, 180, "passes", 368, 304),
    ("review", "revise"): ("M440 360 C 412 385, 412 425, 440 448", 443, 450, 40, "below target", 372, 410),
    ("revise", "review"): ("M520 450 C 548 425, 548 385, 521 362", 518, 360, 220, "score again", 586, 410),
    ("finish", "end"): ("M180 320 L122 320", 120, 320, 180, "", 0, 0),
    ("finish", "store"): ("M260 360 L260 449", 260, 451, 90, "save", 292, 402),
}

RUNNING_NOTES = {
    "route": "The Router is deciding how much research this topic needs.",
    "search": "The Searcher is running the web searches in parallel.",
    "read": "The Reader is choosing the best sources and reading them.",
    "plan": "The Planner is outlining the sections.",
    "write": "The Writers are drafting every section at the same time.",
    "assemble": "The Assembler is merging the sections and checking the links.",
    "review": "The Critic is scoring the draft out of 10.",
    "revise": "The Reviser is rewriting the draft from the Critic's feedback.",
    "finish": "The Publisher is adding the source list and saving the run.",
}
IDLE_NOTE = "Enter a topic and press Generate. The graph fills in as each agent finishes."


class Progress:
    """Which step is waiting, running, done or skipped. No drawing happens here."""

    def __init__(self) -> None:
        self.status = {key: "waiting" for key in NODES}
        self.status["store"] = "waiting"
        self.sections = 0
        self.written = 0
        self.scores: list = []
        self.revisions = 0
        self.records: list = []  # (stage, start, end) as they arrive
        self.seconds: dict = {}  # stage -> time spent in it
        self.note = IDLE_NOTE

    def start(self) -> None:
        self.status["start"] = "done"
        self._run("route")

    def _run(self, key: str) -> None:
        self.status[key] = "running"
        self.note = RUNNING_NOTES[key]

    def advance(self, key: str, update: dict, target: int, max_revisions: int) -> None:
        """Record that a step finished and mark the one that runs next."""
        self.records += update.get("timings", [])
        self.seconds = timing.by_stage(self.records)
        self.status[key] = "done"
        if key == "route":
            if update.get("mode") == "closed_book":
                self.status["search"] = self.status["read"] = "skipped"
                self._run("plan")
            else:
                self._run("search")
        elif key == "plan":
            self.sections = len(update["plan"].sections) if update.get("plan") else 0
            self._run("write")
        elif key == "write":  # arrives once per section
            self.written += 1
            if self.written < self.sections:
                self._run("write")
            else:
                self._run("assemble")
        elif key == "review":
            self.scores += update.get("scores", [])
            if self.scores and max(self.scores) < target and self.revisions < max_revisions:
                self._run("revise")
            else:
                if not self.revisions:
                    self.status["revise"] = "skipped"
                self._run("finish")
        elif key == "revise":
            self.revisions = update.get("revisions", self.revisions + 1)
            self._run("review")
        elif key == "finish":
            self.status["store"] = self.status["end"] = "done"
            self.note = "Finished. The document is saved."
        else:
            self._run({"search": "read", "read": "plan", "assemble": "review"}[key])

    def fail(self) -> None:
        for key, status in self.status.items():
            if status == "running":
                self.status[key] = "failed"
        self.note = "The run stopped at the step marked in red."

    @classmethod
    def from_result(cls, result: dict) -> "Progress":
        """Rebuild the path a saved run took."""
        progress = cls()
        progress.status = {key: "done" for key in progress.status}
        if result.get("mode") == "closed_book":
            progress.status["search"] = progress.status["read"] = "skipped"
        progress.scores = result.get("scores") or []
        progress.revisions = max(len(progress.scores) - 1, 0)
        if not progress.revisions:
            progress.status["revise"] = "skipped"
        progress.sections = progress.written = len((result.get("plan") or {}).get("sections", []))
        progress.seconds = result.get("timings") or {}
        progress.note = "State in, state out. The solid lines show the path this run took."
        if progress.seconds:
            total = timing.label(sum(progress.seconds.values()))
            progress.note = f"This run took {total}. The solid lines show the path it took."
        return progress


def _text(x: float, y: float, value: str, size: float = 15, fill: str = INK, weight: int = 400,
          extra: str = "") -> str:
    return (f'<text x="{x}" y="{y}" font-size="{size}" font-weight="{weight}" fill="{fill}" text-anchor="middle" '
            f"{extra}>{html.escape(value)}</text>")


def _rect(x: float, y: float, w: float, h: float, fill: str = "#fff", stroke: str = LINE, width: float = 1.5,
          radius: float = 12, extra: str = "") -> str:
    return (f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{radius}" fill="{fill}" stroke="{stroke}" '
            f'stroke-width="{width}" {extra}/>')


def _accent(x: float, y: float, h: float, colour: str) -> str:
    """The coloured stripe down the left of a box."""
    return (f'<path d="M{x + 12} {y} H{x + 6} V{y + h} H{x + 12} A12 12 0 0 1 {x} {y + h - 12} V{y + 12} '
            f'A12 12 0 0 1 {x + 12} {y} Z" fill="{colour}"/>')


def _caption(key: str, progress: Progress) -> str:
    """The line under a node's name: live numbers where there are any."""
    status = progress.status[key]
    if status == "skipped":
        return "skipped"
    if status == "failed":
        return "stopped here"
    spent = timing.label(progress.seconds[key]) if key in progress.seconds and status == "done" else ""
    if key == "write" and progress.sections:
        if spent:
            return f"{progress.sections} sections in {spent}"
        return f"{progress.written} of {progress.sections} sections drafted"
    if key == "review" and progress.scores:
        scores = ", then ".join(f"{score}/10" for score in progress.scores[-2:])
        return f"{scores} in {spent}" if spent else f"scored {scores}"
    if key == "revise" and progress.revisions:
        rewrites = f"{progress.revisions} rewrite" + ("s" if progress.revisions > 1 else "")
        return f"{rewrites} in {spent}" if spent else rewrites
    return f"done in {spent}" if spent else NODES[key][6]


def _node(key: str, progress: Progress) -> str:
    cx, cy, w, h, accent, title, _ = NODES[key]
    status = progress.status[key]
    x, y = cx - w / 2, cy - h / 2
    parts = [f'<g class="node {status}">']
    if key in ("start", "end"):  # small dark pills at both ends
        parts.append(_rect(x, y, w, h, INK, INK, radius=h / 2))
        parts.append(_text(cx, cy + 6, title, 19, "#fff", 600))
        parts.append("</g>")
        return "".join(parts)
    if key == "write":  # a stack of cards: several writers at once
        parts += [_rect(x + offset, y + offset, w, h) for offset in (12, 6)]
    if status == "running":
        parts.append(_rect(x - 7, y - 7, w + 14, h + 14, "none", ORANGE, 3, 17, 'class="halo"'))
    stroke = RED if status == "failed" else ORANGE if status == "running" else LINE
    dash = 'stroke-dasharray="6 5"' if status == "skipped" else ""
    parts.append(_rect(x, y, w, h, stroke=stroke, width=2 if status in ("running", "failed") else 1.5, extra=dash))
    parts.append(_accent(x, y, h, RED if status == "failed" else accent))
    caption = _caption(key, progress)
    parts.append(_text(cx + 3, cy - 5 if caption else cy + 7, title, 23, INK, 600))
    if caption:
        parts.append(_text(cx + 3, cy + 20, caption, 15.5, MUTED))
    if status == "done":
        tx, ty = x + w - 2, y + 2
        parts.append(f'<circle cx="{tx}" cy="{ty}" r="10" fill="{GREEN}" stroke="#fff" stroke-width="2"/>'
                     f'<path d="M{tx - 4.5} {ty} l3 3.5 l6 -6.5" fill="none" stroke="#fff" stroke-width="2.2" '
                     f'stroke-linecap="round" stroke-linejoin="round"/>')
    parts.append("</g>")
    return "".join(parts)


def _edge_state(source: str, target: str, progress: Progress) -> str:
    """taken, active or idle."""
    status = progress.status
    before, after = status[source], status[target]
    if (source, target) == ("route", "plan"):
        if status["search"] != "skipped":
            return "idle"
    if (source, target) in (("review", "revise"), ("revise", "review")) and not progress.revisions:
        if (source, target) == ("revise", "review") or after != "running":
            return "idle"
    if (source, target) == ("review", "finish") and after == "waiting":
        return "idle"
    if before == "done" and after == "running":
        return "active"
    if before in ("done", "running") and after == "done":
        return "taken"
    if (source, target) == ("review", "revise") and after == "done":
        return "taken"
    return "idle"


def _arrow(x: float, y: float, angle: float) -> str:
    """A solid arrow head with its tip at (x, y)."""
    wing = 11
    left, right = math.radians(angle + 155), math.radians(angle - 155)
    return (f"M{x + wing * math.cos(left):.1f} {y + wing * math.sin(left):.1f} L{x} {y} "
            f"L{x + wing * math.cos(right):.1f} {y + wing * math.sin(right):.1f} Z")


def _edge(source: str, target: str, progress: Progress) -> str:
    path, x, y, angle, label, lx, ly = EDGES[(source, target)]
    state = _edge_state(source, target, progress)
    colour = ORANGE if state == "active" else GREEN if target == "store" else INK if state == "taken" else "#b8afa4"
    conditional = source in ("route", "plan", "review")
    dash = ' stroke-dasharray="7 6"' if state == "active" or conditional or target == "store" else ""
    parts = [f'<g class="edge {state}">',
             f'<path class="line" d="{path}" fill="none" stroke="{colour}" stroke-width="2"{dash}/>',
             f'<path d="{_arrow(x, y, angle)}" fill="{colour}"/>']
    if label:
        parts.append(_text(lx, ly, label, 14, colour if state != "idle" else MUTED, 500, 'class="tag"'))
    parts.append("</g>")
    return "".join(parts)


def _store(progress: Progress) -> str:
    """Where each run is saved."""
    status = progress.status["store"]
    x, y, w, h = 180, 450, 160, 80
    return (f'<g class="node {status}">{_rect(x, y, w, h)}{_accent(x, y, h, SHIP)}'
            f'{_text(263, 485, "Saved run", 23, INK, 600)}{_text(263, 510, "outputs/", 15.5, MUTED)}</g>')


def _note(message: str) -> str:
    """The status box, with the message wrapped onto at most two lines."""
    words, lines = message.split(), [""]
    for word in words:
        if len(lines[-1]) + len(word) > 50 and lines[-1]:
            lines.append("")
        lines[-1] = f"{lines[-1]} {word}".strip()
    top = 495 - (len(lines) - 1) * 12 + 6
    text = "".join(_text(930, top + i * 24, line, 18, INK, 500) for i, line in enumerate(lines))
    return (f'{_rect(660, 450, 516, 80, "#f7f4ef")}'
            f'<circle cx="682" cy="490" r="6" fill="{ORANGE}"/>{text}')


def render(progress: Progress) -> str:
    edges = "".join(_edge(source, target, progress) for source, target in EDGES)
    nodes = "".join(_node(key, progress) for key in NODES)
    return ('<div class="graph-card"><svg class="pipeline" viewBox="0 0 1200 550" role="img" '
            f'aria-label="Pipeline graph. {html.escape(progress.note)}">'
            f"{edges}{nodes}{_store(progress)}{_note(progress.note)}</svg></div>")
