"""FakeShield Backend — Redis Cache Service."""

import json
import logging
from typing import Optional

import redis.asyncio as redis

from app.config import get_settings

logger = logging.getLogger(__name__)

# Module-level connection pool
_redis_pool: Optional[redis.Redis] = None


async def init_redis() -> redis.Redis:
    """Initialize the async Redis connection pool."""
    global _redis_pool
    settings = get_settings()
    _redis_pool = redis.from_url(
        settings.redis_url,
        encoding="utf-8",
        decode_responses=True,
    )
    # Test connectivity
    await _redis_pool.ping()
    logger.info("Redis connected: %s", settings.redis_url)
    return _redis_pool


async def close_redis() -> None:
    """Gracefully close the Redis connection pool."""
    global _redis_pool
    if _redis_pool:
        await _redis_pool.aclose()
        _redis_pool = None
        logger.info("Redis connection closed.")


def get_redis() -> redis.Redis:
    """Return the active Redis client. Raises if not initialized."""
    if _redis_pool is None:
        raise RuntimeError("Redis not initialized. Call init_redis() first.")
    return _redis_pool


async def get_cached(content_hash: str) -> Optional[dict]:
    """Look up a cached verification result by content hash.

    Returns parsed JSON dict if found, None on miss.
    """
    try:
        r = get_redis()
        key = f"fakeshield:result:{content_hash}"
        raw = await r.get(key)
        if raw:
            logger.debug("Cache HIT: %s", content_hash)
            return json.loads(raw)
        logger.debug("Cache MISS: %s", content_hash)
        return None
    except Exception as e:
        logger.warning("Redis GET error (non-fatal): %s", e)
        return None


async def set_cached(content_hash: str, result: dict) -> None:
    """Store a verification result in Redis with TTL.

    Args:
        content_hash: The MD5/pHash key.
        result: The verification result dict to cache.
    """
    try:
        settings = get_settings()
        r = get_redis()
        key = f"fakeshield:result:{content_hash}"
        await r.set(key, json.dumps(result), ex=settings.cache_ttl_seconds)
        logger.debug("Cache SET: %s (TTL=%ds)", content_hash, settings.cache_ttl_seconds)
    except Exception as e:
        logger.warning("Redis SET error (non-fatal): %s", e)


async def is_redis_healthy() -> bool:
    """Check if Redis is reachable."""
    try:
        r = get_redis()
        await r.ping()
        return True
    except Exception:
        return False
