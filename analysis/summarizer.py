"""LLM summarization layer.

Builds structured prompts from scan data and sends them to an LLM
for natural-language trend reports. Works standalone — import and use
with any ScanResult.

The LLM client is abstract. Swap in Anthropic, OpenAI, or any provider
by implementing LLMClient.complete(). MockLLMClient is provided for
testing without an API key.
"""

from abc import ABC, abstractmethod
from datetime import datetime, timezone

from models.trend import ScanResult, ScoredShow, TrendDirection

SYSTEM_PROMPT = """\
You are an anime trend analyst writing for an enthusiastic but data-savvy audience.

Rules:
- Write 2-4 paragraphs, conversational but backed by numbers.
- Lead with the biggest story (top buzzing show, a surprise mover, or a major shift).
- Include specific numbers: comment counts, scores, popularity, rank changes.
- Quote 1-3 notable community reactions verbatim when they capture the sentiment well.
- Call out pre-release hype separately from airing shows.
- Note any interesting trends: shows rising fast, falling off, or generating controversy.
- Be direct and opinionated. Don't hedge with "seems" or "appears to."
- Keep it concise. No filler, no preamble.
"""


class LLMClient(ABC):
    """Abstract LLM client interface."""

    @abstractmethod
    async def complete(self, prompt: str, system: str = "") -> str:
        """Send a prompt to the LLM and return the response text."""
        ...


class MockLLMClient(LLMClient):
    """Returns the prompt itself for testing and inspection."""

    async def complete(self, prompt: str, system: str = "") -> str:
        return (
            f"=== MOCK LLM RESPONSE ===\n"
            f"System prompt: {len(system)} chars\n"
            f"User prompt: {len(prompt)} chars\n"
            f"{'=' * 40}\n"
            f"[An LLM would receive the following prompt and generate a "
            f"natural-language trend report from it.]\n\n"
            f"{prompt}"
        )


class Summarizer:
    """Builds prompts from scan data and generates summaries via LLM."""

    def __init__(self, client: LLMClient | None = None):
        self.client = client or MockLLMClient()

    def build_prompt(self, result: ScanResult) -> str:
        """Build a structured prompt from a ScanResult.

        This is the core of the summarizer — it transforms structured
        data into a text format that gives the LLM everything it needs
        to write an informed trend report.
        """
        lines = []
        scan_time = result.scanned_at.strftime("%Y-%m-%d %H:%M UTC")
        lines.append(f"# Anime Trend Report Data — {scan_time}")
        lines.append(f"Sources: {', '.join(result.sources)}")
        lines.append("")

        if result.airing:
            lines.append("## Currently Airing — Ranked by Buzz Score")
            lines.append("")
            for s in result.airing:
                lines.extend(self._format_show(s, "airing"))
                lines.append("")

        if result.upcoming:
            lines.append("## Upcoming — Pre-Release Hype Rankings")
            lines.append("")
            for s in result.upcoming:
                lines.extend(self._format_show(s, "upcoming"))
                lines.append("")

        lines.append("---")
        lines.append(
            "Write a 2-4 paragraph trend report summarizing what's hot, why, "
            "and any notable movements. Include specific community quotes that "
            "capture the sentiment. Be conversational but data-informed."
        )

        return "\n".join(lines)

    def _format_show(self, scored: ScoredShow, category: str) -> list[str]:
        """Format a single scored show for the prompt."""
        s = scored.show
        b = scored.buzz
        d = scored.discussion
        t = scored.trend
        title = s.title_english or s.title_romaji

        lines = []
        score_label = "Buzz" if category == "airing" else "Hype"
        lines.append(f"### #{b.rank}: {title} ({score_label}: {b.combined:.2f})")

        # AniList metrics
        metrics = []
        if s.trending:
            metrics.append(f"Trending: {s.trending}")
        metrics.append(f"Popularity: {s.popularity:,} users")
        if s.average_score:
            metrics.append(f"Score: {s.average_score}/100")
        if s.favourites:
            metrics.append(f"Favorites: {s.favourites:,}")
        lines.append(f"- AniList: {', '.join(metrics)}")

        # Episode info
        if s.current_episode:
            ep_info = f"Current episode: {s.current_episode}"
            if s.episodes:
                ep_info += f"/{s.episodes}"
            lines.append(f"- {ep_info}")

        # Trend info
        if t:
            trend_parts = [f"Trend: {t.direction.value}"]
            if t.label:
                trend_parts[0] = f"Trend: {t.label}"
            if t.streak and abs(t.streak) >= 2:
                trend_parts.append(f"Streak: {abs(t.streak)} consecutive scans")
            if t.momentum:
                direction = "+" if t.momentum > 0 else ""
                trend_parts.append(f"Momentum: {direction}{t.momentum:.3f}/scan")
            if t.buzz_delta:
                direction = "+" if t.buzz_delta > 0 else ""
                trend_parts.append(f"Last change: {direction}{t.buzz_delta:.3f}")
            if t.rank_delta:
                if t.rank_delta > 0:
                    trend_parts.append(f"Climbed {t.rank_delta} rank(s)")
                elif t.rank_delta < 0:
                    trend_parts.append(f"Dropped {abs(t.rank_delta)} rank(s)")
            if t.peak_rank is not None:
                trend_parts.append(f"Peak rank: #{t.peak_rank}")
            if t.popularity_delta:
                direction = "+" if t.popularity_delta > 0 else ""
                trend_parts.append(f"Popularity: {direction}{t.popularity_delta:,}")
            lines.append(f"- {', '.join(trend_parts)}")

            # Multi-window summary
            if t.windows:
                window_parts = []
                for w in t.windows:
                    name = {"short": "3h", "medium": "12h", "long": "48h", "week": "7d"}.get(
                        w.window, w.window
                    )
                    window_parts.append(
                        f"{name}: {w.direction.value} "
                        f"(buzz {w.buzz_change:+.3f}, rank {w.rank_change:+d})"
                    )
                lines.append(f"- Windows: {' | '.join(window_parts)}")

            # Anomaly callout
            if t.anomaly and t.anomaly.is_anomalous:
                lines.append(f"- **ANOMALY [{t.anomaly.anomaly_type}]**: {t.anomaly.detail}")

        # Reddit discussion data
        if d and d.threads_found > 0:
            lines.append(
                f"- Reddit: {d.total_comments:,} comments across "
                f"{d.threads_found} thread(s), "
                f"{d.avg_upvote_ratio:.0%} avg upvote ratio"
            )
            if d.latest_episode_thread:
                ep = d.latest_episode_thread
                lines.append(
                    f"- Latest episode thread: \"{ep.title}\" "
                    f"({ep.comment_count:,} comments, {ep.upvote_ratio:.0%} upvoted)"
                )
            elif d.hottest_thread:
                hot = d.hottest_thread
                lines.append(
                    f"- Hottest thread: \"{hot.title}\" "
                    f"({hot.comment_count:,} comments, type: {hot.thread_type})"
                )

            # User voices — the gold
            if d.top_voices:
                lines.append("- Community voices:")
                for voice in d.top_voices[:5]:
                    body = voice.body.replace("\n", " ").strip()
                    if len(body) > 200:
                        body = body[:200] + "..."
                    lines.append(f'  - "{body}" [{voice.score:,} pts, u/{voice.author}]')
        else:
            lines.append("- Reddit: No discussion data found")

        # Genres/tags for context
        if s.genres:
            lines.append(f"- Genres: {', '.join(s.genres[:5])}")

        return lines

    async def summarize(self, result: ScanResult) -> str:
        """Generate a natural-language trend summary from scan data."""
        prompt = self.build_prompt(result)
        return await self.client.complete(prompt, system=SYSTEM_PROMPT)

    async def summarize_dry_run(self, result: ScanResult) -> dict:
        """Return the prompt and system message without calling the LLM.

        Useful for testing prompt quality and debugging.
        """
        prompt = self.build_prompt(result)
        return {
            "system_prompt": SYSTEM_PROMPT,
            "user_prompt": prompt,
            "prompt_length": len(prompt),
            "system_length": len(SYSTEM_PROMPT),
            "show_count": result.show_count,
            "sources": result.sources,
        }
