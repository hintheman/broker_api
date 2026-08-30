#!/usr/bin/env python3
"""TradeStation option-chain client with the Schwab-compatible interface
(fetch_option_chain + normalize_chain) so gamma-map -- and any consumer that
speaks the SchwabOptionChainClient shape -- can use TradeStation via
--broker tstation.

TradeStation streams chains (there is no snapshot endpoint) and returns greeks
inline (Delta/Gamma/Theta/Vega/Rho/ImpliedVolatility). Rows are emitted in
Schwab's normalized shape (putCall/strikePrice/gamma/delta/openInterest/
totalVolume/volatility/...) so OptionContract.from_schwab and nearest_by_delta
work unchanged.

FIELD NAMES from the stream are validated against real output by
smoke_test_chain.py -- if a downstream number comes back empty/zero, run that
first and adjust _to_schwab_row's field map here in one place.
"""
import datetime as _dt

try:
    from home.tstation_broker.tstation_client import TSClient
except ImportError:  # when home/tstation_broker is on sys.path directly
    from tstation_client import TSClient

# Index options need TWO different symbols on TradeStation:
#   - the OPTIONS underlying is the PM-settled weekly root ($SPXW.X / $NDXP.X),
#     which carries the daily/0DTE expirations ($SPX.X only has AM monthlies);
#   - the SPOT/quote comes from the index level symbol ($SPX.X / $NDX.X), since
#     the options root itself doesn't return an index quote.
# Confirmed via get_option_expirations probe: $SPXW.X -> 41 exps incl dailies,
# $SPX.X -> 19 monthly-only; likewise $NDXP.X vs $NDX.X. (RUT/XSP/VIX are best-guess.)
_OPTION_UNDERLYING_MAP = {
    "SPX": "$SPXW.X", "SPXW": "$SPXW.X", "NDX": "$NDXP.X", "NDXP": "$NDXP.X",
    "RUT": "$RUTW.X", "XSP": "$XSP.X", "VIX": "$VIX.X",
}
_QUOTE_SYMBOL_MAP = {
    "SPX": "$SPX.X", "SPXW": "$SPX.X", "NDX": "$NDX.X", "NDXP": "$NDX.X",
    "RUT": "$RUT.X", "XSP": "$XSP.X", "VIX": "$VIX.X",
}


def _opt_underlying(symbol):
    return _OPTION_UNDERLYING_MAP.get((symbol or "").strip().upper(), symbol)


def _quote_symbol(symbol):
    return _QUOTE_SYMBOL_MAP.get((symbol or "").strip().upper(), symbol)


def _f(v):
    try:
        return float(v) if v not in (None, "") else None
    except (TypeError, ValueError):
        return None


def _i(v):
    f = _f(v)
    return int(f) if f is not None else None


def _dte(exp, today):
    """TradeStation expirations are MM-DD-YYYY (also tolerate ISO YYYY-MM-DD)."""
    for fmt in ("%m-%d-%Y", "%Y-%m-%d", "%m/%d/%Y"):
        try:
            return (_dt.datetime.strptime(exp[:10], fmt).date() - today).days
        except (TypeError, ValueError):
            continue
    return None


def _trim(rows, spot, n):
    below = sorted([r for r in rows if r["strikePrice"] is not None and r["strikePrice"] <= spot],
                   key=lambda r: spot - r["strikePrice"])[:n]
    above = sorted([r for r in rows if r["strikePrice"] is not None and r["strikePrice"] > spot],
                   key=lambda r: r["strikePrice"] - spot)[:n]
    return below + above


class TSStationOptionChainClient:
    def __init__(self, debug=False, environment=None):
        self.debug = debug
        self._client = TSClient(environment=environment)

    def ensure_token(self):
        self._client.auth.get_token()  # warm/verify the OAuth token up front

    def fetch_option_chain(self, symbol, dte_min=0, dte_max=60, strikes=None, target_dte=None):
        opt_sym = _opt_underlying(symbol)   # options root (weekly, has dailies)
        quote_sym = _quote_symbol(symbol)   # index level for spot
        today = _dt.date.today()
        wanted = []
        for e in self._client.get_option_expirations(opt_sym):
            d = _dte(e, today)
            if d is not None and dte_min <= d <= dte_max:
                wanted.append((e, d))
        if not wanted:
            raise ValueError(f"TradeStation: no {symbol} ({opt_sym}) expirations in {dte_min}-{dte_max} DTE window")

        # Streaming one chain per expiration is the dominant cost, and a caller that
        # widened its window (e.g. gamma-map's +/-4d) still uses only the expiration
        # nearest its target. If we know that target, stream just that one -- for SPX
        # 0DTE this is ~5x fewer streams (daily expirations flood the window).
        if target_dte is not None and len(wanted) > 1:
            wanted = [min(wanted, key=lambda ed: abs(ed[1] - target_dte))]

        q = (self._client.get_quotes([quote_sym]) or {}).get(quote_sym) or {}
        spot = _f(q.get("Last")) or _f(q.get("Close")) or _f(q.get("PreviousClose"))

        # gamma-map passes strikes as a count ("60") or "all". A count maps to the
        # stream's strikeProximity (± strikes around ATM); "all" streams the full chain.
        prox = None
        s = str(strikes).strip().lower() if strikes is not None else ""
        if s and s not in ("all", ""):
            try:
                prox = int(float(s))
            except ValueError:
                prox = None

        contracts = []
        for e, d in wanted:
            for o in self._client.get_option_chain(opt_sym, e, strike_proximity=prox):
                contracts.append((d, e, o))
        if not contracts:
            raise ValueError(f"TradeStation: empty {symbol} chain in {dte_min}-{dte_max} DTE window")
        return {"symbol": symbol, "spot": spot, "contracts": contracts, "strikes": strikes}

    def normalize_chain(self, symbol, payload):
        spot = payload.get("spot")
        calls, puts = [], []
        for d, e, o in payload.get("contracts", []):
            row = self._to_schwab_row(o, d, e)
            if row["strikePrice"] is None:
                continue
            (calls if row["putCall"] == "CALL" else puts).append(row)
        strikes = payload.get("strikes")
        n = None if (strikes is None or (isinstance(strikes, str) and strikes.strip().lower() in ("all", ""))) else int(float(strikes))
        if n and spot:
            calls = _trim(calls, spot, n)
            puts = _trim(puts, spot, n)
        return {"underlying": {"underlyingPrice": spot}, "calls": calls, "puts": puts}

    @staticmethod
    def _to_schwab_row(o, dte, expiration):
        # A streamed chain row is a (single-leg) spread: greeks at the top level,
        # strike/type/expiration on the leg. Field names vary slightly by API
        # version, so probe the common variants.
        leg = (o.get("Legs") or [{}])[0]
        otype_raw = (leg.get("OptionType") or o.get("Side") or o.get("OptionType") or "").upper()
        otype = "CALL" if otype_raw.startswith("C") else "PUT"
        strike = _f(leg.get("StrikePrice"))
        if strike is None:
            strike = _f(leg.get("Strike"))
        if strike is None and o.get("Strikes"):
            strike = _f((o.get("Strikes") or [None])[0])
        return {
            "putCall": otype,
            "expirationDate": leg.get("ExpirationDate") or expiration,
            "daysToExpiration": dte,
            "strikePrice": strike,
            "gamma": _f(o.get("Gamma")),
            "delta": _f(o.get("Delta")),
            "vega": _f(o.get("Vega")),
            "theta": _f(o.get("Theta")),
            "volatility": _f(o.get("ImpliedVolatility")),
            "openInterest": _i(o.get("DailyOpenInterest") or leg.get("DailyOpenInterest") or o.get("OpenInterest")),
            "totalVolume": _i(o.get("Volume")),
            "bid": _f(o.get("Bid")),
            "ask": _f(o.get("Ask")),
            "multiplier": 100,
        }
