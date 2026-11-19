"""Tiny in-process sliding-window limiter for the open endpoints (generation, sign-in).

One API container in the MVP (SSOT §11), so memory is enough; with several replicas this moves
to Redis together with Celery.
"""

import threading
import time
from collections import defaultdict, deque

from fastapi import HTTPException, Request


class SlidingWindow:
    def __init__(self) -> None:
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def allow(self, key: str, limit: int, window_s: float = 60.0) -> bool:
        now = time.monotonic()
        with self._lock:
            hits = self._hits[key]
            while hits and now - hits[0] > window_s:
                hits.popleft()
            if len(hits) >= limit:
                return False
            hits.append(now)
            return True

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


limiter = SlidingWindow()


def client_ip(request: Request) -> str:
    # uvicorn runs with --proxy-headers behind Caddy, so request.client is the real address.
    return request.client.host if request.client else "unknown"


def check_rate(request: Request, bucket: str, limit: int) -> None:
    if not limiter.allow(f"{bucket}:{client_ip(request)}", limit):
        raise HTTPException(status_code=429, detail="Too many requests, try again in a minute")
