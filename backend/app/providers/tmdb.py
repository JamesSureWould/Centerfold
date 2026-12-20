"""TMDBProvider — REST API v3/v4 integration for celebrities, models, portraits, and trending people."""

from __future__ import annotations

from typing import Any

from app.providers._http import AsyncRequestFn, request_json
from app.providers.base import (
    ExternalIdRef,
    MetadataProvider,
    ProviderProfile,
    ProviderSearchResult,
)
from app.providers.config_store import ProviderConfigStore

TMDB_API_BASE = "https://api.themoviedb.org/3"
TMDB_IMAGE_BASE = "https://image.tmdb.org/t/p/w780"
TMDB_THUMB_BASE = "https://image.tmdb.org/t/p/w500"


def _tmdb_image(path: str | None, *, thumb: bool = False) -> str | None:
    if not path or not isinstance(path, str):
        return None
    clean = path.strip()
    if not clean:
        return None
    base = TMDB_THUMB_BASE if thumb else TMDB_IMAGE_BASE
    return f"{base}{clean}" if clean.startswith("/") else f"{base}/{clean}"


def _extract_country(place_of_birth: str | None) -> str | None:
    if not place_of_birth or not isinstance(place_of_birth, str):
        return None
    parts = [p.strip() for p in place_of_birth.split(",") if p.strip()]
    return parts[-1] if parts else None


class TMDBProvider(MetadataProvider):
    """Official TMDB REST API provider (user-supplied TMDB v3 API key or v4 Read Access Token)."""

    provider_key = "tmdb"
    display_name = "TMDB (Celebs & Models)"
    category = "celebs"
    supports_trending = True

    def __init__(
        self,
        config_store: ProviderConfigStore,
        *,
        http_request: AsyncRequestFn | None = None,
    ) -> None:
        self.config_store = config_store
        self._http_request = http_request

    def _cfg(self) -> dict[str, Any]:
        return self.config_store.get_internal("tmdb")

    def is_enabled(self) -> bool:
        return bool(self._cfg().get("enabled", False))

    def is_configured(self) -> bool:
        return bool(str(self._cfg().get("api_key") or "").strip())

    async def _get(self, path: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        api_key = str(self._cfg().get("api_key") or "").strip()
        if not api_key:
            raise RuntimeError("TMDB API key is not configured.")

        query = dict(params or {})
        headers: dict[str, str] = {}
        # Support both TMDB v4 Bearer Read Access Tokens and v3 API keys seamlessly
        if "." in api_key or len(api_key) > 64:
            headers["Authorization"] = f"Bearer {api_key}"
        else:
            query["api_key"] = api_key

        url = f"{TMDB_API_BASE}{path}"
        if self._http_request is not None:
            return await self._http_request("GET", url, headers, query, None)
        return await request_json("GET", url, headers=headers, params=query)

    @staticmethod
    def _to_search_result(entry: dict[str, Any]) -> ProviderSearchResult:
        person_id = str(entry.get("id") or "").strip()
        name = str(entry.get("name") or "").strip()
        dept = str(entry.get("known_for_department") or "").strip()
        known_titles = [
            str(kf.get("title") or kf.get("name") or "").strip()
            for kf in (entry.get("known_for") or [])[:3]
            if isinstance(kf, dict)
        ]
        known_titles = [t for t in known_titles if t]
        summary_parts = [part for part in (dept, ", ".join(known_titles)) if part]

        return ProviderSearchResult(
            provider="tmdb",
            category="celebs",
            external_id=person_id,
            display_name=name,
            aliases=[],
            thumbnail_url=_tmdb_image(entry.get("profile_path"), thumb=True),
            country=None,
            summary=" · ".join(summary_parts) if summary_parts else None,
            url=f"https://www.themoviedb.org/person/{person_id}" if person_id else None,
            source_urls=[],
        )

    async def search(self, name: str, limit: int = 20) -> list[ProviderSearchResult]:
        query_term = (name or "").strip()
        if not query_term:
            return []
        include_adult = "true" if self._cfg().get("include_adult", False) else "false"
        data = await self._get(
            "/search/person",
            params={"query": query_term, "include_adult": include_adult, "page": 1},
        )
        raw_results = data.get("results") or []
        results: list[ProviderSearchResult] = []
        for entry in raw_results:
            if not isinstance(entry, dict) or not entry.get("id") or not entry.get("name"):
                continue
            results.append(self._to_search_result(entry))
            if len(results) >= limit:
                break
        return results

    async def get_trending(self, page: int = 1) -> list[ProviderSearchResult]:
        safe_page = max(1, min(int(page), 20))
        data = await self._get("/trending/person/week", params={"page": safe_page})
        raw_results = data.get("results") or []
        results: list[ProviderSearchResult] = []
        for entry in raw_results:
            if not isinstance(entry, dict) or not entry.get("id") or not entry.get("name"):
                continue
            results.append(self._to_search_result(entry))
        return results

    async def get_profile(self, external_id: str) -> ProviderProfile | None:
        clean_id = str(external_id or "").strip()
        if not clean_id.isdigit():
            return None

        data = await self._get(
            f"/person/{clean_id}",
            params={"append_to_response": "external_ids"},
        )
        if not data or not data.get("name"):
            return None

        display_name = str(data["name"]).strip()
        aliases = [
            str(a).strip()
            for a in (data.get("also_known_as") or [])
            if isinstance(a, str) and a.strip() and a.strip().lower() != display_name.lower()
        ]

        ext_refs: list[ExternalIdRef] = [
            ExternalIdRef(
                provider="tmdb_id",
                external_id=clean_id,
                url=f"https://www.themoviedb.org/person/{clean_id}",
            )
        ]
        source_urls: list[str] = []

        ext_block = data.get("external_ids") if isinstance(data.get("external_ids"), dict) else {}
        imdb_id = str(ext_block.get("imdb_id") or "").strip()
        if imdb_id:
            ext_refs.append(
                ExternalIdRef(
                    provider="imdb_id",
                    external_id=imdb_id,
                    url=f"https://www.imdb.com/name/{imdb_id}/",
                )
            )

        ig_handle = str(ext_block.get("instagram_id") or "").strip().lstrip("@")
        if ig_handle:
            ig_url = f"https://www.instagram.com/{ig_handle}/"
            ext_refs.append(ExternalIdRef(provider="instagram", external_id=ig_handle, url=ig_url))
            source_urls.append(ig_url)

        tw_handle = str(ext_block.get("twitter_id") or "").strip().lstrip("@")
        if tw_handle:
            tw_url = f"https://x.com/{tw_handle}"
            ext_refs.append(ExternalIdRef(provider="twitter", external_id=tw_handle, url=tw_url))
            source_urls.append(tw_url)

        tt_handle = str(ext_block.get("tiktok_id") or "").strip().lstrip("@")
        if tt_handle:
            tt_url = f"https://www.tiktok.com/@{tt_handle}"
            ext_refs.append(ExternalIdRef(provider="tiktok", external_id=tt_handle, url=tt_url))
            source_urls.append(tt_url)

        wikidata_id = str(ext_block.get("wikidata_id") or "").strip()
        if wikidata_id:
            ext_refs.append(
                ExternalIdRef(
                    provider="wikidata_id",
                    external_id=wikidata_id,
                    url=f"https://www.wikidata.org/wiki/{wikidata_id}",
                )
            )

        avatar_url = _tmdb_image(data.get("profile_path"), thumb=False)
        return ProviderProfile(
            provider="tmdb",
            category="celebs",
            external_id=clean_id,
            display_name=display_name,
            aliases=aliases[:20],
            bio=str(data.get("biography") or "").strip(),
            birthdate=str(data.get("birthday") or "").strip() or None,
            country=_extract_country(data.get("place_of_birth")),
            avatar_url=avatar_url,
            cover_url=avatar_url,
            external_ids=ext_refs,
            source_urls=source_urls,
            raw_metadata={
                "known_for_department": data.get("known_for_department"),
                "place_of_birth": data.get("place_of_birth"),
                "popularity": data.get("popularity"),
            },
        )
