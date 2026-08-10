#!/usr/bin/env python3
"""Option chain (nearest or given expiration) as JSON, greeks included.
Usage:  python option_chain.py SPY [YYYY-MM-DD]"""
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
print(json.dumps({"symbol": symbol, "expiration": exp, "count": len(chain), "options": chain},
                 indent=2, default=str))
