"""Broker factory — bots call `get_broker("tradier")` and code against the
`BrokerClient` interface, so switching brokers never touches bot logic."""
from __future__ import annotations

from typing import Callable

from .base import BrokerClient, BrokerError

# name -> zero/kw-arg constructor. Add new brokers here as they're implemented.
_REGISTRY: dict[str, Callable[..., BrokerClient]] = {}


def register(name: str, ctor: Callable[..., BrokerClient]) -> None:
    _REGISTRY[name.lower()] = ctor


def available() -> list[str]:
    return sorted(_REGISTRY)


def get_broker(name: str, **kwargs) -> BrokerClient:
    key = name.lower()
    ctor = _REGISTRY.get(key)
    if ctor is None:
        raise BrokerError(f"Unknown broker '{name}'. Available: {', '.join(available()) or '(none)'}")
    return ctor(**kwargs)


# ── registrations (import lazily to avoid hard deps when unused) ───────────────
def _register_builtins() -> None:
    try:
        from .tradier import TradierBroker
        register("tradier", TradierBroker)
    except Exception:  # pragma: no cover - keep factory usable if one broker's deps are missing
        pass
    # Future: register("tradestation", TradeStationBroker), register("etrade", ...), etc.


_register_builtins()
