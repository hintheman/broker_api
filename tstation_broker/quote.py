#!/usr/bin/env python3
"""Quote(s) as JSON.  Usage:  python quote.py SPY [AAPL ...]"""
import json
import sys

from tstation_client import TSClient

symbols = sys.argv[1:] or ["SPY"]
c = TSClient()
print(json.dumps(c.get_quotes(symbols), indent=2, default=str))
