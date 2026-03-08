"""Multi-scan trend detection.

Analyzes the last N scans (not just the previous one) to find patterns
that matter: sustained momentum, hot streaks, breakouts, and fading giants.

A single-scan "RISING" is noise. A show climbing for 4 consecutive scans
with high buzz is a story.
"""

from models.trend import ScanResult, ScoredShow, TrendDirection, TrendInfo
from storage.db import Storage


# Thresholds
RISING_THRESHOLD = 0.03
FALLING_THRESHOLD = -0.03
PEAKING_THRESHOLD = 0.85
STREAK_MIN = 3  # minimum consecutive scans for a streak label
HISTORY_DEPTH = 6  # how many past scans to analyze


def _classify_direction(buzz_delta: float, combined: float) -> TrendDirection:
    """Classify a single-scan movement."""
    if buzz_delta > RISING_THRESHOLD:
        if combined >= PEAKING_THRESHOLD:
            return TrendDirection.PEAKING
        return TrendDirection.RISING
    elif buzz_delta < FALLING_THRESHOLD:
        return TrendDirection.FALLING
    else:
        if combined >= PEAKING_THRESHOLD:
            return TrendDirection.PEAKING
        return TrendDirection.STABLE


def _compute_streak(directions: list[TrendDirection]) -> int:
    """Compute streak from a list of directions (newest first).

    Returns positive int for rising/peaking streaks, negative for falling.
    """
    if not directions:
        return 0

    rising_set = {TrendDirection.RISING, TrendDirection.PEAKING}
    falling_set = {TrendDirection.FALLING}

    # Determine streak type from most recent direction
    latest = directions[0]
    if latest in rising_set:
        count = 0
        for d in directions:
            if d in rising_set:
                count += 1
            else:
                break
        return count
    elif latest in falling_set:
        count = 0
        for d in directions:
            if d in falling_set:
                count += 1
            else:
                break
        return -count
    return 0


def _assign_label(
    direction: TrendDirection,
    streak: int,
    momentum: float,
    combined: float,
    peak_rank: int | None,
    current_rank: int,
    history_len: int,
    was_new_recently: bool,
    had_falling_before_rising: bool,
) -> str | None:
    """Assign a narrative label based on multi-scan patterns."""
    # HOT STREAK: rising/peaking for 3+ consecutive scans
    if streak >= STREAK_MIN:
        if combined >= PEAKING_THRESHOLD:
            return "DOMINANT"  # high buzz sustained across many scans
        return "HOT STREAK"

    # BREAKOUT: appeared recently (NEW in history) and now rising
    if was_new_recently and direction in (TrendDirection.RISING, TrendDirection.PEAKING):
        return "BREAKOUT"

    # COMEBACK: was falling, now rising
    if had_falling_before_rising and direction in (TrendDirection.RISING, TrendDirection.PEAKING):
        return "COMEBACK"

    # FADING: falling for 3+ consecutive scans
    if streak <= -STREAK_MIN:
        if peak_rank is not None and peak_rank <= 3:
            return "FADING"  # was a top show, now declining
        return "FALLING OFF"

    # DOMINANT: high buzz, stable at the top (not necessarily a streak)
    if combined >= PEAKING_THRESHOLD and current_rank <= 3 and history_len >= 2:
        return "DOMINANT"

    # VOLATILE: big momentum swings without consistent direction
    if history_len >= 3 and abs(streak) <= 1 and abs(momentum) > 0.05:
        return "VOLATILE"

    return None


def analyze_show_history(
    show_id: int,
    current_buzz: float,
    current_rank: int,
    history: list[ScanResult],
) -> dict:
    """Analyze a show's trajectory across multiple past scans.

    Returns a dict with: directions, buzz_values, ranks, streak, momentum,
    peak_rank, was_new_recently, had_falling_before_rising.
    """
    # Extract this show's data from each historical scan (newest first)
    buzz_values: list[float] = []
    ranks: list[int] = []
    directions: list[TrendDirection] = []

    for scan in history:
        for scored in scan.airing + scan.upcoming:
            if scored.show.anilist_id == show_id:
                buzz_values.append(scored.buzz.combined)
                ranks.append(scored.buzz.rank)
                if scored.trend:
                    directions.append(scored.trend.direction)
                break

    # Compute per-scan deltas from history
    # buzz_values is newest first, so delta[i] = buzz_values[i] - buzz_values[i+1]
    deltas = []
    for i in range(len(buzz_values) - 1):
        deltas.append(buzz_values[i] - buzz_values[i + 1])

    # Add current delta (current vs most recent historical)
    if buzz_values:
        current_delta = current_buzz - buzz_values[0]
        deltas.insert(0, current_delta)

    # Current direction based on latest delta
    if deltas:
        current_direction = _classify_direction(deltas[0], current_buzz)
    else:
        current_direction = TrendDirection.NEW

    # Build full direction list (current + historical)
    all_directions = [current_direction] + directions

    streak = _compute_streak(all_directions)
    momentum = sum(deltas) / len(deltas) if deltas else 0.0
    peak_rank = min(ranks) if ranks else None  # lower rank = better
    if peak_rank is not None:
        peak_rank = min(peak_rank, current_rank)

    was_new_recently = TrendDirection.NEW in directions[:3] if directions else False
    had_falling_before_rising = False
    if current_direction in (TrendDirection.RISING, TrendDirection.PEAKING) and directions:
        had_falling_before_rising = TrendDirection.FALLING in directions[:3]

    return {
        "direction": current_direction,
        "all_directions": all_directions,
        "deltas": deltas,
        "buzz_values": buzz_values,
        "ranks": ranks,
        "streak": streak,
        "momentum": round(momentum, 4),
        "peak_rank": peak_rank,
        "was_new_recently": was_new_recently,
        "had_falling_before_rising": had_falling_before_rising,
    }


def compute_trends(
    current: ScanResult,
    storage: Storage,
    scan_type: str = "trending",
) -> ScanResult:
    """Enrich a ScanResult with multi-scan trend data.

    Loads recent scan history from SQLite and analyzes each show's
    trajectory over time. With only 1 previous scan, falls back to
    simple delta comparison. With 3+ scans, detects streaks and assigns
    narrative labels.
    """
    history = storage.get_recent_scans(scan_type, limit=HISTORY_DEPTH)

    if not history:
        # First scan ever — everything is new
        for s in current.airing + current.upcoming:
            s.trend = TrendInfo(direction=TrendDirection.NEW)
        return current

    # Previous scan for basic deltas
    previous = history[0]
    prev_by_id: dict[int, ScoredShow] = {}
    for s in previous.airing + previous.upcoming:
        prev_by_id[s.show.anilist_id] = s

    for scored in current.airing + current.upcoming:
        aid = scored.show.anilist_id
        prev = prev_by_id.get(aid)

        if prev is None:
            scored.trend = TrendInfo(direction=TrendDirection.NEW)
            continue

        # Basic deltas (same as before)
        buzz_delta = scored.buzz.combined - prev.buzz.combined
        pop_delta = scored.show.popularity - prev.show.popularity
        trend_delta = scored.show.trending - prev.show.trending

        curr_comments = 0
        prev_comments = 0
        if scored.discussion and scored.discussion.total_comments:
            curr_comments = scored.discussion.total_comments
        if prev.discussion and prev.discussion.total_comments:
            prev_comments = prev.discussion.total_comments
        disc_delta = curr_comments - prev_comments

        rank_delta = prev.buzz.rank - scored.buzz.rank

        # Multi-scan analysis
        analysis = analyze_show_history(
            show_id=aid,
            current_buzz=scored.buzz.combined,
            current_rank=scored.buzz.rank,
            history=history,
        )

        label = _assign_label(
            direction=analysis["direction"],
            streak=analysis["streak"],
            momentum=analysis["momentum"],
            combined=scored.buzz.combined,
            peak_rank=analysis["peak_rank"],
            current_rank=scored.buzz.rank,
            history_len=len(history),
            was_new_recently=analysis["was_new_recently"],
            had_falling_before_rising=analysis["had_falling_before_rising"],
        )

        scored.trend = TrendInfo(
            direction=analysis["direction"],
            buzz_delta=round(buzz_delta, 4),
            popularity_delta=pop_delta,
            trending_delta=trend_delta,
            discussion_delta=disc_delta,
            previous_rank=prev.buzz.rank,
            rank_delta=rank_delta,
            streak=analysis["streak"],
            momentum=analysis["momentum"],
            peak_rank=analysis["peak_rank"],
            label=label,
        )

    return current
