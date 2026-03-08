"""Tests for JikanScraper._parse_anime — pure parsing, no network calls."""

from scrapers.jikan import JikanScraper, STATUS_MAP


def _make_jikan_data(**overrides):
    """Minimal Jikan anime response payload."""
    base = {
        "mal_id": 50,
        "title": "Test Anime",
        "title_english": "Test Anime English",
        "titles": [
            {"type": "Default", "title": "Test Anime Romaji"},
            {"type": "Japanese", "title": "テストアニメ"},
        ],
        "type": "TV",
        "status": "Currently Airing",
        "season": "winter",
        "year": 2026,
        "episodes": 24,
        "score": 8.5,
        "members": 100000,
        "favorites": 3000,
        "genres": [{"name": "Action"}, {"name": "Adventure"}],
        "studios": [{"name": "Studio A"}],
        "images": {"jpg": {"large_image_url": "https://cdn.example.com/img.jpg"}},
        "source": "Manga",
    }
    base.update(overrides)
    return base


class TestTitleExtraction:
    def test_romaji_from_default_title_type(self):
        data = _make_jikan_data()
        show = JikanScraper()._parse_anime(data)
        assert show.title_romaji == "Test Anime Romaji"

    def test_english_title(self):
        data = _make_jikan_data()
        show = JikanScraper()._parse_anime(data)
        assert show.title_english == "Test Anime English"

    def test_no_english_title(self):
        data = _make_jikan_data(title_english=None)
        show = JikanScraper()._parse_anime(data)
        assert show.title_english is None

    def test_fallback_to_title_when_no_default_in_titles(self):
        data = _make_jikan_data(titles=[])
        show = JikanScraper()._parse_anime(data)
        # Falls back to data["title"]
        assert show.title_romaji == "Test Anime"


class TestStatusMapping:
    def test_currently_airing(self):
        show = JikanScraper()._parse_anime(_make_jikan_data(status="Currently Airing"))
        assert show.status.value == "RELEASING"

    def test_not_yet_aired(self):
        show = JikanScraper()._parse_anime(_make_jikan_data(status="Not yet aired"))
        assert show.status.value == "NOT_YET_RELEASED"

    def test_finished_airing(self):
        show = JikanScraper()._parse_anime(_make_jikan_data(status="Finished Airing"))
        assert show.status.value == "FINISHED"

    def test_unknown_status_defaults_releasing(self):
        show = JikanScraper()._parse_anime(_make_jikan_data(status="On Hiatus"))
        assert show.status.value == "RELEASING"


class TestScoreConversion:
    def test_score_multiplied_by_10(self):
        """Jikan score is 1-10, our model expects 1-100."""
        show = JikanScraper()._parse_anime(_make_jikan_data(score=8.5))
        assert show.average_score == 85

    def test_no_score(self):
        show = JikanScraper()._parse_anime(_make_jikan_data(score=None))
        assert show.average_score is None

    def test_zero_score_treated_as_none(self):
        show = JikanScraper()._parse_anime(_make_jikan_data(score=0))
        assert show.average_score is None


class TestStudiosAndGenres:
    def test_studios_extracted(self):
        data = _make_jikan_data(studios=[{"name": "MAPPA"}, {"name": "Bones"}])
        show = JikanScraper()._parse_anime(data)
        assert show.studios == ["MAPPA", "Bones"]

    def test_genres_extracted(self):
        data = _make_jikan_data(genres=[{"name": "Sci-Fi"}, {"name": "Drama"}])
        show = JikanScraper()._parse_anime(data)
        assert show.genres == ["Sci-Fi", "Drama"]

    def test_empty_studios(self):
        show = JikanScraper()._parse_anime(_make_jikan_data(studios=[]))
        assert show.studios == []

    def test_empty_genres(self):
        show = JikanScraper()._parse_anime(_make_jikan_data(genres=[]))
        assert show.genres == []

    def test_skips_nameless_studios(self):
        data = _make_jikan_data(studios=[{"name": "Good"}, {"name": ""}])
        show = JikanScraper()._parse_anime(data)
        assert show.studios == ["Good"]


class TestOtherFields:
    def test_mal_id(self):
        show = JikanScraper()._parse_anime(_make_jikan_data(mal_id=12345))
        assert show.mal_id == 12345

    def test_anilist_id_always_zero(self):
        show = JikanScraper()._parse_anime(_make_jikan_data())
        assert show.anilist_id == 0

    def test_season_uppercased(self):
        show = JikanScraper()._parse_anime(_make_jikan_data(season="spring"))
        assert show.season == "SPRING"

    def test_no_season(self):
        show = JikanScraper()._parse_anime(_make_jikan_data(season=None))
        assert show.season is None

    def test_cover_image(self):
        show = JikanScraper()._parse_anime(_make_jikan_data())
        assert show.cover_image == "https://cdn.example.com/img.jpg"
