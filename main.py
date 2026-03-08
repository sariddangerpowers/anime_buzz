import asyncio
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

import typer
from rich.console import Console
from rich.progress import Progress, SpinnerColumn, TextColumn

from analysis.scoring import score_shows
from analysis.trends import compute_trends
from config.settings import Settings
from models.trend import ScanResult
from output.formatter import to_json, to_rich_table
from scrapers.anilist import AniListScraper
from scrapers.reddit import RedditScraper
from storage.db import Storage

app = typer.Typer(help="Anime Trend Tracker — buzz scores + community voices")
console = Console()


@app.command()
def scan(
    airing: bool = typer.Option(False, help="Only currently airing shows"),
    upcoming: bool = typer.Option(False, help="Only upcoming/hyped shows"),
    show: Optional[str] = typer.Option(None, help="Look up a specific show by title"),
    limit: int = typer.Option(0, help="Number of results (0 = default)"),
    output: Optional[Path] = typer.Option(None, help="Output JSON to file"),
    pretty: bool = typer.Option(False, help="Pretty-print table to terminal"),
    quiet: bool = typer.Option(False, help="Suppress output, just scan and store (for cron)"),
):
    """Scan trending anime with buzz scores and Reddit discussion."""
    asyncio.run(_scan(airing, upcoming, show, limit, output, pretty, quiet))


async def _scan(
    airing_only: bool,
    upcoming_only: bool,
    show_title: str | None,
    limit: int,
    output_path: Path | None,
    pretty: bool,
    quiet: bool = False,
):
    settings = Settings.load()
    anilist = AniListScraper(api_url=settings.anilist_api_url)
    reddit = RedditScraper(
        user_agent=settings.reddit_user_agent,
        rate_limit=settings.reddit_rate_limit,
    )
    storage = Storage(db_path=settings.db_path)

    airing_limit = limit or settings.default_airing_limit
    upcoming_limit = limit or settings.default_upcoming_limit

    sources = ["anilist"]
    airing_shows = []
    upcoming_shows = []

    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        console=console,
        disable=quiet,
    ) as progress:
        if show_title:
            task = progress.add_task("Searching AniList...", total=None)
            found = await anilist.fetch_show(show_title)
            progress.remove_task(task)
            if found:
                if found.status.value == "NOT_YET_RELEASED":
                    upcoming_shows = [found]
                else:
                    airing_shows = [found]
            else:
                console.print(f"[red]Show not found: {show_title}[/red]")
                return
        else:
            if not upcoming_only:
                task = progress.add_task("Fetching trending airing shows...", total=None)
                airing_shows = await anilist.fetch_trending(limit=airing_limit)
                progress.update(
                    task,
                    description=f"Fetched {len(airing_shows)} airing shows",
                )

            if not airing_only:
                task = progress.add_task(
                    "Fetching hyped upcoming shows...", total=None
                )
                upcoming_shows = await anilist.fetch_upcoming(limit=upcoming_limit)
                progress.update(
                    task,
                    description=f"Fetched {len(upcoming_shows)} upcoming shows",
                )

        # Fetch Reddit discussions for all shows
        all_shows = airing_shows + upcoming_shows
        discussions = {}

        if all_shows:
            task = progress.add_task(
                f"Fetching Reddit discussions (0/{len(all_shows)})...",
                total=len(all_shows),
            )
            for i, s in enumerate(all_shows):
                primary = s.title_english or s.title_romaji
                alt = s.title_romaji if s.title_english else None
                known_alias = storage.get_title_alias(s.anilist_id)
                try:
                    disc, working_title = await reddit.fetch_discussion(
                        title=primary,
                        alt_title=alt,
                        known_alias=known_alias,
                        status=s.status,
                        comment_limit=settings.default_comment_limit,
                    )
                    if disc.threads_found > 0:
                        discussions[s.anilist_id] = disc
                        if "reddit" not in sources:
                            sources.append("reddit")
                        if working_title:
                            storage.save_title_alias(
                                s.anilist_id, working_title, "reddit_search"
                            )
                except Exception as e:
                    if not quiet:
                        console.print(
                            f"[dim yellow]Reddit skip: {primary} ({e})[/dim yellow]"
                        )
                progress.update(
                    task,
                    advance=1,
                    description=f"Reddit discussions ({i + 1}/{len(all_shows)})...",
                )

    # Score
    scored_airing = score_shows(airing_shows, discussions) if airing_shows else []
    scored_upcoming = score_shows(upcoming_shows, discussions) if upcoming_shows else []

    # Build result
    result = ScanResult(
        scanned_at=datetime.now(timezone.utc),
        sources=sources,
        show_count=len(scored_airing) + len(scored_upcoming),
        airing=scored_airing,
        upcoming=scored_upcoming,
    )

    # Compute trends from previous scan
    scan_type = (
        "show_lookup"
        if show_title
        else ("upcoming" if upcoming_only and not airing_only else "trending")
    )
    compute_trends(result, storage, scan_type=scan_type)

    # Store in SQLite (after trend computation so trends are included)
    storage.save_scan(result, scan_type=scan_type)

    # Output
    if quiet:
        return

    if pretty or (not output_path and not show_title):
        if scored_airing:
            to_rich_table(scored_airing, title="Airing — Buzz Rankings", console=console)
        if scored_upcoming:
            to_rich_table(
                scored_upcoming, title="Upcoming — Hype Rankings", console=console
            )

    if output_path:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(to_json(result), encoding="utf-8")
        console.print(f"[green]Written to {output_path}[/green]")
    elif not pretty and show_title:
        print(to_json(result))


@app.command()
def summarize(
    scan_type: str = typer.Option("trending", help="Scan type to summarize"),
    dry_run: bool = typer.Option(False, help="Show the prompt without calling LLM"),
    output: Optional[Path] = typer.Option(None, help="Write summary to file"),
):
    """Generate an LLM trend summary from the latest scan data."""
    asyncio.run(_summarize(scan_type, dry_run, output))


async def _summarize(scan_type: str, dry_run: bool, output_path: Path | None):
    from analysis.summarizer import MockLLMClient, Summarizer

    settings = Settings.load()
    storage = Storage(db_path=settings.db_path)

    latest = storage.get_latest_scan(scan_type)
    if not latest:
        console.print(f"[red]No scan data found for type '{scan_type}'. Run a scan first.[/red]")
        return

    summarizer = Summarizer(client=MockLLMClient())

    if dry_run:
        info = await summarizer.summarize_dry_run(latest)
        console.print(f"[bold]Prompt stats:[/bold] {info['prompt_length']} chars, "
                       f"{info['show_count']} shows, sources: {info['sources']}")
        console.print()
        console.print("[bold cyan]System prompt:[/bold cyan]")
        console.print(info["system_prompt"])
        console.print()
        console.print("[bold cyan]User prompt:[/bold cyan]")
        console.print(info["user_prompt"])
    else:
        result = await summarizer.summarize(latest)
        if output_path:
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_text(result, encoding="utf-8")
            console.print(f"[green]Written to {output_path}[/green]")
        else:
            console.print(result)


@app.command()
def airing(
    hours: int = typer.Option(48, help="Show episodes airing in next N hours"),
):
    """Show upcoming episode air times."""
    asyncio.run(_airing(hours))


async def _airing(hours: int):
    settings = Settings.load()
    anilist = AniListScraper(api_url=settings.anilist_api_url)

    console.print(f"[bold]Episodes airing in the next {hours} hours:[/bold]\n")

    schedule = await anilist.fetch_airing_schedule(hours=hours)

    if not schedule:
        console.print("[yellow]No episodes found in that window.[/yellow]")
        return

    from rich.table import Table

    table = Table(show_lines=True)
    table.add_column("Time (UTC)", style="cyan")
    table.add_column("Show")
    table.add_column("Episode", style="bold")

    for entry in schedule:
        table.add_row(entry["time"], entry["title"], f"Ep {entry['episode']}")

    console.print(table)


if __name__ == "__main__":
    app()
