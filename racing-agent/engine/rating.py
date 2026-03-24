"""
Rating engine — pure Python, deterministic, no LLM.

Implements the exact rating formula from the specification:
  1. Use 1LS–3LS (last 3 runs), excluding Soft/Heavy/Synthetic going.
  2. If 2+ valid runs: average the top 2 rated.
  3. If 1 valid run: use it, check distance match, flag accordingly.
  4. If 0 valid in last 3: look at 4LS/5LS.
  5. Apply apprentice claim boost (+1 rating point per kg).
  6. Write full audit entry to logs/audit.jsonl.
"""
from __future__ import annotations

import json
import os
from datetime import datetime
from pathlib import Path
from typing import Optional

from engine.apprentice import detect_apprentice_claim
from scraper.parser import (
    Confidence,
    LSRatingEntry,
    RaceCard,
    RatingAuditEntry,
    RatingResult,
    Runner,
)

EXCLUDED_CONDITIONS: frozenset[str] = frozenset({
    "soft", "soft5", "soft6", "soft7",
    "heavy", "heavy8", "heavy9", "heavy10",
    "synthetic",
})

AUDIT_LOG = Path(__file__).parent.parent / "logs" / "audit.jsonl"
AUDIT_LOG.parent.mkdir(parents=True, exist_ok=True)


def _normalise_condition(tc: str) -> str:
    return tc.lower().replace(" ", "")


def _is_excluded(tc: str) -> bool:
    normalised = _normalise_condition(tc)
    return any(normalised.startswith(ex) for ex in EXCLUDED_CONDITIONS)


def calculate_rating(runner: Runner, today_distance: int) -> RatingResult:
    """
    Encodes the rating formula precisely.
    Returns a RatingResult with full audit trail.
    """
    ls_list = runner.ls_ratings.as_ordered_list()  # [1ls, 2ls, 3ls, 4ls, 5ls]
    form_history = runner.form_history  # sorted most recent first (ls_position 1..n)

    # Build tagged list: combine LS rating with its form history going condition
    tagged: list[dict] = []
    for i, ls_entry in enumerate(ls_list):
        if ls_entry is None or ls_entry.value is None:
            continue

        run = form_history[i] if i < len(form_history) else None
        if run is None:
            continue

        tc = run.track_condition_code or "Unknown"
        excluded = _is_excluded(tc)
        distance = run.distance or 0
        distance_match = abs(distance - today_distance) <= 200

        tagged.append({
            "ls_position": f"{i + 1}ls",
            "rating": ls_entry.value,
            "colour": ls_entry.colour.value,
            "going": tc,
            "distance": distance,
            "excluded": excluded,
            "exclusion_reason": _normalise_condition(tc) if excluded else None,
            "distance_match": distance_match,
        })

    # --- Work with the last 3 first ---
    last_3 = tagged[:3]
    valid_in_last_3 = [r for r in last_3 if not r["excluded"]]

    runs_used: list[dict] = []
    base_rating: Optional[float] = None
    confidence = Confidence.NORMAL
    flag: Optional[str] = None

    if len(valid_in_last_3) >= 2:
        # Main path: top 2 of last 3 valid runs by rating value
        top_2 = sorted(valid_in_last_3, key=lambda x: x["rating"], reverse=True)[:2]
        base_rating = sum(r["rating"] for r in top_2) / 2
        runs_used = top_2
        confidence = Confidence.NORMAL

    elif len(valid_in_last_3) == 1:
        single = valid_in_last_3[0]
        if single["distance_match"]:
            base_rating = single["rating"]
            runs_used = [single]
            confidence = Confidence.LOW
            excluded_goings = [r["going"] for r in last_3 if r["excluded"]]
            flag = (
                f"Single valid run only (others excluded: {excluded_goings}). "
                f"Distance match confirmed ({single['distance']}m vs {today_distance}m)."
            )
        else:
            base_rating = single["rating"]
            runs_used = [single]
            confidence = Confidence.LOW
            flag = (
                f"Single valid run only. Distance MISMATCH — "
                f"run was {single['distance']}m, today is {today_distance}m. "
                "Treat with caution."
            )

    else:
        # No valid runs in last 3 — look at 4LS and 5LS
        extended = [r for r in tagged[3:] if not r["excluded"]]
        if extended:
            best = extended[0]  # most recent of the extended valid runs
            base_rating = best["rating"]
            runs_used = [best]
            confidence = Confidence.LOW
            flag = (
                f"No valid runs in last 3 (all excluded). "
                f"Using {best['ls_position']} from extended history."
            )
        else:
            base_rating = None
            runs_used = []
            confidence = Confidence.UNKNOWN
            flag = "Cannot rate — all recent runs on excluded going (Soft/Heavy/Synthetic)."

    # --- Apply apprentice claim boost ---
    jockey = runner.jockey or ""
    claim_kg = detect_apprentice_claim(jockey)
    claim_boost = claim_kg  # 1 kg = 1 rating point

    final_rating: Optional[float] = (base_rating + claim_boost) if base_rating is not None else None

    result = RatingResult(
        horse=runner.name,
        final_rating=round(final_rating, 1) if final_rating is not None else None,
        base_rating=round(base_rating, 1) if base_rating is not None else None,
        claim_applied=claim_kg,
        claim_boost=claim_boost,
        is_apprentice=claim_kg > 0,
        confidence=confidence,
        flag=flag,
        runs_used=[r["ls_position"] for r in runs_used],
        excluded_runs=[
            {"ls": r["ls_position"], "going": r["going"]}
            for r in last_3
            if r["excluded"]
        ],
        audit={
            "ratings_considered": [
                {
                    "ls": r["ls_position"],
                    "rating": r["rating"],
                    "going": r["going"],
                    "excluded": r["excluded"],
                    "distance": r["distance"],
                    "used": r in runs_used,
                }
                for r in tagged[:5]
            ]
        },
    )

    _write_audit(runner.name, today_distance, result)
    return result


def _write_audit(horse: str, today_distance: int, result: RatingResult) -> None:
    """Appends a structured audit entry to logs/audit.jsonl."""
    entry = {
        "timestamp": datetime.utcnow().isoformat(),
        "horse": horse,
        "today_distance": today_distance,
        "final_rating": result.final_rating,
        "base_rating": result.base_rating,
        "confidence": result.confidence.value,
        "claim_applied_kg": result.claim_applied,
        "runs_used": result.runs_used,
        "excluded_runs": result.excluded_runs,
        "flag": result.flag,
        "audit": result.audit,
    }
    with open(AUDIT_LOG, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry) + "\n")


def rate_race(card: RaceCard) -> list[RatingResult]:
    """
    Calculates ratings for all runners in a race card.
    Returns list of RatingResult sorted by final_rating descending.
    """
    today_distance = card.race.distance
    results: list[RatingResult] = []

    for runner in card.runners:
        result = calculate_rating(runner, today_distance)
        results.append(result)

    # Sort: rated horses first (descending), unrated last
    results.sort(
        key=lambda r: (r.final_rating is not None, r.final_rating or 0),
        reverse=True,
    )
    return results
