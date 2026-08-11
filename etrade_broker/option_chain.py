#!/usr/bin/env python3
"""Option chain as JSON. Usage:  python option_chain.py AAPL [YYYY-MM-DD]
Without a date, uses the nearest expiration from optionexpiredate."""
import json
import sys

from etrade_client import EtradeClient

symbol = sys.argv[1] if len(sys.argv) > 1 else "AAPL"
c = EtradeClient()

y = m = d = None
if len(sys.argv) > 2:
    y, m, d = (int(x) for x in sys.argv[2].split("-"))
else:
    exp = c.get_option_expirations(symbol)
    dates = ((exp.get("OptionExpireDateResponse") or {}).get("ExpirationDate"))
    dates = dates if isinstance(dates, list) else ([dates] if dates else [])
    if dates:
        first = dates[0]
        y, m, d = int(first["year"]), int(first["month"]), int(first["day"])

print(json.dumps(c.get_option_chain(symbol, y, m, d), indent=2, default=str))
