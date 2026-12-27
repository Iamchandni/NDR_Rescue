import asyncio
import random
from collections.abc import Awaitable, Callable, Mapping
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import urlsplit

import httpx

from ndr_rescue.tms.rate_limit import InMemorySlidingWindowLimiter, RedisSlidingWindowLimiter

SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
TRANSIENT_STATUSES = {408, 429}


class TmsHttpError(RuntimeError):
    def __init__(self, status_code: int) -> None:
        self.status_code = status_code
        super().__init__(f"TMS request failed with HTTP status {status_code}")


class TmsTransportError(RuntimeError):
    pass


class TmsUncertainWriteError(RuntimeError):
    """The server may have applied a write; reconcile the ledger before another action."""

    def __init__(self) -> None:
        super().__init__("TMS write outcome is uncertain; reconcile before any new write")


def retry_after_seconds(value: str | None, now: datetime | None = None) -> float | None:
    if value is None:
        return None
    try:
        return max(0.0, float(value.strip()))
    except ValueError:
        try:
            when = parsedate_to_datetime(value)
        except (TypeError, ValueError, OverflowError):
            return None
        if when.tzinfo is None:
            when = when.replace(tzinfo=timezone.utc)
        current = now or datetime.now(timezone.utc)
        return max(0.0, (when - current).total_seconds())


class TmsTransport:
    """Generic transport only. It intentionally defines no TMS paths or payloads."""

    def __init__(
        self,
        client: httpx.AsyncClient,
        limiter: RedisSlidingWindowLimiter | InMemorySlidingWindowLimiter,
        credential_fingerprint: str,
        *,
        max_attempts: int = 4,
        base_delay_seconds: float = 0.5,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        jitter: Callable[[float, float], float] = random.uniform,
    ) -> None:
        if max_attempts < 1:
            raise ValueError("max_attempts must be at least one")
        self.client = client
        self.limiter = limiter
        self.credential_fingerprint = credential_fingerprint
        self.max_attempts = max_attempts
        self.base_delay_seconds = base_delay_seconds
        self.sleep = sleep
        self.jitter = jitter

    async def request(
        self,
        method: str,
        path: str,
        *,
        headers: Mapping[str, str] | None = None,
        params: Mapping[str, str | int] | None = None,
        json: object = None,
        priority: str = "conversation",
    ) -> httpx.Response:
        verb = method.upper()
        parsed_path = urlsplit(path)
        if parsed_path.scheme or parsed_path.netloc or not path.startswith("/") or path.startswith("//"):
            raise ValueError("TMS transport accepts relative API paths only")
        request_headers = dict(headers or {})
        has_idempotency_key = any(
            key.lower() == "idempotency-key" and value.strip()
            for key, value in request_headers.items()
        )
        is_write = verb not in SAFE_METHODS
        may_retry = not is_write or has_idempotency_key
        attempts = self.max_attempts if may_retry else 1

        for attempt in range(attempts):
            await self.limiter.acquire(self.credential_fingerprint, priority=priority)
            try:
                response = await self.client.request(
                    verb, path, headers=request_headers, params=params, json=json
                )
            except (httpx.TimeoutException, httpx.NetworkError) as exc:
                if is_write and not has_idempotency_key:
                    raise TmsUncertainWriteError() from exc
                if attempt + 1 >= attempts:
                    if is_write:
                        raise TmsUncertainWriteError() from exc
                    raise TmsTransportError("TMS read failed after retry attempts") from exc
                await self._backoff(attempt)
                continue

            transient = response.status_code in TRANSIENT_STATUSES or 500 <= response.status_code < 600
            if transient:
                if is_write and not has_idempotency_key:
                    raise TmsUncertainWriteError()
                if attempt + 1 >= attempts:
                    if is_write:
                        raise TmsUncertainWriteError()
                    raise TmsHttpError(response.status_code)
                delay = retry_after_seconds(response.headers.get("Retry-After"))
                await self.sleep(delay if delay is not None else self._backoff_delay(attempt))
                continue

            if response.is_error:
                raise TmsHttpError(response.status_code)
            return response

        raise TmsTransportError("TMS request ended without a response")

    async def _backoff(self, attempt: int) -> None:
        await self.sleep(self._backoff_delay(attempt))

    def _backoff_delay(self, attempt: int) -> float:
        ceiling = self.base_delay_seconds * (2**attempt)
        return self.jitter(0.0, ceiling)
