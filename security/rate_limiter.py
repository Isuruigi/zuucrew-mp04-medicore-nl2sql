"""Redis-backed token bucket rate limiter for the MediCore NL2SQL system.

Implements per-user per-minute and per-day limits. Fails open when Redis
is unavailable so the application never goes down due to missing cache.
"""

import logging
import os
import time
from datetime import datetime, timezone
from typing import Optional

from dotenv import load_dotenv
from pydantic import BaseModel

load_dotenv()

logger = logging.getLogger(__name__)


class RateLimitResult(BaseModel):
    """Result of a rate limit check.

    Attributes:
        allowed: True when the request is within limits.
        remaining_minute: Requests remaining in the current minute.
        remaining_day: Requests remaining today.
        reset_in_seconds: Seconds until the minute limit resets.
        reason: Human-readable reason if request was blocked.
    """

    allowed: bool
    remaining_minute: int
    remaining_day: int
    reset_in_seconds: int
    reason: Optional[str] = None


class RateLimiter:
    """Token bucket rate limiter using Redis for distributed state.

    Tracks queries per minute and per day per user. Uses Redis INCR + EXPIRE
    for atomic counter operations. Falls open (allows requests) when Redis
    is unreachable so the application remains available.

    Attributes:
        queries_per_minute: Maximum queries allowed per minute per user.
        queries_per_day: Maximum queries allowed per day per user.
    """

    def __init__(
        self,
        redis_url: str | None = None,
        queries_per_minute: int = 20,
        queries_per_day: int = 200,
    ) -> None:
        """Initialise the rate limiter.

        Args:
            redis_url: Redis connection URL. Defaults to REDIS_URL env var.
            queries_per_minute: Per-minute limit per user.
            queries_per_day: Per-day limit per user.
        """
        self.queries_per_minute = queries_per_minute or int(
            os.getenv("RATE_LIMIT_QUERIES_PER_MINUTE", "20")
        )
        self.queries_per_day = queries_per_day or int(
            os.getenv("RATE_LIMIT_QUERIES_PER_DAY", "200")
        )
        self._redis_url = redis_url or os.getenv("REDIS_URL", "redis://localhost:6379/0")
        self._client = self._connect()

    def _connect(self) -> Optional[object]:
        """Attempt to connect to Redis.

        Returns:
            Redis client if successful, None if Redis is unavailable.
        """
        try:
            import redis
            client = redis.from_url(self._redis_url, decode_responses=True, socket_connect_timeout=2)
            client.ping()
            logger.info("RateLimiter connected to Redis.")
            return client
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "Redis unavailable for rate limiting — failing open. (%s)", exc
            )
            return None

    def check_and_consume(self, user_id: str) -> RateLimitResult:
        """Check the rate limit and consume one token if within limits.

        Uses Redis INCR + EXPIRE to atomically increment counters and set TTLs.
        If Redis is unavailable, always returns allowed=True.

        Args:
            user_id: Unique user identifier for per-user tracking.

        Returns:
            RateLimitResult indicating whether the request is allowed.
        """
        if self._client is None:
            return RateLimitResult(
                allowed=True,
                remaining_minute=self.queries_per_minute,
                remaining_day=self.queries_per_day,
                reset_in_seconds=60,
            )

        try:
            now = datetime.now(timezone.utc)
            minute_ts = int(now.timestamp() // 60)
            date_str = now.strftime("%Y-%m-%d")

            minute_key = f"rl:minute:{user_id}:{minute_ts}"
            day_key = f"rl:day:{user_id}:{date_str}"

            pipe = self._client.pipeline()
            pipe.incr(minute_key)
            pipe.expire(minute_key, 60)
            pipe.incr(day_key)
            pipe.expire(day_key, 86400)
            results = pipe.execute()

            minute_count = int(results[0])
            day_count = int(results[2])

            # Calculate time until minute resets
            seconds_in_minute = int(now.timestamp()) % 60
            reset_in = 60 - seconds_in_minute

            if minute_count > self.queries_per_minute:
                return RateLimitResult(
                    allowed=False,
                    remaining_minute=0,
                    remaining_day=max(0, self.queries_per_day - day_count),
                    reset_in_seconds=reset_in,
                    reason=(
                        f"Minute limit reached ({self.queries_per_minute} queries/min). "
                        f"Please wait {reset_in} seconds."
                    ),
                )

            if day_count > self.queries_per_day:
                return RateLimitResult(
                    allowed=False,
                    remaining_minute=max(0, self.queries_per_minute - minute_count),
                    remaining_day=0,
                    reset_in_seconds=reset_in,
                    reason=(
                        f"Daily limit reached ({self.queries_per_day} queries/day). "
                        "Your limit resets at midnight UTC."
                    ),
                )

            return RateLimitResult(
                allowed=True,
                remaining_minute=max(0, self.queries_per_minute - minute_count),
                remaining_day=max(0, self.queries_per_day - day_count),
                reset_in_seconds=reset_in,
            )

        except Exception as exc:  # noqa: BLE001
            logger.warning("Rate limit check failed — failing open: %s", exc)
            return RateLimitResult(
                allowed=True,
                remaining_minute=self.queries_per_minute,
                remaining_day=self.queries_per_day,
                reset_in_seconds=60,
            )
