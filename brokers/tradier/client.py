"""Tradier broker client (equities + options; sandbox paper + live).

Tradier auth is a simple bearer token — no OAuth refresh. Get a production
token from web.tradier.com/user/api and a separate sandbox token + virtual
account from the sandbox dashboard. Put both in `tradier.env` (see
tradier.env.example) and choose which with TRADIER_ENV or `environment=`.

See brokers/tradier/examples/ for runnable quote / option-chain / bars / gamma
samples.
"""
from __future__ import annotations

import logging
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

import pandas as pd

from .. import config
from ..base import (
    Account,
    BrokerClient,
    BrokerError,
    Capabilities,
    Duration,
    OptionContract,
    OrderKind,
    OrderResult,
    OrderSide,
    Position,
    Quote,
)
from ..http import build_session

logger = logging.getLogger(__name__)

SANDBOX_BASE_URL = "https://sandbox.tradier.com/v1"
PRODUCTION_BASE_URL = "https://api.tradier.com/v1"

# normalized interval -> (endpoint, tradier interval)
_HISTORY_INTERVALS = {"1d": "daily", "1wk": "weekly", "1mo": "monthly"}
_TIMESALES_INTERVALS = {"1m": "1min", "5m": "5min", "15m": "15min"}


def _as_list(node) -> list:
    """Tradier returns a single object for one match, a list for many."""
    if node is None:
        return []
    return node if isinstance(node, list) else [node]


def _f(v) -> Optional[float]:
    try:
        return float(v) if v is not None and v != "" else None
    except (TypeError, ValueError):
        return None


def _i(v) -> Optional[int]:
    f = _f(v)
    return int(f) if f is not None else None


class TradierBroker(BrokerClient):
    name = "tradier"
    capabilities = Capabilities(
        equities=True, options=True, futures=False,
        paper=True, market_data=True, trading=True,
    )

    def __init__(self, env_file: str = "tradier.env", environment: Optional[str] = None, timeout: int = 20):
        # env_file is resolved relative to this module's dir (brokers/tradier/)
        config.load_env(env_file, base_dir=Path(__file__).resolve().parent)
        self.environment = (environment or config.get("TRADIER_ENV", "sandbox") or "sandbox").lower()
        self.timeout = timeout
        self.session = build_session()

        if self.environment == "production":
            self.base_url = (config.get("TRADIER_PRODUCTION_BASE_URL") or PRODUCTION_BASE_URL).rstrip("/")
            self.token = config.require("TRADIER_ACCESS_TOKEN")
            self.account_id = config.get("TRADIER_ACCOUNT_ID")
        elif self.environment == "sandbox":
            self.base_url = (config.get("TRADIER_SANDBOX_BASE_URL") or SANDBOX_BASE_URL).rstrip("/")
            self.token = config.require("TRADIER_SANDBOX_TOKEN")
            self.account_id = config.get("TRADIER_SANDBOX_ACCOUNT_ID")
        else:
            raise BrokerError(f"TRADIER_ENV must be 'sandbox' or 'production', got '{self.environment}'")

    # ── low-level ────────────────────────────────────────────────────────────
    def _headers(self) -> dict:
        return {"Authorization": f"Bearer {self.token}", "Accept": "application/json"}

    def _get(self, path: str, params: Optional[dict] = None) -> dict:
        r = self.session.get(f"{self.base_url}{path}", headers=self._headers(), params=params, timeout=self.timeout)
        return self._handle(r, path)

    def _post(self, path: str, data: dict) -> dict:
        # POST is never auto-retried (http.build_session) so orders can't double-submit.
        r = self.session.post(f"{self.base_url}{path}", headers=self._headers(), data=data, timeout=self.timeout)
        return self._handle(r, path)

    def _delete(self, path: str) -> dict:
        r = self.session.delete(f"{self.base_url}{path}", headers=self._headers(), timeout=self.timeout)
        return self._handle(r, path)

    def _handle(self, r, path: str) -> dict:
        if r.status_code == 401:
            raise BrokerError(f"Tradier 401 unauthorized on {path} — check token/environment ({self.environment})")
        if r.status_code >= 400:
            raise BrokerError(f"Tradier {r.status_code} on {path}: {r.text[:300]}")
        try:
            return r.json() or {}
        except ValueError:
            raise BrokerError(f"Tradier returned non-JSON on {path}: {r.text[:200]}")

    def _require_account(self) -> str:
        if not self.account_id:
            key = "TRADIER_ACCOUNT_ID" if self.environment == "production" else "TRADIER_SANDBOX_ACCOUNT_ID"
            raise BrokerError(f"No account id for {self.environment}. Set {key} in tradier.env")
        return self.account_id

    # ── market data: quotes ───────────────────────────────────────────────────
    def _to_quote(self, q: dict) -> Quote:
        ts = None
        if q.get("trade_date"):
            try:
                ts = datetime.fromtimestamp(int(q["trade_date"]) / 1000, tz=timezone.utc)
            except (TypeError, ValueError, OverflowError):
                ts = None
        return Quote(
            symbol=q.get("symbol", ""), last=_f(q.get("last")), bid=_f(q.get("bid")),
            ask=_f(q.get("ask")), volume=_f(q.get("volume")), timestamp=ts, raw=q,
        )

    def get_quote(self, symbol: str) -> Optional[Quote]:
        return self.get_quotes([symbol]).get(symbol)

    def get_quotes(self, symbols: list[str]) -> dict[str, Quote]:
        if not symbols:
            return {}
        data = self._get("/markets/quotes", params={"symbols": ",".join(symbols)})
        out: dict[str, Quote] = {}
        for q in _as_list(data.get("quotes", {}).get("quote")):
            quote = self._to_quote(q)
            if quote.symbol:
                out[quote.symbol] = quote
        return out

    # ── market data: bars / price history ─────────────────────────────────────
    def get_bars(self, symbol: str, interval: str, bars: int = 300) -> Optional[pd.DataFrame]:
        """OHLCV DataFrame indexed by UTC datetime. Uses /markets/history for
        daily+ intervals and /markets/timesales for intraday."""
        now = datetime.now(timezone.utc)
        if interval in _HISTORY_INTERVALS:
            start = (now - timedelta(days=max(bars * 2, 10))).date().isoformat()
            data = self._get("/markets/history", params={
                "symbol": symbol, "interval": _HISTORY_INTERVALS[interval],
                "start": start, "end": now.date().isoformat(),
            })
            rows = _as_list((data.get("history") or {}).get("day"))
            if not rows:
                return None
            df = pd.DataFrame(rows)
            df["datetime"] = pd.to_datetime(df["date"], utc=True)
        elif interval in _TIMESALES_INTERVALS:
            start = (now - timedelta(days=5)).strftime("%Y-%m-%d %H:%M")
            data = self._get("/markets/timesales", params={
                "symbol": symbol, "interval": _TIMESALES_INTERVALS[interval],
                "start": start, "end": now.strftime("%Y-%m-%d %H:%M"), "session_filter": "open",
            })
            rows = _as_list((data.get("series") or {}).get("data"))
            if not rows:
                return None
            df = pd.DataFrame(rows)
            df["datetime"] = pd.to_datetime(df["time"], utc=True)
        else:
            raise BrokerError(f"Unsupported interval '{interval}' for Tradier (use {list(_HISTORY_INTERVALS)+list(_TIMESALES_INTERVALS)})")

        cols = [c for c in ["open", "high", "low", "close", "volume"] if c in df.columns]
        if len(cols) < 5:
            return None
        df = df.set_index("datetime")[cols].astype(float).dropna()
        return df.tail(bars)

    # ── market data: options ──────────────────────────────────────────────────
    def get_option_expirations(self, symbol: str) -> list[date]:
        data = self._get("/markets/options/expirations", params={"symbol": symbol, "includeAllRoots": "true"})
        out: list[date] = []
        for d in _as_list(data.get("expirations", {}).get("date")):
            try:
                out.append(date.fromisoformat(d))
            except (TypeError, ValueError):
                continue
        return out

    def get_option_chain(self, symbol: str, expiration: date) -> list[OptionContract]:
        data = self._get("/markets/options/chains", params={
            "symbol": symbol, "expiration": expiration.isoformat(), "greeks": "true",
        })
        out: list[OptionContract] = []
        for o in _as_list(data.get("options", {}).get("option")):
            greeks = o.get("greeks") or {}
            try:
                exp = date.fromisoformat(o.get("expiration_date"))
            except (TypeError, ValueError):
                exp = expiration
            out.append(OptionContract(
                symbol=o.get("symbol", ""), underlying=o.get("root_symbol") or symbol, expiration=exp,
                strike=_f(o.get("strike")) or 0.0,
                option_type="call" if o.get("option_type") == "call" else "put",
                bid=_f(o.get("bid")), ask=_f(o.get("ask")), last=_f(o.get("last")),
                volume=_i(o.get("volume")), open_interest=_i(o.get("open_interest")),
                delta=_f(greeks.get("delta")), gamma=_f(greeks.get("gamma")),
                implied_volatility=_f(greeks.get("smv_vol") or greeks.get("mid_iv")),
                raw=o,
            ))
        return out

    # ── account / trading ─────────────────────────────────────────────────────
    def get_account(self) -> Account:
        acct = self._require_account()
        b = (self._get(f"/accounts/{acct}/balances").get("balances") or {})
        cash = b.get("cash")
        margin = b.get("margin")
        return Account(
            account_id=acct, equity=_f(b.get("total_equity")),
            cash=_f(cash.get("cash_available") if isinstance(cash, dict) else b.get("total_cash")),
            buying_power=_f(margin.get("stock_buying_power") if isinstance(margin, dict) else b.get("option_buying_power")),
            raw=b,
        )

    def get_positions(self) -> list[Position]:
        acct = self._require_account()
        node = self._get(f"/accounts/{acct}/positions").get("positions")
        if not node or node == "null":
            return []
        return [
            Position(symbol=p.get("symbol", ""), quantity=_f(p.get("quantity")) or 0.0,
                     avg_price=_f(p.get("cost_basis")), raw=p)
            for p in _as_list((node or {}).get("position"))
        ]

    def place_equity_order(self, symbol: str, side: OrderSide, quantity: float,
                           order_type: OrderKind = "market", limit_price: Optional[float] = None,
                           stop_price: Optional[float] = None, duration: Duration = "day") -> OrderResult:
        acct = self._require_account()
        payload = {"class": "equity", "symbol": symbol, "side": side,
                   "quantity": str(int(quantity)), "type": order_type, "duration": duration}
        if limit_price is not None:
            payload["price"] = f"{limit_price}"
        if stop_price is not None:
            payload["stop"] = f"{stop_price}"
        return self._submit_order(acct, payload)

    def place_option_order(self, option_symbol: str, side: OrderSide, quantity: int,
                           order_type: OrderKind = "limit", limit_price: Optional[float] = None,
                           duration: Duration = "day", underlying: Optional[str] = None) -> OrderResult:
        acct = self._require_account()
        under = underlying or option_symbol[:6].rstrip("0123456789 ").strip() or option_symbol
        payload = {"class": "option", "symbol": under, "option_symbol": option_symbol, "side": side,
                   "quantity": str(int(quantity)), "type": order_type, "duration": duration}
        if limit_price is not None:
            payload["price"] = f"{limit_price}"
        return self._submit_order(acct, payload)

    def _submit_order(self, acct: str, payload: dict) -> OrderResult:
        data = self._post(f"/accounts/{acct}/orders", data=payload)
        o = data.get("order", {}) or {}
        if o.get("status") == "rejected" or "errors" in data:
            raise BrokerError(f"Tradier order rejected: {data}")
        return OrderResult(id=str(o.get("id")) if o.get("id") is not None else None, status=o.get("status"), raw=data)

    def cancel_order(self, order_id: str) -> bool:
        acct = self._require_account()
        data = self._delete(f"/accounts/{acct}/orders/{order_id}")
        return (data.get("order", {}) or {}).get("status") == "ok"
