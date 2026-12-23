"""Small process-local sliding-window limits for the Phase 3 exercise.

This deliberately uses memory so the policy is easy to inspect. It is not a
distributed limiter: workers and restarts have independent/empty counters.
"""
from collections import defaultdict, deque
from threading import Lock
from time import monotonic


class InMemoryRateLimiter:
    def __init__(self):
        self._events = defaultdict(deque)
        self._lock = Lock()

    def check(self, key: str, limit: int, window_seconds: int):
        """Record one attempt or return seconds until the oldest event expires."""
        now = monotonic()
        cutoff = now - window_seconds
        with self._lock:
            events = self._events[key]
            while events and events[0] <= cutoff:
                events.popleft()
            if len(events) >= limit:
                return max(1, int(window_seconds - (now - events[0]) + 0.999))
            events.append(now)
            return 0

    def clear(self):
        """Clear counters, primarily to isolate tests."""
        with self._lock:
            self._events.clear()


limiter = InMemoryRateLimiter()
