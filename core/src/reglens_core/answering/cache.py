"""Answer cache: the cheapest way to stay inside free LLM limits.

The key is everything the LLM sees: the normalised question, the as-of date, the filters, the
exact retrieved chunk IDs (in order) and the prompt version. Same key => the LLM would get the
same input, so we reuse its validated answer instead of calling it again.

No manual invalidation is needed: re-parsing or re-embedding a document creates new chunk IDs,
an amendment changes which paragraphs are in force, and a prompt change bumps PROMPT_VERSION.
Each of those produces a different key. Entries also expire after ANSWER_CACHE_DAYS.

Only "answered" and LLM "not_covered" results are cached. Refusals caused by quota or
validation failures are not: the next try may succeed.
"""

import hashlib
import json
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import delete, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, sessionmaker

from reglens_core.db.models import AnswerCache


def normalise_question(q: str) -> str:
    return " ".join(q.lower().split()).rstrip("?.! ")


def cache_key(
    question: str,
    as_of: str,
    filters: dict[str, Any],
    chunk_ids: list[int],
    prompt_version: str,
) -> str:
    payload = json.dumps(
        {"q": normalise_question(question), "as_of": as_of, "filters": filters,
         "chunks": chunk_ids, "prompt": prompt_version},
        sort_keys=True,
    )  # fmt: skip
    return hashlib.sha256(payload.encode()).hexdigest()


@dataclass
class CachedAnswer:
    result: dict[str, Any]
    provider: str | None
    model: str | None


class DbAnswerCache:
    def __init__(self, factory: sessionmaker[Session], max_age_days: int = 30) -> None:
        self.factory = factory
        self.max_age = timedelta(days=max_age_days)

    def get(self, key: str) -> CachedAnswer | None:
        cutoff = datetime.now(UTC) - self.max_age
        with self.factory.begin() as s:
            row = s.scalar(
                select(AnswerCache).where(AnswerCache.key == key, AnswerCache.created_at >= cutoff)
            )
            if row is None:
                return None
            s.execute(update(AnswerCache).where(AnswerCache.key == key)
                      .values(hits=AnswerCache.hits + 1))  # fmt: skip
            return CachedAnswer(row.result, row.provider, row.model)

    def put(self, key: str, result: dict[str, Any], provider: str | None,
            model: str | None) -> None:  # fmt: skip
        stmt = insert(AnswerCache).values(key=key, result=result, provider=provider, model=model)
        stmt = stmt.on_conflict_do_update(
            index_elements=["key"],
            set_={"result": stmt.excluded.result, "provider": stmt.excluded.provider,
                  "model": stmt.excluded.model, "created_at": datetime.now(UTC), "hits": 0},
        )  # fmt: skip
        with self.factory.begin() as s:
            s.execute(stmt)

    def prune(self) -> int:
        with self.factory.begin() as s:
            cutoff = datetime.now(UTC) - self.max_age
            return s.execute(delete(AnswerCache).where(AnswerCache.created_at < cutoff)).rowcount


class MemoryAnswerCache:
    def __init__(self) -> None:
        self.data: dict[str, CachedAnswer] = {}

    def get(self, key: str) -> CachedAnswer | None:
        return self.data.get(key)

    def put(self, key: str, result: dict[str, Any], provider: str | None,
            model: str | None) -> None:  # fmt: skip
        self.data[key] = CachedAnswer(result, provider, model)
