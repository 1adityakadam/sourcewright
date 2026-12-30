"""The pipeline graph and the dashboard, checked without a browser."""
import time
import xml.etree.ElementTree as ET

import pytest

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


def test_live_draft_reads_in_order_and_hides_unknown_links():
    draft = live_draft.Draft()
    assert draft.readable() == "" and draft.reveal() is None
    draft.finished("read", {"sources": [Source(title="A", url="https://a.test/x")]})
    draft.finished("plan", _plan(2))
    draft.token(1, "## S1\n\nsecond section ")
    assert draft.readable() == ""  # the second section waits for the first
    draft.token(0, "## S0\n\n[real](https://a.test/x) [made up](https://b.test/y) and more")
    assert draft.readable().endswith("made up and")  # the last word may still be arriving
    draft.finished("write", {"sections": [(0, "## S0\n\n[real](https://a.test/x) [made up](https://b.test/y) done")]})
    text = draft.readable()
    assert text.index("## S0") < text.index("## S1") and text.endswith("second section")
    assert "https://a.test/x" in text and "b.test" not in text


def test_live_draft_adds_one_word_at_a_time_and_keeps_links_whole():
    draft = live_draft.Draft()
    draft.finished("read", {"sources": [Source(title="A", url="https://a.test/x")]})
    draft.finished("plan", _plan(1))
    draft.token(0, "One ([two words](https://a.test/x)). Three [half a li")
    shown = []
    while (text := draft.reveal()) is not None:
        shown.append(text)
    assert shown == ["One", "One ([two words](https://a.test/x)).", "One ([two words](https://a.test/x)). Three"]


def test_live_draft_never_goes_back_to_the_top_for_a_rewrite():
    draft = live_draft.Draft()
    draft.finished("plan", _plan(1))
    draft.finished("write", {"sections": [(0, "the first draft")]})
    assert draft.reveal() == "the"
    draft.token("revision", "a rewrite ")
    draft.finished("revise", {"draft": "a rewrite, complete"})
    assert draft.reveal() == "the first" and draft.readable() == "the first draft"


def test_the_page_keeps_one_pace_however_much_is_waiting():
    draft = live_draft.Draft()
    draft.finished("plan", _plan(1))
    draft.finished("write", {"sections": [(0, "word " * 1000)]})
    assert [len(draft.reveal().split()) for _ in range(3)] == [1, 2, 3]


def test_beats_keep_coming_while_the_pipeline_is_busy_and_errors_come_through():
    def events():
        yield "first"
        time.sleep(0.1)
        raise RuntimeError("model unavailable")

    seen = []
    with pytest.raises(RuntimeError, match="model unavailable"):
        for event in live_draft.paced(events(), frame=0.01):
            seen.append(event)
    assert seen[0] == "first" and seen.count(None) >= 3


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
