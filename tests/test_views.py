"""The pipeline graph and the dashboard, checked without a browser."""
import xml.etree.ElementTree as ET

from ui import dashboard, graph_view, live_draft
from sourcewright.models import Plan, Section, Source


def _plan(count):
    sections = [Section(id=i, title=f"S{i}", goal="g", bullets=["b"], target_words=1) for i in range(count)]
    return {"plan": Plan(title="t", audience="a", tone="t", sections=sections)}


def _svg(progress):
    html = graph_view.render(progress)
    assert "\n\n" not in html  # a blank line would break it inside Markdown
    return ET.fromstring(html)


def test_graph_follows_a_run_with_one_revision():
    progress = graph_view.Progress()
    progress.start()
    progress.advance("route", {"mode": "hybrid"}, 8, 1)
    progress.advance("search", {}, 8, 1)
    progress.advance("read", {}, 8, 1)
    progress.advance("plan", _plan(2), 8, 1)
    progress.advance("write", {}, 8, 1)
    assert progress.status["write"] == "running" and progress.written == 1
    progress.advance("write", {}, 8, 1)
    assert progress.status["assemble"] == "running"
    progress.advance("assemble", {}, 8, 1)
    progress.advance("review", {"scores": [5]}, 8, 1)
    assert progress.status["revise"] == "running"
    progress.advance("revise", {"revisions": 1}, 8, 1)
    progress.advance("review", {"scores": [6]}, 8, 1)  # still low, but no revisions left
    assert progress.status["finish"] == "running" and progress.status["revise"] == "done"
    progress.advance("finish", {}, 8, 1)
    assert set(progress.status.values()) == {"done"}
    _svg(progress)


def test_graph_shows_skipped_and_failed_steps():
    progress = graph_view.Progress()
    progress.start()
    progress.advance("route", {"mode": "closed_book"}, 8, 1)
    assert progress.status["search"] == progress.status["read"] == "skipped"
    progress.fail()
    assert progress.status["plan"] == "failed"
    _svg(progress)


def test_saved_run_is_drawn_without_the_reviser_when_it_passed_first_time():
    progress = graph_view.Progress.from_result({"mode": "hybrid", "scores": [9]})
    assert progress.status["revise"] == "skipped" and progress.status["search"] == "done"
    _svg(progress)


def test_live_draft_keeps_parallel_writers_apart_and_hides_unknown_links():
    draft = live_draft.Draft()
    assert draft.markdown() == ""
    draft.finished("read", {"sources": [Source(title="A", url="https://a.test/x")]})
    draft.finished("plan", _plan(2))
    draft.token(1, "## S1\n\nsecond ")
    draft.token(0, "## S0\n\n[real](https://a.test/x) [made up](https://b.test/y)")
    draft.token(1, "section")
    text = draft.markdown()
    assert text.index("## S0") < text.index("## S1") and "second section" in text
    assert "https://a.test/x" in text and "b.test" not in text
    draft.token("revision", "first rewrite")
    draft.finished("revise", {"draft": "first rewrite, complete"})
    draft.token("revision", "second rewrite")
    assert draft.markdown() == "second rewrite"


def test_dashboard_counts_sections_and_escapes_text():
    final = "# T\n\n## One\n\nalpha beta\n\n```\n## not a heading\n```\n\n## Sources\n\n1. [A](https://a.test/x)\n"
    assert dashboard.section_words(final) == [("One", 2)]
    result = {"final": final, "title": "<script>\n\nbad", "review": {"score": 7}, "scores": [7],
              "sources": [{"title": "A", "url": "https://a.test/x"}], "cited": 1}
    page = dashboard.overview(result)
    assert "<script>" not in page and "\n\n" not in page and "a.test" in page


def test_dashboard_handles_a_run_with_no_saved_details():
    page = dashboard.overview({"final": "# T\n"})
    assert "Critic score 0 out of 10" in page and "Not saved" in page
