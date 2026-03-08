from abc import ABC, abstractmethod

from models.show import Show


class BaseScraper(ABC):
    """Abstract interface for all anime data scrapers."""

    @abstractmethod
    async def fetch_trending(self, limit: int = 20) -> list[Show]:
        """Fetch currently trending anime."""
        ...

    @abstractmethod
    async def fetch_show(self, title: str) -> Show | None:
        """Search for a specific show by title."""
        ...
