"""
Backtest report printer.

Formats and prints the backtest results to the terminal using rich.
"""
from __future__ import annotations

from rich.console import Console
from rich.table import Table
from rich import box

console = Console()


def print_backtest_report(results: dict) -> None:
    """Prints a full backtest report to the terminal."""
    overall = results.get("overall", {})
    top_filters = results.get("top_filters", [])

    console.rule(f"[bold cyan]BACKTEST REPORT — Rubric v{results.get('rubric_version', '?')}[/]")
    console.print()

    # --- Overall summary ---
    console.print("[bold]Overall Performance[/]")
    console.print(f"  Races analysed : {results.get('total_races', 0)}")
    console.print(f"  Errors         : {results.get('errors', 0)}")
    console.print(f"  Total bets     : {overall.get('total_bets', 0)}")
    console.print(f"  Winners        : {overall.get('winners', 0)}")
    console.print(f"  Strike rate    : {overall.get('strike_rate_pct', 0):.1f}%")
    console.print(f"  Total staked   : ${overall.get('total_staked', 0):.2f}")
    console.print(f"  Net profit     : ${overall.get('net_profit', 0):.2f}")
    roi = overall.get('roi_pct', 0)
    roi_colour = "green" if roi > 0 else "red"
    console.print(f"  ROI            : [{roi_colour}]{roi:.1f}%[/]")
    console.print()

    if not top_filters:
        console.print("[dim]No filter combinations met the minimum bet threshold.[/dim]")
        return

    # --- Top filter combos table ---
    table = Table(
        title="Top Filter Combinations (by ROI)",
        box=box.SIMPLE_HEAVY,
        show_header=True,
        header_style="bold magenta",
    )
    table.add_column("Filter Combination", style="cyan", no_wrap=False, min_width=40)
    table.add_column("Bets", justify="right")
    table.add_column("Winners", justify="right")
    table.add_column("Strike %", justify="right")
    table.add_column("ROI %", justify="right")
    table.add_column("Net P&L", justify="right")

    for f in top_filters:
        roi = f.get("roi_pct", 0)
        roi_str = f"[green]+{roi:.1f}%[/]" if roi > 0 else f"[red]{roi:.1f}%[/]"
        pnl = f.get("net_profit", 0)
        pnl_str = f"[green]+${pnl:.2f}[/]" if pnl > 0 else f"[red]-${abs(pnl):.2f}[/]"
        table.add_row(
            f.get("filter", ""),
            str(f.get("total_bets", 0)),
            str(f.get("winners", 0)),
            f"{f.get('strike_rate_pct', 0):.1f}%",
            roi_str,
            pnl_str,
        )

    console.print(table)

    # --- Best combo highlight ---
    best = top_filters[0] if top_filters else None
    if best and best.get("roi_pct", 0) > 0:
        console.print()
        console.print(
            f"[bold green]Best filter:[/] {best['filter']} "
            f"— ROI {best['roi_pct']:.1f}% over {best['total_bets']} bets"
        )
