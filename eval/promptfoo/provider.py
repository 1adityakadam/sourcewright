"""Lets Promptfoo call this app's own critic and citation judge, so the suite tests the real prompts."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from eval import run  # noqa: E402
from sourcewright import nodes  # noqa: E402
from sourcewright.models import Source  # noqa: E402


def call_api(prompt, options, context):
    case = context["vars"]
    if case["kind"] == "judge":
        return {"output": {"supported": run.judge(case["sentence"], case["page"])}}
    sources = [Source(title=s["title"], url=s["url"], content=s["page"]) for s in case["sources"]]
    review = nodes.review({"draft": case["draft"], "sources": sources})["review"]
    return {"output": {"score": review.score, "verdict": review.verdict}}
