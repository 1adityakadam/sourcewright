"""The HTTP API, with the pipeline replaced by the same fakes the pipeline tests use."""
import json

import pytest
from fastapi.testclient import TestClient

import api
from sourcewright import limits, memory
from tests.test_pipeline import fake  # noqa: F401  (a fixture)

KEY = {"X-API-Key": "secret"}


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("API_KEY", "secret")
    monkeypatch.setenv("OPENAI_API_KEY", "fake")
    monkeypatch.setattr("sourcewright.retrieval.embed", lambda texts: None)
    limits._slots.clear()
    return TestClient(api.app)


def events(response):
    found = []
    for block in response.text.strip().split("\n\n"):
        name, data = block.split("\n", 1)
        found.append((name.removeprefix("event: "), json.loads(data.removeprefix("data: "))))
    return found


def test_the_api_is_closed_without_a_key(monkeypatch):
    client = TestClient(api.app)
    assert client.get("/health").json() == {"status": "ok"}
    assert client.post("/v1/reports", json={"topic": "x"}).status_code == 503
    monkeypatch.setenv("API_KEY", "secret")
    assert client.post("/v1/reports", json={"topic": "x"}, headers={"X-API-Key": "wrong"}).status_code == 401


def test_a_run_is_streamed_and_remembered(client, fake):
    response = client.post("/v1/reports", json={"topic": "vectors"}, headers=KEY)
    assert response.status_code == 200 and response.headers["content-type"].startswith("text/event-stream")
    seen = events(response)
    assert seen[0][0] == "session" and seen[-1][0] == "done"
    assert [d["stage"] for n, d in seen if n == "stage"][:2] == ["route", "search"]
    assert seen[-1][1]["title"] == "Title" and "## Sources" in seen[-1][1]["markdown"]

    session = seen[0][1]["session_id"]
    turns = client.get(f"/v1/sessions/{session}", headers=KEY).json()["turns"]
    assert turns == [{"topic": "vectors", "title": "Title", "sections": ["One", "Two"]}]
    assert client.delete(f"/v1/sessions/{session}", headers=KEY).json() == {"deleted": True}
    assert memory.history(session) == []


def test_bad_input_is_refused(client):
    assert client.post("/v1/reports", json={"topic": ""}, headers=KEY).status_code == 422
    assert client.post("/v1/reports", json={"topic": "x" * 201}, headers=KEY).status_code == 422
    assert client.post("/v1/reports", json={"topic": "x", "session_id": "../etc"}, headers=KEY).status_code == 422


def test_the_rate_limit_applies_and_the_slot_is_given_back(client, fake, monkeypatch):
    monkeypatch.setenv("LIMIT_BURST", "1")
    monkeypatch.setenv("MAX_CONCURRENT_RUNS", "1")
    assert client.post("/v1/reports", json={"topic": "a"}, headers=KEY).status_code == 200
    refused = client.post("/v1/reports", json={"topic": "b"}, headers=KEY)
    assert refused.status_code == 429 and "request limit" in refused.json()["detail"]
    with limits.slot("run", size=1, wait=0.1):  # neither request still holds it
        pass


def test_a_failure_becomes_an_error_event(client, monkeypatch):
    def fail(inputs):
        raise KeyError("internal detail")
        yield

    monkeypatch.setattr(api.graph, "stream_events", fail)
    seen = events(client.post("/v1/reports", json={"topic": "a"}, headers=KEY))
    assert seen[-1] == ("error", {"message": "The run failed. Try again."})
