#!/usr/bin/env python3
"""Price / bar history as JSON.
Usage:  python price_history.py SPY daily [barsback]     (daily|weekly|monthly)
        python price_history.py SPY 15min [barsback]     (intraday: 1min|5min|15min)

TradeStation barcharts: daily/weekly/monthly map to unit=Daily/Weekly/Monthly;
Nmin maps to unit=Minute,interval=N."""
import json
import sys

from tstation_client import TSClient

symbol = sys.argv[1] if len(sys.argv) > 1 else "SPY"
interval = sys.argv[2] if len(sys.argv) > 2 else "daily"
barsback = int(sys.argv[3]) if len(sys.argv) > 3 else 60

_UNIT = {"daily": "Daily", "weekly": "Weekly", "monthly": "Monthly"}
c = TSClient()
if interval in _UNIT:
    bars = c.get_price_history(symbol, unit=_UNIT[interval], interval=1, barsback=barsback)
else:
    n = int(interval.replace("min", "") or 1)
    bars = c.get_price_history(symbol, unit="Minute", interval=n, barsback=barsback)
print(json.dumps({"symbol": symbol, "interval": interval, "count": len(bars), "bars": bars},
                 indent=2, default=str))
