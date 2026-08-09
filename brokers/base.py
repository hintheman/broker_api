"""Shared broker interface + normalized data models.

Every concrete broker (Tradier, TradeStation, E*TRADE, Schwab...) implements
`BrokerClient`, so bots depend on this interface rather than any one broker's
quirks. Methods a given broker can't do raise `NotSupportedError` (check the
`capabilities` first).
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Literal, Optional

import pandas as pd

Environment = Literal["sandbox", "paper", "sim", "live"]
OptionType = Literal["call", "put"]
# Normalized order sides. Brokers map these to their own vocab internally.
OrderSide = Literal["buy", "sell", "buy_to_open", "sell_to_open", "buy_to_close", "sell_to_close"]
OrderKind = Literal["market", "limit", "stop", "stop_limit"]
Duration = Literal["day", "gtc"]


class BrokerError(Exception):
    """Any broker call that failed (transport, auth, or API error)."""


class NotSupportedError(BrokerError):
    """The broker does not support this capability (e.g. futures on Tradier)."""


@dataclass
class Capabilities:
    equities: bool = False
    options: bool = False
    futures: bool = False
    paper: bool = False          # has a sandbox / sim / paper environment
    market_data: bool = False    # can serve quotes/chains
    trading: bool = False        # can place/cancel orders


@dataclass
class Quote:
    symbol: str
    last: Optional[float] = None
    bid: Optional[float] = None
    ask: Optional[float] = None
    volume: Optional[float] = None
    timestamp: Optional[datetime] = None
    raw: dict = field(default_factory=dict, repr=False)


@dataclass
class OptionContract:
    symbol: str                  # broker option symbol (e.g. OCC: SPY260117C00500000)
    underlying: str
    expiration: date
    strike: float
    option_type: OptionType
    bid: Optional[float] = None
    ask: Optional[float] = None
    last: Optional[float] = None
    volume: Optional[int] = None
    open_interest: Optional[int] = None
    delta: Optional[float] = None
    gamma: Optional[float] = None
    implied_volatility: Optional[float] = None
    raw: dict = field(default_factory=dict, repr=False)


@dataclass
class OrderResult:
    id: Optional[str]
    status: Optional[str]
    raw: dict = field(default_factory=dict, repr=False)


@dataclass
class Position:
    symbol: str
    quantity: float
    avg_price: Optional[float] = None
    raw: dict = field(default_factory=dict, repr=False)


@dataclass
class Account:
    account_id: str
    equity: Optional[float] = None
    cash: Optional[float] = None
    buying_power: Optional[float] = None
    raw: dict = field(default_factory=dict, repr=False)


class BrokerClient(ABC):
    """Common surface for all brokers. Concrete classes set `name` and
    `capabilities` and implement whatever they support."""

    name: str = "broker"
    environment: Environment = "sandbox"
    capabilities: Capabilities = Capabilities()

    # ── market data ─────────────────────────────────────────────────────────
    @abstractmethod
    def get_quote(self, symbol: str) -> Optional[Quote]:
        ...

    def get_quotes(self, symbols: list[str]) -> dict[str, Quote]:
        """Default: fan out to get_quote(). Brokers with a batch endpoint
        should override for efficiency."""
        out: dict[str, Quote] = {}
        for s in symbols:
            q = self.get_quote(s)
            if q is not None:
                out[s] = q
        return out

    def get_bars(self, symbol: str, interval: str, bars: int = 300) -> Optional[pd.DataFrame]:
        raise NotSupportedError(f"{self.name} does not implement get_bars")

    def get_option_expirations(self, symbol: str) -> list[date]:
        raise NotSupportedError(f"{self.name} does not implement get_option_expirations")

    def get_option_chain(self, symbol: str, expiration: date) -> list[OptionContract]:
        raise NotSupportedError(f"{self.name} does not implement get_option_chain")

    # ── account / trading ───────────────────────────────────────────────────
    def get_account(self) -> Account:
        raise NotSupportedError(f"{self.name} does not implement get_account")

    def get_positions(self) -> list[Position]:
        raise NotSupportedError(f"{self.name} does not implement get_positions")

    def place_equity_order(
        self,
        symbol: str,
        side: OrderSide,
        quantity: float,
        order_type: OrderKind = "market",
        limit_price: Optional[float] = None,
        stop_price: Optional[float] = None,
        duration: Duration = "day",
    ) -> OrderResult:
        raise NotSupportedError(f"{self.name} does not implement place_equity_order")

    def place_option_order(
        self,
        option_symbol: str,
        side: OrderSide,
        quantity: int,
        order_type: OrderKind = "limit",
        limit_price: Optional[float] = None,
        duration: Duration = "day",
    ) -> OrderResult:
        raise NotSupportedError(f"{self.name} does not implement place_option_order")

    def cancel_order(self, order_id: str) -> bool:
        raise NotSupportedError(f"{self.name} does not implement cancel_order")

    def __repr__(self) -> str:  # pragma: no cover
        return f"<{type(self).__name__} name={self.name} env={self.environment}>"
