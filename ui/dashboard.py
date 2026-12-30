"""The result dashboard: a score dial, four chart cards and the score history."""
from __future__ import annotations

import math
import re
from collections import Counter
from types import SimpleNamespace
from urllib.parse import urlparse

from sourcewright import citations
from ui.theme import esc

MODES = {"closed_book": "No web search", "hybrid": "Web research", "open_book": "Latest news"}
DARK, ORANGE, FAINT = "#1a1613", "#ff6b35", "#d8d0c6"


def section_words(markdown: str) -> list:
    """(heading, word count) for every section except the source list."""
    text = re.sub(r"(?ms)^(```|~~~).*?^\1", "", markdown)  # a # inside code is not a heading
    parts = re.split(r"(?m)^##[ \t]+(.+)$", text)[1:]
    return [(title.strip(), len(body.split()))
            for title, body in zip(parts[::2], parts[1::2]) if title.strip() != "Sources"]


def _cited_urls(result: dict) -> set:
    sources = [SimpleNamespace(url=s["url"]) for s in result.get("sources", [])]
    return {s.url for s in citations.cited(result["final"], sources)}


def _site(url: str) -> str:
    return urlparse(url).netloc.removeprefix("www.") or url


def _card(title: str, value: str, unit: str, chart: str, left: str, right: str,
          chip: str = "", style: str = "") -> str:
    chip_html = f'<span class="chip">{esc(chip)}</span>' if chip else ""
    return (f'<div class="tile {style}"><div class="tile-title">{esc(title)}</div>'
            f'<div class="tile-value">{esc(value)}<small>{esc(unit)}</small>{chip_html}</div>'
            f'<div class="tile-chart">{chart}</div>'
            f'<div class="tile-foot"><span>{esc(left)}</span><span>{esc(right)}</span></div></div>')


def _bars(values: list) -> str:
    """One bar per section."""
    if not values:
        return ""
    peak, step = max(values) or 1, 260 / len(values)
    width = min(step * .6, 18)
    bars = "".join(
        f'<rect x="{i * step:.1f}" y="{62 - max(v / peak * 58, 3):.1f}" width="{width:.1f}" '
        f'height="{max(v / peak * 58, 3):.1f}" rx="3" fill="#fff" opacity=".85"><title>{v} words</title></rect>'
        for i, v in enumerate(values))
    return f'<svg viewBox="0 0 260 64">{bars}</svg>'


def _dot_matrix(flags: list) -> str:
    """One dot per source found; the cited ones are orange."""
    dots = "".join(
        f'<circle cx="{7 + (i % 15) * 17.5}" cy="{8 + (i // 15) * 15}" r="{5 if used else 3.5}" '
        f'fill="{ORANGE if used else FAINT}"/>'
        for i, used in enumerate(flags[:60]))
    return f'<svg viewBox="0 0 260 64">{dots}</svg>'


def _score_columns(scores: list) -> str:
    """A column of ten dots for each draft, filled up to its score."""
    if not scores:
        return ""
    best = max(scores)
    step = min(260 / len(scores), 70)
    out = []
    for i, score in enumerate(scores):
        x = 20 + i * step
        for level in range(10):
            lit = level < score
            colour = (ORANGE if score == best else DARK) if lit else FAINT
            out.append(f'<circle cx="{x}" cy="{68 - level * 7}" r="2.8" fill="{colour}"/>')
        out.append(f'<text x="{x + 10}" y="70" font-size="11" fill="#8b8177">{score}</text>')
    return f'<svg viewBox="0 0 260 76">{"".join(out)}</svg>'


def _site_rows(sources: list, used: set) -> str:
    """The sites that supplied the most pages: one dot per page, filled when cited."""
    totals = Counter(_site(s["url"]) for s in sources)
    cited = Counter(_site(s["url"]) for s in sources if s["url"] in used)
    ranked = sorted(totals, key=lambda site: (-cited[site], -totals[site], site))[:3]
    rows = []
    for site in ranked:
        dots = "".join(f'<i class="{"on" if i < cited[site] else ""}"></i>' for i in range(min(totals[site], 8)))
        rows.append(f'<div class="site"><span title="{esc(site)}">{esc(site)}</span>'
                    f'<b>{dots}</b><em>{totals[site]}</em></div>')
    return "".join(rows)


def _point(angle: float, radius: float) -> tuple:
    return 200 + radius * math.cos(math.radians(angle)), 180 - radius * math.sin(math.radians(angle))


def _dial(score: int, target) -> str:
    """Tick marks from 0 to 10: dark up to the score, orange for the gap to the target."""
    out = []
    for i in range(61):
        value, angle = i / 6, 215 - i * 250 / 60
        (x1, y1), (x2, y2) = _point(angle, 140), _point(angle, 168)
        gap = target is not None and score < value <= target
        colour = DARK if value <= score else ORANGE if gap else "#b9aea2"
        out.append(f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" stroke="{colour}" '
                   f'stroke-width="{3 if value <= score or gap else 1.6}" stroke-linecap="round"/>')
    for value in range(0, 11, 2):
        x, y = _point(215 - value * 25, 121)
        out.append(f'<text x="{x:.1f}" y="{y + 4:.1f}" class="dial-mark">{value}</text>')
    angle = 215 - score * 25
    (x1, y1), (x2, y2) = _point(angle, 134), _point(angle, 180)
    out.append(f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" stroke="{DARK}" stroke-width="3"/>'
               f'<circle cx="{x2:.1f}" cy="{y2:.1f}" r="6" fill="{DARK}"/>')

    if target is None:
        label = "Strong" if score >= 8 else "Fair" if score >= 6 else "Weak"
    else:
        label = "On target" if score >= target else "Below target"
    gain = f"{10 - score} pt{'' if score == 9 else 's'} to gain" if score < 10 else "Full marks"
    out.append(f'<text x="200" y="134" class="dial-label">{label}</text>'
               f'<text x="200" y="212" class="dial-score">{score}</text>'
               f'<text x="200" y="244" class="dial-gain">{gain}</text>')
    return f'<svg viewBox="0 0 400 290" role="img" aria-label="Critic score {score} out of 10">{"".join(out)}</svg>'


def overview(result: dict) -> str:
    review = result.get("review") or {}
    score = max(0, min(10, int(review.get("score", 0))))
    scores = result.get("scores") or []
    sources = result.get("sources") or []
    used = _cited_urls(result)
    sections = section_words(result["final"])
    counts = [words for _, words in sections]
    total = sum(counts) or len(result["final"].split())
    longest = max(sections, key=lambda item: item[1])[0] if sections else ""
    mode = MODES.get(result.get("mode"), "Unknown")
    revisions = max(len(scores) - 1, 0)

    failed = citations.research_failed(result.get("mode"), sources)
    no_sites = "Research found no sources" if failed else "Written without web research"
    words = _card("Words", f"{total:,}", "", _bars(counts), f"{len(sections)} sections",
                  f"Longest: {longest}" if longest else "", style="warm")
    cited = _card("Sources cited", str(result.get("cited", 0)), f"/{len(sources)}",
                  _dot_matrix([s["url"] in used for s in sources]) if sources else "",
                  "Orange dots are cited", mode)
    drafts = _card("Drafts", str(len(scores) or 1), "", _score_columns(scores),
                   "Score of each draft", f"{revisions} revision{'' if revisions == 1 else 's'}",
                   chip=f"+{max(scores) - scores[0]} pts" if scores and max(scores) > scores[0] else "")
    sites = _card("Sites", str(len({_site(s["url"]) for s in sources})), "",
                  _site_rows(sources, used) if sources else f'<p class="none">{no_sites}</p>',
                  "Filled dots are cited", f"{len(sources)} pages")

    target = result.get("target_score")
    facts = [("Format", str(result.get("format", "article")).title()), ("Research", mode),
             ("Target score", f"{target}/10" if target is not None else "Not saved")]
    facts_html = "".join(f"<div><span>{esc(k)}</span><b>{esc(v)}</b></div>" for k, v in facts)
    title = result.get("title") or "Untitled document"
    return (f'<div class="overview"><div class="side">{words}{cited}</div>'
            f'<div class="centre"><h2>Critic Score</h2><p>{esc(title)}</p>{_dial(score, target)}'
            f'<div class="facts">{facts_html}</div></div>'
            f'<div class="side">{drafts}{sites}</div></div>')


def history(runs: list) -> str:
    """Scores of saved runs, oldest first. Each run is (date, score, title, is_current)."""
    width, left = 1160, 24
    step = (width - 2 * left) / max(len(runs) - 1, 1)
    every = max(math.ceil(len(runs) / 10), 1)
    out = [f'<line x1="{x}" y1="14" x2="{x}" y2="150" stroke="#fff" opacity=".07"/>'
           for x in range(left, width - left + 1, 14)]
    points = []
    for i, (day, score, title, current) in enumerate(runs):
        x, y = left + i * step, 140 - score * 10
        points.append(f"{x:.1f},{y}")
        colour = "#ffb347" if current else "#fff"
        out.append(f'<line x1="{x:.1f}" y1="{y}" x2="{x:.1f}" y2="150" stroke="{colour}" opacity=".35"/>'
                   f'<circle cx="{x:.1f}" cy="{y}" r="{7 if current else 4.5}" fill="{colour}">'
                   f"<title>{esc(title)}: {score}/10</title></circle>")
        if current:
            tag = min(max(x, 62), width - 62)
            out.append(f'<rect x="{tag - 58:.1f}" y="{y - 36}" width="116" height="23" rx="11.5" fill="#ffb347"/>'
                       f'<text x="{tag:.1f}" y="{y - 20}" class="tag-text">{score}/10 this run</text>')
        if i % every == 0:
            out.append(f'<text x="{x:.1f}" y="170" class="axis">{esc(day)}</text>')
    line = f'<polyline points="{" ".join(points)}" fill="none" stroke="#fff" opacity=".25"/>'
    return (f'<div class="history"><div class="history-head"><h3>Score History</h3>'
            f'<span>Last {len(runs)} saved runs</span></div>'
            f'<svg viewBox="0 -12 {width} 190">{line}{"".join(out)}</svg></div>')
