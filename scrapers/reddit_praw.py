"""Reddit scraper using PRAW (OAuth). Drop-in upgrade for reddit.py.

Provides the same interface as RedditScraper but uses PRAW for
6x higher rate limits (60 req/min vs ~10 req/min unauthenticated).

Requires:
  pip install praw
  Config: reddit_client_id, reddit_client_secret, reddit_user_agent

Falls back gracefully if PRAW is not installed.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone

from models.discussion import Comment, DiscussionSummary, RedditThread
from models.show import ShowStatus
from scrapers.reddit_common import (
    aggregate_discussion,
    build_candidates,
    classify_thread,
    extract_working_title,
    normalize_title,
)

logger = logging.getLogger(__name__)

try:
    import praw

    PRAW_AVAILABLE = True
except ImportError:
    PRAW_AVAILABLE = False


class PRAWRedditScraper:
    """Reddit scraper using PRAW. Same interface as RedditScraper.

    Usage:
        if PRAWRedditScraper.is_available():
            scraper = PRAWRedditScraper(client_id=..., client_secret=..., user_agent=...)
        else:
            scraper = RedditScraper()  # fall back to JSON API
    """

    def __init__(
        self,
        client_id: str,
        client_secret: str,
        user_agent: str = "animescraper/0.1 (educational anime trend tracking project)",
    ):
        if not PRAW_AVAILABLE:
            raise ImportError(
                "PRAW is not installed. Install with: pip install praw"
            )
        self.reddit = praw.Reddit(
            client_id=client_id,
            client_secret=client_secret,
            user_agent=user_agent,
        )
        self.subreddit = self.reddit.subreddit("anime")

    @staticmethod
    def is_available() -> bool:
        return PRAW_AVAILABLE

    def _search_threads_sync(
        self,
        query: str,
        sort: str = "new",
        time_filter: str = "week",
        limit: int = 5,
    ) -> list[RedditThread]:
        threads = []
        try:
            for submission in self.subreddit.search(
                query, sort=sort, time_filter=time_filter, limit=limit
            ):
                threads.append(
                    RedditThread(
                        thread_id=submission.id,
                        title=submission.title,
                        subreddit=submission.subreddit.display_name,
                        url=f"https://www.reddit.com{submission.permalink}",
                        upvotes=submission.score,
                        upvote_ratio=submission.upvote_ratio,
                        comment_count=submission.num_comments,
                        created_at=datetime.fromtimestamp(
                            submission.created_utc, tz=timezone.utc
                        ),
                        thread_type=classify_thread(submission.title),
                    )
                )
        except Exception:
            logger.debug("search_threads failed for %r", query, exc_info=True)
        return threads

    async def search_threads(
        self,
        query: str,
        sort: str = "new",
        time_filter: str = "week",
        limit: int = 5,
    ) -> list[RedditThread]:
        return await asyncio.to_thread(
            self._search_threads_sync, query, sort, time_filter, limit
        )

    def _fetch_thread_comments_sync(
        self,
        thread_id: str,
        limit: int = 10,
    ) -> list[Comment]:
        comments = []
        try:
            submission = self.reddit.submission(id=thread_id)
            submission.comment_sort = "top"
            submission.comments.replace_more(limit=0)
            for c in submission.comments[:limit + 5]:
                if c.author is None or c.author.name in (
                    "[deleted]",
                    "AutoModerator",
                ):
                    continue
                body = c.body.strip()
                if not body:
                    continue
                comments.append(
                    Comment(
                        body=body,
                        score=c.score,
                        author=c.author.name,
                        created_at=datetime.fromtimestamp(
                            c.created_utc, tz=timezone.utc
                        ),
                        permalink=f"https://www.reddit.com{c.permalink}",
                    )
                )
        except Exception:
            logger.debug("fetch_thread_comments failed for %s", thread_id, exc_info=True)

        comments.sort(key=lambda x: x.score, reverse=True)
        return comments[:limit]

    async def fetch_thread_comments(
        self,
        thread_id: str,
        limit: int = 10,
    ) -> list[Comment]:
        return await asyncio.to_thread(
            self._fetch_thread_comments_sync, thread_id, limit
        )

    async def fetch_discussion(
        self,
        title: str,
        alt_title: str | None = None,
        known_alias: str | None = None,
        status: ShowStatus = ShowStatus.RELEASING,
        comment_limit: int = 10,
    ) -> tuple[DiscussionSummary, str | None]:
        """Same interface as RedditScraper.fetch_discussion."""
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

        episode_threads = [t for t in threads if t.thread_type == "episode_discussion"]
        latest_episode = episode_threads[0] if episode_threads else None
        hottest = max(threads, key=lambda t: t.comment_count)
        target = latest_episode or hottest
        top_comments = await self.fetch_thread_comments(
            target.thread_id, limit=comment_limit
        )
        target.top_comments = top_comments

        summary, _ = aggregate_discussion(normalized, threads, top_comments)
        return summary, working_title
