#!/usr/bin/env python3
"""Account summary as JSON: cash, margin / buying power, and open positions
(stocks + options held).

Usage:  python account.py
Set TRADIER_ENV in tradier.env (sandbox|production) and the matching account id.
"""
import json
import re
import sys

from tradier_client import TradierClient

# OCC option symbol: root + YYMMDD + C/P + 8-digit strike (e.g. SPY260116C00500000)
_OCC = re.compile(r"^[A-Z.]{1,6}\d{6}[CP]\d{8}$")


def classify(symbol):
    return "option" if _OCC.match(symbol or "") else "stock"


c = TradierClient()
try:
    bp = c.get_buying_power()
    positions = [
        {
            "symbol": p.get("symbol"),
            "type": classify(p.get("symbol")),
            "quantity": p.get("quantity"),
            "cost_basis": p.get("cost_basis"),
            "date_acquired": p.get("date_acquired"),
        }
        for p in c.get_positions()
    ]
    stocks = [p for p in positions if p["type"] == "stock"]
    options = [p for p in positions if p["type"] == "option"]
    print(json.dumps({
        "environment": c.environment,
        "account_id": c.account_id,
        "buying_power": bp,          # account_type, total_equity/cash, stock/option BP, cash_available
        "positions_count": len(positions),
        "stocks": stocks,
        "options": options,
    }, indent=2, default=str))
except Exception as e:
    print(json.dumps({"error": str(e),
                      "note": "check TRADIER_ENV + the matching account id in tradier.env"}, indent=2))
