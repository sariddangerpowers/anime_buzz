"""Tests for output/formatter.py — JSON output and rich table rendering."""

import json

from rich.console import Console

from output.formatter import _format_windows, to_json, to_rich_table
from models.trend import ScanResult, TrendDirection

from tests.factories import (
    make_anomaly,
    make_buzz,
    make_comment,
    make_discussion,
    make_scan_result,
    make_scored_show,
    make_show,
    make_trend_info,
    make_trend_window,
)


class TestToJson:
    def test_empty_scan(self):
        scan = make_scan_result()
        result = to_json(scan)
        data = json.loads(result)
        assert data["show_count"] == 0
        assert data["airing"] == []

    def test_roundtrip(self):
        show = make_scored_show(
            show=make_show(title_english="Test"),
            discussion=make_discussion(),
        )
        scan = make_scan_result(airing=[show], show_count=1)
        json_str = to_json(scan)
        restored = ScanResult.model_validate_json(json_str)
        assert restored.airing[0].show.title_english == "Test"

    def test_includes_trend_data(self):
        show = make_scored_show(
            trend=make_trend_info(label="HOT STREAK"),
        )
        scan = make_scan_result(airing=[show])
        data = json.loads(to_json(scan))
        assert data["airing"][0]["trend"]["label"] == "HOT STREAK"


class TestFormatWindows:
    def test_no_trend(self):
        assert _format_windows(None) == ""

    def test_no_windows(self):
        trend = make_trend_info(windows=[])
        assert _format_windows(trend) == ""

    def test_single_window(self):
        trend = make_trend_info(
            windows=[make_trend_window(window="short", direction=TrendDirection.RISING)]
        )
        result = _format_windows(trend)
        assert "S:" in result

    def test_multiple_windows(self):
        trend = make_trend_info(
            windows=[
                make_trend_window(window="short", direction=TrendDirection.RISING),
                make_trend_window(window="medium", direction=TrendDirection.STABLE),
                make_trend_window(window="long", direction=TrendDirection.FALLING),
            ]
        )
        result = _format_windows(trend)
        assert "S:" in result
        assert "M:" in result
        assert "L:" in result


class TestToRichTable:
    def test_renders_without_error(self):
        shows = [make_scored_show()]
        console = Console(file=None, force_terminal=True, width=120)
        to_rich_table(shows, console=console)  # should not raise

    def test_renders_with_trend(self):
        shows = [
            make_scored_show(
                trend=make_trend_info(label="HOT STREAK", rank_delta=2),
            )
        ]
        console = Console(file=None, force_terminal=True, width=120)
        to_rich_table(shows, console=console)

    def test_renders_with_discussion(self):
        shows = [
            make_scored_show(
                discussion=make_discussion(
                    threads_found=2,
                    total_comments=5000,
                    top_voices=[make_comment(body="Great episode!", score=1000)],
                ),
            )
        ]
        console = Console(file=None, force_terminal=True, width=120)
        to_rich_table(shows, console=console)

    def test_renders_with_windows(self):
        shows = [
            make_scored_show(
                trend=make_trend_info(
                    windows=[
                        make_trend_window(window="short"),
                        make_trend_window(window="medium"),
                    ],
                ),
            )
        ]
        console = Console(file=None, force_terminal=True, width=120)
        to_rich_table(shows, console=console)

    def test_renders_with_anomaly(self):
        shows = [
            make_scored_show(
                trend=make_trend_info(
                    anomaly=make_anomaly(anomaly_type="SURGE", detail="Big jump"),
                ),
            )
        ]
        console = Console(file=None, force_terminal=True, width=120)
        to_rich_table(shows, console=console)

    def test_empty_list(self):
        console = Console(file=None, force_terminal=True, width=120)
        to_rich_table([], console=console)
