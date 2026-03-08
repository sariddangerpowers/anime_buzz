from datetime import datetime

from pydantic import BaseModel


class SubredditMapping(BaseModel):
    """Maps an AniList show to a discovered subreddit."""

    anilist_id: int
    subreddit_name: str
    subscribers: int = 0
    active_users: int = 0
    is_primary: bool = False
    discovered_via: str = "search"
    confidence: float = 0.0
    verified_at: datetime
    last_refreshed: datetime
