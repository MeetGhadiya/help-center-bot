"""Answer backends. Both return the same dict shape (the submit_answer tool input)."""
from __future__ import annotations

import json
import os
from pathlib import Path

from dotenv import load_dotenv

from .kb import KnowledgeBase
from .prompt import SUBMIT_TOOL, SYSTEM_PROMPT

load_dotenv(Path(__file__).resolve().parent.parent / ".env")


class AnthropicBackend:
    """Live backend: calls Claude with the full help centre in the (cached) system prompt."""

    name = "anthropic"
    can_retry = True

    def __init__(self, model: str, client=None):
        if client is None:
            import anthropic  # imported lazily so the replay backend works without the SDK

            client = anthropic.Anthropic(max_retries=4)
        self.client = client
        self.model = model

    def answer(self, qid: str, question: str, flags: list[str], kb: KnowledgeBase, feedback: list[str] | None = None) -> dict:
        user = f"<customer_question>\n{question}\n</customer_question>"
        if flags:
            user += f"\n\n<risk_flags>{', '.join(flags)}</risk_flags>"
        if feedback:
            user += (
                "\n\nYour previous draft was rejected by automatic checks: "
                + "; ".join(feedback)
                + ". Write a corrected answer, or use status not_covered if the articles cannot support one."
            )
        resp = self.client.messages.create(
            model=self.model,
            max_tokens=700,
            temperature=0,
            system=[
                {"type": "text", "text": SYSTEM_PROMPT},
                # The help centre is identical for every chat, so it is cached: ~90% cheaper input after the first call.
                {"type": "text", "text": kb.context_block(), "cache_control": {"type": "ephemeral"}},
            ],
            tools=[SUBMIT_TOOL],
            tool_choice={"type": "tool", "name": "submit_answer"},
            messages=[{"role": "user", "content": user}],
        )
        for block in resp.content:
            if block.type == "tool_use":
                return dict(block.input)
        raise RuntimeError("model did not call submit_answer")


class GeminiBackend:
    """Live backend: requests schema-constrained JSON from the Gemini API."""

    name = "gemini"
    can_retry = True

    def __init__(self, model: str, client=None):
        if client is None:
            from google import genai

            client = genai.Client()
        self.client = client
        self.model = model

    def answer(self, qid: str, question: str, flags: list[str], kb: KnowledgeBase, feedback: list[str] | None = None) -> dict:
        user = f"<customer_question>\n{question}\n</customer_question>"
        if flags:
            user += f"\n\n<risk_flags>{', '.join(flags)}</risk_flags>"
        if feedback:
            user += (
                "\n\nYour previous draft was rejected by automatic checks: "
                + "; ".join(feedback)
                + ". Write a corrected answer, or use status not_covered if the articles cannot support one."
            )

        schema = {
            "type": "object",
            "properties": {
                "status": {
                    "type": "string",
                    "enum": ["answered", "partial", "not_covered", "refused"],
                },
                "answer": {"type": "string"},
                "article_ids": {"type": "array", "items": {"type": "string"}},
                "calculations": {"type": "array", "items": {"type": "string"}},
                "declined_promise": {"type": "boolean"},
            },
            "required": ["status", "answer", "article_ids"],
        }
        response = self.client.models.generate_content(
            model=self.model,
            contents=user,
            config={
                "system_instruction": SYSTEM_PROMPT + "\n\n" + kb.context_block(),
                "temperature": 0,
                "response_mime_type": "application/json",
                "response_json_schema": schema,
            },
        )
        text = response.text
        if not text:
            raise RuntimeError("Gemini returned no structured answer")
        result = json.loads(text)
        if not isinstance(result, dict):
            raise ValueError("Gemini response must be a JSON object")
        return result


class ReplayBackend:
    """Offline backend: replays stored model outputs. Lets the whole pipeline (validation, CSV, report, tests)
    run without an API key. The stored outputs go through exactly the same validation as live ones."""

    name = "replay"
    can_retry = False

    def __init__(self, path: str | Path):
        self.outputs = json.loads(Path(path).read_text(encoding="utf-8"))

    def answer(self, qid: str, question: str, flags: list[str], kb: KnowledgeBase, feedback=None) -> dict:
        if qid not in self.outputs:
            raise KeyError(f"no stored output for {qid}; use a live API backend")
        return dict(self.outputs[qid])


def resolve_backend_choice(choice: str) -> str:
    if choice != "auto":
        return choice
    if os.environ.get("GEMINI_API_KEY"):
        return "gemini"
    if os.environ.get("ANTHROPIC_API_KEY"):
        return "anthropic"
    return "replay"


def create_backend(choice: str, model: str | None = None):
    choice = resolve_backend_choice(choice)
    if choice == "gemini":
        if not os.environ.get("GEMINI_API_KEY"):
            raise RuntimeError("Set GEMINI_API_KEY before starting the Gemini backend.")
        return GeminiBackend(model or os.environ.get("GEMINI_MODEL", "gemini-3.8-flash"))
    if choice == "anthropic":
        return AnthropicBackend(model or os.environ.get("HC_MODEL", "claude-sonnet-5-5"))
    if choice == "replay":
        return ReplayBackend(Path(__file__).parent.parent / "reference/model_outputs.json")
    raise ValueError(f"unsupported backend: {choice}")
