# PSX Quantitative Strategy Backtester

A modular Python backtester that downloads historical Pakistan Stock Exchange
(PSX) daily data, runs a rule-based **Dual Moving Average + RSI Trend-Filter**
strategy in [Backtrader](https://www.backtrader.com/), compares it with a
passive Buy-and-Hold portfolio, and exports a publication-ready tearsheet.

**Assets:** LUCK (Lucky Cement) and OGDC (Oil & Gas Development Company)
**Lookback:** trailing 3 years of daily OHLCV data
**Initial capital:** PKR 1,000,000 per run
**Commission:** 0.20% per trade

## Strategy rules

| Rule | Condition |
| --- | --- |
| Fast trend | 20-day simple moving average (SMA) |
| Slow trend | 50-day simple moving average (SMA) |
| Momentum filter | 14-day Relative Strength Index (RSI) |
| **Buy** | Flat, SMA(20) crosses above SMA(50), and RSI(14) < 70 |
| **Sell** | Long, SMA(20) crosses below SMA(50) |

Signals are evaluated on the daily close and market orders execute at the next
bar's open. Each entry commits 95% of available cash; the broker deducts 0.20%
commission on both entries and exits. Fractional shares are allowed so sizing
is exact (no lot rounding).

## Project structure

```
strategy.py            Backtrader strategy (SMA 20/50 + RSI 14 entry filter)
backtest.py            Data loading, execution, benchmark, metrics, plotting
output/tearsheet.png   Generated 300 DPI two-panel performance chart
requirements.txt       Pinned Python dependencies
```

Data is loaded with `psxdata.stocks(symbol, start=..., end=...)`, the `date`
column is converted to a sorted `DatetimeIndex`, split adjustments are applied,
and missing/NaN rows are dropped before the DataFrame is passed to
`bt.feeds.PandasData`.

### Data cleaning highlight: corporate-action (split) adjustment

`psxdata` returns **unadjusted** prices, so a stock split appears as a huge
one-day price crash and corrupts every downstream metric. LUCK executed a
**5-for-1 split effective 2025-04-28**, resuming trading at one fifth of its
prior price; left unadjusted, it produced a spurious -81.85% Buy-and-Hold
drawdown.

`backtest.py` therefore declares corporate actions in a `SPLIT_ADJUSTMENTS`
table (`ticker -> [(ex-date, ratio)]`) and restates every bar strictly before the
ex-date: OHLC are divided by the ratio and volume is multiplied by the ratio.
The raw series and the adjusted series are identical from the ex-date onward,
keeping returns continuous across the split:

```python
SPLIT_ADJUSTMENTS = {
    "LUCK": [("2025-04-28", 5.0)],  # 5-for-1 split
}
```

Adding another corporate action is a one-line entry in that table.

## Setup

Requires Python 3.13 and a Debian/Linux shell.

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

## Run

```bash
.venv/bin/python backtest.py
```

The script prints the comparison table and writes `output/tearsheet.png`.

## Methodology and assumptions

- **Benchmark:** Buy-and-Hold invests 95% of initial capital at the first
  available close and holds to the end, using the same 0.20% commission for a
  like-for-like comparison. It is one open position, so its win rate is not
  defined.
- **Metrics:** Total return uses initial capital as the base. The annualized
  Sharpe ratio is `mean(daily return) / std(daily return) × √252` (0% risk-free
  rate). Maximum drawdown is the deepest peak-to-trough decline of the daily
  equity curve. Trade count and win rate use closed trades from Backtrader's
  `TradeAnalyzer`; an open position at the end is not counted as a closed
  trade.
- **Corporate actions:** split-adjusted as described above. Cash dividends are
  not included in either the strategy or the benchmark.
- **No slippage or taxes** are modeled. Results are sensitive to the data
  snapshot and the rolling three-year window.

## Results

Actual output from a run covering **27 Nov 2023 to 27 Nov 2026**:

| Metric | LUCK Strategy | LUCK Buy & Hold | OGDC Strategy | OGDC Buy & Hold |
| --- | ---: | ---: | ---: | ---: |
| Final Portfolio Value (PKR) | 2,521,840.72 | 2,804,239.91 | 1,453,393.91 | 2,760,311.07 |
| Total Return (%) | +152.18% | +180.42% | +45.34% | +176.03% |
| Annualized Sharpe Ratio | 1.34 | 1.19 | 0.65 | 1.15 |
| Maximum Drawdown (%) | -19.24% | -32.65% | -28.43% | -29.58% |
| Total Trades | 4 | 1 (open) | 9 | 1 (open) |
| Win Rate (%) | 100.0% | n/a | 33.3% | n/a |

## Tearsheet

![PSX strategy vs Buy-and-Hold tearsheet](output/tearsheet.png)

The top panel shows equity curves in PKR (solid = active strategy, dashed =
Buy-and-Hold, with a distinct color per ticker). The bottom panel shows the
underwater drawdowns for the same four series.
