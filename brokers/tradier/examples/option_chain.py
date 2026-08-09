"""Sample: option chain for the nearest expiration.

    python -m brokers.tradier.examples.option_chain SPY
"""
import sys

from brokers import get_broker


def main(argv: list[str]) -> int:
    symbol = argv[0] if argv else "SPY"
    b = get_broker("tradier")
    exps = b.get_option_expirations(symbol)
    if not exps:
        print(f"no expirations for {symbol}")
        return 1
    exp = exps[0]
    chain = b.get_option_chain(symbol, exp)
    print(f"# {symbol} {exp} — {len(chain)} contracts (first 8):")
    for c in chain[:8]:
        print(f"  {c.option_type:4} {c.strike:>8}  bid={c.bid} ask={c.ask} "
              f"delta={c.delta} gamma={c.gamma} oi={c.open_interest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
