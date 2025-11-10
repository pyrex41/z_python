"""Redis client for caching, rate limiting, and queuing."""

from redis.asyncio import Redis

from zapier_triggers_api.config import settings

# Global Redis client
redis: Redis = Redis.from_url(settings.redis_url, decode_responses=True)


async def get_redis() -> Redis:
    """Get Redis client for dependency injection."""
    return redis
