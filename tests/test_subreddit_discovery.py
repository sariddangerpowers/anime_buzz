"""Tests for scrapers/subreddit_discovery.py — SubredditDiscovery."""

import math
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest

from models.show import Show, ShowStatus
from scrapers.subreddit_discovery import SubredditDiscovery, _build_search_titles
from tests.factories import make_show


def _make_search_response(*subreddits):
    """Build a Reddit subreddits/search.json response."""
    children = []
    for name, subscribers, description in subreddits:
        children.append({
            "data": {
                "display_name": name,
                "subscribers": subscribers,
                "accounts_active": subscribers // 50,
                "public_description": description,
            }
        })
    return {"data": {"children": children}}


def _make_about_response(name, subscribers, active, description=""):
    """Build a Reddit r/{sub}/about.json response."""
    return {
        "data": {
            "display_name": name,
            "subscribers": subscribers,
            "accounts_active": active,
            "public_description": description,
        }
    }


class TestBuildSearchTitles:
    def test_english_title(self):
        show = make_show(title_english="Frieren", title_romaji="Sousou no Frieren")
        titles = _build_search_titles(show)
        assert "Frieren" in titles
        assert "Sousou no Frieren" in titles

    def test_no_english_title(self):
        show = make_show(title_english=None, title_romaji="Sousou no Frieren")
        titles = _build_search_titles(show)
        assert "Sousou no Frieren" in titles

    def test_native_title_included(self):
        show = make_show(
            title_english="Frieren",
            title_romaji="Sousou no Frieren",
            title_native="葬送のフリーレン",
        )
        titles = _build_search_titles(show)
        assert "葬送のフリーレン" in titles

    def test_strips_season_suffix(self):
        show = make_show(title_english="My Hero Academia Season 7", title_romaji="Boku no Hero Academia 7")
        titles = _build_search_titles(show)
        assert "My Hero Academia" in titles

    def test_no_duplicates(self):
        show = make_show(title_english="Same Title", title_romaji="Same Title")
        titles = _build_search_titles(show)
        assert titles.count("Same Title") == 1


class TestSubredditDiscovery:
    @pytest.fixture
    def discovery(self):
        return SubredditDiscovery(min_subscribers=500)

    @pytest.mark.asyncio
    async def test_discover_finds_subreddit(self, discovery):
        show = make_show(title_english="Frieren", title_romaji="Sousou no Frieren")
        search_resp = _make_search_response(
            ("Frieren", 80000, "Subreddit for Frieren: Beyond Journey's End"),
        )
        about_resp = _make_about_response("Frieren", 80000, 1600, "Frieren discussion")

        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.side_effect = [search_resp, about_resp]
        mock_response.raise_for_status = MagicMock()

        with patch.object(discovery.client, "get", new_callable=AsyncMock) as mock_get:
            mock_get.side_effect = [search_resp, about_resp]
            results = await discovery.discover(show)

        assert len(results) >= 1
        primary = [r for r in results if r.is_primary]
        assert len(primary) == 1
        assert primary[0].subreddit_name == "Frieren"

    @pytest.mark.asyncio
    async def test_discover_filters_low_subscriber_subs(self, discovery):
        show = make_show(title_english="Obscure Anime")
        search_resp = _make_search_response(
            ("ObscureAnime", 100, "Small community"),
        )

        with patch.object(discovery.client, "get", new_callable=AsyncMock) as mock_get:
            mock_get.return_value = search_resp
            results = await discovery.discover(show)

        assert len(results) == 0

    @pytest.mark.asyncio
    async def test_discover_marks_highest_confidence_primary(self, discovery):
        show = make_show(title_english="TestShow")
        search_resp = _make_search_response(
            ("TestShow", 50000, "Official TestShow subreddit"),
            ("TestShowMemes", 20000, "Memes about TestShow"),
        )
        about1 = _make_about_response("TestShow", 50000, 1000, "Official TestShow subreddit")
        about2 = _make_about_response("TestShowMemes", 20000, 400, "Memes about TestShow")

        with patch.object(discovery.client, "get", new_callable=AsyncMock) as mock_get:
            mock_get.side_effect = [search_resp, about1, about2]
            results = await discovery.discover(show)

        assert len(results) == 2
        primaries = [r for r in results if r.is_primary]
        assert len(primaries) == 1
        assert primaries[0].subreddit_name == "TestShow"

    @pytest.mark.asyncio
    async def test_discover_empty_search_results(self, discovery):
        show = make_show(title_english="Nonexistent Anime")
        empty_resp = {"data": {"children": []}}

        with patch.object(discovery.client, "get", new_callable=AsyncMock) as mock_get:
            mock_get.return_value = empty_resp
            results = await discovery.discover(show)

        assert results == []

    @pytest.mark.asyncio
    async def test_discover_handles_api_error(self, discovery):
        show = make_show(title_english="Error Anime")

        with patch.object(discovery.client, "get", new_callable=AsyncMock) as mock_get:
            mock_get.side_effect = httpx.HTTPStatusError(
                "500", request=MagicMock(), response=MagicMock(status_code=500)
            )
            results = await discovery.discover(show)

        assert results == []

    @pytest.mark.asyncio
    async def test_confidence_score_range(self, discovery):
        show = make_show(title_english="Frieren")
        search_resp = _make_search_response(
            ("Frieren", 80000, "Frieren anime discussion"),
        )
        about_resp = _make_about_response("Frieren", 80000, 1600, "Frieren")

        with patch.object(discovery.client, "get", new_callable=AsyncMock) as mock_get:
            mock_get.side_effect = [search_resp, about_resp]
            results = await discovery.discover(show)

        assert len(results) == 1
        assert 0.0 <= results[0].confidence <= 1.0

    @pytest.mark.asyncio
    async def test_discover_sets_anilist_id(self, discovery):
        show = make_show(anilist_id=154587, title_english="Frieren")
        search_resp = _make_search_response(
            ("Frieren", 80000, "Frieren"),
        )
        about_resp = _make_about_response("Frieren", 80000, 1600)

        with patch.object(discovery.client, "get", new_callable=AsyncMock) as mock_get:
            mock_get.side_effect = [search_resp, about_resp]
            results = await discovery.discover(show)

        assert results[0].anilist_id == 154587
