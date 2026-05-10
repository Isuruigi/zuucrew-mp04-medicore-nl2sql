"""Integration tests for Redis-backed RateLimiter.

Requires a running Redis instance. Skips gracefully when Redis is unavailable.
Run with: pytest tests/test_rate_limiter.py -v
"""

import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))

from security.rate_limiter import RateLimiter

REDIS_URL = "redis://localhost:6379/0"


def _redis_available() -> bool:
    """Check if Redis is reachable for tests."""
    try:
        import redis
        r = redis.from_url(REDIS_URL, socket_connect_timeout=1)
        r.ping()
        return True
    except Exception:  # noqa: BLE001
        return False


requires_redis = pytest.mark.skipif(
    not _redis_available(),
    reason="Redis not available — skipping rate limiter integration tests",
)


@pytest.fixture
def limiter() -> RateLimiter:
    """Provide a RateLimiter with low limits for fast testing."""
    return RateLimiter(redis_url=REDIS_URL, queries_per_minute=5, queries_per_day=100)


@requires_redis
def test_allows_requests_under_limit(limiter: RateLimiter) -> None:
    """First request must be allowed."""
    import uuid
    user_id = f"test-user-{uuid.uuid4()}"
    result = limiter.check_and_consume(user_id)
    assert result.allowed
    assert result.remaining_minute > 0


@requires_redis
def test_blocks_after_minute_limit_exceeded(limiter: RateLimiter) -> None:
    """After exceeding per-minute limit, requests must be blocked."""
    import uuid
    user_id = f"test-user-{uuid.uuid4()}"
    # Consume all 5 allowed requests
    for _ in range(5):
        limiter.check_and_consume(user_id)
    # 6th request must be blocked
    result = limiter.check_and_consume(user_id)
    assert not result.allowed
    assert result.remaining_minute == 0
    assert result.reason is not None


@requires_redis
def test_different_users_have_independent_limits(limiter: RateLimiter) -> None:
    """Two different users must have completely independent counters."""
    import uuid
    user_a = f"test-user-a-{uuid.uuid4()}"
    user_b = f"test-user-b-{uuid.uuid4()}"
    # Exhaust user_a
    for _ in range(5):
        limiter.check_and_consume(user_a)
    blocked = limiter.check_and_consume(user_a)
    allowed = limiter.check_and_consume(user_b)
    assert not blocked.allowed
    assert allowed.allowed


def test_fails_open_when_redis_unavailable() -> None:
    """Rate limiter must allow requests when Redis is down (fail open)."""
    unreachable_limiter = RateLimiter(
        redis_url="redis://localhost:9999/0",  # guaranteed bad URL
        queries_per_minute=1,
        queries_per_day=1,
    )
    result = unreachable_limiter.check_and_consume("any-user")
    assert result.allowed  # must not block when Redis is down
