#!/usr/bin/env python3
"""Price / bar history as JSON.
Usage:  python price_history.py SPY daily     (daily|weekly|monthly)
        python price_history.py SPY 15min     (intraday timesales: 1min|5min|15min)"""
import json
import sys

from tradier_client import TradierClient

symbol = sys.argv[1] if len(sys.argv) > 1 else "SPY"
interval = sys.argv[2] if len(sys.argv) > 2 else "daily"
c = TradierClient()
if interval in ("daily", "weekly", "monthly"):
    bars = c.get_price_history(symbol, interval)
else:
    bars = c.get_timesales(symbol, interval)
print(json.dumps({"symbol": symbol, "interval": interval, "count": len(bars), "bars": bars},
                 indent=2, default=str))
