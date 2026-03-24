"""
Daily entry point — scrape today's races, analyse, output tip sheet.

Usage:
  python -m daily.run_daily                      # VIC,NSW,QLD,SA today
  python -m daily.run_daily VIC,NSW              # filter states
  python -m daily.run_daily VIC 2026-03-24       # specific date
  python -m daily.run_daily --backtest           # run backtest on stored races
"""
from __future__ import annotations

import asyncio
import json
import sys
from datetime import date, datetime
from pathlib import Path

from analysis.analyser import analyse_race
from analysis.cache import save_race
from backtest.report import print_backtest_report
from backtest.runner import run_backtest
from daily.tipsheet import render_race, render_day_summary, save_tipsheet
from engine.rating import rate_race
from scraper.formking import scrape_today
from scraper.parser import RaceCard

# Add project root to path when running as __main__
_HERE = Path(__file__).parent.parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))


def _parse_args() -> tuple[list[str] | None, date | None, bool]:
    args = sys.argv[1:]
    if "--backtest" in args:
        return None, None, True

    states: list[str] | None = None
    target_date: date | None = None

    for arg in args:
        if "," in arg or arg.isupper():
            states = arg.upper().split(",")
        else:
            try:
                target_date = date.fromisoformat(arg)
            except ValueError:
                pass

    return states, target_date, False


async def run_daily(
    states: list[str] | None = None,
    target_date: date | None = None,
) -> None:
    target_date = target_date or date.today()

    print(f"\n[run_daily] Scraping {target_date} — states: {states or 'ALL'}")

    # --- Step 1: Scrape ---
    cards: list[RaceCard] = await scrape_today(
        states=states,
        target_date=target_date,
        headless=True,
    )

    if not cards:
        print("[run_daily] No races found. Check credentials and Form King availability.")
        return

    print(f"[run_daily] Scraped {len(cards)} race(s)")

    # Persist to DB
    for card in cards:
        save_race(card.race_id, card.model_dump_json(by_alias=True), str(card.scraped_at))

    # --- Steps 2 + 3: Rate + Analyse ---
    day_summaries = []

    for card in cards:
        try:
            ratings = rate_race(card)
            analysis = analyse_race(card, ratings)

            # Render tip sheet
            markdown = render_race(card, analysis, ratings)
            out_path = save_tipsheet(markdown, card.race_id, target_date)
            print(f"[saved] {out_path}")

            day_summaries.append({
                "race_id": card.race_id,
                "best_bet": analysis.best_bet,
                "each_way_option": analysis.each_way_option,
            })

        except Exception as exc:
            print(f"[run_daily] Error analysing {card.race_id}: {exc}")
            continue

    render_day_summary(day_summaries, target_date)


def main() -> None:
    states, target_date, do_backtest = _parse_args()

    if do_backtest:
        print("[run_daily] Running backtest on stored historical races...")
        results = run_backtest()
        print_backtest_report(results)

        # Save results JSON
        out = Path(__file__).parent.parent / "output" / "backtest_results.json"
        out.write_text(json.dumps(results, indent=2), encoding="utf-8")
        print(f"\n[saved] {out}")
    else:
        asyncio.run(run_daily(states=states, target_date=target_date))


if __name__ == "__main__":
    main()
