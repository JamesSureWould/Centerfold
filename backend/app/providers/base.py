"""Abstract MetadataProvider contract, DiscoverFilters, and ProviderRegistry for discovery and enrichment."""

from __future__ import annotations

import asyncio
import logging
from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass, field
from datetime import date
from typing import Any, Literal

logger = logging.getLogger("centerfold.providers")

ProviderCategory = Literal["celebs", "models", "adult", "reddit"]
GenderFilter = Literal["any", "female", "male", "non_binary"]
DiscoverSort = Literal["trending", "newest", "scene_count", "upvotes"]
RedditTimeframe = Literal["day", "week", "month", "year"]


def compute_age_from_birthdate(birthdate: str | None, *, today: date | None = None) -> int | None:
    """Parse YYYY-MM-DD (or YYYY) birthdates into whole years of age, returning None if invalid."""
    if not birthdate or not isinstance(birthdate, str):
        return None
    cleaned = birthdate.strip()
    if not cleaned:
        return None
    ref = today or date.today()
    parts = cleaned.split("-")
    try:
        year = int(parts[0])
        if year < 1900 or year > ref.year:
            return None
        month = int(parts[1]) if len(parts) >= 2 and parts[1].isdigit() else 6
        day = int(parts[2][:2]) if len(parts) >= 3 and parts[2][:2].isdigit() else 15
        month = max(1, min(12, month))
        day = max(1, min(28, day))
        born = date(year, month, day)
    except (ValueError, TypeError):
        return None

    years = ref.year - born.year - ((ref.month, ref.day) < (born.month, born.day))
    return years if 0 <= years <= 125 else None


def normalize_gender_value(raw: Any) -> str | None:
    """Normalize TMDB numeric gender codes and StashDB/text gender values to female|male|non_binary."""
    if raw is None:
        return None
    if isinstance(raw, int):
        return {1: "female", 2: "male", 3: "non_binary"}.get(raw)
    text = str(raw).strip().lower()
    if not text or text in ("unknown", "unset", "none", "0"):
        return None
    if text in ("female", "f", "woman", "transgender_female", "trans_female", "1"):
        return "female"
    if text in ("male", "m", "man", "transgender_male", "trans_male", "2"):
        return "male"
    if text in ("non_binary", "non-binary", "nonbinary", "intersex", "other", "3"):
        return "non_binary"
    return None


@dataclass(slots=True)
class DiscoverFilters:
    """Optional cross-provider and provider-specific filters applied to Discover feeds and Boards."""

    providers: list[str] | None = None
    gender: GenderFilter = "any"
    min_age: int | None = None
    max_age: int | None = None
    min_scenes: int | None = None
    min_upvotes: int | None = None
    reddit_timeframe: RedditTimeframe | None = None
    subreddits: list[str] | None = None
    sort_by: DiscoverSort | None = None

    def is_active(self) -> bool:
        return bool(
            (self.providers and len(self.providers) > 0)
            or self.gender != "any"
            or self.min_age is not None
            or self.max_age is not None
            or self.min_scenes is not None
            or self.min_upvotes is not None
            or self.reddit_timeframe is not None
            or (self.subreddits and len(self.subreddits) > 0)
            or self.sort_by is not None
        )

    def matches_card(self, card: "ProviderSearchResult") -> bool:
        """Apply unified post-fetch filter invariants against a normalized ProviderSearchResult."""
        if self.providers:
            allowed = {p.strip().lower() for p in self.providers if p.strip()}
            if allowed and card.provider.lower() not in allowed:
                return False

        if self.gender != "any":
            # Reddit posts without resolved gender stay excluded only if gender was explicitly requested
            # and the card didn't match; if card has no gender metadata, exclude when strict gender filter is on.
            if card.gender != self.gender:
                return False

        if self.min_age is not None:
            if card.age is None or card.age < self.min_age:
                return False

        if self.max_age is not None:
            if card.age is None or card.age > self.max_age:
                return False

        if self.min_scenes is not None and self.min_scenes > 0:
            if card.provider == "stashdb":
                if card.scene_count is None or card.scene_count < self.min_scenes:
                    return False

        if self.min_upvotes is not None and self.min_upvotes > 0:
            if card.provider == "reddit":
                if card.score is None or card.score < self.min_upvotes:
                    return False

        if self.subreddits and card.provider == "reddit":
            allowed_subs = {s.strip().lower().removeprefix("r/") for s in self.subreddits if s.strip()}
            if allowed_subs and (card.subreddit or "").lower() not in allowed_subs:
                return False

        return True

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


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
    gender: str | None = None
    birthdate: str | None = None
    age: int | None = None
    scene_count: int | None = None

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
    Supports TMDB, StashDB, Babepedia, Reddit Visual Discovery, and future plugins.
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
    async def search(
        self,
        name: str,
        limit: int = 20,
        filters: DiscoverFilters | None = None,
    ) -> list[ProviderSearchResult]:
        """Search the remote catalog by subject name or alias."""

    @abstractmethod
    async def get_profile(self, external_id: str) -> ProviderProfile | None:
        """Fetch full biographical metadata, portrait URL, aliases, and cross-linked external IDs."""

    @abstractmethod
    async def get_trending(
        self,
        page: int = 1,
        filters: DiscoverFilters | None = None,
    ) -> list[ProviderSearchResult]:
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
        allowed = {k.strip().lower() for k in provider_keys if k.strip()} if provider_keys else None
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
        filters: DiscoverFilters | None = None,
    ) -> tuple[list[ProviderSearchResult], list[str]]:
        """Query all enabled providers concurrently and collect results + non-fatal provider warnings."""
        effective_keys = provider_keys or (filters.providers if filters and filters.providers else None)
        providers = self.active_providers(provider_keys=effective_keys, exclude_keys=exclude_keys)
        if not providers:
            return [], []

        async def _run_one(p: MetadataProvider) -> tuple[str, list[ProviderSearchResult], str | None]:
            try:
                try:
                    items = await p.search(name, limit=limit, filters=filters)
                except TypeError:
                    items = await p.search(name, limit=limit)
                if filters is not None:
                    items = [item for item in items if filters.matches_card(item)]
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
        filters: DiscoverFilters | None = None,
    ) -> tuple[list[ProviderSearchResult], list[str]]:
        """Fetch trending discovery cards across all enabled providers matching category & filter constraints."""
        provider_keys = filters.providers if (filters and filters.providers) else None
        # When explicit providers are selected (e.g. by a Discover Board), do not let category override them
        effective_category = "all" if provider_keys else category
        providers = [
            p
            for p in self.active_providers(category=effective_category, provider_keys=provider_keys)
            if p.supports_trending
        ]
        if not providers:
            return [], []

        async def _run_one(p: MetadataProvider) -> tuple[str, list[ProviderSearchResult], str | None]:
            try:
                try:
                    items = await p.get_trending(page=page, filters=filters)
                except TypeError:
                    items = await p.get_trending(page=page)
                if filters is not None:
                    items = [item for item in items if filters.matches_card(item)]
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

        # Interleave buckets when multiple providers returned results so every provider is visible above the fold
        interleaved: list[ProviderSearchResult] = []
        max_len = max((len(b) for b in buckets), default=0)
        for idx in range(max_len):
            for bucket in buckets:
                if idx < len(bucket):
                    interleaved.append(bucket[idx])

        # Apply global sort if requested
        if filters and filters.sort_by == "scene_count":
            interleaved.sort(key=lambda c: c.scene_count or 0, reverse=True)
        elif filters and filters.sort_by == "upvotes":
            interleaved.sort(key=lambda c: c.score or 0, reverse=True)

        return interleaved, warnings
