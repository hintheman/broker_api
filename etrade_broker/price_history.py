#!/usr/bin/env python3
"""Price / bar history as JSON.

NOTE: E*TRADE's API has NO historical-candle endpoint (its Market API is
quote / optionchains / optionexpiredate / lookup only). To keep the toolset
complete, this sources bars from yfinance -- it is NOT E*TRADE data. For real
broker history use the Schwab or Tradier price_history tools.

Usage:  python price_history.py AAPL 1d      (yfinance interval: 1d / 60m / 15m ...)
"""
import json
import sys

symbol = sys.argv[1] if len(sys.argv) > 1 else "AAPL"
interval = sys.argv[2] if len(sys.argv) > 2 else "1d"

try:
    import yfinance as yf

    period = "1y" if interval == "1d" else "60d"
    df = yf.Ticker(symbol).history(period=period, interval=interval).rename(columns=str.lower).tail(10)
    cols = [c for c in ("open", "high", "low", "close", "volume") if c in df.columns]
    bars = [{"datetime": str(idx), **{c: row[c] for c in cols}} for idx, row in df.iterrows()]
    print(json.dumps({
        "symbol": symbol, "interval": interval,
        "source": "yfinance (E*TRADE API has no history endpoint)",
        "count": len(bars), "bars": bars,
    }, indent=2, default=str))
except Exception as e:
    print(json.dumps({"error": str(e),
                      "note": "E*TRADE has no native price history; yfinance fallback failed"}, indent=2))
