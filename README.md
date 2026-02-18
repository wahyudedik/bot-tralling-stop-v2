# Professional MetaTrader Web AI Bot

This is a modular, AI-powered trading bot for MetaTrader Web Terminal.
It uses Selenium for automation and a local SQLite database for "Brain" storage (Machine Learning).

## Architecture

The project is structured professionally:

- `main.py`: Entry point. Run this to start the bot.
- `mt_webtrader.py`: Main Controller class. Handles Selenium automation and orchestrates modules.
- `modules/`:
  - `database.py`: Handles SQLite, logging, and data persistence.
  - `indicators.py`: Feature Engineering (RSI, EMA, ATR, Volatility).
  - `risk.py`: Risk Management (Drawdown, Daily Limits, Adaptive Position Sizing).
  - `strategy.py`: AI Logic (Pattern Matching, Batch Learning, Trend Analysis).

## Features

- **Hybrid AI**: Combines Rule-based Risk Management with ML-based Signal Prediction.
- **Batch Learning**: Updates strategy weights every 50 cycles to adapt to market conditions.
- **Circuit Breaker**: Pauses trading during sudden volatility spikes (e.g., News).
- **Persistent Memory**: Remembers which patterns work best using `bot_learning.db`.
- **Adaptive Risk**: Automatically adjusts lot sizes and targets based on Win Rate and Balance.
- **Safety First**: Checks for Max Drawdown, Daily Loss Limits, and Low Balance.

## Setup

1. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```

2. Configure `.env` file (create one if not exists):
   ```ini
   CHROME_PROFILE_PATH=./chrome_profile
   HEADLESS=false
   MT_SYMBOL=XAUUSD
   MT_VOLUME=0.01
   MT_DAILY_TARGET=10.0
   MT_MAX_POSITIONS=3
   MT_SIDE=auto
   # Optional Auto-Login
   # MT_LOGIN=123456
   # MT_PASSWORD=secret
   # MT_SERVER=MetaQuotes-Demo
   ```

3. Run the System (Bot + Dashboard):
   Double-click `start_bot.bat` or run:
   ```bash
   start_bot.bat
   ```
   This will open two windows:
   - **AI Bot Core**: The main trading engine (Do not close this).
   - **Live Dashboard**: Real-time performance monitor.

   Alternatively, run manually:
   ```bash
   python main.py      # Terminal 1 
   python dashboard.py # Terminal 2
   ```

## Learning

The bot stores learned patterns in `bot_learning.db`.
To view insights, check the `ml_performance_report.md` which is generated periodically.
