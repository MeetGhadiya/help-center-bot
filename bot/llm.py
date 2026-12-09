"""Answer backends. Both return the same dict shape (the submit_answer tool input)."""
from __future__ import annotations

import json
from pathlib import Path

from .kb import KnowledgeBase
from .prompt import SUBMIT_TOOL, SYSTEM_PROMPT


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


class ReplayBackend:
    """Offline backend: replays stored model outputs. Lets the whole pipeline (validation, CSV, report, tests)
    run without an API key. The stored outputs go through exactly the same validation as live ones."""

    name = "replay"
    can_retry = False

    def __init__(self, path: str | Path):
        self.outputs = json.loads(Path(path).read_text(encoding="utf-8"))

    def answer(self, qid: str, question: str, flags: list[str], kb: KnowledgeBase, feedback=None) -> dict:
        if qid not in self.outputs:
            raise KeyError(f"no stored output for {qid}; run with --backend anthropic")
        return dict(self.outputs[qid])
