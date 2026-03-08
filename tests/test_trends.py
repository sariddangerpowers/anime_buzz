"""Tests for analysis/trends.py — direction, streaks, labels, windows, anomalies."""

import pytest

from analysis.trends import (
    ANOMALY_MIN_HISTORY,
    ANOMALY_Z_CRASH,
    ANOMALY_Z_SPIKE,
    ANOMALY_Z_SURGE,
    FALLING_THRESHOLD,
    RISING_THRESHOLD,
    _analyze_window,
    _assign_label,
    _classify_direction,
    _compute_streak,
    _subsample,
    analyze_show_history,
)
from models.trend import AnomalyInfo, TrendDirection, TrendWindow

from tests.factories import (
    make_anomaly,
    make_buzz,
    make_scan_result,
    make_scored_show,
    make_show,
    make_trend_info,
    make_trend_window,
)


# ── Direction classification ──


class TestClassifyDirection:
    def test_rising(self):
        assert _classify_direction(0.05, 0.5) == TrendDirection.RISING

    def test_falling(self):
        assert _classify_direction(-0.05, 0.5) == TrendDirection.FALLING

    def test_stable(self):
        assert _classify_direction(0.01, 0.5) == TrendDirection.STABLE

    def test_peaking_high_combined_rising(self):
        assert _classify_direction(0.05, 0.90) == TrendDirection.PEAKING

    def test_peaking_high_combined_stable(self):
        assert _classify_direction(0.01, 0.90) == TrendDirection.PEAKING

    def test_falling_overrides_high_combined(self):
        assert _classify_direction(-0.05, 0.90) == TrendDirection.FALLING

    def test_exactly_at_rising_threshold(self):
        # At threshold is not rising (must be > threshold)
        assert _classify_direction(RISING_THRESHOLD, 0.5) == TrendDirection.STABLE

    def test_just_above_rising_threshold(self):
        assert _classify_direction(RISING_THRESHOLD + 0.001, 0.5) == TrendDirection.RISING

    def test_zero_delta(self):
        assert _classify_direction(0.0, 0.5) == TrendDirection.STABLE


# ── Streak computation ──


class TestComputeStreak:
    def test_empty(self):
        assert _compute_streak([]) == 0

    def test_single_rising(self):
        assert _compute_streak([TrendDirection.RISING]) == 1

    def test_single_falling(self):
        assert _compute_streak([TrendDirection.FALLING]) == -1

    def test_single_stable(self):
        assert _compute_streak([TrendDirection.STABLE]) == 0

    def test_consecutive_rising(self):
        dirs = [TrendDirection.RISING, TrendDirection.RISING, TrendDirection.RISING]
        assert _compute_streak(dirs) == 3

    def test_rising_then_falling(self):
        dirs = [TrendDirection.RISING, TrendDirection.FALLING, TrendDirection.RISING]
        assert _compute_streak(dirs) == 1

    def test_consecutive_falling(self):
        dirs = [TrendDirection.FALLING, TrendDirection.FALLING]
        assert _compute_streak(dirs) == -2

    def test_peaking_counts_as_rising(self):
        dirs = [TrendDirection.PEAKING, TrendDirection.RISING, TrendDirection.PEAKING]
        assert _compute_streak(dirs) == 3

    def test_mixed_rising_peaking(self):
        dirs = [TrendDirection.RISING, TrendDirection.PEAKING, TrendDirection.STABLE]
        assert _compute_streak(dirs) == 2

    def test_stable_breaks_streak(self):
        dirs = [TrendDirection.RISING, TrendDirection.RISING, TrendDirection.STABLE, TrendDirection.RISING]
        assert _compute_streak(dirs) == 2


# ── Subsample ──


class TestSubsample:
    def test_short_list_unchanged(self):
        data = [1, 2, 3]
        assert _subsample(data, 5) == [1, 2, 3]

    def test_exact_target(self):
        data = list(range(10))
        assert _subsample(data, 10) == data

    def test_reduces_to_target(self):
        data = list(range(100))
        result = _subsample(data, 10)
        assert len(result) == 10
        assert result[0] == 0    # keeps first
        assert result[-1] == 99  # keeps last

    def test_preserves_order(self):
        data = list(range(50))
        result = _subsample(data, 5)
        assert result == sorted(result)


# ── Window analysis ──


class TestAnalyzeWindow:
    def test_empty_scores(self):
        assert _analyze_window([], 0.5, 1) is None

    def test_single_point(self):
        scores = [(0.4, 2)]
        w = _analyze_window(scores, 0.5, 1)
        assert w is not None
        assert w.buzz_change == pytest.approx(0.1)
        assert w.rank_change == 1  # climbed from 2 to 1

    def test_rising_window(self):
        # Scores newest first: 0.3, 0.2, 0.1
        scores = [(0.3, 3), (0.2, 4), (0.1, 5)]
        w = _analyze_window(scores, 0.5, 1)
        assert w.buzz_change == pytest.approx(0.4)  # 0.5 - 0.1
        assert w.rank_change == 4  # 5 -> 1

    def test_falling_window(self):
        scores = [(0.7, 1), (0.8, 1), (0.9, 1)]
        w = _analyze_window(scores, 0.4, 3)
        assert w.buzz_change == pytest.approx(-0.5)  # 0.4 - 0.9
        assert w.rank_change == -2  # 1 -> 3

    def test_scans_count(self):
        scores = [(0.5, 2)] * 5
        w = _analyze_window(scores, 0.5, 2)
        assert w.scans_in_window == 5


# ── Label assignment ──


class TestAssignLabel:
    def _label(self, **kwargs):
        defaults = {
            "direction": TrendDirection.RISING,
            "streak": 0,
            "momentum": 0.0,
            "combined": 0.5,
            "peak_rank": None,
            "current_rank": 5,
            "history_len": 5,
            "was_new_recently": False,
            "had_falling_before_rising": False,
            "windows": [],
            "anomaly": None,
        }
        defaults.update(kwargs)
        return _assign_label(**defaults)

    def test_surge_anomaly_overrides(self):
        anomaly = make_anomaly(anomaly_type="SURGE")
        assert self._label(anomaly=anomaly) == "SURGE"

    def test_spike_anomaly(self):
        anomaly = make_anomaly(anomaly_type="SPIKE")
        assert self._label(anomaly=anomaly) == "SPIKE"

    def test_crash_anomaly(self):
        anomaly = make_anomaly(anomaly_type="CRASH")
        assert self._label(anomaly=anomaly) == "CRASH"

    def test_record_high(self):
        anomaly = make_anomaly(anomaly_type="RECORD HIGH")
        assert self._label(anomaly=anomaly) == "RECORD HIGH"

    def test_hot_streak(self):
        assert self._label(streak=3) == "HOT STREAK"
        assert self._label(streak=5) == "HOT STREAK"

    def test_dominant(self):
        assert self._label(streak=3, combined=0.90) == "DOMINANT"

    def test_dominant_stable_at_top(self):
        assert self._label(
            direction=TrendDirection.STABLE,
            combined=0.90,
            current_rank=1,
            history_len=3,
        ) == "DOMINANT"

    def test_breakout(self):
        assert self._label(was_new_recently=True) == "BREAKOUT"

    def test_comeback(self):
        assert self._label(had_falling_before_rising=True) == "COMEBACK"

    def test_fading_was_top3(self):
        assert self._label(
            direction=TrendDirection.FALLING,
            streak=-3,
            peak_rank=2,
        ) == "FADING"

    def test_falling_off_not_top3(self):
        assert self._label(
            direction=TrendDirection.FALLING,
            streak=-3,
            peak_rank=10,
        ) == "FALLING OFF"

    def test_volatile(self):
        assert self._label(
            streak=0,
            momentum=0.06,
            history_len=5,
        ) == "VOLATILE"

    def test_no_label(self):
        assert self._label(
            direction=TrendDirection.STABLE,
            streak=0,
            momentum=0.01,
        ) is None

    def test_recovering_window_contradiction(self):
        short = make_trend_window(window="short", direction=TrendDirection.RISING)
        long = make_trend_window(window="long", direction=TrendDirection.FALLING)
        assert self._label(windows=[short, long]) == "RECOVERING"

    def test_cooling_off_window_contradiction(self):
        short = make_trend_window(window="short", direction=TrendDirection.FALLING)
        long = make_trend_window(window="long", direction=TrendDirection.RISING)
        assert self._label(windows=[short, long]) == "COOLING OFF"

    def test_anomaly_overrides_streak(self):
        """Anomaly labels should beat streak labels."""
        anomaly = make_anomaly(anomaly_type="SURGE")
        assert self._label(streak=5, anomaly=anomaly) == "SURGE"


# ── analyze_show_history ──


class TestAnalyzeShowHistory:
    def test_no_history(self):
        result = analyze_show_history(
            show_id=1, current_buzz=0.5, current_rank=3, history=[]
        )
        assert result["direction"] == TrendDirection.NEW
        assert result["streak"] == 0
        assert result["momentum"] == 0.0

    def test_single_scan_history(self):
        prev_show = make_scored_show(
            show=make_show(anilist_id=1),
            buzz=make_buzz(combined=0.4, rank=5),
        )
        prev_scan = make_scan_result(airing=[prev_show])

        result = analyze_show_history(
            show_id=1, current_buzz=0.5, current_rank=3, history=[prev_scan]
        )
        assert result["direction"] == TrendDirection.RISING
        assert len(result["buzz_values"]) == 1
        assert result["buzz_values"][0] == 0.4

    def test_show_not_in_history(self):
        """Show that wasn't in previous scans should be NEW."""
        other_show = make_scored_show(
            show=make_show(anilist_id=99),
            buzz=make_buzz(combined=0.8),
        )
        prev_scan = make_scan_result(airing=[other_show])

        result = analyze_show_history(
            show_id=1, current_buzz=0.5, current_rank=3, history=[prev_scan]
        )
        assert result["direction"] == TrendDirection.NEW

    def test_peak_rank_tracking(self):
        prev1 = make_scored_show(
            show=make_show(anilist_id=1),
            buzz=make_buzz(combined=0.6, rank=2),
        )
        prev2 = make_scored_show(
            show=make_show(anilist_id=1),
            buzz=make_buzz(combined=0.5, rank=5),
        )
        history = [
            make_scan_result(airing=[prev1]),
            make_scan_result(airing=[prev2]),
        ]

        result = analyze_show_history(
            show_id=1, current_buzz=0.7, current_rank=1, history=history
        )
        assert result["peak_rank"] == 1  # current rank is best

    def test_was_new_recently(self):
        prev = make_scored_show(
            show=make_show(anilist_id=1),
            buzz=make_buzz(combined=0.3),
            trend=make_trend_info(direction=TrendDirection.NEW),
        )
        history = [make_scan_result(airing=[prev])]

        result = analyze_show_history(
            show_id=1, current_buzz=0.5, current_rank=3, history=history
        )
        assert result["was_new_recently"] is True

    def test_falling_before_rising(self):
        prev = make_scored_show(
            show=make_show(anilist_id=1),
            buzz=make_buzz(combined=0.6),
            trend=make_trend_info(direction=TrendDirection.FALLING),
        )
        history = [make_scan_result(airing=[prev])]

        result = analyze_show_history(
            show_id=1, current_buzz=0.7, current_rank=2, history=history
        )
        assert result["had_falling_before_rising"] is True
