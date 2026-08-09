# TradeStation (planned — API key pending approval)

Auth: **OAuth2** (authorization code + refresh token via `offline_access`).
The **only** broker here that supports **futures** (plus equities/options).
Has a **sim** environment for safe testing.

- Developer portal: https://developer.tradestation.com/
- Auth guide: https://api.tradestation.com/docs/fundamentals/authentication/auth-code/
- Sim base: `https://sim-api.tradestation.com/v3` · Live: `https://api.tradestation.com/v3`

**TODO (once the API key is approved):** add `client.py`
`TradeStationBroker(BrokerClient)` with a refresh-token auth manager (mirror the
Schwab pattern), register in `../factory.py`, add `examples/`. Keep
`tradestation.env` empty (template only).
