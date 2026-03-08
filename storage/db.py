import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from models.discussion import DiscussionSummary
from models.show import Show
from models.subreddit import SubredditMapping
from models.trend import BuzzScore, ScanResult

SCHEMA = """
CREATE TABLE IF NOT EXISTS shows (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    anilist_id INTEGER NOT NULL,
    mal_id INTEGER,
    title_romaji TEXT NOT NULL,
    title_english TEXT,
    format TEXT,
    status TEXT NOT NULL,
    data JSON NOT NULL,
    last_seen TIMESTAMP NOT NULL,
    UNIQUE(anilist_id)
);

CREATE TABLE IF NOT EXISTS scans (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    scanned_at TIMESTAMP NOT NULL,
    scan_type TEXT NOT NULL,
    sources TEXT NOT NULL,
    result JSON NOT NULL
);

CREATE TABLE IF NOT EXISTS discussions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    anilist_id INTEGER NOT NULL,
    thread_id TEXT NOT NULL,
    subreddit TEXT NOT NULL,
    thread_type TEXT,
    comment_count INTEGER,
    upvotes INTEGER,
    upvote_ratio REAL,
    top_comments JSON,
    fetched_at TIMESTAMP NOT NULL,
    UNIQUE(thread_id)
);

CREATE TABLE IF NOT EXISTS buzz_scores (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    anilist_id INTEGER NOT NULL,
    scan_id INTEGER NOT NULL,
    combined REAL NOT NULL,
    rank INTEGER NOT NULL,
    signals JSON NOT NULL,
    scored_at TIMESTAMP NOT NULL,
    FOREIGN KEY (anilist_id) REFERENCES shows(anilist_id),
    FOREIGN KEY (scan_id) REFERENCES scans(id)
);

CREATE TABLE IF NOT EXISTS title_aliases (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    anilist_id INTEGER NOT NULL,
    search_title TEXT NOT NULL,
    found_via TEXT NOT NULL,
    created_at TIMESTAMP NOT NULL,
    UNIQUE(anilist_id, search_title)
);

-- Indexes for efficient queries
CREATE INDEX IF NOT EXISTS idx_buzz_scores_show_time
    ON buzz_scores(anilist_id, scored_at DESC);

CREATE INDEX IF NOT EXISTS idx_buzz_scores_scan
    ON buzz_scores(scan_id);

CREATE INDEX IF NOT EXISTS idx_scans_type_time
    ON scans(scan_type, scanned_at DESC);

CREATE INDEX IF NOT EXISTS idx_discussions_show
    ON discussions(anilist_id);

CREATE INDEX IF NOT EXISTS idx_shows_status
    ON shows(status);

CREATE TABLE IF NOT EXISTS subreddit_mappings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    anilist_id INTEGER NOT NULL,
    subreddit_name TEXT NOT NULL,
    subscribers INTEGER DEFAULT 0,
    active_users INTEGER DEFAULT 0,
    is_primary INTEGER DEFAULT 0,
    discovered_via TEXT NOT NULL DEFAULT 'search',
    confidence REAL DEFAULT 0.0,
    verified_at TIMESTAMP NOT NULL,
    last_refreshed TIMESTAMP NOT NULL,
    UNIQUE(anilist_id, subreddit_name)
);

CREATE INDEX IF NOT EXISTS idx_subreddit_mappings_anilist
    ON subreddit_mappings(anilist_id);
"""


class Storage:
    """SQLite storage layer. Works standalone — just instantiate and use."""

    def __init__(self, db_path: Path | None = None):
        if db_path is None:
            db_path = Path(__file__).parent.parent / "data" / "animescraper.db"
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _init_db(self):
        with sqlite3.connect(self.db_path) as conn:
            conn.executescript(SCHEMA)

    def _connect(self):
        return sqlite3.connect(self.db_path)

    def save_scan(self, result: ScanResult, scan_type: str = "trending") -> int:
        """Save a complete scan result. Returns the scan ID."""
        with self._connect() as conn:
            cursor = conn.execute(
                "INSERT INTO scans (scanned_at, scan_type, sources, result) VALUES (?, ?, ?, ?)",
                (
                    result.scanned_at.isoformat(),
                    scan_type,
                    ",".join(result.sources),
                    result.model_dump_json(),
                ),
            )
            scan_id = cursor.lastrowid

            for scored in result.airing + result.upcoming:
                self._save_show(conn, scored.show)
                self._save_buzz_score(conn, scored.show.anilist_id, scan_id, scored.buzz)
                if scored.discussion:
                    self._save_discussion(
                        conn, scored.show.anilist_id, scored.discussion
                    )

            return scan_id

    def _save_show(self, conn: sqlite3.Connection, show: Show):
        conn.execute(
            """INSERT INTO shows (anilist_id, mal_id, title_romaji, title_english, format, status, data, last_seen)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(anilist_id) DO UPDATE SET
                   data = excluded.data,
                   last_seen = excluded.last_seen""",
            (
                show.anilist_id,
                show.mal_id,
                show.title_romaji,
                show.title_english,
                show.format,
                show.status.value,
                show.model_dump_json(),
                show.fetched_at.isoformat(),
            ),
        )

    def _save_buzz_score(
        self,
        conn: sqlite3.Connection,
        anilist_id: int,
        scan_id: int,
        buzz: BuzzScore,
    ):
        conn.execute(
            "INSERT INTO buzz_scores (anilist_id, scan_id, combined, rank, signals, scored_at) VALUES (?, ?, ?, ?, ?, ?)",
            (
                anilist_id,
                scan_id,
                buzz.combined,
                buzz.rank,
                buzz.model_dump_json(),
                buzz.scored_at.isoformat(),
            ),
        )

    def _save_discussion(
        self,
        conn: sqlite3.Connection,
        anilist_id: int,
        discussion: DiscussionSummary,
    ):
        for thread in [discussion.latest_episode_thread, discussion.hottest_thread]:
            if thread is None:
                continue
            conn.execute(
                """INSERT INTO discussions (anilist_id, thread_id, subreddit, thread_type, comment_count, upvotes, upvote_ratio, top_comments, fetched_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT(thread_id) DO UPDATE SET
                       comment_count = excluded.comment_count,
                       upvotes = excluded.upvotes,
                       upvote_ratio = excluded.upvote_ratio,
                       top_comments = excluded.top_comments,
                       fetched_at = excluded.fetched_at""",
                (
                    anilist_id,
                    thread.thread_id,
                    thread.subreddit,
                    thread.thread_type,
                    thread.comment_count,
                    thread.upvotes,
                    thread.upvote_ratio,
                    json.dumps(
                        [c.model_dump() for c in thread.top_comments], default=str
                    ),
                    datetime.now(timezone.utc).isoformat(),
                ),
            )

    def get_latest_scan(self, scan_type: str = "trending") -> ScanResult | None:
        """Load the most recent scan of a given type."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT result FROM scans WHERE scan_type = ? ORDER BY scanned_at DESC LIMIT 1",
                (scan_type,),
            ).fetchone()
            if row:
                return ScanResult.model_validate_json(row[0])
            return None

    def get_recent_scans(
        self, scan_type: str = "trending", limit: int = 6
    ) -> list[ScanResult]:
        """Load the N most recent scans of a given type, newest first."""
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT result FROM scans WHERE scan_type = ? ORDER BY scanned_at DESC LIMIT ?",
                (scan_type, limit),
            ).fetchall()
            return [ScanResult.model_validate_json(row[0]) for row in rows]

    def get_show_history(
        self, anilist_id: int, limit: int = 10
    ) -> list[BuzzScore]:
        """Get historical buzz scores for a show."""
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT signals FROM buzz_scores WHERE anilist_id = ? ORDER BY scored_at DESC LIMIT ?",
                (anilist_id, limit),
            ).fetchall()
            return [BuzzScore.model_validate_json(row[0]) for row in rows]

    def get_show_score_series(
        self, anilist_id: int, limit: int = 100
    ) -> list[tuple[float, int, str]]:
        """Get lightweight (combined, rank, scored_at) tuples, newest first.

        Much cheaper than get_show_history — no JSON parsing, just the
        numbers needed for window analysis and anomaly detection.
        """
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT combined, rank, scored_at FROM buzz_scores "
                "WHERE anilist_id = ? ORDER BY scored_at DESC LIMIT ?",
                (anilist_id, limit),
            ).fetchall()
            return [(r[0], r[1], r[2]) for r in rows]

    def save_title_alias(
        self, anilist_id: int, search_title: str, found_via: str
    ) -> None:
        """Save a working Reddit search title for a show.

        When a particular search term successfully finds Reddit threads,
        store it so future scans can skip the trial-and-error.
        """
        with self._connect() as conn:
            conn.execute(
                """INSERT INTO title_aliases (anilist_id, search_title, found_via, created_at)
                   VALUES (?, ?, ?, ?)
                   ON CONFLICT(anilist_id, search_title) DO NOTHING""",
                (
                    anilist_id,
                    search_title,
                    found_via,
                    datetime.now(timezone.utc).isoformat(),
                ),
            )

    def get_title_alias(self, anilist_id: int) -> str | None:
        """Get the last known working Reddit search title for a show."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT search_title FROM title_aliases WHERE anilist_id = ? ORDER BY created_at DESC LIMIT 1",
                (anilist_id,),
            ).fetchone()
            return row[0] if row else None

    # --- Subreddit mappings ---

    def save_subreddit_mapping(self, mapping: SubredditMapping) -> None:
        """Save or update a subreddit mapping (upsert on anilist_id + subreddit_name)."""
        with self._connect() as conn:
            conn.execute(
                """INSERT INTO subreddit_mappings
                   (anilist_id, subreddit_name, subscribers, active_users,
                    is_primary, discovered_via, confidence, verified_at, last_refreshed)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT(anilist_id, subreddit_name) DO UPDATE SET
                       subscribers = excluded.subscribers,
                       active_users = excluded.active_users,
                       is_primary = excluded.is_primary,
                       discovered_via = excluded.discovered_via,
                       confidence = excluded.confidence,
                       verified_at = excluded.verified_at,
                       last_refreshed = excluded.last_refreshed""",
                (
                    mapping.anilist_id,
                    mapping.subreddit_name,
                    mapping.subscribers,
                    mapping.active_users,
                    int(mapping.is_primary),
                    mapping.discovered_via,
                    mapping.confidence,
                    mapping.verified_at.isoformat(),
                    mapping.last_refreshed.isoformat(),
                ),
            )

    def get_subreddit_mappings(self, anilist_id: int) -> list[SubredditMapping]:
        """Get all subreddit mappings for a show, ordered by confidence descending."""
        with self._connect() as conn:
            rows = conn.execute(
                """SELECT anilist_id, subreddit_name, subscribers, active_users,
                          is_primary, discovered_via, confidence, verified_at, last_refreshed
                   FROM subreddit_mappings
                   WHERE anilist_id = ?
                   ORDER BY confidence DESC""",
                (anilist_id,),
            ).fetchall()
            return [
                SubredditMapping(
                    anilist_id=r[0],
                    subreddit_name=r[1],
                    subscribers=r[2],
                    active_users=r[3],
                    is_primary=bool(r[4]),
                    discovered_via=r[5],
                    confidence=r[6],
                    verified_at=datetime.fromisoformat(r[7]),
                    last_refreshed=datetime.fromisoformat(r[8]),
                )
                for r in rows
            ]

    def get_primary_subreddit(self, anilist_id: int) -> SubredditMapping | None:
        """Get the primary subreddit for a show, or None."""
        with self._connect() as conn:
            row = conn.execute(
                """SELECT anilist_id, subreddit_name, subscribers, active_users,
                          is_primary, discovered_via, confidence, verified_at, last_refreshed
                   FROM subreddit_mappings
                   WHERE anilist_id = ? AND is_primary = 1
                   LIMIT 1""",
                (anilist_id,),
            ).fetchone()
            if row is None:
                return None
            return SubredditMapping(
                anilist_id=row[0],
                subreddit_name=row[1],
                subscribers=row[2],
                active_users=row[3],
                is_primary=bool(row[4]),
                discovered_via=row[5],
                confidence=row[6],
                verified_at=datetime.fromisoformat(row[7]),
                last_refreshed=datetime.fromisoformat(row[8]),
            )

    def needs_subreddit_refresh(self, anilist_id: int, max_age_hours: int = 168) -> bool:
        """Check if subreddit mappings for a show need refreshing."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT MAX(last_refreshed) FROM subreddit_mappings WHERE anilist_id = ?",
                (anilist_id,),
            ).fetchone()
            if row is None or row[0] is None:
                return True
            last = datetime.fromisoformat(row[0])
            if last.tzinfo is None:
                last = last.replace(tzinfo=timezone.utc)
            age = datetime.now(timezone.utc) - last
            return age.total_seconds() > max_age_hours * 3600
