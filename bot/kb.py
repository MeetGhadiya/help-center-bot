"""Loads the help centre articles and decides which ones the bot may use."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Article:
    id: str
    title: str
    updated: str  # ISO date, so string order == date order
    body: str

    def render(self) -> str:
        return (
            f'<article id="{self.id}" last_updated="{self.updated}">\n'
            f"# {self.title}\n{self.body.strip()}\n</article>"
        )


def parse_article(text: str) -> Article:
    title = re.search(r"^#\s+(.+)$", text, re.M).group(1).strip()
    art_id = re.search(r"^Article:\s*(A\d+)", text, re.M).group(1)
    updated = re.search(r"^Last updated:\s*(\d{4}-\d{2}-\d{2})", text, re.M).group(1)
    body = re.split(r"^Last updated:.*$", text, maxsplit=1, flags=re.M)[1]
    return Article(art_id, title, updated, body.strip())


class KnowledgeBase:
    def __init__(self, articles_dir: str | Path, superseded_path: str | Path | None = None):
        self.articles: dict[str, Article] = {}
        for path in sorted(Path(articles_dir).glob("A*.md")):
            art = parse_article(path.read_text(encoding="utf-8"))
            self.articles[art.id] = art
        self.superseded: dict[str, str] = {}
        if superseded_path and Path(superseded_path).exists():
            raw = json.loads(Path(superseded_path).read_text(encoding="utf-8"))
            self.superseded = {k: v for k, v in raw.items() if k.startswith("A")}

    def usable(self) -> list[Article]:
        """Articles the bot may cite: everything that has not been replaced."""
        return [a for i, a in self.articles.items() if i not in self.superseded]

    def is_usable(self, art_id: str) -> bool:
        return art_id in self.articles and art_id not in self.superseded

    def context_block(self) -> str:
        """The whole help centre as one block. 40 short articles fit easily in one prompt,
        so no retrieval step (and no retrieval error) is needed at this size."""
        return "HELP CENTRE ARTICLES\n\n" + "\n\n".join(a.render() for a in self.usable())

    def title(self, art_id: str) -> str:
        return self.articles[art_id].title

    def text_of(self, ids: list[str]) -> str:
        return "\n".join(f"{self.articles[i].title}\n{self.articles[i].body}" for i in ids if i in self.articles)
