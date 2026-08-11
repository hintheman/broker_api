#!/usr/bin/env python3
"""Account summary as JSON: balances + positions for each account.
Usage:  python account.py
(Set ETRADE_ENV + a current access token in etrade.env; tokens expire daily.)"""
import json
import sys

from etrade_client import EtradeClient

c = EtradeClient()
out = {"environment": c.environment, "accounts": []}
try:
    for account_id, key in c.account_id_keys():
        entry = {"accountId": account_id, "accountIdKey": key}
        try:
            entry["balance"] = c.get_balance(key)
        except Exception as e:
            entry["balance_error"] = str(e)
        try:
            entry["portfolio"] = c.get_portfolio(key)
        except Exception as e:
            entry["portfolio_error"] = str(e)
        out["accounts"].append(entry)
    print(json.dumps(out, indent=2, default=str))
except Exception as e:
    print(json.dumps({"error": str(e)}, indent=2))
