"""How-to answers about RegLens itself ("how do I subscribe?"), for the Slack command.

The text and patterns live in guide.json, an exact copy of web/src/lib/guide.json that the
chat and ask box use (a test keeps them in step). Fixed text: never searched, never an LLM.
"""

import json
import re
from functools import cache
from pathlib import Path
from typing import Any


@cache
def _guide() -> tuple[re.Pattern[str], list[tuple[re.Pattern[str], dict[str, Any]]]]:
    data = json.loads((Path(__file__).parent / "guide.json").read_text(encoding="utf-8"))
    topics = [(re.compile(t["pattern"], re.I), t) for t in data["topics"]]
    return re.compile(data["intent"], re.I), topics


def find(question: str) -> dict[str, Any] | None:
    """The guide topic a question about using RegLens asks for, or None for anything else
    (including questions about RBI rules, which go to the answer pipeline)."""
    q = " ".join(question.split())
    intent, topics = _guide()
    if not intent.search(q):
        return None
    return next((t for p, t in topics if p.search(q)), None)


def as_text(topic: dict[str, Any], site: str) -> str:
    """Slack mrkdwn: the answer, then each link as <url|label>."""
    links = "\n".join(f"<{site}{href}|{label}>" for label, href in topic["links"])
    return f"*{topic['title']}*\n{topic['answer']}\n{links}"
