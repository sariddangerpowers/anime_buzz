import asyncio
import time
from datetime import datetime, timezone

import httpx

from models.discussion import Comment, DiscussionSummary, RedditThread
from models.show import ShowStatus

_TRAILER_KEYWORDS = {"pv", "trailer", "teaser"}
_NEWS_KEYWORDS = {"visual", "poster", "announce", "announced", "key visual"}

# Unicode chars commonly found in anime titles that break Reddit search
_UNICODE_REPLACEMENTS = {
    "\u2019": "'",   # RIGHT SINGLE QUOTATION MARK
    "\u2018": "'",   # LEFT SINGLE QUOTATION MARK
    "\u201c": '"',   # LEFT DOUBLE QUOTATION MARK
    "\u201d": '"',   # RIGHT DOUBLE QUOTATION MARK
    "\u2014": "-",   # EM DASH
    "\u2013": "-",   # EN DASH
    "\u00d7": "x",   # MULTIPLICATION SIGN (used in crossover titles)
}


def _normalize_title(title: str) -> str:
    """Replace Unicode characters that break Reddit search."""
    for char, replacement in _UNICODE_REPLACEMENTS.items():
        title = title.replace(char, replacement)
    return title


def _classify_thread(title: str) -> str:
    lower = title.lower()
    if "episode" in lower and ("discussion" in lower or any(c.isdigit() for c in lower)):
        return "episode_discussion"
    if any(kw in lower for kw in _TRAILER_KEYWORDS):
        return "trailer"
    if any(kw in lower for kw in _NEWS_KEYWORDS):
        return "news"
    return "other"


class RedditScraper:
    """Reddit public JSON API scraper. No auth required.

    Appends .json to Reddit URLs. Rate limited to ~10 req/min
    for unauthenticated access.
    """

    def __init__(
        self,
        user_agent: str = "animescraper/0.1 (educational anime trend tracking project)",
        rate_limit: int = 10,
    ):
        self.user_agent = user_agent
        self.min_interval = 60.0 / rate_limit
        self._last_request = 0.0

    async def _rate_limit_wait(self):
        now = time.monotonic()
        wait = self.min_interval - (now - self._last_request)
        if wait > 0:
            await asyncio.sleep(wait)
        self._last_request = time.monotonic()

    async def _get(self, url: str, params: dict | None = None) -> dict:
        await self._rate_limit_wait()
        async with httpx.AsyncClient() as client:
            response = await client.get(
                url,
                params=params,
                headers={"User-Agent": self.user_agent},
                timeout=30.0,
                follow_redirects=True,
            )
            if response.status_code == 429:
                retry_after = int(response.headers.get("Retry-After", "10"))
                await asyncio.sleep(retry_after)
                return await self._get(url, params)
            response.raise_for_status()
            return response.json()

    async def search_threads(
        self,
        query: str,
        subreddit: str = "anime",
        sort: str = "new",
        time_filter: str = "week",
        limit: int = 5,
    ) -> list[RedditThread]:
        """Search a subreddit for threads matching a query."""
        url = f"https://www.reddit.com/r/{subreddit}/search.json"
        params = {
            "q": query,
            "restrict_sr": "on",
            "sort": sort,
            "t": time_filter,
            "limit": str(limit),
        }
        try:
            data = await self._get(url, params)
        except Exception:
            return []

        threads = []
        children = data.get("data", {}).get("children", [])
        for child in children:
            post = child.get("data", {})
            if not post.get("id"):
                continue
            threads.append(
                RedditThread(
                    thread_id=post["id"],
                    title=post.get("title", ""),
                    subreddit=post.get("subreddit", subreddit),
                    url=f"https://www.reddit.com{post.get('permalink', '')}",
                    upvotes=post.get("ups", 0),
                    upvote_ratio=post.get("upvote_ratio", 0.0),
                    comment_count=post.get("num_comments", 0),
                    created_at=datetime.fromtimestamp(
                        post.get("created_utc", 0), tz=timezone.utc
                    ),
                    thread_type=_classify_thread(post.get("title", "")),
                )
            )
        return threads

    async def fetch_thread_comments(
        self,
        thread_id: str,
        subreddit: str = "anime",
        limit: int = 10,
    ) -> list[Comment]:
        """Fetch top comments from a specific thread."""
        url = f"https://www.reddit.com/r/{subreddit}/comments/{thread_id}.json"
        params = {"sort": "top", "limit": str(limit + 5)}
        try:
            data = await self._get(url, params)
        except Exception:
            return []

        if not isinstance(data, list) or len(data) < 2:
            return []

        comments = []
        children = data[1].get("data", {}).get("children", [])
        for child in children:
            if child.get("kind") != "t1":
                continue
            c = child.get("data", {})
            author = c.get("author", "")
            if author in ("[deleted]", "AutoModerator", "[removed]"):
                continue
            body = c.get("body", "").strip()
            if not body:
                continue
            comments.append(
                Comment(
                    body=body,
                    score=c.get("score", 0),
                    author=author,
                    created_at=datetime.fromtimestamp(
                        c.get("created_utc", 0), tz=timezone.utc
                    ),
                    permalink=f"https://www.reddit.com{c.get('permalink', '')}",
                )
            )

        comments.sort(key=lambda x: x.score, reverse=True)
        return comments[:limit]

    async def fetch_discussion(
        self,
        title: str,
        alt_title: str | None = None,
        known_alias: str | None = None,
        status: ShowStatus = ShowStatus.RELEASING,
        comment_limit: int = 10,
    ) -> tuple[DiscussionSummary, str | None]:
        """Fetch Reddit discussion data for an anime.

        Returns (DiscussionSummary, working_title) where working_title
        is the search term that actually found results (for caching).

        Search priority:
        1. known_alias (previously cached working title)
        2. Primary title (English)
        3. Alt title (romaji)
        4. Broader search without "episode discussion"
        """
        title = _normalize_title(title)
        if alt_title:
            alt_title = _normalize_title(alt_title)
        if known_alias:
            known_alias = _normalize_title(known_alias)

        threads: list[RedditThread] = []
        working_title: str | None = None

        # Build search candidates in priority order
        if status == ShowStatus.RELEASING:
            candidates = []
            if known_alias:
                candidates.append((f'"{known_alias}" episode discussion', "new", "week"))
            candidates.append((f'"{title}" episode discussion', "new", "week"))
            if alt_title and alt_title != title:
                candidates.append((f'"{alt_title}" episode discussion', "new", "week"))
            # Broader fallbacks
            if alt_title and alt_title != title:
                candidates.append((f'"{alt_title}"', "hot", "week"))
            candidates.append((f'"{title}"', "hot", "week"))
        else:
            candidates = []
            if known_alias:
                candidates.append((f'"{known_alias}"', "hot", "month"))
            candidates.append((f'"{title}"', "hot", "month"))
            if alt_title and alt_title != title:
                candidates.append((f'"{alt_title}"', "hot", "month"))

        # Try each candidate until we find threads
        for query, sort, time_filter in candidates:
            threads = await self.search_threads(
                query=query,
                sort=sort,
                time_filter=time_filter,
                limit=5 if status == ShowStatus.RELEASING else 10,
            )
            if threads:
                # Extract the title that worked (strip quotes and suffixes)
                working_title = query.strip('"').replace(" episode discussion", "").strip('"')
                break

        if not threads:
            return (
                DiscussionSummary(
                    show_title=title,
                    threads_found=0,
                    total_comments=0,
                    total_upvotes=0,
                    avg_upvote_ratio=0.0,
                ),
                None,
            )

        episode_threads = [
            t for t in threads if t.thread_type == "episode_discussion"
        ]
        latest_episode = episode_threads[0] if episode_threads else None
        hottest = max(threads, key=lambda t: t.comment_count)

        # Fetch top comments from the most relevant thread
        target = latest_episode or hottest
        top_comments = await self.fetch_thread_comments(
            target.thread_id,
            subreddit=target.subreddit,
            limit=comment_limit,
        )
        target.top_comments = top_comments

        total_comments = sum(t.comment_count for t in threads)
        total_upvotes = sum(t.upvotes for t in threads)
        avg_ratio = sum(t.upvote_ratio for t in threads) / len(threads)

        return (
            DiscussionSummary(
                show_title=title,
                threads_found=len(threads),
                total_comments=total_comments,
                total_upvotes=total_upvotes,
                avg_upvote_ratio=round(avg_ratio, 4),
                latest_episode_thread=latest_episode,
                hottest_thread=hottest if hottest != latest_episode else None,
                top_voices=top_comments,
            ),
            working_title,
        )
