"""Abstract MetadataProvider contract and ProviderRegistry for discovery and profile enrichment."""

from __future__ import annotations

import asyncio
import logging
from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass, field
from typing import Any, Literal

logger = logging.getLogger("centerfold.providers")

ProviderCategory = Literal["celebs", "models", "adult", "reddit"]


@dataclass(slots=True)
class ExternalIdRef:
    """Canonical reference to an external catalog or social handle."""

    provider: str
    external_id: str
    url: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class ProviderSearchResult:
    """Lightweight discovery card / search result returned by a MetadataProvider."""

    provider: str
    category: ProviderCategory
    external_id: str
    display_name: str
    aliases: list[str] = field(default_factory=list)
    thumbnail_url: str | None = None
    country: str | None = None
    summary: str | None = None
    url: str | None = None
    source_urls: list[str] = field(default_factory=list)
    subreddit: str | None = None
    post_title: str | None = None
    score: int | None = None
    resolved_provider: str | None = None
    resolved_external_id: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class ProviderProfile:
    """Rich subject profile returned by MetadataProvider.get_profile()."""

    provider: str
    category: ProviderCategory
    external_id: str
    display_name: str
    aliases: list[str] = field(default_factory=list)
    bio: str = ""
    birthdate: str | None = None
    country: str | None = None
    avatar_url: str | None = None
    cover_url: str | None = None
    external_ids: list[ExternalIdRef] = field(default_factory=list)
    source_urls: list[str] = field(default_factory=list)
    raw_metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["external_ids"] = [ext.to_dict() for ext in self.external_ids]
        return data


class MetadataProvider(ABC):
    """
    Base interface that all Centerfold discovery and enrichment plugins must implement.
    Supports TMDB, StashDB, Reddit Visual Discovery, and future plugins (Babepedia, etc.).
    """

    provider_key: str
    display_name: str
    category: ProviderCategory
    supports_trending: bool = True

    def is_enabled(self) -> bool:
        return True

    def is_configured(self) -> bool:
        return True

    @abstractmethod
    async def search(self, name: str, limit: int = 20) -> list[ProviderSearchResult]:
        """Search the remote catalog by subject name or alias."""

    @abstractmethod
    async def get_profile(self, external_id: str) -> ProviderProfile | None:
        """Fetch full biographical metadata, portrait URL, aliases, and cross-linked external IDs."""

    @abstractmethod
    async def get_trending(self, page: int = 1) -> list[ProviderSearchResult]:
        """Return paginated trending/featured subjects for the Discovery Hub."""


class ProviderRegistry:
    """Registry managing enabled MetadataProvider plugins and concurrent fan-out queries."""

    def __init__(self) -> None:
        self._providers: dict[str, MetadataProvider] = {}

    def register(self, provider: MetadataProvider) -> None:
        key = provider.provider_key.strip().lower()
        if not key:
            raise ValueError("Provider key cannot be empty.")
        self._providers[key] = provider

    def get(self, provider_key: str) -> MetadataProvider | None:
        return self._providers.get(provider_key.strip().lower())

    def active_providers(
        self,
        *,
        category: str | None = None,
        provider_keys: list[str] | None = None,
        exclude_keys: set[str] | None = None,
    ) -> list[MetadataProvider]:
        allowed = {k.strip().lower() for k in provider_keys} if provider_keys else None
        excluded = {k.strip().lower() for k in exclude_keys} if exclude_keys else set()
        results: list[MetadataProvider] = []
        for key, provider in self._providers.items():
            if key in excluded:
                continue
            if allowed is not None and key not in allowed:
                continue
            if category and category != "all" and provider.category != category:
                continue
            if provider.is_enabled() and provider.is_configured():
                results.append(provider)
        return results

    def list_providers(self) -> list[dict[str, Any]]:
        return [
            {
                "provider_key": p.provider_key,
                "display_name": p.display_name,
                "category": p.category,
                "supports_trending": p.supports_trending,
                "enabled": p.is_enabled(),
                "configured": p.is_configured(),
            }
            for p in self._providers.values()
        ]

    async def search_all(
        self,
        name: str,
        *,
        limit: int = 10,
        provider_keys: list[str] | None = None,
        exclude_keys: set[str] | None = None,
    ) -> tuple[list[ProviderSearchResult], list[str]]:
        """Query all enabled providers concurrently and collect results + non-fatal provider warnings."""
        providers = self.active_providers(provider_keys=provider_keys, exclude_keys=exclude_keys)
        if not providers:
            return [], []

        async def _run_one(p: MetadataProvider) -> tuple[str, list[ProviderSearchResult], str | None]:
            try:
                items = await p.search(name, limit=limit)
                return p.provider_key, items, None
            except Exception as exc:
                logger.warning("Provider '%s' search failed for '%s': %s", p.provider_key, name, exc)
                return p.provider_key, [], f"{p.display_name}: {exc}"

        outcomes = await asyncio.gather(*(_run_one(p) for p in providers))
        merged: list[ProviderSearchResult] = []
        warnings: list[str] = []
        for _, items, err in outcomes:
            merged.extend(items)
            if err:
                warnings.append(err)
        return merged, warnings

    async def get_trending_feed(
        self,
        *,
        category: str = "all",
        page: int = 1,
    ) -> tuple[list[ProviderSearchResult], list[str]]:
        """Fetch trending discovery cards across all enabled providers matching the category filter."""
        providers = [
            p
            for p in self.active_providers(category=category)
            if p.supports_trending
        ]
        if not providers:
            return [], []

        async def _run_one(p: MetadataProvider) -> tuple[str, list[ProviderSearchResult], str | None]:
            try:
                items = await p.get_trending(page=page)
                return p.provider_key, items, None
            except Exception as exc:
                logger.warning("Provider '%s' trending fetch failed: %s", p.provider_key, exc)
                return p.provider_key, [], f"{p.display_name}: {exc}"

        outcomes = await asyncio.gather(*(_run_one(p) for p in providers))
        buckets: list[list[ProviderSearchResult]] = []
        warnings: list[str] = []
        for _, items, err in outcomes:
            if items:
                buckets.append(items)
            if err:
                warnings.append(err)

        # Interleave buckets when viewing "all" so every enabled provider is visible above the fold
        interleaved: list[ProviderSearchResult] = []
        max_len = max((len(b) for b in buckets), default=0)
        for idx in range(max_len):
            for bucket in buckets:
                if idx < len(bucket):
                    interleaved.append(bucket[idx])
        return interleaved, warnings
