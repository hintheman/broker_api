"""Sample: price / bar history.

    python -m brokers.tradier.examples.bars SPY 1d
    python -m brokers.tradier.examples.bars SPY 15m
"""
import sys

from brokers import get_broker


def main(argv: list[str]) -> int:
    symbol = argv[0] if argv else "SPY"
    interval = argv[1] if len(argv) > 1 else "1d"
    b = get_broker("tradier")
    df = b.get_bars(symbol, interval, bars=10)
    if df is None or df.empty:
        print(f"no bars for {symbol} {interval}")
        return 1
    print(f"# {symbol} {interval} — last {len(df)} bars:")
    print(df)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
