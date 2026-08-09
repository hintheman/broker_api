# Shared Broker Library

A common interface so bots integrate against **one** abstraction instead of each
broker's quirks. Bots depend on `BrokerClient` and get a concrete broker from
`get_broker(name)`; swapping brokers never touches bot logic.

```
brokers/
  base.py       # BrokerClient (ABC) + normalized models (Quote, OptionContract, Order…)
  config.py     # safe env loading (real *.env gitignored, *.env.example committed)
  http.py       # shared requests session with retry/backoff (GET-only retries)
  factory.py    # register(name, ctor) / get_broker(name) / available()
  tradier.py    # ✅ implemented (equities + options, sandbox paper + live)
  *.env.example # credential templates — copy to *.env (gitignored) and fill in
```

## Using it from a bot

```python
from brokers import get_broker

broker = get_broker("tradier", environment="sandbox")   # or "production"
q = broker.get_quote("SPY")
print(q.last, q.bid, q.ask)

exps  = broker.get_option_expirations("SPY")
chain = broker.get_option_chain("SPY", exps[0])

# paper order in the sandbox:
res = broker.place_equity_order("SPY", side="buy", quantity=1, order_type="market")
print(res.id, res.status)
```

Check `broker.capabilities` before calling something a broker can't do (e.g.
futures on Tradier) — unsupported methods raise `NotSupportedError`.

## Credentials

Never commit real secrets. Copy the template and fill in the gitignored file:

```bash
cp brokers/tradier.env.example brokers/tradier.env   # then paste your tokens
```

`tradier.env` keys: `TRADIER_ENV` (sandbox|production), `TRADIER_SANDBOX_TOKEN`,
`TRADIER_SANDBOX_ACCOUNT_ID`, `TRADIER_ACCESS_TOKEN`, `TRADIER_ACCOUNT_ID`.

## Quick smoke test

```bash
cd broker_api
python -m brokers.tradier --profile
python -m brokers.tradier --quote SPY AAPL
python -m brokers.tradier --chain SPY
```

## Adding a new broker

1. Create `brokers/<name>.py` with a class subclassing `BrokerClient`; set
   `name`, `capabilities`, and implement the methods it supports.
2. Add a `<name>.env.example` template.
3. Register it in `factory.py`'s `_register_builtins()`.

**Status / roadmap**

| Broker | Status | Notes |
|--------|--------|-------|
| Tradier | ✅ done | Equities + options; sandbox paper + live; simplest auth (bearer token) |
| TradeStation | ⏳ planned | OAuth2 (refresh token); **only broker with futures**; API key pending approval |
| E*TRADE | ⏳ planned | OAuth 1.0a; equities only; tokens expire daily |
| Schwab | ⏳ adapter | Wrap existing `schwab_broker/` (used in production — don't disturb) |
