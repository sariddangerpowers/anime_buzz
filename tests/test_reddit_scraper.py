"""Tests for scrapers/reddit.py — thread classification, title normalization.

Only tests pure logic functions. No network calls.
"""

from scrapers.reddit_common import classify_thread as _classify_thread, normalize_title as _normalize_title


class TestClassifyThread:
    def test_episode_discussion(self):
        assert _classify_thread("[Spoilers] Show Name - Episode 12 discussion") == "episode_discussion"

    def test_episode_with_number(self):
        assert _classify_thread("Show Name Episode 5") == "episode_discussion"

    def test_trailer(self):
        assert _classify_thread("New PV for upcoming anime") == "trailer"
        assert _classify_thread("Official Trailer Released!") == "trailer"
        assert _classify_thread("Show Name Teaser Visual") == "trailer"

    def test_news_visual(self):
        assert _classify_thread("New Key Visual Released") == "news"

    def test_news_announcement(self):
        assert _classify_thread("Season 2 Announced!") == "news"

    def test_news_poster(self):
        assert _classify_thread("Official Poster Revealed") == "news"

    def test_other(self):
        assert _classify_thread("I just finished watching this show") == "other"

    def test_empty_title(self):
        assert _classify_thread("") == "other"

    def test_case_insensitive(self):
        assert _classify_thread("EPISODE 1 DISCUSSION") == "episode_discussion"
        assert _classify_thread("TRAILER") == "trailer"


class TestNormalizeTitle:
    def test_right_single_quote(self):
        assert _normalize_title("Show\u2019s Name") == "Show's Name"

    def test_left_single_quote(self):
        assert _normalize_title("\u2018quoted\u2019") == "'quoted'"

    def test_double_quotes(self):
        assert _normalize_title("\u201chello\u201d") == '"hello"'

    def test_em_dash(self):
        assert _normalize_title("Title \u2014 Subtitle") == "Title - Subtitle"

    def test_en_dash(self):
        assert _normalize_title("Title \u2013 Subtitle") == "Title - Subtitle"

    def test_multiplication_sign(self):
        assert _normalize_title("Show \u00d7 Crossover") == "Show x Crossover"

    def test_no_unicode(self):
        assert _normalize_title("Normal Title") == "Normal Title"

    def test_multiple_replacements(self):
        title = "Show\u2019s \u201cGreat\u201d Arc \u2014 Part 2"
        result = _normalize_title(title)
        assert result == 'Show\'s "Great" Arc - Part 2'
