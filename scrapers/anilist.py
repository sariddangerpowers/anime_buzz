from datetime import datetime, timezone

import httpx

from models.show import Show, ShowStatus
from scrapers.base import BaseScraper

MEDIA_FIELDS = """
    id
    idMal
    title { romaji english native }
    format
    status
    season
    seasonYear
    episodes
    nextAiringEpisode { episode airingAt }
    averageScore
    meanScore
    popularity
    trending
    favourites
    genres
    tags(sort: RANK) { name rank }
    studios(isMain: true) { nodes { name } }
    coverImage { large }
    source
"""

TRENDING_AIRING_QUERY = """
query ($page: Int, $perPage: Int) {
  Page(page: $page, perPage: $perPage) {
    media(sort: TRENDING_DESC, type: ANIME, status: RELEASING) {
      %s
    }
  }
}
""" % MEDIA_FIELDS

POPULAR_UPCOMING_QUERY = """
query ($page: Int, $perPage: Int) {
  Page(page: $page, perPage: $perPage) {
    media(sort: POPULARITY_DESC, type: ANIME, status: NOT_YET_RELEASED) {
      %s
    }
  }
}
""" % MEDIA_FIELDS

TRENDING_UPCOMING_QUERY = """
query ($page: Int, $perPage: Int) {
  Page(page: $page, perPage: $perPage) {
    media(sort: TRENDING_DESC, type: ANIME, status: NOT_YET_RELEASED) {
      %s
    }
  }
}
""" % MEDIA_FIELDS

SEARCH_QUERY = """
query ($search: String) {
  Media(search: $search, type: ANIME) {
    %s
  }
}
""" % MEDIA_FIELDS

AIRING_SCHEDULE_QUERY = """
query ($start: Int, $end: Int) {
  Page(perPage: 50) {
    airingSchedules(airingAt_greater: $start, airingAt_lesser: $end, sort: TIME) {
      airingAt
      episode
      media {
        id
        title { romaji english }
        popularity
        trending
      }
    }
  }
}
"""

STATUS_MAP = {
    "RELEASING": ShowStatus.RELEASING,
    "NOT_YET_RELEASED": ShowStatus.NOT_YET_RELEASED,
    "FINISHED": ShowStatus.FINISHED,
}


class AniListScraper(BaseScraper):
    """AniList GraphQL API scraper. Free, no auth required."""

    def __init__(self, api_url: str = "https://graphql.anilist.co"):
        self.api_url = api_url

    async def _query(self, query: str, variables: dict | None = None) -> dict:
        async with httpx.AsyncClient() as client:
            response = await client.post(
                self.api_url,
                json={"query": query, "variables": variables or {}},
                timeout=30.0,
            )
            response.raise_for_status()
            return response.json()

    def _parse_media(self, data: dict) -> Show:
        now = datetime.now(timezone.utc)
        next_ep = data.get("nextAiringEpisode")
        studios_data = data.get("studios", {}) or {}
        studio_nodes = studios_data.get("nodes", []) or []
        tags_data = data.get("tags", []) or []
        cover_data = data.get("coverImage", {}) or {}
        title_data = data.get("title", {}) or {}

        current_episode = None
        if next_ep:
            current_episode = max(next_ep["episode"] - 1, 0)

        next_airing_at = None
        if next_ep and next_ep.get("airingAt"):
            next_airing_at = datetime.fromtimestamp(
                next_ep["airingAt"], tz=timezone.utc
            )

        return Show(
            anilist_id=data["id"],
            mal_id=data.get("idMal"),
            title_romaji=title_data.get("romaji", "Unknown"),
            title_english=title_data.get("english"),
            title_native=title_data.get("native"),
            format=data.get("format") or "UNKNOWN",
            status=STATUS_MAP.get(data.get("status", ""), ShowStatus.RELEASING),
            season=data.get("season"),
            season_year=data.get("seasonYear"),
            episodes=data.get("episodes"),
            current_episode=current_episode,
            next_airing_episode=next_ep["episode"] if next_ep else None,
            next_airing_at=next_airing_at,
            average_score=data.get("averageScore"),
            mean_score=data.get("meanScore"),
            popularity=data.get("popularity", 0),
            trending=data.get("trending", 0),
            favourites=data.get("favourites", 0),
            genres=data.get("genres") or [],
            tags=[t["name"] for t in tags_data[:10]],
            studios=[s["name"] for s in studio_nodes],
            cover_image=cover_data.get("large"),
            source_material=data.get("source"),
            fetched_at=now,
        )

    async def fetch_trending(self, limit: int = 20) -> list[Show]:
        """Fetch currently trending airing anime."""
        result = await self._query(
            TRENDING_AIRING_QUERY, {"page": 1, "perPage": limit}
        )
        media = result.get("data", {}).get("Page", {}).get("media", [])
        return [self._parse_media(m) for m in media]

    async def fetch_upcoming(self, limit: int = 10) -> list[Show]:
        """Fetch hyped upcoming anime (not yet released).

        Queries both popularity-sorted and trending-sorted, merges and
        deduplicates to catch both established hype and recent spikes.
        """
        pop_result = await self._query(
            POPULAR_UPCOMING_QUERY, {"page": 1, "perPage": limit}
        )
        trend_result = await self._query(
            TRENDING_UPCOMING_QUERY, {"page": 1, "perPage": limit}
        )

        pop_media = pop_result.get("data", {}).get("Page", {}).get("media", [])
        trend_media = trend_result.get("data", {}).get("Page", {}).get("media", [])

        # Merge and deduplicate by AniList ID
        seen_ids: set[int] = set()
        shows: list[Show] = []

        for m in pop_media + trend_media:
            if m["id"] not in seen_ids:
                seen_ids.add(m["id"])
                shows.append(self._parse_media(m))

        return shows[:limit]

    async def fetch_show(self, title: str) -> Show | None:
        """Search for a specific anime by title."""
        result = await self._query(SEARCH_QUERY, {"search": title})
        media = result.get("data", {}).get("Media")
        if media:
            return self._parse_media(media)
        return None

    async def fetch_airing_schedule(self, hours: int = 48) -> list[dict]:
        """Fetch upcoming episode air times.

        Returns a list of dicts with 'time', 'title', 'episode' keys
        for simple display.
        """
        now = datetime.now(timezone.utc)
        start = int(now.timestamp())
        end = start + (hours * 3600)

        result = await self._query(
            AIRING_SCHEDULE_QUERY, {"start": start, "end": end}
        )
        schedules = (
            result.get("data", {}).get("Page", {}).get("airingSchedules", [])
        )

        entries = []
        for s in schedules:
            air_time = datetime.fromtimestamp(s["airingAt"], tz=timezone.utc)
            media = s.get("media", {})
            title_data = media.get("title", {})
            title = title_data.get("english") or title_data.get("romaji", "Unknown")

            entries.append(
                {
                    "time": air_time.strftime("%Y-%m-%d %H:%M UTC"),
                    "title": title,
                    "episode": s["episode"],
                    "anilist_id": media.get("id"),
                }
            )

        return entries
