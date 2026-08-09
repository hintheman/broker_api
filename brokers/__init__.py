"""Shared broker library.

Bots depend on the `BrokerClient` interface and obtain a concrete broker via
`get_broker(name)`:

    from brokers import get_broker
    tradier = get_broker("tradier", environment="sandbox")
    print(tradier.get_quote("SPY"))

See brokers/README.md for how to add a new broker.
"""
from .base import (
    Account,
    BrokerClient,
    BrokerError,
    Capabilities,
    NotSupportedError,
    OptionContract,
    OrderResult,
    Position,
    Quote,
)
from .factory import available, get_broker, register

__all__ = [
    "Account",
    "BrokerClient",
    "BrokerError",
    "Capabilities",
    "NotSupportedError",
    "OptionContract",
    "OrderResult",
    "Position",
    "Quote",
    "available",
    "get_broker",
    "register",
]
