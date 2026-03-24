"""
EV calculation engine.

Strategy:
  1. Find the sharpest available book's odds for each outcome.
  2. Remove the vig (overround) using the multiplicative devig method to get
     the implied "true" probability for each outcome.
  3. For every soft bookmaker's price, compute:
       EV% = (true_prob * decimal_odds - 1) * 100
  4. Report any bet with EV% >= MIN_EV_PERCENT.

Devig method (multiplicative / normalisation):
  - implied_i = 1 / decimal_odds_i
  - overround = sum(implied_i)
  - true_prob_i = implied_i / overround

This is the most common and reliable devig method for 2-3 way markets.
"""

from dataclasses import dataclass, field
from typing import Optional
import config


@dataclass
class PickInfo:
    event: str          # "Away @ Home"
    commence: str       # ISO datetime
    market: str         # "h2h", "spreads", "totals", "player_disposals", ...
    outcome: str        # outcome name / player name + over/under
    bookmaker: str      # soft book with the edge
    decimal_odds: float
    true_prob: float    # from devigged sharp book
    ev_percent: float
    kelly_percent: float
    kelly_stake: float  # in AUD at configured bankroll
    sharp_book: str     # which sharp book was used as reference
    sharp_odds: float   # what the sharp book had


def _remove_vig(outcomes: list[dict]) -> dict[str, float]:
    """
    Takes a list of outcome dicts {"name": str, "price": float}
    and returns {name: true_probability} with vig removed.
    """
    implied = {o["name"]: 1.0 / o["price"] for o in outcomes}
    overround = sum(implied.values())
    if overround <= 0:
        return {}
    return {name: imp / overround for name, imp in implied.items()}


def _find_sharp_outcomes(market_key: str, bookmakers: list[dict]) -> Optional[tuple[str, dict[str, float], dict[str, float]]]:
    """
    Find the best sharp book that has this market.
    Returns (sharp_book_name, true_probs_dict, raw_odds_dict) or None.
    """
    for sharp in config.SHARP_BOOKS:
        for bm in bookmakers:
            if bm["key"] != sharp:
                continue
            for mkt in bm.get("markets", []):
                if mkt["key"] != market_key:
                    continue
                outcomes = mkt.get("outcomes", [])
                if len(outcomes) < 2:
                    continue
                true_probs = _remove_vig(outcomes)
                raw_odds = {o["name"]: o["price"] for o in outcomes}
                if true_probs:
                    return sharp, true_probs, raw_odds
    return None


def _kelly(true_prob: float, decimal_odds: float, fraction: float = config.KELLY_FRACTION) -> float:
    """
    Fractional Kelly criterion.
    f = fraction * (b*p - q) / b
    where b = decimal_odds - 1, p = true_prob, q = 1 - true_prob
    Returns fraction of bankroll to bet (0 if negative).
    """
    b = decimal_odds - 1.0
    q = 1.0 - true_prob
    full_kelly = (b * true_prob - q) / b
    return max(0.0, full_kelly * fraction)


def analyse_event_odds(event_odds: dict) -> list[PickInfo]:
    """
    Analyse a single event's main market odds (h2h, spreads, totals).
    Returns list of +EV picks found.
    """
    picks = []
    home = event_odds.get("home_team", "")
    away = event_odds.get("away_team", "")
    event_name = f"{away} @ {home}"
    commence = event_odds.get("commence_time", "")
    bookmakers = event_odds.get("bookmakers", [])

    # Collect all market keys present across all bookmakers
    all_market_keys = set()
    for bm in bookmakers:
        for mkt in bm.get("markets", []):
            all_market_keys.add(mkt["key"])

    for market_key in all_market_keys:
        sharp_result = _find_sharp_outcomes(market_key, bookmakers)
        if not sharp_result:
            continue
        sharp_book, true_probs, sharp_raw_odds = sharp_result

        # Check every soft book for +EV
        for bm in bookmakers:
            if bm["key"] in config.SHARP_BOOKS:
                continue
            if bm["key"] not in config.SOFT_BOOKS:
                continue
            for mkt in bm.get("markets", []):
                if mkt["key"] != market_key:
                    continue
                for outcome in mkt.get("outcomes", []):
                    name = outcome["name"]
                    price = outcome["price"]
                    true_prob = true_probs.get(name)
                    if true_prob is None:
                        continue
                    ev = (true_prob * price - 1) * 100
                    if ev < config.MIN_EV_PERCENT:
                        continue
                    kelly_pct = _kelly(true_prob, price)
                    picks.append(PickInfo(
                        event=event_name,
                        commence=commence,
                        market=market_key,
                        outcome=name,
                        bookmaker=bm["key"],
                        decimal_odds=price,
                        true_prob=true_prob,
                        ev_percent=ev,
                        kelly_percent=kelly_pct * 100,
                        kelly_stake=kelly_pct * config.BANKROLL,
                        sharp_book=sharp_book,
                        sharp_odds=sharp_raw_odds.get(name, 0.0),
                    ))

    return picks


def analyse_player_props(event_props: dict) -> list[PickInfo]:
    """
    Analyse player prop odds for a single event.
    Same logic as main markets but loops over prop market keys.
    """
    picks = []
    home = event_props.get("home_team", "")
    away = event_props.get("away_team", "")
    event_name = f"{away} @ {home}"
    commence = event_props.get("commence_time", "")
    bookmakers = event_props.get("bookmakers", [])

    # Collect all prop market keys
    all_market_keys = set()
    for bm in bookmakers:
        for mkt in bm.get("markets", []):
            all_market_keys.add(mkt["key"])

    for market_key in all_market_keys:
        if market_key not in config.PLAYER_PROP_MARKETS:
            continue

        # Group outcomes by player (description) so we can devig per player
        # Odds API returns player props with outcomes like:
        # {"name": "Over", "description": "Player Name", "price": 1.90, "point": 25.5}
        sharp_result = None
        for sharp in config.SHARP_BOOKS:
            for bm in bookmakers:
                if bm["key"] != sharp:
                    continue
                for mkt in bm.get("markets", []):
                    if mkt["key"] != market_key:
                        continue
                    sharp_result = (sharp, mkt)
                    break

        # Group by player for sharp book
        if sharp_result:
            sharp_name, sharp_mkt = sharp_result
            sharp_by_player: dict[str, list[dict]] = {}
            for o in sharp_mkt.get("outcomes", []):
                player = o.get("description", o.get("name", "unknown"))
                sharp_by_player.setdefault(player, []).append(o)

            # For each soft book, check player by player
            for bm in bookmakers:
                if bm["key"] in config.SHARP_BOOKS:
                    continue
                if bm["key"] not in config.SOFT_BOOKS:
                    continue
                for mkt in bm.get("markets", []):
                    if mkt["key"] != market_key:
                        continue
                    soft_by_player: dict[str, list[dict]] = {}
                    for o in mkt.get("outcomes", []):
                        player = o.get("description", o.get("name", "unknown"))
                        soft_by_player.setdefault(player, []).append(o)

                    for player, soft_outcomes in soft_by_player.items():
                        sharp_outcomes = sharp_by_player.get(player)
                        if not sharp_outcomes or len(sharp_outcomes) < 2:
                            continue
                        true_probs = _remove_vig(sharp_outcomes)
                        sharp_raw = {o["name"]: o["price"] for o in sharp_outcomes}
                        for o in soft_outcomes:
                            side = o["name"]  # "Over" or "Under"
                            price = o["price"]
                            point = o.get("point", "")
                            true_prob = true_probs.get(side)
                            if true_prob is None:
                                continue
                            ev = (true_prob * price - 1) * 100
                            if ev < config.MIN_EV_PERCENT:
                                continue
                            label = f"{player} {side} {point} {market_key}"
                            kelly_pct = _kelly(true_prob, price)
                            picks.append(PickInfo(
                                event=event_name,
                                commence=commence,
                                market=market_key,
                                outcome=label,
                                bookmaker=bm["key"],
                                decimal_odds=price,
                                true_prob=true_prob,
                                ev_percent=ev,
                                kelly_percent=kelly_pct * 100,
                                kelly_stake=kelly_pct * config.BANKROLL,
                                sharp_book=sharp_name,
                                sharp_odds=sharp_raw.get(side, 0.0),
                            ))
        else:
            # No sharp book — fall back to consensus devig using all soft books
            # Group all outcomes across all books by market+player+side
            # Build consensus: use average implied prob across books
            player_side_prices: dict[tuple[str, str], list[float]] = {}
            for bm in bookmakers:
                for mkt in bm.get("markets", []):
                    if mkt["key"] != market_key:
                        continue
                    for o in mkt.get("outcomes", []):
                        player = o.get("description", o.get("name", "unknown"))
                        side = o["name"]
                        player_side_prices.setdefault((player, side), []).append(o["price"])

            # For each player, get over+under, compute consensus devig, find +EV
            players_seen = set(p for p, _ in player_side_prices.keys())
            for player in players_seen:
                over_prices = player_side_prices.get((player, "Over"), [])
                under_prices = player_side_prices.get((player, "Under"), [])
                if not over_prices or not under_prices:
                    continue
                # Use the best (highest) price as the "sharp" reference line
                consensus_over = max(over_prices)
                consensus_under = max(under_prices)
                consensus_outcomes = [
                    {"name": "Over", "price": consensus_over},
                    {"name": "Under", "price": consensus_under},
                ]
                true_probs = _remove_vig(consensus_outcomes)

                for bm in bookmakers:
                    if bm["key"] not in config.SOFT_BOOKS:
                        continue
                    for mkt in bm.get("markets", []):
                        if mkt["key"] != market_key:
                            continue
                        for o in mkt.get("outcomes", []):
                            if o.get("description", o.get("name", "unknown")) != player:
                                continue
                            side = o["name"]
                            price = o["price"]
                            point = o.get("point", "")
                            true_prob = true_probs.get(side)
                            if true_prob is None:
                                continue
                            ev = (true_prob * price - 1) * 100
                            if ev < config.MIN_EV_PERCENT:
                                continue
                            label = f"{player} {side} {point} {market_key}"
                            kelly_pct = _kelly(true_prob, price)
                            picks.append(PickInfo(
                                event=event_name,
                                commence=commence,
                                market=market_key,
                                outcome=label,
                                bookmaker=bm["key"],
                                decimal_odds=price,
                                true_prob=true_prob,
                                ev_percent=ev,
                                kelly_percent=kelly_pct * 100,
                                kelly_stake=kelly_pct * config.BANKROLL,
                                sharp_book="consensus",
                                sharp_odds=0.0,
                            ))

    return picks


def find_all_ev_picks(all_odds: dict) -> list[PickInfo]:
    """
    Top-level function. Takes output from odds_fetcher.get_all_odds()
    and returns all +EV picks sorted by EV% descending.
    """
    picks = []

    for event in all_odds.get("main", []):
        picks.extend(analyse_event_odds(event))

    for event_id, props in all_odds.get("props", {}).items():
        picks.extend(analyse_player_props(props))

    # Sort by EV% descending
    picks.sort(key=lambda p: p.ev_percent, reverse=True)
    return picks
