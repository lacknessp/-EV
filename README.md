# AFL +EV Betting Scanner

Scans AFL betting markets for **positive expected value (+EV)** bets by comparing soft Australian bookmaker odds against devigged sharp book prices (Pinnacle / Betfair Exchange).

## How it works

1. Fetches live AFL odds from [The Odds API](https://the-odds-api.com)
2. Identifies the sharpest available bookmaker (Pinnacle → Betfair Exchange → consensus)
3. Removes the vig to get **true implied probabilities**
4. Compares every soft Aussie bookmaker's price against those true probs
5. Flags any bet where `EV% = (true_prob × decimal_odds − 1) × 100 ≥ threshold`
6. Sizes bets using **fractional Kelly criterion**
7. Prints results to console and optionally sends to **Telegram**

## Markets covered

| Type | Markets |
|------|---------|
| Game | Match winner (H2H), Line betting, Totals |
| Player props | Disposals, Goals, Marks, Tackles, Kicks, Handballs |

## Bookmakers scanned

**Sharp reference:** Pinnacle, Betfair Exchange AU

**Soft (where we find edge):** Sportsbet, TAB, Ladbrokes, PointsBet, Neds, BlueBet, TopSport, Unibet, Betr, BetRight, PalmerBet, Bet365

## Setup

```bash
# 1. Clone and install dependencies
pip install -r requirements.txt

# 2. Get a free API key from https://the-odds-api.com (500 req/month free)
cp .env.example .env
# Edit .env and set THE_ODDS_API_KEY=your_key_here

# 3. Run the scanner
python main.py
```

## Usage

```bash
python main.py                   # Full scan (game markets + player props)
python main.py --no-props        # Skip props (saves API credits)
python main.py --min-ev 5        # Only show picks with EV > 5%
python main.py --bankroll 2000   # Set bankroll for Kelly sizing
python main.py --kelly 0.5       # Use half Kelly staking
```

## Telegram setup (optional)

1. Message [@BotFather](https://t.me/BotFather) on Telegram → `/newbot`
2. Copy the bot token into `.env` as `TELEGRAM_BOT_TOKEN`
3. Start a chat with your bot, then visit:
   `https://api.telegram.org/bot<TOKEN>/getUpdates`
4. Copy the `chat.id` value into `.env` as `TELEGRAM_CHAT_ID`

Picks will be sent automatically each time you run the script.

## API usage

The free tier gives **500 requests/month**. Usage per run:
- Game markets only (`--no-props`): **1 request**
- With player props: **1 + N requests** (one per game, typically 8–9 games/round)

Tip: Run once per day during the season to preserve credits.

## EV & Kelly explained

- **EV%**: How much you expect to profit per dollar bet on average. A +5% EV bet on $100 expects to return $105.
- **Quarter Kelly**: The recommended staking plan. Mathematically optimal Kelly is theoretically sound but produces very large bets — quarter Kelly gives ~75% of the growth rate with much lower variance.

## Disclaimer

Sports betting involves financial risk. Past +EV does not guarantee future profits in the short term. Bet responsibly and only with money you can afford to lose. This tool is for informational and research purposes.
