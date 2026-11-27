# Product Requirements Document (PRD): PSX Quantitative Strategy Backtester & Tearsheet Generator

## 1. Project Overview
A modular Python application that downloads historical Pakistan Stock Exchange (PSX) market data, simulates a rule-based algorithmic trading strategy, benchmarks its performance against a passive Buy-and-Hold baseline, and exports a publication-ready visual performance tearsheet.

## 2. Target Scope & Assets
- **Exchange:** Pakistan Stock Exchange (PSX)
- **Tickers:** `LUCK` (Lucky Cement) and `OGDC` (Oil & Gas Development Company)
- **Lookback Period:** Last 3 years of daily OHLCV data
- **Initial Capital:** PKR 1,000,000 per backtest run
- **Commission:** 0.20% per trade (reflecting PSX brokerage/regulatory fees)
- **Position Sizing:** 95% of available cash per entry

## 3. Functional Requirements
### 3.1 Data Ingestion (`data_loader.py` or inside `backtest.py`)
- Fetch daily historical OHLCV data using `psxdata.stocks(symbol, start=..., end=...)`.
- Convert the `date` column to a `DatetimeIndex`, sort chronologically ascending, ensure standard numeric `open`, `high`, `low`, `close`, `volume` columns, and drop missing/`NaN` rows before feeding into `bt.feeds.PandasData`.

### 3.2 Trading Strategy Logic (`strategy.py`)
Implement a **Dual Moving Average + RSI Trend-Filter** strategy in `Backtrader`:
- **Indicators:** 20-day SMA (fast), 50-day SMA (slow), 14-day RSI.
- **Entry Rule (Buy):** Not in a position, 20-day SMA crosses above 50-day SMA, AND 14-day RSI is below 70.
- **Exit Rule (Sell):** Currently in a position AND 20-day SMA crosses below 50-day SMA.

### 3.3 Benchmark & Performance Metrics
Compare the **SMA-RSI Strategy** against **Buy-and-Hold** for each ticker and print a formatted terminal table with:
1. Final Portfolio Value (PKR)
2. Total Return (%)
3. Annualized Sharpe Ratio
4. Maximum Drawdown (%)
5. Total Trades & Win Rate (%)

### 3.4 Visual Tearsheet (`output/tearsheet.png`)
Generate a 300 DPI two-panel comparison chart using `matplotlib`:
- **Top Panel:** Equity curves (PKR 1,000,000 growth over time) for Strategy vs. Buy-and-Hold on `LUCK` and `OGDC`. Use distinct colors per ticker, with **solid lines** for the active Strategy and **dashed lines** for Buy-and-Hold.
- **Bottom Panel:** Underwater drawdown plot (%) showing peak-to-trough declines over time.
- Include clear titles, PKR axis formatting with comma separators, legends, gridlines, and a summary metrics callout box.

## 4. Technical Constraints & Repository Structure
- **Runtime:** Debian Linux, Python 3.13 inside `.venv/bin/python`.
- **Files:** `AGENTS.md`, `PRD.md`, `strategy.py`, `backtest.py`, `output/tearsheet.png`, `requirements.txt`, `.gitignore`, `README.md`.

## 5. Acceptance Criteria
1. `.venv/bin/python backtest.py` runs cleanly with exit code `0`.
2. Terminal displays the formatted Strategy vs. Buy-and-Hold table for `LUCK` and `OGDC`.
3. `output/tearsheet.png` is generated and visually clean.
4. `README.md` documents the strategy, setup, actual results table, and embeds `output/tearsheet.png`.
