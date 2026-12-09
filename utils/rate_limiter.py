import math
import threading
import time
from typing import Callable, Dict, Tuple

from fastapi import Request

from config.env import settings


class TokenBucketRateLimiter:
    """In-memory per-IP token bucket that adds 1 token every refill_seconds."""

    def __init__(
        self,
        capacity: int = 10,
        refill_seconds: float = 20.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.capacity = max(1, capacity)
        self.refill_seconds = max(0.1, refill_seconds)
        self._clock = clock
        self._lock = threading.Lock()
        # Maps client IP -> (current_tokens, last_refill_timestamp)
        self._buckets: Dict[str, Tuple[float, float]] = {}

    def allow_request(self, client_ip: str) -> Tuple[bool, int, int]:
        """Consume 1 token for client_ip. Returns (allowed, remaining_tokens, retry_after_sec)."""
        now = self._clock()
        with self._lock:
            tokens, last_refill = self._buckets.get(client_ip, (float(self.capacity), now))
            elapsed = max(0.0, now - last_refill)
            refilled = elapsed / self.refill_seconds
            tokens = min(float(self.capacity), tokens + refilled)

            if tokens + 1e-9 >= 1.0:
                tokens = max(0.0, tokens - 1.0)
                self._buckets[client_ip] = (tokens, now)
                return True, int(tokens + 1e-9), 0

            self._buckets[client_ip] = (tokens, now)
            retry_after = max(1, math.ceil(round((1.0 - tokens) * self.refill_seconds, 6)))
            return False, 0, retry_after


def get_client_ip(request: Request) -> str:
    """Extract client IP from X-Forwarded-For or the underlying connection."""
    forwarded_for = request.headers.get("x-forwarded-for")
    if forwarded_for:
        return forwarded_for.split(",")[0].strip()
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


rate_limiter = TokenBucketRateLimiter(
    capacity=settings.RATE_LIMIT_CAPACITY,
    refill_seconds=settings.RATE_LIMIT_REFILL_SECONDS,
)
