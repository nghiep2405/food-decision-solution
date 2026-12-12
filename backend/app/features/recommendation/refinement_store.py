"""In-process store for asynchronous AI refinements (FINAL-05 v3).

The deterministic ranking is returned to the client immediately; the AI re-rank runs in a small
thread pool and the client polls ``GET /recommendations/refinements/{id}``. Results expire after
``ttl_seconds``. This is a single-process MVP store (no Redis); a restart drops pending refinements,
which the client treats like ``failed`` (the deterministic result stays on screen).
"""

from __future__ import annotations

import threading
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Callable


class RefinementStore:
    def __init__(self, *, max_workers: int = 2, ttl_seconds: float = 600.0, max_entries: int = 500) -> None:
        self._pool = ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="ai-refine")
        self._lock = threading.Lock()
        self._entries: dict[str, tuple[float, Any]] = {}
        self._ttl = ttl_seconds
        self._max = max_entries

    def submit(self, refinement_id: str, job: Callable[[], Any]) -> None:
        with self._lock:
            self._evict()
            self._entries[refinement_id] = (time.monotonic(), None)

        def run() -> None:
            try:
                result = job()
            except Exception as exc:  # noqa: BLE001 - never crash the worker
                result = {"status": "failed", "fallbackReason": f"{type(exc).__name__}: {exc}"[:300]}
            with self._lock:
                self._entries[refinement_id] = (time.monotonic(), result)

        self._pool.submit(run)

    def get(self, refinement_id: str) -> tuple[bool, Any]:
        """Return (known, result_or_None_if_pending)."""

        with self._lock:
            self._evict()
            entry = self._entries.get(refinement_id)
        if entry is None:
            return False, None
        return True, entry[1]

    def _evict(self) -> None:
        now = time.monotonic()
        for key in [k for k, (ts, _) in self._entries.items() if now - ts > self._ttl]:
            self._entries.pop(key, None)
        while len(self._entries) > self._max:
            self._entries.pop(next(iter(self._entries)))


DEFAULT_REFINEMENT_STORE = RefinementStore()
