"""
Claude analysis layer.

Takes a RaceCard + list of RatingResults → sends to Claude → returns RaceAnalysis.
Uses SQLite cache to avoid re-calling the API for the same (race_id, rubric_version).
"""
from __future__ import annotations

import json
import os
from typing import Optional

import anthropic
from dotenv import load_dotenv

from analysis.cache import get_cached_analysis, save_analysis
from analysis.rubric_v1 import RUBRIC_VERSION, SYSTEM_PROMPT
from scraper.parser import (
    Confidence,
    HorseAnalysis,
    RaceAnalysis,
    RaceCard,
    RatingResult,
    Recommendation,
    ValueFlag,
)

load_dotenv()

ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "")
MODEL = "claude-opus-4-6"  # Use the most capable model for analysis


def _build_race_payload(card: RaceCard, ratings: list[RatingResult]) -> dict:
    """Assembles the structured payload sent to Claude."""
    rating_map = {r.horse: r for r in ratings}

    runners_payload = []
    for runner in card.runners:
        rating = rating_map.get(runner.name)
        speedmap_entry = card.speedmap.runners.get(runner.name) if card.speedmap else None

        ls_colours = {}
        ls_list = runner.ls_ratings.as_ordered_list()
        for i, ls in enumerate(ls_list):
            if ls:
                ls_colours[f"{i + 1}ls"] = {
                    "value": ls.value,
                    "colour": ls.colour.value,
                }

        runners_payload.append({
            "number": runner.number,
            "name": runner.name,
            "jockey": runner.jockey,
            "is_apprentice": runner.is_apprentice,
            "jockey_claim_kg": runner.jockey_claim_kg,
            "weight_carried": runner.weight_carried,
            "age_sex": runner.age_sex,
            "adjusted_rating": rating.final_rating if rating else None,
            "base_rating": rating.base_rating if rating else None,
            "confidence": rating.confidence.value if rating else "unknown",
            "rating_flag": rating.flag if rating else None,
            "runs_used": rating.runs_used if rating else [],
            "excluded_runs": rating.excluded_runs if rating else [],
            "ls_colours": ls_colours,
            "market_price": runner.market_price,
            "need_price": runner.need_price,
            "dist_delta": runner.dist_delta,
            "days_since_last_run": runner.days_since_last_run,
            "form_code": runner.form_code,
            "speedmap": {
                "role": speedmap_entry.role.value if speedmap_entry else "midfield",
                "lengths_from_leader": speedmap_entry.lengths_from_leader if speedmap_entry else 0,
            } if speedmap_entry else None,
            "going_records": runner.going_records,
            "form_history_summary": [
                {
                    "ls_position": fh.ls_position,
                    "date": fh.date.isoformat() if fh.date else None,
                    "track": fh.track,
                    "distance": fh.distance,
                    "track_condition": fh.track_condition_code,
                    "excluded": fh.track_condition_excluded,
                    "finish_position": fh.finish_position,
                    "beaten_lengths": fh.beaten_lengths,
                    "class": fh.race_class,
                    "overall_rating": fh.overall_rating,
                }
                for fh in runner.form_history[:5]
            ],
        })

    return {
        "race_id": card.race_id,
        "rubric_version": RUBRIC_VERSION,
        "race": {
            "number": card.race.number,
            "name": card.race.name,
            "class": card.race.race_class,
            "distance": card.race.distance,
            "going": card.race.going,
            "time": card.race.time,
        },
        "meeting": {
            "track": card.meeting.track,
            "track_code": card.meeting.track_code,
            "state": card.meeting.state,
            "date": card.meeting.date.isoformat(),
        },
        "speedmap": {
            "expected_tempo": card.speedmap.expected_tempo if card.speedmap else "Unknown",
        },
        "runners": runners_payload,
    }


def _parse_claude_response(raw_json: dict, card: RaceCard) -> RaceAnalysis:
    """Parses Claude's JSON response into a validated RaceAnalysis."""
    analyses = []
    for item in raw_json.get("analysis", []):
        confidence_str = item.get("confidence", "normal")
        try:
            confidence = Confidence(confidence_str)
        except ValueError:
            confidence = Confidence.UNKNOWN

        rec_str = item.get("recommendation", "none")
        try:
            recommendation = Recommendation(rec_str)
        except ValueError:
            recommendation = Recommendation.NONE

        vf_str = item.get("value_flag")
        value_flag: Optional[ValueFlag] = None
        if vf_str:
            try:
                value_flag = ValueFlag(vf_str)
            except ValueError:
                pass

        analyses.append(HorseAnalysis(
            horse=item.get("horse", ""),
            adjusted_rating=item.get("adjusted_rating"),
            rating_rank=item.get("rating_rank", 99),
            composite_score=item.get("composite_score"),
            confidence=confidence,
            recommendation=recommendation,
            value_flag=value_flag,
            key_positives=item.get("key_positives", []),
            key_negatives=item.get("key_negatives", []),
            sectional_verdict=item.get("sectional_verdict"),
            flag=item.get("flag"),
        ))

    return RaceAnalysis(
        race_id=raw_json.get("race_id", card.race_id),
        rubric_version=raw_json.get("rubric_version", RUBRIC_VERSION),
        analysis=analyses,
        race_verdict=raw_json.get("race_verdict"),
        best_bet=raw_json.get("best_bet"),
        each_way_option=raw_json.get("each_way_option"),
    )


def analyse_race(
    card: RaceCard,
    ratings: list[RatingResult],
    force_refresh: bool = False,
) -> RaceAnalysis:
    """
    Analyses a race using Claude.

    Uses cache unless force_refresh=True.
    Raises RuntimeError if ANTHROPIC_API_KEY is not set.
    """
    race_id = card.race_id

    # --- Check cache first ---
    if not force_refresh:
        cached = get_cached_analysis(race_id, RUBRIC_VERSION)
        if cached:
            return _parse_claude_response(cached, card)

    if not ANTHROPIC_API_KEY:
        raise RuntimeError("ANTHROPIC_API_KEY is not set in .env")

    payload = _build_race_payload(card, ratings)

    client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)

    message = client.messages.create(
        model=MODEL,
        max_tokens=4096,
        system=SYSTEM_PROMPT,
        messages=[
            {
                "role": "user",
                "content": (
                    "Analyse this race and return ONLY valid JSON as specified.\n\n"
                    + json.dumps(payload, indent=2)
                ),
            }
        ],
    )

    raw_text = message.content[0].text.strip()

    # Strip markdown fences if Claude added them despite instructions
    if raw_text.startswith("```"):
        raw_text = raw_text.split("```")[1]
        if raw_text.startswith("json"):
            raw_text = raw_text[4:]
        raw_text = raw_text.strip()

    raw_json = json.loads(raw_text)

    # Cache the response
    save_analysis(race_id, RUBRIC_VERSION, raw_json)

    return _parse_claude_response(raw_json, card)
