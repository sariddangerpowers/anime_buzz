import logging
from datetime import datetime, timezone

from models.discussion import Comment, DiscussionSummary, RedditThread
from models.show import ShowStatus
from scrapers.http_client import RateLimitedClient
from scrapers.reddit_common import (
    aggregate_discussion,
    build_candidates,
    classify_thread,
    extract_working_title,
    normalize_title,
)

logger = logging.getLogger(__name__)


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
        self.client = RateLimitedClient(
            rate_limit=rate_limit,
            rate_unit=60.0,
            default_retry_after=10,
            headers={"User-Agent": user_agent},
        )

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
            data = await self.client.get(url, params)
        except Exception:
            logger.debug("search_threads failed for %r", query, exc_info=True)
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
                    thread_type=classify_thread(post.get("title", "")),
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
            data = await self.client.get(url, params)
        except Exception:
            logger.debug("fetch_thread_comments failed for %s", thread_id, exc_info=True)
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
        """
        normalized = normalize_title(title)
        candidates = build_candidates(title, alt_title, known_alias, status)

        threads: list[RedditThread] = []
        working_title: str | None = None

        for query, sort, time_filter in candidates:
            threads = await self.search_threads(
                query=query,
                sort=sort,
                time_filter=time_filter,
                limit=5 if status == ShowStatus.RELEASING else 10,
            )
            if threads:
                working_title = extract_working_title(query)
                break

        if not threads:
            return (
                DiscussionSummary(
                    show_title=normalized,
                    threads_found=0,
                    total_comments=0,
                    total_upvotes=0,
                    avg_upvote_ratio=0.0,
                ),
                None,
            )

        # Fetch top comments from the most relevant thread
        episode_threads = [t for t in threads if t.thread_type == "episode_discussion"]
        latest_episode = episode_threads[0] if episode_threads else None
        hottest = max(threads, key=lambda t: t.comment_count)
        target = latest_episode or hottest
        top_comments = await self.fetch_thread_comments(
            target.thread_id,
            subreddit=target.subreddit,
            limit=comment_limit,
        )
        target.top_comments = top_comments

        summary, _ = aggregate_discussion(normalized, threads, top_comments)
        return summary, working_title
