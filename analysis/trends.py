"""Trend detection by comparing consecutive scans.

Compares the latest scan to the previous scan in SQLite and classifies
each show's movement as RISING, PEAKING, FALLING, STABLE, or NEW.

Works standalone — pass in two ScanResult objects or use compute_trends()
with a Storage instance to load them automatically.
"""

from models.trend import ScanResult, ScoredShow, TrendDirection, TrendInfo
from storage.db import Storage


# Thresholds for trend classification
RISING_THRESHOLD = 0.03      # buzz delta above this = rising
FALLING_THRESHOLD = -0.03    # buzz delta below this = falling
PEAKING_THRESHOLD = 0.85     # combined score above this + stable = peaking


def compare_scans(
    current: list[ScoredShow],
    previous: list[ScoredShow],
) -> list[ScoredShow]:
    """Compare two lists of ScoredShows and attach TrendInfo to current.

    Modifies current shows in-place by setting their .trend field.
    Returns the same list for convenience.
    """
    # Build lookup from previous scan
    prev_by_id: dict[int, ScoredShow] = {}
    for s in previous:
        prev_by_id[s.show.anilist_id] = s

    for scored in current:
        aid = scored.show.anilist_id
        prev = prev_by_id.get(aid)

        if prev is None:
            scored.trend = TrendInfo(direction=TrendDirection.NEW)
            continue

        buzz_delta = scored.buzz.combined - prev.buzz.combined
        pop_delta = scored.show.popularity - prev.show.popularity
        trend_delta = scored.show.trending - prev.show.trending

        # Discussion delta
        curr_comments = 0
        prev_comments = 0
        if scored.discussion and scored.discussion.total_comments:
            curr_comments = scored.discussion.total_comments
        if prev.discussion and prev.discussion.total_comments:
            prev_comments = prev.discussion.total_comments
        disc_delta = curr_comments - prev_comments

        # Rank delta (positive = climbed, so previous_rank - current_rank)
        rank_delta = prev.buzz.rank - scored.buzz.rank

        # Classify direction
        if buzz_delta > RISING_THRESHOLD:
            if scored.buzz.combined >= PEAKING_THRESHOLD:
                direction = TrendDirection.PEAKING
            else:
                direction = TrendDirection.RISING
        elif buzz_delta < FALLING_THRESHOLD:
            direction = TrendDirection.FALLING
        else:
            if scored.buzz.combined >= PEAKING_THRESHOLD:
                direction = TrendDirection.PEAKING
            else:
                direction = TrendDirection.STABLE

        scored.trend = TrendInfo(
            direction=direction,
            buzz_delta=round(buzz_delta, 4),
            popularity_delta=pop_delta,
            trending_delta=trend_delta,
            discussion_delta=disc_delta,
            previous_rank=prev.buzz.rank,
            rank_delta=rank_delta,
        )

    return current


def compute_trends(
    current: ScanResult,
    storage: Storage,
    scan_type: str = "trending",
) -> ScanResult:
    """Enrich a ScanResult with trend data from the previous scan.

    Loads the most recent previous scan from SQLite and compares.
    If no previous scan exists, all shows get TrendDirection.NEW.
    """
    previous = storage.get_latest_scan(scan_type)

    if previous is None:
        # First scan — everything is new
        for s in current.airing + current.upcoming:
            s.trend = TrendInfo(direction=TrendDirection.NEW)
        return current

    # Compare airing and upcoming separately
    if current.airing:
        compare_scans(current.airing, previous.airing)
    if current.upcoming:
        compare_scans(current.upcoming, previous.upcoming)

    return current
