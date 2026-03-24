"""
Backtest runner.

Loops all historical race JSONs, runs the rating engine + Claude analyser
(using cache to avoid duplicate API calls), collects bet records, and
runs simulation + filter analysis.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

from analysis.analyser import analyse_race
from analysis.cache import list_cached_race_ids, load_race, save_race
from analysis.rubric_v1 import RUBRIC_VERSION
from backtest.simulator import BetRecord, simulate_all, summarise
from backtest.filters import analyse_filters
from engine.rating import rate_race
from scraper.parser import RaceCard

RACES_DIR = Path(__file__).parent.parent / "data" / "races"


def load_race_cards_from_disk() -> list[RaceCard]:
    """Loads all scraped race JSON files from data/races/ and registers them in the cache DB."""
    cards = []
    for path in sorted(RACES_DIR.glob("*.json")):
        try:
            raw = json.loads(path.read_text())
            card = RaceCard.model_validate(raw)
            # Register in DB if not already there
            save_race(card.race_id, card.model_dump_json(by_alias=True), str(card.scraped_at))
            cards.append(card)
        except Exception as exc:
            print(f"[backtest] Failed to load {path.name}: {exc}")
    return cards


def build_bet_record(
    race_id: str,
    card: RaceCard,
    analysis_item: dict,
) -> Optional[BetRecord]:
    """
    Builds a BetRecord from analysis output.
    finish_position and starting_price must be filled in from actual results
    (stored in form_history ls_position=1 of each runner).
    """
    horse_name = analysis_item.get("horse", "")
    runner = card.runner_by_name(horse_name)
    if runner is None:
        return None

    # Actual result: most recent form history row IS the result for this race
    # In backtesting, the "result" of the race being analysed is stored
    # as ls_position=1 in form_history (the most recent run IS the race in question)
    result_row = next(
        (fh for fh in runner.form_history if fh.ls_position == 1), None
    )
    finish_position = result_row.finish_position if result_row else None
    starting_price = result_row.starting_price if result_row else runner.market_price

    speedmap_role = None
    if card.speedmap:
        sm_entry = card.speedmap.runners.get(horse_name)
        if sm_entry:
            speedmap_role = sm_entry.role.value

    return BetRecord(
        race_id=race_id,
        horse=horse_name,
        recommendation=analysis_item.get("recommendation", "none"),
        starting_price=starting_price,
        finish_position=finish_position,
        adjusted_rating=analysis_item.get("adjusted_rating"),
        confidence=analysis_item.get("confidence", "unknown"),
        value_flag=analysis_item.get("value_flag"),
        race_class=card.race.race_class,
        expected_tempo=card.speedmap.expected_tempo if card.speedmap else None,
        speedmap_role=speedmap_role,
        state=card.meeting.state,
        days_since_last_run=runner.days_since_last_run,
        distance=card.race.distance,
    )


def run_backtest(
    cards: Optional[list[RaceCard]] = None,
    force_reanalyse: bool = False,
) -> dict:
    """
    Runs the full backtest pipeline.

    Args:
        cards: list of RaceCards to test. If None, loads from disk.
        force_reanalyse: if True, ignores cache and re-calls Claude API.

    Returns a dict with summary statistics and top filter combos.
    """
    if cards is None:
        cards = load_race_cards_from_disk()

    print(f"[backtest] Running on {len(cards)} race(s) with rubric v{RUBRIC_VERSION}")

    all_bets: list[BetRecord] = []
    errors = 0

    for i, card in enumerate(cards):
        try:
            # Step 1: Rating engine (deterministic)
            ratings = rate_race(card)

            # Step 2: Claude analysis (cached)
            analysis = analyse_race(card, ratings, force_refresh=force_reanalyse)

            # Step 3: Collect bet records
            for item in analysis.analysis:
                bet = build_bet_record(
                    race_id=card.race_id,
                    card=card,
                    analysis_item=item.model_dump(),
                )
                if bet:
                    all_bets.append(bet)

            if (i + 1) % 10 == 0:
                print(f"[backtest] Processed {i + 1}/{len(cards)} races...")

        except Exception as exc:
            print(f"[backtest] Error on {card.race_id}: {exc}")
            errors += 1
            continue

    # Step 4: Simulate bets
    all_bets = simulate_all(all_bets)

    # Step 5: Overall summary
    overall = summarise(all_bets)

    # Step 6: Filter analysis
    top_filters = analyse_filters(all_bets, top_n=20)

    return {
        "rubric_version": RUBRIC_VERSION,
        "total_races": len(cards),
        "errors": errors,
        "overall": overall.to_dict(),
        "top_filters": [f.to_dict() for f in top_filters],
        "bets": [
            {
                "race_id": b.race_id,
                "horse": b.horse,
                "recommendation": b.recommendation,
                "sp": b.starting_price,
                "position": b.finish_position,
                "won": b.won,
                "profit": round(b.profit, 2),
                "confidence": b.confidence,
                "value_flag": b.value_flag,
            }
            for b in all_bets
            if b.recommendation in ("back", "each_way")
        ],
    }
