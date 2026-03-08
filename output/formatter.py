from rich.console import Console
from rich.table import Table

from models.trend import ScanResult, ScoredShow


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
    table.add_column("Status", width=10)
    table.add_column("Buzz", style="bold magenta", width=6)
    table.add_column("Trend", width=7)
    table.add_column("Pop.", width=9)
    table.add_column("Score", width=5)
    table.add_column("Reddit", width=9)
    table.add_column("Top Comment", min_width=30, max_width=60)

    for s in scored_shows:
        title_str = s.show.title_english or s.show.title_romaji
        status = "AIRING" if s.show.status.value == "RELEASING" else "UPCOMING"
        buzz_str = f"{s.buzz.combined:.2f}"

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
            status,
            buzz_str,
            str(s.show.trending),
            f"{s.show.popularity:,}",
            str(s.show.average_score or "-"),
            reddit_str,
            comment_snippet,
        )

    console.print(table)
