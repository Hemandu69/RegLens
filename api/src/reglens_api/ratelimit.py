"""A small in-memory sliding-window limiter for /ask (the only endpoint that spends free LLM
quota per call). One API process runs on the free plan, so memory is enough; a restart
forgets the counts, which only ever errs towards letting people in."""

import threading
import time
from collections import defaultdict, deque

WINDOW_S = 3600.0


class Limiter:
    def __init__(self) -> None:
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def allow(self, key: str, limit: int, now: float | None = None) -> bool:
        """Count one hit for key unless it already has `limit` in the last hour."""
        if limit <= 0:
            return True
        t = time.monotonic() if now is None else now
        with self._lock:
            q = self._hits[key]
            while q and q[0] <= t - WINDOW_S:
                q.popleft()
            if len(q) >= limit:
                return False
            q.append(t)
            if len(self._hits) > 50_000:  # forget idle keys so memory stays small
                for k in [k for k, v in self._hits.items() if not v]:
                    del self._hits[k]
            return True

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


ask_limiter = Limiter()
