"""Abstract ExternalIntegration contract, registry, and safe self-hosted URL validation."""

from __future__ import annotations

import ipaddress
import re
from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass, field
from typing import Any
from urllib.parse import urlparse

_CONTROL_CHARS_RE = re.compile(r"[\x00-\x1f\x7f]")
_BLOCKED_METADATA_HOSTS = frozenset({
    "169.254.169.254",
    "169.254.170.2",
    "metadata.google.internal",
    "metadata.goog",
    "fd00:ec2::254",
})


def validate_integration_url(raw_url: str, *, service_name: str = "Integration") -> str:
    """
    Validate a self-hosted integration base URL (e.g. http://stash:9999 or https://whisparr.lan).
    Allows LAN and Docker internal service hostnames while strictly enforcing http(s) schemes
    and blocking cloud instance metadata addresses.
    """
    cleaned = (raw_url or "").strip().rstrip("/")
    if not cleaned:
        return ""
    if _CONTROL_CHARS_RE.search(cleaned):
        raise ValueError(f"{service_name} URL contains invalid control characters.")

    parsed = urlparse(cleaned)
    if parsed.scheme.lower() not in ("http", "https"):
        raise ValueError(f"{service_name} URL must start with http:// or https://.")
    if not parsed.hostname:
        raise ValueError(f"{service_name} URL must include a valid hostname.")
    if parsed.username or parsed.password:
        raise ValueError(f"Do not embed credentials in the {service_name} URL; use the API key field instead.")

    host = parsed.hostname.lower().strip("[]")
    if host in _BLOCKED_METADATA_HOSTS:
        raise ValueError(f"{service_name} URL host '{host}' is not permitted.")
    try:
        ip = ipaddress.ip_address(host)
        if ip.is_link_local:
            raise ValueError(f"{service_name} URL cannot target link-local address '{host}'.")
    except ValueError as exc:
        # Non-IP hostname is valid (e.g., stash, whisparr.local); re-raise explicit link-local errors.
        if "link-local" in str(exc):
            raise

    return cleaned


@dataclass(slots=True)
class IntegrationTestResult:
    """Result returned by ExternalIntegration.test_connection()."""

    integration_key: str
    ok: bool
    message: str
    version: str | None = None
    latency_ms: int | None = None
    details: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class ExternalIntegration(ABC):
    """Base interface for optional self-hosted companion integrations (Stash, Whisparr, etc.)."""

    integration_key: str
    display_name: str

    @abstractmethod
    def is_enabled(self) -> bool:
        """Return True when this integration is enabled in Settings."""

    @abstractmethod
    def is_configured(self) -> bool:
        """Return True when a valid base URL (and required credentials) are configured."""

    @abstractmethod
    async def test_connection(
        self,
        *,
        url_override: str | None = None,
        api_key_override: str | None = None,
    ) -> IntegrationTestResult:
        """Verify connectivity and authentication against the remote service."""


class IntegrationRegistry:
    """Registry of external companion integrations."""

    def __init__(self) -> None:
        self._integrations: dict[str, ExternalIntegration] = {}

    def register(self, integration: ExternalIntegration) -> None:
        key = integration.integration_key.strip().lower()
        if not key:
            raise ValueError("Integration key cannot be empty.")
        self._integrations[key] = integration

    def get(self, integration_key: str) -> ExternalIntegration | None:
        return self._integrations.get(integration_key.strip().lower())

    def list_integrations(self) -> list[dict[str, Any]]:
        return [
            {
                "integration_key": item.integration_key,
                "display_name": item.display_name,
                "enabled": item.is_enabled(),
                "configured": item.is_configured(),
            }
            for item in self._integrations.values()
        ]
