#!/usr/bin/env python3
"""Foundation smoke test for the TradeStation integration.

Exercises auth (refresh -> access token), a quote, a bar chart, and a scoped
option-chain stream. If strike counts print, the client is live. Run with a valid
tstation.env in home/tstation_broker/:

    python3 home/tstation_broker/smoke_test_chain.py SPY 10
    python3 home/tstation_broker/smoke_test_chain.py MSFT 6

Args: [symbol] [strike_proximity]  (defaults: SPY 10)
"""
import sys

from tstation_client import TSClient

symbol = (sys.argv[1] if len(sys.argv) > 1 else "SPY").upper()
prox = int(sys.argv[2]) if len(sys.argv) > 2 else 10

c = TSClient()
print(f"→ TradeStation smoke test: env={c.environment} base={c.base_url}  symbol={symbol}")

print("  auth: exchanging refresh_token for access_token …")
assert c._token(), "no access token"
print("  ✓ access token minted")

q = c.get_quote(symbol) or {}
print(f"  ✓ quote {symbol}: last={q.get('Last')} bid={q.get('Bid')} ask={q.get('Ask')}")

bars = c.get_price_history(symbol, unit="Daily", barsback=5)
print(f"  ✓ daily bars: {len(bars)} (last close={bars[-1].get('Close') if bars else None})")

exps = c.get_option_expirations(symbol)
if not exps:
    print(f"  ✗ no option expirations for {symbol} — is it options-enabled?")
    sys.exit(1)
exp = exps[0]
chain = c.get_option_chain(symbol, exp, strike_proximity=prox)
print(f"  ✓ option chain {symbol} {exp}: {len(chain)} rows (±{prox} strikes)")
if chain:
    legs = chain[len(chain) // 2].get("Legs") or [{}]
    o = chain[len(chain) // 2]
    print("    sample:", {"strike": legs[0].get("Strike"), "type": legs[0].get("OptionType"),
                          "delta": o.get("Delta"), "iv": o.get("ImpliedVolatility"),
                          "bid": o.get("Bid"), "ask": o.get("Ask")})
else:
    print("  ✗ EMPTY chain — check the expiration format (MM-DD-YYYY) and token")
    sys.exit(1)
print("✓ OK — the TradeStation path is live")
