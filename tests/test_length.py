"""A length asked for in the topic is read by the code and held to by every agent."""
import pytest

from sourcewright import graph, length, nodes, storage, web
from sourcewright.models import Plan, Review, Route, Section, Selection, Source

PAGE = "https://example.com/a"


@pytest.mark.parametrize("topic, words", [
    ("tell me 100 word description of attention is all you need", 100),
    ("tell me a hundred word description of attention is all you need", 100),
    ("Explain transformers in 150 words", 150),
    ("A 1,000-word essay on tides", 1000),
    ("summarise BERT, two hundred and fifty words max", 250),
    ("vector databases, under fifty words", 50),
    ("RAG in 5 words", length.SHORTEST),
    ("write a 90000 word report", 4800),
])
def test_a_requested_length_is_read(topic, words):
    assert length.requested(topic) == words


@pytest.mark.parametrize("topic", [
    "How vector databases work", "The 10 words that changed history", "word2vec explained",
    "The 100 most common words in English", "Attention is all you need",
])
def test_a_number_that_is_not_a_length_is_left_alone(topic):
    assert length.requested(topic) is None


def run(monkeypatch, drafted: str, rewritten: str, topic: str, scores=(9, 9)):
    """One run with a model that plans five sections and returns these texts."""
    seen = {"write": [], "review": [], "revise": []}
    left = iter(scores)

    def structured(schema, system, user):
        if schema is Route:
            return Route(mode="hybrid", reason="r", queries=["q"])
        if schema is Selection:
            return Selection(urls=[PAGE])
        if schema is Plan:
            seen["plan"] = user
            return Plan(title="T", audience="a", tone="t", sections=[
                Section(id=i, title=f"S{i}", goal="g", bullets=["b"], target_words=200) for i in range(1, 6)])
        seen["review"].append(user)
        return Review(score=next(left), strengths=["s"], improvements=["i"], verdict="v")

    def text(system, user):
        if "Feedback:" in user:
            seen["revise"].append(user)
            return rewritten
        seen["write"].append(user)
        return drafted

    monkeypatch.setattr(nodes, "ask_structured", structured)
    monkeypatch.setattr(nodes, "ask", text)
    monkeypatch.setattr(web, "search", lambda q, news=False: [Source(title="A", url=PAGE)])
    monkeypatch.setattr(web, "read_page", lambda url: "page text")
    updates = list(graph.stream(graph.request(topic)))
    return seen, updates, storage.load(storage.list_runs()[0])


def test_a_short_request_is_planned_and_written_short(monkeypatch):
    seen, _, result = run(monkeypatch, "## S1\n\n" + "word " * 100, "unused", "a 100 word description of tides")
    assert "Plan exactly 1 section(s)" in seen["plan"]
    assert len(seen["write"]) == 1 and "at most 100 words" in seen["write"][0]
    assert not seen["revise"] and length.body_words(result["final"].split("## Sources")[0]) <= 110


def test_a_draft_that_is_too_long_is_cut_even_with_a_high_score(monkeypatch):
    long, short = "# T\n\n## S1\n\n" + "word " * 900, "# T\n\n## S1\n\n" + "word " * 100
    seen, updates, result = run(monkeypatch, long, short, "a 100 word description of tides", scores=(10, 7))
    assert "The draft is 900 words. Cut it to about 100 words." in seen["revise"][0]
    assert [u["needs_work"] for stage, u in updates if stage == "review"][0] is True
    assert length.body_words(result["final"]) < 120  # the shorter rewrite is kept although it scored lower


def test_without_a_requested_length_nothing_changes(monkeypatch):
    seen, _, _ = run(monkeypatch, "## S\n\nText.", "unused", "How tides work")
    assert len(seen["write"]) == 5 and not seen["revise"]
    assert "asked for" not in seen["plan"] + seen["write"][0] + seen["review"][0]
