"""Чорний список токенів і відкликаних сесій у Redis."""

import time

from redis.asyncio import Redis

from app.core.config import settings

async def blacklist_jti(redis: Redis, jti: str, exp_ts: int) -> None:
    ttl = exp_ts - int(time.time())
    if ttl > 0:
        await redis.set(f"bl:jti:{jti}", "1", ex=ttl)

async def revoke_session_marker(redis: Redis, session_id: str) -> None:
    await redis.set(f"bl:sid:{session_id}", "1", ex=settings.access_token_ttl_minutes * 60 + 60)

async def is_revoked(redis: Redis, jti: str, session_id: str | None) -> bool:
    keys = [f"bl:jti:{jti}"]
    if session_id:
        keys.append(f"bl:sid:{session_id}")
    return await redis.exists(*keys) > 0
