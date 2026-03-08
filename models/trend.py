from datetime import datetime
from enum import Enum

from pydantic import BaseModel

from models.discussion import DiscussionSummary
from models.show import Show


class TrendDirection(str, Enum):
    RISING = "RISING"
    PEAKING = "PEAKING"
    FALLING = "FALLING"
    STABLE = "STABLE"
    NEW = "NEW"


class TrendWindow(BaseModel):
    """Trend data for a specific time window."""

    window: str  # "short", "medium", "long"
    scans_in_window: int = 0  # how many data points in this window
    direction: TrendDirection = TrendDirection.STABLE
    momentum: float = 0.0  # avg buzz delta per scan in this window
    buzz_change: float = 0.0  # total buzz change over window
    rank_change: int = 0  # total rank change (positive = climbed)
    streak: int = 0


class AnomalyInfo(BaseModel):
    """Flags for statistically unusual movements."""

    is_anomalous: bool = False
    z_score: float = 0.0  # how many stddevs from this show's own mean delta
    anomaly_type: str | None = None  # SURGE, SPIKE, CRASH, RECORD_HIGH, etc.
    detail: str | None = None  # human-readable explanation
    personal_best: bool = False  # new all-time best rank or buzz


class TrendInfo(BaseModel):
    """Trend data computed from multi-scan history."""

    direction: TrendDirection
    buzz_delta: float = 0.0
    popularity_delta: int = 0
    trending_delta: int = 0
    discussion_delta: int = 0
    previous_rank: int | None = None
    rank_delta: int = 0  # positive = climbed, negative = dropped

    # Multi-scan history fields
    streak: int = 0  # consecutive scans in same direction (+ rising, - falling)
    momentum: float = 0.0  # avg buzz delta over history window
    peak_rank: int | None = None  # best rank achieved in history window
    label: str | None = None  # narrative tag: HOT STREAK, BREAKOUT, FADING, etc.

    # Multi-window analysis
    windows: list[TrendWindow] = []  # short/medium/long time windows

    # Anomaly detection
    anomaly: AnomalyInfo | None = None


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
    """Show + buzz score + community discussion + optional trend."""

    show: Show
    buzz: BuzzScore
    discussion: DiscussionSummary | None = None
    trend: TrendInfo | None = None


class ScanResult(BaseModel):
    """Complete scan output."""

    scanned_at: datetime
    sources: list[str]
    show_count: int
    airing: list[ScoredShow] = []
    upcoming: list[ScoredShow] = []
