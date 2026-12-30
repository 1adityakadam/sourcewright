"""The pipeline drawn as a flow diagram that fills in while a run is going."""
from __future__ import annotations

from sourcewright import timing
from ui.theme import esc

INK, MUTED, BLUE, RED = "#17191e", "#667085", "#2563eb", "#c93a3a"
BORDER, LINE, TAKEN = "#d9dde5", "#c3c9d4", "#667085"
WIDTH, HEIGHT = 190, 104  # every card is the same size

# key: (centre x, centre y, title, short description)
# Every box in a row has the same centre y. The Reviser sits straight under the Critic, which it loops with.
TOP, MIDDLE, BOTTOM = 100, 300, 460
NODES = {
    "route": (105, TOP, "Router", "picks research depth"),
    "search": (352, TOP, "Searcher", "searches the web"),
    "read": (600, TOP, "Reader", "reads the best pages"),
    "plan": (847, TOP, "Planner", "outlines the sections"),
    "write": (1095, TOP, "Writers", "one per section"),
    "assemble": (1095, MIDDLE, "Assembler", "merges, checks links"),
    "review": (847, MIDDLE, "Critic", "scores the draft"),
    "revise": (847, BOTTOM, "Reviser", "rewrites below target"),
    "finish": (352, MIDDLE, "Publisher", "adds sources, saves"),
    "store": (105, MIDDLE, "Saved run", "outputs/"),
}

# (from, to): the line between the two boxes
EDGES = {
    ("route", "search"): "M200 100 L257 100",
    ("search", "read"): "M447 100 L505 100",
    ("read", "plan"): "M695 100 L752 100",
    ("route", "plan"): "M105 152 C105 180 120 194 150 194 L802 194 C832 194 847 180 847 152",  # skips research
    ("plan", "write"): "M942 100 L1000 100",
    ("write", "assemble"): "M1095 152 L1095 248",
    ("assemble", "review"): "M1000 300 L942 300",
    ("review", "finish"): "M752 300 L447 300",
    ("review", "revise"): "M820 352 L820 408",
    ("revise", "review"): "M874 408 L874 352",
    ("finish", "store"): "M257 300 L200 300",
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

    def __init__(self, title: str = "", kind: str = "") -> None:
        self.title = title  # the topic while running, the document title afterwards
        self.kind = kind    # article or report
        self.status = {key: "waiting" for key in NODES}
        self.sections = 0
        self.written = 0
        self.scores: list = []
        self.revisions = 0
        self.records: list = []  # (stage, start, end) as they arrive
        self.seconds: dict = {}  # stage -> time spent in it
        self.note = IDLE_NOTE

    def start(self) -> None:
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
            needs_work = update.get("needs_work", bool(self.scores) and max(self.scores) < target)
            if needs_work and self.revisions < max_revisions:
                self._run("revise")
            else:
                if not self.revisions:
                    self.status["revise"] = "skipped"
                self._run("finish")
        elif key == "revise":
            self.revisions = update.get("revisions", self.revisions + 1)
            self._run("review")
        elif key == "finish":
            self.status["store"] = "done"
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
        progress = cls(result.get("title") or "Saved run", result.get("format") or "")
        progress.status = {key: "done" for key in progress.status}
        if result.get("mode") == "closed_book":
            progress.status["search"] = progress.status["read"] = "skipped"
        progress.scores = result.get("scores") or []
        progress.revisions = max(len(progress.scores) - 1, 0)
        if not progress.revisions:
            progress.status["revise"] = "skipped"
        progress.sections = progress.written = len((result.get("plan") or {}).get("sections", []))
        progress.seconds = result.get("timings") or {}
        progress.note = "State in, state out. The darker lines show the path this run took."
        if progress.seconds:
            total = timing.label(sum(progress.seconds.values()))
            progress.note = f"This run took {total}. The darker lines show the path it took."
        return progress


def _text(x: float, y: float, value: str, size: float = 15, fill: str = INK, weight: int = 400,
          extra: str = "") -> str:
    return f'<text x="{x}" y="{y}" font-size="{size}" font-weight="{weight}" fill="{fill}" {extra}>{esc(value)}</text>'


def _detail(key: str, progress: Progress) -> str:
    """The line under a card's title: live numbers where there are any."""
    if key == "write" and progress.sections:
        if progress.status[key] == "done":
            return f"{progress.sections} section" + ("s" if progress.sections > 1 else "")
        return f"{progress.written} of {progress.sections} drafted"
    if key == "review" and progress.scores:
        return ", then ".join(f"{score}/10" for score in progress.scores[-2:])
    if key == "revise" and progress.revisions:
        return f"{progress.revisions} rewrite" + ("s" if progress.revisions > 1 else "")
    return NODES[key][3]


def _state_line(key: str, x: float, y: float, progress: Progress) -> str:
    """The last line of a card. A step that has not started has none."""
    status, italic = progress.status[key], 'font-style="italic"'
    if status == "running":
        return _text(x, y, "In process", fill=BLUE, extra=italic)
    if status == "failed":
        return _text(x, y, "Stopped here", fill=RED, extra=italic)
    if status == "skipped":
        return _text(x, y, "Skipped", fill=MUTED, extra=italic)
    if status != "done":
        return ""
    seconds = progress.seconds.get(key, 0)  # a step too quick to time shows no number, which also fits the card
    spent = f" · {timing.label(seconds)}" if seconds >= 0.1 else ""
    tick = (f'<path d="M{x} {y - 5} l3.5 3.5 l7 -8" fill="none" stroke="{MUTED}" stroke-width="1.8" '
            f'stroke-linecap="round" stroke-linejoin="round"/>')
    return tick + _text(x + 17, y, f"Complete{spent}", fill=MUTED, extra=italic)


def _node(key: str, progress: Progress) -> str:
    cx, cy, title, _ = NODES[key]
    status = progress.status[key]
    x, y = cx - WIDTH / 2, cy - HEIGHT / 2
    fill, stroke, width = {"running": ("#eef5ff", BLUE, 2), "failed": ("#fff3f3", RED, 2)}.get(
        status, ("#fff", BORDER, 1.2))
    dash = ' stroke-dasharray="5 4"' if status == "skipped" else ""
    return (f'<g class="node {status}">'
            f'<rect x="{x}" y="{y}" width="{WIDTH}" height="{HEIGHT}" rx="5" fill="{fill}" stroke="{stroke}" '
            f'stroke-width="{width}"{dash}/>'
            f'{_text(x + 16, y + 31, title, 19, weight=600)}'
            f'{_text(x + 16, y + 57, _detail(key, progress), fill=MUTED)}'
            f'{_state_line(key, x + 16, y + 85, progress)}</g>')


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


def _edge(source: str, target: str, progress: Progress) -> str:
    """A thin curve. Only a handoff that is happening now is dashed."""
    state = _edge_state(source, target, progress)
    colour = {"active": BLUE, "taken": TAKEN}.get(state, LINE)
    dash = ' stroke-dasharray="6 5"' if state == "active" else ""
    return (f'<g class="edge {state}"><path class="line" d="{EDGES[(source, target)]}" fill="none" '
            f'stroke="{colour}" stroke-width="1.6"{dash}/></g>')


def _header(progress: Progress) -> str:
    """Which run this is on the left, how far it has got on the right."""
    states = progress.status
    steps = [key for key in RUNNING_NOTES if states[key] != "skipped"]
    done = sum(states[key] == "done" for key in steps)
    if states["write"] == "running" and progress.sections:
        done += progress.written / progress.sections
    if "failed" in states.values():
        chip, label = "Stopped", "Stopped"
    elif states["finish"] == "done":
        chip, label = "Complete", "Finished"
    elif "running" in states.values():
        chip, label = "Running", "Executing"
    else:
        chip, label = "Ready", "Not started"
    facts = [progress.kind.title()] if progress.kind else []
    if progress.seconds:
        facts.append(timing.label(sum(progress.seconds.values())))
    meta = f"<span>{esc(' · '.join(facts))}</span>" if facts else ""
    kind = "failed" if chip == "Stopped" else chip.lower()
    return (f'<div class="run-head"><div class="run-name"><span class="run-title">{esc(progress.title or "New run")}'
            f'</span><span class="run-meta">{meta}<span class="run-chip {kind}">{chip}</span></span></div>'
            f'<div class="run-progress"><span>{label}</span><span class="run-track">'
            f'<span style="width:{done / len(steps):.0%}"></span></span></div></div>')


def render(progress: Progress) -> str:
    edges = "".join(_edge(source, target, progress) for source, target in EDGES)
    nodes = "".join(_node(key, progress) for key in NODES)
    return (f'<div class="graph-card">{_header(progress)}<div class="graph-canvas">'
            f'<svg class="pipeline" viewBox="0 30 1200 500" role="img" '
            f'aria-label="Pipeline graph. {esc(progress.note)}">{edges}{nodes}</svg>'
            f'<div class="graph-badge">{esc(progress.note)}</div></div></div>')
