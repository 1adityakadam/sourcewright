"""The evaluation itself: the scores, the fixtures, and the live path driven with fakes."""
import json

from eval import run, score
from sourcewright import nodes, web
from sourcewright.models import Plan, Review, Route, Section, Selection, Source


def test_the_word_check_catches_wrong_numbers_and_unrelated_text():
    page = "The index is split into 4 shards to spread reads."
    assert score.words_support("The index is split into 4 shards.", page)
    assert not score.words_support("The index is split into 40 shards.", page)
    assert not score.words_support("Tomatoes prefer warm soil.", page)


def test_claims_are_cited_sentences_outside_the_source_list():
    text = ("# T\n\n> [note](https://n.test)\n\nPlain. Backed [here](https://a.test).\n\n"
            "## Sources\n\n1. [A](https://a.test)\n")
    assert score.claims(text) == [("Backed here.", "https://a.test")]


def test_fixtures_score_the_two_things_separately():
    report = run.run_fixtures()
    choice, grounding = report["source_choice"], report["grounding"]
    assert choice["writer_source_chars_trimmed"] < choice["writer_source_chars_all"]
    assert 0 < choice["writer_recall_trimmed"] <= choice["writer_recall_all_sources"]
    assert grounding["claims"] == 12
    assert all(t["grounding"]["invented_links_removed"] for t in report["topics"])


def test_live_mode_works_end_to_end_with_fakes(monkeypatch, tmp_path):
    def structured(schema, system, user):
        if schema is Route:
            return Route(mode="hybrid", reason="r", queries=["q"])
        if schema is Selection:
            return Selection(urls=["https://docs.ietf.org/a"])
        if schema is Plan:
            return Plan(title="T", audience="a", tone="t",
                        sections=[Section(id=1, title="One", goal="g", bullets=["b"], target_words=100)])
        return Review(score=9, strengths=[], improvements=[], verdict="v")

    monkeypatch.setattr(nodes, "ask_structured", structured)
    monkeypatch.setattr(nodes, "ask", lambda s, u: "## One\n\nQUIC runs over UDP [rfc](https://docs.ietf.org/a).")
    monkeypatch.setattr(web, "search", lambda q, news=False: [Source(title="A", url="https://docs.ietf.org/a")])
    monkeypatch.setattr(web, "read_page", lambda url: "QUIC runs over UDP, says the rfc.")
    monkeypatch.setattr(run, "judge", lambda sentence, text: True)
    monkeypatch.setenv("OUTPUT_DIR", str(tmp_path))
    topics = tmp_path / "topics.json"
    topics.write_text(json.dumps([{"topic": "t", "good_domains": ["ietf.org"]}]))
    result = run.run_live(topics)["topics"][0]
    assert result["source_choice"]["read_from_expected_domains"] == 1
    assert result["grounding"]["claims"] == 1 and result["grounding"]["supported_by_word_check"] == 1
