"""Offline tests: the model and the web are replaced with fakes."""
import pytest

from sourcewright import citations, graph, images, nodes, storage, web
from sourcewright.models import (ImagePlan, ImageSpec, Plan, Review, Route, Section, Selection, Source)

GOOD = "https://example.com/a"


@pytest.fixture
def fake(monkeypatch, tmp_path):
    monkeypatch.setenv("OUTPUT_DIR", str(tmp_path))
    scores = iter([5, 9])
    calls = {"mode": "hybrid"}

    def structured(schema, system, user):
        if schema is Route:
            return Route(mode=calls["mode"], reason="test", queries=["q1", "q2"])
        if schema is Selection:
            return Selection(urls=[GOOD, "https://not-in-results.test"])
        if schema is Plan:
            sections = [Section(id=9, title=t, goal="g", bullets=["b"], target_words=100) for t in ("One", "Two")]
            return Plan(title="Title", audience="a", tone="t", sections=sections)
        if schema is Review:
            return Review(score=next(scores), strengths=["s"], improvements=["i"], verdict="v")
        return ImagePlan(images=[])

    def text(system, user):
        if "Feedback:" in user:
            return f"# Title\n\n## One\n\nRevised [A]({GOOD}) and [bad](https://made-up.test)."
        title = user.split("Section title: ")[1].split("\n")[0]
        return f"## {title}\n\nText [A]({GOOD})."

    monkeypatch.setattr(nodes, "ask_structured", structured)
    monkeypatch.setattr(nodes, "ask", text)
    monkeypatch.setattr(web, "search", lambda q, news=False: [Source(title="A", url=GOOD)])
    monkeypatch.setattr(web, "read_page", lambda url: "page text")
    return calls


def test_revises_until_target_and_drops_invented_links(fake):
    updates = list(graph.stream(graph.request("topic", images_enabled=False)))
    stages = [stage for stage, _ in updates]
    assert stages.count("write") == 2 and stages.count("revise") == 1 and stages.count("review") == 2

    result = storage.load(storage.list_runs()[0])
    assert result["scores"] == [5, 9]
    assert "Revised" in result["final"] and "made-up.test" not in result["final"]
    assert result["final"].count("## Sources") == 1 and result["cited"] == 1


def test_closed_book_skips_research(fake):
    fake["mode"] = "closed_book"
    stages = [s for s, _ in graph.stream(graph.request("topic", images_enabled=False, max_revisions=0, always_research=False))]
    assert "search" not in stages and "read" not in stages and "revise" not in stages


def test_research_runs_by_default(fake):
    fake["mode"] = "closed_book"
    stages = [s for s, _ in graph.stream(graph.request("topic", images_enabled=False))]
    assert "search" in stages and "read" in stages


def test_report_always_researches(fake):
    fake["mode"] = "closed_book"
    assert nodes.route(graph.request("topic", format="report", always_research=False))["mode"] == "hybrid"


def test_news_without_sources_stops():
    with pytest.raises(RuntimeError):
        nodes.plan({"mode": "open_book", "sources": []})


def test_image_links_are_not_treated_as_citations():
    text = "![d](https://img.test/x.png) [w](https://en.wikipedia.org/wiki/A_(b))"
    source = Source(title="W", url="https://en.wikipedia.org/wiki/A_(b)")
    assert citations.strip_unknown(text, [source]) == text


def test_diagram_placement_and_safe_filename(monkeypatch, tmp_path):
    monkeypatch.setattr(images, "generate", lambda prompt: b"png")
    spec = ImageSpec(after_heading="One", filename="../../evil.png", alt="a", caption="c", prompt="p")
    out = images.insert("## One\n\nbody\n", [spec], tmp_path)
    assert "![a](images/1_evil.png)" in out and (tmp_path / "images" / "1_evil.png").exists()


def test_private_addresses_are_not_fetched():
    assert web.read_page("http://127.0.0.1/") == "" and web.read_page("file:///etc/passwd") == ""


def test_recency_window_and_rss_dates():
    assert web._iso_date("Mon, 21 Dec 2026 10:00:00 GMT") == "2026-12-21"
    dated = [Source(title="n", url="u", published_at=d) for d in ("2026-12-21", "2026-11-01", None)]
    assert len(web.within(dated, "2026-12-24", 7)) == 1


def test_news_search_widens_when_nothing_is_recent(monkeypatch):
    monkeypatch.setattr(web, "search", lambda q, news=False: [] if news else [Source(title="A", url=GOOD)])
    update = nodes.search({"mode": "open_book", "queries": ["q"], "as_of": "2026-12-25"})
    assert update["mode"] == "hybrid" and len(update["sources"]) == 1


def test_search_errors_are_reported(monkeypatch):
    def broken(query, news=False):
        raise ValueError("invalid API key")

    monkeypatch.setattr(web, "search", broken)
    with pytest.raises(RuntimeError, match="invalid API key"):
        nodes.search({"mode": "hybrid", "queries": ["q"]})


def test_failed_diagram_says_why(monkeypatch, tmp_path):
    def broken(prompt):
        raise RuntimeError("GOOGLE_API_KEY is not set.")

    monkeypatch.setattr(images, "generate", broken)
    spec = ImageSpec(after_heading="One", filename="d.png", alt="a", caption="c", prompt="p")
    assert "Reason: GOOGLE_API_KEY is not set." in images.insert("## One\n", [spec], tmp_path)
