"""
Racing agent configuration.

Edit values here or override via environment variables in .env.
"""
from __future__ import annotations

import os
from dotenv import load_dotenv

load_dotenv()

# ---------------------------------------------------------------------------
# Rubric versioning
# ---------------------------------------------------------------------------
# Increment this (create rubric_v2.py) whenever the analysis prompt changes.
# The backtest caches responses per (race_id, rubric_version) — changing this
# forces a full re-analysis of all historical races.
RUBRIC_VERSION = "1.0"

# ---------------------------------------------------------------------------
# State filters
# ---------------------------------------------------------------------------
# Which Australian states to scrape by default.
DEFAULT_STATES = os.getenv("RACING_STATES", "VIC,NSW,QLD,SA").split(",")

# ---------------------------------------------------------------------------
# Betting simulation
# ---------------------------------------------------------------------------
FLAT_STAKE = float(os.getenv("FLAT_STAKE", "10.0"))       # AUD per bet

# ---------------------------------------------------------------------------
# Rating thresholds
# ---------------------------------------------------------------------------
# Minimum market overlay to flag as VALUE (market_price - need_price)
VALUE_OVERLAY_THRESHOLD = float(os.getenv("VALUE_OVERLAY_THRESHOLD", "1.0"))

# ---------------------------------------------------------------------------
# Backtest filter settings
# ---------------------------------------------------------------------------
# Minimum number of bets required before a filter combination is reported
BACKTEST_MIN_BETS = int(os.getenv("BACKTEST_MIN_BETS", "5"))

# ---------------------------------------------------------------------------
# Anthropic / Claude settings
# ---------------------------------------------------------------------------
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "")
CLAUDE_MODEL = os.getenv("CLAUDE_MODEL", "claude-opus-4-6")

# ---------------------------------------------------------------------------
# Form King credentials
# ---------------------------------------------------------------------------
FORMKING_EMAIL = os.getenv("FORMKING_EMAIL", "")
FORMKING_PASSWORD = os.getenv("FORMKING_PASSWORD", "")
