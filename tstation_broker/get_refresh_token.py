#!/usr/bin/env python3
"""One-time helper: obtain a TradeStation refresh_token via the OAuth
authorization-code flow, and (optionally) write it into tstation.env.

There is no page that just shows a refresh_token -- you have to log in once and
exchange the returned code. This does that:

    1. builds the authorize URL from your API Key (CLIENT_ID),
    2. opens it in a browser (you log in + approve),
    3. catches the redirect on a tiny local server and grabs the ?code=,
    4. exchanges the code for tokens, prints the refresh_token.

The redirect URI MUST match one registered on your app in the developer portal.
For a local script that's typically http://localhost:3000 . Pass --redirect-uri
if yours differs.

    python3 get_refresh_token.py                       # localhost:3000, writes to tstation.env
    python3 get_refresh_token.py --redirect-uri http://localhost:8080
    python3 get_refresh_token.py --no-write            # just print, don't touch .env
    python3 get_refresh_token.py --manual              # no local server: paste the redirected URL

Needs CLIENT_ID + CLIENT_SECRET already in tstation.env (or pass --client-id/--client-secret).
"""
import argparse
import os
import secrets
import sys
import urllib.parse
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import requests
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
AUTHORIZE_URL = "https://signin.tradestation.com/authorize"
TOKEN_URL = "https://signin.tradestation.com/oauth/token"
AUDIENCE = "https://api.tradestation.com"
# offline_access is what makes TradeStation return a refresh_token at all.
# OptionSpreads is REQUIRED for the options endpoints (chains/expirations/strikes) --
# MarketData alone covers quotes/bars but options 403 "Missing required scope" without it.
DEFAULT_SCOPE = "openid profile offline_access MarketData ReadAccount Trade OptionSpreads"


def _build_authorize_url(client_id, redirect_uri, scope, state):
    q = {
        "response_type": "code",
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "audience": AUDIENCE,
        "scope": scope,
        "state": state,
    }
    return f"{AUTHORIZE_URL}?{urllib.parse.urlencode(q)}"


def _capture_code_via_server(redirect_uri, expected_state):
    """Spin up a one-shot server on the redirect host:port, return the code."""
    parts = urllib.parse.urlparse(redirect_uri)
    host = parts.hostname or "localhost"
    port = parts.port or (443 if parts.scheme == "https" else 80)
    captured = {}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            qs = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            captured["code"] = (qs.get("code") or [None])[0]
            captured["state"] = (qs.get("state") or [None])[0]
            captured["error"] = (qs.get("error_description") or qs.get("error") or [None])[0]
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            msg = "You can close this tab and return to the terminal."
            self.wfile.write(f"<html><body><h3>TradeStation auth received.</h3><p>{msg}</p></body></html>".encode())

        def log_message(self, *a):
            pass

    httpd = HTTPServer((host, port), Handler)
    print(f"  waiting for the redirect on {host}:{port} …")
    httpd.handle_request()  # blocks for exactly one request
    httpd.server_close()
    if captured.get("error"):
        raise RuntimeError(f"authorization error: {captured['error']}")
    if expected_state and captured.get("state") != expected_state:
        raise RuntimeError("state mismatch (possible CSRF) — aborting")
    if not captured.get("code"):
        raise RuntimeError("no ?code= in the redirect")
    return captured["code"]


def _exchange(client_id, client_secret, code, redirect_uri):
    data = {
        "grant_type": "authorization_code",
        "client_id": client_id,
        "code": code,
        "redirect_uri": redirect_uri,
    }
    if client_secret:
        data["client_secret"] = client_secret
    r = requests.post(TOKEN_URL, data=data, timeout=30)
    if r.status_code >= 400:
        raise RuntimeError(f"token exchange failed ({r.status_code}): {r.text[:400]}")
    return r.json()


def _write_env(refresh_token, env_path):
    """Set/replace TSTATION_REFRESH_TOKEN in tstation.env (create if missing)."""
    line = f"TSTATION_REFRESH_TOKEN={refresh_token}\n"
    if not env_path.exists():
        env_path.write_text(line)
        return "created"
    lines = env_path.read_text().splitlines(keepends=True)
    for i, ln in enumerate(lines):
        if ln.strip().startswith("TSTATION_REFRESH_TOKEN="):
            lines[i] = line
            env_path.write_text("".join(lines))
            return "updated"
    if lines and not lines[-1].endswith("\n"):
        lines[-1] += "\n"
    lines.append(line)
    env_path.write_text("".join(lines))
    return "appended"


def main():
    ap = argparse.ArgumentParser(description="Obtain a TradeStation refresh_token.")
    ap.add_argument("--redirect-uri", default=os.getenv("TSTATION_REDIRECT_URI", "http://localhost:3000"),
                    help="MUST match a redirect URI registered on your app (default http://localhost:3000)")
    ap.add_argument("--scope", default=DEFAULT_SCOPE)
    ap.add_argument("--client-id", default=None)
    ap.add_argument("--client-secret", default=None)
    ap.add_argument("--env-file", default="tstation.env")
    ap.add_argument("--manual", action="store_true",
                    help="don't run a local server; you paste the full redirected URL")
    ap.add_argument("--code", default=None,
                    help="exchange a code you already have (paste the ?code=... value or the full "
                         "redirected URL). Skips the browser step. Codes expire fast — use it quickly.")
    ap.add_argument("--no-write", action="store_true", help="print only, don't touch tstation.env")
    a = ap.parse_args()

    env_path = (BASE_DIR / a.env_file)
    load_dotenv(env_path)
    client_id = a.client_id or (os.getenv("TSTATION_CLIENT_ID") or "").strip()
    client_secret = a.client_secret or (os.getenv("TSTATION_CLIENT_SECRET") or "").strip()
    if not client_id:
        print("Missing CLIENT_ID (your API Key). Put TSTATION_CLIENT_ID in tstation.env or pass --client-id.")
        return 2

    # Fast path: a code was already captured out-of-band (e.g. from the browser bar).
    if a.code:
        raw = a.code.strip()
        if "code=" in raw:
            qs = urllib.parse.parse_qs(urllib.parse.urlparse(raw).query)
            code = (qs.get("code") or [None])[0]
        else:
            code = raw or None
        if not code:
            print("could not parse a code from --code")
            return 1
        tok = _exchange(client_id, client_secret, code, a.redirect_uri)
        refresh = tok.get("refresh_token")
        if not refresh:
            print("No refresh_token returned. Ensure scope included 'offline_access'. "
                  f"Response keys: {list(tok)}")
            return 1
        print("\n✓ refresh_token obtained:\n\n   " + refresh + "\n")
        if a.no_write:
            print("(--no-write) Paste it into tstation.env as TSTATION_REFRESH_TOKEN=…")
        else:
            status = _write_env(refresh, env_path)
            print(f"✓ {status} TSTATION_REFRESH_TOKEN in {env_path}")
            print("\nNow test:  python3 auth.py sim   then   python3 quote.py MSFT")
        return 0

    state = secrets.token_urlsafe(16)
    url = _build_authorize_url(client_id, a.redirect_uri, a.scope, state)
    print("1) Open this URL, log in, and approve:\n")
    print("   " + url + "\n")
    print(f"   (redirect URI = {a.redirect_uri} — this MUST be registered on your app)\n")

    if a.manual:
        try:
            webbrowser.open(url)
        except Exception:
            pass
        pasted = input("2) After approving, paste the FULL redirected URL (or just the code): ").strip()
        if "code=" in pasted:
            qs = urllib.parse.parse_qs(urllib.parse.urlparse(pasted).query)
            code = (qs.get("code") or [None])[0]
        else:
            code = pasted or None
        if not code:
            print("no code provided.")
            return 1
    else:
        try:
            webbrowser.open(url)
        except Exception:
            pass
        print("2) A browser should have opened. If not, open the URL above manually.")
        code = _capture_code_via_server(a.redirect_uri, state)

    tok = _exchange(client_id, client_secret, code, a.redirect_uri)
    refresh = tok.get("refresh_token")
    if not refresh:
        print("No refresh_token returned. Make sure the scope includes 'offline_access'. "
              f"Response keys: {list(tok)}")
        return 1

    print("\n✓ refresh_token obtained:\n")
    print("   " + refresh + "\n")
    if a.no_write:
        print("(--no-write) Paste it into tstation.env as TSTATION_REFRESH_TOKEN=…")
    else:
        status = _write_env(refresh, env_path)
        print(f"✓ {status} TSTATION_REFRESH_TOKEN in {env_path}")
        print("\nNow test:  python3 auth.py sim   then   python3 quote.py MSFT")
    return 0


if __name__ == "__main__":
    sys.exit(main())
