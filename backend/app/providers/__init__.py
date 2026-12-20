"""Discovery and profile enrichment metadata provider plugins."""

from app.providers.babepedia import BabepediaProvider
from app.providers.base import (
    ExternalIdRef,
    MetadataProvider,
    ProviderCategory,
    ProviderProfile,
    ProviderRegistry,
    ProviderSearchResult,
)
from app.providers.config_store import ProviderConfigStore
from app.providers.reddit import RedditVisualProvider, extract_candidate_name
from app.providers.stashdb import StashDBProvider
from app.providers.tmdb import TMDBProvider

__all__ = [
    "BabepediaProvider",
    "ExternalIdRef",
    "MetadataProvider",
    "ProviderCategory",
    "ProviderConfigStore",
    "ProviderProfile",
    "ProviderRegistry",
    "ProviderSearchResult",
    "RedditVisualProvider",
    "StashDBProvider",
    "TMDBProvider",
    "extract_candidate_name",
]
