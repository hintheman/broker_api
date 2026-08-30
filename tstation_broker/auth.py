#!/usr/bin/env python3
"""OAuth token manager for TradeStation.

TradeStation access tokens expire in ~1200s (20 min). This mints one from the
long-lived refresh_token and keeps it valid: it renews proactively `margin`
seconds before expiry, can be force-refreshed on a 401, and caches the token to
a gitignored file so short-lived runs (quote.py, option_chain.py, a single bot
tick) reuse the same token instead of re-authing on every invocation.

One registered app authenticates the user for BOTH sim and live -- same
CLIENT_ID / CLIENT_SECRET / refresh_token; only the API host differs. So a
process that touches both environments can share one AuthManager.

    auth = AuthManager(client_id, refresh_token, client_secret, environment="sim")
    headers = auth.headers()                 # {"Authorization": "Bearer ..."}
    token   = auth.get_token()               # renews if within `margin` of expiry
    token   = auth.get_token(force=True)     # after a 401
"""
import json
import os
import threading
import time
from pathlib import Path

import requests

TOKEN_URL = "https://signin.tradestation.com/oauth/token"


class AuthManager:
    def __init__(self, client_id, refresh_token, client_secret="", environment="sim",
                 cache_dir=None, token_url=TOKEN_URL, timeout=30, margin=120):
        if not client_id:
            raise ValueError("AuthManager: client_id is required")
        if not refresh_token:
            raise ValueError("AuthManager: refresh_token is required")
        self.client_id = client_id
        self.client_secret = client_secret or ""
        self.environment = environment
        self.token_url = token_url
        self.timeout = timeout
        self.margin = margin

        self._lock = threading.Lock()
        self._access_token = None
        self._expiry = 0.0
        self._refresh_token = refresh_token

        # cache is keyed by environment so sim/live don't clobber each other, and
        # is per-user-token so a changed refresh_token invalidates a stale cache.
        cache_dir = Path(cache_dir) if cache_dir else Path(__file__).resolve().parent
        self.cache_file = cache_dir / f".tstation_token.{environment}.json"
        self._load_cache()

    # ── disk cache (shared across separate process invocations) ───────────────
    def _load_cache(self):
        try:
            d = json.loads(self.cache_file.read_text())
        except (OSError, ValueError):
            return
        if d.get("client_id") != self.client_id:
            return  # different app -> ignore
        # if the .env refresh_token changed since the cache was written, distrust it
        if d.get("seed_refresh") and d["seed_refresh"] != self._refresh_token:
            return
        self._access_token = d.get("access_token")
        self._expiry = float(d.get("expiry", 0) or 0)
        if d.get("refresh_token"):
            self._refresh_token = d["refresh_token"]

    def _save_cache(self, seed_refresh):
        payload = {
            "client_id": self.client_id,
            "environment": self.environment,
            "access_token": self._access_token,
            "expiry": self._expiry,
            "refresh_token": self._refresh_token,
            "seed_refresh": seed_refresh,   # the .env value this cache descends from
        }
        try:
            tmp = self.cache_file.with_name(self.cache_file.name + ".tmp")
            tmp.write_text(json.dumps(payload))
            os.chmod(tmp, 0o600)
            os.replace(tmp, self.cache_file)
        except OSError:
            pass  # cache is a best-effort optimisation; never fatal

    # ── token lifecycle ───────────────────────────────────────────────────────
    def _valid(self):
        return bool(self._access_token) and time.time() < (self._expiry - self.margin)

    def get_token(self, force=False):
        with self._lock:
            if force or not self._valid():
                self._refresh()
            return self._access_token

    def _refresh(self):
        seed = self._refresh_token
        data = {"grant_type": "refresh_token", "client_id": self.client_id,
                "refresh_token": self._refresh_token}
        if self.client_secret:
            data["client_secret"] = self.client_secret
        r = requests.post(self.token_url, data=data, timeout=self.timeout)
        if r.status_code >= 400:
            raise RuntimeError(
                f"TradeStation token refresh failed ({r.status_code}): {r.text[:300]} "
                f"-- check CLIENT_ID/SECRET and that the refresh_token for '{self.environment}' "
                f"is current (re-run the auth-code flow if it was revoked)."
            )
        tok = r.json()
        self._access_token = tok["access_token"]
        self._expiry = time.time() + float(tok.get("expires_in", 1200))
        # refresh tokens are normally reusable, but honour rotation if it happens
        if tok.get("refresh_token"):
            self._refresh_token = tok["refresh_token"]
        self._save_cache(seed_refresh=seed)

    def headers(self, force=False):
        return {"Authorization": f"Bearer {self.get_token(force)}", "Accept": "application/json"}

    @property
    def refresh_token(self):
        return self._refresh_token


if __name__ == "__main__":
    import sys
    from tstation_client import TSClient  # reuse env parsing
    env = sys.argv[1] if len(sys.argv) > 1 else None
    c = TSClient(environment=env)
    print(f"env={c.environment}  minting token …")
    t = c.auth.get_token()
    print(f"✓ token OK (len={len(t)}), cached at {c.auth.cache_file}")
    print(f"  valid now: {c.auth._valid()}  (renews {c.auth.margin}s before expiry)")
