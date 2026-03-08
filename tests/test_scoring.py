"""Tests for analysis/scoring.py — buzz score computation."""

from analysis.scoring import (
    AIRING_WEIGHTS,
    FALLBACK_WEIGHTS,
    UPCOMING_WEIGHTS,
    _min_max_normalize,
    _weights_from_config,
    score_shows,
)
from config.settings import ScoringWeights
from models.show import ShowStatus

from tests.factories import make_discussion, make_show


# ── Min-max normalization ──


class TestMinMaxNormalize:
    def test_empty_list(self):
        assert _min_max_normalize([]) == []

    def test_single_value(self):
        result = _min_max_normalize([5.0])
        assert result == [0.5]

    def test_all_equal(self):
        result = _min_max_normalize([3.0, 3.0, 3.0])
        assert result == [0.5, 0.5, 0.5]

    def test_two_values(self):
        result = _min_max_normalize([0.0, 10.0])
        assert result == [0.0, 1.0]

    def test_typical_range(self):
        result = _min_max_normalize([10.0, 50.0, 100.0])
        assert result[0] == 0.0
        assert result[1] == pytest.approx(40.0 / 90.0)
        assert result[2] == 1.0

    def test_preserves_order(self):
        values = [5.0, 1.0, 10.0, 3.0]
        result = _min_max_normalize(values)
        assert result[2] == 1.0  # max
        assert result[1] == 0.0  # min

    def test_negative_values(self):
        result = _min_max_normalize([-10.0, 0.0, 10.0])
        assert result[0] == 0.0
        assert result[1] == 0.5
        assert result[2] == 1.0


import pytest


# ── Weight profiles ──


class TestWeightProfiles:
    def test_airing_weights_sum_to_one(self):
        assert sum(AIRING_WEIGHTS.values()) == pytest.approx(1.0)

    def test_upcoming_weights_sum_to_one(self):
        assert sum(UPCOMING_WEIGHTS.values()) == pytest.approx(1.0)

    def test_fallback_weights_sum_to_one(self):
        assert sum(FALLBACK_WEIGHTS.values()) == pytest.approx(1.0)

    def test_fallback_has_no_discussion(self):
        assert FALLBACK_WEIGHTS["discussion_volume"] == 0.0
        assert FALLBACK_WEIGHTS["discussion_engagement"] == 0.0

    def test_upcoming_has_no_score(self):
        assert UPCOMING_WEIGHTS["score"] == 0.0

    def test_airing_discussion_dominant(self):
        disc_weight = AIRING_WEIGHTS["discussion_volume"] + AIRING_WEIGHTS["discussion_engagement"]
        assert disc_weight > 0.5


# ── score_shows function ──


class TestScoreShows:
    def test_empty_list(self):
        assert score_shows([]) == []

    def test_single_show_no_discussion(self):
        shows = [make_show()]
        result = score_shows(shows)
        assert len(result) == 1
        assert result[0].buzz.rank == 1
        assert result[0].buzz.combined > 0.0

    def test_single_show_all_signals_neutral(self):
        """Single show gets 0.5 for all normalized signals (all-equal case)."""
        shows = [make_show()]
        result = score_shows(shows)
        assert result[0].buzz.trending_signal == 0.5
        assert result[0].buzz.popularity_signal == 0.5

    def test_ranking_order(self):
        """Higher trending/popularity should rank higher."""
        shows = [
            make_show(anilist_id=1, trending=10, popularity=100),
            make_show(anilist_id=2, trending=100, popularity=10000),
            make_show(anilist_id=3, trending=50, popularity=5000),
        ]
        result = score_shows(shows)
        assert result[0].buzz.rank == 1
        assert result[1].buzz.rank == 2
        assert result[2].buzz.rank == 3
        # Highest trending+popularity should be #1
        assert result[0].show.anilist_id == 2

    def test_with_discussion_data(self):
        shows = [
            make_show(anilist_id=1, trending=100),
            make_show(anilist_id=2, trending=100),
        ]
        discussions = {
            1: make_discussion(total_comments=5000, avg_upvote_ratio=0.95, threads_found=3),
            2: make_discussion(total_comments=100, avg_upvote_ratio=0.80, threads_found=1),
        }
        result = score_shows(shows, discussions=discussions)
        # Show with more discussion should rank higher (discussion is heavily weighted)
        assert result[0].show.anilist_id == 1

    def test_uses_fallback_weights_without_discussion(self):
        """Shows without discussion data should use fallback weights."""
        shows = [make_show(anilist_id=1), make_show(anilist_id=2)]
        result = score_shows(shows)
        # Both have no discussion, so fallback weights are used
        # Discussion signals should be 0.5 (normalized single value) but weighted at 0
        assert result[0].buzz.discussion_volume_signal == 0.5

    def test_uses_upcoming_weights(self):
        shows = [
            make_show(anilist_id=1, status=ShowStatus.NOT_YET_RELEASED, average_score=90),
            make_show(anilist_id=2, status=ShowStatus.NOT_YET_RELEASED, average_score=50),
        ]
        discussions = {
            1: make_discussion(threads_found=2, total_comments=500),
            2: make_discussion(threads_found=1, total_comments=100),
        }
        result = score_shows(shows, discussions=discussions)
        # Score weight is 0 for upcoming, so score difference shouldn't matter much
        # Discussion and trending/popularity should drive ranking

    def test_custom_weights(self):
        shows = [
            make_show(anilist_id=1, trending=10, popularity=100000),
            make_show(anilist_id=2, trending=10000, popularity=100),
        ]
        # Custom weights: only care about trending
        custom = {
            "trending": 1.0,
            "popularity": 0.0,
            "score": 0.0,
            "favourites": 0.0,
            "discussion_volume": 0.0,
            "discussion_engagement": 0.0,
        }
        result = score_shows(shows, custom_weights=custom)
        assert result[0].show.anilist_id == 2  # highest trending

    def test_discussion_attached_to_scored_show(self):
        shows = [make_show(anilist_id=1)]
        disc = make_discussion(show_title="Test")
        result = score_shows(shows, discussions={1: disc})
        assert result[0].discussion is not None
        assert result[0].discussion.show_title == "Test"

    def test_voice_count_populated(self):
        shows = [make_show()]
        from tests.factories import make_comment
        disc = make_discussion(
            threads_found=1,
            top_voices=[make_comment(), make_comment(author="user2")],
        )
        result = score_shows(shows, discussions={1: disc})
        assert result[0].buzz.voice_count == 2

    def test_combined_score_bounded(self):
        """Combined score should be between 0 and 1."""
        shows = [
            make_show(anilist_id=i, trending=i * 100, popularity=i * 1000)
            for i in range(1, 10)
        ]
        result = score_shows(shows)
        for s in result:
            assert 0.0 <= s.buzz.combined <= 1.0

    def test_ranks_are_sequential(self):
        shows = [make_show(anilist_id=i) for i in range(1, 6)]
        result = score_shows(shows)
        ranks = [s.buzz.rank for s in result]
        assert ranks == [1, 2, 3, 4, 5]


# ── ScoringWeights config integration ──


class TestScoringWeightsConfig:
    def test_weights_from_config_defaults_match_constants(self):
        """Default ScoringWeights should produce identical dicts to the constants."""
        sw = ScoringWeights()
        airing, upcoming, fallback = _weights_from_config(sw)
        assert airing == AIRING_WEIGHTS
        assert upcoming == UPCOMING_WEIGHTS
        assert fallback == FALLBACK_WEIGHTS

    def test_scoring_weights_param_changes_result(self):
        """Passing a ScoringWeights with trending=1.0 should favor trending."""
        sw = ScoringWeights(
            airing_trending=1.0,
            airing_popularity=0.0,
            airing_score=0.0,
            airing_favourites=0.0,
            airing_discussion_volume=0.0,
            airing_discussion_engagement=0.0,
        )
        shows = [
            make_show(anilist_id=1, trending=10, popularity=100000),
            make_show(anilist_id=2, trending=10000, popularity=100),
        ]
        discussions = {
            1: make_discussion(threads_found=1, total_comments=5000),
            2: make_discussion(threads_found=1, total_comments=100),
        }
        result = score_shows(shows, discussions=discussions, scoring_weights=sw)
        # Higher trending should win despite lower discussion
        assert result[0].show.anilist_id == 2

    def test_custom_weights_still_override_scoring_weights(self):
        """custom_weights param takes precedence over scoring_weights."""
        sw = ScoringWeights(airing_trending=1.0)
        custom = {
            "trending": 0.0,
            "popularity": 1.0,
            "score": 0.0,
            "favourites": 0.0,
            "discussion_volume": 0.0,
            "discussion_engagement": 0.0,
        }
        shows = [
            make_show(anilist_id=1, trending=10000, popularity=100),
            make_show(anilist_id=2, trending=10, popularity=100000),
        ]
        result = score_shows(shows, custom_weights=custom, scoring_weights=sw)
        assert result[0].show.anilist_id == 2  # highest popularity wins
