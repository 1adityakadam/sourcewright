"""Command line entry point: python cli.py "your topic" --format report"""
from __future__ import annotations

import argparse
import os
import sys

from sourcewright import config, graph, timing


def main() -> None:
    parser = argparse.ArgumentParser(description="Write a cited article or research report.")
    parser.add_argument("topic", help=f"up to {config.MAX_TOPIC_CHARS} characters")
    parser.add_argument("--format", choices=["article", "report"], default="article")
    parser.add_argument("--skip-research", action="store_true", help="allow evergreen topics without web research")
    parser.add_argument("--target-score", type=int, default=8, choices=range(0, 11), metavar="0-10")
    parser.add_argument("--max-revisions", type=int, default=1, choices=range(0, config.MAX_REVISIONS + 1),
                        metavar=f"0-{config.MAX_REVISIONS}")
    args = parser.parse_args()

    try:
        inputs = graph.request(
            args.topic,
            format=args.format,
            target_score=args.target_score,
            max_revisions=args.max_revisions,
            always_research=not args.skip_research,
        )
    except ValueError as error:
        sys.exit(str(error))
    if not os.getenv("OPENAI_API_KEY"):
        sys.exit("OPENAI_API_KEY is not set. Copy .env.example to .env and add your keys.")

    names = {key: name for key, name, _ in graph.STAGES}
    for stage, update in graph.stream(inputs):
        seconds = sum(timing.by_stage(update.get("timings", [])).values())
        print(f"done: {names[stage]} ({timing.label(seconds)})")
        if "review" in update:
            print(f"      score {update['review'].score}/10: {update['review'].verdict}")
        if "run_dir" in update:
            print(f"\nSaved to {update['run_dir']}/document.md")


if __name__ == "__main__":
    main()
