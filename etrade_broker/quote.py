#!/usr/bin/env python3
"""Quote(s) as JSON.  Usage:  python quote.py AAPL [MSFT ...]"""
import json
import sys

from etrade_client import EtradeClient

symbols = sys.argv[1:] or ["AAPL"]
c = EtradeClient()
print(json.dumps(c.get_quote(symbols), indent=2, default=str))
