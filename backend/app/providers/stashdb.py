"""StashDBProvider — GraphQL API integration for performer search, aliases, portraits, and filtered discovery."""

from __future__ import annotations

from typing import Any
from urllib.parse import urlparse

from app.providers._http import AsyncRequestFn, request_json
from app.providers.base import (
    DiscoverFilters,
    ExternalIdRef,
    MetadataProvider,
    ProviderProfile,
    ProviderSearchResult,
    compute_age_from_birthdate,
    normalize_gender_value,
)
from app.providers.config_store import DEFAULT_STASHDB_ENDPOINT, ProviderConfigStore

_PERFORMER_FIELDS = """
  id
  name
  disambiguation
  aliases
  gender
  country
  birth_date
  career_start_year
  career_end_year
  scene_count
  images {
    url
    width
    height
  }
  urls {
    url
    site {
      name
    }
  }
"""

_SEARCH_PERFORMERS_QUERY = f"""
query SearchPerformers($term: String!, $limit: Int!) {{
  searchPerformer(term: $term, limit: $limit) {{
    {_PERFORMER_FIELDS}
  }}
}}
"""

_FIND_PERFORMER_QUERY = f"""
query FindPerformer($id: ID!) {{
  findPerformer(id: $id) {{
    {_PERFORMER_FIELDS}
  }}
}}
"""

_QUERY_PERFORMERS_TEMPLATE = """
query QueryPerformers($input: PerformerQueryInput!) {
  queryPerformers(input: $input) {
    count
    performers {
      %s
    }
  }
}
""" % _PERFORMER_FIELDS

_TRENDING_PERFORMERS_FALLBACK_QUERY = f"""
query QueryPerformers($page: Int!, $perPage: Int!) {{
  queryPerformers(input: {{ page: $page, per_page: $perPage, sort: CREATED_AT, direction: DESC }}) {{
    count
    performers {{
      {_PERFORMER_FIELDS}
    }}
  }}
}}
"""

_GENDER_TO_STASHDB_ENUM = {
    "female": "FEMALE",
    "male": "MALE",
    "non_binary": "NON_BINARY",
}


def _pick_portrait_url(images: list[dict[str, Any]] | None) -> str | None:
    if not images:
        return None
    valid = [img for img in images if isinstance(img, dict) and isinstance(img.get("url"), str) and img["url"].strip()]
    if not valid:
        return None
    portraits = [img for img in valid if int(img.get("height") or 0) >= int(img.get("width") or 0)]
    pool = portraits or valid
    pool.sort(key=lambda i: int(i.get("height") or 0) * int(i.get("width") or 0), reverse=True)
    return str(pool[0]["url"]).strip()


def _extract_social_refs(urls: list[dict[str, Any]] | None) -> tuple[list[ExternalIdRef], list[str]]:
    ext_refs: list[ExternalIdRef] = []
    source_urls: list[str] = []
    for entry in urls or []:
        if not isinstance(entry, dict):
            continue
        raw_url = str(entry.get("url") or "").strip()
        if not raw_url.lower().startswith(("https://", "http://")):
            continue
        parsed = urlparse(raw_url)
        host = (parsed.hostname or "").lower()
        path_parts = [p for p in parsed.path.split("/") if p]
        site_name = ""
        if isinstance(entry.get("site"), dict):
            site_name = str(entry["site"].get("name") or "").strip().lower()

        if host.endswith("instagram.com") and path_parts:
            handle = path_parts[0].lstrip("@")
            ext_refs.append(ExternalIdRef(provider="instagram", external_id=handle, url=raw_url))
            source_urls.append(raw_url)
        elif (host.endswith("twitter.com") or host.endswith("x.com")) and path_parts:
            handle = path_parts[0].lstrip("@")
            ext_refs.append(ExternalIdRef(provider="twitter", external_id=handle, url=raw_url))
            source_urls.append(raw_url)
        elif host.endswith("reddit.com") and len(path_parts) >= 2:
            handle = path_parts[1]
            ext_refs.append(ExternalIdRef(provider="reddit", external_id=handle, url=raw_url))
            source_urls.append(raw_url)
        elif host.endswith("babepedia.com") and len(path_parts) >= 2:
            ext_refs.append(ExternalIdRef(provider="babepedia_slug", external_id=path_parts[-1], url=raw_url))
        elif site_name in ("instagram", "twitter", "x", "tiktok", "onlyfans", "patreon"):
            source_urls.append(raw_url)
    return ext_refs, source_urls


def _build_performer_summary(entry: dict[str, Any]) -> str | None:
    parts: list[str] = []
    if entry.get("country"):
        parts.append(str(entry["country"]).strip())
    start = entry.get("career_start_year")
    end = entry.get("career_end_year")
    if start:
        parts.append(f"{start}–{end or 'present'}")
    if entry.get("disambiguation"):
        parts.append(str(entry["disambiguation"]).strip())
    return " · ".join(p for p in parts if p) or None


class StashDBProvider(MetadataProvider):
    """Official StashDB GraphQL API provider (requires user-supplied StashDB API key)."""

    provider_key = "stashdb"
    display_name = "StashDB (Adult)"
    category = "adult"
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
        return self.config_store.get_internal("stashdb")

    def is_enabled(self) -> bool:
        return bool(self._cfg().get("enabled", False))

    def is_configured(self) -> bool:
        return bool(str(self._cfg().get("api_key") or "").strip())

    async def _graphql(self, query: str, variables: dict[str, Any]) -> dict[str, Any]:
        cfg = self._cfg()
        api_key = str(cfg.get("api_key") or "").strip()
        if not api_key:
            raise RuntimeError("StashDB API key is not configured.")
        endpoint = str(cfg.get("endpoint") or DEFAULT_STASHDB_ENDPOINT).strip() or DEFAULT_STASHDB_ENDPOINT
        headers = {"ApiKey": api_key, "Content-Type": "application/json"}
        body = {"query": query, "variables": variables}

        if self._http_request is not None:
            payload = await self._http_request("POST", endpoint, headers, None, body)
        else:
            payload = await request_json("POST", endpoint, headers=headers, json_body=body)

        if payload.get("errors"):
            first_err = payload["errors"][0]
            msg = first_err.get("message") if isinstance(first_err, dict) else str(first_err)
            raise RuntimeError(f"StashDB GraphQL error: {msg}")
        return payload.get("data") or {}

    @staticmethod
    def _to_search_result(entry: dict[str, Any]) -> ProviderSearchResult:
        perf_id = str(entry.get("id") or "").strip()
        name = str(entry.get("name") or "").strip()
        aliases = [str(a).strip() for a in (entry.get("aliases") or []) if isinstance(a, str) and a.strip()]
        _, source_urls = _extract_social_refs(entry.get("urls"))
        birthdate = str(entry.get("birth_date") or "").strip() or None
        age = compute_age_from_birthdate(birthdate)
        raw_scenes = entry.get("scene_count")
        scene_count = int(raw_scenes) if isinstance(raw_scenes, (int, float)) else None

        return ProviderSearchResult(
            provider="stashdb",
            category="adult",
            external_id=perf_id,
            display_name=name,
            aliases=aliases[:10],
            thumbnail_url=_pick_portrait_url(entry.get("images")),
            country=str(entry.get("country") or "").strip() or None,
            summary=_build_performer_summary(entry),
            url=f"https://stashdb.org/performers/{perf_id}" if perf_id else None,
            source_urls=source_urls,
            gender=normalize_gender_value(entry.get("gender")),
            birthdate=birthdate,
            age=age,
            scene_count=scene_count,
        )

    async def search(
        self,
        name: str,
        limit: int = 20,
        filters: DiscoverFilters | None = None,
    ) -> list[ProviderSearchResult]:
        term = (name or "").strip()
        if not term:
            return []
        fetch_limit = max(1, min(int(limit) * (2 if filters and filters.is_active() else 1), 50))
        data = await self._graphql(
            _SEARCH_PERFORMERS_QUERY,
            {"term": term, "limit": fetch_limit},
        )
        performers = data.get("searchPerformer") or []
        results = [
            self._to_search_result(p)
            for p in performers
            if isinstance(p, dict) and p.get("id") and p.get("name")
        ]
        if filters is not None:
            results = [c for c in results if filters.matches_card(c)]
        return results[:limit]

    async def _query_performers_page(
        self,
        *,
        page: int,
        per_page: int,
        filters: DiscoverFilters | None,
    ) -> list[dict[str, Any]]:
        sort_enum = "CREATED_AT"
        if filters and (filters.sort_by == "scene_count" or (filters.min_scenes and filters.sort_by != "newest")):
            sort_enum = "SCENE_COUNT"

        query_input: dict[str, Any] = {
            "page": page,
            "per_page": per_page,
            "sort": sort_enum,
            "direction": "DESC",
        }
        if filters and filters.gender in _GENDER_TO_STASHDB_ENUM:
            query_input["gender"] = _GENDER_TO_STASHDB_ENUM[filters.gender]

        try:
            data = await self._graphql(_QUERY_PERFORMERS_TEMPLATE, {"input": query_input})
        except RuntimeError:
            # Fallback if a custom Stash-Box endpoint uses a stricter or older PerformerQueryInput schema
            data = await self._graphql(
                _TRENDING_PERFORMERS_FALLBACK_QUERY,
                {"page": page, "perPage": per_page},
            )
        block = data.get("queryPerformers") or {}
        return [p for p in (block.get("performers") or []) if isinstance(p, dict) and p.get("id") and p.get("name")]

    async def get_trending(
        self,
        page: int = 1,
        filters: DiscoverFilters | None = None,
    ) -> list[ProviderSearchResult]:
        safe_page = max(1, min(int(page), 20))
        has_selective_filters = bool(
            filters
            and (
                filters.gender != "any"
                or filters.min_age is not None
                or filters.max_age is not None
                or (filters.min_scenes is not None and filters.min_scenes > 0)
            )
        )
        per_page = 40 if has_selective_filters else 24
        max_pages = 3 if has_selective_filters else 1
        target_count = 24

        collected: list[ProviderSearchResult] = []
        seen_ids: set[str] = set()

        for offset in range(max_pages):
            req_page = safe_page + offset
            if req_page > 20:
                break
            performers = await self._query_performers_page(
                page=req_page,
                per_page=per_page,
                filters=filters,
            )
            if not performers:
                break

            for perf in performers:
                card = self._to_search_result(perf)
                if card.external_id in seen_ids:
                    continue
                seen_ids.add(card.external_id)
                if filters is not None and not filters.matches_card(card):
                    continue
                collected.append(card)
                if len(collected) >= target_count:
                    return collected

        return collected

    async def get_profile(self, external_id: str) -> ProviderProfile | None:
        clean_id = str(external_id or "").strip()
        if not clean_id:
            return None
        data = await self._graphql(_FIND_PERFORMER_QUERY, {"id": clean_id})
        entry = data.get("findPerformer")
        if not isinstance(entry, dict) or not entry.get("name"):
            return None

        display_name = str(entry["name"]).strip()
        aliases = [
            str(a).strip()
            for a in (entry.get("aliases") or [])
            if isinstance(a, str) and a.strip() and a.strip().lower() != display_name.lower()
        ]
        social_refs, source_urls = _extract_social_refs(entry.get("urls"))
        ext_refs: list[ExternalIdRef] = [
            ExternalIdRef(
                provider="stashdb_id",
                external_id=clean_id,
                url=f"https://stashdb.org/performers/{clean_id}",
            ),
            *social_refs,
        ]
        portrait = _pick_portrait_url(entry.get("images"))
        bio_parts: list[str] = []
        if entry.get("disambiguation"):
            bio_parts.append(str(entry["disambiguation"]).strip())
        if entry.get("career_start_year"):
            end = entry.get("career_end_year") or "present"
            bio_parts.append(f"Active {entry['career_start_year']}–{end}.")
        if entry.get("scene_count") is not None:
            bio_parts.append(f"{int(entry['scene_count']):,} cataloged scenes.")
        if entry.get("country"):
            bio_parts.append(f"Origin: {entry['country']}.")

        return ProviderProfile(
            provider="stashdb",
            category="adult",
            external_id=clean_id,
            display_name=display_name,
            aliases=aliases[:25],
            bio=" ".join(bio_parts).strip(),
            birthdate=str(entry.get("birth_date") or "").strip() or None,
            country=str(entry.get("country") or "").strip() or None,
            avatar_url=portrait,
            cover_url=portrait,
            external_ids=ext_refs,
            source_urls=source_urls,
            raw_metadata={
                "career_start_year": entry.get("career_start_year"),
                "career_end_year": entry.get("career_end_year"),
                "disambiguation": entry.get("disambiguation"),
                "gender": normalize_gender_value(entry.get("gender")),
                "scene_count": entry.get("scene_count"),
            },
        )
