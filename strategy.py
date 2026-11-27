"""Backtrader strategy: Dual Moving Average crossover with an RSI trend filter.

Entry : flat, SMA(20) crosses above SMA(50), and RSI(14) < 70.
Exit  : long, SMA(20) crosses below SMA(50).

Each entry commits 95% of available cash; commission is configured on the
broker by ``backtest.py``.
"""

from __future__ import annotations

import backtrader as bt


class SmaRsiStrategy(bt.Strategy):
    """SMA(20)/SMA(50) crossover filtered by a 14-period RSI."""

    params = (
        ("fast_period", 20),
        ("slow_period", 50),
        ("rsi_period", 14),
        ("rsi_entry_max", 70.0),
        ("position_pct", 0.95),
    )

    def __init__(self) -> None:
        self.sma_fast = bt.ind.SMA(period=self.p.fast_period)
        self.sma_slow = bt.ind.SMA(period=self.p.slow_period)
        self.rsi = bt.ind.RSI(period=self.p.rsi_period)
        self.crossover = bt.ind.CrossOver(self.sma_fast, self.sma_slow)

        self.order = None
        # Filled on every bar (including indicator warm-up) so the equity
        # curve spans the full data range and starts at initial capital.
        self.equity_curve: list[tuple[object, float]] = []

    def _record_equity(self) -> None:
        self.equity_curve.append(
            (self.datas[0].datetime.datetime(0), float(self.broker.getvalue()))
        )

    def prenext(self) -> None:
        # Indicators are still warming up: track equity, never trade.
        self._record_equity()

    def next(self) -> None:
        self._record_equity()

        if self.order is not None:
            return

        if not self.position:
            if self.crossover[0] > 0 and self.rsi[0] < self.p.rsi_entry_max:
                cash = self.broker.getcash()
                price = self.data.close[0]
                if price <= 0:
                    return
                size = (cash * self.p.position_pct) / price
                if size > 0:
                    self.order = self.buy(size=size)
        else:
            if self.crossover[0] < 0:
                self.order = self.close()

    def notify_order(self, order) -> None:
        if order.status in (order.Submitted, order.Accepted):
            return
        # Completed, canceled, margin-rejected or expired: clear the slot.
        self.order = None
