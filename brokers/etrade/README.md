# E*TRADE (planned)

Auth: **OAuth 1.0a**; access tokens **expire daily** (midnight ET). Approved for
**equities** (no futures). A prototype lives in
`tastydaytraders/home/etrade_broker/`.

**TODO:** add `client.py` `EtradeBroker(BrokerClient)` + register in
`../factory.py`, plus `examples/`. Keep `etrade.env` empty (template only).
