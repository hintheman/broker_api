#!/usr/bin/env python3
"""Quote(s) as JSON.  Usage:  python quote.py SPY [AAPL ...]"""
import json
import sys

from tradier_client import TradierClient

symbols = sys.argv[1:] or ["SPY"]
c = TradierClient()
print(json.dumps(c.get_quotes(symbols), indent=2, default=str))
