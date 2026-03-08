"""Multi-scan trend detection with window analysis and anomaly detection.

Analyzes shows across time-based windows and flags statistically unusual
movements. A single-scan delta is noise — this module finds the signal.

Windows are defined by actual time elapsed, not scan count, so they
adapt automatically regardless of scan frequency:
  SHORT:  3 hours   — immediate momentum
  MEDIUM: 12 hours  — intra-day trajectory
  LONG:   48 hours  — multi-day arc
  WEEK:   7 days    — weekly trend (subsampled to ~24 points)

Anomaly detection uses z-scores against each show's own historical baseline.
A +0.15 buzz jump is normal for a volatile show but unprecedented for a
stable one.
"""

import math
from datetime import datetime, timedelta, timezone

from models.trend import (
    AnomalyInfo,
    ScanResult,
    ScoredShow,
    TrendDirection,
    TrendInfo,
    TrendWindow,
)
from storage.db import Storage


# Thresholds
RISING_THRESHOLD = 0.03
FALLING_THRESHOLD = -0.03
PEAKING_THRESHOLD = 0.85
STREAK_MIN = 3

# Time-based window definitions (hours)
WINDOWS = [
    ("short", 3),
    ("medium", 12),
    ("long", 48),
    ("week", 168),
]

# Subsample target — windows with more points than this get downsampled
SUBSAMPLE_TARGET = 24

# Max data points to fetch from DB (covers a week+ at any reasonable interval)
MAX_SERIES_FETCH = 2000

# Anomaly thresholds
ANOMALY_Z_SPIKE = 2.5    # z-score above this = notable spike
ANOMALY_Z_SURGE = 3.5    # z-score above this = extreme surge
ANOMALY_Z_CRASH = -2.5   # z-score below this = unusual crash
ANOMALY_MIN_HISTORY = 5  # need at least this many data points for z-scores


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


def _analyze_window(
    scores: list[tuple[float, int]],
    current_buzz: float,
    current_rank: int,
) -> TrendWindow | None:
    """Analyze a time window from a score series.

    scores: list of (combined, rank) tuples, newest first.
    Returns None if not enough data.
    """
    if not scores:
        return None

    oldest_buzz, oldest_rank = scores[-1]
    buzz_change = current_buzz - oldest_buzz
    rank_change = oldest_rank - current_rank  # positive = climbed

    # Compute per-scan deltas within the window
    all_values = [current_buzz] + [s[0] for s in scores]
    deltas = [all_values[i] - all_values[i + 1] for i in range(len(all_values) - 1)]
    momentum = sum(deltas) / len(deltas) if deltas else 0.0

    # Direction for this window based on overall change
    direction = _classify_direction(buzz_change / max(len(scores), 1), current_buzz)

    # Streak within window
    directions = [_classify_direction(d, current_buzz) for d in deltas]
    streak = _compute_streak(directions)

    return TrendWindow(
        window="",  # set by caller
        scans_in_window=len(scores),
        direction=direction,
        momentum=round(momentum, 4),
        buzz_change=round(buzz_change, 4),
        rank_change=rank_change,
        streak=streak,
    )


def _subsample(data: list, target: int) -> list:
    """Evenly subsample a list to ~target points, keeping first and last."""
    if len(data) <= target:
        return data
    step = (len(data) - 1) / (target - 1)
    indices = [round(i * step) for i in range(target)]
    return [data[i] for i in indices]


def _parse_timestamp(ts_str: str) -> datetime:
    """Parse an ISO timestamp string to a timezone-aware datetime."""
    dt = datetime.fromisoformat(ts_str)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def compute_windows(
    show_id: int,
    current_buzz: float,
    current_rank: int,
    storage: Storage,
) -> list[TrendWindow]:
    """Compute time-based trend windows from score history.

    Windows are defined by actual elapsed time, not scan count.
    Adapts automatically to any scan frequency.
    """
    series = storage.get_show_score_series(show_id, limit=MAX_SERIES_FETCH)
    if not series:
        return []

    now = datetime.now(timezone.utc)
    windows = []

    for name, hours in WINDOWS:
        cutoff = now - timedelta(hours=hours)

        # Filter to data points within this time window
        window_series = [
            (s[0], s[1]) for s in series
            if _parse_timestamp(s[2]) >= cutoff
        ]

        if not window_series:
            continue

        # Subsample large windows to keep analysis fast
        if len(window_series) > SUBSAMPLE_TARGET:
            window_series = _subsample(window_series, SUBSAMPLE_TARGET)

        w = _analyze_window(window_series, current_buzz, current_rank)
        if w:
            w.window = name
            windows.append(w)

    return windows


def detect_anomaly(
    show_id: int,
    current_buzz: float,
    current_rank: int,
    buzz_delta: float,
    storage: Storage,
) -> AnomalyInfo | None:
    """Detect if the current movement is statistically unusual for this show.

    Compares the current buzz delta to the show's own historical deltas
    using z-scores. Also checks for personal best rank/buzz.
    """
    series = storage.get_show_score_series(show_id, limit=MAX_SERIES_FETCH)
    if len(series) < ANOMALY_MIN_HISTORY:
        return None

    # Compute historical deltas from the series
    buzz_values = [s[0] for s in series]
    ranks = [s[1] for s in series]
    historical_deltas = [
        buzz_values[i] - buzz_values[i + 1]
        for i in range(len(buzz_values) - 1)
    ]

    if len(historical_deltas) < ANOMALY_MIN_HISTORY - 1:
        return None

    # Z-score: how unusual is this delta compared to this show's own history?
    mean_delta = sum(historical_deltas) / len(historical_deltas)
    variance = sum((d - mean_delta) ** 2 for d in historical_deltas) / len(historical_deltas)
    stddev = math.sqrt(variance) if variance > 0 else 0.0

    if stddev == 0:
        # All historical deltas identical — any change is technically infinite z
        # but practically this means the show has been perfectly stable
        if abs(buzz_delta) > RISING_THRESHOLD:
            return AnomalyInfo(
                is_anomalous=True,
                z_score=99.0,
                anomaly_type="UNUSUAL" if buzz_delta > 0 else "UNUSUAL DROP",
                detail=f"First significant movement after {len(historical_deltas)} stable scans",
            )
        return None

    z_score = (buzz_delta - mean_delta) / stddev

    # Personal best checks
    historical_best_rank = min(ranks)
    historical_best_buzz = max(buzz_values)
    personal_best = (
        current_rank < historical_best_rank
        or current_buzz > historical_best_buzz + 0.01
    )

    # Classify anomaly
    anomaly_type = None
    detail = None

    if z_score >= ANOMALY_Z_SURGE:
        anomaly_type = "SURGE"
        detail = (
            f"Buzz jump of {buzz_delta:+.3f} is {z_score:.1f} standard deviations "
            f"above this show's normal movement (mean: {mean_delta:+.3f}, "
            f"stddev: {stddev:.3f}, history: {len(historical_deltas)} scans)"
        )
    elif z_score >= ANOMALY_Z_SPIKE:
        anomaly_type = "SPIKE"
        detail = (
            f"Buzz jump of {buzz_delta:+.3f} is unusually high for this show "
            f"({z_score:.1f}σ above mean of {mean_delta:+.3f})"
        )
    elif z_score <= ANOMALY_Z_CRASH:
        anomaly_type = "CRASH"
        detail = (
            f"Buzz drop of {buzz_delta:+.3f} is unusually steep for this show "
            f"({abs(z_score):.1f}σ below mean of {mean_delta:+.3f})"
        )
    elif personal_best:
        anomaly_type = "RECORD HIGH"
        parts = []
        if current_rank < historical_best_rank:
            parts.append(f"new best rank #{current_rank} (prev: #{historical_best_rank})")
        if current_buzz > historical_best_buzz + 0.01:
            parts.append(f"new peak buzz {current_buzz:.3f} (prev: {historical_best_buzz:.3f})")
        detail = "Achieved " + " and ".join(parts)

    if anomaly_type is None:
        return None

    return AnomalyInfo(
        is_anomalous=True,
        z_score=round(z_score, 2),
        anomaly_type=anomaly_type,
        detail=detail,
        personal_best=personal_best,
    )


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
    windows: list[TrendWindow],
    anomaly: AnomalyInfo | None,
) -> str | None:
    """Assign a narrative label based on multi-scan patterns and windows."""
    # Anomaly labels override everything — they're the biggest story
    if anomaly and anomaly.is_anomalous:
        if anomaly.anomaly_type in ("SURGE", "SPIKE"):
            return "SURGE" if anomaly.anomaly_type == "SURGE" else "SPIKE"
        if anomaly.anomaly_type == "CRASH":
            return "CRASH"
        if anomaly.anomaly_type == "RECORD HIGH":
            return "RECORD HIGH"

    # Multi-window contradiction: compare shortest vs widest available window
    if len(windows) >= 2:
        short_w = next((w for w in windows if w.window == "short"), None)
        # Use widest available: week > long > medium
        wide_w = (
            next((w for w in windows if w.window == "week"), None)
            or next((w for w in windows if w.window == "long"), None)
        )
        if short_w and wide_w:
            rising_set = {TrendDirection.RISING, TrendDirection.PEAKING}
            if short_w.direction in rising_set and wide_w.direction == TrendDirection.FALLING:
                return "RECOVERING"
            if short_w.direction == TrendDirection.FALLING and wide_w.direction in rising_set:
                return "COOLING OFF"

    # HOT STREAK: rising/peaking for 3+ consecutive scans
    if streak >= STREAK_MIN:
        if combined >= PEAKING_THRESHOLD:
            return "DOMINANT"
        return "HOT STREAK"

    # BREAKOUT: appeared recently and now rising
    if was_new_recently and direction in (TrendDirection.RISING, TrendDirection.PEAKING):
        return "BREAKOUT"

    # COMEBACK: was falling, now rising
    if had_falling_before_rising and direction in (TrendDirection.RISING, TrendDirection.PEAKING):
        return "COMEBACK"

    # FADING: falling for 3+ consecutive scans
    if streak <= -STREAK_MIN:
        if peak_rank is not None and peak_rank <= 3:
            return "FADING"
        return "FALLING OFF"

    # DOMINANT: high buzz, stable at the top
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

    # Per-scan deltas (newest first)
    deltas = []
    for i in range(len(buzz_values) - 1):
        deltas.append(buzz_values[i] - buzz_values[i + 1])

    if buzz_values:
        current_delta = current_buzz - buzz_values[0]
        deltas.insert(0, current_delta)

    if deltas:
        current_direction = _classify_direction(deltas[0], current_buzz)
    else:
        current_direction = TrendDirection.NEW

    all_directions = [current_direction] + directions

    streak = _compute_streak(all_directions)
    momentum = sum(deltas) / len(deltas) if deltas else 0.0
    peak_rank = min(ranks) if ranks else None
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
    """Enrich a ScanResult with multi-scan trends, windows, and anomalies.

    Loads recent scan history and per-show score series from SQLite.
    Computes:
    - Basic deltas (vs previous scan)
    - Multi-scan streaks and labels
    - Window analysis (short/medium/long trajectories)
    - Anomaly detection (z-scores against show's own baseline)
    """
    history = storage.get_recent_scans(scan_type, limit=6)

    if not history:
        for s in current.airing + current.upcoming:
            s.trend = TrendInfo(direction=TrendDirection.NEW)
        return current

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

        # Basic deltas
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

        # Multi-scan analysis (from recent scan JSONs)
        analysis = analyze_show_history(
            show_id=aid,
            current_buzz=scored.buzz.combined,
            current_rank=scored.buzz.rank,
            history=history,
        )

        # Window analysis (from lightweight buzz_scores queries)
        windows = compute_windows(
            show_id=aid,
            current_buzz=scored.buzz.combined,
            current_rank=scored.buzz.rank,
            storage=storage,
        )

        # Anomaly detection
        anomaly = detect_anomaly(
            show_id=aid,
            current_buzz=scored.buzz.combined,
            current_rank=scored.buzz.rank,
            buzz_delta=buzz_delta,
            storage=storage,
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
            windows=windows,
            anomaly=anomaly,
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
            windows=windows,
            anomaly=anomaly,
        )

    return current
