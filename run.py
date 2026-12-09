#!/usr/bin/env python3
"""Run the Help Centre Answer Bot over questions.csv and write answers.csv + a report."""
import argparse
import os
import sys
from pathlib import Path

from bot.kb import KnowledgeBase
from bot.llm import AnthropicBackend, ReplayBackend
from bot import pipeline

ROOT = Path(__file__).parent


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--questions", default=ROOT / "data/questions.csv")
    p.add_argument("--articles", default=ROOT / "data/articles")
    p.add_argument("--backend", choices=["auto", "anthropic", "replay"], default="auto",
                   help="auto = anthropic if ANTHROPIC_API_KEY is set, otherwise replay")
    p.add_argument("--model", default=os.environ.get("HC_MODEL", "claude-sonnet-5-5"))
    p.add_argument("--out", default=ROOT / "output")
    p.add_argument("--limit", type=int, help="only the first N questions (quick tests)")
    args = p.parse_args()

    kb = KnowledgeBase(args.articles, ROOT / "data/superseded.json")
    backend_choice = args.backend
    if backend_choice == "auto":
        backend_choice = "anthropic" if os.environ.get("ANTHROPIC_API_KEY") else "replay"
        if backend_choice == "replay":
            print("No ANTHROPIC_API_KEY found: using stored model outputs (replay). "
                  "Set the key to run live.\n", file=sys.stderr)
    backend = AnthropicBackend(args.model) if backend_choice == "anthropic" else ReplayBackend(ROOT / "reference/model_outputs.json")

    questions = pipeline.load_questions(args.questions)[: args.limit]
    records = pipeline.run(questions, backend, kb)

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    pipeline.write_csv(records, out / "answers.csv")
    pipeline.write_detailed(records, out / "answers_detailed.json")
    report = pipeline.format_report(records, kb, f"{backend.name} ({args.model})" if backend.name == "anthropic" else backend.name)
    (out / "report.txt").write_text(report + "\n", encoding="utf-8")
    (out / "transcript.txt").write_text(pipeline.format_transcript(records, kb), encoding="utf-8")

    print(pipeline.format_transcript(records, kb))
    print(report)
    print(f"\nWrote {out}/answers.csv, answers_detailed.json, transcript.txt, report.txt")
    return 0


if __name__ == "__main__":
    sys.exit(main())
