from __future__ import annotations

import asyncio
import logging
import ssl
from collections.abc import Awaitable, Callable
from typing import TypeVar

import httpx

try:
    import httpx2  # type: ignore[import-untyped]

    _HTTPX2_TRANSPORT_ERROR: tuple[type[BaseException], ...] = (httpx2.TransportError,)
except ImportError:  # pragma: no cover - optional dependency
    _HTTPX2_TRANSPORT_ERROR = ()

logger = logging.getLogger(__name__)

T = TypeVar("T")

_TRANSIENT_MESSAGE_TOKENS = (
    "bad record mac",
    "sslv3_alert_bad_record_mac",
    "unexpected eof while reading",
    "eof occurred in violation of protocol",
    "connection reset by peer",
    "broken pipe",
    "server disconnected",
    "remoteprotocolerror",
    "readerror",
    "writeerror",
    "connecterror",
    "timed out",
)

_NON_RETRYABLE_TOKENS = (
    "400",
    "401",
    "403",
    "404",
    "429",
    "api key not valid",
    "invalid api key",
    "permission_denied",
    "unauthenticated",
    "rate limit",
    "quota",
    "resource_exhausted",
)


def is_transient_transport_error(exc: BaseException) -> bool:
    """Return True for transient TLS/socket/network errors safe to retry."""
    seen: set[int] = set()
    current: BaseException | None = exc

    while current is not None and id(current) not in seen:
        seen.add(id(current))
        msg_lower = str(current).lower()
        if any(token in msg_lower for token in _NON_RETRYABLE_TOKENS):
            return False

        if isinstance(
            current,
            (
                ssl.SSLError,
                ConnectionError,
                TimeoutError,
                httpx.TransportError,
                *_HTTPX2_TRANSPORT_ERROR,
            ),
        ):
            return True

        if any(token in msg_lower for token in _TRANSIENT_MESSAGE_TOKENS):
            return True

        current = current.__cause__ or current.__context__

    return False


async def retry_transient_async(
    operation: Callable[[], Awaitable[T]],
    *,
    attempts: int = 3,
    base_delay: float = 0.75,
    label: str = "provider",
) -> T:
    """Execute an async provider call, retrying transient TLS/transport failures."""
    max_attempts = max(1, attempts)
    for attempt in range(max_attempts):
        try:
            return await operation()
        except Exception as exc:
            if attempt >= max_attempts - 1 or not is_transient_transport_error(exc):
                raise
            delay = base_delay * (2**attempt)
            logger.warning(
                "Transient %s transport/TLS error (attempt %s/%s); "
                "retrying in %.2fs: %s",
                label,
                attempt + 1,
                max_attempts,
                delay,
                exc,
            )
            await asyncio.sleep(delay)

    raise AssertionError("Unreachable retry loop termination")  # pragma: no cover
