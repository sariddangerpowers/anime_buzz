"""Rate-limited async HTTP client.

Extracted from the identical _rate_limit_wait() + _get() pattern
in RedditScraper, JikanScraper, and SubredditDiscovery.
"""

import asyncio
import logging
import time

import httpx

logger = logging.getLogger(__name__)


class RateLimitedClient:
    """Async HTTP client with built-in rate limiting and 429 retry.

    Args:
        rate_limit: Max requests per ``rate_unit`` seconds.
        rate_unit: Time window in seconds (60.0 for per-minute, 1.0 for per-second).
        default_retry_after: Seconds to wait on 429 when no Retry-After header.
        base_url: Optional prefix prepended to every URL/endpoint.
        headers: Optional default headers sent with every request.
        timeout: Request timeout in seconds.
    """

    def __init__(
        self,
        rate_limit: int = 10,
        rate_unit: float = 60.0,
        default_retry_after: int = 10,
        base_url: str | None = None,
        headers: dict[str, str] | None = None,
        timeout: float = 30.0,
    ):
        self.min_interval = rate_unit / rate_limit
        self.default_retry_after = default_retry_after
        self.base_url = base_url
        self.headers = headers or {}
        self.timeout = timeout
        self._last_request = 0.0

    async def _rate_limit_wait(self):
        now = time.monotonic()
        wait = self.min_interval - (now - self._last_request)
        if wait > 0:
            await asyncio.sleep(wait)
        self._last_request = time.monotonic()

    async def get(self, url_or_endpoint: str, params: dict | None = None) -> dict:
        """Send a rate-limited GET request, retrying on 429.

        If ``base_url`` is set, ``url_or_endpoint`` is appended to it.
        Otherwise it is used as a full URL.
        """
        await self._rate_limit_wait()
        url = f"{self.base_url}{url_or_endpoint}" if self.base_url else url_or_endpoint
        async with httpx.AsyncClient() as client:
            response = await client.get(
                url,
                params=params,
                headers=self.headers or None,
                timeout=self.timeout,
                follow_redirects=True,
            )
            if response.status_code == 429:
                retry_after = int(
                    response.headers.get("Retry-After", str(self.default_retry_after))
                )
                logger.debug("Rate limited (429), retrying after %ds", retry_after)
                await asyncio.sleep(retry_after)
                return await self.get(url_or_endpoint, params)
            response.raise_for_status()
            return response.json()
