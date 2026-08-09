"""Sample: naive dealer gamma exposure (GEX) per strike from the option chain —
the kind of input a gamma-map consumes.

GEX proxy per contract = gamma * open_interest * 100 * spot^2 * 0.01
(calls positive, puts negative), summed per strike. This is a simplified
convention for illustration, not a calibrated dealer model.

    python -m brokers.tradier.examples.gamma SPY
"""
import sys
from collections import defaultdict

from brokers import get_broker


def main(argv: list[str]) -> int:
    symbol = argv[0] if argv else "SPY"
    b = get_broker("tradier")

    spot_q = b.get_quote(symbol)
    spot = (spot_q.last if spot_q else None) or 0.0

    exps = b.get_option_expirations(symbol)
    if not exps:
        print(f"no expirations for {symbol}")
        return 1
    chain = b.get_option_chain(symbol, exps[0])

    gex_by_strike: dict[float, float] = defaultdict(float)
    for c in chain:
        if c.gamma is None or c.open_interest is None:
            continue
        notional = c.gamma * c.open_interest * 100 * (spot ** 2) * 0.01
        gex_by_strike[c.strike] += notional if c.option_type == "call" else -notional

    if not gex_by_strike:
        print("no gamma/OI data (sandbox chains can be sparse — try production env)")
        return 1

    print(f"# {symbol} spot={spot} exp={exps[0]} — top strikes by |GEX|:")
    for strike, gex in sorted(gex_by_strike.items(), key=lambda kv: abs(kv[1]), reverse=True)[:10]:
        print(f"  strike {strike:>8}  GEX={gex:,.0f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
