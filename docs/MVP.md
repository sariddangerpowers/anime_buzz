# Phase 1 — MVP Specification

**Goal**: Fetch trending + upcoming anime from AniList, scrape Reddit discussion threads via public JSON API for community voices, compute a composite buzz score blending platform metrics with real engagement, and output ranked JSON complete with top user comments.

**Core value prop**: Not just *what's hot* (AniList metrics) but *why it's hot* (Reddit user voices). Covers both airing shows and pre-release hype.

---

## Scope

### In Scope

- AniList GraphQL scraper (trending airing + hyped upcoming shows)
- Reddit scraper via public JSON API — no auth, no PRAW (episode discussions, trailer posts, top comments)
- Pydantic data models for shows, discussions, and scores
- Composite buzz scoring blending AniList metrics + Reddit engagement
- Status-aware scoring (airing vs. upcoming shows weighted differently)
- SQLite database for storing scans, snapshots, and discussion data
- JSON output to stdout or file, with both scores and user voice quotes
- Pretty terminal output via `rich`
- CLI with `scan`, `scan --upcoming`, and `airing` commands
- Config via YAML with sensible defaults
- Every module independently importable and usable outside the CLI pipeline

### Out of Scope (Deferred)

- Reddit PRAW upgrade (Phase 2 — higher rate limits)
- Jikan/MAL scraper (Phase 2)
- Trend velocity / direction detection (Phase 2 — needs multiple snapshots)
- LLM summarization (Phase 3)
- Scheduling / daemon mode (Phase 4)
- Any UI beyond CLI

---

## Development Environment

```bash
# Create venv with uv
uv venv

# Activate (Windows)
.venv\Scripts\activate

# Activate (Linux — future)
source .venv/bin/activate

# Install
uv pip install -r requirements.txt
```

### Platform-Agnostic Rules

All code must work on both Windows and Linux without changes:

- **`pathlib.Path`** for every file/directory path — never string concat with separators
- **`sqlite3`** — stdlib, identical behavior across platforms
- **`httpx`** — cross-platform HTTP
- **No shell commands**, no `os.system()`, no subprocess calls to platform-specific tools
- **No hardcoded paths** — derive from `Path(__file__).parent` or config
- **UTF-8 explicit** — always pass `encoding="utf-8"` when opening files
- **Line endings** — `.gitattributes` with `* text=auto` and `*.py text eol=lf`

---

## File Structure

```
animescraper/
├── main.py                        # Typer CLI — wires the pipeline
├── requirements.txt
├── .gitattributes                 # LF line endings for Python files
├── config/
│   ├── __init__.py
│   ├── settings.py                # Pydantic Settings with YAML loading
│   └── config.example.yaml        # Example config (scoring weights)
├── scrapers/
│   ├── __init__.py
│   ├── base.py                    # BaseScraper ABC
│   ├── anilist.py                 # AniList GraphQL client
│   └── reddit.py                  # Reddit public JSON API
├── models/
│   ├── __init__.py
│   ├── show.py                    # Show, ShowStatus
│   ├── discussion.py              # RedditThread, Comment, DiscussionSummary
│   └── trend.py                   # BuzzScore, ScoredShow, ScanResult
├── analysis/
│   ├── __init__.py
│   └── scoring.py                 # Buzz score computation (status-aware)
├── output/
│   ├── __init__.py
│   └── formatter.py               # JSON + rich table formatting
├── storage/
│   ├── __init__.py
│   └── db.py                      # SQLite storage layer
└── data/                          # Created at runtime
    └── animescraper.db            # SQLite database
```

Note: `__init__.py` in every package. Each one re-exports the public API of its module so consumers get clean imports.

---

## Dependencies

```
httpx>=0.27              # Async HTTP client (AniList + Reddit JSON)
pydantic>=2.0            # Data models, validation, serialization
pydantic-settings>=2.0   # Settings management with env/yaml support
typer>=0.9               # CLI framework
pyyaml>=6.0              # Config file parsing
rich>=13.0               # Terminal tables, progress bars, formatting
```

Reddit public JSON API uses `httpx` — same client as AniList. No auth library needed.

---

## Module Independence

The pipeline is `scrape → normalize → score → output`, but **every module works standalone**. The CLI wires them together; nothing else assumes the pipeline exists.

### Dependency Graph (What Imports What)

```
models/          → (nothing — pure data, no imports from other project modules)
config/          → models/ (for type references in settings)
scrapers/        → models/, config/
analysis/        → models/
output/          → models/
storage/         → models/
main.py          → everything (pipeline wiring)
```

No circular dependencies. `models/` is the foundation — everything depends on it, it depends on nothing.

### Standalone Usage Examples

```python
# --- Scraper standalone ---
import asyncio
from scrapers.anilist import AniListScraper

async def main():
    scraper = AniListScraper()
    shows = await scraper.fetch_trending(limit=5)
    for show in shows:
        print(f"{show.title_english}: trending={show.trending}, pop={show.popularity}")

asyncio.run(main())
```

```python
# --- Reddit standalone ---
import asyncio
from scrapers.reddit import RedditScraper

async def main():
    scraper = RedditScraper()
    discussion = await scraper.fetch_discussion("Solo Leveling")
    print(f"Threads found: {discussion.threads_found}")
    for voice in discussion.top_voices:
        print(f"  [{voice.score}] {voice.body[:80]}...")

asyncio.run(main())
```

```python
# --- Scorer standalone (on hand-crafted or loaded data) ---
from analysis.scoring import score_shows
scored = score_shows(my_shows, my_discussions)
for s in scored:
    print(f"#{s.buzz.rank} {s.show.title_english}: {s.buzz.combined:.2f}")
```

```python
# --- Storage standalone ---
from storage.db import Storage
db = Storage()
latest = db.get_latest_scan("trending")
if latest:
    for show in latest.airing:
        print(show.show.title_english, show.buzz.combined)
```

```python
# --- Output standalone (format any ScoredShow list) ---
from output.formatter import to_json, to_rich_table
json_str = to_json(my_scored_shows)
to_rich_table(my_scored_shows)  # prints to terminal
```

---

## Data Models

### `Show` (models/show.py)

```python
class ShowStatus(str, Enum):
    RELEASING = "RELEASING"               # Currently airing
    NOT_YET_RELEASED = "NOT_YET_RELEASED" # Announced / upcoming / hyped
    FINISHED = "FINISHED"                 # Done airing

class Show(BaseModel):
    """Canonical anime representation, normalized from any source."""
    anilist_id: int
    mal_id: int | None = None
    title_romaji: str
    title_english: str | None = None
    title_native: str | None = None
    format: str                             # TV, MOVIE, OVA, ONA, SPECIAL
    status: ShowStatus
    season: str | None = None               # WINTER, SPRING, SUMMER, FALL
    season_year: int | None = None
    episodes: int | None = None
    current_episode: int | None = None
    next_airing_episode: int | None = None
    next_airing_at: datetime | None = None
    average_score: int | None = None        # 0-100
    mean_score: int | None = None           # 0-100
    popularity: int = 0                     # Users with it on their list (incl. planning)
    trending: int = 0                       # AniList trending score
    favourites: int = 0
    genres: list[str] = []
    tags: list[str] = []                    # AniList tags (e.g., "Isekai", "Reincarnation")
    studios: list[str] = []
    cover_image: str | None = None
    source_material: str | None = None      # MANGA, LIGHT_NOVEL, ORIGINAL, etc.
    fetched_at: datetime
```

### `Discussion` (models/discussion.py)

```python
class Comment(BaseModel):
    """A single Reddit comment — a user voice."""
    body: str                               # Comment text
    score: int                              # Upvotes minus downvotes
    author: str
    created_at: datetime
    permalink: str

class RedditThread(BaseModel):
    """A Reddit post about a show."""
    thread_id: str
    title: str
    subreddit: str
    url: str
    upvotes: int
    upvote_ratio: float                     # 0.0-1.0
    comment_count: int
    created_at: datetime
    thread_type: str                        # "episode_discussion", "trailer", "news", "other"
    top_comments: list[Comment] = []        # Top N comments by score

class DiscussionSummary(BaseModel):
    """Aggregated Reddit discussion data for a show."""
    show_title: str
    threads_found: int
    total_comments: int                     # Sum across all threads
    total_upvotes: int                      # Sum across all threads
    avg_upvote_ratio: float
    latest_episode_thread: RedditThread | None = None
    hottest_thread: RedditThread | None = None    # Highest engagement
    top_voices: list[Comment] = []          # Top comments across all threads — the user voice
```

### `BuzzScore` (models/trend.py)

```python
class BuzzScore(BaseModel):
    """Composite buzz score with signal breakdown."""
    # AniList signals (normalized 0-1)
    trending_signal: float
    popularity_signal: float
    score_signal: float
    favourites_signal: float

    # Reddit signals (normalized 0-1)
    discussion_volume_signal: float         # Total comments across threads
    discussion_engagement_signal: float     # Upvote ratio + comment density
    voice_count: int                        # Number of top comments captured

    # Combined
    combined: float                         # Weighted sum, 0-1
    rank: int
    scored_at: datetime

class ScoredShow(BaseModel):
    """The main output type: show + score + community discussion."""
    show: Show
    buzz: BuzzScore
    discussion: DiscussionSummary | None = None

class ScanResult(BaseModel):
    """Complete scan output."""
    scanned_at: datetime
    sources: list[str]                      # ["anilist", "reddit"]
    show_count: int
    airing: list[ScoredShow]
    upcoming: list[ScoredShow]
```

---

## Scoring Algorithm

### Signal Normalization

Each signal is min-max normalized across the current batch:

```
normalized = (value - min) / (max - min)    # if max != min
normalized = 0.5                            # if all values equal
```

### Weight Profiles

Weights shift based on show status because different signals matter at different lifecycle stages.

#### Airing Shows

| Signal | Weight | Rationale |
|--------|--------|-----------|
| `trending` | 0.20 | AniList's trending metric — responsive to current activity |
| `popularity` | 0.10 | Total reach — big shows stay popular even on off-weeks |
| `average_score` | 0.10 | Quality signal |
| `favourites` | 0.05 | Deep affinity |
| `discussion_volume` | 0.30 | **The main signal** — comment count on episode threads = organic engagement |
| `discussion_engagement` | 0.25 | Quality of engagement — upvote ratio, comment density |

Discussion signals dominate for airing shows. A show with 12k comments on its latest episode thread is buzzing regardless of its AniList trending rank.

#### Upcoming Shows (Pre-Release)

| Signal | Weight | Rationale |
|--------|--------|-----------|
| `trending` | 0.25 | Spikes on PV drops and announcements |
| `popularity` | 0.25 | Planning-list count = pre-release demand |
| `average_score` | 0.00 | No score yet (or reflects source material, not the anime) |
| `favourites` | 0.10 | Source material fans already committed |
| `discussion_volume` | 0.25 | Trailer/announcement thread engagement |
| `discussion_engagement` | 0.15 | Quality of hype discussion |

#### No Reddit Data Available

If Reddit scraping fails or returns nothing for a show, the scorer falls back to AniList-only weights:

| Signal | Weight |
|--------|--------|
| `trending` | 0.40 |
| `popularity` | 0.25 |
| `average_score` | 0.20 |
| `favourites` | 0.15 |

The scorer never crashes on missing data — it adapts.

### Combined Score

```
combined = sum(signal * weight for signal, weight in active_profile.items())
```

Range: 0.0 to 1.0. Airing and upcoming shows are ranked separately within their category.

---

## AniList Scraper

### GraphQL Queries

#### Trending Airing Shows

```graphql
query ($page: Int, $perPage: Int) {
  Page(page: $page, perPage: $perPage) {
    media(sort: TRENDING_DESC, type: ANIME, status: RELEASING) {
      id
      idMal
      title { romaji english native }
      format
      status
      season
      seasonYear
      episodes
      nextAiringEpisode { episode airingAt }
      averageScore
      meanScore
      popularity
      trending
      favourites
      genres
      tags(sort: RANK) { name rank }
      studios(isMain: true) { nodes { name } }
      coverImage { large }
      source
    }
  }
}
```

#### Hyped Upcoming Shows

```graphql
query ($page: Int, $perPage: Int) {
  Page(page: $page, perPage: $perPage) {
    media(sort: POPULARITY_DESC, type: ANIME, status: NOT_YET_RELEASED) {
      # same fields
    }
  }
}
```

Also query `sort: TRENDING_DESC, status: NOT_YET_RELEASED` separately to catch shows that may not have high total popularity yet but are spiking right now (recent PV drop, announcement).

#### Show Search

```graphql
query ($search: String) {
  Media(search: $search, type: ANIME) {
    # same fields
  }
}
```

#### Airing Schedule

```graphql
query ($start: Int, $end: Int) {
  Page(perPage: 50) {
    airingSchedules(airingAt_greater: $start, airingAt_lesser: $end, sort: TIME) {
      airingAt
      episode
      media {
        id
        title { romaji english }
        popularity
        trending
      }
    }
  }
}
```

### Rate Limiting

90 requests/minute. MVP makes 3-5 requests per scan. No concern.

### Standalone API

```python
class AniListScraper(BaseScraper):
    async def fetch_trending(self, limit=20) -> list[Show]: ...
    async def fetch_upcoming(self, limit=10) -> list[Show]: ...
    async def fetch_show(self, title: str) -> Show | None: ...
    async def fetch_airing_schedule(self, hours=48) -> list[AiringEntry]: ...
```

---

## Reddit Scraper

### MVP Approach: Public JSON API

No auth, no PRAW, no app registration. Just `httpx` GET requests with `.json` appended to Reddit URLs.

#### How It Works

Reddit serves JSON for any page when you append `.json` to the URL or use the `/search.json` endpoint. Requires a descriptive `User-Agent` header (Reddit blocks generic user agents).

```python
headers = {"User-Agent": "animescraper/0.1 (educational project)"}
```

#### Search for Threads

**Airing shows — find episode discussion threads:**
```
GET https://www.reddit.com/r/anime/search.json
    ?q="{title}" episode discussion
    &restrict_sr=on
    &sort=new
    &t=week
    &limit=5
```

**Upcoming shows — find announcement/trailer threads:**
```
GET https://www.reddit.com/r/anime/search.json
    ?q="{title}"
    &restrict_sr=on
    &sort=hot
    &t=month
    &limit=10
```

#### Fetch Comments from a Thread

```
GET https://www.reddit.com/r/anime/comments/{thread_id}.json
    ?sort=top
    &limit=10
```

Response is an array of two "Listing" objects:
- `[0]` — the post itself
- `[1]` — the comment tree

Extract top-level comments from `[1].data.children`, sorted by `score`.

#### Thread Type Classification

Simple keyword matching on thread title:
- Contains "episode" + ("discussion" or a number) → `episode_discussion`
- Contains "PV" or "trailer" or "teaser" → `trailer`
- Contains "visual" or "poster" or "announce" → `news`
- Everything else → `other`

#### Rate Limiting

~10 requests/minute for unauthenticated access. For 20 shows × 2 requests each (search + top thread) = 40 requests → ~4 minutes per scan.

Implementation:
- Track request timestamps
- Sleep between requests to stay under limit
- Use `asyncio.sleep()` for non-blocking delays

This is the main bottleneck in MVP scan time. Acceptable for a CLI tool. Phase 2 PRAW upgrade reduces this to ~40 seconds.

#### Error Handling

- **429 Too Many Requests**: back off, retry after delay
- **403 Forbidden**: bad User-Agent or Reddit blocking. Log warning, continue without Reddit data.
- **No results**: show has no Reddit presence. `DiscussionSummary` with zero counts, no voices.
- **Network errors**: log, skip, continue. Reddit is always optional.

### Standalone API

```python
class RedditScraper(BaseScraper):
    async def fetch_discussion(self, title: str, status: ShowStatus) -> DiscussionSummary: ...
    async def fetch_thread_comments(self, thread_id: str, limit=10) -> list[Comment]: ...
    async def search_threads(self, query: str, sort="new", time="week") -> list[RedditThread]: ...
```

---

## SQLite Storage

### Why SQLite

- Zero setup — stdlib `sqlite3`, file-based, no server
- Cross-platform — identical behavior on Windows and Linux
- Queryable — can ask "what was trending last week?" later
- Supports snapshots natively — each scan is a row with a timestamp
- Phase 2 trend detection becomes a simple SQL query (compare latest two scans)

### Schema

```sql
CREATE TABLE IF NOT EXISTS shows (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    anilist_id INTEGER NOT NULL,
    mal_id INTEGER,
    title_romaji TEXT NOT NULL,
    title_english TEXT,
    format TEXT,
    status TEXT NOT NULL,
    data JSON NOT NULL,              -- Full Show model as JSON
    last_seen TIMESTAMP NOT NULL,
    UNIQUE(anilist_id)
);

CREATE TABLE IF NOT EXISTS scans (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    scanned_at TIMESTAMP NOT NULL,
    scan_type TEXT NOT NULL,          -- "trending", "upcoming", "show_lookup"
    sources TEXT NOT NULL,            -- "anilist,reddit"
    result JSON NOT NULL              -- Full ScanResult as JSON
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
    top_comments JSON,               -- List of Comment models as JSON
    fetched_at TIMESTAMP NOT NULL,
    UNIQUE(thread_id),
    FOREIGN KEY (anilist_id) REFERENCES shows(anilist_id)
);

CREATE TABLE IF NOT EXISTS buzz_scores (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    anilist_id INTEGER NOT NULL,
    scan_id INTEGER NOT NULL,
    combined REAL NOT NULL,
    rank INTEGER NOT NULL,
    signals JSON NOT NULL,           -- Full signal breakdown as JSON
    scored_at TIMESTAMP NOT NULL,
    FOREIGN KEY (anilist_id) REFERENCES shows(anilist_id),
    FOREIGN KEY (scan_id) REFERENCES scans(id)
);
```

### DB Path

```python
from pathlib import Path

DEFAULT_DB_PATH = Path(__file__).parent.parent / "data" / "animescraper.db"
```

The `data/` directory is created automatically if it doesn't exist. `pathlib` ensures this works on both Windows and Linux.

### Standalone API

```python
class Storage:
    def __init__(self, db_path: Path | None = None): ...
    def save_scan(self, result: ScanResult) -> int: ...
    def save_show(self, show: Show) -> None: ...
    def save_discussion(self, anilist_id: int, summary: DiscussionSummary) -> None: ...
    def get_latest_scan(self, scan_type: str) -> ScanResult | None: ...
    def get_show_history(self, anilist_id: int, limit: int = 10) -> list[BuzzScore]: ...
```

---

## CLI Interface

Built with Typer. Uses `rich` for pretty output.

### `scan` Command

```bash
# Default: fetch trending airing + top upcoming, score them, print JSON
python main.py scan

# Only airing shows
python main.py scan --airing

# Only upcoming / pre-release hyped shows
python main.py scan --upcoming

# Look up a specific show
python main.py scan --show "solo leveling"

# Control result count
python main.py scan --limit 30

# Save to file
python main.py scan --output trends.json

# Pretty table in terminal (instead of JSON)
python main.py scan --pretty
```

### `airing` Command

```bash
# Episode air times for the next 48 hours
python main.py airing

# Narrower window
python main.py airing --hours 24
```

### Default Behavior

`python main.py scan` with no flags:
1. Fetches top 15 trending airing shows from AniList
2. Fetches top 10 hyped upcoming shows from AniList
3. For each show, searches Reddit for discussion threads + grabs top comments
4. Computes buzz scores (airing and upcoming weighted separately)
5. Prints a `rich` table to terminal showing rank, title, buzz score, top comment snippet
6. Stores the scan in SQLite

### Output Format (JSON)

```json
{
  "scanned_at": "2026-03-08T14:30:00Z",
  "sources": ["anilist", "reddit"],
  "show_count": 25,
  "airing": [
    {
      "show": {
        "anilist_id": 151807,
        "title_romaji": "Ore dake Level Up na Ken Season 2",
        "title_english": "Solo Leveling Season 2",
        "format": "TV",
        "status": "RELEASING",
        "current_episode": 12,
        "average_score": 84,
        "popularity": 245000,
        "trending": 9800,
        "favourites": 18200,
        "genres": ["Action", "Adventure", "Fantasy"],
        "tags": ["Monsters", "Overpowered Main Character"],
        "studios": ["A-1 Pictures"]
      },
      "buzz": {
        "combined": 0.94,
        "rank": 1,
        "trending_signal": 0.95,
        "popularity_signal": 0.87,
        "score_signal": 0.76,
        "favourites_signal": 0.82,
        "discussion_volume_signal": 1.0,
        "discussion_engagement_signal": 0.96,
        "voice_count": 10
      },
      "discussion": {
        "threads_found": 3,
        "total_comments": 14200,
        "total_upvotes": 18500,
        "avg_upvote_ratio": 0.97,
        "latest_episode_thread": {
          "title": "[Spoilers] Solo Leveling Season 2 - Episode 12 discussion",
          "comment_count": 12800,
          "upvotes": 15200,
          "upvote_ratio": 0.98
        },
        "top_voices": [
          {
            "body": "The animation during the ant king fight was absolutely movie quality. MAPPA could never.",
            "score": 4200,
            "author": "sakuga_enjoyer"
          },
          {
            "body": "That OST drop when he entered the gate... I had to pause and just sit there for a minute.",
            "score": 3100,
            "author": "anime_ost_collector"
          }
        ]
      }
    }
  ],
  "upcoming": [
    {
      "show": {
        "anilist_id": 163134,
        "title_english": "Chainsaw Man Part 3",
        "status": "NOT_YET_RELEASED",
        "popularity": 380000,
        "trending": 7200,
        "favourites": 52000
      },
      "buzz": {
        "combined": 0.88,
        "rank": 1,
        "trending_signal": 0.85,
        "popularity_signal": 1.0,
        "score_signal": 0.0,
        "favourites_signal": 0.95,
        "discussion_volume_signal": 0.72,
        "discussion_engagement_signal": 0.68,
        "voice_count": 8
      },
      "discussion": {
        "threads_found": 5,
        "total_comments": 9400,
        "hottest_thread": {
          "title": "Chainsaw Man Part 3 - Official Trailer",
          "comment_count": 8100,
          "upvotes": 22000,
          "upvote_ratio": 0.96,
          "thread_type": "trailer"
        },
        "top_voices": [
          {
            "body": "MAPPA actually cooked this time. The trailer looks insane compared to S1.",
            "score": 5800,
            "author": "csm_manga_reader"
          }
        ]
      }
    }
  ]
}
```

---

## Implementation Order

Build bottom-up. Each step produces testable, standalone output before moving on.

### Step 1: Project Scaffolding

- `requirements.txt`
- `.gitattributes` (LF line endings)
- All `__init__.py` files
- `data/` directory with `.gitkeep`

**Verify**: `uv venv && uv pip install -r requirements.txt` succeeds.

### Step 2: Models

- `models/show.py` — `Show`, `ShowStatus`
- `models/discussion.py` — `Comment`, `RedditThread`, `DiscussionSummary`
- `models/trend.py` — `BuzzScore`, `ScoredShow`, `ScanResult`

**Verify**: instantiate models in REPL, serialize to JSON, confirm round-trip. Models work with zero external dependencies besides pydantic.

### Step 3: Config

- `config/settings.py` — Pydantic Settings class with defaults for everything
- `config/config.example.yaml` — example with scoring weights

**Verify**: load default settings with no config file present. Load with config file.

### Step 4: AniList Scraper

- `scrapers/base.py` — `BaseScraper` ABC
- `scrapers/anilist.py` — `AniListScraper` implementing all queries

**Verify**: run scraper standalone (`python -m scrapers.anilist` or from REPL). Confirm it returns populated `Show` objects. No other module needed.

### Step 5: Reddit Scraper

- `scrapers/reddit.py` — `RedditScraper` using public JSON API
- Search, thread fetching, comment extraction, thread type classification
- Rate limiting with polite delays

**Verify**: run scraper standalone. Search for a known popular show, confirm thread discovery + comment extraction. No other module needed.

### Step 6: SQLite Storage

- `storage/db.py` — `Storage` class with schema auto-creation
- Save/load scans, shows, discussions, scores
- Uses `pathlib.Path` for db path, creates `data/` directory if missing

**Verify**: save a scan result, load it back, confirm round-trip. Works standalone.

### Step 7: Scoring

- `analysis/scoring.py` — min-max normalization, status-aware weight profiles, composite scoring
- Takes `list[Show]` + optional `list[DiscussionSummary]`, returns `list[ScoredShow]`
- Falls back to AniList-only weights when no discussion data

**Verify**: feed real scraper output through scorer. Also test with hand-crafted data. Works standalone.

### Step 8: Output Formatting

- `output/formatter.py` — JSON serialization, `rich` table rendering
- JSON mode: full `ScanResult` serialization
- Pretty mode: table with rank, title, score bar, top comment snippet (truncated)

**Verify**: both output modes produce correct, readable output. Works standalone with any `ScoredShow` list.

### Step 9: CLI

- `main.py` — Typer app wiring the pipeline
- `scan` command with all flags
- `airing` command
- Progress indicators via `rich` during scraping

**Verify**: end-to-end `python main.py scan --pretty`. Full pipeline works.

---

## Definition of Done (MVP)

- [ ] `python main.py scan` fetches trending airing + upcoming shows with Reddit discussion data
- [ ] `python main.py scan --airing` filters to currently airing only
- [ ] `python main.py scan --upcoming` filters to pre-release hyped shows only
- [ ] `python main.py scan --show "title"` looks up and scores a specific show
- [ ] `python main.py scan --pretty` prints a rich terminal table
- [ ] `python main.py scan --output file.json` writes full JSON output
- [ ] `python main.py airing` shows upcoming episode air times
- [ ] Buzz scores combine AniList metrics + Reddit engagement with status-aware weights
- [ ] Top Reddit comments (user voices) are included in output
- [ ] Results are stored in SQLite for future trend comparison
- [ ] Tool degrades gracefully to AniList-only when Reddit is unavailable
- [ ] Every module (scrapers, scoring, storage, output) works standalone
- [ ] All file paths use `pathlib.Path`
- [ ] Code runs on both Windows and Linux without changes
- [ ] All scrapers follow the `BaseScraper` interface
- [ ] Scoring weights are configurable via YAML
- [ ] Models are Pydantic v2, code is typed

---

## What Comes Next (Phase 2 Preview)

1. **Reddit PRAW upgrade** — switch from public JSON to PRAW for 6x rate limits (60 vs 10 req/min). 2-minute app registration at reddit.com/prefs/apps.
2. **Trend detection** — compare latest scan to previous scan in SQLite, compute velocity (popularity delta, score delta, discussion growth), classify as `RISING` / `PEAKING` / `FALLING` / `STABLE`
3. **Jikan/MAL scraper** — second metrics source, cross-referenced via MAL ID. Adds `plan_to_watch` counts (hype signal) and `watching`/`dropped` ratios (engagement health)
4. **Show-specific subreddits** — track subscriber growth and post frequency for dedicated communities
