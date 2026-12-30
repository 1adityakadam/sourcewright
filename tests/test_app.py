"""The web page itself, driven without a browser. Every AppTest below is a brand new browser session."""
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from sourcewright import citations, limits, nodes, storage, visitor, web
from sourcewright.models import Plan, Review, Route, Section, Selection, Source
from ui import graph_view, live_draft

APP = str(Path(__file__).resolve().parent.parent / "app.py")
PAGE = "https://example.com/a"


@pytest.fixture
def world(monkeypatch):
    settings = {"runs": 0, "sources": [Source(title="A", url=PAGE)], "fail": False}

    def structured(schema, system, user):
        if schema is Route:
            settings["runs"] += 1
            if settings["fail"]:
                raise RuntimeError("model unavailable")
            return Route(mode="hybrid", reason="test", queries=["q"])
        if schema is Selection:
            return Selection(urls=[PAGE])
        if schema is Plan:
            return Plan(title=user.split("Topic: ")[1].split("\n")[0], audience="a", tone="t",
                        sections=[Section(id=1, title="One", goal="g", bullets=["b"], target_words=100)])
        return Review(score=9, strengths=["s"], improvements=["i"], verdict="v")

    monkeypatch.setenv("OPENAI_API_KEY", "fake")
    monkeypatch.setattr(nodes, "ask_structured", structured)
    monkeypatch.setattr(nodes, "ask", lambda system, user: f"## One\n\nText [A]({PAGE}).")
    monkeypatch.setattr(web, "search", lambda q, news=False: list(settings["sources"]))
    monkeypatch.setattr(web, "read_page", lambda url: "page text")
    return settings


def session(token="a" * 32):
    """A new browser session; the token stands in for the visitor cookie."""
    app = AppTest.from_file(APP, default_timeout=60)
    app.session_state["visitor_token"] = token
    return app.run()


def button(app, label):
    return next(b for b in app.button if b.label == label)


def generate(app, topic="How vector databases work"):
    app.text_input[0].input(topic)
    button(app, "Generate").click().run()
    assert not app.exception
    return app


def open_history(app):
    app.session_state["history"] = True
    return app.run()


def saved_titles(app):
    return [option for box in app.selectbox if box.label == "Saved runs" for option in box.options]


def test_a_new_session_from_the_same_address_is_still_blocked(world):
    for _ in range(3):
        assert not generate(session()).warning
    blocked = generate(session("b" * 32))  # cleared cache or incognito: new session, new visitor
    assert "request limit" in blocked.warning[0].value
    assert world["runs"] == 3
    assert not button(blocked, "Generate").disabled
    assert "request limit" in blocked.run().warning[0].value  # the message survives a rerun


def test_a_refused_run_keeps_the_result_already_on_screen(world, monkeypatch):
    monkeypatch.setenv("LIMIT_BURST", "1")
    app = generate(session())
    generate(app, "A second topic")
    assert world["runs"] == 1 and app.warning and app.session_state["result"]["title"].startswith("How")


def test_the_server_refuses_to_start_when_every_slot_is_busy(world, monkeypatch):
    monkeypatch.setenv("MAX_CONCURRENT_RUNS", "1")
    monkeypatch.setattr(limits, "_slots", {})
    real = limits.slot
    monkeypatch.setattr(limits, "slot", lambda name, size: real(name, size, wait=0))
    with real("run", 1):
        app = generate(session())
    assert "busy" in app.warning[0].value and world["runs"] == 0 and not limits._memory  # not counted


def test_the_generate_button_is_off_only_while_a_run_is_going(world, monkeypatch):
    seen = []
    app = session()
    monkeypatch.setattr(web, "read_page", lambda url: seen.append(app.session_state) or "page text")
    generate(app)
    assert seen and not button(app, "Generate").disabled and "pending" not in app.session_state


def test_the_run_slot_is_free_while_the_last_words_are_still_showing(world, monkeypatch):
    monkeypatch.setenv("MAX_CONCURRENT_RUNS", "1")
    monkeypatch.setattr(limits, "_slots", {})
    monkeypatch.setattr(live_draft, "FRAME", 0.001)
    words, free = live_draft.Draft.reveal, []

    def reveal(draft):
        gate = limits._slots["run"]
        free.append(gate.acquire(blocking=False))
        if free[-1]:
            gate.release()
        return words(draft)

    monkeypatch.setattr(live_draft.Draft, "reveal", reveal)
    app = generate(session())
    assert free[-1] and app.session_state["result"]["title"].startswith("How")


def test_the_graph_holds_on_drafting_until_the_words_are_up_then_replays_in_order(world, monkeypatch):
    monkeypatch.setattr(live_draft, "FRAME", 0.001)
    monkeypatch.setattr(live_draft, "STEP", 0.001)
    words, draw, log = live_draft.Draft.reveal, graph_view.render, []

    def reveal(draft):
        text = words(draft)
        if text:
            log.append("word")
        return text

    def render(progress):
        running = [key for key, status in progress.status.items() if status == "running"]
        log.append(running[0] if running else "none")
        return draw(progress)

    monkeypatch.setattr(live_draft.Draft, "reveal", reveal)
    monkeypatch.setattr(graph_view, "render", render)
    generate(session())
    first = log.index("word")
    last = len(log) - 1 - log[::-1].index("word")
    assert set(log[first:last + 1]) <= {"word", "write"}  # only Writers is shown while words appear
    after = [entry for entry in log[last + 1:] if entry != "write"]  # the Writers card may count its last section
    assert after[:4] == ["assemble", "review", "finish", "none"]


def test_a_failed_run_reports_it_and_switches_the_button_back_on(world):
    world["fail"] = True
    app = generate(session())
    assert "model unavailable" in app.error[0].value and not button(app, "Generate").disabled


def test_long_and_empty_topics_start_nothing(world):
    for topic in ("x" * 201, "   "):
        app = generate(session(), topic)
        assert app.warning
    assert world["runs"] == 0 and not limits._memory


def test_one_visitor_cannot_see_anothers_history(world):
    generate(session("a" * 32), "Private topic")
    other = open_history(session("b" * 32))
    assert saved_titles(other) == [] and button(other, "Clear history").disabled
    mine = open_history(session("a" * 32))
    assert any("Private topic" in title for title in saved_titles(mine))


def test_opening_a_saved_run_shows_it(world):
    generate(session(), "Saved topic")
    app = open_history(session())
    button(app, "Open").click()
    app.run()
    assert app.session_state["result"]["title"] == "Saved topic" and not app.exception


def test_clear_history_asks_first_and_removes_only_your_own(world):
    generate(session("b" * 32), "Someone else")
    app = generate(session("a" * 32), "Mine")
    open_history(app)
    button(app, "Clear history").click()
    open_history(app)
    assert app.warning and len(saved_titles(app)) == 1  # nothing is deleted yet
    button(app, "Cancel").click()
    open_history(app)
    assert len(saved_titles(app)) == 1

    button(app, "Clear history").click()
    open_history(app)
    button(app, "Delete all").click()
    open_history(app)
    assert saved_titles(app) == [] and "result" not in app.session_state
    assert len(saved_titles(open_history(session("b" * 32)))) == 1


def test_saved_runs_are_not_read_until_history_is_opened(world, monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("saved runs were read")

    monkeypatch.setattr(storage, "list_runs", forbidden)
    assert not session().run().exception


def test_the_no_sources_notice_is_on_screen(world):
    world["sources"] = []
    app = generate(session())
    assert [w.value for w in app.warning] == [citations.NO_SOURCES]
    assert any("tried but found no sources" in info.value for info in app.info)


def test_the_cookie_value_must_look_like_a_token():
    assert visitor._TOKEN.fullmatch("0" * 32) and not visitor._TOKEN.fullmatch("../etc")
