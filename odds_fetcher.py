"""
Fetches AFL odds from The Odds API.
Docs: https://the-odds-api.com/liveapi/guides/v4/
"""

import requests
from typing import Optional
import config


def _get(endpoint: str, params: dict) -> Optional[dict | list]:
    params["apiKey"] = config.THE_ODDS_API_KEY
    url = f"{config.ODDS_API_BASE}{endpoint}"
    try:
        resp = requests.get(url, params=params, timeout=15)
        resp.raise_for_status()
        remaining = resp.headers.get("x-requests-remaining", "?")
        used = resp.headers.get("x-requests-used", "?")
        print(f"  [API] Requests used: {used} | Remaining: {remaining}")
        return resp.json()
    except requests.HTTPError as e:
        print(f"  [API ERROR] HTTP {e.response.status_code}: {e.response.text}")
        return None
    except requests.RequestException as e:
        print(f"  [API ERROR] {e}")
        return None


def fetch_upcoming_events() -> list[dict]:
    """Return upcoming AFL events (next ~7 days)."""
    data = _get(
        f"/sports/{config.AFL_SPORT_KEY}/events",
        {"dateFormat": "iso"},
    )
    if not data:
        return []
    return data


def fetch_main_market_odds() -> list[dict]:
    """
    Fetch h2h, spreads, and totals odds for all upcoming AFL games in one call.
    Returns a list of event dicts, each with a 'bookmakers' field.
    """
    markets = ",".join(config.MAIN_MARKETS)
    books = ",".join(config.SHARP_BOOKS + config.SOFT_BOOKS)
    data = _get(
        f"/sports/{config.AFL_SPORT_KEY}/odds",
        {
            "regions": config.ODDS_REGION,
            "markets": markets,
            "bookmakers": books,
            "dateFormat": "iso",
            "oddsFormat": "decimal",
        },
    )
    if not data:
        return []
    return data


def fetch_player_props_for_event(event_id: str, markets: list[str]) -> Optional[dict]:
    """
    Fetch player prop odds for a specific event.
    Each call costs extra API credits, so we batch all prop markets in one call.
    """
    market_str = ",".join(markets)
    data = _get(
        f"/sports/{config.AFL_SPORT_KEY}/events/{event_id}/odds",
        {
            "regions": config.ODDS_REGION,
            "markets": market_str,
            "dateFormat": "iso",
            "oddsFormat": "decimal",
        },
    )
    return data


def get_all_odds() -> dict:
    """
    Master function. Returns:
    {
        "main": [list of event odds dicts],
        "props": {event_id: event_odds_dict, ...}  # if enabled
    }
    """
    print("\n[Fetching AFL odds...]\n")

    result = {"main": [], "props": {}}

    main = fetch_main_market_odds()
    result["main"] = main
    print(f"  Found {len(main)} upcoming AFL events.")

    if config.SCAN_PLAYER_PROPS and main:
        print(f"\n[Fetching player props for {len(main)} events...]\n")
        # Only fetch props for events that have at least one soft book offering odds
        for event in main:
            event_id = event.get("id")
            home = event.get("home_team", "")
            away = event.get("away_team", "")
            print(f"  Props: {away} @ {home} (id={event_id})")
            props = fetch_player_props_for_event(event_id, config.PLAYER_PROP_MARKETS)
            if props:
                result["props"][event_id] = props

    return result
