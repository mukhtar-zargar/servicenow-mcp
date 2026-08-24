"""Runtime configuration, loaded from environment variables.

Everything here is per-deployment (per client). Deliberately contains no user
credentials — authentication is per-user OAuth passthrough (see ``auth.py``).
"""

from __future__ import annotations

import os
from dataclasses import dataclass

from dotenv import load_dotenv


@dataclass(frozen=True)
class Settings:
    """Immutable server settings resolved once at startup."""

    instance_url: str
    default_limit: int = 20
    max_limit: int = 100
    request_timeout: float = 30.0
    host: str = "0.0.0.0"
    port: int = 8000

    def clamp_limit(self, requested: int | None) -> int:
        """Clamp a caller-supplied limit into ``[1, max_limit]``."""
        if requested is None:
            return self.default_limit
        return max(1, min(int(requested), self.max_limit))

    @property
    def table_api(self) -> str:
        return f"{self.instance_url}/api/now/table"

    @property
    def stats_api(self) -> str:
        return f"{self.instance_url}/api/now/stats"


def _get_int(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        return int(raw)
    except ValueError as exc:  # pragma: no cover - defensive
        raise RuntimeError(f"Environment variable {name} must be an integer, got {raw!r}") from exc


def load_settings() -> Settings:
    """Build :class:`Settings` from the environment, validating required keys.

    Loads a ``.env`` file from the current working directory first (if
    present), without overriding variables already set in the real
    environment — so container/CI env vars still take precedence.
    """
    load_dotenv(override=False)

    instance_url = os.environ.get("SERVICENOW_INSTANCE_URL", "").strip().rstrip("/")
    if not instance_url:
        raise RuntimeError(
            "SERVICENOW_INSTANCE_URL is required "
            "(e.g. https://devXXXXX.service-now.com)"
        )
    if not instance_url.startswith("https://"):
        raise RuntimeError("SERVICENOW_INSTANCE_URL must be an https:// URL")

    return Settings(
        instance_url=instance_url,
        default_limit=_get_int("SERVICENOW_DEFAULT_LIMIT", 20),
        max_limit=_get_int("SERVICENOW_MAX_LIMIT", 100),
        request_timeout=float(os.environ.get("SERVICENOW_REQUEST_TIMEOUT", "30")),
        host=os.environ.get("HOST", "0.0.0.0"),
        port=_get_int("PORT", 8000),
    )
