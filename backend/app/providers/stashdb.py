"""StashDBProvider — GraphQL API integration for performer search, aliases, portraits, and trending performers."""

from __future__ import annotations

from typing import Any
from urllib.parse import urlparse

from app.providers._http import AsyncRequestFn, request_json
from app.providers.base import (
    ExternalIdRef,
    MetadataProvider,
    ProviderProfile,
    ProviderSearchResult,
)
from app.providers.config_store import DEFAULT_STASHDB_ENDPOINT, ProviderConfigStore

_PERFORMER_FIELDS = """
  id
  name
  disambiguation
  aliases
  country
  birth_date
  career_start_year
  career_end_year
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

_TRENDING_PERFORMERS_QUERY = f"""
query QueryPerformers($page: Int!, $perPage: Int!) {{
  queryPerformers(input: {{ page: $page, per_page: $perPage, sort: CREATED_AT, direction: DESC }}) {{
    count
    performers {{
      {_PERFORMER_FIELDS}
    }}
  }}
}}
"""


def _pick_portrait_url(images: list[dict[str, Any]] | None) -> str | None:
    if not images:
        return None
    valid = [img for img in images if isinstance(img, dict) and isinstance(img.get("url"), str) and img["url"].strip()]
    if not valid:
        return None
    # Prefer portrait aspect ratio (height >= width) with good resolution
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
        )

    async def search(self, name: str, limit: int = 20) -> list[ProviderSearchResult]:
        term = (name or "").strip()
        if not term:
            return []
        data = await self._graphql(
            _SEARCH_PERFORMERS_QUERY,
            {"term": term, "limit": max(1, min(int(limit), 50))},
        )
        performers = data.get("searchPerformer") or []
        return [
            self._to_search_result(p)
            for p in performers
            if isinstance(p, dict) and p.get("id") and p.get("name")
        ]

    async def get_trending(self, page: int = 1) -> list[ProviderSearchResult]:
        safe_page = max(1, min(int(page), 20))
        data = await self._graphql(
            _TRENDING_PERFORMERS_QUERY,
            {"page": safe_page, "perPage": 24},
        )
        block = data.get("queryPerformers") or {}
        performers = block.get("performers") or []
        return [
            self._to_search_result(p)
            for p in performers
            if isinstance(p, dict) and p.get("id") and p.get("name")
        ]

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
            },
        )
