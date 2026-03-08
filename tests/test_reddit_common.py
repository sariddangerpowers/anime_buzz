"""Tests for scrapers/reddit_common.py — shared Reddit helpers."""

from models.show import ShowStatus
from scrapers.reddit_common import (
    aggregate_discussion,
    build_candidates,
    classify_thread,
    extract_working_title,
    normalize_title,
)
from tests.factories import make_thread


class TestBuildCandidates:
    def test_releasing_basic(self):
        candidates = build_candidates("Test Show", None, None, ShowStatus.RELEASING)
        queries = [q for q, _, _ in candidates]
        assert '"Test Show" episode discussion' in queries
        assert '"Test Show"' in queries

    def test_releasing_with_alt(self):
        candidates = build_candidates("Test Show", "Tesuto", None, ShowStatus.RELEASING)
        queries = [q for q, _, _ in candidates]
        assert '"Tesuto" episode discussion' in queries
        assert '"Tesuto"' in queries

    def test_releasing_with_alias_first(self):
        candidates = build_candidates("Show", "Alt", "Cached", ShowStatus.RELEASING)
        # Known alias should be first
        assert candidates[0][0] == '"Cached" episode discussion'

    def test_releasing_no_dup_when_alt_equals_title(self):
        candidates = build_candidates("Same", "Same", None, ShowStatus.RELEASING)
        queries = [q for q, _, _ in candidates]
        # Should not have duplicate entries for same title
        assert queries.count('"Same" episode discussion') == 1

    def test_not_yet_released(self):
        candidates = build_candidates("Upcoming", None, None, ShowStatus.NOT_YET_RELEASED)
        queries = [q for q, _, _ in candidates]
        # No "episode discussion" suffix for unreleased shows
        assert all("episode discussion" not in q for q in queries)
        assert '"Upcoming"' in queries

    def test_not_yet_released_sort_is_hot(self):
        candidates = build_candidates("Upcoming", None, None, ShowStatus.NOT_YET_RELEASED)
        for _, sort, _ in candidates:
            assert sort == "hot"

    def test_not_yet_released_time_is_month(self):
        candidates = build_candidates("Upcoming", None, None, ShowStatus.NOT_YET_RELEASED)
        for _, _, time_filter in candidates:
            assert time_filter == "month"

    def test_normalizes_unicode_in_candidates(self):
        candidates = build_candidates("Show\u2019s Name", None, None, ShowStatus.RELEASING)
        queries = [q for q, _, _ in candidates]
        # Unicode should be normalized
        assert any("Show's Name" in q for q in queries)


class TestExtractWorkingTitle:
    def test_strips_episode_discussion(self):
        assert extract_working_title('"Frieren" episode discussion') == "Frieren"

    def test_strips_quotes(self):
        assert extract_working_title('"Frieren"') == "Frieren"

    def test_plain_title(self):
        assert extract_working_title("Frieren") == "Frieren"


class TestAggregateDiscussion:
    def test_basic_aggregation(self):
        threads = [
            make_thread(thread_id="1", comment_count=100, upvotes=500, upvote_ratio=0.9, thread_type="episode_discussion"),
            make_thread(thread_id="2", comment_count=200, upvotes=800, upvote_ratio=0.95, thread_type="news"),
        ]
        summary, _ = aggregate_discussion("Test", threads, [])
        assert summary.threads_found == 2
        assert summary.total_comments == 300
        assert summary.total_upvotes == 1300

    def test_latest_episode_set(self):
        threads = [
            make_thread(thread_id="ep", thread_type="episode_discussion", comment_count=50),
            make_thread(thread_id="news", thread_type="news", comment_count=100),
        ]
        summary, _ = aggregate_discussion("Test", threads, [])
        assert summary.latest_episode_thread is not None
        assert summary.latest_episode_thread.thread_id == "ep"

    def test_hottest_thread_set(self):
        threads = [
            make_thread(thread_id="ep", thread_type="episode_discussion", comment_count=50),
            make_thread(thread_id="hot", thread_type="news", comment_count=500),
        ]
        summary, _ = aggregate_discussion("Test", threads, [])
        assert summary.hottest_thread is not None
        assert summary.hottest_thread.thread_id == "hot"

    def test_hottest_none_when_same_as_latest(self):
        threads = [
            make_thread(thread_id="ep", thread_type="episode_discussion", comment_count=500),
            make_thread(thread_id="other", thread_type="other", comment_count=10),
        ]
        summary, _ = aggregate_discussion("Test", threads, [])
        # hottest is "ep" which is also latest_episode, so hottest_thread should be None
        assert summary.hottest_thread is None

    def test_avg_upvote_ratio(self):
        threads = [
            make_thread(upvote_ratio=0.8, comment_count=10),
            make_thread(thread_id="b", upvote_ratio=1.0, comment_count=10),
        ]
        summary, _ = aggregate_discussion("Test", threads, [])
        assert summary.avg_upvote_ratio == 0.9

    def test_returns_none_working_title(self):
        threads = [make_thread()]
        _, working = aggregate_discussion("Test", threads, [])
        assert working is None
