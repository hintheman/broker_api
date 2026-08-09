# Schwab (placeholder)

The **production** Schwab integration lives privately in
`tastydaytraders/home/schwab_broker/` (OAuth2 with refresh token, option chains,
price history) and is **not** being reworked here.

**TODO:** add a public `client.py` `SchwabBroker(BrokerClient)` adapter that wraps
that logic and registers in `../factory.py`, plus `examples/` for quote / option
chain / bars — mirroring the Tradier package. Keep all real values out of
`schwab.env` (template only).
