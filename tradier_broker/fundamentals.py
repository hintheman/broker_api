#!/usr/bin/env python3
"""Fundamentals as JSON (BETA — production/funded accounts only; not sandbox).

Tradier provides ratios (P/E, PEG, ...) + statistics. It does NOT provide
IV rank/percentile, historical volatility, or CAGR(3y) — compute those from
price history or keep the existing fundamentals pipeline for them.

Usage:  python fundamentals.py AAPL [ratios|statistics|company|financials|dividends]
Tip:    run with TRADIER_ENV=production (fundamentals usually 404/401 on sandbox).
Note:   This needs production environment, sandbox will error out.  
"""
import json
import sys

from tradier_client import TradierClient

symbol = sys.argv[1] if len(sys.argv) > 1 else "AAPL"
kind = sys.argv[2] if len(sys.argv) > 2 else "ratios"
c = TradierClient()
try:
    print(json.dumps(c.get_fundamentals(kind, symbol), indent=2, default=str))
except Exception as e:
    print(json.dumps({
        "error": str(e),
        "note": "Tradier fundamentals are BETA and generally require a production/funded "
                "account (not sandbox). IV rank/percentile, HV and CAGR are never provided "
                "by Tradier regardless.",
    }, indent=2))
