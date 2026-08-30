#!/usr/bin/env python3
"""Full greeks (delta, gamma, theta, vega, rho, IV) for an option chain, as JSON.

  python greeks.py SPY                    # nearest expiration, +/-10 strikes
  python greeks.py SPY -e 09-19-2026      # specific expiration (MM-DD-YYYY)
  python greeks.py SPY --dte 20 -p 25     # nearest listed expiration ~20 DTE, +/-25 strikes

TradeStation returns greeks inline on each streamed chain row (Delta, Gamma, Theta,
Vega, Rho, ImpliedVolatility) with a Legs[] array carrying StrikePrice / OptionType /
Symbol."""
import argparse
import datetime as dt
import json

from tstation_client import TSClient


def _dte(exp, today):
    for fmt in ("%m-%d-%Y", "%Y-%m-%d"):
        try:
            return (dt.datetime.strptime(exp[:10], fmt).date() - today).days
        except (TypeError, ValueError):
            continue
    return None


def _pick_expiration(client, symbol, target_dte):
    exps = client.get_option_expirations(symbol)
    if not exps:
        return None
    if target_dte is None:
        return exps[0]
    today = dt.date.today()
    return min(exps, key=lambda e: abs((_dte(e, today) if _dte(e, today) is not None else 9999) - target_dte))


def _leg(o, *keys):
    legs = o.get("Legs") or []
    if not legs:
        return None
    for k in keys:
        if legs[0].get(k) is not None:
            return legs[0].get(k)
    return None


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("symbol", nargs="?", default="SPY")
    ap.add_argument("-e", "--expiration", help="specific expiration, MM-DD-YYYY")
    ap.add_argument("--dte", type=int, help="target days-to-expiration; picks the nearest listed")
    ap.add_argument("-p", "--proximity", type=int, default=10, help="+/- strikes around ATM (default 10)")
    a = ap.parse_args()

    c = TSClient()
    exp = a.expiration or _pick_expiration(c, a.symbol, a.dte)
    if not exp:
        print(json.dumps({"error": f"no expirations for {a.symbol}"}))
        return 1

    chain = c.get_option_chain(a.symbol, exp, strike_proximity=a.proximity)
    out = []
    for o in chain:
        out.append({
            "symbol": _leg(o, "Symbol"),
            "underlying": a.symbol,
            "expiration": exp,
            "strike": _leg(o, "StrikePrice", "Strike"),
            "option_type": _leg(o, "OptionType"),
            "bid": o.get("Bid"),
            "ask": o.get("Ask"),
            "last": o.get("Last"),
            "open_interest": o.get("DailyOpenInterest") or o.get("OpenInterest"),
            "volume": o.get("Volume"),
            "greeks": {
                "delta": o.get("Delta"),
                "gamma": o.get("Gamma"),
                "theta": o.get("Theta"),
                "vega": o.get("Vega"),
                "rho": o.get("Rho"),
                "iv": o.get("ImpliedVolatility"),
            },
        })
    print(json.dumps({"symbol": a.symbol, "expiration": exp, "count": len(out), "options": out},
                     indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
