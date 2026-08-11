#!/usr/bin/env python3
"""E*TRADE OAuth 1.0a token generator.

Runs the 3-legged OAuth flow and writes the resulting access token + secret
straight into etrade.env (ETRADE_ACCESS_TOKEN / ETRADE_ACCESS_TOKEN_SECRET),
preserving the other keys. E*TRADE access tokens expire daily, so re-run this
whenever the tools start returning 401.

Picks sandbox vs production from ETRADE_ENV in etrade.env:
  sandbox    -> ETRADE_SANDBOX_KEY/SECRET, apisb.etrade.com
  production -> ETRADE_PROD_KEY/SECRET,    api.etrade.com
"""
import os
from pathlib import Path

from dotenv import load_dotenv
from requests_oauthlib import OAuth1Session

BASE_DIR = Path(__file__).resolve().parent
ENV_PATH = BASE_DIR / "etrade.env"
load_dotenv(ENV_PATH)

ENVIRONMENT = (os.getenv("ETRADE_ENV", "sandbox") or "sandbox").strip().lower()

if ENVIRONMENT == "production":
    CONSUMER_KEY = os.getenv("ETRADE_PROD_KEY")
    CONSUMER_SECRET = os.getenv("ETRADE_PROD_SECRET")
    API_HOST = "https://api.etrade.com"
else:
    CONSUMER_KEY = os.getenv("ETRADE_SANDBOX_KEY")
    CONSUMER_SECRET = os.getenv("ETRADE_SANDBOX_SECRET")
    API_HOST = "https://apisb.etrade.com"

REQUEST_TOKEN_URL = f"{API_HOST}/oauth/request_token"
ACCESS_TOKEN_URL = f"{API_HOST}/oauth/access_token"
AUTHORIZE_URL = "https://us.etrade.com/e/t/etws/authorize"


def _update_env(path: Path, updates: dict) -> None:
    """Rewrite path, replacing the given KEY=... lines in place (appending any
    that don't exist), leaving every other line untouched."""
    lines = path.read_text().splitlines() if path.exists() else []
    seen = set()
    out = []
    for line in lines:
        stripped = line.strip()
        if "=" in stripped and not stripped.startswith("#"):
            key = stripped.split("=", 1)[0].strip()
            if key in updates:
                out.append(f"{key}={updates[key]}")
                seen.add(key)
                continue
        out.append(line)
    for key, val in updates.items():
        if key not in seen:
            out.append(f"{key}={val}")
    path.write_text("\n".join(out) + "\n", encoding="utf-8")


def main():
    if not (CONSUMER_KEY and CONSUMER_SECRET):
        raise SystemExit(
            f"Missing consumer key/secret for ETRADE_ENV={ENVIRONMENT} -- set "
            f"{'ETRADE_PROD_KEY/SECRET' if ENVIRONMENT == 'production' else 'ETRADE_SANDBOX_KEY/SECRET'} "
            f"in {ENV_PATH}"
        )

    print(f"# E*TRADE OAuth ({ENVIRONMENT}) via {API_HOST}")
    oauth = OAuth1Session(CONSUMER_KEY, client_secret=CONSUMER_SECRET, callback_uri="oob")
    fetch_response = oauth.fetch_request_token(REQUEST_TOKEN_URL)
    resource_owner_key = fetch_response.get("oauth_token")
    resource_owner_secret = fetch_response.get("oauth_token_secret")
    print("Request token OK")
    print("\nOpen this URL in your browser, log in, and approve:")
    print(f"{AUTHORIZE_URL}?key={CONSUMER_KEY}&token={resource_owner_key}\n")
    verifier = input("Paste verifier code here: ").strip()

    oauth = OAuth1Session(
        CONSUMER_KEY, client_secret=CONSUMER_SECRET,
        resource_owner_key=resource_owner_key, resource_owner_secret=resource_owner_secret,
        verifier=verifier,
    )
    access_tokens = oauth.fetch_access_token(ACCESS_TOKEN_URL)
    token = access_tokens.get("oauth_token")
    secret = access_tokens.get("oauth_token_secret")
    if not (token and secret):
        raise SystemExit(f"Access-token exchange returned no tokens: {access_tokens}")

    _update_env(ENV_PATH, {
        "ETRADE_ACCESS_TOKEN": token,
        "ETRADE_ACCESS_TOKEN_SECRET": secret,
    })
    print("\nAccess token OK -- written to etrade.env")
    print(f"  ETRADE_ACCESS_TOKEN={token[:6]}… ({len(token)} chars)")
    print(f"  ETRADE_ACCESS_TOKEN_SECRET={secret[:6]}… ({len(secret)} chars)")
    print("You can now run quote.py / option_chain.py / account.py.")


if __name__ == "__main__":
    main()
