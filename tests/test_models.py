"""Tests for all Pydantic models — serialization, defaults, enums."""

from datetime import datetime, timezone

from models.discussion import Comment, DiscussionSummary, RedditThread
from models.show import Show, ShowStatus
from models.trend import (
    AnomalyInfo,
    BuzzScore,
    ScanResult,
    ScoredShow,
    TrendDirection,
    TrendInfo,
    TrendWindow,
)

from tests.factories import (
    make_anomaly,
    make_buzz,
    make_comment,
    make_discussion,
    make_scan_result,
    make_scored_show,
    make_show,
    make_thread,
    make_trend_info,
    make_trend_window,
)


# ── ShowStatus enum ──


class TestShowStatus:
    def test_values(self):
        assert ShowStatus.RELEASING == "RELEASING"
        assert ShowStatus.NOT_YET_RELEASED == "NOT_YET_RELEASED"
        assert ShowStatus.FINISHED == "FINISHED"

    def test_all_values_covered(self):
        assert len(ShowStatus) == 3


# ── TrendDirection enum ──


class TestTrendDirection:
    def test_values(self):
        assert TrendDirection.RISING == "RISING"
        assert TrendDirection.PEAKING == "PEAKING"
        assert TrendDirection.FALLING == "FALLING"
        assert TrendDirection.STABLE == "STABLE"
        assert TrendDirection.NEW == "NEW"

    def test_all_values_covered(self):
        assert len(TrendDirection) == 5


# ── Show model ──


class TestShow:
    def test_required_fields(self):
        show = make_show()
        assert show.anilist_id == 1
        assert show.title_romaji == "Test Anime"

    def test_defaults(self):
        show = make_show()
        assert show.mal_id is None
        assert show.format == "TV"
        assert show.genres == ["Action", "Fantasy"]
        assert show.tags == []
        assert show.studios == []

    def test_json_roundtrip(self):
        show = make_show()
        json_str = show.model_dump_json()
        restored = Show.model_validate_json(json_str)
        assert restored.anilist_id == show.anilist_id
        assert restored.title_romaji == show.title_romaji
        assert restored.status == show.status
        assert restored.fetched_at == show.fetched_at

    def test_optional_fields(self):
        show = make_show(
            mal_id=12345,
            season="WINTER",
            season_year=2026,
            episodes=24,
            current_episode=12,
        )
        assert show.mal_id == 12345
        assert show.season == "WINTER"
        assert show.episodes == 24

    def test_status_serialization(self):
        for status in ShowStatus:
            show = make_show(status=status)
            json_str = show.model_dump_json()
            restored = Show.model_validate_json(json_str)
            assert restored.status == status


# ── Comment model ──


class TestComment:
    def test_creation(self):
        c = make_comment()
        assert c.body == "This episode was amazing!"
        assert c.score == 100

    def test_json_roundtrip(self):
        c = make_comment(body="Great animation!", score=500)
        restored = Comment.model_validate_json(c.model_dump_json())
        assert restored.body == "Great animation!"
        assert restored.score == 500


# ── RedditThread model ──


class TestRedditThread:
    def test_creation(self):
        t = make_thread()
        assert t.thread_id == "abc123"
        assert t.thread_type == "episode_discussion"
        assert t.top_comments == []

    def test_with_comments(self):
        comments = [make_comment(body=f"comment {i}") for i in range(3)]
        t = make_thread(top_comments=comments)
        assert len(t.top_comments) == 3

    def test_json_roundtrip(self):
        t = make_thread(top_comments=[make_comment()])
        restored = RedditThread.model_validate_json(t.model_dump_json())
        assert restored.thread_id == t.thread_id
        assert len(restored.top_comments) == 1


# ── DiscussionSummary model ──


class TestDiscussionSummary:
    def test_defaults(self):
        d = make_discussion()
        assert d.latest_episode_thread is None
        assert d.hottest_thread is None
        assert d.top_voices == []

    def test_with_threads(self):
        ep_thread = make_thread(thread_type="episode_discussion")
        hot_thread = make_thread(thread_id="xyz789", thread_type="news")
        d = make_discussion(
            latest_episode_thread=ep_thread,
            hottest_thread=hot_thread,
        )
        assert d.latest_episode_thread.thread_type == "episode_discussion"
        assert d.hottest_thread.thread_id == "xyz789"

    def test_json_roundtrip(self):
        d = make_discussion(top_voices=[make_comment()])
        restored = DiscussionSummary.model_validate_json(d.model_dump_json())
        assert restored.threads_found == d.threads_found
        assert len(restored.top_voices) == 1


# ── BuzzScore model ──


class TestBuzzScore:
    def test_defaults(self):
        b = BuzzScore(scored_at=datetime(2026, 3, 8, tzinfo=timezone.utc))
        assert b.combined == 0.0
        assert b.rank == 0
        assert b.voice_count == 0

    def test_factory(self):
        b = make_buzz(combined=0.92, rank=1)
        assert b.combined == 0.92
        assert b.rank == 1

    def test_json_roundtrip(self):
        b = make_buzz()
        restored = BuzzScore.model_validate_json(b.model_dump_json())
        assert restored.combined == b.combined
        assert restored.trending_signal == b.trending_signal


# ── TrendWindow model ──


class TestTrendWindow:
    def test_defaults(self):
        w = TrendWindow(window="short")
        assert w.scans_in_window == 0
        assert w.direction == TrendDirection.STABLE
        assert w.momentum == 0.0

    def test_factory(self):
        w = make_trend_window(window="long", momentum=0.05)
        assert w.window == "long"
        assert w.momentum == 0.05


# ── AnomalyInfo model ──


class TestAnomalyInfo:
    def test_defaults(self):
        a = AnomalyInfo()
        assert a.is_anomalous is False
        assert a.z_score == 0.0
        assert a.anomaly_type is None

    def test_factory(self):
        a = make_anomaly(anomaly_type="SURGE", z_score=4.0)
        assert a.is_anomalous is True
        assert a.anomaly_type == "SURGE"


# ── TrendInfo model ──


class TestTrendInfo:
    def test_minimal(self):
        t = TrendInfo(direction=TrendDirection.NEW)
        assert t.buzz_delta == 0.0
        assert t.windows == []
        assert t.anomaly is None

    def test_full(self):
        t = make_trend_info(
            windows=[make_trend_window()],
            anomaly=make_anomaly(),
            label="HOT STREAK",
            streak=4,
        )
        assert len(t.windows) == 1
        assert t.anomaly.is_anomalous is True
        assert t.label == "HOT STREAK"

    def test_json_roundtrip(self):
        t = make_trend_info(
            windows=[make_trend_window(), make_trend_window(window="long")],
            anomaly=make_anomaly(),
        )
        restored = TrendInfo.model_validate_json(t.model_dump_json())
        assert len(restored.windows) == 2
        assert restored.anomaly.anomaly_type == "SPIKE"


# ── ScoredShow model ──


class TestScoredShow:
    def test_minimal(self):
        ss = ScoredShow(show=make_show(), buzz=make_buzz())
        assert ss.discussion is None
        assert ss.trend is None

    def test_full(self):
        ss = make_scored_show(
            discussion=make_discussion(),
            trend=make_trend_info(),
        )
        assert ss.discussion.threads_found == 2
        assert ss.trend.direction == TrendDirection.RISING

    def test_json_roundtrip(self):
        ss = make_scored_show(
            discussion=make_discussion(),
            trend=make_trend_info(),
        )
        restored = ScoredShow.model_validate_json(ss.model_dump_json())
        assert restored.show.anilist_id == ss.show.anilist_id
        assert restored.buzz.combined == ss.buzz.combined


# ── ScanResult model ──


class TestScanResult:
    def test_empty(self):
        sr = make_scan_result()
        assert sr.airing == []
        assert sr.upcoming == []
        assert sr.show_count == 0

    def test_with_shows(self):
        airing = [make_scored_show(show=make_show(anilist_id=i)) for i in range(3)]
        sr = make_scan_result(airing=airing, show_count=3)
        assert len(sr.airing) == 3
        assert sr.show_count == 3

    def test_json_roundtrip(self):
        airing = [make_scored_show()]
        upcoming = [make_scored_show(show=make_show(anilist_id=2, status=ShowStatus.NOT_YET_RELEASED))]
        sr = make_scan_result(airing=airing, upcoming=upcoming, show_count=2)
        restored = ScanResult.model_validate_json(sr.model_dump_json())
        assert len(restored.airing) == 1
        assert len(restored.upcoming) == 1
        assert restored.sources == ["anilist", "reddit"]
