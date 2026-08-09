"""Sample: quotes.

    python -m brokers.tradier.examples.quote SPY AAPL
"""
import sys

from brokers import get_broker


def main(symbols: list[str]) -> int:
    symbols = symbols or ["SPY"]
    b = get_broker("tradier")  # environment from TRADIER_ENV (default sandbox)
    print(f"# tradier [{b.environment}]")
    for sym, q in b.get_quotes(symbols).items():
        print(f"{sym}: last={q.last} bid={q.bid} ask={q.ask} vol={q.volume}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
