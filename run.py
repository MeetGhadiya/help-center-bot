#!/usr/bin/env python3
"""Run the Help Centre Answer Bot over questions.csv and write answers.csv + a report."""
import argparse
import sys
from pathlib import Path

from bot.kb import KnowledgeBase
from bot.llm import create_backend, resolve_backend_choice
from bot import pipeline

ROOT = Path(__file__).parent


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--questions", default=ROOT / "data/questions.csv")
    p.add_argument("--articles", default=ROOT / "data/articles")
    p.add_argument("--backend", choices=["auto", "gemini", "anthropic", "replay"], default="auto",
                   help="auto prefers Gemini, then Anthropic, then offline replay")
    p.add_argument("--model", help="model name (defaults to GEMINI_MODEL or HC_MODEL)")
    p.add_argument("--out", default=ROOT / "output")
    p.add_argument("--limit", type=int, help="only the first N questions (quick tests)")
    args = p.parse_args()

    kb = KnowledgeBase(args.articles, ROOT / "data/superseded.json")
    backend_choice = resolve_backend_choice(args.backend)
    if backend_choice == "replay":
        print("No live API key found: using stored model outputs (replay). "
              "Set GEMINI_API_KEY or ANTHROPIC_API_KEY to run live.\n", file=sys.stderr)
    backend = create_backend(backend_choice, args.model)

    questions = pipeline.load_questions(args.questions)[: args.limit]
    records = pipeline.run(questions, backend, kb)

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    pipeline.write_csv(records, out / "answers.csv")
    pipeline.write_detailed(records, out / "answers_detailed.json")
    report_backend = f"{backend.name} ({backend.model})" if hasattr(backend, "model") else backend.name
    report = pipeline.format_report(records, kb, report_backend)
    (out / "report.txt").write_text(report + "\n", encoding="utf-8")
    (out / "transcript.txt").write_text(pipeline.format_transcript(records, kb), encoding="utf-8")

    print(pipeline.format_transcript(records, kb))
    print(report)
    print(f"\nWrote {out}/answers.csv, answers_detailed.json, transcript.txt, report.txt")
    return 0


if __name__ == "__main__":
    sys.exit(main())
