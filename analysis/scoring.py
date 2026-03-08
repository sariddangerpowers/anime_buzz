from __future__ import annotations

from datetime import datetime, timezone
from typing import TYPE_CHECKING

from models.discussion import DiscussionSummary
from models.show import Show, ShowStatus
from models.trend import BuzzScore, ScoredShow

if TYPE_CHECKING:
    from config.settings import ScoringWeights

AIRING_WEIGHTS = {
    "trending": 0.20,
    "popularity": 0.10,
    "score": 0.10,
    "favourites": 0.05,
    "discussion_volume": 0.30,
    "discussion_engagement": 0.25,
}

UPCOMING_WEIGHTS = {
    "trending": 0.25,
    "popularity": 0.25,
    "score": 0.00,
    "favourites": 0.10,
    "discussion_volume": 0.25,
    "discussion_engagement": 0.15,
}

FALLBACK_WEIGHTS = {
    "trending": 0.40,
    "popularity": 0.25,
    "score": 0.20,
    "favourites": 0.15,
    "discussion_volume": 0.00,
    "discussion_engagement": 0.00,
}


def _weights_from_config(
    sw: ScoringWeights,
) -> tuple[dict[str, float], dict[str, float], dict[str, float]]:
    """Convert a ScoringWeights config object into the three weight dicts."""
    airing = {
        "trending": sw.airing_trending,
        "popularity": sw.airing_popularity,
        "score": sw.airing_score,
        "favourites": sw.airing_favourites,
        "discussion_volume": sw.airing_discussion_volume,
        "discussion_engagement": sw.airing_discussion_engagement,
    }
    upcoming = {
        "trending": sw.upcoming_trending,
        "popularity": sw.upcoming_popularity,
        "score": sw.upcoming_score,
        "favourites": sw.upcoming_favourites,
        "discussion_volume": sw.upcoming_discussion_volume,
        "discussion_engagement": sw.upcoming_discussion_engagement,
    }
    fallback = {
        "trending": sw.fallback_trending,
        "popularity": sw.fallback_popularity,
        "score": sw.fallback_score,
        "favourites": sw.fallback_favourites,
        "discussion_volume": 0.0,
        "discussion_engagement": 0.0,
    }
    return airing, upcoming, fallback


def _min_max_normalize(values: list[float]) -> list[float]:
    if not values:
        return []
    min_v = min(values)
    max_v = max(values)
    if max_v == min_v:
        return [0.5] * len(values)
    return [(v - min_v) / (max_v - min_v) for v in values]


def score_shows(
    shows: list[Show],
    discussions: dict[int, DiscussionSummary] | None = None,
    custom_weights: dict[str, float] | None = None,
    scoring_weights: ScoringWeights | None = None,
) -> list[ScoredShow]:
    """Compute buzz scores for a list of shows.

    Works standalone — pass in any list of Show objects and optional
    discussion data. Returns ScoredShow list sorted by combined score.

    If ``scoring_weights`` is provided (a ScoringWeights config object),
    it overrides the hardcoded weight constants. ``custom_weights`` still
    takes precedence over everything when set.
    """
    if not shows:
        return []

    discussions = discussions or {}
    now = datetime.now(timezone.utc)

    if scoring_weights is not None:
        airing_w, upcoming_w, fallback_w = _weights_from_config(scoring_weights)
    else:
        airing_w, upcoming_w, fallback_w = AIRING_WEIGHTS, UPCOMING_WEIGHTS, FALLBACK_WEIGHTS

    # Extract raw signal values
    trending_vals = [float(s.trending) for s in shows]
    popularity_vals = [float(s.popularity) for s in shows]
    score_vals = [float(s.average_score or 0) for s in shows]
    favourites_vals = [float(s.favourites) for s in shows]

    disc_volume_vals = []
    disc_engagement_vals = []
    for s in shows:
        d = discussions.get(s.anilist_id)
        if d and d.total_comments > 0:
            disc_volume_vals.append(float(d.total_comments))
            disc_engagement_vals.append(d.avg_upvote_ratio * d.total_comments)
        else:
            disc_volume_vals.append(0.0)
            disc_engagement_vals.append(0.0)

    # Normalize all signals to 0-1
    trending_norm = _min_max_normalize(trending_vals)
    popularity_norm = _min_max_normalize(popularity_vals)
    score_norm = _min_max_normalize(score_vals)
    favourites_norm = _min_max_normalize(favourites_vals)
    volume_norm = _min_max_normalize(disc_volume_vals)
    engagement_norm = _min_max_normalize(disc_engagement_vals)

    # Score each show
    scored: list[ScoredShow] = []
    for i, show in enumerate(shows):
        has_discussion = (
            show.anilist_id in discussions
            and discussions[show.anilist_id].threads_found > 0
        )

        if custom_weights:
            weights = custom_weights
        elif not has_discussion:
            weights = fallback_w
        elif show.status == ShowStatus.NOT_YET_RELEASED:
            weights = upcoming_w
        else:
            weights = airing_w

        combined = (
            trending_norm[i] * weights["trending"]
            + popularity_norm[i] * weights["popularity"]
            + score_norm[i] * weights["score"]
            + favourites_norm[i] * weights["favourites"]
            + volume_norm[i] * weights["discussion_volume"]
            + engagement_norm[i] * weights["discussion_engagement"]
        )

        disc = discussions.get(show.anilist_id)

        buzz = BuzzScore(
            trending_signal=round(trending_norm[i], 4),
            popularity_signal=round(popularity_norm[i], 4),
            score_signal=round(score_norm[i], 4),
            favourites_signal=round(favourites_norm[i], 4),
            discussion_volume_signal=round(volume_norm[i], 4),
            discussion_engagement_signal=round(engagement_norm[i], 4),
            voice_count=len(disc.top_voices) if disc else 0,
            combined=round(combined, 4),
            rank=0,
            scored_at=now,
        )

        scored.append(ScoredShow(show=show, buzz=buzz, discussion=disc))

    # Sort by combined score descending, assign ranks
    scored.sort(key=lambda x: x.buzz.combined, reverse=True)
    for i, s in enumerate(scored):
        s.buzz.rank = i + 1

    return scored
