"""Tests for subreddit mapping storage in storage/db.py."""

from datetime import datetime, timedelta, timezone

import pytest

from models.subreddit import SubredditMapping
from storage.db import Storage
from tests.factories import make_subreddit_mapping


@pytest.fixture
def store(tmp_path):
    return Storage(db_path=tmp_path / "test.db")


class TestSubredditMappingsTable:
    def test_table_exists(self, store):
        with store._connect() as conn:
            row = conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name='subreddit_mappings'"
            ).fetchone()
            assert row is not None

    def test_index_exists(self, store):
        with store._connect() as conn:
            row = conn.execute(
                "SELECT name FROM sqlite_master WHERE type='index' AND name='idx_subreddit_mappings_anilist'"
            ).fetchone()
            assert row is not None


class TestSaveSubredditMapping:
    def test_save_and_load(self, store):
        mapping = make_subreddit_mapping()
        store.save_subreddit_mapping(mapping)
        results = store.get_subreddit_mappings(mapping.anilist_id)
        assert len(results) == 1
        assert results[0].subreddit_name == "TestAnime"
        assert results[0].subscribers == 50000

    def test_save_multiple_for_same_show(self, store):
        m1 = make_subreddit_mapping(subreddit_name="Sub1", is_primary=True, confidence=0.9)
        m2 = make_subreddit_mapping(subreddit_name="Sub2", is_primary=False, confidence=0.5)
        store.save_subreddit_mapping(m1)
        store.save_subreddit_mapping(m2)
        results = store.get_subreddit_mappings(1)
        assert len(results) == 2

    def test_upsert_updates_existing(self, store):
        mapping = make_subreddit_mapping(subscribers=1000)
        store.save_subreddit_mapping(mapping)

        updated = make_subreddit_mapping(subscribers=5000, active_users=300)
        store.save_subreddit_mapping(updated)

        results = store.get_subreddit_mappings(1)
        assert len(results) == 1
        assert results[0].subscribers == 5000
        assert results[0].active_users == 300


class TestGetPrimarySubreddit:
    def test_returns_primary(self, store):
        store.save_subreddit_mapping(
            make_subreddit_mapping(subreddit_name="Primary", is_primary=True)
        )
        store.save_subreddit_mapping(
            make_subreddit_mapping(subreddit_name="Secondary", is_primary=False)
        )
        result = store.get_primary_subreddit(1)
        assert result is not None
        assert result.subreddit_name == "Primary"

    def test_returns_none_when_empty(self, store):
        result = store.get_primary_subreddit(999)
        assert result is None


class TestNeedsRefresh:
    def test_fresh_mapping_no_refresh(self, store):
        now = datetime.now(timezone.utc)
        store.save_subreddit_mapping(
            make_subreddit_mapping(last_refreshed=now)
        )
        assert store.needs_subreddit_refresh(1, max_age_hours=168) is False

    def test_stale_mapping_needs_refresh(self, store):
        old = datetime.now(timezone.utc) - timedelta(hours=200)
        store.save_subreddit_mapping(
            make_subreddit_mapping(last_refreshed=old)
        )
        assert store.needs_subreddit_refresh(1, max_age_hours=168) is True

    def test_unknown_show_needs_refresh(self, store):
        assert store.needs_subreddit_refresh(999, max_age_hours=168) is True
