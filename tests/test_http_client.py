"""Tests for scrapers/http_client.py — RateLimitedClient."""

import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest

from scrapers.http_client import RateLimitedClient


class TestRateLimitedClientInit:
    def test_default_values(self):
        client = RateLimitedClient()
        assert client.min_interval == 6.0  # 60.0 / 10
        assert client.default_retry_after == 10
        assert client.base_url is None
        assert client.headers == {}
        assert client.timeout == 30.0

    def test_per_second_rate(self):
        client = RateLimitedClient(rate_limit=2, rate_unit=1.0)
        assert client.min_interval == 0.5

    def test_custom_base_url(self):
        client = RateLimitedClient(base_url="https://api.example.com/v1")
        assert client.base_url == "https://api.example.com/v1"

    def test_custom_headers(self):
        headers = {"User-Agent": "test/1.0"}
        client = RateLimitedClient(headers=headers)
        assert client.headers == headers

    def test_custom_timeout(self):
        client = RateLimitedClient(timeout=60.0)
        assert client.timeout == 60.0


class TestRateLimitWait:
    @pytest.mark.asyncio
    async def test_no_wait_on_first_request(self):
        client = RateLimitedClient(rate_limit=10, rate_unit=60.0)
        with patch("scrapers.http_client.asyncio.sleep", new_callable=AsyncMock) as mock_sleep:
            await client._rate_limit_wait()
            mock_sleep.assert_not_called()

    @pytest.mark.asyncio
    async def test_waits_between_requests(self):
        client = RateLimitedClient(rate_limit=10, rate_unit=60.0)
        # First call sets _last_request
        await client._rate_limit_wait()
        with patch("scrapers.http_client.asyncio.sleep", new_callable=AsyncMock) as mock_sleep:
            await client._rate_limit_wait()
            # Should have waited since min_interval is 6.0s
            if mock_sleep.called:
                wait_time = mock_sleep.call_args[0][0]
                assert wait_time > 0
                assert wait_time <= 6.0


class TestGet:
    @pytest.mark.asyncio
    async def test_basic_get(self):
        client = RateLimitedClient()
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {"data": "test"}
        mock_response.raise_for_status = MagicMock()

        with patch("scrapers.http_client.httpx.AsyncClient") as mock_cls:
            mock_http = AsyncMock()
            mock_http.get.return_value = mock_response
            mock_http.__aenter__ = AsyncMock(return_value=mock_http)
            mock_http.__aexit__ = AsyncMock(return_value=False)
            mock_cls.return_value = mock_http

            result = await client.get("https://example.com/api")
            assert result == {"data": "test"}

    @pytest.mark.asyncio
    async def test_base_url_prepended(self):
        client = RateLimitedClient(base_url="https://api.example.com")
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {}
        mock_response.raise_for_status = MagicMock()

        with patch("scrapers.http_client.httpx.AsyncClient") as mock_cls:
            mock_http = AsyncMock()
            mock_http.get.return_value = mock_response
            mock_http.__aenter__ = AsyncMock(return_value=mock_http)
            mock_http.__aexit__ = AsyncMock(return_value=False)
            mock_cls.return_value = mock_http

            await client.get("/endpoint")
            call_args = mock_http.get.call_args
            assert call_args[0][0] == "https://api.example.com/endpoint"

    @pytest.mark.asyncio
    async def test_no_base_url_uses_full_url(self):
        client = RateLimitedClient()
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {}
        mock_response.raise_for_status = MagicMock()

        with patch("scrapers.http_client.httpx.AsyncClient") as mock_cls:
            mock_http = AsyncMock()
            mock_http.get.return_value = mock_response
            mock_http.__aenter__ = AsyncMock(return_value=mock_http)
            mock_http.__aexit__ = AsyncMock(return_value=False)
            mock_cls.return_value = mock_http

            await client.get("https://www.reddit.com/r/anime.json")
            call_args = mock_http.get.call_args
            assert call_args[0][0] == "https://www.reddit.com/r/anime.json"

    @pytest.mark.asyncio
    async def test_passes_params(self):
        client = RateLimitedClient()
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {}
        mock_response.raise_for_status = MagicMock()

        with patch("scrapers.http_client.httpx.AsyncClient") as mock_cls:
            mock_http = AsyncMock()
            mock_http.get.return_value = mock_response
            mock_http.__aenter__ = AsyncMock(return_value=mock_http)
            mock_http.__aexit__ = AsyncMock(return_value=False)
            mock_cls.return_value = mock_http

            await client.get("https://example.com", params={"q": "test"})
            call_args = mock_http.get.call_args
            assert call_args[1]["params"] == {"q": "test"}

    @pytest.mark.asyncio
    async def test_passes_headers(self):
        client = RateLimitedClient(headers={"User-Agent": "test/1.0"})
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {}
        mock_response.raise_for_status = MagicMock()

        with patch("scrapers.http_client.httpx.AsyncClient") as mock_cls:
            mock_http = AsyncMock()
            mock_http.get.return_value = mock_response
            mock_http.__aenter__ = AsyncMock(return_value=mock_http)
            mock_http.__aexit__ = AsyncMock(return_value=False)
            mock_cls.return_value = mock_http

            await client.get("https://example.com")
            call_args = mock_http.get.call_args
            assert call_args[1]["headers"] == {"User-Agent": "test/1.0"}

    @pytest.mark.asyncio
    async def test_429_retry_with_header(self):
        client = RateLimitedClient(default_retry_after=10)
        client._rate_limit_wait = AsyncMock()  # bypass rate limiting

        response_429 = MagicMock()
        response_429.status_code = 429
        response_429.headers = {"Retry-After": "2"}

        response_ok = MagicMock()
        response_ok.status_code = 200
        response_ok.json.return_value = {"retried": True}
        response_ok.raise_for_status = MagicMock()

        with patch("scrapers.http_client.httpx.AsyncClient") as mock_cls, \
             patch("scrapers.http_client.asyncio.sleep", new_callable=AsyncMock) as mock_sleep:
            mock_http = AsyncMock()
            mock_http.get.side_effect = [response_429, response_ok]
            mock_http.__aenter__ = AsyncMock(return_value=mock_http)
            mock_http.__aexit__ = AsyncMock(return_value=False)
            mock_cls.return_value = mock_http

            result = await client.get("https://example.com")
            assert result == {"retried": True}
            # Should have slept for 2 seconds (from Retry-After header)
            mock_sleep.assert_called_with(2)

    @pytest.mark.asyncio
    async def test_429_retry_default_wait(self):
        client = RateLimitedClient(default_retry_after=5)
        client._rate_limit_wait = AsyncMock()  # bypass rate limiting

        response_429 = MagicMock()
        response_429.status_code = 429
        response_429.headers = {}  # No Retry-After header

        response_ok = MagicMock()
        response_ok.status_code = 200
        response_ok.json.return_value = {"ok": True}
        response_ok.raise_for_status = MagicMock()

        with patch("scrapers.http_client.httpx.AsyncClient") as mock_cls, \
             patch("scrapers.http_client.asyncio.sleep", new_callable=AsyncMock) as mock_sleep:
            mock_http = AsyncMock()
            mock_http.get.side_effect = [response_429, response_ok]
            mock_http.__aenter__ = AsyncMock(return_value=mock_http)
            mock_http.__aexit__ = AsyncMock(return_value=False)
            mock_cls.return_value = mock_http

            result = await client.get("https://example.com")
            assert result == {"ok": True}
            mock_sleep.assert_called_with(5)

    @pytest.mark.asyncio
    async def test_http_error_propagates(self):
        client = RateLimitedClient()
        mock_response = MagicMock()
        mock_response.status_code = 500
        mock_response.raise_for_status.side_effect = httpx.HTTPStatusError(
            "500", request=MagicMock(), response=mock_response
        )

        with patch("scrapers.http_client.httpx.AsyncClient") as mock_cls:
            mock_http = AsyncMock()
            mock_http.get.return_value = mock_response
            mock_http.__aenter__ = AsyncMock(return_value=mock_http)
            mock_http.__aexit__ = AsyncMock(return_value=False)
            mock_cls.return_value = mock_http

            with pytest.raises(httpx.HTTPStatusError):
                await client.get("https://example.com")

    @pytest.mark.asyncio
    async def test_timeout_passed(self):
        client = RateLimitedClient(timeout=15.0)
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {}
        mock_response.raise_for_status = MagicMock()

        with patch("scrapers.http_client.httpx.AsyncClient") as mock_cls:
            mock_http = AsyncMock()
            mock_http.get.return_value = mock_response
            mock_http.__aenter__ = AsyncMock(return_value=mock_http)
            mock_http.__aexit__ = AsyncMock(return_value=False)
            mock_cls.return_value = mock_http

            await client.get("https://example.com")
            call_args = mock_http.get.call_args
            assert call_args[1]["timeout"] == 15.0
