#!/usr/bin/env python3
"""Self-contained TradeStation client (equities + options; sim + live).

Mirrors the home/tradier_broker + home/schwab_broker pattern: a standalone module
with credentials in tstation.env (gitignored; copy tstation.env.example). Unlike
Tradier's static bearer token, TradeStation uses OAuth 2.0 -- a long-lived
refresh_token is exchanged for a short-lived (~20 min) access_token, refreshed
automatically here.

    from home.tstation_broker.tstation_client import TSClient
    c = TSClient()                       # env from TSTATION_ENV (default sim)
    c.get_quote("SPY")
    c.get_price_history("SPY", unit="Daily", barsback=60)
    exps = c.get_option_expirations("SPY"); c.get_option_chain("SPY", exps[0])

Endpoints are TradeStation Web API v3. The option CHAIN is a streaming endpoint
(there's no snapshot chain), so get_option_chain() collects the initial stream.
Verify any endpoint that errors against https://api.tradestation.com/docs .
"""
import json
import os
import time
from pathlib import Path

import requests
from dotenv import load_dotenv

try:
    from home.tstation_broker.auth import AuthManager
except ImportError:  # when home/tstation_broker is on sys.path directly
    from auth import AuthManager

BASE_DIR = Path(__file__).resolve().parent

SIM_BASE_URL = "https://sim-api.tradestation.com"
LIVE_BASE_URL = "https://api.tradestation.com"


class TSClient:
    def __init__(self, environment=None, timeout=30, env_file="tstation.env"):
        load_dotenv(BASE_DIR / env_file)
        self.environment = (environment or os.getenv("TSTATION_ENV", "sim") or "sim").strip().lower()
        self.timeout = timeout

        # One registered app (client_id/secret) authenticates the user for BOTH
        # sim and live -- there is no separate sim key. sim vs live is only which
        # host + brokerage account you hit, and the user-level refresh_token works
        # against either host. So CLIENT_ID/SECRET and the refresh_token can be
        # shared; per-env slots (TSTATION_SIM_* / TSTATION_LIVE_*) are optional
        # overrides that fall back to the shared TSTATION_REFRESH_TOKEN / ACCOUNT_ID.
        self.client_id = (os.getenv("TSTATION_CLIENT_ID") or "").strip()
        self.client_secret = (os.getenv("TSTATION_CLIENT_SECRET") or "").strip()

        shared_refresh = (os.getenv("TSTATION_REFRESH_TOKEN") or "").strip()
        shared_account = (os.getenv("TSTATION_ACCOUNT_ID") or "").strip()
        if self.environment == "live":
            self.base_url = (os.getenv("TSTATION_LIVE_BASE_URL") or LIVE_BASE_URL).rstrip("/")
            self.refresh_token = (os.getenv("TSTATION_LIVE_REFRESH_TOKEN") or "").strip() or shared_refresh
            self.account_id = (os.getenv("TSTATION_LIVE_ACCOUNT_ID") or "").strip() or shared_account
        elif self.environment == "sim":
            self.base_url = (os.getenv("TSTATION_SIM_BASE_URL") or SIM_BASE_URL).rstrip("/")
            self.refresh_token = (os.getenv("TSTATION_SIM_REFRESH_TOKEN") or "").strip() or shared_refresh
            self.account_id = (os.getenv("TSTATION_SIM_ACCOUNT_ID") or "").strip() or shared_account
        else:
            raise RuntimeError(f"TSTATION_ENV must be 'sim' or 'live', got '{self.environment}'")

        if not (self.client_id and self.refresh_token):
            raise RuntimeError(
                f"Missing TradeStation OAuth creds for '{self.environment}' -- set "
                f"TSTATION_CLIENT_ID, TSTATION_CLIENT_SECRET and a refresh_token "
                f"(TSTATION_REFRESH_TOKEN, or the env-specific TSTATION_{self.environment.upper()}_REFRESH_TOKEN) "
                f"in tstation.env (copy tstation.env.example)."
            )
        self.session = requests.Session()
        self.auth = AuthManager(self.client_id, self.refresh_token, self.client_secret,
                                environment=self.environment, cache_dir=BASE_DIR, timeout=timeout)

    def _headers(self):
        return self.auth.headers()

    @staticmethod
    def _check(r):
        """raise_for_status, but include TradeStation's response body -- its 4xx
        payloads name the actual reason (bad symbol, unentitled market data, etc.)."""
        if r.status_code < 400:
            return
        try:
            body = r.text[:600]
        except Exception:
            body = ""
        raise requests.HTTPError(f"{r.status_code} {r.reason} for {r.url}\n    body: {body}", response=r)

    def _get(self, path, params=None):
        url = f"{self.base_url}{path}"
        r = self.session.get(url, headers=self.auth.headers(), params=params, timeout=self.timeout)
        if r.status_code == 401:  # token edge-expired mid-run -> force one renewal
            r = self.session.get(url, headers=self.auth.headers(force=True), params=params, timeout=self.timeout)
        self._check(r)
        return r.json() or {}

    def _get_stream(self, path, params=None, key_fn=None, max_rows=8000, max_seconds=15):
        """TradeStation streams NDJSON (one JSON object per line): the initial
        snapshot sends each item once, then Heartbeat/StreamStatus objects and
        live updates. Stop when the snapshot is complete -- signalled by either a
        heartbeat after data, OR (during market hours, when quotes update non-stop
        so no idle heartbeat comes) the first REPEAT of a key_fn key (an update to
        an item already seen). Falls back to max_rows / max_seconds."""
        rows, seen, t0 = [], set(), time.time()
        with self.session.get(f"{self.base_url}{path}", headers=self.auth.headers(),
                              params=params, stream=True, timeout=self.timeout) as r:
            self._check(r)
            for line in r.iter_lines(decode_unicode=True):
                if line is None or line == "":
                    continue
                try:
                    obj = json.loads(line)
                except ValueError:
                    continue
                if "Heartbeat" in obj or "StreamStatus" in obj:
                    if rows:            # snapshot fully delivered before the heartbeat
                        break
                    continue
                if "Error" in obj or "error" in obj:
                    raise RuntimeError(f"stream error: {obj}")
                if key_fn is not None:
                    k = key_fn(obj)
                    if k is not None:
                        if k in seen:   # a repeat = we've looped past the snapshot
                            break
                        seen.add(k)
                rows.append(obj)
                if len(rows) >= max_rows or (time.time() - t0) > max_seconds:
                    break
        return rows

    # ── market data ──────────────────────────────────────────────────────────
    def get_quote(self, symbol):
        return (self.get_quotes([symbol]) or {}).get(symbol)

    def get_quotes(self, symbols):
        syms = ",".join(symbols) if isinstance(symbols, (list, tuple)) else symbols
        data = self._get(f"/v3/marketdata/quotes/{syms}")
        return {q.get("Symbol"): q for q in (data.get("Quotes") or [])}

    def get_price_history(self, symbol, unit="Daily", interval=1, barsback=60,
                          sessiontemplate="Default"):
        """Bar chart. unit: Minute | Daily | Weekly | Monthly. For intraday, set
        unit='Minute' and interval=1|5|15. Returns the Bars list (TimeStamp, Open,
        High, Low, Close, TotalVolume, ...)."""
        params = {"unit": unit, "interval": interval, "barsback": barsback,
                  "sessiontemplate": sessiontemplate}
        data = self._get(f"/v3/marketdata/barcharts/{symbol}", params=params)
        return data.get("Bars") or []

    def get_option_expirations(self, underlying):
        """Returns a list of expiration date strings (MM-DD-YYYY)."""
        data = self._get(f"/v3/marketdata/options/expirations/{underlying}")
        return [e.get("Date") for e in (data.get("Expirations") or []) if e.get("Date")]

    def get_option_strikes(self, underlying, expiration=None):
        params = {"expiration": expiration} if expiration else None
        data = self._get(f"/v3/marketdata/options/strikes/{underlying}", params=params)
        return data.get("Strikes") or []

    def get_option_chain(self, underlying, expiration=None, strike_proximity=None):
        """Option chain WITH greeks (Delta/Gamma/Theta/Vega/Rho/ImpliedVolatility).
        TradeStation only streams chains -- this collects the initial snapshot. Pass
        an expiration (MM-DD-YYYY) to scope it; strike_proximity=N limits to +/-N
        strikes around ATM (recommended -- a full chain is a large stream)."""
        params = {}
        if expiration:
            params["expiration"] = expiration
        if strike_proximity is not None:
            params["strikeProximity"] = strike_proximity

        def _chain_key(o):  # dedup by option symbol -> stop once the snapshot repeats
            legs = o.get("Legs") or []
            return legs[0].get("Symbol") if legs else None

        return self._get_stream(f"/v3/marketdata/stream/options/chains/{underlying}",
                                params=params or None, key_fn=_chain_key)

    # ── brokerage / account ──────────────────────────────────────────────────
    def get_accounts(self):
        return self._get("/v3/brokerage/accounts").get("Accounts") or []

    def _require_account(self):
        if not self.account_id:
            key = f"TSTATION_{self.environment.upper()}_ACCOUNT_ID"
            raise RuntimeError(f"No account id for {self.environment}. Set {key} in tstation.env")
        return self.account_id

    def get_account_balances(self, account_id=None):
        acct = account_id or self._require_account()
        return self._get(f"/v3/brokerage/accounts/{acct}/balances").get("Balances") or []

    def get_positions(self, account_id=None):
        acct = account_id or self._require_account()
        return self._get(f"/v3/brokerage/accounts/{acct}/positions").get("Positions") or []


if __name__ == "__main__":
    import sys
    c = TSClient()
    print(f"env={c.environment} base={c.base_url}")
    print("token OK:", bool(c.auth.get_token()))
    sym = sys.argv[1] if len(sys.argv) > 1 else "MSFT"
    print(json.dumps(c.get_quote(sym), indent=2)[:800])
