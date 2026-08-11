#!/usr/bin/env python3
"""Self-contained E*TRADE client (OAuth 1.0a; equities + options).

Mirrors the home/schwab_broker + home/tradier_broker pattern: a standalone
module reading credentials from etrade.env (gitignored; copy etrade.env.example).

E*TRADE specifics / limitations:
  * OAuth 1.0a; access tokens are env-specific and EXPIRE DAILY (renew with
    sandbox_token.py). Sandbox and production use different consumer keys AND
    different base hosts (apisb.etrade.com vs api.etrade.com).
  * Market API is quote / optionchains / optionexpiredate / lookup only --
    there is NO historical-candle endpoint (see price_history.py).
  * No futures.

    from home.etrade_broker.etrade_client import EtradeClient
    c = EtradeClient()                       # env from ETRADE_ENV (default sandbox)
    c.get_quote(["AAPL", "MSFT"])
    c.list_accounts(); c.get_balance(account_id_key); c.get_portfolio(account_id_key)
    c.get_option_expirations("AAPL"); c.get_option_chain("AAPL", 2026, 1, 16)
"""
import os
from pathlib import Path

import requests
from dotenv import load_dotenv
from requests_oauthlib import OAuth1

BASE_DIR = Path(__file__).resolve().parent

SANDBOX_BASE_URL = "https://apisb.etrade.com"
PRODUCTION_BASE_URL = "https://api.etrade.com"


def _as_list(node):
    """E*TRADE returns a single object for one item, a list for many."""
    if node is None:
        return []
    return node if isinstance(node, list) else [node]


class EtradeClient:
    def __init__(self, environment=None, timeout=20, env_file="etrade.env"):
        # override=True so a stale ETRADE_* exported in the shell can't shadow
        # the freshly-written etrade.env (a common cause of oauth token_rejected).
        load_dotenv(BASE_DIR / env_file, override=True)
        self.environment = (environment or os.getenv("ETRADE_ENV", "sandbox") or "sandbox").strip().lower()
        self.timeout = timeout

        if self.environment == "production":
            self.base_url = PRODUCTION_BASE_URL
            ck = (os.getenv("ETRADE_PROD_KEY") or "").strip()
            cs = (os.getenv("ETRADE_PROD_SECRET") or "").strip()
        elif self.environment == "sandbox":
            self.base_url = SANDBOX_BASE_URL
            ck = (os.getenv("ETRADE_SANDBOX_KEY") or "").strip()
            cs = (os.getenv("ETRADE_SANDBOX_SECRET") or "").strip()
        else:
            raise RuntimeError(f"ETRADE_ENV must be 'sandbox' or 'production', got '{self.environment}'")

        at = (os.getenv("ETRADE_ACCESS_TOKEN") or "").strip()
        ats = (os.getenv("ETRADE_ACCESS_TOKEN_SECRET") or "").strip()
        if not (ck and cs and at and ats):
            raise RuntimeError(
                f"Missing E*TRADE credentials for '{self.environment}' -- set consumer key/secret "
                f"and a current access token/secret in etrade.env (tokens expire daily; renew with "
                f"sandbox_token.py)."
            )
        self._auth = OAuth1(ck, client_secret=cs, resource_owner_key=at,
                            resource_owner_secret=ats, signature_method="HMAC-SHA1")
        self.session = requests.Session()

    def _get(self, path, params=None):
        r = self.session.get(f"{self.base_url}{path}", auth=self._auth,
                             headers={"Accept": "application/json"}, params=params, timeout=self.timeout)
        if r.status_code == 401:
            raise RuntimeError(
                f"E*TRADE 401 on {path}: {r.text[:400]} "
                f"[env={self.environment}] -- if oauth_problem=token_expired/rejected, renew with "
                f"sandbox_token.py; if signature_invalid, the consumer key/secret don't match the token."
            )
        if r.status_code >= 400:
            raise RuntimeError(f"E*TRADE {r.status_code} on {path}: {r.text[:400]}")
        try:
            return r.json() or {}
        except ValueError:
            raise RuntimeError(f"E*TRADE non-JSON on {path}: {r.text[:200]}")

    # ── market data ──────────────────────────────────────────────────────────
    def get_quote(self, symbols):
        syms = ",".join(symbols) if isinstance(symbols, (list, tuple)) else symbols
        return self._get(f"/v1/market/quote/{syms}")

    def get_option_expirations(self, symbol, expiry_type="ALL"):
        return self._get("/v1/market/optionexpiredate", params={"symbol": symbol, "expiryType": expiry_type})

    def get_option_chain(self, symbol, year=None, month=None, day=None,
                         chain_type="CALLPUT", include_weekly=True, near=None, no_of_strikes=None):
        params = {"symbol": symbol, "chainType": chain_type,
                  "includeWeekly": "true" if include_weekly else "false"}
        if year:
            params["expiryYear"] = year
        if month:
            params["expiryMonth"] = month
        if day:
            params["expiryDay"] = day
        if near is not None:
            params["strikePriceNear"] = near
        if no_of_strikes is not None:
            params["noOfStrikes"] = no_of_strikes
        return self._get("/v1/market/optionchains", params=params)

    # ── account ──────────────────────────────────────────────────────────────
    def list_accounts(self):
        return self._get("/v1/accounts/list")

    def account_id_keys(self):
        """Convenience: [(accountId, accountIdKey), ...] parsed from list_accounts."""
        data = self.list_accounts()
        accts = (((data.get("AccountListResponse") or {}).get("Accounts") or {}).get("Account"))
        return [(a.get("accountId"), a.get("accountIdKey")) for a in _as_list(accts)]

    def get_balance(self, account_id_key, inst_type="BROKERAGE", real_time=True):
        return self._get(f"/v1/accounts/{account_id_key}/balance",
                         params={"instType": inst_type, "realTimeNAV": "true" if real_time else "false"})

    def get_portfolio(self, account_id_key):
        return self._get(f"/v1/accounts/{account_id_key}/portfolio")
