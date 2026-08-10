#!/usr/bin/env python3
"""Full greeks (delta, gamma, theta, vega, rho, IVs) for an option chain, as JSON.
Usage:  python greeks.py SPY [YYYY-MM-DD]"""
import json
import sys

from tradier_client import TradierClient

symbol = sys.argv[1] if len(sys.argv) > 1 else "SPY"
c = TradierClient()
exp = sys.argv[2] if len(sys.argv) > 2 else (c.get_option_expirations(symbol) or [None])[0]
if not exp:
    print(json.dumps({"error": f"no expirations for {symbol}"}))
    sys.exit(1)

chain = c.get_option_chain(symbol, exp, greeks=True)
out = []
for o in chain:
    out.append({
        "symbol": o.get("symbol"),
        "underlying": o.get("root_symbol") or symbol,
        "expiration": o.get("expiration_date"),
        "strike": o.get("strike"),
        "option_type": o.get("option_type"),
        "bid": o.get("bid"),
        "ask": o.get("ask"),
        "open_interest": o.get("open_interest"),
        "volume": o.get("volume"),
        # Tradier greeks: delta, gamma, theta, vega, rho, phi,
        # bid_iv, mid_iv, ask_iv, smv_vol, updated_at
        "greeks": o.get("greeks") or {},
    })
print(json.dumps({"symbol": symbol, "expiration": exp, "count": len(out), "options": out},
                 indent=2, default=str))
