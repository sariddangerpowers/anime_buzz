from datetime import datetime

from pydantic import BaseModel


class Comment(BaseModel):
    """A single Reddit comment — a user voice."""

    body: str
    score: int
    author: str
    created_at: datetime
    permalink: str


class RedditThread(BaseModel):
    """A Reddit post about a show."""

    thread_id: str
    title: str
    subreddit: str
    url: str
    upvotes: int
    upvote_ratio: float
    comment_count: int
    created_at: datetime
    thread_type: str  # episode_discussion, trailer, news, other
    top_comments: list[Comment] = []


class DiscussionSummary(BaseModel):
    """Aggregated Reddit discussion data for a show."""

    show_title: str
    threads_found: int
    total_comments: int
    total_upvotes: int
    avg_upvote_ratio: float
    latest_episode_thread: RedditThread | None = None
    hottest_thread: RedditThread | None = None
    top_voices: list[Comment] = []
