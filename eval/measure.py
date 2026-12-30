"""Counts model calls, text sent and time per stage, with a fake model and fake web. No keys, no network.

    python eval/measure.py --label after

The delays are invented (see MODEL_SECONDS and WEB_SECONDS), so the times only show how the calls are
arranged: what runs side by side, what repeats and what is skipped. They are not real speed, and they do not
change when less text is sent. Real speed, cost and quality need real keys.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tempfile
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.update(SUPABASE_URL="", SUPABASE_SERVICE_KEY="", OPENAI_API_KEY="fake", TAVILY_API_KEY="fake")

import requests  # noqa: E402
import tavily  # noqa: E402
from langchain_core.messages import AIMessage  # noqa: E402
from langchain_core.runnables import Runnable, RunnableLambda  # noqa: E402

from sourcewright import graph, llm, prompts, retrieval, storage, web  # noqa: E402
from sourcewright.models import Plan, Review, Route, Section, Selection  # noqa: E402

MODEL_SECONDS, WEB_SECONDS = 1.0, 0.5
STAGE_OF = {prompts.ROUTER: "route", prompts.READER: "read", prompts.PLANNER: "plan", prompts.WRITER: "write",
            prompts.CRITIC: "review", prompts.REVISER: "revise"}
os.environ["RERANK_MODEL"] = "off"
retrieval.embed = lambda texts: [[1.0, float(len(t) % 7)] for t in texts]  # no network
TOPIC = "How vector databases work"
SUBJECTS = ["embeddings", "indexing", "similarity search", "filtering", "sharding", "quantization"]

world = {"delay": 1.0, "sections": 6, "scores": [7, 9]}
calls: Counter = Counter()
chars: Counter = Counter()
web_calls: Counter = Counter()


def _count(messages) -> str:
    stage = STAGE_OF.get(messages[0].content, "other")
    calls[stage] += 1
    chars[stage] += sum(len(m.content) for m in messages)
    time.sleep(MODEL_SECONDS * world["delay"])
    return stage


def _structured(schema, messages):
    _count(messages)
    user = messages[-1].content
    if schema is Route:
        return Route(mode="hybrid", reason="fake", queries=[f"vector database {s}" for s in SUBJECTS])
    if schema is Selection:
        return Selection(urls=re.findall(r"https://[^ |\n]+", user)[:4])
    if schema is Plan:
        sections = [Section(id=i + 1, title=f"{SUBJECTS[i % 6].title()} {i + 1}", goal=f"Explain {SUBJECTS[i % 6]}",
                            bullets=[f"what {SUBJECTS[i % 6]} is", "why it matters", "a trade-off"],
                            target_words=250, requires_citations=True) for i in range(world["sections"])]
        return Plan(title="How vector databases work", audience="engineers", tone="plain", sections=sections)
    if schema is Review:
        score = world["scores"][min(calls["review"], len(world["scores"])) - 1]
        return Review(score=score, strengths=["clear"], improvements=["add an example"], verdict="fake verdict")
    raise AssertionError(schema)


class FakeModel(Runnable):
    def invoke(self, messages, config=None, **kwargs):
        stage = _count(messages)
        user = messages[-1].content
        url = (re.findall(r"https://[^ |\n)]+", user) or ["https://docs.example.org/none"])[0]
        if stage == "revise":
            draft = user.split("Draft:\n", 1)[1].split("\n\nFeedback:")[0]
            return AIMessage(content=draft)
        title = user.split("Section title: ")[1].split("\n")[0]
        return AIMessage(content=f"## {title}\n\n" + "A sentence about vector search. " * 40 + f"[Docs]({url}).")

    def with_structured_output(self, schema, **kwargs):
        return RunnableLambda(lambda messages: _structured(schema, messages))


def _words(seed: str, length: int) -> str:
    return (f"{seed} stores vectors and finds the nearest ones quickly. " * (length // 40 + 2))[:length]


class FakeTavily:
    def __init__(self, *args, **kwargs):
        pass

    def search(self, query, **kwargs):
        web_calls["search"] += 1
        time.sleep(WEB_SECONDS * world["delay"])
        slug = query.replace(" ", "-")
        return {"results": [{"title": f"{query} guide {i}", "url": f"https://docs.example.org/{slug}/{i}",
                             "content": _words(query, 600)} for i in range(6)]}


class FakePage:
    is_redirect, ok, encoding, status_code = False, True, "utf-8", 200
    headers = {"content-type": "text/html"}

    def __init__(self, url):
        self.body = f"<html><body><p>{_words(url.split('/')[-2], 7000)}</p></body></html>".encode()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def iter_content(self, size):
        yield self.body


def _page(url, **kwargs):
    web_calls["page"] += 1
    time.sleep(WEB_SECONDS * world["delay"])
    return FakePage(url)


def install() -> None:
    """Point the pipeline at the fakes. Used by this script and nothing else."""
    llm._model = lambda *args, **kwargs: FakeModel()
    tavily.TavilyClient = FakeTavily
    requests.get = _page
    web._is_public = lambda url: True


def run(**request) -> dict:
    calls.clear(), chars.clear(), web_calls.clear()
    seconds: Counter = Counter()
    started = last = time.perf_counter()
    for stage, _ in graph.stream(graph.request(TOPIC, **request)):
        now = time.perf_counter()
        seconds[stage] += now - last
        last = now
    return {
        "model_calls": sum(calls.values()), "model_calls_by_stage": dict(calls),
        "chars_sent": sum(chars.values()), "chars_sent_by_stage": dict(chars),
        "chars_per_writer": round(chars["write"] / max(calls["write"], 1)),
        "web_searches": web_calls["search"], "page_downloads": web_calls["page"],
        "seconds_total": round(last - started, 2),
        "seconds_by_stage": {stage: round(value, 2) for stage, value in seconds.items()},
    }


def abuse(sessions: int = 10) -> dict:
    """The same visitor starting a fresh browser session again and again (clearing cache, incognito)."""
    from streamlit.testing.v1 import AppTest

    world.update(delay=0.0, sections=4, scores=[9])
    calls.clear()
    for _ in range(sessions):
        page = AppTest.from_file(str(ROOT / "app.py"), default_timeout=60).run()
        page.text_input[0].input(TOPIC)
        next(b for b in page.button if b.label == "Generate").click().run()
    return {"new_sessions": sessions, "runs_started": calls["route"], "model_calls": sum(calls.values())}


def rerun_time(saved_runs: int, folder: Path) -> float:
    """Milliseconds to rerun the idle page on the server when `saved_runs` runs are on disk."""
    from streamlit.testing.v1 import AppTest

    os.environ["OUTPUT_DIR"] = str(folder)
    page = AppTest.from_file(str(ROOT / "app.py"), default_timeout=120)
    token = "0" * 32
    page.session_state["visitor_token"] = token
    for i in range(saved_runs):
        meta = {"title": f"Run {i}", "review": {"score": 7}}
        if "owner" in graph.State.__annotations__:  # history is per visitor: 30 are ours, the rest are not
            import hashlib

            who = token if i < 30 else f"{i // 30:032x}"
            run_dir = storage.new_run_dir(f"run {i}", hashlib.sha256(who.encode()).hexdigest())
        else:
            run_dir = storage.new_run_dir(f"run {i}")
        storage.save(run_dir, "# Run\n", meta)
    page.run()  # first run fills the caches
    times = []
    for _ in range(7):
        start = time.perf_counter()
        page.run()
        times.append((time.perf_counter() - start) * 1000)
    return round(sorted(times)[len(times) // 2], 1)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--label", default="current")
    args = parser.parse_args()
    install()
    report = {"label": args.label, "simulated": {"model_call_seconds": MODEL_SECONDS,
                                                 "web_call_seconds": WEB_SECONDS}}
    with tempfile.TemporaryDirectory() as folder:
        os.environ["OUTPUT_DIR"] = folder
        world.update(delay=1.0, sections=6, scores=[7, 9])
        report["typical_first_run"] = run()
        report["typical_same_topic_again"] = run()
        world.update(delay=0.0, sections=20, scores=[3])
        report["runaway_20_sections_10_revisions"] = run(max_revisions=10)
    report["abuse_10_new_sessions"] = abuse()
    report["page_rerun_ms_by_saved_runs"] = {}
    for count in (0, 30, 1000):
        with tempfile.TemporaryDirectory() as folder:
            report["page_rerun_ms_by_saved_runs"][str(count)] = rerun_time(count, Path(folder))
    target = ROOT / "eval" / "results" / f"measure-{args.label}.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
