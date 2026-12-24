"""Shared async access to Fandom's page API with cooperative 429 backoff."""

import asyncio
import json
import logging
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any
from urllib.parse import quote

import aiohttp
from aiolimiter import AsyncLimiter

from noplp.exceptions import ScrapperGetPageError

API_PAGE_ENDPOINT = "https://n-oubliez-pas-les-paroles.fandom.com/fr/rest.php/v1/page/"
WIKI_REQUESTS_PER_SECOND = 90
WIKI_REQUEST_PERIOD_SECONDS = 60
MAX_REQUEST_PERIOD_SECONDS = 240
RECOVERY_SUCCESS_COUNT = 10
MAX_ATTEMPTS = 3
BACKOFF_BASE_SECONDS = 5
MAX_BACKOFF_SECONDS = 300
RETRYABLE_STATUSES = frozenset({429, 500, 502, 503, 504})
ERROR_BODY_PREVIEW_LENGTH = 200


class WikiRateLimiter(AsyncLimiter):
    """Shared limiter that pauses every caller when the upstream rate limits us.

    Cloudflare can reject requests with HTTP 429 before the wiki API sees them.
    A local token bucket alone is not enough: all concurrent scrapers must share
    the same cooldown and slow down together instead of retrying independently.
    """

    def __init__(
        self,
        max_rate: float = WIKI_REQUESTS_PER_SECOND,
        time_period: float = WIKI_REQUEST_PERIOD_SECONDS,
    ) -> None:
        super().__init__(max_rate, time_period)
        self._base_time_period = time_period
        self._cooldown_until = 0.0
        self._consecutive_successes = 0

    async def acquire(self, amount: float = 1) -> None:
        """Wait for any shared cooldown before taking capacity from the bucket."""
        loop = asyncio.get_running_loop()
        while True:
            if (remaining := self._cooldown_until - loop.time()) > 0:
                await asyncio.sleep(remaining)
                continue
            await super().acquire(amount)
            # Another task may have hit a 429 while we waited for capacity.
            if self._cooldown_until <= loop.time():
                return

    def pause(self, seconds: float) -> None:
        """Apply a shared cooldown and reduce the request rate up to the floor."""
        try:
            now = asyncio.get_running_loop().time()
        except RuntimeError:
            now = 0.0
        self._cooldown_until = max(self._cooldown_until, now + seconds)
        self.time_period = min(self.time_period * 2, MAX_REQUEST_PERIOD_SECONDS)
        self._rate_per_sec = self.max_rate / self.time_period
        self._consecutive_successes = 0

    def record_success(self) -> None:
        """Gradually restore the base request rate after sustained successes."""
        if self.time_period <= self._base_time_period:
            return
        self._consecutive_successes += 1
        if self._consecutive_successes < RECOVERY_SUCCESS_COUNT:
            return
        self.time_period = max(self._base_time_period, self.time_period / 2)
        self._rate_per_sec = self.max_rate / self.time_period
        self._consecutive_successes = 0


def create_wiki_rate_limiter() -> WikiRateLimiter:
    """Create the shared conservative rate limiter for Fandom API requests."""
    return WikiRateLimiter(WIKI_REQUESTS_PER_SECOND, WIKI_REQUEST_PERIOD_SECONDS)


def parse_retry_after(header: str | None) -> float | None:
    """Parse a Retry-After header as delay in seconds, if valid."""
    if not header:
        return None
    value = header.strip()
    try:
        return max(0.0, float(value))
    except ValueError:
        pass
    try:
        retry_at = parsedate_to_datetime(value)
    except (TypeError, ValueError, IndexError):
        return None
    if retry_at.tzinfo is None:
        retry_at = retry_at.replace(tzinfo=timezone.utc)
    return max(0.0, (retry_at - datetime.now(timezone.utc)).total_seconds())


def get_retry_delay(headers: Any, attempt: int) -> float:
    """Choose the wait before the next attempt, honoring Retry-After if present."""
    if (retry_after := parse_retry_after(headers.get("Retry-After"))) is not None:
        return min(retry_after, MAX_BACKOFF_SECONDS)
    return min(BACKOFF_BASE_SECONDS * 2 ** (attempt - 1), MAX_BACKOFF_SECONDS)


def is_cloudflare_response(headers: Any) -> bool:
    """Report whether the response appears to come from Cloudflare's edge."""
    return (
        "cf-ray" in headers
        or "cf-mitigated" in headers
        or headers.get("Server", "").casefold() == "cloudflare"
    )


def _apply_throttle(ratelimit: AsyncLimiter, delay: float) -> None:
    if isinstance(ratelimit, WikiRateLimiter):
        ratelimit.pause(delay)


async def _backoff_and_error(
    page: str,
    attempt: int,
    response: aiohttp.ClientResponse,
    ratelimit: AsyncLimiter,
) -> tuple[float | None, str]:
    """Apply cooperative backoff for retryable statuses and describe the error."""
    if response.status in RETRYABLE_STATUSES:
        delay = get_retry_delay(response.headers, attempt)
        _apply_throttle(ratelimit, delay)
        edge = " (Cloudflare)" if is_cloudflare_response(response.headers) else ""
        logging.warning(
            "Wiki API response for %s (attempt %s/%s): HTTP %s%s, backing off %.1fs",
            page,
            attempt,
            MAX_ATTEMPTS,
            response.status,
            edge,
            delay,
        )
        return delay, f"{response.status}: rate limited"
    body = (await response.text())[:ERROR_BODY_PREVIEW_LENGTH]
    logging.info(
        "Wiki API response for %s (attempt %s/%s): HTTP %s",
        page,
        attempt,
        MAX_ATTEMPTS,
        response.status,
    )
    return None, f"{response.status}: {body}"


async def fetch_wiki_page(
    page: str,
    session: aiohttp.ClientSession,
    ratelimit: AsyncLimiter,
) -> dict[str, Any] | None:
    """Fetch one page's API data, retrying transient failures up to three times."""
    last_error = "no response"
    for attempt in range(1, MAX_ATTEMPTS + 1):
        delay: float | None = min(
            BACKOFF_BASE_SECONDS * 2 ** (attempt - 1), MAX_BACKOFF_SECONDS
        )
        try:
            async with ratelimit:
                async with session.get(
                    API_PAGE_ENDPOINT + quote(page, safe="")
                ) as response:
                    if response.status == 404:
                        return None
                    if response.status == 200:
                        payload = await response.json(content_type=None)
                        if not isinstance(payload, dict) or not isinstance(
                            payload.get("source"), str
                        ):
                            raise ScrapperGetPageError(
                                f"Page {page} did not return wikitext."
                            )
                        if isinstance(ratelimit, WikiRateLimiter):
                            ratelimit.record_success()
                        return payload
                    delay, last_error = await _backoff_and_error(
                        page, attempt, response, ratelimit
                    )
        except (
            aiohttp.ClientError,
            json.JSONDecodeError,
            asyncio.TimeoutError,
        ) as error:
            last_error = f"{type(error).__name__}: {error}"
            logging.warning(
                "Wiki API request failed for %s (attempt %s/%s, no HTTP response): %s",
                page,
                attempt,
                MAX_ATTEMPTS,
                last_error,
            )
        if delay is None:
            break
        if attempt < MAX_ATTEMPTS:
            await asyncio.sleep(delay)
    raise ScrapperGetPageError(
        f"Failed to get page {page} after {MAX_ATTEMPTS} attempts: {last_error}"
    )
