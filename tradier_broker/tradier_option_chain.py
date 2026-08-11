#!/usr/bin/env python3
"""Tradier option-chain client with a Schwab-compatible interface
(fetch_option_chain + normalize_chain) so gamma-map -- and any consumer that
speaks the SchwabOptionChainClient shape -- can use Tradier via --broker tradier.

Tradier greeks (delta/gamma/theta/vega + IV) come from ORATS. Production is
real-time; sandbox is delayed. Index options (e.g. SPX) require that your
Tradier account has index-option access. No futures.

Rows are emitted in Schwab's normalized shape (putCall/strikePrice/gamma/
delta/openInterest/totalVolume/volatility/...) so OptionContract.from_schwab
and nearest_by_delta work unchanged.
"""
import datetime as _dt

try:
    from home.tradier_broker.tradier_client import TradierClient
except ImportError:  # when home/tradier_broker is on sys.path directly
    from tradier_client import TradierClient


def _f(v):
    try:
        return float(v) if v not in (None, "") else None
    except (TypeError, ValueError):
        return None


def _i(v):
    f = _f(v)
    return int(f) if f is not None else None


def _trim(rows, spot, n):
    """Keep the n nearest strikes below and n above spot (per side)."""
    below = sorted([r for r in rows if r["strikePrice"] is not None and r["strikePrice"] <= spot],
                   key=lambda r: spot - r["strikePrice"])[:n]
    above = sorted([r for r in rows if r["strikePrice"] is not None and r["strikePrice"] > spot],
                   key=lambda r: r["strikePrice"] - spot)[:n]
    return below + above


class TradierOptionChainClient:
    def __init__(self, debug=False, environment=None):
        self.debug = debug
        self._client = TradierClient(environment=environment)

    def ensure_token(self):
        return  # bearer token loaded at construction; no OAuth refresh needed

    def fetch_option_chain(self, symbol, dte_min=0, dte_max=60, strikes=None):
        today = _dt.date.today()
        wanted = []
        for e in self._client.get_option_expirations(symbol):
            try:
                d = (_dt.date.fromisoformat(e) - today).days
            except (TypeError, ValueError):
                continue
            if dte_min <= d <= dte_max:
                wanted.append((e, d))
        if not wanted:
            raise ValueError(f"Tradier: no {symbol} expirations in {dte_min}-{dte_max} DTE window")
        q = self._client.get_quote(symbol) or {}
        spot = _f(q.get("last")) or _f(q.get("close"))
        contracts = []
        for e, d in wanted:
            for o in self._client.get_option_chain(symbol, e, greeks=True):
                contracts.append((d, o))
        if not contracts:
            raise ValueError(f"Tradier: empty {symbol} chain in {dte_min}-{dte_max} DTE window")
        return {"symbol": symbol, "spot": spot, "contracts": contracts, "strikes": strikes}

    def normalize_chain(self, symbol, payload):
        spot = payload.get("spot")
        calls, puts = [], []
        for d, o in payload.get("contracts", []):
            row = self._to_schwab_row(o, d)
            (calls if row["putCall"] == "CALL" else puts).append(row)
        strikes = payload.get("strikes")
        n = None if strikes in (None, "all", "") else int(strikes)
        if n and spot:
            calls = _trim(calls, spot, n)
            puts = _trim(puts, spot, n)
        return {"underlying": {"underlyingPrice": spot}, "calls": calls, "puts": puts}

    @staticmethod
    def _to_schwab_row(o, dte):
        g = o.get("greeks") or {}
        otype = "CALL" if o.get("option_type") == "call" else "PUT"
        return {
            "putCall": otype,
            "expirationDate": o.get("expiration_date"),
            "daysToExpiration": dte,
            "strikePrice": _f(o.get("strike")),
            "gamma": _f(g.get("gamma")),
            "delta": _f(g.get("delta")),
            "vega": _f(g.get("vega")),
            "theta": _f(g.get("theta")),
            "volatility": _f(g.get("mid_iv") or g.get("smv_vol")),
            "openInterest": _i(o.get("open_interest")),
            "totalVolume": _i(o.get("volume")),
            "bid": _f(o.get("bid")),
            "ask": _f(o.get("ask")),
            "multiplier": 100,
        }
