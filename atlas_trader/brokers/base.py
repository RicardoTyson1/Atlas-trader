"""Broker interface. The runner only talks to this, so brokers are swappable."""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass

import pandas as pd


@dataclass
class Account:
    balance: float
    equity: float


@dataclass
class Position:
    id: str
    symbol: str
    side: int          # +1 long, -1 short
    qty: float
    entry: float
    stop: float | None = None
    target: float | None = None
    has_stop: bool = True
    opened: pd.Timestamp | None = None
    tag: str | None = None     # "atlas" on positions the bot opened


class Broker(ABC):
    @abstractmethod
    def bars(self, symbol: str, timeframe: str, count: int) -> pd.DataFrame:
        """Most recent COMPLETED bars, canonical format (UTC index, OHLCV)."""

    @abstractmethod
    def account(self) -> Account: ...

    @abstractmethod
    def positions(self) -> list[Position]: ...

    @abstractmethod
    def market_bracket(self, symbol: str, side: int, qty: float, stop: float, target: float) -> str:
        """Market order with broker-side stop-loss and take-profit attached. Returns an id."""

    @abstractmethod
    def close_all(self, symbol: str | None = None) -> None: ...

    @abstractmethod
    def close_position(self, position_id: str) -> None: ...

    def close_partial(self, position_id: str, qty: float) -> None:
        """Close `qty` lots of an open position (the rest stays open with its stop/target)."""
        raise NotImplementedError

    def closed_trade(self, position_id: str) -> dict | None:
        """ONE closed position as the broker filled it: {"side": +1/-1, "qty": lots closed in total,
        "entry": average open price, "exit": quantity-weighted average close price (partials
        included)}. None when the broker cannot tell yet; the runner then falls back to the
        balance change."""
        return None

    def modify_stop(self, position_id: str, stop: float, target: float | None = None) -> bool:
        """Move a position's broker-side stop (and keep its target). True on success.

        Brokers that cannot do this return False, and the original stop stays in place.
        """
        return False

    def quote(self, symbol: str) -> tuple[float, float]:
        """(bid, ask). Default: last 1m close for both."""
        px = self.last_price(symbol)
        return px, px

    def last_price(self, symbol: str, timeframe: str = "1m") -> float:
        return float(self.bars(symbol, timeframe, 1)["close"].iloc[-1])
