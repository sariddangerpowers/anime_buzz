"""Tests for analysis/summarizer.py — prompt building and mock LLM."""

import pytest

from analysis.summarizer import MockLLMClient, Summarizer

from tests.factories import (
    make_buzz,
    make_comment,
    make_discussion,
    make_scan_result,
    make_scored_show,
    make_show,
    make_thread,
    make_trend_info,
    make_trend_window,
    make_anomaly,
)
from models.show import ShowStatus
from models.trend import TrendDirection


class TestMockLLMClient:
    async def test_returns_prompt(self):
        client = MockLLMClient()
        result = await client.complete("test prompt", system="sys")
        assert "test prompt" in result
        assert "MOCK LLM RESPONSE" in result

    async def test_includes_char_counts(self):
        client = MockLLMClient()
        result = await client.complete("hello", system="world")
        assert "5 chars" in result  # len("hello") and len("world")


class TestSummarizerPromptBuilding:
    def test_empty_scan(self):
        s = Summarizer()
        scan = make_scan_result()
        prompt = s.build_prompt(scan)
        assert "Anime Trend Report" in prompt
        assert "anilist, reddit" in prompt

    def test_airing_section(self):
        s = Summarizer()
        show = make_scored_show(
            show=make_show(title_english="Test Show", trending=500, popularity=50000),
            buzz=make_buzz(combined=0.85, rank=1),
        )
        scan = make_scan_result(airing=[show], show_count=1)
        prompt = s.build_prompt(scan)
        assert "Currently Airing" in prompt
        assert "Test Show" in prompt
        assert "#1" in prompt
        assert "0.85" in prompt

    def test_upcoming_section(self):
        s = Summarizer()
        show = make_scored_show(
            show=make_show(
                anilist_id=2,
                title_english="Future Show",
                status=ShowStatus.NOT_YET_RELEASED,
            ),
            buzz=make_buzz(combined=0.70, rank=1),
        )
        scan = make_scan_result(upcoming=[show], show_count=1)
        prompt = s.build_prompt(scan)
        assert "Upcoming" in prompt
        assert "Future Show" in prompt
        assert "Hype" in prompt

    def test_includes_anilist_metrics(self):
        s = Summarizer()
        show = make_scored_show(
            show=make_show(trending=999, popularity=50000, average_score=85, favourites=2000),
        )
        scan = make_scan_result(airing=[show])
        prompt = s.build_prompt(scan)
        assert "999" in prompt
        assert "50,000" in prompt
        assert "85/100" in prompt
        assert "2,000" in prompt

    def test_includes_episode_info(self):
        s = Summarizer()
        show = make_scored_show(
            show=make_show(current_episode=12, episodes=24),
        )
        scan = make_scan_result(airing=[show])
        prompt = s.build_prompt(scan)
        assert "12/24" in prompt

    def test_includes_trend_info(self):
        s = Summarizer()
        show = make_scored_show(
            trend=make_trend_info(
                label="HOT STREAK",
                streak=4,
                momentum=0.03,
                buzz_delta=0.05,
                rank_delta=2,
            ),
        )
        scan = make_scan_result(airing=[show])
        prompt = s.build_prompt(scan)
        assert "HOT STREAK" in prompt
        assert "+0.050" in prompt or "+0.05" in prompt

    def test_includes_window_data(self):
        s = Summarizer()
        show = make_scored_show(
            trend=make_trend_info(
                windows=[
                    make_trend_window(window="short", direction=TrendDirection.RISING),
                    make_trend_window(window="long", direction=TrendDirection.FALLING),
                ],
            ),
        )
        scan = make_scan_result(airing=[show])
        prompt = s.build_prompt(scan)
        assert "3h" in prompt
        assert "48h" in prompt

    def test_includes_anomaly(self):
        s = Summarizer()
        show = make_scored_show(
            trend=make_trend_info(
                anomaly=make_anomaly(anomaly_type="SURGE", detail="Big jump!"),
            ),
        )
        scan = make_scan_result(airing=[show])
        prompt = s.build_prompt(scan)
        assert "SURGE" in prompt
        assert "Big jump!" in prompt

    def test_includes_reddit_data(self):
        s = Summarizer()
        ep_thread = make_thread(
            title="Episode 12 Discussion",
            comment_count=5000,
            upvote_ratio=0.97,
        )
        show = make_scored_show(
            discussion=make_discussion(
                threads_found=3,
                total_comments=8000,
                avg_upvote_ratio=0.95,
                latest_episode_thread=ep_thread,
            ),
        )
        scan = make_scan_result(airing=[show])
        prompt = s.build_prompt(scan)
        assert "8,000 comments" in prompt
        assert "3 thread(s)" in prompt
        assert "Episode 12 Discussion" in prompt

    def test_includes_community_voices(self):
        s = Summarizer()
        voices = [
            make_comment(body="This was incredible!", score=3000, author="fan1"),
            make_comment(body="Animation was top tier", score=2000, author="fan2"),
        ]
        show = make_scored_show(
            discussion=make_discussion(
                threads_found=1,
                total_comments=500,
                top_voices=voices,
            ),
        )
        scan = make_scan_result(airing=[show])
        prompt = s.build_prompt(scan)
        assert "This was incredible!" in prompt
        assert "3,000 pts" in prompt
        assert "u/fan1" in prompt

    def test_truncates_long_voices(self):
        s = Summarizer()
        long_comment = make_comment(body="x" * 300, score=100)
        show = make_scored_show(
            discussion=make_discussion(
                threads_found=1,
                total_comments=100,
                top_voices=[long_comment],
            ),
        )
        scan = make_scan_result(airing=[show])
        prompt = s.build_prompt(scan)
        assert "..." in prompt

    def test_no_discussion_fallback(self):
        s = Summarizer()
        show = make_scored_show()
        scan = make_scan_result(airing=[show])
        prompt = s.build_prompt(scan)
        assert "No discussion data found" in prompt

    def test_includes_genres(self):
        s = Summarizer()
        show = make_scored_show(
            show=make_show(genres=["Action", "Fantasy", "Sci-Fi"]),
        )
        scan = make_scan_result(airing=[show])
        prompt = s.build_prompt(scan)
        assert "Action" in prompt
        assert "Fantasy" in prompt


class TestSummarizerDryRun:
    async def test_dry_run_returns_metadata(self):
        s = Summarizer()
        scan = make_scan_result(
            airing=[make_scored_show()],
            show_count=1,
            sources=["anilist"],
        )
        result = await s.summarize_dry_run(scan)
        assert "system_prompt" in result
        assert "user_prompt" in result
        assert result["show_count"] == 1
        assert result["sources"] == ["anilist"]
        assert result["prompt_length"] > 0
        assert result["system_length"] > 0


class TestSummarizerSummarize:
    async def test_summarize_with_mock(self):
        s = Summarizer(client=MockLLMClient())
        scan = make_scan_result(airing=[make_scored_show()])
        result = await s.summarize(scan)
        assert "MOCK LLM RESPONSE" in result
        assert "Anime Trend Report" in result
