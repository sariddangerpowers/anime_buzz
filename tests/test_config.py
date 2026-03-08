"""Tests for config/settings.py — settings, weights, YAML loading."""

from pathlib import Path

import pytest

from config.settings import ScoringWeights, Settings


class TestScoringWeights:
    def test_defaults(self):
        w = ScoringWeights()
        assert w.airing_trending == 0.20
        assert w.airing_discussion_volume == 0.30
        assert w.upcoming_score == 0.00
        assert w.fallback_trending == 0.40

    def test_airing_weights_sum(self):
        w = ScoringWeights()
        total = (
            w.airing_trending
            + w.airing_popularity
            + w.airing_score
            + w.airing_favourites
            + w.airing_discussion_volume
            + w.airing_discussion_engagement
        )
        assert total == pytest.approx(1.0)

    def test_upcoming_weights_sum(self):
        w = ScoringWeights()
        total = (
            w.upcoming_trending
            + w.upcoming_popularity
            + w.upcoming_score
            + w.upcoming_favourites
            + w.upcoming_discussion_volume
            + w.upcoming_discussion_engagement
        )
        assert total == pytest.approx(1.0)

    def test_fallback_weights_sum(self):
        w = ScoringWeights()
        total = (
            w.fallback_trending
            + w.fallback_popularity
            + w.fallback_score
            + w.fallback_favourites
        )
        assert total == pytest.approx(1.0)


class TestSettings:
    def test_defaults(self):
        s = Settings()
        assert s.anilist_api_url == "https://graphql.anilist.co"
        assert s.reddit_rate_limit == 10
        assert s.default_airing_limit == 15
        assert isinstance(s.weights, ScoringWeights)

    def test_load_defaults_no_file(self):
        """load() with no config file should return defaults."""
        s = Settings.load(config_path=Path("nonexistent.yaml"))
        assert s.anilist_api_url == "https://graphql.anilist.co"

    def test_load_from_yaml(self, tmp_path):
        config = tmp_path / "config.yaml"
        config.write_text(
            "anilist_rate_limit: 45\nreddit_rate_limit: 5\n",
            encoding="utf-8",
        )
        s = Settings.load(config_path=config)
        assert s.anilist_rate_limit == 45
        assert s.reddit_rate_limit == 5
        # Other defaults preserved
        assert s.default_airing_limit == 15

    def test_load_empty_yaml(self, tmp_path):
        config = tmp_path / "config.yaml"
        config.write_text("", encoding="utf-8")
        s = Settings.load(config_path=config)
        # Should get all defaults
        assert s.anilist_api_url == "https://graphql.anilist.co"

    def test_subreddit_defaults(self):
        s = Settings()
        assert s.subreddit_min_subscribers == 500
        assert s.subreddit_cache_hours == 168

    def test_subreddit_from_yaml(self, tmp_path):
        config = tmp_path / "config.yaml"
        config.write_text(
            "subreddit_min_subscribers: 1000\nsubreddit_cache_hours: 72\n",
            encoding="utf-8",
        )
        s = Settings.load(config_path=config)
        assert s.subreddit_min_subscribers == 1000
        assert s.subreddit_cache_hours == 72

    def test_db_path_is_path(self):
        s = Settings()
        assert isinstance(s.db_path, Path)
