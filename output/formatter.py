from rich.console import Console
from rich.table import Table

from models.trend import ScanResult, ScoredShow, TrendDirection


_TREND_STYLES = {
    TrendDirection.RISING: ("^ RISING", "green"),
    TrendDirection.PEAKING: ("* PEAK", "bold green"),
    TrendDirection.FALLING: ("v FALL", "red"),
    TrendDirection.STABLE: ("- STABLE", "dim"),
    TrendDirection.NEW: ("+ NEW", "cyan"),
}

_LABEL_STYLES = {
    "HOT STREAK": ("bold green"),
    "DOMINANT": ("bold yellow"),
    "BREAKOUT": ("bold cyan"),
    "COMEBACK": ("bold magenta"),
    "FADING": ("bold red"),
    "FALLING OFF": ("red"),
    "VOLATILE": ("bold yellow"),
}


def to_json(result: ScanResult) -> str:
    """Serialize a ScanResult to formatted JSON."""
    return result.model_dump_json(indent=2)


def to_rich_table(
    scored_shows: list[ScoredShow],
    title: str = "Anime Buzz Rankings",
    console: Console | None = None,
):
    """Print a rich table of scored shows to the terminal."""
    if console is None:
        console = Console()

    table = Table(title=title, show_lines=True)
    table.add_column("#", style="bold", width=3)
    table.add_column("Title", style="cyan", min_width=20)
    table.add_column("Buzz", style="bold magenta", width=6)
    table.add_column("Trend", width=10)
    table.add_column("Pop.", width=9)
    table.add_column("Score", width=5)
    table.add_column("Reddit", width=9)
    table.add_column("Top Comment", min_width=30, max_width=60)

    for s in scored_shows:
        title_str = s.show.title_english or s.show.title_romaji
        buzz_str = f"{s.buzz.combined:.2f}"

        # Trend display — prefer narrative label over raw direction
        trend_str = ""
        if s.trend:
            if s.trend.label:
                style = _LABEL_STYLES.get(s.trend.label, "dim")
                trend_str = f"[{style}]{s.trend.label}[/{style}]"
                if s.trend.streak and abs(s.trend.streak) >= 2:
                    trend_str += f" [dim]x{abs(s.trend.streak)}[/dim]"
            else:
                label, style = _TREND_STYLES.get(
                    s.trend.direction, ("?", "dim")
                )
                trend_str = f"[{style}]{label}[/{style}]"

            if s.trend.rank_delta and s.trend.direction != TrendDirection.NEW:
                if s.trend.rank_delta > 0:
                    trend_str += f" [green]+{s.trend.rank_delta}[/green]"
                elif s.trend.rank_delta < 0:
                    trend_str += f" [red]{s.trend.rank_delta}[/red]"

        comment_snippet = ""
        if s.discussion and s.discussion.top_voices:
            voice = s.discussion.top_voices[0]
            body = voice.body.replace("\n", " ")
            if len(body) > 70:
                body = body[:70] + "..."
            comment_snippet = f'"{body}" [{voice.score}pts]'

        reddit_str = ""
        if s.discussion and s.discussion.threads_found > 0:
            reddit_str = f"{s.discussion.total_comments:,}c"

        table.add_row(
            str(s.buzz.rank),
            title_str,
            buzz_str,
            trend_str,
            f"{s.show.popularity:,}",
            str(s.show.average_score or "-"),
            reddit_str,
            comment_snippet,
        )

    console.print(table)
