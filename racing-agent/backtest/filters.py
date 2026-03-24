"""
Filter analysis — find which dimension combinations produce the highest ROI.

Iterates over all combinations of:
  - race_class
  - expected_tempo
  - speedmap_role
  - confidence
  - value_flag
  - state
  - days_since_last_run bucket

and reports the best-performing subsets.
"""
from __future__ import annotations

from dataclasses import dataclass
from itertools import product
from typing import Optional

import pandas as pd

from backtest.simulator import BetRecord, SimulationSummary, summarise

# Minimum number of bets for a filter combo to be reported
MIN_BETS = 5

DAYS_BUCKETS = {
    "<14": (0, 13),
    "14-35": (14, 35),
    "36-60": (36, 60),
    "60+": (61, 9999),
}


def _days_bucket(days: Optional[int]) -> Optional[str]:
    if days is None:
        return None
    for label, (lo, hi) in DAYS_BUCKETS.items():
        if lo <= days <= hi:
            return label
    return "60+"


def bets_to_dataframe(bets: list[BetRecord]) -> pd.DataFrame:
    """Converts bet records to a pandas DataFrame with a days_bucket column."""
    records = []
    for b in bets:
        records.append({
            "race_id": b.race_id,
            "horse": b.horse,
            "recommendation": b.recommendation,
            "starting_price": b.starting_price,
            "finish_position": b.finish_position,
            "confidence": b.confidence,
            "value_flag": b.value_flag or "unknown",
            "race_class": b.race_class or "unknown",
            "expected_tempo": b.expected_tempo or "unknown",
            "speedmap_role": b.speedmap_role or "unknown",
            "state": b.state or "unknown",
            "days_bucket": _days_bucket(b.days_since_last_run),
            "stake": b.stake,
            "return_amount": b.return_amount,
            "profit": b.profit,
            "won": b.won,
        })
    return pd.DataFrame(records)


@dataclass
class FilterResult:
    dimensions: dict
    total_bets: int
    winners: int
    roi_pct: float
    strike_rate_pct: float
    net_profit: float

    def label(self) -> str:
        parts = [f"{k}={v}" for k, v in self.dimensions.items() if v != "ALL"]
        return " + ".join(parts) if parts else "ALL"

    def to_dict(self) -> dict:
        return {
            "filter": self.label(),
            "dimensions": self.dimensions,
            "total_bets": self.total_bets,
            "winners": self.winners,
            "roi_pct": round(self.roi_pct, 1),
            "strike_rate_pct": round(self.strike_rate_pct, 1),
            "net_profit": round(self.net_profit, 2),
        }


def analyse_filters(bets: list[BetRecord], top_n: int = 20) -> list[FilterResult]:
    """
    Analyses all single-dimension filter combos and returns the top N by ROI.
    Only includes combos with MIN_BETS or more bets.
    """
    df = bets_to_dataframe(bets)
    # Only analyse back/each_way bets
    df = df[df["recommendation"].isin(["back", "each_way"])]

    if df.empty:
        return []

    dimensions = ["confidence", "value_flag", "race_class", "expected_tempo",
                  "speedmap_role", "state", "days_bucket"]

    results: list[FilterResult] = []

    # Single-dimension filters
    for dim in dimensions:
        for val in df[dim].dropna().unique():
            subset = df[df[dim] == val]
            if len(subset) < MIN_BETS:
                continue
            total_staked = subset["stake"].sum()
            net = subset["profit"].sum()
            winners = subset["won"].sum()
            roi = (net / total_staked * 100) if total_staked > 0 else 0.0
            strike = (winners / len(subset) * 100) if len(subset) > 0 else 0.0
            results.append(FilterResult(
                dimensions={dim: val},
                total_bets=len(subset),
                winners=int(winners),
                roi_pct=roi,
                strike_rate_pct=strike,
                net_profit=float(net),
            ))

    # Two-dimension cross-filters (most useful combos)
    two_dim_pairs = [
        ("confidence", "value_flag"),
        ("confidence", "expected_tempo"),
        ("speedmap_role", "expected_tempo"),
        ("value_flag", "race_class"),
        ("confidence", "speedmap_role"),
        ("value_flag", "speedmap_role"),
    ]
    for d1, d2 in two_dim_pairs:
        for v1, v2 in product(df[d1].dropna().unique(), df[d2].dropna().unique()):
            subset = df[(df[d1] == v1) & (df[d2] == v2)]
            if len(subset) < MIN_BETS:
                continue
            total_staked = subset["stake"].sum()
            net = subset["profit"].sum()
            winners = subset["won"].sum()
            roi = (net / total_staked * 100) if total_staked > 0 else 0.0
            strike = (winners / len(subset) * 100) if len(subset) > 0 else 0.0
            results.append(FilterResult(
                dimensions={d1: v1, d2: v2},
                total_bets=len(subset),
                winners=int(winners),
                roi_pct=roi,
                strike_rate_pct=strike,
                net_profit=float(net),
            ))

    # Three-dimension — the key profitable combo from the spec
    for tempo, role, conf in product(
        df["expected_tempo"].dropna().unique(),
        df["speedmap_role"].dropna().unique(),
        df["confidence"].dropna().unique(),
    ):
        subset = df[
            (df["expected_tempo"] == tempo) &
            (df["speedmap_role"] == role) &
            (df["confidence"] == conf)
        ]
        if len(subset) < MIN_BETS:
            continue
        total_staked = subset["stake"].sum()
        net = subset["profit"].sum()
        winners = subset["won"].sum()
        roi = (net / total_staked * 100) if total_staked > 0 else 0.0
        strike = (winners / len(subset) * 100) if len(subset) > 0 else 0.0
        results.append(FilterResult(
            dimensions={"expected_tempo": tempo, "speedmap_role": role, "confidence": conf},
            total_bets=len(subset),
            winners=int(winners),
            roi_pct=roi,
            strike_rate_pct=strike,
            net_profit=float(net),
        ))

    results.sort(key=lambda r: r.roi_pct, reverse=True)
    return results[:top_n]
