"""
Unit tests for the rating engine.

Tests use in-memory RaceCard objects to verify the exact rating formula
without needing Form King credentials.
"""
from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from scraper.parser import (
    Confidence,
    FormHistoryRow,
    LSColour,
    LSRatingEntry,
    LSRatings,
    Meeting,
    Race,
    RaceCard,
    Runner,
)
from engine.rating import calculate_rating


def _make_runner(
    name: str,
    ls_values: list[float | None],
    tc_codes: list[str],
    distances: list[int],
    jockey: str = "B Button",
) -> Runner:
    """Helper to build a Runner with form history."""
    ls_entries: dict = {}
    for i, v in enumerate(ls_values[:5]):
        ls_entries[f"{i + 1}ls"] = LSRatingEntry(value=v, colour=LSColour.GREEN if v and v > 70 else LSColour.RED)

    ls_ratings = LSRatings(**ls_entries)

    form_history = []
    for i, (tc, dist) in enumerate(zip(tc_codes, distances)):
        form_history.append(FormHistoryRow(
            ls_position=i + 1,
            date=date(2026, 1, 1),
            track="TEST",
            distance=dist,
            track_condition_code=tc,
        ))

    return Runner(
        number=1,
        name=name,
        jockey=jockey,
        ls_ratings=ls_ratings,
        form_history=form_history,
    )


def test_normal_confidence_two_valid():
    """2+ valid runs in last 3 → average of top 2."""
    runner = _make_runner(
        "Horse A",
        ls_values=[75.0, 80.0, 70.0, 60.0, 65.0],
        tc_codes=["Good4", "Good4", "Good4", "Good4", "Good4"],
        distances=[1200, 1200, 1200, 1200, 1200],
    )
    result = calculate_rating(runner, today_distance=1200)
    # Top 2 of [75, 80, 70] = [80, 75] → avg = 77.5
    assert result.confidence == Confidence.NORMAL
    assert result.base_rating == 77.5
    assert result.final_rating == 77.5
    assert result.flag is None


def test_excluded_soft_condition():
    """Soft conditions are excluded; only 1 valid in last 3."""
    runner = _make_runner(
        "Horse B",
        ls_values=[75.0, 80.0, 70.0, None, None],
        tc_codes=["Soft6", "Soft7", "Good4", "Good4", "Good4"],
        distances=[1200, 1200, 1200, 1200, 1200],
    )
    result = calculate_rating(runner, today_distance=1200)
    assert result.confidence == Confidence.LOW
    assert result.base_rating == 70.0
    assert "Single valid run only" in (result.flag or "")
    assert "Distance match confirmed" in (result.flag or "")


def test_single_valid_distance_mismatch():
    """Single valid run but distance doesn't match today."""
    runner = _make_runner(
        "Horse C",
        ls_values=[75.0, 80.0, 70.0, None, None],
        tc_codes=["Heavy9", "Heavy8", "Good4", "Good4", "Good4"],
        distances=[2000, 2000, 2000, 2000, 2000],
    )
    result = calculate_rating(runner, today_distance=1200)
    assert result.confidence == Confidence.LOW
    assert "MISMATCH" in (result.flag or "")


def test_no_valid_last3_uses_extended():
    """All last 3 excluded → uses 4LS."""
    runner = _make_runner(
        "Horse D",
        ls_values=[75.0, 80.0, 70.0, 65.0, 60.0],
        tc_codes=["Soft5", "Heavy8", "Synthetic", "Good4", "Good4"],
        distances=[1200, 1200, 1200, 1200, 1200],
    )
    result = calculate_rating(runner, today_distance=1200)
    assert result.confidence == Confidence.LOW
    assert result.base_rating == 65.0
    assert "extended history" in (result.flag or "")


def test_all_excluded_unknown():
    """All 5 runs excluded → rating is None, confidence unknown."""
    runner = _make_runner(
        "Horse E",
        ls_values=[75.0, 80.0, 70.0, 65.0, 60.0],
        tc_codes=["Soft5", "Heavy8", "Synthetic", "Heavy9", "Soft6"],
        distances=[1200, 1200, 1200, 1200, 1200],
    )
    result = calculate_rating(runner, today_distance=1200)
    assert result.confidence == Confidence.UNKNOWN
    assert result.final_rating is None


def test_apprentice_boost():
    """Apprentice claim adds kg to rating."""
    runner = _make_runner(
        "Horse F",
        ls_values=[75.0, 80.0, 70.0, 60.0, 65.0],
        tc_codes=["Good4", "Good4", "Good4", "Good4", "Good4"],
        distances=[1200, 1200, 1200, 1200, 1200],
        jockey="J Trainee (a2)",  # 2.0 kg claim
    )
    result = calculate_rating(runner, today_distance=1200)
    # base = 77.5, claim = 2.0 → final = 79.5
    assert result.claim_applied == 2.0
    assert result.is_apprentice is True
    assert result.final_rating == 79.5


def test_distance_tolerance_200m():
    """200m delta (exactly) is within tolerance; 201m is a mismatch."""
    # ls1 Soft5 (excluded), ls2 Soft5 (excluded), ls3 Good4 at 1400m — delta=200 → match
    runner_ok = _make_runner(
        "Horse G",
        ls_values=[75.0, 68.0, 65.0, None, None],
        tc_codes=["Soft5", "Soft5", "Good4", "Good4", "Good4"],
        distances=[1200, 1200, 1400, 1200, 1200],
    )
    result_ok = calculate_rating(runner_ok, today_distance=1200)
    assert result_ok.confidence == Confidence.LOW
    assert "Distance match confirmed" in (result_ok.flag or "")

    # ls3 at 1401m — delta=201 → mismatch
    runner_mismatch = _make_runner(
        "Horse H",
        ls_values=[75.0, 68.0, 65.0, None, None],
        tc_codes=["Soft5", "Soft5", "Good4", "Good4", "Good4"],
        distances=[1200, 1200, 1401, 1200, 1200],
    )
    result_mismatch = calculate_rating(runner_mismatch, today_distance=1200)
    assert "MISMATCH" in (result_mismatch.flag or "")
