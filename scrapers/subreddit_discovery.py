"""Discover dedicated subreddits for anime shows.

Uses Reddit's public JSON API (no auth required):
- /subreddits/search.json — find candidate subreddits
- /r/{name}/about.json — get subscriber/active counts

Follows the same async httpx pattern as RedditScraper.
"""

import logging
import math
import re
from datetime import datetime, timezone

from models.show import Show
from models.subreddit import SubredditMapping
from scrapers.http_client import RateLimitedClient

logger = logging.getLogger(__name__)

# Strip "Season X", "Part X", "2nd Season", etc.
_SEASON_PATTERN = re.compile(
    r"\s*(?:Season\s*\d+|Part\s*\d+|\d+(?:st|nd|rd|th)\s+Season|S\d+)\s*$",
    re.IGNORECASE,
)

# Max log-scaled subscriber score (log10 of 1M subs)
_MAX_LOG_SUBS = math.log10(1_000_000)


def _build_search_titles(show: Show) -> list[str]:
    """Build a list of search terms from show titles, most specific first."""
    titles: list[str] = []
    seen: set[str] = set()

    for raw in (show.title_english, show.title_romaji, show.title_native):
        if not raw:
            continue
        # Add the raw title
        if raw not in seen:
            titles.append(raw)
            seen.add(raw)
        # Also try without season suffixes
        stripped = _SEASON_PATTERN.sub("", raw).strip()
        if stripped and stripped != raw and stripped not in seen:
            titles.append(stripped)
            seen.add(stripped)

    return titles


def _compute_confidence(
    subreddit_name: str,
    subscribers: int,
    description: str,
    search_titles: list[str],
) -> float:
    """Score how likely a subreddit is the right one for a show.

    Components:
    - Subscriber count (log-scaled, 0–0.5)
    - Title match in name or description (0–0.5)
    """
    # Subscriber component: log10(subs) / log10(1M), capped at 0.5
    if subscribers > 0:
        sub_score = min(math.log10(subscribers) / _MAX_LOG_SUBS, 1.0) * 0.5
    else:
        sub_score = 0.0

    # Title match component
    match_score = 0.0
    sub_lower = subreddit_name.lower()
    desc_lower = description.lower()

    for title in search_titles:
        title_lower = title.lower()
        # Exact name match is strongest signal
        if sub_lower == title_lower.replace(" ", ""):
            match_score = 0.5
            break
        # Name contains title (or vice versa)
        if title_lower.replace(" ", "") in sub_lower or sub_lower in title_lower.replace(" ", ""):
            match_score = max(match_score, 0.4)
        # Description contains title
        if title_lower in desc_lower:
            match_score = max(match_score, 0.3)

    return round(sub_score + match_score, 4)


class SubredditDiscovery:
    """Discover dedicated subreddits for anime shows via Reddit's public API."""

    def __init__(
        self,
        user_agent: str = "animescraper/0.1 (educational anime trend tracking project)",
        rate_limit: int = 10,
        min_subscribers: int = 500,
    ):
        self.client = RateLimitedClient(
            rate_limit=rate_limit,
            rate_unit=60.0,
            default_retry_after=10,
            headers={"User-Agent": user_agent},
        )
        self.min_subscribers = min_subscribers

    async def _search_subreddits(self, query: str) -> list[dict]:
        """Search Reddit for subreddits matching a query."""
        url = "https://www.reddit.com/subreddits/search.json"
        params = {"q": query, "limit": "10"}
        try:
            data = await self.client.get(url, params)
        except Exception:
            logger.debug("_search_subreddits failed for %r", query, exc_info=True)
            return []
        return data.get("data", {}).get("children", [])

    async def _get_subreddit_about(self, name: str) -> dict | None:
        """Fetch detailed info for a specific subreddit."""
        url = f"https://www.reddit.com/r/{name}/about.json"
        try:
            data = await self.client.get(url)
        except Exception:
            logger.debug("_get_subreddit_about failed for %r", name, exc_info=True)
            return None
        return data.get("data", {})

    async def discover(self, show: Show) -> list[SubredditMapping]:
        """Discover subreddits for a show. Returns all candidates above min_subscribers.

        The highest-confidence result is marked is_primary=True.
        """
        search_titles = _build_search_titles(show)
        if not search_titles:
            return []

        # Search using the most specific title
        candidates: dict[str, dict] = {}
        for title in search_titles:
            try:
                children = await self._search_subreddits(title)
            except Exception:
                logger.debug("discover search failed for %r", title, exc_info=True)
                continue

            for child in children:
                sub_data = child.get("data", {})
                name = sub_data.get("display_name", "")
                if not name or name in candidates:
                    continue
                subs = sub_data.get("subscribers", 0) or 0
                if subs < self.min_subscribers:
                    continue
                candidates[name] = {
                    "subscribers": subs,
                    "active_users": sub_data.get("accounts_active", 0) or 0,
                    "description": sub_data.get("public_description", ""),
                }

        if not candidates:
            return []

        # Enrich with about data for better accuracy
        now = datetime.now(timezone.utc)
        mappings: list[SubredditMapping] = []

        for name, info in candidates.items():
            about = await self._get_subreddit_about(name)
            if about:
                info["subscribers"] = about.get("subscribers", info["subscribers"]) or info["subscribers"]
                info["active_users"] = about.get("accounts_active", info["active_users"]) or info["active_users"]
                desc = about.get("public_description", info["description"]) or info["description"]
            else:
                desc = info["description"]

            # Re-check after enrichment
            if info["subscribers"] < self.min_subscribers:
                continue

            confidence = _compute_confidence(
                name, info["subscribers"], desc, search_titles
            )

            mappings.append(
                SubredditMapping(
                    anilist_id=show.anilist_id,
                    subreddit_name=name,
                    subscribers=info["subscribers"],
                    active_users=info["active_users"],
                    is_primary=False,
                    discovered_via="search",
                    confidence=confidence,
                    verified_at=now,
                    last_refreshed=now,
                )
            )

        if not mappings:
            return []

        # Mark the highest-confidence mapping as primary
        mappings.sort(key=lambda m: m.confidence, reverse=True)
        mappings[0] = mappings[0].model_copy(update={"is_primary": True})

        return mappings
