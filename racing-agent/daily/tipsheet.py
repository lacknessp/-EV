"""
Rich-formatted terminal tip sheet + markdown save.

Renders the daily tip sheet in the format specified:

════════════════════════════════════════════════════
FLEMINGTON R4 — BM78 1200m Good4 — 14:35
════════════════════════════════════════════════════
HORSE              RTG    MKT    NEED   CONF  REC
5  Oriental Dane   76.2   $4.39  $5.30  ★★★   BACK ✓ VALUE
...
"""
from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Optional

from rich.console import Console
from rich.table import Table
from rich.text import Text
from rich import box

from scraper.parser import (
    Confidence,
    HorseAnalysis,
    RaceAnalysis,
    RaceCard,
    Recommendation,
    ValueFlag,
)
from engine.rating import RatingResult

OUTPUT_DIR = Path(__file__).parent.parent / "output"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

console = Console()

CONF_STARS = {
    Confidence.NORMAL: "★★★",
    Confidence.LOW: "★",
    Confidence.UNKNOWN: "?",
}

REC_DISPLAY = {
    Recommendation.BACK: "[bold green]BACK[/]",
    Recommendation.WATCH: "[yellow]WATCH[/]",
    Recommendation.EW: "[cyan]EW[/]",
    Recommendation.LAY: "[red]LAY[/]",
    Recommendation.NONE: "[dim]—[/]",
}


def _value_tag(vf: Optional[ValueFlag]) -> str:
    if vf == ValueFlag.OVERLAY:
        return " [bold green]✓ VALUE[/]"
    if vf == ValueFlag.OVERBACKED:
        return " [red]OVERBACKED[/]"
    return ""


def _conf_display(conf: Confidence) -> str:
    if conf == Confidence.LOW:
        return "[yellow]★ LOW DATA ★[/]"
    if conf == Confidence.UNKNOWN:
        return "[red]? UNKNOWN[/]"
    return "[green]★★★[/]"


def render_race(
    card: RaceCard,
    analysis: RaceAnalysis,
    ratings: list[RatingResult],
) -> str:
    """
    Renders a single race tip sheet. Returns markdown string.
    Also prints to terminal via rich.
    """
    race = card.race
    meeting = card.meeting

    header = (
        f"{meeting.track.upper()} R{race.number} — "
        f"{race.race_class or ''} {race.distance}m {race.going}"
        f"{' — ' + race.time if race.time else ''}"
    )

    separator = "═" * 52

    # Build rating map
    rating_map = {r.horse: r for r in ratings}

    # Sort analysis by rating rank
    sorted_analysis = sorted(analysis.analysis, key=lambda a: a.rating_rank)

    # --- Terminal rendering ---
    console.print()
    console.print(f"[bold cyan]{separator}[/]")
    console.print(f"[bold white]{header}[/]")
    console.print(f"[bold cyan]{separator}[/]")

    table = Table(box=None, show_header=True, padding=(0, 1))
    table.add_column("No.", style="dim", width=4)
    table.add_column("Horse", min_width=18)
    table.add_column("RTG", justify="right", width=6)
    table.add_column("MKT", justify="right", width=7)
    table.add_column("NEED", justify="right", width=7)
    table.add_column("CONF", width=10)
    table.add_column("REC", width=20)

    for item in sorted_analysis:
        runner = card.runner_by_name(item.horse)
        rating = rating_map.get(item.horse)
        number = str(runner.number) if runner else "?"

        rtg_str = f"{item.adjusted_rating:.1f}" if item.adjusted_rating else "—"
        mkt_str = f"${runner.market_price:.2f}" if runner and runner.market_price else "—"
        need_str = f"${runner.need_price:.2f}" if runner and runner.need_price else "—"

        conf_text = _conf_display(item.confidence)
        rec_text = REC_DISPLAY.get(item.recommendation, "—") + _value_tag(item.value_flag)

        if item.confidence == Confidence.UNKNOWN:
            rtg_str = "—"
            rec_text = "[dim]★ LOW DATA ★[/]"

        table.add_row(number, item.horse, rtg_str, mkt_str, need_str, conf_text, rec_text)

    console.print(table)

    # Speedmap / sectional notes
    console.print()
    if analysis.race_verdict:
        console.print(f"[italic]{analysis.race_verdict}[/]")

    if analysis.best_bet:
        console.print()
        console.print(f"[bold green]BEST BET:[/] {analysis.best_bet} — top-rated, value overlay")
    if analysis.each_way_option:
        console.print(f"[bold cyan]EACH WAY:[/] {analysis.each_way_option}")

    console.print(f"[bold cyan]{separator}[/]")

    # --- Markdown generation ---
    lines = [
        separator,
        header,
        separator,
        "",
        f"{'No.':<4} {'Horse':<20} {'RTG':>6}  {'MKT':>7}  {'NEED':>7}  CONF   REC",
    ]
    for item in sorted_analysis:
        runner = card.runner_by_name(item.horse)
        number = str(runner.number) if runner else "?"
        rtg_str = f"{item.adjusted_rating:.1f}" if item.adjusted_rating else "—"
        mkt_str = f"${runner.market_price:.2f}" if runner and runner.market_price else "—"
        need_str = f"${runner.need_price:.2f}" if runner and runner.need_price else "—"
        conf_str = CONF_STARS.get(item.confidence, "?")

        rec_str = item.recommendation.value.upper()
        if item.value_flag == ValueFlag.OVERLAY:
            rec_str += " ✓ VALUE"
        elif item.value_flag == ValueFlag.OVERBACKED:
            rec_str += " OVERBACKED"

        if item.confidence == Confidence.UNKNOWN:
            rtg_str = "—"
            rec_str = "★ LOW DATA ★ FLAG"

        lines.append(
            f"{number:<4} {item.horse:<20} {rtg_str:>6}  {mkt_str:>7}  {need_str:>7}  {conf_str:<6} {rec_str}"
        )

    lines.append("")
    if analysis.race_verdict:
        lines.append(analysis.race_verdict)
    lines.append("")
    if analysis.best_bet:
        lines.append(f"BEST BET: {analysis.best_bet}")
    if analysis.each_way_option:
        lines.append(f"EACH WAY: {analysis.each_way_option}")
    lines.append(separator)

    return "\n".join(lines)


def save_tipsheet(markdown: str, race_id: str, target_date: Optional[date] = None) -> Path:
    """Saves the markdown tip sheet to the output directory."""
    today = target_date or date.today()
    out_path = OUTPUT_DIR / f"tipsheet_{today.isoformat()}_{race_id}.md"
    out_path.write_text(markdown, encoding="utf-8")
    return out_path


def render_day_summary(race_results: list[dict], target_date: Optional[date] = None) -> None:
    """Prints a one-line summary of all races for the day."""
    today = target_date or date.today()
    console.print()
    console.rule(f"[bold]DAILY SUMMARY — {today.isoformat()}[/]")

    best_bets = [r["best_bet"] for r in race_results if r.get("best_bet")]
    ew_options = [r["each_way_option"] for r in race_results if r.get("each_way_option")]

    if best_bets:
        console.print(f"[bold green]BEST BETS:[/] {', '.join(best_bets)}")
    if ew_options:
        console.print(f"[bold cyan]EACH WAY:[/] {', '.join(ew_options)}")
    if not best_bets and not ew_options:
        console.print("[dim]No selections today.[/]")
