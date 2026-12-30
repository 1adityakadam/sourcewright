"""Hybrid retrieval, session memory and token streaming, all offline."""
from types import SimpleNamespace

from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage

from sourcewright import graph, llm, memory, nodes, retrieval, web
from sourcewright.models import Plan, Review, Route, Section, Selection, Source

FILLER = "The weather was mild and the meeting ran long. " * 80


def test_chunks_keep_whole_sentences_and_overlap():
    text = " ".join(f"Sentence number {i} talks about vectors." for i in range(100))
    chunks = retrieval.chunk(text)
    assert len(chunks) > 3 and all(len(c) <= retrieval.CHUNK_CHARS for c in chunks)
    assert chunks[1].split(". ")[0] in chunks[0]  # the overlap
    assert all(c.endswith(".") for c in chunks)
    assert retrieval.chunk("x" * 3000) and max(map(len, retrieval.chunk("x" * 3000))) <= retrieval.CHUNK_CHARS


def test_keyword_search_and_vector_search_are_fused(monkeypatch):
    sources = [Source(title="a", url="https://a.test", content="HNSW graphs make nearest neighbour search fast."),
               Source(title="b", url="https://b.test", content="Bananas are a good source of potassium."),
               Source(title="c", url="https://c.test", content="Approximate indexes trade recall for speed.")]
    monkeypatch.setattr(retrieval, "embed", lambda texts: [[1.0, 0.0] if "indexes" in t.lower() or "HNSW" in t
                                                           else [0.0, 1.0] for t in texts])
    found = retrieval.Index(sources).search("HNSW indexes")
    assert [p.url for p in found] == ["https://a.test", "https://c.test", "https://b.test"]


def test_without_a_key_only_words_are_used(monkeypatch):
    assert retrieval.embed(["x"]) is None
    index = retrieval.Index([Source(title="a", url="https://a.test", snippet="quantization shrinks vectors")])
    assert index.vectors is None and index.search("quantization")[0].url == "https://a.test"
    assert index.search("nothing matches this") == []


def test_a_broken_reranker_keeps_the_search_order(monkeypatch):
    monkeypatch.setenv("RERANK_MODEL", "no-such-model")

    def missing(name):
        raise RuntimeError("cannot download")

    monkeypatch.setattr(retrieval, "ranker", missing)
    index = retrieval.Index([Source(title="a", url="https://a.test", content="sharding splits an index")])
    assert index.search("sharding")[0].url == "https://a.test"


def test_a_long_page_is_cut_to_the_passage_that_matters():
    answer = "Product quantization compresses each vector into short codes."
    source = Source(title="long", url="https://long.test", content=FILLER + answer)
    section = Section(id=1, title="Quantization", goal="compress vectors", bullets=["codes"], target_words=100)
    chosen = nodes.writer_sources([source], section)
    assert answer in chosen[0].content and answer not in source.content[:nodes.PAGE_CHARS]
    assert len(chosen[0].content) < nodes.EVIDENCE_CHARS
    # the Critic is shown the same passages
    seen = nodes._checked({"sources": [source], "evidence": [(chosen[0].url, chosen[0].content)]})
    assert answer in seen[0].content


def test_session_memory_keeps_the_last_turns_and_can_be_forgotten():
    session = memory.new_session_id()
    assert memory.history(session) == []
    for i in range(memory.KEEP_TURNS + 2):
        memory.remember(session, f"topic {i}", f"Title {i}", ["One"])
    turns = memory.history(session)
    assert [t["topic"] for t in turns] == [f"topic {i}" for i in range(2, 7)]
    assert "topic 6" in memory.describe(turns) and memory.describe([]) == ""
    memory.forget(session)
    assert memory.history(session) == []


def test_history_reaches_the_router(monkeypatch):
    asked = []
    monkeypatch.setattr(nodes, "ask_structured",
                        lambda schema, system, user: asked.append(user) or Route(mode="hybrid", reason="r"))
    nodes.route(graph.request("more on that", history=[{"topic": "HNSW", "title": "HNSW", "sections": ["Layers"]}]))
    assert "HNSW" in asked[0] and asked[0].endswith(f"As of: {graph.request('x')['as_of']}")


class ScriptedChat(GenericFakeChatModel):
    """A real chat model object, so LangGraph streams its words the same way it streams OpenAI's."""


def test_draft_text_is_streamed_word_by_word(monkeypatch):
    def structured(schema, system, user):
        if schema is Route:
            return Route(mode="hybrid", reason="r", queries=["q"])
        if schema is Selection:
            return Selection(urls=["https://a.test"])
        if schema is Plan:
            return Plan(title="T", audience="a", tone="t",
                        sections=[Section(id=1, title="One", goal="g", bullets=["b"], target_words=100)])
        return Review(score=9, strengths=[], improvements=[], verdict="v")

    words = SimpleNamespace(count=0)

    def model(name):
        words.count += 1
        return ScriptedChat(messages=iter([AIMessage(content="## One\n\nSome drafted words here.")]))

    monkeypatch.setattr(nodes, "ask_structured", structured)
    monkeypatch.setattr(llm, "_model", model)
    monkeypatch.setattr(web, "search", lambda q, news=False: [Source(title="A", url="https://a.test")])
    monkeypatch.setattr(web, "read_page", lambda url: "page text")

    events = list(graph.stream_events(graph.request("topic")))
    tokens = [e for e in events if e[0] == "token"]
    assert len(tokens) > 3 and all(e[1] == "write" and e[2]["part"] == 1 for e in tokens)
    assert "".join(e[2]["text"] for e in tokens).strip() == "## One\n\nSome drafted words here."
    assert [e[1] for e in events if e[0] == "stage"][-1] == "finish"
