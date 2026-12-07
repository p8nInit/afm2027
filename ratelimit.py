"""A tiny in-memory rate limiter shared by every visitor of the app."""
import threading
import time
from collections import defaultdict


class RateLimiter:
    """At most `limit` uses of a key within `window` seconds."""

    def __init__(self):
        self._hits = defaultdict(list)
        self._lock = threading.Lock()

    def allow(self, key, limit, window=3600, now=None):
        """True (and counted) when the key is still under its limit."""
        now = time.time() if now is None else now
        with self._lock:
            hits = [t for t in self._hits[key] if now - t < window]
            allowed = len(hits) < limit
            if allowed:
                hits.append(now)
            self._hits[key] = hits
            return allowed

    def count(self, key, window=3600, now=None):
        """How many times the key was recorded in the window."""
        now = time.time() if now is None else now
        with self._lock:
            return len([t for t in self._hits[key] if now - t < window])

    def record(self, key, now=None):
        with self._lock:
            self._hits[key].append(time.time() if now is None else now)
