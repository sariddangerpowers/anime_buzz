"""Shared helpers for Reddit scrapers (public JSON API and PRAW).

Canonical home for title normalization, thread classification,
search candidate building, and discussion aggregation.
"""

from models.discussion import DiscussionSummary, RedditThread
from models.show import ShowStatus

_TRAILER_KEYWORDS = {"pv", "trailer", "teaser"}
_NEWS_KEYWORDS = {"visual", "poster", "announce", "announced", "key visual"}

# Unicode chars commonly found in anime titles that break Reddit search
_UNICODE_REPLACEMENTS = {
    "\u2019": "'",   # RIGHT SINGLE QUOTATION MARK
    "\u2018": "'",   # LEFT SINGLE QUOTATION MARK
    "\u201c": '"',   # LEFT DOUBLE QUOTATION MARK
    "\u201d": '"',   # RIGHT DOUBLE QUOTATION MARK
    "\u2014": "-",   # EM DASH
    "\u2013": "-",   # EN DASH
    "\u00d7": "x",   # MULTIPLICATION SIGN (used in crossover titles)
}


def normalize_title(title: str) -> str:
    """Replace Unicode characters that break Reddit search."""
    for char, replacement in _UNICODE_REPLACEMENTS.items():
        title = title.replace(char, replacement)
    return title


def classify_thread(title: str) -> str:
    """Classify a Reddit thread by its title."""
    lower = title.lower()
    if "episode" in lower and ("discussion" in lower or any(c.isdigit() for c in lower)):
        return "episode_discussion"
    if any(kw in lower for kw in _TRAILER_KEYWORDS):
        return "trailer"
    if any(kw in lower for kw in _NEWS_KEYWORDS):
        return "news"
    return "other"


def extract_working_title(query: str) -> str:
    """Extract the effective title from a search query string."""
    return query.strip('"').replace(" episode discussion", "").strip('"')


def build_candidates(
    title: str,
    alt_title: str | None,
    known_alias: str | None,
    status: ShowStatus,
) -> list[tuple[str, str, str]]:
    """Build (query, sort, time_filter) search candidates in priority order."""
    title = normalize_title(title)
    if alt_title:
        alt_title = normalize_title(alt_title)
    if known_alias:
        known_alias = normalize_title(known_alias)

    candidates: list[tuple[str, str, str]] = []

    if status == ShowStatus.RELEASING:
        if known_alias:
            candidates.append((f'"{known_alias}" episode discussion', "new", "week"))
        candidates.append((f'"{title}" episode discussion', "new", "week"))
        if alt_title and alt_title != title:
            candidates.append((f'"{alt_title}" episode discussion', "new", "week"))
        # Broader fallbacks
        if alt_title and alt_title != title:
            candidates.append((f'"{alt_title}"', "hot", "week"))
        candidates.append((f'"{title}"', "hot", "week"))
    else:
        if known_alias:
            candidates.append((f'"{known_alias}"', "hot", "month"))
        candidates.append((f'"{title}"', "hot", "month"))
        if alt_title and alt_title != title:
            candidates.append((f'"{alt_title}"', "hot", "month"))

    return candidates


def aggregate_discussion(
    title: str,
    threads: list[RedditThread],
    top_comments: list,
) -> tuple[DiscussionSummary, str | None]:
    """Aggregate threads into a DiscussionSummary.

    Expects ``top_comments`` to already be attached to the target thread.
    Returns (summary, None) — working_title is resolved by the caller.
    """
    episode_threads = [t for t in threads if t.thread_type == "episode_discussion"]
    latest_episode = episode_threads[0] if episode_threads else None
    hottest = max(threads, key=lambda t: t.comment_count)

    total_comments = sum(t.comment_count for t in threads)
    total_upvotes = sum(t.upvotes for t in threads)
    avg_ratio = sum(t.upvote_ratio for t in threads) / len(threads)

    return (
        DiscussionSummary(
            show_title=title,
            threads_found=len(threads),
            total_comments=total_comments,
            total_upvotes=total_upvotes,
            avg_upvote_ratio=round(avg_ratio, 4),
            latest_episode_thread=latest_episode,
            hottest_thread=hottest if hottest != latest_episode else None,
            top_voices=top_comments,
        ),
        None,
    )
