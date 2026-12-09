#!/usr/bin/env python3
"""Serve the Hearth Fibre chat UI and its answer-bot API."""
from __future__ import annotations

import argparse
import json
import os
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

from bot import pipeline
from bot.kb import KnowledgeBase
from bot.llm import AnthropicBackend, ReplayBackend
from bot.prompt import FALLBACK_ANSWER

ROOT = Path(__file__).parent


def normalize_question(question: str) -> str:
    return " ".join(question.split()).casefold()


class BotService:
    def __init__(self, backend_choice: str, model: str):
        self.kb = KnowledgeBase(ROOT / "data/articles", ROOT / "data/superseded.json")
        self.questions = pipeline.load_questions(ROOT / "data/questions.csv")
        self.question_ids = {
            normalize_question(item["question"]): item["id"] for item in self.questions
        }
        self.live = backend_choice == "anthropic"
        self.backend = (
            AnthropicBackend(model)
            if self.live
            else ReplayBackend(ROOT / "reference/model_outputs.json")
        )
        sample_backend = ReplayBackend(ROOT / "reference/model_outputs.json")
        sample_records = pipeline.run(self.questions, sample_backend, self.kb)
        self.report = pipeline.summarise(sample_records)

    def answer(self, question: str) -> dict:
        question_id = self.question_ids.get(normalize_question(question))
        if not self.live and question_id is None:
            return {
                "status": "not_covered",
                "answer": FALLBACK_ANSWER,
                "sources": [],
                "declined_promise": False,
                "demo_miss": True,
            }

        record = pipeline.answer_one(
            {"id": question_id or "CHAT", "question": question},
            self.backend,
            self.kb,
        )
        return {
            "status": record.status,
            "answer": record.answer,
            "sources": [
                {"id": article_id, "title": self.kb.title(article_id)}
                for article_id in record.article_ids
            ],
            "declined_promise": record.declined_promise,
        }

    def article(self, article_id: str) -> dict | None:
        article = self.kb.articles.get(article_id)
        if article is None:
            return None
        return {
            "id": article.id,
            "title": article.title,
            "updated": article.updated,
            "body": article.body,
            "outdated_by": self.kb.superseded.get(article_id),
        }

    def metadata(self) -> dict:
        return {
            "live": self.live,
            "articles": len(self.kb.usable()),
            "suggestions": [item["question"] for item in self.questions[:6]],
        }


def make_handler(service: BotService):
    class RequestHandler(SimpleHTTPRequestHandler):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=str(ROOT / "ui"), **kwargs)

        def send_json(self, payload: dict, status: int = 200) -> None:
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:
            path = urlsplit(self.path).path
            if path == "/api/meta":
                self.send_json(service.metadata())
            elif path == "/api/report":
                self.send_json(service.report)
            elif path.startswith("/api/article/"):
                article_id = unquote(path.removeprefix("/api/article/"))
                article = service.article(article_id)
                if article is None:
                    self.send_json({"error": "Article not found."}, 404)
                else:
                    self.send_json(article)
            elif path.startswith("/api/"):
                self.send_json({"error": "API route not found."}, 404)
            else:
                super().do_GET()

        def do_POST(self) -> None:
            if urlsplit(self.path).path != "/api/ask":
                self.send_json({"error": "API route not found."}, 404)
                return

            try:
                length = int(self.headers.get("Content-Length", "0"))
                if length <= 0 or length > 16_384:
                    raise ValueError("Request body must be between 1 and 16384 bytes.")
                payload = json.loads(self.rfile.read(length))
            except (ValueError, json.JSONDecodeError) as exc:
                self.send_json({"error": str(exc)}, 400)
                return

            question = payload.get("question") if isinstance(payload, dict) else None
            if not isinstance(question, str) or not question.strip() or len(question) > 500:
                self.send_json({"error": "Question must contain 1 to 500 characters."}, 400)
                return
            self.send_json(service.answer(question.strip()))

    return RequestHandler


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument(
        "--backend",
        choices=["auto", "anthropic", "replay"],
        default="auto",
        help="auto uses Anthropic when ANTHROPIC_API_KEY is set; otherwise replay",
    )
    parser.add_argument("--model", default=os.environ.get("HC_MODEL", "claude-sonnet-5-5"))
    args = parser.parse_args()

    backend_choice = args.backend
    if backend_choice == "auto":
        backend_choice = "anthropic" if os.environ.get("ANTHROPIC_API_KEY") else "replay"
    service = BotService(backend_choice, args.model)
    server = ThreadingHTTPServer((args.host, args.port), make_handler(service))
    print(f"Hearth Fibre Help is running at http://{args.host}:{args.port}")
    print(f"Backend: {service.backend.name}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping Hearth Fibre Help.")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
