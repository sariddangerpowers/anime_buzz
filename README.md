# Anime Trend Tracker

Automated pipeline that scrapes anime popularity signals **and actual community discussion** from across the web, scores shows by composite buzz, and produces structured data ready for LLM summarization.

Tracks both **currently airing** shows and **upcoming hyped** series that haven't aired yet but are already generating community buzz.

## What It Does

- **Scrapes** AniList for popularity metrics + Reddit for organic community discussion
- **Tracks** airing shows, pre-release hype, discussion volume, and real user reactions
- **Captures user voices** — top-voted comments from episode threads and hype posts, not just numbers
- **Scores** each show with a composite buzz score blending platform metrics + discussion engagement
- **Outputs** structured JSON with both scores and raw community quotes, ready for LLM consumption
- **Covers the full lifecycle** — from first trailer hype through airing to season wrap-up

### Target Output

> "Solo Leveling Ep 12 aired last night and r/anime is on fire — 14k comments on the discussion thread, 97% upvote ratio. Top comments are all about the Jeju Island arc animation: 'movie quality sakuga,' 'MAPPA redemption arc.' Meanwhile, Chainsaw Man Part 3 hasn't even aired yet but it's trending #2 on AniList with 380k users planning to watch — the PV reveal thread on Reddit pulled 8k comments in 24 hours. Frieren dropped to #4 trending after a slower episode but sentiment stays warm — 'necessary setup' is the consensus."

---

## Architecture

### Design Principles

1. **Pipeline of independent modules** — the system is a pipeline (scrape → normalize → score → output), but every module is independently usable. You can run a scraper standalone to get raw data, run the scorer on hand-crafted input, or use the storage layer from a REPL. No module assumes it's being called from `main.py`. Each package exposes a clean public API that doesn't depend on the CLI or the pipeline wiring.
2. **Two layers of signal** — platform metrics (AniList) tell you *what* is hot. Community discussion (Reddit) tells you *why*. Both ship in MVP.
3. **Source-agnostic scraper interface** — every data source implements `BaseScraper`. Adding a source means writing one class, not touching the pipeline.
4. **Normalize early** — raw API responses convert to shared Pydantic models at the scraper boundary. Everything downstream works with the same types.
5. **Status-aware** — airing shows and pre-release shows are first-class citizens with appropriate scoring adjustments.
6. **User voices are data** — top comments aren't flavor text. They're structured data that the LLM summarizer (or a human) uses to understand the *narrative* around a show.
7. **Platform-agnostic** — developed on Windows with `uv`, but all code must run on Linux without changes. Use `pathlib.Path` everywhere, no hardcoded path separators, no platform-specific assumptions, no Windows-only APIs.

### Data Flow

```
┌─────────────┐     ┌─────────────┐     ┌─────────────┐     ┌──────────┐
│  Scrapers   │────▶│  Normalizer │────▶│  Scoring    │────▶│  Output  │
│  (Sources)  │     │  (Models)   │     │  (Analysis) │     │  (JSON)  │
└─────────────┘     └─────────────┘     └─────────────┘     └──────────┘
   AniList               Show               Buzz              stdout
   Reddit            Discussion             Score              file
   ─ ─ ─ ─             Voices              Rank               ─ ─ ─ ─▶ LLM
   Jikan*

Each box is independently usable. The CLI wires them into a pipeline,
but any module can be imported and used on its own.
```

### Module Map

```
animescraper/
├── main.py                    # CLI entrypoint (Typer) — wires the pipeline
├── config/
│   ├── settings.py            # Config loading + validation
│   └── config.example.yaml    # Example config (scoring weights, Reddit creds)
├── scrapers/
│   ├── base.py                # Abstract BaseScraper interface
│   ├── anilist.py             # AniList GraphQL — free, no auth
│   ├── reddit.py              # Reddit public JSON API (MVP) / PRAW (Phase 2)
│   └── jikan.py               # Jikan REST API — free, no auth (Phase 2)
├── models/
│   ├── show.py                # Show, ShowStatus
│   ├── discussion.py          # RedditThread, Comment, DiscussionSummary
│   └── trend.py               # BuzzScore, ScoredShow, ScanResult
├── analysis/
│   ├── scoring.py             # Composite buzz score computation
│   ├── trends.py              # Trend detection — rising/peaking/falling (Phase 2)
│   └── summarizer.py          # LLM summarization layer (Phase 3)
├── output/
│   └── formatter.py           # JSON / rich table formatting
└── storage/
    └── db.py                  # SQLite storage layer
```

### Standalone Usage

Every module works independently. Examples:

```python
# Use just the AniList scraper
from scrapers.anilist import AniListScraper
scraper = AniListScraper()
shows = await scraper.fetch_trending(limit=10)

# Use just the Reddit scraper
from scrapers.reddit import RedditScraper
scraper = RedditScraper()
discussion = await scraper.fetch_discussion("Solo Leveling")

# Use just the scorer on your own data
from analysis.scoring import score_shows
from models.show import Show
scored = score_shows(my_list_of_shows, my_discussions)

# Use just the storage layer
from storage.db import Storage
db = Storage()
db.save_scan(my_scan_result)
history = db.get_show_history(anilist_id=151807)
```

---

### Module Responsibilities

#### `scrapers/`

Each scraper implements `BaseScraper`:

```python
class BaseScraper(ABC):
    @abstractmethod
    async def fetch_trending(self, limit: int = 20) -> list[RawShowData]: ...

    @abstractmethod
    async def fetch_show(self, title: str) -> RawShowData | None: ...
```

The interface is intentionally small. Scrapers fetch raw data; normalization happens at the model boundary.

**Source overview:**

| Source | Auth | Cost | What It Gives Us | Phase |
|--------|------|------|------------------|-------|
| AniList GraphQL | None | Free | Trending rank, popularity, scores, airing schedule, planning-list counts | MVP |
| Reddit public JSON | None | Free (~10 req/min) | Discussion threads, comment counts, upvote ratios, top user comments | MVP |
| Reddit PRAW | OAuth script app | Free (60 req/min) | Same as above, higher rate limits, more reliable | Phase 2 |
| Jikan (MAL) | None | Free (rate-limited) | MAL scores, member counts, plan-to-watch stats, watching/dropped ratios | Phase 2 |
| Twitter/X | Bearer token | $100+/mo | Social buzz, clips, viral moments | Deferred |

#### `models/`

Pure data. No I/O, no side effects. Every model serializes to/from JSON cleanly.

- **`Show`** — canonical anime representation. Carries `status` field that distinguishes `RELEASING` (airing) from `NOT_YET_RELEASED` (upcoming/hyped) from `FINISHED`.
- **`DiscussionSummary`** — Reddit discussion data for a show: thread count, total comments, top comments with scores, upvote ratios. This is the "user voice" layer.
- **`BuzzScore`** — composite score with per-signal breakdown. Includes both platform signals (AniList) and discussion signals (Reddit).
- **`ScoredShow`** — the main output type: `Show` + `BuzzScore` + `DiscussionSummary`.

#### `analysis/`

Pure computation. Takes models in, returns models out. No I/O.

- **`scoring.py`** — computes buzz scores from normalized signals. Weights adjust based on show status (airing shows lean on discussion volume; upcoming shows lean on planning-list growth and announcement engagement).
- **`trends.py`** — (Phase 2) compares snapshots to detect velocity and classify direction.
- **`summarizer.py`** — (Phase 3) feeds scored data + top comments into Claude API for prose summaries.

#### `output/`

- **`formatter.py`** — serializes `ScoredShow` lists to JSON or renders `rich` tables. JSON output includes raw top comments so downstream consumers (including LLMs) have user voices available.

#### `storage/`

- **`db.py`** — SQLite storage layer. Stores scans, shows, discussions, and buzz scores. Append-only score history enables Phase 2 trend detection via simple SQL delta queries. Zero setup — stdlib `sqlite3`, file-based at `data/animescraper.db`.

#### `config/`

- **`settings.py`** — loads YAML config, validates with Pydantic. Everything has defaults so the tool works zero-config for MVP (neither AniList nor Reddit's public JSON API needs keys).

---

## Data Sources — Detail

### AniList (Platform Metrics)

- **API**: Public GraphQL at `https://graphql.anilist.co`
- **Auth**: None
- **Rate limit**: 90 requests/minute
- **What we use it for**:
  - **Airing shows**: trending rank, popularity, average score, favourites, next episode air time
  - **Upcoming shows**: trending rank, popularity (= planning-list count), favourites — these grow before a show airs as hype builds
  - **Discovery**: `sort: TRENDING_DESC` surfaces what's hot right now; `status: NOT_YET_RELEASED, sort: POPULARITY_DESC` surfaces the most hyped upcoming titles
- **Key insight**: AniList's `popularity` field for unreleased shows = number of users who added it to their planning list. A show with 300k planners before it airs is a massive hype signal. The `trending` value spikes around PV drops, cast announcements, and key visuals.

### Reddit (Community Voice)

#### MVP: Public JSON API

- **API**: Append `.json` to any Reddit URL. Standard `httpx` requests.
- **Auth**: None
- **Rate limit**: ~10 requests/minute unauthenticated (requires descriptive `User-Agent` header)
- **What we use it for**:
  - **Episode discussion threads**: r/anime uses a consistent format — `[Spoilers] {Title} - Episode {N} discussion`. Search finds these reliably. Gives us comment count, upvotes, upvote ratio.
  - **Top comments**: The top 5-10 comments by score from an episode thread = the community consensus. These are the "user voices."
  - **Pre-release hype**: Search for upcoming show titles on r/anime. Trailer/PV threads, announcement posts, key visual reveals. Comment volume on these = hype signal.
- **Search endpoints**:
  - Airing: `https://www.reddit.com/r/anime/search.json?q="{title}" episode discussion&restrict_sr=on&sort=new&t=week`
  - Upcoming: `https://www.reddit.com/r/anime/search.json?q="{title}"&restrict_sr=on&sort=hot&t=month`
  - Comments: `https://www.reddit.com/r/anime/comments/{id}.json` — extract top-scored comments
- **Rate limit management**: For 20 shows, ~40 requests at ~10/min = ~4 minutes. Acceptable for MVP. Polite delays between requests.
- **Fallback**: Reddit scraper is always optional. If requests fail or rate-limit, the tool gracefully degrades to AniList-only with a warning.

#### Phase 2: PRAW Upgrade

- Switch from public JSON to PRAW (OAuth script app) for 6x higher rate limits (60 req/min)
- 2-minute setup at reddit.com/prefs/apps, no approval process
- PRAW handles rate limiting, pagination, and comment tree expansion automatically
- Show-specific subreddit tracking (subscriber growth, post frequency)

### Jikan / MyAnimeList (Phase 2)

- **API**: REST at `https://api.jikan.moe/v4`
- **Auth**: None
- **Useful additions**: MAL's `plan_to_watch` statistic is a strong hype signal for upcoming shows. `watching` vs `dropped` ratio reveals engagement health for airing shows. Different user base than AniList gives a second opinion.

### Twitter/X (Deferred Indefinitely)

- API costs $100+/mo. Not viable. Will revisit if pricing changes.

---

## Pre-Release Hype — How It Works

Upcoming shows that haven't aired yet are a key part of the anime conversation. The pipeline treats them as first-class:

### Signals Available Pre-Release

| Signal | Source | What It Means |
|--------|--------|---------------|
| Planning-list count | AniList `popularity` | How many users are waiting for this show |
| Trending rank | AniList `trending` | Spike = recent PV drop, cast reveal, or news |
| Favourites | AniList `favourites` | Source material fans already committed |
| Announcement thread engagement | Reddit | Comments + upvotes on trailer/PV/news posts |
| Subreddit growth | Reddit (Phase 2) | Community forming before the show airs |

### What Triggers Pre-Release Buzz

- Studio/staff announcement
- Key visual reveal
- PV/trailer drop (biggest spike)
- Cast announcement
- Release date confirmation
- Source material events (manga chapter that goes viral, etc.)

### Scoring Adjustment

Upcoming shows are scored differently — no episode discussion exists, so discussion weight shifts toward announcement/trailer thread engagement and planning-list size. The scoring function checks `show.status` and applies the appropriate weight profile.

---

## Development Environment

### Package Management

Using **`uv`** for virtual environment and dependency management:

```bash
# Create venv
uv venv

# Activate (Windows)
.venv\Scripts\activate

# Activate (Linux/macOS — for future use)
source .venv/bin/activate

# Install dependencies
uv pip install -r requirements.txt
```

### Platform Notes

Developed on **Windows 11**, but the codebase must run identically on **Linux** (likely migration target).

Rules:
- **`pathlib.Path`** for all file/directory operations — never string concatenation with `/` or `\\`
- **No `os.system()` or shell-specific commands** — use Python stdlib or cross-platform libraries
- **`sqlite3`** is stdlib and works identically across platforms
- **Line endings**: `.gitattributes` should enforce `LF` for Python files
- **No Windows-only APIs** (registry, COM, win32api, etc.)
- **Environment variables** for secrets, not Windows credential store

## Tech Stack

| Component | Choice | Rationale |
|-----------|--------|-----------|
| Language | Python 3.11+ | Ecosystem for scraping, data, LLM APIs |
| Package manager | `uv` | Fast, modern Python package management |
| HTTP client | `httpx` | Async-native, HTTP/2, clean API |
| Data models | `pydantic` v2 | Validation, serialization, schema generation |
| CLI | `typer` | Minimal boilerplate, auto-generates help |
| Terminal UI | `rich` | Tables, progress bars, formatted output |
| Config | `pyyaml` + `pydantic-settings` | YAML for humans, Pydantic for validation |
| Storage | SQLite (stdlib `sqlite3`) | Zero-setup, queryable, cross-platform |
| LLM (Phase 3) | `anthropic` SDK | For summarization layer |

### Dependencies (MVP)

```
httpx>=0.27
pydantic>=2.0
pydantic-settings>=2.0
typer>=0.9
pyyaml>=6.0
rich>=13.0
```

Reddit public JSON API uses `httpx` — no additional dependency needed.

### Dependencies (Phase 2+)

```
praw>=7.7                # Reddit OAuth upgrade
anthropic>=0.40          # LLM summarization
```

---

## Roadmap

### Phase 1 — MVP (Current Target)

AniList + Reddit (public JSON). Fetch trending/upcoming → scrape discussion threads → score → output JSON with buzz scores and top community comments. See [docs/MVP.md](docs/MVP.md).

### Phase 2 — Depth

- Add Jikan/MAL scraper (second opinion on scores, plan-to-watch stats)
- Upgrade Reddit scraper to PRAW (higher rate limits, subreddit tracking)
- Trend velocity detection from SQLite history (rising/peaking/falling)
- Cross-source scoring (AniList metrics + MAL stats + Reddit engagement)

### Phase 3 — LLM Summarization

- Summarizer module: feed scored JSON + top comments into Claude API
- Prompt engineering for trend narratives
- Multiple output formats (Markdown report, Slack message, etc.)
- Daily/weekly rollup summaries

### Phase 4 — Polish

- Scheduling (periodic scans via cron or built-in scheduler)
- Historical trend charts
- Notification triggers (alert when a show crosses a buzz threshold)
- Web UI or Discord bot (if there's demand)

---

## CLI Interface (Planned)

```bash
# Scan trending anime — airing + upcoming, with Reddit discussion data
python main.py scan

# Only currently airing shows
python main.py scan --airing

# Only upcoming/hyped shows not yet released
python main.py scan --upcoming

# Look up a specific show
python main.py scan --show "solo leveling"

# More results
python main.py scan --limit 30

# Output to file
python main.py scan --output trends.json

# Pretty-print table to terminal
python main.py scan --pretty

# Show upcoming episode air times
python main.py airing
```

---

## Project Status

**Planning phase.** No code written yet. Next step: implement Phase 1 MVP.
