"""Caps, private history, the no-sources notice, caching and model settings. Offline, with fakes."""
import hashlib
import sys
from datetime import datetime, timedelta

import pytest

import cli
from sourcewright import citations, config, graph, llm, nodes, storage, timing, web
from sourcewright.models import Plan, Review, Route, Section, Selection, Source

ALICE, BOB = hashlib.sha256(b"alice").hexdigest(), hashlib.sha256(b"bob").hexdigest()
PAGE = "https://example.com/a"


@pytest.fixture
def world(monkeypatch):
    settings = {"sections": 2, "score": 9, "sources": [Source(title="A", url=PAGE)], "calls": []}

    def structured(schema, system, user):
        settings["calls"].append(schema.__name__)
        if schema is Route:
            return Route(mode="hybrid", reason="test", queries=["q"])
        if schema is Selection:
            return Selection(urls=[PAGE])
        if schema is Plan:
            return Plan(title="Title", audience="a", tone="t", sections=[
                Section(id=i, title=f"S{i}", goal="g", bullets=["b"], target_words=5000)
                for i in range(settings["sections"])])
        return Review(score=settings["score"], strengths=["s"], improvements=["i"], verdict="v")

    def text(system, user):
        settings["calls"].append("text")
        return f"# Title\n\n## One\n\nText [A]({PAGE})."

    monkeypatch.setattr(nodes, "ask_structured", structured)
    monkeypatch.setattr(nodes, "ask", text)
    monkeypatch.setattr(web, "search", lambda q, news=False: list(settings["sources"]))
    monkeypatch.setattr(web, "read_page", lambda url: "page text")
    return settings


def _run(**request):
    return list(graph.stream(graph.request("topic", **request)))


def _save(owner, title, age_days=0):
    stamp = (datetime.now() - timedelta(days=age_days)).strftime("%Y%m%d-%H%M%S-%f")
    run = config.output_dir() / owner / f"{stamp}-{title}"
    run.mkdir(parents=True)
    storage.save(run, f"# {title}\n", {"title": title})
    return run


# ---------------------------------------------------------------- caps
def test_long_and_empty_topics_are_refused():
    with pytest.raises(ValueError, match="too long"):
        graph.request("x" * 201)
    with pytest.raises(ValueError):
        graph.request("   ")
    assert graph.request("  " + "x" * 200 + "  ")["topic"] == "x" * 200


def test_revisions_are_capped_even_when_the_score_never_reaches_the_target(world):
    world["score"] = 0
    assert graph.request("topic", max_revisions=50)["max_revisions"] == 3
    stages = [stage for stage, _ in _run(max_revisions=50)]
    assert stages.count("revise") == 3 and stages.count("review") == 4


def test_sections_are_capped_and_the_conclusion_is_kept(world):
    world["sections"] = 20
    updates = _run()
    outline = next(update["plan"] for stage, update in updates if stage == "plan")
    assert [stage for stage, _ in updates].count("write") == 8
    assert [s.title for s in outline.sections][-2:] == ["S6", "S19"]
    assert max(s.target_words for s in outline.sections) == 600


def test_an_empty_outline_is_an_error(world):
    world["sections"] = 0
    with pytest.raises(RuntimeError, match="no sections"):
        _run()


def test_command_line_refuses_long_topics_and_unlimited_revisions(monkeypatch):
    monkeypatch.setattr(sys, "argv", ["cli.py", "x" * 201])
    with pytest.raises(SystemExit, match="too long"):
        cli.main()
    monkeypatch.setattr(sys, "argv", ["cli.py", "topic", "--max-revisions", "99"])
    with pytest.raises(SystemExit):
        cli.main()


def test_command_line_runs_without_a_visitor(world, monkeypatch, capsys):
    monkeypatch.setenv("OPENAI_API_KEY", "fake")
    monkeypatch.setattr(sys, "argv", ["cli.py", "topic"])
    cli.main()
    assert "Saved to" in capsys.readouterr().out
    assert len(storage.list_runs()) == 1 and storage.list_runs(ALICE) == []


# ---------------------------------------------------------------- private history
def test_a_web_run_is_saved_only_in_the_owners_folder(world):
    _run(owner=ALICE)
    assert len(storage.list_runs(ALICE)) == 1
    assert storage.list_runs(BOB) == [] and storage.list_runs() == []


def test_one_visitor_cannot_open_anothers_run():
    run = _save(ALICE, "secret")
    assert storage.load_run(ALICE, run.name)["title"] == "secret"
    for attempt in (run.name, f"../{ALICE}/{run.name}", str(run), ".."):
        assert storage.load_run(BOB, attempt) is None
    assert storage.load_run("", run.name) is None
    with pytest.raises(ValueError):
        storage.list_runs("../" + ALICE)


def test_clear_removes_only_that_visitors_runs():
    _save(ALICE, "a"), _save(BOB, "b")
    storage.clear(ALICE)
    assert storage.list_runs(ALICE) == [] and len(storage.list_runs(BOB)) == 1


def test_purge_removes_old_web_runs_and_leaves_command_line_runs():
    old, new = _save(ALICE, "old", age_days=8), _save(ALICE, "new", age_days=6)
    gone = _save(BOB, "gone", age_days=30)
    command_line = _save("", "mine", age_days=30)
    assert storage.list_runs(ALICE) == [new]  # hidden even before the purge
    assert storage.load_run(ALICE, old.name) is None
    assert storage.purge() == 2
    assert not old.exists() and not gone.parent.exists() and new.exists() and command_line.exists()


# ---------------------------------------------------------------- no sources
def test_a_run_that_found_nothing_says_so_in_the_saved_document(world):
    world["sources"] = []
    _run()
    result = storage.load(storage.list_runs()[0])
    assert result["final"].startswith("# Title\n\n> **Note:** Web research was tried but found no sources.")
    assert PAGE not in result["final"]  # nothing was collected, so the link is dropped


def test_no_notice_when_sources_exist_or_research_was_skipped(world):
    _run()
    assert citations.NO_SOURCES not in storage.load(storage.list_runs()[0])["final"]
    assert not citations.research_failed("closed_book", [])


# ---------------------------------------------------------------- what each writer sees
def test_writers_get_every_read_page_and_the_closest_extracts():
    read = [Source(title=f"page {i}", url=f"https://r{i}.test", content="text") for i in range(4)]
    other = [Source(title=f"other {i}", url=f"https://o{i}.test", snippet="cooking") for i in range(10)]
    match = Source(title="sharding", url="https://match.test", snippet="how sharding splits an index")
    section = Section(id=1, title="Sharding", goal="explain sharding", bullets=["splits"], target_words=100)
    chosen = nodes.writer_sources(other[:8] + [match] + read + other[8:], section)
    assert chosen[:4] == read and chosen[4] == match and len(chosen) == 4 + nodes.WRITER_SNIPPETS


def test_writers_never_see_a_source_the_critic_does_not():
    sources = [Source(title=f"s{i}", url=f"https://s{i}.test", snippet="x") for i in range(30)]
    sources.append(Source(title="sharding", url="https://late.test", snippet="sharding"))
    section = Section(id=1, title="Sharding", goal="g", bullets=["b"], target_words=100)
    seen = {s.url for s in nodes.writer_sources(sources, section)}
    assert seen <= {s.url for s in nodes._evidence(sources)} and len(seen) == 2 * nodes.WRITER_SNIPPETS


# ---------------------------------------------------------------- web cache
class _Search:
    def __init__(self, failures=()):
        self.calls, self.failures = 0, list(failures)

    def search(self, **request):
        self.calls += 1
        assert request["timeout"] == web.SEARCH_TIMEOUT
        if self.failures:
            raise self.failures.pop()
        return {"results": [{"url": PAGE, "title": "A"}]}


def test_repeat_searches_are_reused_until_they_expire(monkeypatch):
    client, now = _Search(), [100.0]
    monkeypatch.setenv("TAVILY_API_KEY", "fake")
    monkeypatch.setattr(web, "_client", lambda key: client)
    monkeypatch.setattr(web.time, "monotonic", lambda: now[0])
    assert web.search("q") == web.search("q") and client.calls == 1
    web.search("q", news=True)
    assert client.calls == 2
    now[0] += 601
    web.search("q")
    assert client.calls == 3


def test_a_search_that_times_out_is_tried_once_more(monkeypatch):
    from tavily.errors import TimeoutError as SearchTimeout

    monkeypatch.setenv("TAVILY_API_KEY", "fake")
    client = _Search([SearchTimeout(20)])
    monkeypatch.setattr(web, "_client", lambda key: client)
    assert web.search("once")[0].url == PAGE and client.calls == 2
    client.failures = [SearchTimeout(20), SearchTimeout(20)]
    with pytest.raises(SearchTimeout):
        web.search("twice")


def test_failed_page_reads_are_not_remembered(monkeypatch):
    answers = iter(["", "text", "never used"])
    monkeypatch.setattr(web, "_download", lambda url: next(answers))
    assert [web.read_page(PAGE) for _ in range(3)] == ["", "text", "text"]


def test_the_cache_is_bounded_and_can_be_switched_off(monkeypatch):
    cache = web.Cache(size=2)
    for key in "abc":
        cache.put(key, key)
    assert cache.get("a") is None and cache.get("c") == "c"
    monkeypatch.setenv("WEB_CACHE_SECONDS", "0")
    cache.put("d", "d")
    assert cache.get("d") is None and cache.get("c") is None


# ---------------------------------------------------------------- model settings and timings
def test_model_calls_have_a_timeout_and_retries(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "fake")
    llm._model.cache_clear()
    model = llm._model("any-model")
    assert model.request_timeout == 90 and model.max_retries == 2
    llm._model.cache_clear()


def test_only_router_and_reader_use_the_faster_model(monkeypatch):
    used = []

    class Model:
        def __init__(self, name):
            used.append(name)

        def with_structured_output(self, schema):
            return self

        def invoke(self, messages):
            return None

    monkeypatch.setattr(llm, "_model", Model)
    for schema in (Route, Selection, Plan, Review):
        llm.ask_structured(schema, "s", "u")
    assert used == ["gpt-6-luna", "gpt-6-luna", config.text_model(), config.text_model()]
    used.clear()
    monkeypatch.setenv("OPENAI_FAST_MODEL", "small")
    for schema in (Route, Selection, Plan, Review):
        llm.ask_structured(schema, "s", "u")
    assert used == ["small", "small", config.text_model(), config.text_model()]


def test_stage_times_are_saved_and_overlapping_writers_count_once(world):
    assert timing.by_stage([("write", 0, 2), ("write", 1, 3), ("review", 3, 4), ("review", 6, 7)]) == \
        {"write": 3, "review": 2}
    _run()
    saved = storage.load(storage.list_runs()[0])["timings"]
    assert set(saved) == {"route", "search", "read", "plan", "write", "assemble", "review"}
