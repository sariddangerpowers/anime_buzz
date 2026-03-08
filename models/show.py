from datetime import datetime
from enum import Enum

from pydantic import BaseModel


class ShowStatus(str, Enum):
    RELEASING = "RELEASING"
    NOT_YET_RELEASED = "NOT_YET_RELEASED"
    FINISHED = "FINISHED"


class Show(BaseModel):
    """Canonical anime representation, normalized from any source."""

    anilist_id: int
    mal_id: int | None = None
    title_romaji: str
    title_english: str | None = None
    title_native: str | None = None
    format: str = "UNKNOWN"
    status: ShowStatus = ShowStatus.RELEASING
    season: str | None = None
    season_year: int | None = None
    episodes: int | None = None
    current_episode: int | None = None
    next_airing_episode: int | None = None
    next_airing_at: datetime | None = None
    average_score: int | None = None
    mean_score: int | None = None
    popularity: int = 0
    trending: int = 0
    favourites: int = 0
    genres: list[str] = []
    tags: list[str] = []
    studios: list[str] = []
    cover_image: str | None = None
    source_material: str | None = None
    fetched_at: datetime
