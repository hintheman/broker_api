"""Tradier broker client (equities + options; sandbox paper + live).

Tradier auth is a simple bearer token — no OAuth refresh. You get a production
token from web.tradier.com/user/api and a separate sandbox token + virtual
account from the sandbox dashboard. Put both in `tradier.env` (see
tradier.env.example) and pick which to use with TRADIER_ENV or the
`environment=` arg.

Quick test:
    python -m brokers.tradier --profile
    python -m brokers.tradier --quote SPY AAPL
    python -m brokers.tradier --chain SPY            # nearest expiration
"""
from __future__ import annotations

import argparse
import logging
from datetime import date, datetime, timezone
from typing import Optional

import pandas as pd

from . import config
from .base import (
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
from .http import build_session

logger = logging.getLogger(__name__)

SANDBOX_BASE_URL = "https://sandbox.tradier.com/v1"
PRODUCTION_BASE_URL = "https://api.tradier.com/v1"


def _as_list(node) -> list:
    """Tradier returns a single object when one item matches and a list when
    many do. Normalize to a list."""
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
        config.load_env(env_file)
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
        # POST is never auto-retried (see http.build_session) so orders can't double-submit.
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
            raise BrokerError(
                f"No account id set for {self.environment}. Set "
                f"{'TRADIER_ACCOUNT_ID' if self.environment == 'production' else 'TRADIER_SANDBOX_ACCOUNT_ID'} in tradier.env"
            )
        return self.account_id

    # ── market data ──────────────────────────────────────────────────────────
    def _to_quote(self, q: dict) -> Quote:
        ts = None
        if q.get("trade_date"):
            try:
                ts = datetime.fromtimestamp(int(q["trade_date"]) / 1000, tz=timezone.utc)
            except (TypeError, ValueError, OverflowError):
                ts = None
        return Quote(
            symbol=q.get("symbol", ""),
            last=_f(q.get("last")),
            bid=_f(q.get("bid")),
            ask=_f(q.get("ask")),
            volume=_f(q.get("volume")),
            timestamp=ts,
            raw=q,
        )

    def get_quote(self, symbol: str) -> Optional[Quote]:
        quotes = self.get_quotes([symbol])
        return quotes.get(symbol)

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
        data = self._get(
            "/markets/options/chains",
            params={"symbol": symbol, "expiration": expiration.isoformat(), "greeks": "true"},
        )
        out: list[OptionContract] = []
        for o in _as_list(data.get("options", {}).get("option")):
            greeks = o.get("greeks") or {}
            try:
                exp = date.fromisoformat(o.get("expiration_date"))
            except (TypeError, ValueError):
                exp = expiration
            out.append(OptionContract(
                symbol=o.get("symbol", ""),
                underlying=o.get("root_symbol") or symbol,
                expiration=exp,
                strike=_f(o.get("strike")) or 0.0,
                option_type="call" if o.get("option_type") == "call" else "put",
                bid=_f(o.get("bid")),
                ask=_f(o.get("ask")),
                last=_f(o.get("last")),
                volume=_i(o.get("volume")),
                open_interest=_i(o.get("open_interest")),
                delta=_f(greeks.get("delta")),
                implied_volatility=_f(greeks.get("smv_vol") or greeks.get("mid_iv")),
                raw=o,
            ))
        return out

    # ── account / trading ─────────────────────────────────────────────────────
    def get_account(self) -> Account:
        acct = self._require_account()
        data = self._get(f"/accounts/{acct}/balances")
        b = data.get("balances", {}) or {}
        return Account(
            account_id=acct,
            equity=_f(b.get("total_equity")),
            cash=_f((b.get("cash") or {}).get("cash_available") if isinstance(b.get("cash"), dict) else b.get("total_cash")),
            buying_power=_f((b.get("margin") or {}).get("stock_buying_power") if isinstance(b.get("margin"), dict) else b.get("option_buying_power")),
            raw=b,
        )

    def get_positions(self) -> list[Position]:
        acct = self._require_account()
        data = self._get(f"/accounts/{acct}/positions")
        node = data.get("positions")
        if not node or node == "null":
            return []
        out: list[Position] = []
        for p in _as_list((node or {}).get("position")):
            out.append(Position(
                symbol=p.get("symbol", ""),
                quantity=_f(p.get("quantity")) or 0.0,
                avg_price=_f(p.get("cost_basis")),
                raw=p,
            ))
        return out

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
        acct = self._require_account()
        payload = {
            "class": "equity",
            "symbol": symbol,
            "side": side,               # buy | sell | buy_to_cover | sell_short
            "quantity": str(int(quantity)),
            "type": order_type,
            "duration": duration,
        }
        if limit_price is not None:
            payload["price"] = f"{limit_price}"
        if stop_price is not None:
            payload["stop"] = f"{stop_price}"
        return self._submit_order(acct, payload)

    def place_option_order(
        self,
        option_symbol: str,
        side: OrderSide,
        quantity: int,
        order_type: OrderKind = "limit",
        limit_price: Optional[float] = None,
        duration: Duration = "day",
        underlying: Optional[str] = None,
    ) -> OrderResult:
        acct = self._require_account()
        # Tradier wants the underlying in `symbol` and the OCC contract in `option_symbol`.
        under = underlying or option_symbol[:6].rstrip("0123456789 ").strip() or option_symbol
        payload = {
            "class": "option",
            "symbol": under,
            "option_symbol": option_symbol,
            "side": side,               # buy_to_open | sell_to_open | buy_to_close | sell_to_close
            "quantity": str(int(quantity)),
            "type": order_type,
            "duration": duration,
        }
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


# ── CLI for quick manual testing ──────────────────────────────────────────────
def main() -> int:
    p = argparse.ArgumentParser(description="Tradier client smoke test")
    p.add_argument("--env-file", default="tradier.env")
    p.add_argument("--environment", choices=["sandbox", "production"], default=None)
    p.add_argument("--profile", action="store_true", help="fetch user profile / account")
    p.add_argument("--quote", nargs="+", metavar="SYM", help="quote one or more symbols")
    p.add_argument("--chain", metavar="SYM", help="option chain for nearest expiration")
    args = p.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    broker = TradierBroker(env_file=args.env_file, environment=args.environment)
    print(f"# {broker.name} [{broker.environment}] {broker.base_url}")

    if args.profile:
        print(broker.get_account())
    if args.quote:
        for sym, q in broker.get_quotes(args.quote).items():
            print(f"{sym}: last={q.last} bid={q.bid} ask={q.ask} vol={q.volume}")
    if args.chain:
        exps = broker.get_option_expirations(args.chain)
        if not exps:
            print("no expirations")
            return 1
        chain = broker.get_option_chain(args.chain, exps[0])
        print(f"{args.chain} {exps[0]} — {len(chain)} contracts (first 5):")
        for c in chain[:5]:
            print(f"  {c.option_type} {c.strike} bid={c.bid} ask={c.ask} delta={c.delta}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
