"""Jikan (MyAnimeList) REST API scraper.

Free, no auth required. Wraps MAL's public data via https://api.jikan.moe/v4.
Rate limited: 3 requests/second, 60/minute.

Primary use: enrich existing shows (matched via MAL ID) with MAL-specific
data like plan_to_watch counts and watching/dropped ratios.
"""

import asyncio
import time
from datetime import datetime, timezone

import httpx

from models.show import Show, ShowStatus
from scrapers.base import BaseScraper

STATUS_MAP = {
    "Currently Airing": ShowStatus.RELEASING,
    "Not yet aired": ShowStatus.NOT_YET_RELEASED,
    "Finished Airing": ShowStatus.FINISHED,
}


class JikanScraper(BaseScraper):
    """Jikan REST API scraper. Free, no auth required."""

    def __init__(
        self,
        base_url: str = "https://api.jikan.moe/v4",
        rate_limit: int = 2,  # conservative: 2 req/sec
    ):
        self.base_url = base_url
        self.min_interval = 1.0 / rate_limit
        self._last_request = 0.0

    async def _rate_limit_wait(self):
        now = time.monotonic()
        wait = self.min_interval - (now - self._last_request)
        if wait > 0:
            await asyncio.sleep(wait)
        self._last_request = time.monotonic()

    async def _get(self, endpoint: str, params: dict | None = None) -> dict:
        await self._rate_limit_wait()
        async with httpx.AsyncClient() as client:
            response = await client.get(
                f"{self.base_url}{endpoint}",
                params=params,
                timeout=30.0,
            )
            if response.status_code == 429:
                retry_after = int(response.headers.get("Retry-After", "4"))
                await asyncio.sleep(retry_after)
                return await self._get(endpoint, params)
            response.raise_for_status()
            return response.json()

    def _parse_anime(self, data: dict) -> Show:
        now = datetime.now(timezone.utc)
        title_data = data.get("titles", [])
        title_default = data.get("title", "Unknown")
        title_english = data.get("title_english")

        # Extract romaji from titles array if available
        title_romaji = title_default
        for t in title_data:
            if t.get("type") == "Japanese":
                pass  # skip Japanese
            elif t.get("type") == "Default":
                title_romaji = t.get("title", title_default)

        status_str = data.get("status", "")
        status = STATUS_MAP.get(status_str, ShowStatus.RELEASING)

        # Season info
        season_data = data.get("season")
        year = data.get("year")

        studios = [s.get("name", "") for s in data.get("studios", []) if s.get("name")]
        genres = [g.get("name", "") for g in data.get("genres", []) if g.get("name")]

        return Show(
            anilist_id=0,  # Jikan doesn't know AniList IDs
            mal_id=data.get("mal_id"),
            title_romaji=title_romaji,
            title_english=title_english,
            format=data.get("type", "UNKNOWN"),
            status=status,
            season=season_data.upper() if season_data else None,
            season_year=year,
            episodes=data.get("episodes"),
            average_score=int(data["score"] * 10) if data.get("score") else None,
            popularity=data.get("members", 0),
            favourites=data.get("favorites", 0),
            genres=genres,
            studios=studios,
            cover_image=data.get("images", {}).get("jpg", {}).get("large_image_url"),
            source_material=data.get("source"),
            fetched_at=now,
        )

    async def fetch_trending(self, limit: int = 20) -> list[Show]:
        """Fetch top airing anime from MAL (sorted by score)."""
        result = await self._get(
            "/top/anime",
            params={"filter": "airing", "limit": min(limit, 25)},
        )
        data_list = result.get("data", [])
        return [self._parse_anime(d) for d in data_list[:limit]]

    async def fetch_upcoming(self, limit: int = 10) -> list[Show]:
        """Fetch top upcoming anime from MAL."""
        result = await self._get(
            "/top/anime",
            params={"filter": "upcoming", "limit": min(limit, 25)},
        )
        data_list = result.get("data", [])
        return [self._parse_anime(d) for d in data_list[:limit]]

    async def fetch_show(self, title: str) -> Show | None:
        """Search for a specific anime by title on MAL."""
        result = await self._get("/anime", params={"q": title, "limit": 1})
        data_list = result.get("data", [])
        if data_list:
            return self._parse_anime(data_list[0])
        return None

    async def fetch_by_mal_id(self, mal_id: int) -> Show | None:
        """Fetch a specific anime by its MAL ID."""
        try:
            result = await self._get(f"/anime/{mal_id}")
            data = result.get("data")
            if data:
                return self._parse_anime(data)
        except Exception:
            return None
        return None

    async def fetch_statistics(self, mal_id: int) -> dict | None:
        """Fetch watching/completed/dropped/plan_to_watch stats for a show.

        Returns a dict with keys: watching, completed, on_hold, dropped,
        plan_to_watch, total. Returns None on failure.
        """
        try:
            result = await self._get(f"/anime/{mal_id}/statistics")
            data = result.get("data")
            if data:
                return {
                    "watching": data.get("watching", 0),
                    "completed": data.get("completed", 0),
                    "on_hold": data.get("on_hold", 0),
                    "dropped": data.get("dropped", 0),
                    "plan_to_watch": data.get("plan_to_watch", 0),
                    "total": data.get("total", 0),
                }
        except Exception:
            return None
        return None

    async def enrich_show(self, show: Show) -> dict | None:
        """Fetch MAL-specific data for a show that already has a MAL ID.

        Returns a dict with MAL score, member count, and statistics,
        or None if the show has no MAL ID or the fetch fails.
        """
        if not show.mal_id:
            return None

        mal_show = await self.fetch_by_mal_id(show.mal_id)
        stats = await self.fetch_statistics(show.mal_id)

        if not mal_show:
            return None

        return {
            "mal_score": mal_show.average_score,
            "mal_members": mal_show.popularity,
            "mal_favourites": mal_show.favourites,
            "statistics": stats,
        }
