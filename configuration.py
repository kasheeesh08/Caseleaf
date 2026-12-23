"""Validate local service configuration without printing supplied values."""

import os
import re
from urllib.parse import urlsplit

from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError


class ConfigurationError(ValueError):
    pass


def postgres_url(value):
    try:
        url = make_url(value)
    except (ArgumentError, ValueError):
        raise ConfigurationError(
            "DATABASE_URL must be a PostgreSQL connection URL."
        ) from None
    if (
        url.drivername not in {"postgres", "postgresql", "postgresql+psycopg"}
        or not url.database
    ):
        raise ConfigurationError(
            "DATABASE_URL must include a PostgreSQL database name."
        )
    return url.set(drivername="postgresql+psycopg")


def ollama_address(value):
    try:
        url = urlsplit(value)
        valid = (
            url.scheme == "http"
            and url.hostname
            in {"localhost", "127.0.0.1", "::1", "host.docker.internal"}
            and url.port is not None
            and 1 <= url.port <= 65535
            and url.username is None
            and url.path in {"", "/"}
            and not url.query
            and not url.fragment
        )
    except ValueError:
        valid = False
    if not valid:
        raise ConfigurationError(
            "CASELEAF_OLLAMA_URL must use a local HTTP host and explicit port, without credentials or a path."
        )
    return value.rstrip("/")


def validate_environment(env=None):
    env = os.environ if env is None else env
    if env.get("DATABASE_URL"):
        postgres_url(env["DATABASE_URL"])
    for name in ("CASELEAF_OLLAMA_CPU_ONLY", "CASELEAF_PRODUCT_POLISH"):
        if env.get(name, "") not in {"", "0", "1"}:
            raise ConfigurationError(f"{name} must be 0 or 1.")
    try:
        timeout = float(env.get("CASELEAF_LLM_TIMEOUT") or "60")
    except ValueError:
        timeout = 0
    if not 0 < timeout <= 600:
        raise ConfigurationError(
            "CASELEAF_LLM_TIMEOUT must be greater than 0 and at most 600 seconds."
        )
    if env.get("CASELEAF_OLLAMA_URL"):
        ollama_address(env["CASELEAF_OLLAMA_URL"])
    model = env.get("CASELEAF_MODEL", "").strip()
    if model and not re.fullmatch(r"[A-Za-z0-9._:/-]{1,160}", model):
        raise ConfigurationError(
            "CASELEAF_MODEL must be an installed Ollama model tag or blank."
        )
    if env.get("CASELEAF_DB") and not env["CASELEAF_DB"].strip():
        raise ConfigurationError("CASELEAF_DB must be a SQLite file path or blank.")
