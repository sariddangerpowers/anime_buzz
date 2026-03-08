"""Tests for AniListScraper._parse_media — pure parsing, no network calls."""

from scrapers.anilist import AniListScraper, STATUS_MAP


def _make_media(**overrides):
    """Minimal AniList media payload with sensible defaults."""
    base = {
        "id": 1,
        "idMal": 100,
        "title": {"romaji": "Test Anime", "english": "Test Anime EN", "native": "テスト"},
        "format": "TV",
        "status": "RELEASING",
        "season": "WINTER",
        "seasonYear": 2026,
        "episodes": 12,
        "nextAiringEpisode": None,
        "averageScore": 80,
        "meanScore": 78,
        "popularity": 50000,
        "trending": 150,
        "favourites": 2000,
        "genres": ["Action", "Fantasy"],
        "tags": [{"name": "Swords", "rank": 90}],
        "studios": {"nodes": [{"name": "Studio Test"}]},
        "coverImage": {"large": "https://img.example.com/cover.jpg"},
        "source": "MANGA",
    }
    base.update(overrides)
    return base


class TestParseMediaMinimal:
    def test_minimal_payload(self):
        """Parser handles a near-empty payload without crashing."""
        data = {"id": 42, "title": {}}
        scraper = AniListScraper()
        show = scraper._parse_media(data)
        assert show.anilist_id == 42
        assert show.title_romaji == "Unknown"
        assert show.title_english is None
        assert show.format == "UNKNOWN"

    def test_null_nested_objects(self):
        """Null studios, tags, coverImage handled gracefully."""
        data = {
            "id": 1,
            "title": {"romaji": "X"},
            "studios": None,
            "tags": None,
            "coverImage": None,
        }
        scraper = AniListScraper()
        show = scraper._parse_media(data)
        assert show.studios == []
        assert show.tags == []
        assert show.cover_image is None


class TestParseMediaFull:
    def test_full_payload(self):
        data = _make_media()
        scraper = AniListScraper()
        show = scraper._parse_media(data)
        assert show.anilist_id == 1
        assert show.mal_id == 100
        assert show.title_romaji == "Test Anime"
        assert show.title_english == "Test Anime EN"
        assert show.title_native == "テスト"
        assert show.format == "TV"
        assert show.season == "WINTER"
        assert show.season_year == 2026
        assert show.episodes == 12
        assert show.average_score == 80
        assert show.mean_score == 78
        assert show.popularity == 50000
        assert show.trending == 150
        assert show.favourites == 2000
        assert show.genres == ["Action", "Fantasy"]
        assert show.tags == ["Swords"]
        assert show.studios == ["Studio Test"]
        assert show.cover_image == "https://img.example.com/cover.jpg"
        assert show.source_material == "MANGA"


class TestStatusMapping:
    def test_releasing(self):
        show = AniListScraper()._parse_media(_make_media(status="RELEASING"))
        assert show.status.value == "RELEASING"

    def test_not_yet_released(self):
        show = AniListScraper()._parse_media(_make_media(status="NOT_YET_RELEASED"))
        assert show.status.value == "NOT_YET_RELEASED"

    def test_finished(self):
        show = AniListScraper()._parse_media(_make_media(status="FINISHED"))
        assert show.status.value == "FINISHED"

    def test_unknown_status_defaults_releasing(self):
        show = AniListScraper()._parse_media(_make_media(status="HIATUS"))
        assert show.status.value == "RELEASING"


class TestNextAiring:
    def test_next_airing_parsed(self):
        data = _make_media(
            nextAiringEpisode={"episode": 5, "airingAt": 1741392000}
        )
        show = AniListScraper()._parse_media(data)
        assert show.current_episode == 4
        assert show.next_airing_episode == 5
        assert show.next_airing_at is not None

    def test_no_next_airing(self):
        data = _make_media(nextAiringEpisode=None)
        show = AniListScraper()._parse_media(data)
        assert show.current_episode is None
        assert show.next_airing_episode is None
        assert show.next_airing_at is None

    def test_episode_1_gives_current_0(self):
        data = _make_media(nextAiringEpisode={"episode": 1, "airingAt": 1741392000})
        show = AniListScraper()._parse_media(data)
        assert show.current_episode == 0


class TestMissingFields:
    def test_no_mal_id(self):
        data = _make_media(idMal=None)
        show = AniListScraper()._parse_media(data)
        assert show.mal_id is None

    def test_no_average_score(self):
        data = _make_media(averageScore=None)
        show = AniListScraper()._parse_media(data)
        assert show.average_score is None

    def test_no_episodes(self):
        data = _make_media(episodes=None)
        show = AniListScraper()._parse_media(data)
        assert show.episodes is None
