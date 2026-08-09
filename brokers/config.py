"""Env-file loading for brokers.

Real credentials live in gitignored `*.env` files next to the broker module;
`*.env.example` templates are committed. Never commit a real `*.env`.
"""
from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

from .base import BrokerError


def load_env(env_file: str, *, base_dir: Path | None = None) -> Path:
    """Load `env_file` into os.environ. Returns the resolved path. Missing
    files are tolerated (values may already be in the environment / deployment)."""
    base = base_dir or Path(__file__).resolve().parent
    path = (base / env_file) if not os.path.isabs(env_file) else Path(env_file)
    if path.exists():
        load_dotenv(path, override=False)
    return path


def get(key: str, default: str | None = None) -> str | None:
    val = os.getenv(key, default)
    return val.strip() if isinstance(val, str) else val


def require(key: str) -> str:
    val = get(key)
    if not val:
        raise BrokerError(
            f"Missing required config '{key}'. Set it in the broker's .env "
            f"(copy the .env.example template) or the environment."
        )
    return val
