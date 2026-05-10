"""Semantic query cache using Redis and SHA-256 hashing.

Caches successful pipeline results to avoid redundant LLM API calls
for semantically similar repeated queries. Falls open when Redis is
unavailable so caching never blocks the application.
"""

import hashlib
import json
import logging
import os
from datetime import datetime, timezone
from typing import Optional

from dotenv import load_dotenv
from pydantic import BaseModel, Field

load_dotenv()

logger = logging.getLogger(__name__)


class CachedResult(BaseModel):
    """A cached pipeline result retrieved from Redis.

    Attributes:
        hit: Always True for a cache hit.
        cached_at: When the result was originally cached.
        served_from_cache: Always True.
        data: Serialised PipelineResult dict.
    """

    hit: bool = True
    cached_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    served_from_cache: bool = True
    data: dict


class QueryCache:
    """Redis-backed semantic query cache for NL2SQL results.

    Uses SHA-256 hashing of the normalised query + role as the cache key.
    Only caches successful results. Gracefully degrades when Redis is down.

    Attributes:
        ttl_seconds: Time-to-live for cached entries.
    """

    def __init__(
        self,
        redis_url: str | None = None,
        ttl_seconds: int | None = None,
    ) -> None:
        """Initialise the query cache.

        Args:
            redis_url: Redis connection URL. Defaults to REDIS_URL env var.
            ttl_seconds: Cache TTL. Defaults to CACHE_TTL_SECONDS env var (3600).
        """
        self.ttl_seconds = ttl_seconds or int(os.getenv("CACHE_TTL_SECONDS", "3600"))
        self._redis_url = redis_url or os.getenv("REDIS_URL", "redis://localhost:6379/0")
        self._client = self._connect()

    def _connect(self) -> Optional[object]:
        """Attempt to connect to Redis.

        Returns:
            Redis client if successful, None otherwise.
        """
        try:
            import redis
            client = redis.from_url(
                self._redis_url,
                decode_responses=True,
                socket_connect_timeout=2,
            )
            client.ping()
            logger.info("QueryCache connected to Redis.")
            return client
        except Exception as exc:  # noqa: BLE001
            logger.warning("QueryCache Redis unavailable — no-op mode. (%s)", exc)
            return None

    def _make_key(self, user_query: str, role: str) -> str:
        """Generate a deterministic SHA-256 cache key.

        Args:
            user_query: The user's query (will be normalised).
            role: The user's role (cache is role-scoped to prevent data leaks).

        Returns:
            A Redis key string in the form 'qcache:{role}:{sha256}'.
        """
        normalised = user_query.lower().strip()
        digest = hashlib.sha256(normalised.encode()).hexdigest()
        return f"qcache:{role}:{digest}"

    def get(self, user_query: str, role: str) -> Optional[CachedResult]:
        """Retrieve a cached result for the given query and role.

        Args:
            user_query: The natural language query.
            role: The user's role (cache is scoped per role).

        Returns:
            A CachedResult if found, else None.
        """
        if self._client is None:
            return None
        try:
            key = self._make_key(user_query, role)
            raw = self._client.get(key)
            if raw is None:
                logger.debug("Cache MISS for key: %s", key)
                return None
            logger.debug("Cache HIT for key: %s", key)
            data = json.loads(raw)
            return CachedResult(data=data)
        except Exception as exc:  # noqa: BLE001
            logger.debug("Cache get failed (non-fatal): %s", exc)
            return None

    def set(self, user_query: str, role: str, result_dict: dict) -> None:
        """Store a successful pipeline result in Redis.

        Only caches results where success=True.

        Args:
            user_query: The natural language query.
            role: The user's role.
            result_dict: Serialised PipelineResult dict.
        """
        if self._client is None:
            return
        if not result_dict.get("success", False):
            return  # never cache failures
        try:
            key = self._make_key(user_query, role)
            self._client.setex(key, self.ttl_seconds, json.dumps(result_dict, default=str))
            logger.debug("Cached result for key: %s (TTL=%ds)", key, self.ttl_seconds)
        except Exception as exc:  # noqa: BLE001
            logger.debug("Cache set failed (non-fatal): %s", exc)

    def invalidate_role(self, role: str) -> None:
        """Clear all cache entries for a given role.

        Useful when schema changes or data is refreshed for a role.

        Args:
            role: The role whose cache entries should be cleared.
        """
        if self._client is None:
            return
        try:
            pattern = f"qcache:{role}:*"
            keys = self._client.keys(pattern)
            if keys:
                self._client.delete(*keys)
                logger.info("Invalidated %d cache entries for role '%s'.", len(keys), role)
        except Exception as exc:  # noqa: BLE001
            logger.debug("Cache invalidation failed: %s", exc)
