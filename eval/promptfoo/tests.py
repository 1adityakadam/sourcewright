"""Builds the cases: every labelled claim in eval/fixtures.json for the judge, and drafts for the critic."""
import json
from pathlib import Path

FIXTURES = Path(__file__).resolve().parent.parent / "fixtures.json"


def generate_tests():
    cases = []
    for case in json.loads(FIXTURES.read_text(encoding="utf-8")):
        pages = {s["url"]: s.get("page") or s["snippet"] for s in case["sources"]}
        for claim in case["claims"]:
            cases.append({
                "description": f"judge: {claim['sentence'][:60]}",
                "vars": {"kind": "judge", "sentence": claim["sentence"], "page": pages[claim["url"]]},
                "assert": [{"type": "javascript",
                            "value": f"output.supported === {str(claim['supported']).lower()}"}],
            })

        # The critic must mark down a draft built from claims the pages do not support.
        sources = [{"title": s["title"], "url": s["url"], "page": s.get("page") or s["snippet"]}
                   for s in case["sources"]]
        for supported, rule in ((False, "output.score <= 6"), (True, "output.score >= 4")):
            body = " ".join(f"{c['sentence']} [source]({c['url']})" for c in case["claims"]
                            if c["supported"] is supported)
            if body:
                cases.append({
                    "description": f"critic: {'supported' if supported else 'unsupported'} draft, {case['topic']}",
                    "vars": {"kind": "critic", "draft": f"# {case['topic']}\n\n## Overview\n\n{body}\n",
                             "sources": sources},
                    "assert": [{"type": "javascript", "value": rule}],
                })
    return cases
