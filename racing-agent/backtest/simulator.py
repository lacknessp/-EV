"""
Flat-stake bet simulator.

Given a list of bet records (horse, recommendation, SP, finish_position),
simulates a flat $10 stake on every "back" recommendation and tracks P&L.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional


FLAT_STAKE = 10.0  # AUD per bet


@dataclass
class BetRecord:
    race_id: str
    horse: str
    recommendation: str          # "back", "each_way", etc.
    starting_price: Optional[float]
    finish_position: Optional[int]
    adjusted_rating: Optional[float]
    confidence: str              # "normal" / "low" / "unknown"
    value_flag: Optional[str]    # "overlay" / "fair" / "overbacked"
    # Dimension filters
    race_class: Optional[str] = None
    expected_tempo: Optional[str] = None
    speedmap_role: Optional[str] = None
    state: Optional[str] = None
    days_since_last_run: Optional[int] = None
    distance: Optional[int] = None
    # Computed after simulation
    stake: float = FLAT_STAKE
    return_amount: float = 0.0
    profit: float = 0.0
    won: bool = False


def simulate_bet(bet: BetRecord) -> BetRecord:
    """
    Simulates a single flat-stake back bet.
    Fills in return_amount, profit, and won.
    """
    if bet.recommendation not in ("back", "each_way"):
        bet.profit = 0.0
        bet.return_amount = 0.0
        bet.won = False
        return bet

    if bet.finish_position == 1 and bet.starting_price is not None:
        bet.won = True
        bet.return_amount = bet.stake * bet.starting_price
        bet.profit = bet.return_amount - bet.stake
    else:
        bet.won = False
        bet.return_amount = 0.0
        bet.profit = -bet.stake

    return bet


def simulate_all(bets: list[BetRecord]) -> list[BetRecord]:
    """Simulates all bets in place. Modifies and returns the list."""
    return [simulate_bet(b) for b in bets]


@dataclass
class SimulationSummary:
    total_bets: int = 0
    winners: int = 0
    total_staked: float = 0.0
    total_returned: float = 0.0
    net_profit: float = 0.0
    roi_pct: float = 0.0
    strike_rate_pct: float = 0.0

    def to_dict(self) -> dict:
        return {
            "total_bets": self.total_bets,
            "winners": self.winners,
            "total_staked": round(self.total_staked, 2),
            "total_returned": round(self.total_returned, 2),
            "net_profit": round(self.net_profit, 2),
            "roi_pct": round(self.roi_pct, 2),
            "strike_rate_pct": round(self.strike_rate_pct, 2),
        }


def summarise(bets: list[BetRecord]) -> SimulationSummary:
    """Computes aggregate P&L from a list of simulated bets."""
    active = [b for b in bets if b.recommendation in ("back", "each_way")]
    if not active:
        return SimulationSummary()

    total_staked = sum(b.stake for b in active)
    total_returned = sum(b.return_amount for b in active)
    net_profit = total_returned - total_staked
    winners = sum(1 for b in active if b.won)

    return SimulationSummary(
        total_bets=len(active),
        winners=winners,
        total_staked=total_staked,
        total_returned=total_returned,
        net_profit=net_profit,
        roi_pct=(net_profit / total_staked * 100) if total_staked > 0 else 0.0,
        strike_rate_pct=(winners / len(active) * 100) if active else 0.0,
    )
