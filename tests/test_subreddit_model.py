"""Tests for models/subreddit.py — SubredditMapping model."""

from datetime import datetime, timezone

from models.subreddit import SubredditMapping
from tests.factories import make_subreddit_mapping


class TestSubredditMapping:
    def test_creation_with_defaults(self):
        mapping = make_subreddit_mapping()
        assert mapping.anilist_id == 1
        assert mapping.subreddit_name == "TestAnime"
        assert mapping.subscribers == 50000
        assert mapping.active_users == 200
        assert mapping.is_primary is True
        assert mapping.discovered_via == "search"
        assert mapping.confidence == 0.85

    def test_creation_with_overrides(self):
        mapping = make_subreddit_mapping(
            anilist_id=999,
            subreddit_name="CustomSub",
            subscribers=1000,
            is_primary=False,
            confidence=0.3,
        )
        assert mapping.anilist_id == 999
        assert mapping.subreddit_name == "CustomSub"
        assert mapping.subscribers == 1000
        assert mapping.is_primary is False
        assert mapping.confidence == 0.3

    def test_field_defaults(self):
        now = datetime.now(timezone.utc)
        mapping = SubredditMapping(
            anilist_id=1,
            subreddit_name="anime",
            verified_at=now,
            last_refreshed=now,
        )
        assert mapping.subscribers == 0
        assert mapping.active_users == 0
        assert mapping.is_primary is False
        assert mapping.discovered_via == "search"
        assert mapping.confidence == 0.0

    def test_json_roundtrip(self):
        original = make_subreddit_mapping()
        json_str = original.model_dump_json()
        restored = SubredditMapping.model_validate_json(json_str)
        assert restored == original

    def test_dict_roundtrip(self):
        original = make_subreddit_mapping()
        data = original.model_dump()
        restored = SubredditMapping(**data)
        assert restored == original

    def test_discovered_via_values(self):
        """discovered_via accepts any string — 'search', 'manual', etc."""
        for via in ("search", "manual", "hardcoded"):
            mapping = make_subreddit_mapping(discovered_via=via)
            assert mapping.discovered_via == via
