# Shared Broker Library (`broker_api → brokers → {schwab | tradier | etrade | tradestation}`)

A common interface so bots integrate against **one** abstraction instead of each
broker's quirks. Bots depend on `BrokerClient` and get a concrete broker from
`get_broker(name)`; swapping brokers never touches bot logic.

```
brokers/
  base.py        # BrokerClient (ABC) + normalized models (Quote, OptionContract, Order, Position, Account)
  config.py      # safe env loading (real *.env gitignored, *.env.example committed, values EMPTY in public)
  http.py        # shared requests session with retry/backoff (GET-only retries)
  factory.py     # register(name, ctor) / get_broker(name) / available()
  tradier/       # ✅ implemented
    client.py            # TradierBroker
    tradier.env.example
    examples/            # runnable samples
      quote.py  option_chain.py  bars.py  gamma.py
  schwab/        # placeholder — prod lives private in tastydaytraders/home/schwab_broker
  etrade/        # placeholder
  tradestation/  # placeholder — API key pending approval (only futures-capable broker)
```

## Using it from a bot

```python
from brokers import get_broker

b = get_broker("tradier", environment="sandbox")   # or "production"
print(b.get_quote("SPY"))                            # Quote(last, bid, ask, ...)
b.get_bars("SPY", "15m", bars=100)                   # OHLCV DataFrame
exps  = b.get_option_expirations("SPY")
chain = b.get_option_chain("SPY", exps[0])           # [OptionContract(strike, delta, gamma, ...)]
b.place_equity_order("SPY", side="buy", quantity=1, order_type="market")   # sandbox = paper
```

Check `b.capabilities` before calling something a broker can't do (e.g. futures
on Tradier) — unsupported methods raise `NotSupportedError`.

## Sample code per broker

Each broker ships runnable examples (quote / option chain / bar history / gamma).
For Tradier:

```bash
cd broker_api
python -m brokers.tradier.examples.quote SPY AAPL
python -m brokers.tradier.examples.option_chain SPY
python -m brokers.tradier.examples.bars SPY 15m
python -m brokers.tradier.examples.gamma SPY        # naive dealer GEX per strike
```

## Credentials (public repo keeps values EMPTY)

Copy the template to a gitignored file and fill in locally:

```bash
cp brokers/tradier/tradier.env.example brokers/tradier/tradier.env   # then paste tokens
```
`*.env` is gitignored; only `*.env.example` (empty) is committed.

## `BrokerClient` (here) vs `BrokerRouter` (`home/MarketData.py`)

These are **different layers**, easy to confuse:

- **`BrokerRouter`** (in `tastydaytraders/home/MarketData.py`) is the **legacy,
  data-only** router — it fails over between **Schwab and yfinance** for `fetch_bars`/
  `fetch_quote`. It knows nothing about orders.
- **`BrokerClient` + `get_broker()`** (this package) is the **go-forward, full**
  abstraction — market data **and** trading, one class per broker.

Not reworking `BrokerRouter` now. Longer term it can become a thin data-only view
over `BrokerClient` (or a `get_broker(...).get_bars(...)` call), but that's a
separate migration.

## Adding a new broker

1. `brokers/<name>/client.py` with a class subclassing `BrokerClient`; set `name`,
   `capabilities`, implement supported methods.
2. `brokers/<name>/<name>.env.example` (empty) + `examples/`.
3. Register in `factory.py`'s `_register_builtins()`.

**Status**

| Broker | Status | Notes |
|--------|--------|-------|
| Tradier | ✅ done | Equities + options; sandbox paper + live; quotes, bars, chains, gamma, orders |
| TradeStation | ⏳ pending | OAuth2; **only futures-capable**; API key pending approval |
| E*TRADE | ⏳ planned | OAuth 1.0a; equities only; daily-expiring tokens |
| Schwab | ⏳ adapter | Wrap existing private `home/schwab_broker/` (don't disturb prod) |
