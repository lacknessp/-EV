"""
Output +EV picks to the console (rich formatting) and optionally Telegram.
"""

from datetime import datetime, timezone
from typing import Optional
import requests

try:
    from rich.console import Console
    from rich.table import Table
    from rich.panel import Panel
    from rich import box
    RICH_AVAILABLE = True
    console = Console()
except ImportError:
    RICH_AVAILABLE = False

import config
from ev_calculator import PickInfo

# Market display names
MARKET_NAMES = {
    "h2h": "Match Winner",
    "spreads": "Line",
    "totals": "Total Score",
    "player_disposals": "Player Disposals",
    "player_goals": "Player Goals",
    "player_marks": "Player Marks",
    "player_tackles": "Player Tackles",
    "player_kicks": "Player Kicks",
    "player_handballs": "Player Handballs",
}


def _format_commence(iso: str) -> str:
    try:
        dt = datetime.fromisoformat(iso.replace("Z", "+00:00"))
        local = dt.astimezone()
        return local.strftime("%a %d %b %H:%M")
    except Exception:
        return iso


def _ev_color(ev: float) -> str:
    if ev >= 10:
        return "bold bright_green"
    if ev >= 6:
        return "green"
    if ev >= 3:
        return "yellow"
    return "white"


def print_picks_rich(picks: list[PickInfo]) -> None:
    if not picks:
        console.print(Panel(
            "[bold yellow]No +EV picks found right now.[/bold yellow]\n"
            f"Threshold: {config.MIN_EV_PERCENT}% EV | "
            f"Bankroll: ${config.BANKROLL:.0f}",
            title="AFL +EV Betting Scanner",
            border_style="yellow",
        ))
        return

    console.print(Panel(
        f"[bold green]{len(picks)} +EV pick(s) found[/bold green]  "
        f"| Min EV: [cyan]{config.MIN_EV_PERCENT}%[/cyan]"
        f"  | Bankroll: [cyan]${config.BANKROLL:.0f}[/cyan]"
        f"  | Kelly: [cyan]{int(config.KELLY_FRACTION * 100)}% fractional[/cyan]",
        title="[bold white]AFL +EV Betting Scanner[/bold white]",
        border_style="green",
    ))

    table = Table(
        box=box.ROUNDED,
        show_header=True,
        header_style="bold cyan",
        border_style="bright_black",
        show_lines=True,
    )
    table.add_column("Game", style="white", no_wrap=False, min_width=22)
    table.add_column("Kick-off", style="bright_black", no_wrap=True)
    table.add_column("Market", style="cyan", no_wrap=True)
    table.add_column("Bet", style="white", no_wrap=False, min_width=24)
    table.add_column("Book", style="magenta", no_wrap=True)
    table.add_column("Odds", style="white", justify="right")
    table.add_column("True %", justify="right")
    table.add_column("EV%", justify="right")
    table.add_column("Kelly%", justify="right")
    table.add_column("Stake $", justify="right")
    table.add_column("Ref Book", style="bright_black", no_wrap=True)

    for p in picks:
        ev_str = f"[{_ev_color(p.ev_percent)}]{p.ev_percent:+.1f}%[/]"
        table.add_row(
            p.event,
            _format_commence(p.commence),
            MARKET_NAMES.get(p.market, p.market),
            p.outcome,
            p.bookmaker,
            f"{p.decimal_odds:.2f}",
            f"{p.true_prob*100:.1f}%",
            ev_str,
            f"{p.kelly_percent:.2f}%",
            f"${p.kelly_stake:.2f}",
            f"{p.sharp_book} ({p.sharp_odds:.2f})",
        )

    console.print(table)


def print_picks_plain(picks: list[PickInfo]) -> None:
    sep = "=" * 70
    print(f"\n{sep}")
    print("  AFL +EV BETTING SCANNER")
    print(sep)
    if not picks:
        print(f"  No +EV picks found (threshold: {config.MIN_EV_PERCENT}% EV)")
        print(sep)
        return
    print(f"  {len(picks)} pick(s) found | Bankroll: ${config.BANKROLL:.0f} | "
          f"Kelly: {int(config.KELLY_FRACTION * 100)}% fractional")
    print(sep)
    for i, p in enumerate(picks, 1):
        print(f"\n  Pick #{i}")
        print(f"  Game    : {p.event}")
        print(f"  Kick-off: {_format_commence(p.commence)}")
        print(f"  Market  : {MARKET_NAMES.get(p.market, p.market)}")
        print(f"  Bet     : {p.outcome}")
        print(f"  Book    : {p.bookmaker}  @  {p.decimal_odds:.2f}")
        print(f"  True %  : {p.true_prob*100:.1f}%  (ref: {p.sharp_book} {p.sharp_odds:.2f})")
        print(f"  EV      : {p.ev_percent:+.1f}%")
        print(f"  Kelly   : {p.kelly_percent:.2f}%  =>  ${p.kelly_stake:.2f}")
        print("-" * 70)
    print()


def print_picks(picks: list[PickInfo]) -> None:
    if RICH_AVAILABLE:
        print_picks_rich(picks)
    else:
        print_picks_plain(picks)


def _build_telegram_message(picks: list[PickInfo]) -> str:
    lines = ["*AFL +EV Betting Picks*", ""]
    if not picks:
        lines.append(f"No picks found (min EV: {config.MIN_EV_PERCENT}%)")
        return "\n".join(lines)

    lines.append(f"_{len(picks)} pick(s) | Bankroll: ${config.BANKROLL:.0f}_\n")
    for i, p in enumerate(picks, 1):
        ev_icon = "🟢" if p.ev_percent >= 6 else "🟡"
        lines.append(
            f"{ev_icon} *Pick #{i}*\n"
            f"Game: {p.event}\n"
            f"Kick-off: {_format_commence(p.commence)}\n"
            f"Market: {MARKET_NAMES.get(p.market, p.market)}\n"
            f"Bet: {p.outcome}\n"
            f"Book: `{p.bookmaker}` @ `{p.decimal_odds:.2f}`\n"
            f"True prob: {p.true_prob*100:.1f}% (ref: {p.sharp_book} {p.sharp_odds:.2f})\n"
            f"EV: *{p.ev_percent:+.1f}%*\n"
            f"Kelly stake: {p.kelly_percent:.2f}% → *${p.kelly_stake:.2f}*\n"
        )
    return "\n".join(lines)


def send_telegram(picks: list[PickInfo]) -> bool:
    """Send picks to Telegram. Returns True on success."""
    token = config.TELEGRAM_BOT_TOKEN
    chat_id = config.TELEGRAM_CHAT_ID
    if not token or not chat_id:
        return False

    message = _build_telegram_message(picks)
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    payload = {
        "chat_id": chat_id,
        "text": message,
        "parse_mode": "Markdown",
        "disable_web_page_preview": True,
    }
    try:
        resp = requests.post(url, json=payload, timeout=10)
        resp.raise_for_status()
        print("  [Telegram] Message sent successfully.")
        return True
    except requests.RequestException as e:
        print(f"  [Telegram ERROR] {e}")
        return False


def notify(picks: list[PickInfo]) -> None:
    """Print to console and send to Telegram if configured."""
    print_picks(picks)
    if config.TELEGRAM_BOT_TOKEN and config.TELEGRAM_CHAT_ID:
        print("\n[Sending to Telegram...]")
        send_telegram(picks)
    else:
        print("\n  [Telegram not configured — set TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID in .env to enable]")
