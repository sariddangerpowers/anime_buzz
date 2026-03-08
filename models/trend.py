from datetime import datetime

from pydantic import BaseModel

from models.discussion import DiscussionSummary
from models.show import Show


class BuzzScore(BaseModel):
    """Composite buzz score with signal breakdown."""

    trending_signal: float = 0.0
    popularity_signal: float = 0.0
    score_signal: float = 0.0
    favourites_signal: float = 0.0
    discussion_volume_signal: float = 0.0
    discussion_engagement_signal: float = 0.0
    voice_count: int = 0
    combined: float = 0.0
    rank: int = 0
    scored_at: datetime


class ScoredShow(BaseModel):
    """Show + buzz score + community discussion."""

    show: Show
    buzz: BuzzScore
    discussion: DiscussionSummary | None = None


class ScanResult(BaseModel):
    """Complete scan output."""

    scanned_at: datetime
    sources: list[str]
    show_count: int
    airing: list[ScoredShow] = []
    upcoming: list[ScoredShow] = []
