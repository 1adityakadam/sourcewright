"""The live evaluation's arithmetic, run on the fake pipeline so it is known to work before money is spent."""
import json

from eval import run
from sourcewright import retrieval
from tests.test_pipeline import fake  # noqa: F401  (a fixture)


def test_live_evaluation_reports_time_cost_and_support(fake, monkeypatch, tmp_path):
    monkeypatch.setattr(retrieval, "embed", lambda texts: None)
    monkeypatch.setattr(run, "judge", lambda sentence, text: "Revised" not in sentence)
    topics = tmp_path / "topics.json"
    topics.write_text(json.dumps([{"topic": "t", "good_domains": ["example.com"]}]))
    report = run.run_live(topics)
    result = report["topics"][0]
    assert result["revisions"] == 1 and result["model_cost"] == 0.0  # the fakes report no usage
    assert report["summary"]["supported_before_review"] == 1.0
    assert report["summary"]["supported_after_review"] == 0.0


def test_cost_uses_listed_prices_only():
    used = {"gpt-6-luna-2026-09-01": {"input_tokens": 1_000_000, "output_tokens": 1_000_000}}
    assert run.cost(used) == 0.6
    assert run.cost({"some-other-model": {"input_tokens": 1, "output_tokens": 1}}) is None
