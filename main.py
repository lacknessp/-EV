#!/usr/bin/env python3
"""
AFL +EV Betting Picks Scanner
==============================
Finds positive expected value bets on AFL games by comparing soft bookmaker
odds to devigged sharp book (Pinnacle / Betfair Exchange) prices.

Usage:
    python main.py                  # Scan all markets
    python main.py --no-props       # Skip player props (saves API credits)
    python main.py --min-ev 5       # Override minimum EV threshold
    python main.py --bankroll 2000  # Override bankroll

Setup:
    1. Get a free API key at https://the-odds-api.com
    2. Copy .env.example to .env and fill in your key
    3. (Optional) Set up a Telegram bot for pick notifications
    4. pip install -r requirements.txt
    5. python main.py
"""

import argparse
import sys
from datetime import datetime


def parse_args():
    parser = argparse.ArgumentParser(
        description="AFL +EV betting picks scanner",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument(
        "--no-props",
        action="store_true",
        help="Skip player props (saves API request credits)",
    )
    parser.add_argument(
        "--min-ev",
        type=float,
        default=None,
        help="Minimum EV%% to show picks (default from .env or 3.0)",
    )
    parser.add_argument(
        "--bankroll",
        type=float,
        default=None,
        help="Your betting bankroll in AUD for Kelly sizing",
    )
    parser.add_argument(
        "--kelly",
        type=float,
        default=None,
        help="Fractional Kelly multiplier, e.g. 0.25 for quarter kelly",
    )
    return parser.parse_args()


def main():
    args = parse_args()

    # Apply CLI overrides to config before importing dependents
    import config
    if args.no_props:
        config.SCAN_PLAYER_PROPS = False
    if args.min_ev is not None:
        config.MIN_EV_PERCENT = args.min_ev
    if args.bankroll is not None:
        config.BANKROLL = args.bankroll
    if args.kelly is not None:
        config.KELLY_FRACTION = args.kelly

    # Validate API key
    if not config.THE_ODDS_API_KEY:
        print("\n[ERROR] THE_ODDS_API_KEY is not set.")
        print("  1. Get a free key at https://the-odds-api.com")
        print("  2. Copy .env.example to .env and add your key")
        sys.exit(1)

    print(f"\nAFL +EV Scanner  |  {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"Min EV: {config.MIN_EV_PERCENT}%  |  Bankroll: ${config.BANKROLL:.0f}  |  "
          f"Kelly: {int(config.KELLY_FRACTION * 100)}% fractional  |  "
          f"Props: {'yes' if config.SCAN_PLAYER_PROPS else 'no'}")

    from odds_fetcher import get_all_odds
    from ev_calculator import find_all_ev_picks
    from notifier import notify

    all_odds = get_all_odds()

    if not all_odds["main"] and not all_odds["props"]:
        print("\n[!] No odds data returned. Check your API key and AFL season schedule.")
        sys.exit(0)

    print("\n[Calculating +EV picks...]\n")
    picks = find_all_ev_picks(all_odds)

    notify(picks)


if __name__ == "__main__":
    main()
