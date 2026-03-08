"""Reddit scraper using PRAW (OAuth). Drop-in upgrade for reddit.py.

Provides the same interface as RedditScraper but uses PRAW for
6x higher rate limits (60 req/min vs ~10 req/min unauthenticated).

Requires:
  pip install praw
  Config: reddit_client_id, reddit_client_secret, reddit_user_agent

Falls back gracefully if PRAW is not installed.
"""

from __future__ import annotations

from datetime import datetime, timezone

from models.discussion import Comment, DiscussionSummary, RedditThread
from models.show import ShowStatus

try:
    import praw

    PRAW_AVAILABLE = True
except ImportError:
    PRAW_AVAILABLE = False


def _classify_thread(title: str) -> str:
    lower = title.lower()
    if "episode" in lower and (
        "discussion" in lower or any(c.isdigit() for c in lower)
    ):
        return "episode_discussion"
    if any(kw in lower for kw in ("pv", "trailer", "teaser")):
        return "trailer"
    if any(kw in lower for kw in ("visual", "poster", "announce", "announced")):
        return "news"
    return "other"


_UNICODE_REPLACEMENTS = {
    "\u2019": "'",
    "\u2018": "'",
    "\u201c": '"',
    "\u201d": '"',
    "\u2014": "-",
    "\u2013": "-",
    "\u00d7": "x",
}


def _normalize_title(title: str) -> str:
    for char, replacement in _UNICODE_REPLACEMENTS.items():
        title = title.replace(char, replacement)
    return title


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

    def search_threads(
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
                        thread_type=_classify_thread(submission.title),
                    )
                )
        except Exception:
            pass
        return threads

    def fetch_thread_comments(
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
            pass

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
        """Same interface as RedditScraper.fetch_discussion.

        Note: PRAW is synchronous, but we wrap it in the same async
        signature for compatibility. The actual calls are blocking.
        """
        title = _normalize_title(title)
        if alt_title:
            alt_title = _normalize_title(alt_title)
        if known_alias:
            known_alias = _normalize_title(known_alias)

        threads: list[RedditThread] = []
        working_title: str | None = None

        if status == ShowStatus.RELEASING:
            candidates = []
            if known_alias:
                candidates.append(
                    (f'"{known_alias}" episode discussion', "new", "week")
                )
            candidates.append((f'"{title}" episode discussion', "new", "week"))
            if alt_title and alt_title != title:
                candidates.append(
                    (f'"{alt_title}" episode discussion', "new", "week")
                )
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

        for query, sort, time_filter in candidates:
            threads = self.search_threads(
                query=query,
                sort=sort,
                time_filter=time_filter,
                limit=5 if status == ShowStatus.RELEASING else 10,
            )
            if threads:
                working_title = (
                    query.strip('"')
                    .replace(" episode discussion", "")
                    .strip('"')
                )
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

        target = latest_episode or hottest
        top_comments = self.fetch_thread_comments(
            target.thread_id, limit=comment_limit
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
