"""Factory functions for test data.

Create Pydantic model instances with sensible defaults.
Override any field by passing it as a keyword argument.
"""

from datetime import datetime, timezone

from models.discussion import Comment, DiscussionSummary, RedditThread
from models.show import Show, ShowStatus
from models.subreddit import SubredditMapping
from models.trend import (
    AnomalyInfo,
    BuzzScore,
    ScanResult,
    ScoredShow,
    TrendDirection,
    TrendInfo,
    TrendWindow,
)


def make_show(**overrides) -> Show:
    defaults = {
        "anilist_id": 1,
        "title_romaji": "Test Anime",
        "title_english": "Test Anime English",
        "format": "TV",
        "status": ShowStatus.RELEASING,
        "popularity": 10000,
        "trending": 100,
        "favourites": 500,
        "average_score": 80,
        "genres": ["Action", "Fantasy"],
        "fetched_at": datetime(2026, 3, 8, tzinfo=timezone.utc),
    }
    defaults.update(overrides)
    return Show(**defaults)


def make_comment(**overrides) -> Comment:
    defaults = {
        "body": "This episode was amazing!",
        "score": 100,
        "author": "test_user",
        "created_at": datetime(2026, 3, 8, tzinfo=timezone.utc),
        "permalink": "https://www.reddit.com/r/anime/comments/abc/test/def/",
    }
    defaults.update(overrides)
    return Comment(**defaults)


def make_thread(**overrides) -> RedditThread:
    defaults = {
        "thread_id": "abc123",
        "title": "Test Episode Discussion",
        "subreddit": "anime",
        "url": "https://www.reddit.com/r/anime/comments/abc123/test/",
        "upvotes": 1000,
        "upvote_ratio": 0.95,
        "comment_count": 500,
        "created_at": datetime(2026, 3, 8, tzinfo=timezone.utc),
        "thread_type": "episode_discussion",
        "top_comments": [],
    }
    defaults.update(overrides)
    return RedditThread(**defaults)


def make_discussion(**overrides) -> DiscussionSummary:
    defaults = {
        "show_title": "Test Anime",
        "threads_found": 2,
        "total_comments": 1000,
        "total_upvotes": 5000,
        "avg_upvote_ratio": 0.95,
    }
    defaults.update(overrides)
    return DiscussionSummary(**defaults)


def make_buzz(**overrides) -> BuzzScore:
    defaults = {
        "trending_signal": 0.8,
        "popularity_signal": 0.6,
        "score_signal": 0.7,
        "favourites_signal": 0.5,
        "discussion_volume_signal": 0.9,
        "discussion_engagement_signal": 0.85,
        "voice_count": 5,
        "combined": 0.75,
        "rank": 1,
        "scored_at": datetime(2026, 3, 8, tzinfo=timezone.utc),
    }
    defaults.update(overrides)
    return BuzzScore(**defaults)


def make_trend_info(**overrides) -> TrendInfo:
    defaults = {
        "direction": TrendDirection.RISING,
        "buzz_delta": 0.05,
        "rank_delta": 1,
    }
    defaults.update(overrides)
    return TrendInfo(**defaults)


def make_trend_window(**overrides) -> TrendWindow:
    defaults = {
        "window": "short",
        "scans_in_window": 3,
        "direction": TrendDirection.RISING,
        "momentum": 0.02,
        "buzz_change": 0.06,
        "rank_change": 2,
        "streak": 3,
    }
    defaults.update(overrides)
    return TrendWindow(**defaults)


def make_anomaly(**overrides) -> AnomalyInfo:
    defaults = {
        "is_anomalous": True,
        "z_score": 3.0,
        "anomaly_type": "SPIKE",
        "detail": "Unusual buzz increase",
    }
    defaults.update(overrides)
    return AnomalyInfo(**defaults)


def make_scored_show(**overrides) -> ScoredShow:
    defaults = {
        "show": make_show(),
        "buzz": make_buzz(),
    }
    defaults.update(overrides)
    return ScoredShow(**defaults)


def make_subreddit_mapping(**overrides) -> SubredditMapping:
    defaults = {
        "anilist_id": 1,
        "subreddit_name": "TestAnime",
        "subscribers": 50000,
        "active_users": 200,
        "is_primary": True,
        "discovered_via": "search",
        "confidence": 0.85,
        "verified_at": datetime(2026, 3, 8, tzinfo=timezone.utc),
        "last_refreshed": datetime(2026, 3, 8, tzinfo=timezone.utc),
    }
    defaults.update(overrides)
    return SubredditMapping(**defaults)


def make_scan_result(**overrides) -> ScanResult:
    defaults = {
        "scanned_at": datetime(2026, 3, 8, tzinfo=timezone.utc),
        "sources": ["anilist", "reddit"],
        "show_count": 0,
        "airing": [],
        "upcoming": [],
    }
    defaults.update(overrides)
    return ScanResult(**defaults)
