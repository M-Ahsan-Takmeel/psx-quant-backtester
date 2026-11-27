"""PSX quantitative strategy backtester and tearsheet generator.

Downloads daily OHLCV data for LUCK and OGDC from psxdata, runs the
SMA(20/50) + RSI(14) strategy from ``strategy.py`` in Backtrader, benchmarks
it against a passive Buy-and-Hold portfolio, prints a comparison table and
saves a two-panel tearsheet to ``output/tearsheet.png``.

Usage:
    .venv/bin/python backtest.py
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from pathlib import Path

import matplotlib

matplotlib.use("Agg")

import backtrader as bt
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import psxdata
from matplotlib.ticker import FuncFormatter

from strategy import SmaRsiStrategy

INITIAL_CAPITAL = 1_000_000.0
COMMISSION = 0.002  # 0.20% per trade
POSITION_PCT = 0.95
TICKERS = ("LUCK", "OGDC")
LOOKBACK_YEARS = 3
TRADING_DAYS = 252
BASE_DIR = Path(__file__).resolve().parent
OUTPUT_PATH = BASE_DIR / "output" / "tearsheet.png"
COLORS = {"LUCK": "#1f77b4", "OGDC": "#e66101"}

# Corporate actions: ticker -> [(ex-date, split ratio)]. psxdata returns raw,
# unadjusted prices, so every bar strictly before the ex-date is restated by
# dividing OHLC by the ratio and multiplying volume by the ratio.
SPLIT_ADJUSTMENTS: dict[str, list[tuple[str, float]]] = {
    # 5-for-1 split; LUCK resumed trading at one fifth of its prior price.
    "LUCK": [("2025-04-28", 5.0)],
}
PRICE_COLUMNS = ("open", "high", "low", "close")


@dataclass
class Performance:
    ticker: str
    label: str
    equity: pd.Series
    final_value: float
    total_return: float
    sharpe: float
    max_drawdown: float
    total_trades: int
    win_rate: float | None
    is_benchmark: bool = False


# ---------------------------------------------------------------------------
# Data
# ---------------------------------------------------------------------------
def load_price_data(ticker: str, start: date, end: date) -> pd.DataFrame:
    """Fetch and clean daily OHLCV data, returning a sorted DatetimeIndex frame."""
    raw = psxdata.stocks(ticker, start=start, end=end)
    if raw is None or raw.empty:
        raise RuntimeError(f"No price data returned for {ticker} ({start} to {end}).")

    df = raw.copy()
    df["date"] = pd.to_datetime(df["date"], errors="coerce")
    df = df.dropna(subset=["date"]).sort_values("date")
    df = df.drop_duplicates(subset="date", keep="last").set_index("date")

    columns = ["open", "high", "low", "close", "volume"]
    for column in columns:
        df[column] = pd.to_numeric(df[column], errors="coerce")
    df = df[columns].dropna()
    df = df[df["close"] > 0]
    df = df.sort_index()
    df = apply_split_adjustments(df, ticker)
    df[columns] = df[columns].astype(float)

    if df.empty:
        raise RuntimeError(f"No valid rows left for {ticker} after cleaning.")
    return df


def apply_split_adjustments(df: pd.DataFrame, ticker: str) -> pd.DataFrame:
    """Restate pre-split bars so the price series is continuous.

    For each split, every row with an index strictly before the ex-date has its
    OHLC divided by the ratio and its volume multiplied by the ratio. Prices are
    unchanged from the ex-date onward.
    """
    splits = SPLIT_ADJUSTMENTS.get(ticker)
    if not splits:
        return df

    adjusted = df.copy()
    for ex_date, ratio in splits:
        mask = adjusted.index < pd.Timestamp(ex_date)
        if not mask.any():
            continue
        adjusted.loc[mask, list(PRICE_COLUMNS)] = (
            adjusted.loc[mask, list(PRICE_COLUMNS)] / ratio
        )
        adjusted.loc[mask, "volume"] = adjusted.loc[mask, "volume"] * ratio
        print(f"  {ticker}: applied {ratio:g}-for-1 split adjustment before {ex_date}")
    return adjusted


# ---------------------------------------------------------------------------
# Backtests
# ---------------------------------------------------------------------------
def _equity_stats(equity: pd.Series) -> dict[str, float]:
    equity = equity.astype(float).dropna()
    if equity.empty:
        raise RuntimeError("Empty equity curve.")

    final_value = float(equity.iloc[-1])
    total_return = (final_value / INITIAL_CAPITAL - 1.0) * 100.0

    daily_returns = equity.pct_change(fill_method=None)
    daily_returns = daily_returns.replace([np.inf, -np.inf], np.nan).dropna()
    if len(daily_returns) > 1 and daily_returns.std(ddof=1) > 0:
        sharpe = float(
            daily_returns.mean() / daily_returns.std(ddof=1) * np.sqrt(TRADING_DAYS)
        )
    else:
        sharpe = 0.0

    drawdown = equity / equity.cummax() - 1.0
    max_drawdown = float(drawdown.min() * 100.0)

    return {
        "final_value": final_value,
        "total_return": total_return,
        "sharpe": sharpe,
        "max_drawdown": max_drawdown,
    }


def run_strategy_backtest(ticker: str, df: pd.DataFrame) -> Performance:
    cerebro = bt.Cerebro(stdstats=False)
    cerebro.adddata(bt.feeds.PandasData(dataname=df))
    cerebro.addstrategy(SmaRsiStrategy)
    cerebro.broker.setcash(INITIAL_CAPITAL)
    cerebro.broker.setcommission(
        commission=COMMISSION, stocklike=True, percabs=True
    )
    cerebro.addanalyzer(bt.analyzers.TradeAnalyzer, _name="trades")

    strategy = cerebro.run()[0]

    dates = pd.to_datetime([stamp for stamp, _ in strategy.equity_curve])
    values = [value for _, value in strategy.equity_curve]
    equity = pd.Series(values, index=dates, name=f"{ticker}_strategy")
    equity = equity[~equity.index.duplicated(keep="last")].sort_index()

    trade_info = strategy.analyzers.trades.get_analysis()
    total_closed = int(trade_info.get("total", {}).get("closed", 0) or 0)
    wins = int(trade_info.get("won", {}).get("total", 0) or 0)
    win_rate = (wins / total_closed * 100.0) if total_closed else None

    stats = _equity_stats(equity)
    return Performance(
        ticker=ticker,
        label=f"{ticker} SMA-RSI",
        equity=equity,
        total_trades=total_closed,
        win_rate=win_rate,
        **stats,
    )


def run_buy_and_hold(ticker: str, df: pd.DataFrame) -> Performance:
    """Passive baseline: invest 95% of initial cash at the first close and hold.

    Uses the same initial capital, sizing and commission as the strategy so the
    comparison is like-for-like. The single position is never closed, hence
    total_trades is 1 and the win rate is undefined.
    """
    entry_price = float(df["close"].iloc[0])
    shares = (INITIAL_CAPITAL * POSITION_PCT) / entry_price
    invested = shares * entry_price * (1.0 + COMMISSION)
    cash_left = INITIAL_CAPITAL - invested
    equity = cash_left + shares * df["close"].astype(float)
    equity.name = f"{ticker}_buy_hold"

    stats = _equity_stats(equity)
    return Performance(
        ticker=ticker,
        label=f"{ticker} Buy & Hold",
        equity=equity,
        total_trades=1,
        win_rate=None,
        is_benchmark=True,
        **stats,
    )


# ---------------------------------------------------------------------------
# Reporting
# ---------------------------------------------------------------------------
def print_metrics_table(results: dict[str, dict[str, Performance]]) -> None:
    columns = [
        ("LUCK Strategy", results["LUCK"]["strategy"]),
        ("LUCK Buy & Hold", results["LUCK"]["benchmark"]),
        ("OGDC Strategy", results["OGDC"]["strategy"]),
        ("OGDC Buy & Hold", results["OGDC"]["benchmark"]),
    ]

    rows = [
        ("Final Portfolio Value (PKR)", lambda p: f"{p.final_value:,.2f}"),
        ("Total Return (%)", lambda p: f"{p.total_return:+.2f}"),
        ("Annualized Sharpe Ratio", lambda p: f"{p.sharpe:.2f}"),
        ("Maximum Drawdown (%)", lambda p: f"{p.max_drawdown:.2f}"),
        (
            "Total Trades",
            lambda p: "1 (open)" if p.is_benchmark else f"{p.total_trades}",
        ),
        (
            "Win Rate (%)",
            lambda p: "n/a" if p.win_rate is None else f"{p.win_rate:.1f}",
        ),
    ]

    width = 20
    print()
    print("=" * (38 + width * len(columns)))
    print(f"{'Metric':<38}" + "".join(f"{name:>{width}}" for name, _ in columns))
    print("-" * (38 + width * len(columns)))
    for name, formatter in rows:
        print(f"{name:<38}" + "".join(f"{formatter(p):>{width}}" for _, p in columns))
    print("=" * (38 + width * len(columns)))
    print(
        "Notes: values in PKR; returns and Sharpe are based on daily equity; "
        "commission 0.20%/trade; buy & hold invests 95% at the first close."
    )
    print()


def _drawdown(equity: pd.Series) -> pd.Series:
    return (equity / equity.cummax() - 1.0) * 100.0


def plot_tearsheet(
    results: dict[str, dict[str, Performance]], start: date, end: date
) -> None:
    fig, (ax_eq, ax_dd) = plt.subplots(
        2,
        1,
        figsize=(16, 11),
        sharex=True,
        gridspec_kw={"height_ratios": [2.2, 1.0]},
    )

    for ticker in TICKERS:
        color = COLORS[ticker]
        strategy = results[ticker]["strategy"]
        benchmark = results[ticker]["benchmark"]

        ax_eq.plot(
            strategy.equity.index,
            strategy.equity.values,
            color=color,
            linewidth=2.2,
            label=f"{ticker} — SMA-RSI Strategy",
            zorder=3,
        )
        ax_eq.plot(
            benchmark.equity.index,
            benchmark.equity.values,
            color=color,
            linewidth=1.6,
            linestyle="--",
            alpha=0.85,
            label=f"{ticker} — Buy & Hold",
            zorder=2,
        )

        dd_strategy = _drawdown(strategy.equity)
        dd_benchmark = _drawdown(benchmark.equity)
        ax_dd.fill_between(
            dd_strategy.index, dd_strategy.values, 0.0, color=color, alpha=0.10
        )
        ax_dd.plot(
            dd_strategy.index,
            dd_strategy.values,
            color=color,
            linewidth=1.8,
            label=f"{ticker} — Strategy",
        )
        ax_dd.plot(
            dd_benchmark.index,
            dd_benchmark.values,
            color=color,
            linewidth=1.3,
            linestyle="--",
            alpha=0.85,
            label=f"{ticker} — Buy & Hold",
        )

    ax_eq.set_title(
        "Equity Curves — PKR 1,000,000 Initial Capital",
        fontsize=14,
        fontweight="bold",
        pad=36,
    )
    ax_eq.set_ylabel("Portfolio Value (PKR)", fontsize=11)
    ax_eq.yaxis.set_major_formatter(
        FuncFormatter(lambda value, _: f"PKR {value:,.0f}")
    )
    ax_eq.legend(
        loc="lower left",
        bbox_to_anchor=(0.0, 1.01),
        ncol=4,
        frameon=False,
        fontsize=9.5,
    )

    ax_dd.set_title(
        "Underwater Drawdown — Peak-to-Trough Decline (%)",
        fontsize=14,
        fontweight="bold",
    )
    ax_dd.set_ylabel("Drawdown (%)", fontsize=11)
    ax_dd.set_xlabel("Date", fontsize=11)
    ax_dd.yaxis.set_major_formatter(FuncFormatter(lambda value, _: f"{value:.0f}%"))
    ax_dd.axhline(0.0, color="#666666", linewidth=1.0)
    ax_dd.legend(loc="lower left", ncol=2, fontsize=8.5, framealpha=0.9)

    for ax in (ax_eq, ax_dd):
        ax.grid(True, which="major", linestyle=":", linewidth=0.7, alpha=0.6)
        ax.set_axisbelow(True)
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)
        ax.margins(x=0.01)

    ax_dd.set_xlim(results[TICKERS[0]]["strategy"].equity.index.min(), end)
    locator = mdates.AutoDateLocator(minticks=5, maxticks=9)
    ax_dd.xaxis.set_major_locator(locator)
    ax_dd.xaxis.set_major_formatter(mdates.ConciseDateFormatter(locator))

    summary_lines = ["SUMMARY"]
    for ticker in TICKERS:
        strategy = results[ticker]["strategy"]
        benchmark = results[ticker]["benchmark"]
        trades = (
            f"{strategy.total_trades} trades"
            if strategy.win_rate is None
            else f"{strategy.total_trades} trades ({strategy.win_rate:.0f}% win)"
        )
        summary_lines.append(
            f"{ticker} SMA-RSI : {strategy.total_return:+7.1f}% | "
            f"Sharpe {strategy.sharpe:4.2f} | MDD {strategy.max_drawdown:6.1f}% | {trades}"
        )
        summary_lines.append(
            f"{ticker} Buy&Hold: {benchmark.total_return:+7.1f}% | "
            f"Sharpe {benchmark.sharpe:4.2f} | MDD {benchmark.max_drawdown:6.1f}% | 1 open"
        )
    ax_eq.text(
        0.012,
        0.97,
        "\n".join(summary_lines),
        transform=ax_eq.transAxes,
        va="top",
        ha="left",
        fontsize=8.5,
        family="monospace",
        zorder=10,
        bbox=dict(
            boxstyle="round,pad=0.5",
            facecolor="white",
            edgecolor="#999999",
            alpha=0.92,
        ),
    )

    fig.suptitle(
        "PSX SMA(20/50) + RSI(14) Strategy vs Buy & Hold",
        fontsize=19,
        fontweight="bold",
        y=0.985,
    )
    fig.text(
        0.5,
        0.951,
        f"LUCK & OGDC · {start:%d %b %Y} to {end:%d %b %Y} · "
        f"PKR 1,000,000 initial capital · 0.20% commission",
        ha="center",
        fontsize=10,
        color="#555555",
    )
    fig.subplots_adjust(top=0.885, bottom=0.075, left=0.075, right=0.975, hspace=0.20)

    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(OUTPUT_PATH, dpi=300, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    print(f"Saved 300 DPI tearsheet -> {OUTPUT_PATH.relative_to(BASE_DIR)}")


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------
def main() -> None:
    end = date.today()
    start = (pd.Timestamp(end) - pd.DateOffset(years=LOOKBACK_YEARS)).date()

    print("PSX Quantitative Strategy Backtester")
    print(
        f"Period: {start} to {end} | Initial capital: PKR {INITIAL_CAPITAL:,.0f} | "
        f"Commission: {COMMISSION * 100:.2f}% | Position size: {POSITION_PCT:.0%}"
    )
    print("\nLoading data...")

    data: dict[str, pd.DataFrame] = {}
    for ticker in TICKERS:
        frame = load_price_data(ticker, start, end)
        data[ticker] = frame
        print(
            f"  {ticker}: {len(frame)} bars "
            f"({frame.index.min():%Y-%m-%d} to {frame.index.max():%Y-%m-%d})"
        )

    print("\nRunning backtests...")
    results: dict[str, dict[str, Performance]] = {}
    for ticker in TICKERS:
        strategy = run_strategy_backtest(ticker, data[ticker])
        benchmark = run_buy_and_hold(ticker, data[ticker])
        results[ticker] = {"strategy": strategy, "benchmark": benchmark}
        print(
            f"  {ticker}: strategy final PKR {strategy.final_value:,.2f} "
            f"({strategy.total_trades} closed trades) | "
            f"buy & hold final PKR {benchmark.final_value:,.2f}"
        )

    print_metrics_table(results)
    plot_tearsheet(results, data[TICKERS[0]].index.min().date(), end)


if __name__ == "__main__":
    main()
