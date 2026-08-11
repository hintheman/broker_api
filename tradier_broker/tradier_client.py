#!/usr/bin/env python3
"""Self-contained Tradier client (equities + options; sandbox paper + live).

Mirrors the home/schwab_broker + home/etrade_broker pattern: a standalone module
with credentials in tradier.env (gitignored; copy tradier.env.example). Tradier
auth is a simple bearer token -- no OAuth refresh.

    from home.tradier_broker.tradier_client import TradierClient
    c = TradierClient()                 # env from TRADIER_ENV (default sandbox)
    c.get_quote("SPY")
    c.get_price_history("SPY", "daily")
    exps = c.get_option_expirations("SPY"); c.get_option_chain("SPY", exps[0])
"""
import os
from pathlib import Path

import requests
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent

SANDBOX_BASE_URL = "https://sandbox.tradier.com/v1"
PRODUCTION_BASE_URL = "https://api.tradier.com/v1"


def _as_list(node):
    """Tradier returns a single object for one match, a list for many."""
    if node is None:
        return []
    return node if isinstance(node, list) else [node]


class TradierClient:
    def __init__(self, environment=None, timeout=20, env_file="tradier.env"):
        load_dotenv(BASE_DIR / env_file)
        self.environment = (environment or os.getenv("TRADIER_ENV", "sandbox") or "sandbox").strip().lower()
        self.timeout = timeout

        if self.environment == "production":
            self.base_url = (os.getenv("TRADIER_PRODUCTION_BASE_URL") or PRODUCTION_BASE_URL).rstrip("/")
            self.token = (os.getenv("TRADIER_ACCESS_TOKEN") or "").strip()
            self.account_id = (os.getenv("TRADIER_ACCOUNT_ID") or "").strip()
        elif self.environment == "sandbox":
            self.base_url = (os.getenv("TRADIER_SANDBOX_BASE_URL") or SANDBOX_BASE_URL).rstrip("/")
            self.token = (os.getenv("TRADIER_SANDBOX_TOKEN") or "").strip()
            self.account_id = (os.getenv("TRADIER_SANDBOX_ACCOUNT_ID") or "").strip()
        else:
            raise RuntimeError(f"TRADIER_ENV must be 'sandbox' or 'production', got '{self.environment}'")

        if not self.token:
            raise RuntimeError(
                f"Missing Tradier token for '{self.environment}' -- set it in tradier.env "
                f"(copy tradier.env.example)."
            )
        self.session = requests.Session()

    # ── low-level ──────────────────────────────────────────────────────────
    def _headers(self):
        return {"Authorization": f"Bearer {self.token}", "Accept": "application/json"}

    def _get(self, path, params=None):
        r = self.session.get(f"{self.base_url}{path}", headers=self._headers(), params=params, timeout=self.timeout)
        r.raise_for_status()
        return r.json() or {}

    def _post(self, path, data):
        r = self.session.post(f"{self.base_url}{path}", headers=self._headers(), data=data, timeout=self.timeout)
        r.raise_for_status()
        return r.json() or {}

    def _delete(self, path):
        r = self.session.delete(f"{self.base_url}{path}", headers=self._headers(), timeout=self.timeout)
        r.raise_for_status()
        return r.json() or {}

    # ── market data ────────────────────────────────────────────────────────
    def get_quote(self, symbol):
        data = self._get("/markets/quotes", params={"symbols": symbol})
        q = data.get("quotes", {}).get("quote")
        return q[0] if isinstance(q, list) else q

    def get_quotes(self, symbols):
        data = self._get("/markets/quotes", params={"symbols": ",".join(symbols)})
        return {q.get("symbol"): q for q in _as_list(data.get("quotes", {}).get("quote"))}

    def get_price_history(self, symbol, interval="daily", start=None, end=None):
        """interval: daily | weekly | monthly. Returns list of {date,open,high,low,close,volume}."""
        params = {"symbol": symbol, "interval": interval}
        if start:
            params["start"] = start
        if end:
            params["end"] = end
        data = self._get("/markets/history", params=params)
        return _as_list((data.get("history") or {}).get("day"))

    def get_timesales(self, symbol, interval="15min", start=None, end=None):
        """Intraday bars. interval: 1min | 5min | 15min."""
        params = {"symbol": symbol, "interval": interval, "session_filter": "open"}
        if start:
            params["start"] = start
        if end:
            params["end"] = end
        data = self._get("/markets/timesales", params=params)
        return _as_list((data.get("series") or {}).get("data"))

    def get_option_expirations(self, symbol):
        data = self._get("/markets/options/expirations", params={"symbol": symbol, "includeAllRoots": "true"})
        return _as_list(data.get("expirations", {}).get("date"))

    def get_option_chain(self, symbol, expiration, greeks=True):
        data = self._get("/markets/options/chains", params={
            "symbol": symbol, "expiration": expiration, "greeks": "true" if greeks else "false",
        })
        return _as_list(data.get("options", {}).get("option"))

    # ── fundamentals (BETA; production/funded accounts only) ─────────────────
    # These live under the /beta host, NOT /v1, and are typically unavailable on
    # sandbox. Tradier provides ratios (P/E, PEG, etc.) + statistics, but NOT
    # IV rank/percentile, historical volatility, or CAGR -- compute those
    # separately (from price history) or keep the existing fundamentals pipeline.
    def get_fundamentals(self, kind, symbols):
        """kind: company | ratios | statistics | financials | dividends |
        corporate_calendars. Returns raw JSON (Morningstar-shaped, nested)."""
        host = "https://api.tradier.com" if self.environment == "production" else "https://sandbox.tradier.com"
        syms = ",".join(symbols) if isinstance(symbols, (list, tuple)) else symbols
        r = self.session.get(f"{host}/beta/markets/fundamentals/{kind}",
                             headers=self._headers(), params={"symbols": syms}, timeout=self.timeout)
        r.raise_for_status()
        return r.json()

    # ── account / trading ──────────────────────────────────────────────────
    def _require_account(self):
        if not self.account_id:
            key = "TRADIER_ACCOUNT_ID" if self.environment == "production" else "TRADIER_SANDBOX_ACCOUNT_ID"
            raise RuntimeError(f"No account id for {self.environment}. Set {key} in tradier.env")
        return self.account_id

    def get_account_balances(self):
        return self._get(f"/accounts/{self._require_account()}/balances").get("balances", {})

    def get_buying_power(self):
        """Normalized buying-power summary across cash / margin / pdt account
        types. Tradier nests the tradeable figures under margin{}, pdt{}, or
        cash{} depending on account_type, so surface them uniformly here."""
        b = self.get_account_balances()
        margin = b.get("margin") if isinstance(b.get("margin"), dict) else None
        pdt = b.get("pdt") if isinstance(b.get("pdt"), dict) else None
        cash = b.get("cash") if isinstance(b.get("cash"), dict) else None
        src = margin or pdt or {}
        return {
            "account_type": b.get("account_type"),
            "total_equity": b.get("total_equity"),
            "total_cash": b.get("total_cash"),
            "market_value": b.get("market_value"),
            "stock_buying_power": src.get("stock_buying_power"),
            "option_buying_power": src.get("option_buying_power"),
            "cash_available": (cash or {}).get("cash_available"),
        }

    def get_positions(self):
        node = self._get(f"/accounts/{self._require_account()}/positions").get("positions")
        if not node or node == "null":
            return []
        return _as_list((node or {}).get("position"))

    def place_equity_order(self, symbol, side, quantity, order_type="market", duration="day", price=None, stop=None):
        payload = {"class": "equity", "symbol": symbol, "side": side,
                   "quantity": str(int(quantity)), "type": order_type, "duration": duration}
        if price is not None:
            payload["price"] = str(price)
        if stop is not None:
            payload["stop"] = str(stop)
        return self._post(f"/accounts/{self._require_account()}/orders", data=payload).get("order", {})

    def place_option_order(self, underlying, option_symbol, side, quantity, order_type="limit", duration="day", price=None):
        payload = {"class": "option", "symbol": underlying, "option_symbol": option_symbol, "side": side,
                   "quantity": str(int(quantity)), "type": order_type, "duration": duration}
        if price is not None:
            payload["price"] = str(price)
        return self._post(f"/accounts/{self._require_account()}/orders", data=payload).get("order", {})

    def cancel_order(self, order_id):
        return self._delete(f"/accounts/{self._require_account()}/orders/{order_id}").get("order", {})
