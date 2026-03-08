"""Tests for storage/db.py — SQLite persistence layer."""

from datetime import datetime, timezone

import pytest

from storage.db import Storage

from tests.factories import (
    make_buzz,
    make_comment,
    make_discussion,
    make_scan_result,
    make_scored_show,
    make_show,
    make_thread,
    make_trend_info,
)


class TestStorageInit:
    def test_creates_db_file(self, tmp_path):
        db_path = tmp_path / "subdir" / "test.db"
        storage = Storage(db_path=db_path)
        assert db_path.exists()

    def test_creates_tables(self, tmp_db):
        """Schema should create all expected tables."""
        import sqlite3

        with sqlite3.connect(tmp_db.db_path) as conn:
            tables = conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
            ).fetchall()
            table_names = [t[0] for t in tables]

        assert "shows" in table_names
        assert "scans" in table_names
        assert "discussions" in table_names
        assert "buzz_scores" in table_names
        assert "title_aliases" in table_names

    def test_idempotent_init(self, tmp_path):
        """Multiple init calls shouldn't fail."""
        db_path = tmp_path / "test.db"
        Storage(db_path=db_path)
        Storage(db_path=db_path)  # should not raise


class TestSaveScan:
    def test_save_and_load_scan(self, tmp_db):
        scan = make_scan_result(
            airing=[make_scored_show()],
            show_count=1,
        )
        scan_id = tmp_db.save_scan(scan)
        assert scan_id > 0

        loaded = tmp_db.get_latest_scan("trending")
        assert loaded is not None
        assert len(loaded.airing) == 1
        assert loaded.airing[0].show.anilist_id == 1

    def test_scan_type_filtering(self, tmp_db):
        trending = make_scan_result(show_count=1)
        upcoming = make_scan_result(show_count=2)

        tmp_db.save_scan(trending, scan_type="trending")
        tmp_db.save_scan(upcoming, scan_type="upcoming")

        loaded = tmp_db.get_latest_scan("trending")
        assert loaded.show_count == 1

        loaded = tmp_db.get_latest_scan("upcoming")
        assert loaded.show_count == 2

    def test_no_scans_returns_none(self, tmp_db):
        assert tmp_db.get_latest_scan("trending") is None

    def test_recent_scans_order(self, tmp_db):
        for i in range(5):
            scan = make_scan_result(
                scanned_at=datetime(2026, 3, i + 1, tzinfo=timezone.utc),
                show_count=i,
            )
            tmp_db.save_scan(scan)

        recent = tmp_db.get_recent_scans("trending", limit=3)
        assert len(recent) == 3
        # Newest first
        assert recent[0].show_count == 4
        assert recent[1].show_count == 3
        assert recent[2].show_count == 2

    def test_recent_scans_empty(self, tmp_db):
        assert tmp_db.get_recent_scans("trending") == []


class TestSaveShow:
    def test_show_upsert(self, tmp_db):
        """Saving same show twice should update, not duplicate."""
        show1 = make_scored_show(
            show=make_show(anilist_id=1, popularity=100),
        )
        show2 = make_scored_show(
            show=make_show(anilist_id=1, popularity=200),
        )

        tmp_db.save_scan(make_scan_result(airing=[show1], show_count=1))
        tmp_db.save_scan(make_scan_result(airing=[show2], show_count=1))

        import sqlite3

        with sqlite3.connect(tmp_db.db_path) as conn:
            count = conn.execute(
                "SELECT COUNT(*) FROM shows WHERE anilist_id = 1"
            ).fetchone()[0]
        assert count == 1


class TestBuzzScores:
    def test_save_and_load_history(self, tmp_db):
        for i in range(5):
            scan = make_scan_result(
                scanned_at=datetime(2026, 3, i + 1, tzinfo=timezone.utc),
                airing=[
                    make_scored_show(
                        buzz=make_buzz(
                            combined=0.5 + i * 0.05,
                            rank=5 - i,
                            scored_at=datetime(2026, 3, i + 1, tzinfo=timezone.utc),
                        ),
                    )
                ],
                show_count=1,
            )
            tmp_db.save_scan(scan)

        history = tmp_db.get_show_history(1, limit=3)
        assert len(history) == 3
        # Newest first
        assert history[0].combined == pytest.approx(0.7)
        assert history[1].combined == pytest.approx(0.65)

    def test_score_series_lightweight(self, tmp_db):
        for i in range(3):
            scan = make_scan_result(
                scanned_at=datetime(2026, 3, i + 1, tzinfo=timezone.utc),
                airing=[
                    make_scored_show(
                        buzz=make_buzz(
                            combined=0.5 + i * 0.1,
                            rank=3 - i,
                            scored_at=datetime(2026, 3, i + 1, tzinfo=timezone.utc),
                        ),
                    )
                ],
                show_count=1,
            )
            tmp_db.save_scan(scan)

        series = tmp_db.get_show_score_series(1, limit=10)
        assert len(series) == 3
        # Each entry is (combined, rank, scored_at)
        assert series[0][0] == pytest.approx(0.7)
        assert series[0][1] == 1

    def test_empty_history(self, tmp_db):
        assert tmp_db.get_show_history(999) == []
        assert tmp_db.get_show_score_series(999) == []


class TestDiscussions:
    def test_save_discussion_threads(self, tmp_db):
        ep_thread = make_thread(thread_id="ep1", thread_type="episode_discussion")
        hot_thread = make_thread(thread_id="hot1", thread_type="news")
        disc = make_discussion(
            latest_episode_thread=ep_thread,
            hottest_thread=hot_thread,
        )
        scored = make_scored_show(discussion=disc)
        tmp_db.save_scan(make_scan_result(airing=[scored], show_count=1))

        import sqlite3

        with sqlite3.connect(tmp_db.db_path) as conn:
            count = conn.execute("SELECT COUNT(*) FROM discussions").fetchone()[0]
        assert count == 2

    def test_discussion_upsert(self, tmp_db):
        """Same thread_id should update, not duplicate."""
        thread = make_thread(thread_id="same_id", comment_count=100)
        disc = make_discussion(latest_episode_thread=thread)
        scored = make_scored_show(discussion=disc)

        tmp_db.save_scan(make_scan_result(airing=[scored], show_count=1))

        thread2 = make_thread(thread_id="same_id", comment_count=200)
        disc2 = make_discussion(latest_episode_thread=thread2)
        scored2 = make_scored_show(discussion=disc2)

        tmp_db.save_scan(make_scan_result(airing=[scored2], show_count=1))

        import sqlite3

        with sqlite3.connect(tmp_db.db_path) as conn:
            row = conn.execute(
                "SELECT comment_count FROM discussions WHERE thread_id = 'same_id'"
            ).fetchone()
        assert row[0] == 200


class TestTitleAliases:
    def test_save_and_get_alias(self, tmp_db):
        tmp_db.save_title_alias(1, "Solo Leveling", "search")
        alias = tmp_db.get_title_alias(1)
        assert alias == "Solo Leveling"

    def test_no_alias(self, tmp_db):
        assert tmp_db.get_title_alias(999) is None

    def test_multiple_aliases_returns_latest(self, tmp_db):
        tmp_db.save_title_alias(1, "First Title", "search")
        tmp_db.save_title_alias(1, "Second Title", "search")
        alias = tmp_db.get_title_alias(1)
        assert alias == "Second Title"

    def test_duplicate_alias_no_error(self, tmp_db):
        """Inserting same alias twice should not raise."""
        tmp_db.save_title_alias(1, "Same Title", "search")
        tmp_db.save_title_alias(1, "Same Title", "search")  # should not raise
