import os
from dotenv import load_dotenv

load_dotenv()

# --- API Keys ---
THE_ODDS_API_KEY = os.getenv("THE_ODDS_API_KEY", "")

# --- Telegram (optional) ---
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "")

# --- EV Settings ---
# Only show bets with EV above this threshold (e.g. 3.0 = 3%)
MIN_EV_PERCENT = float(os.getenv("MIN_EV_PERCENT", "3.0"))

# Maximum kelly fraction to bet (0.25 = quarter kelly, recommended)
KELLY_FRACTION = float(os.getenv("KELLY_FRACTION", "0.25"))

# Your betting bankroll in AUD (used for kelly sizing)
BANKROLL = float(os.getenv("BANKROLL", "1000"))

# --- AFL Config ---
AFL_SPORT_KEY = "aussierules_afl"

# Markets to scan. Options: h2h, spreads, totals
# Player props are fetched separately per event
MAIN_MARKETS = ["h2h", "spreads", "totals"]

# Player prop markets (fetched per-game, costs more API credits)
PLAYER_PROP_MARKETS = [
    "player_disposals",
    "player_goals",
    "player_marks",
    "player_tackles",
    "player_kicks",
    "player_handballs",
]

# Enable player props scan (uses more API requests)
SCAN_PLAYER_PROPS = os.getenv("SCAN_PLAYER_PROPS", "true").lower() == "true"

# --- Bookmaker Config ---
# Sharp books used as the "true probability" reference (devigged)
# Pinnacle is gold standard; Betfair exchange is best Aussie sharp reference
SHARP_BOOKS = ["pinnacle", "betfair_ex_au", "betfair"]

# Soft Aussie books where we look for +EV
SOFT_BOOKS = [
    "tab",
    "sportsbet",
    "ladbrokes_au",
    "pointsbet_au",
    "neds",
    "bluebet",
    "topsport",
    "unibet_au",
    "betr_au",
    "betright",
    "palmerbet",
    "bet365",
    "draftkings",  # fallback
    "williamhill",
]

# Odds API base URL
ODDS_API_BASE = "https://api.the-odds-api.com/v4"

# Region for odds (au = Australia)
ODDS_REGION = "au"
