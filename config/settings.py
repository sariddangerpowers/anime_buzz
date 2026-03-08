from pathlib import Path

import yaml
from pydantic import BaseModel
from pydantic_settings import BaseSettings


class ScoringWeights(BaseModel):
    """Weight profiles for buzz score computation."""

    # Airing shows
    airing_trending: float = 0.20
    airing_popularity: float = 0.10
    airing_score: float = 0.10
    airing_favourites: float = 0.05
    airing_discussion_volume: float = 0.30
    airing_discussion_engagement: float = 0.25

    # Upcoming shows (pre-release)
    upcoming_trending: float = 0.25
    upcoming_popularity: float = 0.25
    upcoming_score: float = 0.00
    upcoming_favourites: float = 0.10
    upcoming_discussion_volume: float = 0.25
    upcoming_discussion_engagement: float = 0.15

    # Fallback (no Reddit data available)
    fallback_trending: float = 0.40
    fallback_popularity: float = 0.25
    fallback_score: float = 0.20
    fallback_favourites: float = 0.15


class Settings(BaseSettings):
    """Application settings with sensible defaults for zero-config MVP."""

    # AniList
    anilist_api_url: str = "https://graphql.anilist.co"
    anilist_rate_limit: int = 90

    # Reddit
    reddit_user_agent: str = "animescraper/0.1 (educational anime trend tracking project)"
    reddit_rate_limit: int = 10

    # Scanning defaults
    default_airing_limit: int = 15
    default_upcoming_limit: int = 10
    default_comment_limit: int = 10

    # Scoring
    weights: ScoringWeights = ScoringWeights()

    # Subreddit discovery
    subreddit_min_subscribers: int = 500
    subreddit_cache_hours: int = 168

    # Storage
    db_path: Path = Path("data/animescraper.db")

    @classmethod
    def load(cls, config_path: Path | None = None) -> "Settings":
        """Load settings from YAML config file, falling back to defaults."""
        if config_path and config_path.exists():
            with open(config_path, encoding="utf-8") as f:
                data = yaml.safe_load(f) or {}
            return cls(**data)

        default = Path("config/config.yaml")
        if default.exists():
            with open(default, encoding="utf-8") as f:
                data = yaml.safe_load(f) or {}
            return cls(**data)

        return cls()
