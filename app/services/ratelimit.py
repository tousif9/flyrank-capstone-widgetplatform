"""Token-bucket rate limiting, in memory.

Each key has a bucket of `burst` tokens that refills at `per_min` tokens a minute. A request takes
one token; an empty bucket means 429 with Retry-After. Bursts are absorbed, floods are capped,
and a normal visitor gets through again a few seconds later.

Limitation (named in the README): buckets live in this process. With several API instances
they would move to Redis.
"""
import math
import threading
import time


class RateLimiter:
    def __init__(self, clock=time.monotonic):
        self._clock = clock
        self._lock = threading.Lock()
        self._buckets: dict[str, tuple[float, float]] = {}  # key -> (tokens, last refill time)

    def hit(self, key: str, burst: int, per_min: float) -> float:
        """Take a token. Returns 0 if allowed, otherwise the seconds until one is available."""
        rate = per_min / 60.0
        with self._lock:
            now = self._clock()
            tokens, last = self._buckets.get(key, (float(burst), now))
            tokens = min(float(burst), tokens + (now - last) * rate)
            if tokens >= 1:
                self._buckets[key] = (tokens - 1, now)
                self._prune(now, burst, rate)
                return 0.0
            self._buckets[key] = (tokens, now)
            return (1 - tokens) / rate if rate > 0 else math.inf

    def _prune(self, now: float, burst: int, rate: float) -> None:
        # Keep memory bounded when many IPs pass through: drop buckets that are full again.
        if len(self._buckets) < 10_000 or rate <= 0:
            return
        full_after = burst / rate
        self._buckets = {k: v for k, v in self._buckets.items() if now - v[1] < full_after}

    def reset(self) -> None:
        with self._lock:
            self._buckets.clear()


limiter = RateLimiter()
