"""The pipeline drawn as a hand-sketched graph that fills in while a run is going."""
from __future__ import annotations

import html
import math
import random

from sourcewright import timing

INK = "#1e1e1e"
RED, GREEN, ORANGE = "#e03131", "#2f9e44", "#f76707"

# key: (centre x, centre y, width, height, fill, title, short description)
NODES = {
    "start": (70, 130, 100, 58, "#e9ecef", "START", ""),
    "route": (250, 130, 160, 86, "#d0bfff", "Router", "picks research depth"),
    "search": (470, 130, 160, 86, "#a5d8ff", "Searcher", "searches the web"),
    "read": (690, 130, 160, 86, "#a5d8ff", "Reader", "reads the best pages"),
    "plan": (960, 130, 190, 86, "#d0bfff", "Planner", "outlines the sections"),
    "write": (960, 320, 190, 86, "#ffd8a8", "Writers x N", "one per section"),
    "assemble": (720, 320, 170, 86, "#ffd8a8", "Assembler", "merges, checks links"),
    "review": (480, 320, 170, 86, "#d0bfff", "Critic", "scores the draft"),
    "finish": (260, 320, 160, 86, "#b2f2bb", "Publisher", "adds sources, saves"),
    "end": (70, 320, 100, 58, "#e9ecef", "END", ""),
    "revise": (480, 490, 170, 82, "#ffc9c9", "Reviser", "rewrites the draft"),
}

# (from, to): (path, arrow tip x, tip y, arrow direction in degrees, label, label x, label y)
EDGES = {
    ("start", "route"): ("M122 130 L166 130", 168, 130, 0, "", 0, 0),
    ("route", "search"): ("M332 130 L386 130", 388, 130, 0, "", 0, 0),
    ("search", "read"): ("M552 130 L606 130", 608, 130, 0, "", 0, 0),
    ("read", "plan"): ("M772 130 L861 130", 863, 130, 0, "", 0, 0),
    ("route", "plan"): ("M262 85 C 330 14, 860 14, 940 82", 942, 84, 45, "skip research", 600, 30),
    ("plan", "write"): ("M960 175 L960 266", 960, 268, 90, "fan_out: one per section", 1074, 228),
    ("write", "assemble"): ("M863 320 L809 320", 807, 320, 180, "", 0, 0),
    ("assemble", "review"): ("M633 320 L569 320", 567, 320, 180, "", 0, 0),
    ("review", "finish"): ("M393 320 L344 320", 342, 320, 180, "passes", 368, 304),
    ("review", "revise"): ("M440 365 C 412 388, 412 420, 440 444", 443, 446, 40, "below target", 372, 410),
    ("revise", "review"): ("M520 447 C 548 420, 548 390, 521 368", 518, 366, 220, "score again", 586, 410),
    ("finish", "end"): ("M178 320 L124 320", 122, 320, 180, "", 0, 0),
    ("finish", "store"): ("M260 365 L260 429", 260, 431, 90, "save", 292, 402),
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


def _jitter(rng: random.Random, amount: float = 1.8) -> float:
    return rng.uniform(-amount, amount)


def _box(x: float, y: float, w: float, h: float, seed: str, r: float = 14) -> str:
    """A rounded rectangle with slightly uneven sides. The seed keeps it from wobbling on redraw."""
    rng = random.Random(seed)

    def p(px: float, py: float) -> str:
        return f"{px + _jitter(rng):.1f} {py + _jitter(rng):.1f}"

    return (f"M{p(x + r, y)} Q{p(x + w / 2, y)} {p(x + w - r, y)} Q{p(x + w, y)} {p(x + w, y + r)} "
            f"Q{p(x + w, y + h / 2)} {p(x + w, y + h - r)} Q{p(x + w, y + h)} {p(x + w - r, y + h)} "
            f"Q{p(x + w / 2, y + h)} {p(x + r, y + h)} Q{p(x, y + h)} {p(x, y + h - r)} "
            f"Q{p(x, y + h / 2)} {p(x, y + r)} Q{p(x, y)} {p(x + r, y)} Z")


def _text(x: float, y: float, value: str, size: int = 17, fill: str = INK, extra: str = "") -> str:
    return (f'<text x="{x}" y="{y}" font-size="{size}" fill="{fill}" text-anchor="middle" {extra}>'
            f"{html.escape(value)}</text>")


def _sketch(d: str, fill: str, stroke: str, seed: str, box: tuple, dashed: bool = False) -> str:
    """Fill once, then draw the outline twice for a pen-drawn look."""
    dash = ' stroke-dasharray="7 6"' if dashed else ""
    return (f'<path d="{d}" fill="{fill}" stroke="{stroke}" stroke-width="2.4"{dash}/>'
            f'<path d="{_box(*box, seed + "b")}" fill="none" stroke="{stroke}" stroke-width="1.1" '
            f'opacity=".7"{dash}/>')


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
    cx, cy, w, h, fill, title, _ = NODES[key]
    status = progress.status[key]
    x, y = cx - w / 2, cy - h / 2
    stroke = RED if status == "failed" else INK
    parts = [f'<g class="node {status}">']
    if key == "write":  # a stack of cards: several writers at once
        for offset in (14, 7):
            parts.append(f'<path d="{_box(x + offset, y + offset, w, h, f"w{offset}")}" fill="{fill}" '
                         f'stroke="{stroke}" stroke-width="1.6"/>')
    if status == "running":
        parts.append(f'<path class="halo" d="{_box(x - 8, y - 8, w + 16, h + 16, key + "h", 20)}" '
                     f'fill="none" stroke="{ORANGE}" stroke-width="3.5"/>')
    parts.append(_sketch(_box(x, y, w, h, key), fill, stroke, key, (x, y, w, h), status == "skipped"))
    caption = _caption(key, progress)
    if caption:
        parts.append(_text(cx, cy - 4, title, 25))
        parts.append(_text(cx, cy + 22, caption, 16, "#555"))
    else:
        parts.append(_text(cx, cy + 8, title, 25))
    if status == "done" and key not in ("start", "end"):
        tx, ty = x + w - 3, y + 3
        parts.append(f'<circle cx="{tx}" cy="{ty}" r="11" fill="{GREEN}"/>'
                     f'<path d="M{tx - 5} {ty} l3.5 4 l6.5 -7.5" fill="none" stroke="#fff" stroke-width="2.4"/>')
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
    wing = 12
    left, right = math.radians(angle + 150), math.radians(angle - 150)
    return (f"M{x + wing * math.cos(left):.1f} {y + wing * math.sin(left):.1f} L{x} {y} "
            f"L{x + wing * math.cos(right):.1f} {y + wing * math.sin(right):.1f}")


def _edge(source: str, target: str, progress: Progress) -> str:
    path, x, y, angle, label, lx, ly = EDGES[(source, target)]
    state = _edge_state(source, target, progress)
    colour = GREEN if target == "store" else ORANGE if state == "active" else INK
    conditional = source in ("route", "plan", "review")
    dashed = state == "active" or conditional or target == "store"
    dash = ' stroke-dasharray="8 7"' if dashed else ""
    parts = [f'<g class="edge {state}">',
             f'<path class="line" d="{path}" fill="none" stroke="{colour}" stroke-width="2.4"{dash}/>',
             f'<path d="{_arrow(x, y, angle)}" fill="none" stroke="{colour}" stroke-width="2.4"/>']
    if label:
        parts.append(_text(lx, ly, label, 16, colour, 'class="tag"'))
    parts.append("</g>")
    return "".join(parts)


def _store(progress: Progress) -> str:
    """The cylinder: each run's folder on disk."""
    status = progress.status["store"]
    top, bottom, left, right = 446, 524, 210, 310
    body = (f"M{left} {top} C{left} {top - 17}, {right} {top - 17}, {right} {top} L{right} {bottom} "
            f"C{right} {bottom + 17}, {left} {bottom + 17}, {left} {bottom} Z")
    lid = f"M{left} {top} C{left + 2} {top + 17}, {right - 2} {top + 16}, {right} {top}"
    return (f'<g class="node {status}"><path d="{body}" fill="#b2f2bb" stroke="{INK}" stroke-width="2.4"/>'
            f'<path d="{lid}" fill="none" stroke="{INK}" stroke-width="2"/>'
            f'{_text(260, 500, "outputs/", 20)}{_text(260, 560, "Saved run", 22)}</g>')


def _note(message: str) -> str:
    """The yellow box, with the message wrapped onto at most two lines."""
    words, lines = message.split(), [""]
    for word in words:
        if len(lines[-1]) + len(word) > 50 and lines[-1]:
            lines.append("")
        lines[-1] = f"{lines[-1]} {word}".strip()
    box = (660, 446, 516, 92)
    top = 492 - (len(lines) - 1) * 13 + 7
    text = "".join(_text(918, top + i * 27, line, 21) for i, line in enumerate(lines))
    return f"{_sketch(_box(*box, 'note'), '#ffec99', INK, 'note', box)}{text}"


def render(progress: Progress) -> str:
    edges = "".join(_edge(source, target, progress) for source, target in EDGES)
    nodes = "".join(_node(key, progress) for key in NODES)
    remark = (_text(128, 218, "A conditional edge: reads", 17, RED)
              + _text(128, 240, "the state, picks the next node", 17, RED)
              + f'<path d="M196 204 Q 228 200, 238 180" fill="none" stroke="{RED}" stroke-width="2.4"/>'
              + f'<path d="{_arrow(238, 180, 298)}" fill="none" stroke="{RED}" stroke-width="2.4"/>')
    return ('<div class="graph-card"><svg class="pipeline" viewBox="0 0 1200 580" role="img" '
            f'aria-label="Pipeline graph. {html.escape(progress.note)}">'
            f"{edges}{nodes}{_store(progress)}{remark}{_note(progress.note)}</svg></div>")
