import asyncio
import hashlib
import time
import uuid
from typing import Protocol


class RedisEvalClient(Protocol):
    async def eval(self, script: str, numkeys: int, *keys_and_args: str | int) -> int: ...


SLIDING_WINDOW_SCRIPT = """
local key = KEYS[1]
local now = tonumber(ARGV[1])
local window = tonumber(ARGV[2])
local limit = tonumber(ARGV[3])
local member = ARGV[4]
redis.call('ZREMRANGEBYSCORE', key, '-inf', now - window)
local count = redis.call('ZCARD', key)
if count < limit then
  redis.call('ZADD', key, now, member)
  redis.call('PEXPIRE', key, window)
  return 0
end
local oldest = redis.call('ZRANGE', key, 0, 0, 'WITHSCORES')
return math.max(1, tonumber(oldest[2]) + window - now)
"""


class RedisSlidingWindowLimiter:
    """Distributed rolling-window limit; raw API keys never become Redis key names."""

    def __init__(
        self,
        redis: RedisEvalClient,
        *,
        limit: int = 30,
        window_seconds: int = 60,
        namespace: str = "ndr:tms:rate:",
        sleep=asyncio.sleep,
        now_ms=lambda: int(time.time() * 1000),
    ) -> None:
        if limit < 1 or window_seconds < 1:
            raise ValueError("limit and window_seconds must be positive")
        self.redis = redis
        self.limit = limit
        self.window_ms = window_seconds * 1000
        self.namespace = namespace
        self.sleep = sleep
        self.now_ms = now_ms

    async def acquire(self, credential_fingerprint: str) -> None:
        if not credential_fingerprint:
            raise ValueError("credential fingerprint is required")
        digest = hashlib.sha256(credential_fingerprint.encode("utf-8")).hexdigest()
        key = f"{self.namespace}{digest}"
        while True:
            now = self.now_ms()
            wait_ms = await self.redis.eval(
                SLIDING_WINDOW_SCRIPT,
                1,
                key,
                now,
                self.window_ms,
                self.limit,
                f"{now}:{uuid.uuid4().hex}",
            )
            if int(wait_ms) <= 0:
                return
            await self.sleep(int(wait_ms) / 1000)
