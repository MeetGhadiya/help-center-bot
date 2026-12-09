"""Question -> validated answer -> CSV + report."""
from __future__ import annotations

import csv
import json
from collections import Counter
from dataclasses import asdict, dataclass, field
from pathlib import Path

from .guard import risk_flags, validate
from .kb import KnowledgeBase
from .prompt import FALLBACK_ANSWER


@dataclass
class Record:
    id: str
    question: str
    answer: str
    article_ids: list[str]
    status: str
    declined_promise: bool = False
    flags: list[str] = field(default_factory=list)
    attempts: int = 1
    problems: list[str] = field(default_factory=list)  # problems that caused a retry or fallback
    fell_back: bool = False


def load_questions(path: str | Path) -> list[dict]:
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def answer_one(q: dict, backend, kb: KnowledgeBase, max_attempts: int = 2) -> Record:
    flags = risk_flags(q["question"])
    feedback: list[str] | None = None
    seen_problems: list[str] = []
    attempts = max_attempts if backend.can_retry else 1
    for attempt in range(1, attempts + 1):
        try:
            result = backend.answer(q["id"], q["question"], flags, kb, feedback)
            problems = validate(result, q["question"], kb)
        except Exception as exc:  # API failure, malformed output...
            result, problems = {}, [f"backend error: {exc}"]
        if not problems:
            return Record(
                id=q["id"], question=q["question"], answer=result["answer"].strip(),
                article_ids=list(result.get("article_ids") or []), status=result["status"],
                declined_promise=bool(result.get("declined_promise")), flags=flags,
                attempts=attempt, problems=seen_problems,
            )
        seen_problems += problems
        feedback = problems
    # Never show an answer that failed validation: say "I don't know" instead.
    return Record(
        id=q["id"], question=q["question"], answer=FALLBACK_ANSWER, article_ids=[], status="not_covered",
        flags=flags, attempts=attempts, problems=seen_problems, fell_back=True,
    )


def run(questions: list[dict], backend, kb: KnowledgeBase) -> list[Record]:
    return [answer_one(q, backend, kb) for q in questions]


def write_csv(records: list[Record], path: str | Path) -> None:
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["id", "answer", "article_ids"])
        for r in records:
            w.writerow([r.id, r.answer, ";".join(r.article_ids)])


def write_detailed(records: list[Record], path: str | Path) -> None:
    Path(path).write_text(json.dumps([asdict(r) for r in records], indent=2, ensure_ascii=False), encoding="utf-8")


def summarise(records: list[Record]) -> dict:
    by = Counter(r.status for r in records)
    answered = by["answered"] + by["partial"]
    could_not = by["not_covered"] + by["refused"]
    return {
        "total": len(records),
        "answered": answered,
        "answered_fully": by["answered"],
        "answered_partially": by["partial"],
        "could_not_answer": could_not,
        "not_covered": by["not_covered"],
        "refused": by["refused"],
        "promises_declined": sum(r.declined_promise for r in records),
        "fell_back_after_failed_checks": sum(r.fell_back for r in records),
        "needed_retry": sum(1 for r in records if r.attempts > 1 and not r.fell_back),
        "unanswered_ids": [r.id for r in records if r.status in ("not_covered", "refused")],
    }


def format_report(records: list[Record], kb: KnowledgeBase, backend_name: str) -> str:
    s = summarise(records)
    lines = [
        "HELP CENTRE ANSWER BOT - RUN REPORT",
        f"Backend: {backend_name}",
        f"Articles loaded: {len(kb.articles)}; usable: {len(kb.usable())} "
        f"({len(kb.superseded)} excluded as out of date: {', '.join(sorted(kb.superseded))})",
        "",
        f"Questions                    : {s['total']}",
        f"Answered                     : {s['answered']}  (fully {s['answered_fully']}, partially {s['answered_partially']})",
        f"Could not answer             : {s['could_not_answer']}  (not in help centre {s['not_covered']}, refused {s['refused']})",
        f"Promises/confirmations declined: {s['promises_declined']}",
        f"Safety-net fallbacks         : {s['fell_back_after_failed_checks']}  (answers blocked by automatic checks)",
        f"Retries that fixed an answer : {s['needed_retry']}",
        f"Questions not answered       : {', '.join(s['unanswered_ids']) or '-'}",
    ]
    return "\n".join(lines)


def format_transcript(records: list[Record], kb: KnowledgeBase) -> str:
    out = []
    for r in records:
        src = "; ".join(f"{i} ({kb.title(i)})" for i in r.article_ids) or "none"
        out.append(f"{r.id} [{r.status}] {r.question}\n    -> {r.answer}\n    sources: {src}\n")
    return "\n".join(out)
