#!/usr/bin/env python3
"""Account summary as JSON: balances (cash / equity / buying power) and open
positions (stocks + options held).

Usage:  python account.py
Set TSTATION_ENV in tstation.env (sim|live) and the matching account id.
"""
import json

from tstation_client import TSClient

c = TSClient()
try:
    accounts = c.get_accounts()
    balances = c.get_account_balances()
    positions = [
        {
            "symbol": p.get("Symbol"),
            "asset_type": p.get("AssetType"),          # STOCK | STOCKOPTION | ...
            "quantity": p.get("Quantity"),
            "avg_price": p.get("AveragePrice"),
            "market_value": p.get("MarketValue"),
            "unrealized_pl": p.get("UnrealizedProfitLoss"),
        }
        for p in c.get_positions()
    ]
    stocks = [p for p in positions if (p["asset_type"] or "").upper() == "STOCK"]
    options = [p for p in positions if "OPTION" in (p["asset_type"] or "").upper()]
    print(json.dumps({
        "environment": c.environment,
        "account_id": c.account_id,
        "accounts": accounts,
        "balances": balances,        # CashBalance, Equity, BuyingPower, MarketValue, ...
        "positions_count": len(positions),
        "stocks": stocks,
        "options": options,
    }, indent=2, default=str))
except Exception as e:
    print(json.dumps({"error": str(e),
                      "note": "check TSTATION_ENV + the matching account id in tstation.env"}, indent=2))
