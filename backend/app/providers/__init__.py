"""Discovery and profile enrichment metadata provider plugins."""

from app.providers.babepedia import BabepediaProvider
from app.providers.base import (
    DiscoverFilters,
    ExternalIdRef,
    MetadataProvider,
    ProviderCategory,
    ProviderProfile,
    ProviderRegistry,
    ProviderSearchResult,
    compute_age_from_birthdate,
    normalize_gender_value,
)
from app.providers.boards_store import DiscoverBoardsStore, board_to_filters
from app.providers.config_store import ProviderConfigStore
from app.providers.reddit import RedditVisualProvider, extract_candidate_name
from app.providers.stashdb import StashDBProvider
from app.providers.tmdb import TMDBProvider

__all__ = [
    "BabepediaProvider",
    "DiscoverBoardsStore",
    "DiscoverFilters",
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
    "board_to_filters",
    "compute_age_from_birthdate",
    "extract_candidate_name",
    "normalize_gender_value",
]
